#!/bin/bash
# Lance tous les essais Playwright (tools/test_*_ui.js, test_android_*.js) par 2 en parallèle, chacun avec un délai maximal, et affiche un bilan par essai.
# Usage : bash tools/tests_ui.sh [-j N] [-t SECONDES] [-p PORT] [-o DOSSIER_SORTIE] [filtre ...]
#   filtre : sous-chaîne du nom de l'essai (ex. « matchs » « android ») ; sans filtre = tous.
# Environnement : DONNEES_DIR = Pages de donnees-football (dossier lu en LECTURE SEULE, lié sous « donnees » ; défaut : ../donnees ou ../donnees-football
#   à côté du dépôt) ; URL_SERVEUR = serveur déjà lancé (alors il n'est ni créé ni arrêté).
# Le script lance lui-même `python3 -m http.server` dans un dossier de liens symboliques vers le dépôt + « donnees », et n'arrête QUE ce serveur (par PID).
# Jamais plus de 2 navigateurs à la fois (N est plafonné à 2). Code de sortie : 0 si tous les essais passent.
set -u
RACINE="$(cd "$(dirname "$0")/.." && pwd)"
J=2; DELAI=150; PORT=8871; SORTIE=""
while getopts "j:t:p:o:" o; do case $o in j) J=$OPTARG;; t) DELAI=$OPTARG;; p) PORT=$OPTARG;; o) SORTIE=$OPTARG;; *) exit 2;; esac; done
shift $((OPTIND-1))
[ "$J" -gt 2 ] && J=2
SORTIE="${SORTIE:-$(mktemp -d /tmp/tests_ui.XXXXXX)}"; mkdir -p "$SORTIE"

# --- données ---
D="${DONNEES_DIR:-}"
if [ -z "$D" ]; then for c in "$RACINE/../donnees" "$RACINE/../donnees-football"; do [ -d "$c/championnats" ] && D="$(cd "$c" && pwd)" && break; done; fi
[ -d "$D/championnats" ] || { echo "Données introuvables : définir DONNEES_DIR (Pages de donnees-football)"; exit 2; }

# --- serveur ---
PID_SRV=""; LIENS=""
if [ -n "${URL_SERVEUR:-}" ]; then URL="$URL_SERVEUR"
else
  LIENS="$(mktemp -d "$SORTIE/srv.XXXXXX")"
  for f in "$RACINE"/*; do ln -s "$f" "$LIENS/$(basename "$f")"; done
  rm -f "$LIENS/donnees"; ln -s "$D" "$LIENS/donnees"
  (cd "$LIENS" && exec python3 -m http.server "$PORT" >"$SORTIE/serveur.log" 2>&1) &
  PID_SRV=$!; URL="http://localhost:$PORT"
  for i in $(seq 1 50); do curl -sf -o /dev/null "$URL/index.html" && break; sleep 0.2; done
  curl -sf -o /dev/null "$URL/index.html" || { echo "Serveur non démarré sur $PORT"; kill "$PID_SRV" 2>/dev/null; exit 2; }
fi
fin() { [ -n "$PID_SRV" ] && kill "$PID_SRV" 2>/dev/null; [ -n "$LIENS" ] && rm -rf "$LIENS"; }
trap fin EXIT

# --- essais : nom ; arguments après l'URL ({o} = dossier de captures, {d} = donnees/) ---
ESSAIS=(
  "accueil:{o} {d}" "actualisation:{o} {d}" "agrege:{o} {d}" "android_compte:{o}" "android_notifs:{o}" "android_pont:"
  "club_apercu:{o} {d}" "multisport:{o} {d}" "couleurs:{o}" "coupes_nationales:{o} {d}" "direct:{o} {d}"
  "fiche_competition:{o} {d}" "fiche_joueur:{o} {d}" "general_ligue:{o} {d}"
  "histoire_internationale:{o} {d}" "histoire:{o}" "internationales:{o} {d}" "lien_match:{o}" "lot1:{o} {d}" "lot4:{o} {d}"
  "commun:{o}" "compos_photos:{o} {d}" "matchs:{o} {d}" "menu:{o} {d}" "momentum:{o}" "navigation:{o} {d}" "prochains:{o} {d}" "recherche_competitions:{o} {d}" "retour:{o} {d}"
  "transferts:{o} {d}" "videos:{o} {d}" "xg:{o}"
)
choisis=()
for e in "${ESSAIS[@]}"; do n="${e%%:*}"
  if [ $# -eq 0 ]; then choisis+=("$e"); else for f in "$@"; do case "$n" in *"$f"*) choisis+=("$e"); break;; esac; done; fi
done

un_essai() {
  local e="$1" n a script
  n="${e%%:*}"; a="${e#*:}"
  script="$RACINE/tools/test_${n}_ui.js"; [ -f "$script" ] || script="$RACINE/tools/test_${n}.js"
  a="${a//\{o\}/$SORTIE/caps_$n}"; a="${a//\{d\}/donnees/}"
  local t0=$SECONDS
  (cd "$RACINE" && timeout -k 5 "$DELAI" node "$script" "$URL" $a) >"$SORTIE/$n.log" 2>&1
  local rc=$?
  local ech; ech=$(grep -cE '^(\[ÉCHEC\]|ECHEC|ÉCHEC)' "$SORTIE/$n.log"); local ok; ok=$(grep -cE '^(\[OK\]|ok[ :]|OK |RESULTAT OK)' "$SORTIE/$n.log")
  local etat="OK"; [ $rc -eq 124 ] || [ $rc -eq 137 ] && etat="DÉLAI"; [ $rc -ne 0 ] && [ "$etat" = OK ] && etat="ÉCHEC"
  printf '%-26s %-6s %3ss  ok=%-3s échecs=%-3s code=%s\n' "$n" "$etat" "$((SECONDS-t0))" "$ok" "$ech" "$rc" >>"$SORTIE/bilan.txt"
  printf '%-26s %-6s %3ss  ok=%-3s échecs=%-3s\n' "$n" "$etat" "$((SECONDS-t0))" "$ok" "$ech"
}
: >"$SORTIE/bilan.txt"
actifs=0; PIDS=()
for e in "${choisis[@]}"; do
  un_essai "$e" &
  PIDS+=($!)
  actifs=$((actifs+1))
  if [ $actifs -ge $J ]; then wait -n; actifs=$((actifs-1)); fi
done
for p in "${PIDS[@]}"; do wait "$p" 2>/dev/null; done
echo "---- bilan ($(grep -c . "$SORTIE/bilan.txt") essais, journaux dans $SORTIE) ----"
sort "$SORTIE/bilan.txt"
! grep -qv ' OK ' "$SORTIE/bilan.txt"
