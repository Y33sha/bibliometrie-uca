"""Déroulement d'un run : sélection des phases, capture d'observabilité, interruptions.

L'orchestrateur choisit les phases à exécuter, les enchaîne et consigne l'issue de chacune. La trace d'une phase interrompue distingue l'arrêt demandé de l'échec, et indique par où reprendre.
"""

import argparse
import logging
import sys
from contextlib import nullcontext
from dataclasses import fields

import pytest
from sqlalchemy.exc import OperationalError, PendingRollbackError

from pipeline import run as run_pipeline
from pipeline.graph import Block, Phase, Task
from pipeline.runtime.context import RunOptions
from pipeline.runtime.observability.metrics import PhaseMetrics

_HAL = RunOptions(sources=frozenset({"hal"}))


def _args(**surcharges) -> argparse.Namespace:
    """Renvoie les arguments par défaut de la CLI, sources réduites à HAL, OpenAlex et WoS, puis `surcharges`."""
    base = vars(run_pipeline._build_arg_parser().parse_args([]))
    return argparse.Namespace(
        **{**base, "sources": frozenset({"hal", "openalex", "wos"}), **surcharges}
    )


def _phase(run, name: str = "persons") -> Phase:
    """Renvoie la phase `name`, dont l'exécution appelle `run(ctx)`."""
    return Phase(name, "Libellé", (Task("essai", summary="Essai.", run=run),), Block.ENTITIES)


class _Verrous:
    """Verrous des tâches : retient le nom sous lequel chaque tâche est tenue."""

    def __init__(self) -> None:
        self.tenues: list[str] = []

    def hold_task(self, task: str) -> nullcontext[None]:
        self.tenues.append(task)
        return nullcontext()


class _FakeRecorder:
    """Journal d'observabilité : retient ce qui est consigné pour chaque phase."""

    run_id = 7

    def __init__(self) -> None:
        self.records: list[dict] = []
        self.closed = False

    def record(self, **kw) -> None:
        self.records.append(kw)

    def close(self) -> None:
        self.closed = True


class TestSelectPhasesToRun:
    def test_sans_option_toutes_les_phases(self):
        assert run_pipeline._select_phases_to_run(_args()) == list(run_pipeline.PHASES)

    def test_une_seule_phase(self):
        choisies = run_pipeline._select_phases_to_run(_args(only="persons"))

        assert [phase.name for phase in choisies] == ["persons"]

    def test_reprise_a_partir_d_une_phase(self):
        """La reprise après incident rejoue la phase nommée et toutes les suivantes."""
        choisies = run_pipeline._select_phases_to_run(_args(from_phase="persons"))
        noms = [phase.name for phase in choisies]

        assert noms[0] == "persons"
        assert noms == run_pipeline.PHASE_NAMES[run_pipeline.PHASE_NAMES.index("persons") :]

    @pytest.mark.parametrize("option", ["--only", "--from"])
    def test_phase_inconnue_arrete_le_run(self, option, capsys):
        """Le parseur borne les deux options aux phases connues, et les nomme en refusant."""
        with pytest.raises(SystemExit) as sortie:
            run_pipeline._build_arg_parser().parse_args([option, "inexistante"])

        assert sortie.value.code == 2
        assert "persons" in capsys.readouterr().err

    @pytest.mark.parametrize("valeur", ["", " , ", "hal,inexistante"])
    def test_liste_de_sources_vide_ou_inconnue_arrete_le_run(self, valeur):
        with pytest.raises(SystemExit) as sortie:
            run_pipeline._build_arg_parser().parse_args(["--sources", valeur])

        assert sortie.value.code == 2

    def test_sans_sources_nommees_wos_est_ecartee(self):
        """Une source sur option entre dans le run seulement quand il la nomme."""
        assert "wos" not in run_pipeline._build_arg_parser().parse_args([]).sources
        assert run_pipeline._build_arg_parser().parse_args(["--sources", "wos"]).sources == {"wos"}

    def test_liste_de_sources_normalisee(self):
        args = run_pipeline._build_arg_parser().parse_args(["--sources", " hal , wos "])

        assert args.sources == {"hal", "wos"}

    def test_sans_annees_le_run_suit_la_configuration(self):
        assert run_pipeline._build_arg_parser().parse_args([]).years is None

    def test_une_annee_seule(self):
        args = run_pipeline._build_arg_parser().parse_args(["--years", "2017"])

        assert args.years == (2017, 2017)

    def test_une_plage_d_annees(self):
        args = run_pipeline._build_arg_parser().parse_args(["--years", "2017", "2020"])

        assert args.years == (2017, 2020)

    @pytest.mark.parametrize("valeurs", [["2017", "2018", "2019"], ["2020", "2017"], ["deux"]])
    def test_plage_d_annees_invalide_arrete_le_run(self, valeurs):
        with pytest.raises(SystemExit) as sortie:
            run_pipeline._build_arg_parser().parse_args(["--years", *valeurs])

        assert sortie.value.code == 2


def test_les_arguments_deviennent_les_options_du_run():
    options = run_pipeline._run_options(_args(mode="daily", years=(2024, 2024)))

    assert (options.mode, options.years) == ("daily", (2024, 2024))
    assert options.sources == {"hal", "openalex", "wos"}


def test_chaque_option_booleenne_arrive_aux_phases():
    """Chaque option booléenne de la CLI renseigne le champ homonyme de `RunOptions`, et chaque champ booléen a son option."""
    flags = {flag.dest for flag in run_pipeline._RUN_FLAGS}
    options = run_pipeline._run_options(_args(**dict.fromkeys(flags, True)))

    assert {f.name for f in fields(RunOptions) if f.type == "bool"} == flags
    assert all(getattr(options, flag) is True for flag in flags)


def _masquant(origine: BaseException) -> PendingRollbackError:
    """Renvoie l'erreur levée par l'annulation d'une transaction sur une connexion perdue ; `origine` est l'exception en cours de traitement."""
    erreur = PendingRollbackError("Can't reconnect until invalid transaction is rolled back")
    erreur.__context__ = origine
    return erreur


class TestRunOnePhase:
    def _executer(self, run, recorder=None, options=_HAL):
        recorder = recorder or _FakeRecorder()
        resultat = run_pipeline._run_one_phase(
            _phase(run), options=options, recorder=recorder, run_lock=_Verrous()
        )
        return resultat, recorder

    def test_phase_reussie_consignee(self):
        (nom, duree), recorder = self._executer(lambda ctx: PhaseMetrics(new=3))

        assert nom == "persons"
        assert duree >= 0
        (record,) = recorder.records
        assert record["status"] == "ok"
        assert record["phase"] == "persons"

    def test_phase_porteuse_d_un_signal_consignee_en_avertissement(self):
        metrics = PhaseMetrics()
        metrics.signals.append({"level": "warning", "code": "source_unconfigured", "message": ""})

        _, recorder = self._executer(lambda ctx: metrics)

        assert recorder.records[0]["status"] == "warning"

    def test_interruption_utilisateur(self, caplog):
        """L'arrêt demandé est consigné comme un avertissement et dit par où reprendre."""

        def _interrompue(ctx):
            raise KeyboardInterrupt

        recorder = _FakeRecorder()
        with pytest.raises(SystemExit) as sortie, caplog.at_level(logging.INFO):
            self._executer(_interrompue, recorder=recorder)

        assert sortie.value.code == 130
        assert recorder.records[0]["status"] == "warning"
        assert "run_pipeline --from persons" in caplog.text

    def test_interruption_masquee_par_le_nettoyage(self):
        """Un Ctrl+C en pleine requête invalide la connexion, et le nettoyage lève une erreur SQLAlchemy à la place : la phase se consigne quand même comme interrompue."""

        def _interrompue(ctx):
            raise _masquant(KeyboardInterrupt())

        recorder = _FakeRecorder()
        with pytest.raises(SystemExit) as sortie:
            self._executer(_interrompue, recorder=recorder)

        assert sortie.value.code == 130
        (record,) = recorder.records
        assert record["status"] == "warning"
        assert record["signals"][0]["code"] == "interrupted"

    def test_echec_consigne_avec_son_erreur_d_origine(self):
        """L'erreur levée par le nettoyage masque celle d'origine : le message consigné donne les deux."""

        def _en_echec(ctx):
            raise _masquant(ValueError("colonne inconnue"))

        recorder = _FakeRecorder()
        with pytest.raises(SystemExit) as sortie:
            self._executer(_en_echec, recorder=recorder)

        assert sortie.value.code == 1
        message = recorder.records[0]["signals"][0]["message"]
        assert message.startswith("ValueError : colonne inconnue")
        assert "PendingRollbackError" in message

    def test_echec_de_phase(self, caplog):
        def _en_echec(ctx):
            raise RuntimeError("la source est à bout de budget")

        recorder = _FakeRecorder()
        with pytest.raises(SystemExit) as sortie, caplog.at_level(logging.INFO):
            self._executer(_en_echec, recorder=recorder)

        assert sortie.value.code == 1
        (record,) = recorder.records
        assert record["status"] == "error"
        assert record["signals"][0]["message"] == "la source est à bout de budget"
        assert "run_pipeline --from persons" in caplog.text

    def test_echec_d_une_tache_prealable_consigne_sur_la_phase(self, caplog):
        """La phase est en échec, avant sa condition, et la commande de reprise la nomme."""

        def _en_echec(ctx):
            raise RuntimeError("périmètre illisible")

        executee: list[str] = []
        phase = Phase(
            "persons",
            "Libellé",
            (
                Task(
                    "essai",
                    summary="Essai.",
                    run=lambda ctx: executee.append("essai") or PhaseMetrics(),
                ),
            ),
            Block.ENTITIES,
            when=lambda ctx: False,
        )
        recorder = _FakeRecorder()
        with pytest.raises(SystemExit) as sortie, caplog.at_level(logging.INFO):
            run_pipeline._run_one_phase(
                phase,
                options=_HAL,
                recorder=recorder,
                run_lock=_Verrous(),
                prerequisites=(Task("perimeter_structures", summary="Essai.", run=_en_echec),),
            )

        assert sortie.value.code == 1
        assert executee == []
        (record,) = recorder.records
        assert (record["phase"], record["status"]) == ("persons", "error")
        assert "run_pipeline --from persons" in caplog.text

    def test_toute_exception_consignee_comme_un_echec(self):
        """Une exception imprévue (erreur HTTP, clé absente…) termine la phase, consignée comme un échec."""

        def _en_echec(ctx):
            raise KeyError("champ")

        recorder = _FakeRecorder()
        with pytest.raises(SystemExit) as sortie:
            self._executer(_en_echec, recorder=recorder)

        assert sortie.value.code == 1
        (record,) = recorder.records
        assert record["status"] == "error"
        assert record["signals"][0]["code"] == "exception"

    def test_perte_de_la_base_consignee_comme_un_echec(self, caplog):
        """Un serveur redémarré coupe les connexions : la phase est consignée comme un échec et le journal dit par où reprendre."""

        def _connexion_perdue(ctx):
            raise OperationalError("SELECT 1", {}, Exception("server closed the connection"))

        recorder = _FakeRecorder()
        with pytest.raises(SystemExit) as sortie, caplog.at_level(logging.INFO):
            self._executer(_connexion_perdue, recorder=recorder)

        assert sortie.value.code == 1
        (record,) = recorder.records
        assert record["status"] == "error"
        assert "run_pipeline --from persons" in caplog.text

    def test_options_du_run_transmises_a_la_phase(self):
        recus: dict = {}
        options = RunOptions(mode="daily", years=(2024, 2024), sources=frozenset({"hal", "wos"}))

        self._executer(
            lambda ctx: recus.update(options=ctx.options) or PhaseMetrics(), options=options
        )

        assert recus["options"] == options


class TestExecutePhases:
    @pytest.fixture
    def run_prepare(self, monkeypatch):
        """Neutralise l'ouverture de la base et le journal d'observabilité."""
        recorder = _FakeRecorder()

        def _start_run(**kw):
            recorder.demarrage = kw
            return recorder

        monkeypatch.setattr(run_pipeline, "start_run", _start_run)
        monkeypatch.setattr(
            run_pipeline,
            "PERIMETER_STRUCTURES",
            Task("perimeter_structures", summary="Essai.", run=lambda ctx: PhaseMetrics()),
        )
        return recorder

    def test_chaque_phase_consignee_et_journal_clos(self, run_prepare):
        phases = [
            _phase(lambda ctx: PhaseMetrics(), name="une"),
            _phase(lambda ctx: PhaseMetrics(), name="deux"),
        ]

        run_pipeline._execute_phases(_HAL, phases, _Verrous())

        assert [r["phase"] for r in run_prepare.records] == ["une", "deux"]
        assert run_prepare.closed

    def test_chaque_tache_tenue_sous_son_nom_qualifie(self, run_prepare, monkeypatch):
        """Une tâche de phase est tenue sous le nom préfixé de sa phase, la tâche de l'orchestrateur sous son nom."""
        monkeypatch.setattr(
            run_pipeline,
            "PERIMETER_STRUCTURES",
            Task(
                "perimeter_structures",
                summary="Essai.",
                writes=("perimeter_structures",),
                run=lambda ctx: PhaseMetrics(),
            ),
        )
        lectrice = Phase(
            "deux",
            "Libellé",
            (
                Task(
                    "essai",
                    summary="Essai.",
                    reads=("perimeter_structures",),
                    run=lambda ctx: PhaseMetrics(),
                ),
            ),
            Block.ENTITIES,
        )
        verrous = _Verrous()

        run_pipeline._execute_phases(
            _HAL, [_phase(lambda ctx: PhaseMetrics(), name="une"), lectrice], verrous
        )

        assert verrous.tenues == ["une.essai", "perimeter_structures", "deux.essai"]

    def test_les_structures_des_perimetres_precedent_la_premiere_phase_qui_les_lit(
        self, run_prepare, monkeypatch
    ):
        """Leur durée compte dans la phase qui les lit ; une phase sans lecteur avant elle les précède."""
        ordre: list[str] = []
        monkeypatch.setattr(
            run_pipeline,
            "PERIMETER_STRUCTURES",
            Task(
                "perimeter_structures",
                summary="Essai.",
                writes=("perimeter_structures",),
                run=lambda ctx: ordre.append("perimeter_structures") or PhaseMetrics(),
            ),
        )

        def _lectrice(name: str) -> Phase:
            tache = Task(
                "essai",
                summary="Essai.",
                reads=("perimeter_structures",),
                run=lambda ctx: ordre.append(name) or PhaseMetrics(),
            )
            return Phase(name, "Libellé", (tache,), Block.ENTITIES)

        une = _phase(lambda ctx: ordre.append("une") or PhaseMetrics(), name="une")
        run_pipeline._execute_phases(_HAL, [une, _lectrice("deux"), _lectrice("trois")], _Verrous())

        assert ordre == ["une", "perimeter_structures", "deux", "trois"]
        durees = {r["phase"]: r["metrics"]["task_durations_s"] for r in run_prepare.records}
        assert "perimeter_structures" in durees["deux"]
        assert "perimeter_structures" not in durees["trois"]

    def test_sans_lecteur_les_structures_des_perimetres_restent_en_l_etat(
        self, run_prepare, monkeypatch
    ):
        appels: list[str] = []
        monkeypatch.setattr(
            run_pipeline,
            "PERIMETER_STRUCTURES",
            Task(
                "perimeter_structures",
                summary="Essai.",
                writes=("perimeter_structures",),
                run=lambda ctx: appels.append("perimeter_structures") or PhaseMetrics(),
            ),
        )

        run_pipeline._execute_phases(_HAL, [_phase(lambda ctx: PhaseMetrics())], _Verrous())

        assert appels == []

    def test_wos_ecartee_des_sources_par_defaut(self, run_prepare):
        """WoS est interrogée seulement par un run qui la nomme : son crédit d'appels est limité."""
        run_pipeline._execute_phases(RunOptions(), [], _Verrous())

        assert "wos" not in run_prepare.demarrage["sources"]

    def test_wos_consignee_quand_elle_est_nommee(self, run_prepare):
        run_pipeline._execute_phases(RunOptions(sources=frozenset({"hal", "wos"})), [], _Verrous())

        assert run_prepare.demarrage["sources"] == ["hal", "wos"]


class TestMain:
    """Point d'entrée : verrou, options d'inspection, et passage à l'exécution."""

    @pytest.fixture
    def lancer(self, monkeypatch):
        """Neutralise le verrou et l'exécution, et retient les phases qui auraient tourné."""
        executees: list[list[str]] = []
        monkeypatch.setattr(run_pipeline, "pipeline_lock", nullcontext)
        monkeypatch.setattr(
            run_pipeline,
            "_execute_phases",
            lambda options, phases, run_lock: executees.append([phase.name for phase in phases]),
        )

        def _lancer(*arguments):
            monkeypatch.setattr(sys, "argv", ["run_pipeline", *arguments])
            run_pipeline.main()
            return executees

        return _lancer

    def test_deroule_toutes_les_phases(self, lancer):
        (executees,) = lancer()

        assert executees == run_pipeline.PHASE_NAMES

    def test_une_seule_phase_demandee(self, lancer):
        (executees,) = lancer("--only", "persons")

        assert executees == ["persons"]

    def test_l_aide_porte_le_catalogue_des_phases(self):
        """L'aide de `--help` nomme chaque phase, suivie de son libellé."""
        catalogue = run_pipeline._catalogue_des_phases()

        for nom in run_pipeline.PHASE_NAMES:
            ligne = next(line for line in catalogue.splitlines() if f" {nom} " in line)
            assert ligne.split(nom, 1)[1].strip()

    def test_pipeline_deja_en_cours(self, monkeypatch, capsys):
        """Deux pipelines simultanés se bloqueraient en base : le second refuse de démarrer."""

        def _verrou_pris():
            raise run_pipeline.PipelineAlreadyRunningError(
                "Pipeline déjà en cours : run_pipeline[4242]@poste."
            )

        monkeypatch.setattr(run_pipeline, "pipeline_lock", _verrou_pris)
        monkeypatch.setattr(sys, "argv", ["run_pipeline"])

        with pytest.raises(SystemExit) as sortie:
            run_pipeline.main()

        assert sortie.value.code == 1
        assert "déjà en cours" in capsys.readouterr().err

    def test_options_du_run_reconnues(self, monkeypatch):
        """Les options de la ligne de commande arrivent jusqu'à l'exécution."""
        recues: list = []
        monkeypatch.setattr(run_pipeline, "pipeline_lock", nullcontext)
        monkeypatch.setattr(
            run_pipeline,
            "_execute_phases",
            lambda options, phases, run_lock: recues.append(options),
        )
        monkeypatch.setattr(
            sys,
            "argv",
            [
                "run_pipeline",
                "--mode",
                "daily",
                "--years",
                "2020",
                "2022",
                "--sources",
                "hal,wos",
                "--raw-store",
            ],
        )

        run_pipeline.main()

        (options,) = recues
        assert options.mode == "daily"
        assert options.years == (2020, 2022)
        assert options.sources == {"hal", "wos"}
        assert options.raw_store is True


def test_arret_demande_par_le_systeme_devient_une_interruption_propre():
    """Un `SIGTERM` (arrêt du conteneur, ordonnanceur) emprunte le même chemin qu'un Ctrl-C : la phase en cours se referme et consigne son interruption."""
    with pytest.raises(KeyboardInterrupt):
        run_pipeline._sigterm_raises_keyboard_interrupt(15, None)
