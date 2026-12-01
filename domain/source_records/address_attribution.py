"""Adresses données à tous les auteurs d'un enregistrement source.

Certaines sources donnent toutes les adresses d'un document à chacun de ses auteurs, sans attribution. Le défaut se mesure sur les adresses brutes : une équipe d'un seul laboratoire partage souvent ses adresses brutes, et ajoute un libellé HAL ou un nom seul du même laboratoire. Un enregistrement source donne ses adresses à tous ses auteurs quand chaque contribution source à adresse brute reçoit en moyenne `MIN_SHARE` des adresses brutes de l'enregistrement source.
"""

MIN_CONTRIBUTIONS = 4
"""Nombre minimal de contributions sources à adresse brute."""

MIN_ADDRESSES = 4
"""Nombre minimal d'adresses brutes distinctes."""

MIN_SHARE = 0.9
"""Part moyenne minimale des adresses brutes de l'enregistrement source reçue par une contribution source."""
