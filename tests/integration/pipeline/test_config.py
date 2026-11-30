"""Lecture de la configuration du pipeline depuis la table `config`.

Les clés de forme imposée (plafonds d'interrogation, délais de réinterrogation, année de départ) sont contrôlées à l'écriture, et la table refuse une valeur hors de cette forme. Chaque clé est présente en base. Une année de départ vide laisse l'année non fixée.
"""

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError, NoResultFound

from domain.config import DEFAULT_START_YEAR_OFFSET, ConfigKey
from domain.dates import today
from pipeline.runtime.config import (
    cap,
    delay,
    delay_for_source,
    fixed_start_year,
    get_years,
    window_years,
)
from tests.integration.helpers.config import set_config


class TestGetYears:
    def test_uses_config_start_year_when_no_argument(self, sa_sync_conn):
        set_config(sa_sync_conn, "pipeline_start_year_full", 2017)
        current = today().year
        assert get_years(sa_sync_conn) == list(range(2017, current + 1))

    def test_une_plage_demandee_remplace_la_configuration(self, sa_sync_conn):
        set_config(sa_sync_conn, "pipeline_start_year_full", 2017)
        assert window_years(sa_sync_conn, (2020, 2022)) == [2020, 2021, 2022]

    def test_sans_annee_fixee_la_fenetre_suit_l_annee_courante(self, sa_sync_conn):
        set_config(sa_sync_conn, "pipeline_start_year_full", None)
        current = today().year
        assert get_years(sa_sync_conn) == list(
            range(current - DEFAULT_START_YEAR_OFFSET, current + 1)
        )

    def test_la_valeur_vide_vaut_annee_non_fixee(self, sa_sync_conn):
        set_config(sa_sync_conn, "pipeline_start_year_full", None)
        assert fixed_start_year(sa_sync_conn) is None

    def test_une_cle_absente_est_une_erreur(self, sa_sync_conn):
        sa_sync_conn.execute(text("DELETE FROM config WHERE key = 'pipeline_start_year_full'"))
        with pytest.raises(NoResultFound):
            fixed_start_year(sa_sync_conn)

    def test_l_annee_fixee_est_lue(self, sa_sync_conn):
        set_config(sa_sync_conn, "pipeline_start_year_full", 2020)
        assert fixed_start_year(sa_sync_conn) == 2020

    def test_falls_back_when_start_year_in_future(self, sa_sync_conn):
        current = today().year
        set_config(sa_sync_conn, "pipeline_start_year_full", current + 5)
        assert get_years(sa_sync_conn) == [current]


class TestFormeImposeeEnBase:
    """La table refuse une valeur hors de la forme imposée par sa clé, quelle que soit la voie d'écriture.

    Le domaine applique la même règle à l'écriture (`normalize_config_value`). Ces contraintes couvrent les écritures qui contournent le domaine : psql, migration, script.
    """

    @pytest.mark.parametrize("valeur", ["pas une année", True, "2017", 1969, 3.5])
    def test_une_annee_hors_forme_est_refusee(self, sa_sync_conn, valeur):
        with pytest.raises(IntegrityError, match="config_year_is_in_range"):
            set_config(sa_sync_conn, "pipeline_start_year_full", valeur)

    @pytest.mark.parametrize("valeur", ["beaucoup", -1, True, 2.5])
    def test_un_plafond_hors_forme_est_refuse(self, sa_sync_conn, valeur):
        with pytest.raises(IntegrityError, match="config_cap_is_non_negative_integer"):
            set_config(sa_sync_conn, "unpaywall_max_per_run", valeur)

    @pytest.mark.parametrize("valeur", ["longtemps", 0, -3, True, 1.5])
    def test_un_delai_hors_forme_est_refuse(self, sa_sync_conn, valeur):
        with pytest.raises(IntegrityError, match="config_delay_is_positive_integer"):
            set_config(sa_sync_conn, "fetch_missing_retry_after_days", valeur)

    @pytest.mark.parametrize("valeur", [90, "longtemps", [90]])
    def test_un_delai_par_source_hors_forme_est_refuse(self, sa_sync_conn, valeur):
        with pytest.raises(IntegrityError, match="config_delay_by_source_is_object"):
            set_config(sa_sync_conn, "fetch_stale_after_days", valeur)


class TestPlafondsParRun:
    """Plafonds d'interrogation lus en configuration, zéro valant illimité."""

    def test_le_plafond_unpaywall_configure_est_lu(self, sa_sync_conn):
        set_config(sa_sync_conn, "unpaywall_max_per_run", 250)
        assert cap(sa_sync_conn, ConfigKey.UNPAYWALL_MAX_PER_RUN) == 250

    def test_zero_vaut_illimite_pour_unpaywall(self, sa_sync_conn):
        set_config(sa_sync_conn, "unpaywall_max_per_run", 0)
        assert cap(sa_sync_conn, ConfigKey.UNPAYWALL_MAX_PER_RUN) is None

    def test_le_plafond_de_fetch_missing_configure_est_lu(self, sa_sync_conn):
        set_config(sa_sync_conn, "fetch_missing_max_per_source", 5000)
        assert cap(sa_sync_conn, ConfigKey.FETCH_MISSING_MAX_PER_SOURCE) == 5000

    def test_zero_vaut_illimite_pour_fetch_missing(self, sa_sync_conn):
        set_config(sa_sync_conn, "fetch_missing_max_per_source", 0)
        assert cap(sa_sync_conn, ConfigKey.FETCH_MISSING_MAX_PER_SOURCE) is None


class TestDelais:
    """Délais de réinterrogation lus en configuration, en jours."""

    @pytest.mark.parametrize(
        "key",
        [
            ConfigKey.FETCH_MISSING_RETRY_AFTER_DAYS,
            ConfigKey.UNPAYWALL_RECHECK_AFTER_DAYS,
            ConfigKey.DOAJ_REFRESH_AFTER_DAYS,
            ConfigKey.ISSNL_TABLE_REFRESH_AFTER_DAYS,
        ],
    )
    def test_le_delai_configure_est_lu(self, sa_sync_conn, key):
        set_config(sa_sync_conn, key.value, 7)
        assert delay(sa_sync_conn, key) == 7

    def test_le_delai_d_une_source_est_lu(self, sa_sync_conn):
        set_config(sa_sync_conn, "fetch_stale_after_days", {"crossref": 365, "hal": 30})
        key = ConfigKey.FETCH_STALE_AFTER_DAYS
        assert delay_for_source(sa_sync_conn, key, "crossref") == 365
        assert delay_for_source(sa_sync_conn, key, "hal") == 30

    def test_une_source_absente_de_la_valeur_stockee_recoit_le_delai_par_defaut(self, sa_sync_conn):
        set_config(sa_sync_conn, "fetch_stale_after_days", {"crossref": 365})
        assert delay_for_source(sa_sync_conn, ConfigKey.FETCH_STALE_AFTER_DAYS, "openalex") == 90
