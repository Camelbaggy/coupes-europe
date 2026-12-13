#!/usr/bin/env bash
# Veille des classements mondiaux (appelée par battement.sh toutes les 10 min et par veille_secours.yml) : relance classements.yml
# pour que les classements de la page Équipes (FIFA, UEFA, AFC, CONCACAF, CONMEBOL) suivent leurs sources. Un passage relit toutes
# les sources (une dizaine de requêtes) et ne publie que les fichiers qui ont changé.
#   - rien si un passage de classements.yml est en file ou en cours, ou si le dernier a démarré il y a moins de INTERVALLE_MIN (60) min.
# Environnement : REPO, GH_TOKEN. Surcharges (essais) : MAINTENANT (tout ce que `date -d` comprend), INTERVALLE_MIN.
set -u
RACINE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
. "$RACINE/commun.sh"
: "${REPO:?REPO manquant}"
wf=classements.yml
intervalle=${INTERVALLE_MIN:-60}
maintenant=$(date -u -d "${MAINTENANT:-now}" +%s) || { echo "[CLASSEMENTS] MAINTENANT illisible"; exit 0; }
en_cours=$(nb_en_cours "$wf")
if [ "$en_cours" != "0" ]; then echo "[CLASSEMENTS] $wf : un passage est en file ou en cours (ou liste illisible : $en_cours), rien à faire"; exit 0; fi
dernier=$(date_dernier_passage "$wf" createdAt)
if [ "$dernier" = "?" ]; then echo "[CLASSEMENTS] $wf : liste des passages illisible, rien à faire"; exit 0; fi
if [ -n "$dernier" ]; then age=$(( (maintenant - $(date -u -d "$dernier" +%s)) / 60 )); else age=999999; fi
if [ "$age" -lt "$intervalle" ]; then echo "[CLASSEMENTS] $wf : dernier passage il y a $age min (< $intervalle), rien à faire"; exit 0; fi
echo "[CLASSEMENTS] relance de $wf (dernier passage il y a $age min)"
gh workflow run "$wf" --repo "$REPO" --ref "$REF_RELANCE"
