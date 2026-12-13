#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Notification COMMUNE du jour (décision du propriétaire du 25/11/2026) : UNE notification ntfy par jour où des matchs ont été
joués, toutes compétitions confondues : « Nouveaux résultats disponibles en LDC et Ligue 1 ». Le lien ouvre l'accueil, qui
met en avant les derniers résultats.

Sources de l'état d'un jour J :
- coupes : `etat_soirees.json` (ce dépôt) ; la chaîne des coupes (publication.notifier) vérifie la page publique puis REMET
  sa soirée (`notifie: true` = « remise au notificateur ») au lieu de pousser elle-même ; `soirees/index.json` dit quelles
  coupes ont joué ;
- championnats : `etat_championnats.json` du dépôt Camelbaggy/donnees-football (écrit par run_ligues.py --etat), puis
  vérification de la publication : l'`index.json` publié (GitHub Pages) de chaque championnat doit compter autant de matchs
  terminés que l'état ;
- compétitions internationales (décision du 26/11/2026) : `etat_internationales.json` (donnees-football, run_internationales.py
  --etat). Nommées SEULEMENT : la Coupe du monde des clubs (`cdmc`) et la Coupe intercontinentale (`ci`), rangées avec les coupes
  d'Europe, dès qu'elles sont jouées ; les sélections (Coupe du monde, Euro, Ligue des nations) les jours où la France joue
  (`france`) ou pour les phases finales de l'Euro / de la Coupe du monde (`phase_finale`). Une autre compétition internationale
  (Ligue des nations sans la France, éliminatoires sans la France) ne bloque ni ne déclenche rien. Vérification de la publication :
  `internationales/<comp>/<édition>/index.json` publié, champ `termines` du jour. Un jour SANS état international n'est PAS attendu
  (la plupart des jours n'ont aucun match international) : limite connue, la veille de donnees-football écrit l'état dès le premier relevé
  d'un jour de match (>= 9 h UTC), bien avant la fin des matchs ; un état illisible (réseau) est traité comme absent.

- coupes nationales (décision du 11/12/2026) : `etat_coupes_nationales.json` (donnees-football, coupes_nationales.py --etat). Le Trophée des
  champions est TOUJOURS nommé ; la Coupe de France l'est à partir des 32es de finale (tous les clubs pros y entrent) et, aux tours 1 à 8,
  seulement si un club de Ligue 1 ou de Ligue 2 joue ce jour-là (`pro` : ids ESPN présents dans `fra.1` / `fra.2`, jamais par nom ; `pro`
  inconnu = nommée). Vérification de la publication : `coupes/<clé>/<édition>/index.json` publié, champ `termines` du jour. Jour sans état
  = jamais attendu (comme les internationales).

Règle (`decider`, fonction pure) : une compétition JOUÉE le jour J est prête si elle est complète (tous ses matchs terminés,
reportés exclus) et publiée, ou, restée partielle, à partir de 12 h UTC le lendemain (comme les soirées, soirees.limite_partiel).
Le push part quand TOUTES les compétitions jouées ce jour-là sont prêtes, une seule fois (`etat_notifications.json`). Tant que
l'état d'une famille n'est pas connu (pas encore de passage) et qu'on est avant 13 h UTC le lendemain, on attend ; au-delà, une
famille sans état est réputée sans match ce jour-là (journal [WARN] si le jour était un jour de coupe).

Commandes :
    python notification_jour.py --veille            # jours à notifier MAINTENANT d'après les fichiers PUBLIÉS (battement) : une date par ligne
    python notification_jour.py --date AAAA-MM-JJ   # décide avec les fichiers locaux + état publié des championnats, pousse, enregistre
    python notification_jour.py --test
"""

import argparse
import datetime as dt
import json
import os
import sys
import urllib.request
from typing import Any, Callable, Dict, List, Optional, Tuple

FICHIER = "etat_notifications.json"
GARDE_JOURS = 60
HEURE_LIMITE_PARTIEL = 12          # comme soirees.HEURE_LIMITE_PARTIEL
HEURE_ETAT_INCONNU = 13            # au-delà (lendemain, UTC), une famille sans état = aucun match ce jour-là
DEPOT_DONNEES = "https://camelbaggy.github.io/donnees-football/"
RAW_DONNEES = "https://raw.githubusercontent.com/Camelbaggy/donnees-football/main/"
RAW_COUPES = "https://raw.githubusercontent.com/Camelbaggy/coupes-europe/main/"
COUPES = ["ucl", "uel", "uecl"]
# Championnats notifiés (= ligues.PRINCIPAUX, ordre du message ; module non importé : la veille du battement ne lit que ce
# fichier) : big 5 + Ligue 2 (décision du 26/11/2026). Un championnat ajouté ensuite est secondaire : jamais dans le message.
LIGUES = ["fl1", "fl2", "pl", "liga", "sa", "bl"]
# Compétitions internationales (ordre du message : coupes d'Europe, clubs du monde, sélections, championnats)
CLUBS_MONDE = ["cdmc", "ci"]               # rangées avec les coupes d'Europe : toujours nommées quand elles sont jouées
SELECTIONS = ["cdm", "euro", "ldn"]        # nommées seulement si la France joue ou en phase finale (Euro, Coupe du monde)
COUPES_NATIONALES = ["cdf", "tdc"]          # Coupe de France, Trophée des champions (après les championnats dans le message)
TOURS_REGIONAUX = {"first-round", "second-round", "third-round", "fourth-round", "fifth-round", "sixth-round", "seventh-round",
                   "eighth-round"}   # = coupes_nationales.TOURS_REGIONAUX (contrôlé par --test) : tours 1 à 8 de la Coupe de France
COURT = {"cdf": "Coupe de France", "tdc": "Trophée des champions", "ucl": "LDC", "uel": "Ligue Europa", "uecl": "Ligue Conférence", "fl1": "Ligue 1", "fl2": "Ligue 2", "pl": "Premier League",
         "liga": "Liga", "sa": "Serie A", "bl": "Bundesliga", "cdm": "Coupe du monde", "euro": "Euro", "ldn": "Ligue des nations",
         "cdmc": "Coupe du monde des clubs", "ci": "Coupe intercontinentale"}


def _limite(jour: str, heure: int) -> dt.datetime:
    d = dt.date.fromisoformat(jour) + dt.timedelta(days=1)
    return dt.datetime(d.year, d.month, d.day, heure, tzinfo=dt.timezone.utc)


def jour_de_coupe(jour: str) -> bool:
    """Jours du calendrier des soirées (veille.sh) : mardi-jeudi, samedi en mai-juin."""
    d = dt.date.fromisoformat(jour)
    return 1 <= d.weekday() <= 3 or (d.weekday() == 5 and d.month in (5, 6))


def comps_internationales(e: Optional[Dict[str, Any]]) -> List[Tuple[str, Dict[str, Any]]]:
    """[(compétition, entrée d'état)] des compétitions internationales NOMMÉES ce jour-là, dans l'ordre du message : clubs du monde
    jouées ; sélections si la France joue ou en phase finale d'une compétition majeure. Les autres sont ignorées."""
    c = (e or {}).get("comps") or {}
    out = []
    for k in CLUBS_MONDE + SELECTIONS:
        l = c.get(k) or {}
        if (l.get("matchs") or 0) <= 0:
            continue
        if k in CLUBS_MONDE or l.get("france") or l.get("phase_finale"):
            out.append((k, l))
    return out


def comps_coupes_nationales(e: Optional[Dict[str, Any]]) -> List[Tuple[str, Dict[str, Any]]]:
    """[(coupe, entrée d'état)] des coupes nationales NOMMÉES ce jour-là : Trophée des champions toujours ; Coupe de France si un tour
    est au-delà du 8e (32es et suivants) ou si un club de Ligue 1 / 2 joue (`pro` vrai ou inconnu). Les autres jours : ignorée."""
    c = (e or {}).get("coupes") or {}
    out = []
    for k in COUPES_NATIONALES:
        l = c.get(k) or {}
        if (l.get("matchs") or 0) <= 0:
            continue
        if k == "tdc" or l.get("pro") is not False or any(t not in TOURS_REGIONAUX for t in l.get("tours") or []):
            out.append((k, l))
    return out


def titre_message(comps: List[str]) -> str:
    noms = [COURT[c] for c in COUPES + CLUBS_MONDE + SELECTIONS + LIGUES + COUPES_NATIONALES if c in comps]
    if not noms:
        return "Nouveaux résultats disponibles"
    liste = noms[0] if len(noms) == 1 else ", ".join(noms[:-1]) + " et " + noms[-1]
    return f"Nouveaux résultats disponibles en {liste}"


# ------------------------------------------------------------------------------
# Règle (pure)
# ------------------------------------------------------------------------------
def decider(jour: str, maintenant: dt.datetime, etat_soirees: Dict[str, Any], index_soirees: List[Dict[str, Any]],
            etat_ch: Dict[str, Any], publies: Optional[Dict[str, int]] = None,
            deja: Optional[Dict[str, Any]] = None, etat_int: Optional[Dict[str, Any]] = None,
            etat_cn: Optional[Dict[str, Any]] = None) -> Tuple[str, List[str], str]:
    """(action, compétitions jouées, raison) ; action = « notifier » | « attendre » | « rien ».
    `publies` : {ligue ou compétition internationale: matchs terminés comptés dans l'index PUBLIÉ du jour} (None = vérification
    non faite : ignorée). `deja` : état des notifications ({jour: {notifie: …}}). `etat_int` : etat_internationales.json ;
    jour absent = aucune compétition internationale (jamais attendue). `etat_cn` : etat_coupes_nationales.json, même principe."""
    if (deja or {}).get(jour, {}).get("notifie"):
        return "rien", [], f"{jour} : déjà notifié"
    partiel_ok = maintenant >= _limite(jour, HEURE_LIMITE_PARTIEL)
    inconnu_ok = maintenant >= _limite(jour, HEURE_ETAT_INCONNU)
    comps: List[str] = []
    attente: List[str] = []

    # Coupes
    s = (etat_soirees or {}).get(jour)
    if s is None:
        if jour_de_coupe(jour) and not inconnu_ok:
            attente.append("coupes : soirée pas encore traitée")
    elif s.get("statut") != "aucun_match" and (s.get("matchs") or 0) > 0:
        ligne = next((l for l in index_soirees or [] if l.get("date") == jour), {})
        jouees = [c for c in COUPES if c in (ligne.get("competitions") or {})] or ["ucl"]
        comps += jouees
        if not s.get("notifie"):
            attente.append(f"coupes : soirée {s.get('statut')} pas encore publiée et vérifiée")

    # Championnats
    e = (etat_ch or {}).get(jour)
    if e is None:
        if not inconnu_ok:
            attente.append("championnats : jour pas encore relevé")
    else:
        for lg in LIGUES:
            l = (e.get("ligues") or {}).get(lg) or {}
            if (l.get("matchs") or 0) <= 0:
                continue
            comps.append(lg)
            if l.get("statut") == "complet":
                if publies is not None and (publies.get(lg) or 0) < (l.get("termines") or 0):
                    attente.append(f"{COURT[lg]} : page publique pas encore à jour")
            elif not partiel_ok:
                attente.append(f"{COURT[lg]} : {l.get('termines', 0)}/{l.get('matchs')} terminé(s)")

    # Compétitions internationales : seulement celles qui sont nommées (France, phases finales, clubs du monde)
    for k, l in comps_internationales((etat_int or {}).get(jour)):
        comps.append(k)
        if l.get("statut") == "complet":
            if publies is not None and (publies.get(k) or 0) < (l.get("termines") or 0):
                attente.append(f"{COURT[k]} : page publique pas encore à jour")
        elif not partiel_ok:
            attente.append(f"{COURT[k]} : {l.get('termines', 0)}/{l.get('matchs')} terminé(s)")

    # Coupes nationales : seulement celles qui sont nommées (voir comps_coupes_nationales)
    for k, l in comps_coupes_nationales((etat_cn or {}).get(jour)):
        comps.append(k)
        if l.get("statut") == "complet":
            if publies is not None and (publies.get(k) or 0) < (l.get("termines") or 0):
                attente.append(f"{COURT[k]} : page publique pas encore à jour")
        elif not partiel_ok:
            attente.append(f"{COURT[k]} : {l.get('termines', 0)}/{l.get('matchs')} terminé(s)")

    if not comps:
        return ("attendre" if attente else "rien"), [], f"{jour} : " + ("; ".join(attente) if attente else "aucun match")
    if attente:
        return "attendre", comps, f"{jour} : " + "; ".join(attente)
    return "notifier", comps, f"{jour} : prêt ({', '.join(COURT[c] for c in comps)})"


MISE_EN_SERVICE = "2026-11-25"   # premier jour de la notification commune (avant : une notification par soirée, déjà envoyée)


def jours_candidats(maintenant: dt.datetime) -> List[str]:
    """Aujourd'hui et les deux jours précédents (UTC), jamais avant la mise en service."""
    return [j for j in ((maintenant.date() - dt.timedelta(days=k)).isoformat() for k in (2, 1, 0)) if j >= MISE_EN_SERVICE]


# ------------------------------------------------------------------------------
# Entrées / sorties
# ------------------------------------------------------------------------------
def fetch_json(url: str) -> Optional[Any]:
    sep = "&" if "?" in url else "?"
    try:
        req = urllib.request.Request(f"{url}{sep}t={int(dt.datetime.now().timestamp())}",
                                     headers={"User-Agent": "coupes-europe-notification", "Cache-Control": "no-cache"})
        with urllib.request.urlopen(req, timeout=20) as r:
            return json.loads(r.read().decode("utf-8"))
    except Exception as e:
        print(f"[WARN] lecture impossible : {url} ({e})", file=sys.stderr)
        return None


def _lire(chemin: str, defaut: Any) -> Any:
    try:
        with open(chemin, encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return defaut


def saison_de(jour: str) -> str:
    d = dt.date.fromisoformat(jour)
    a = d.year if d.month >= 7 else d.year - 1
    return f"{a}-{str(a + 1)[2:]}"


def publies_ligues(jour: str, etat_ch: Dict[str, Any], fetch: Callable[[str], Any] = fetch_json) -> Dict[str, int]:
    """Matchs terminés du jour dans l'index PUBLIÉ (GitHub Pages) de chaque championnat joué ce jour-là."""
    out: Dict[str, int] = {}
    for lg, l in ((etat_ch.get(jour) or {}).get("ligues") or {}).items():
        if (l.get("matchs") or 0) <= 0:
            continue
        idx = fetch(f"{DEPOT_DONNEES}championnats/{lg}/{saison_de(jour)}/index.json") or []
        out[lg] = next((int(x.get("termines") or 0) for x in idx if x.get("date") == jour), 0)
    return out


def publies_internationales(jour: str, etat_int: Dict[str, Any], fetch: Callable[[str], Any] = fetch_json) -> Dict[str, int]:
    """Matchs terminés du jour dans l'index PUBLIÉ (GitHub Pages) de chaque compétition internationale nommée ce jour-là."""
    out: Dict[str, int] = {}
    for k, l in comps_internationales((etat_int or {}).get(jour)):
        if not l.get("edition"):
            continue
        idx = fetch(f"{DEPOT_DONNEES}internationales/{k}/{l['edition']}/index.json") or []
        out[k] = next((int(x.get("termines") or 0) for x in idx if x.get("date") == jour), 0)
    return out


def publies_coupes_nationales(jour: str, etat_cn: Dict[str, Any], fetch: Callable[[str], Any] = fetch_json) -> Dict[str, int]:
    """Matchs terminés du jour dans l'index PUBLIÉ (GitHub Pages) de chaque coupe nationale nommée ce jour-là."""
    out: Dict[str, int] = {}
    for k, l in comps_coupes_nationales((etat_cn or {}).get(jour)):
        if not l.get("edition"):
            continue
        idx = fetch(f"{DEPOT_DONNEES}coupes/{k}/{l['edition']}/index.json") or []
        out[k] = next((int(x.get("termines") or 0) for x in idx if x.get("date") == jour), 0)
    return out


def enregistrer(etat: Dict[str, Any], jour: str, comps: List[str], maintenant: dt.datetime, chemin: str = FICHIER) -> None:
    etat[jour] = {"notifie": True, "competitions": comps, "maj": maintenant.strftime("%Y-%m-%dT%H:%M:%SZ")}
    limite = (maintenant.date() - dt.timedelta(days=GARDE_JOURS)).isoformat()
    for j in [j for j in etat if j < limite]:
        del etat[j]
    tmp = chemin + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(dict(sorted(etat.items())), f, ensure_ascii=False, indent=1)
    os.replace(tmp, chemin)


def envoyer_push(comps: List[str]) -> bool:
    import notify
    payload = {"topic": notify.NTFY_TOPIC, "title": "Nouveaux résultats disponibles", "message": titre_message(comps),
               "tags": ["soccer"]}
    url = notify.DASHBOARD_URL
    if url:
        payload["click"] = url
        payload["actions"] = [{"action": "view", "label": "Voir les résultats", "url": url, "clear": True}]
    if not notify.NTFY_TOPIC:
        print("[INFO] NTFY_TOPIC non défini. Simulation du push :")
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return False
    return notify._poster(payload)


def _emit_day_webhooks(jour: str, comps: List[str]) -> bool:
    """Émet un événement Sport Hub `fulltime` par compétition terminée dans `comps` (non-bloquant)."""
    try:
        import notify
        events = []
        for comp_code in comps or []:
            comp = (comp_code or "").strip().lower()
            if not comp:
                continue
            comp_label = COURT.get(comp, comp.upper())
            events.append(
                notify.build_football_webhook_event(
                    event_key=f"foot:{comp}:{jour}:fulltime",
                    event_type="fulltime",
                    title=f"Nouveaux résultats disponibles en {comp_label}",
                    body=f"Les résultats du {jour} en {comp_label} sont disponibles.",
                    spoiler_safe_title=f"Résultats du jour ({comp_label})",
                    spoiler_safe_body=f"Les matchs du {jour} en {comp_label} sont terminés.",
                    match_id="",
                    competition=comp,
                    phase="poules",
                )
            )
        return notify.send_app_webhooks(events)
    except Exception as e:
        print(f"[WEBHOOK] Erreur non-bloquante (notification_jour) : {e}")
        return False


def notifier(jour: str, maintenant: Optional[dt.datetime] = None, fetch: Callable[[str], Any] = fetch_json,
             envoyer: Optional[Callable[[List[str]], bool]] = None, topic: Optional[str] = None,
             etat_soirees: Optional[Dict[str, Any]] = None, chemin: str = FICHIER) -> int:
    """Décide pour le jour `jour` (fichiers locaux des coupes + état publié des championnats), pousse si tout est prêt,
    enregistre. Retourne 0 (notifié, rien à faire ou en attente) ou 1 (push en échec)."""
    import notify
    maintenant = maintenant or dt.datetime.now(dt.timezone.utc)
    envoyer = envoyer or envoyer_push
    topic = notify.NTFY_TOPIC if topic is None else topic
    deja = _lire(chemin, {})
    es = etat_soirees if etat_soirees is not None else _lire("etat_soirees.json", {})
    idx = _lire("soirees/index.json", [])
    ech = fetch(RAW_DONNEES + "etat_championnats.json")
    if ech is None:
        ech = {}
        print("[WARN] etat_championnats.json illisible : championnats réputés sans état")
    ei = fetch(RAW_DONNEES + "etat_internationales.json")
    if ei is None:   # fichier absent (avant le premier jour de match) ou panne : jamais attendu, jamais bloquant
        ei = {}
        print("[WARN] etat_internationales.json illisible : compétitions internationales réputées sans état")
    ecn = fetch(RAW_DONNEES + "etat_coupes_nationales.json")
    if ecn is None:   # absent (avant le premier jour) ou panne : jamais attendu, jamais bloquant
        ecn = {}
        print("[WARN] etat_coupes_nationales.json illisible : coupes nationales réputées sans état")
    publies = {**publies_ligues(jour, ech, fetch), **publies_internationales(jour, ei, fetch),
               **publies_coupes_nationales(jour, ecn, fetch)}
    action, comps, raison = decider(jour, maintenant, es, idx, ech, publies, deja, ei, ecn)
    print(f"[NOTIFICATION] {raison}")
    if action != "notifier":
        return 0
    ok = envoyer(comps)
    if not ok and topic:
        print("[ERREUR] Échec de l'envoi ntfy : le jour reste non notifié (le battement retentera).")
        return 1
    _emit_day_webhooks(jour, comps)
    enregistrer(deja, jour, comps, maintenant, chemin)
    print(f"[OK] {jour} notifié : « {titre_message(comps)} »")
    return 0


def veille(maintenant: Optional[dt.datetime] = None, fetch: Callable[[str], Any] = fetch_json) -> List[str]:
    """Jours à notifier maintenant d'après les fichiers PUBLIÉS (lecture seule) ; le workflow notification_jour.yml refait
    la décision complète avant de pousser."""
    maintenant = maintenant or dt.datetime.now(dt.timezone.utc)
    es = fetch(RAW_COUPES + "etat_soirees.json")
    deja = fetch(RAW_COUPES + FICHIER) or {}
    idx = fetch(RAW_COUPES + "soirees/index.json") or []
    ech = fetch(RAW_DONNEES + "etat_championnats.json")
    if es is None or ech is None:
        print("[VEILLE-NOTIF] état illisible : rien à faire", file=sys.stderr)
        return []
    ei = fetch(RAW_DONNEES + "etat_internationales.json") or {}
    ecn = fetch(RAW_DONNEES + "etat_coupes_nationales.json") or {}
    out = []
    for j in jours_candidats(maintenant):
        action, comps, raison = decider(j, maintenant, es, idx, ech, None, deja, ei, ecn)
        print(f"[VEILLE-NOTIF] {raison}", file=sys.stderr)   # stdout = les seules dates à notifier
        if action == "notifier":
            out.append(j)
    return out


# ------------------------------------------------------------------------------
# Tests (sans réseau)
# ------------------------------------------------------------------------------
def _test() -> None:
    J = "2026-11-24"   # mardi
    soir = dt.datetime(2026, 11, 24, 23, 30, tzinfo=dt.timezone.utc)
    lendemain = dt.datetime(2026, 11, 25, 12, 30, tzinfo=dt.timezone.utc)
    idx = [{"date": J, "competitions": {"ucl": {"matchs": 9}}}]
    coupe_ok = {J: {"statut": "complet", "notifie": True, "matchs": 9, "termines": 9}}
    coupe_att = {J: {"statut": "complet", "notifie": False, "matchs": 9, "termines": 9}}
    ch_vide = {J: {"ligues": {}}}
    ch_l1 = {J: {"ligues": {"fl1": {"statut": "complet", "matchs": 1, "termines": 1}}}}
    ch_l1_part = {J: {"ligues": {"fl1": {"statut": "partiel", "matchs": 2, "termines": 1}}}}
    # coupes seules, remises : notifier
    a, c, _ = decider(J, soir, coupe_ok, idx, ch_vide)
    assert a == "notifier" and c == ["ucl"], (a, c)
    # coupes pas encore remises : attendre
    assert decider(J, soir, coupe_att, idx, ch_vide)[0] == "attendre"
    # coupes + Ligue 1 complète et publiée : un seul push, deux compétitions
    a, c, _ = decider(J, soir, coupe_ok, idx, ch_l1, {"fl1": 1})
    assert a == "notifier" and c == ["ucl", "fl1"], (a, c)
    assert titre_message(c) == "Nouveaux résultats disponibles en LDC et Ligue 1"
    # Ligue 1 pas encore publiée sur la page : attendre
    assert decider(J, soir, coupe_ok, idx, ch_l1, {"fl1": 0})[0] == "attendre"
    # Ligue 1 partielle : attendre le soir, notifier le lendemain à 12 h UTC
    assert decider(J, soir, coupe_ok, idx, ch_l1_part)[0] == "attendre"
    assert decider(J, lendemain, coupe_ok, idx, ch_l1_part)[0] == "notifier"
    # état des championnats inconnu : attendre jusqu'au lendemain 13 h, puis coupes seules
    assert decider(J, soir, coupe_ok, idx, {})[0] == "attendre"
    a, c, _ = decider(J, dt.datetime(2026, 11, 25, 13, 5, tzinfo=dt.timezone.utc), coupe_ok, idx, {})
    assert a == "notifier" and c == ["ucl"]
    # samedi sans coupe : Ligue 1 seule, l'état des coupes absent n'est pas attendu
    S = "2026-11-21"
    a, c, _ = decider(S, dt.datetime(2026, 11, 21, 23, 0, tzinfo=dt.timezone.utc), {}, [],
                      {S: {"ligues": {"fl1": {"statut": "complet", "matchs": 5, "termines": 5},
                                      "pl": {"statut": "complet", "matchs": 7, "termines": 7}}}})
    assert a == "notifier" and c == ["fl1", "pl"], (a, c)
    assert titre_message(["fl1", "pl", "bl"]) == "Nouveaux résultats disponibles en Ligue 1, Premier League et Bundesliga"
    assert titre_message(["fl2", "ucl", "fl1"]) == "Nouveaux résultats disponibles en LDC, Ligue 1 et Ligue 2"
    assert titre_message(["fl1", "xx"]) == "Nouveaux résultats disponibles en Ligue 1"      # secondaire : jamais nommé
    import ligues as _lg
    assert sorted(LIGUES) == sorted(_lg.PRINCIPAUX), "notification_jour.LIGUES doit égaler ligues.PRINCIPAUX"
    # aucun match nulle part : rien ; déjà notifié : rien
    assert decider(S, dt.datetime(2026, 11, 21, 23, 0, tzinfo=dt.timezone.utc), {}, [], {S: {"ligues": {}}})[0] == "rien"
    assert decider(J, soir, coupe_ok, idx, ch_vide, None, {J: {"notifie": True}})[0] == "rien"
    # soirée sans match + championnat : seulement le championnat
    a, c, _ = decider(J, soir, {J: {"statut": "aucun_match", "matchs": 0}}, [], ch_l1, {"fl1": 1})
    assert a == "notifier" and c == ["fl1"]

    # --- compétitions internationales (décision du 26/11/2026) ---
    def ei(**comps):
        return {J: {"statut": "complet", "comps": comps}}

    def ic(statut="complet", matchs=1, termines=1, france=False, phase_finale=False, edition=2027):
        return {"edition": edition, "statut": statut, "matchs": matchs, "termines": termines, "france": france,
                "phase_finale": phase_finale}
    ch_none: Dict[str, Any] = {J: {"ligues": {}}}
    coupes_none = {J: {"statut": "aucun_match", "matchs": 0}}
    # Ligue des nations avec la France : nommée, avec la Ligue 1 ; l'ordre : sélections avant championnats
    a, c, _ = decider(J, soir, coupes_none, [], ch_l1, {"fl1": 1, "ldn": 8}, None, ei(ldn=ic(matchs=8, termines=8, france=True)))
    assert a == "notifier" and sorted(c) == ["fl1", "ldn"], (a, c)
    assert titre_message(c) == "Nouveaux résultats disponibles en Ligue des nations et Ligue 1"
    # Ligue des nations sans la France : ignorée (ne bloque pas, ne déclenche pas)
    assert decider(J, soir, coupes_none, [], ch_none, {}, None, ei(ldn=ic(statut="partiel", matchs=8, termines=2)))[0] == "rien"
    a, c, _ = decider(J, soir, coupe_ok, idx, ch_none, {}, None, ei(ldn=ic(statut="partiel", matchs=8, termines=2)))
    assert a == "notifier" and c == ["ucl"], (a, c)
    # Phase de groupes de la Coupe du monde sans la France : nommée ; éliminatoires sans la France : ignorés
    a, c, _ = decider(J, soir, coupes_none, [], ch_none, {"cdm": 3}, None, ei(cdm=ic(matchs=3, termines=3, phase_finale=True, edition=2026)))
    assert a == "notifier" and c == ["cdm"] and titre_message(c) == "Nouveaux résultats disponibles en Coupe du monde"
    assert decider(J, soir, coupes_none, [], ch_none, {}, None, ei(cdm=ic(matchs=6, termines=6, edition=2030)))[0] == "rien"
    # Euro : phase finale nommée ; Coupe intercontinentale et Coupe du monde des clubs : toujours, rangées avec les coupes d'Europe
    assert decider(J, soir, coupes_none, [], ch_none, {"euro": 2}, None, ei(euro=ic(matchs=2, termines=2, phase_finale=True)))[2].endswith("(Euro)")
    a, c, _ = decider(J, soir, coupe_ok, idx, ch_l1, {"fl1": 1, "ci": 1}, None, ei(ci=ic(matchs=1, termines=1, edition=2026)))
    assert a == "notifier" and sorted(c) == ["ci", "fl1", "ucl"], (a, c)
    assert titre_message(c) == "Nouveaux résultats disponibles en LDC, Coupe intercontinentale et Ligue 1"
    assert titre_message(["fl1", "cdmc", "ldn", "uel", "ci", "cdm"]) == ("Nouveaux résultats disponibles en Ligue Europa, "
        "Coupe du monde des clubs, Coupe intercontinentale, Coupe du monde, Ligue des nations et Ligue 1")
    a, c, _ = decider(J, soir, coupes_none, [], ch_none, {"cdmc": 1}, None, ei(cdmc=ic(matchs=1, termines=1, edition=2025)))
    assert a == "notifier" and c == ["cdmc"]
    # État partiel : attendre le soir, accepté à partir de 12 h UTC le lendemain ; état complet pas encore publié : attendre
    part = ei(ldn=ic(statut="partiel", matchs=3, termines=2, france=True))
    assert decider(J, soir, coupes_none, [], ch_none, {}, None, part)[0] == "attendre"
    assert decider(J, lendemain, coupes_none, [], ch_none, {}, None, part)[0] == "notifier"
    assert decider(J, soir, coupes_none, [], ch_none, {"ldn": 2}, None, ei(ldn=ic(matchs=3, termines=3, france=True)))[0] == "attendre"
    assert decider(J, soir, coupes_none, [], ch_none, None, None, ei(ldn=ic(matchs=3, termines=3, france=True)))[0] == "notifier"
    # Jour sans état international : jamais attendu ; jour déjà notifié : rien
    assert decider(J, soir, coupe_ok, idx, ch_none, {}, None, {})[0] == "notifier"
    assert decider(J, soir, coupes_none, [], ch_none, {"ldn": 3}, {J: {"notifie": True}},
                   ei(ldn=ic(matchs=3, termines=3, france=True)))[0] == "rien"

    # --- coupes nationales (décision du 11/12/2026) ---
    def cn(**coupes):
        return {J: {"statut": "complet", "coupes": coupes}}

    def cc(tours, pro, statut="complet", matchs=5, termines=5, edition="2026-27"):
        return {"edition": edition, "statut": statut, "matchs": matchs, "termines": termines, "tours": tours, "pro": pro}
    # 7e tour sans club pro : ignoré (ne bloque ni ne déclenche) ; avec un club de Ligue 2 : nommée
    assert decider(J, soir, coupes_none, [], ch_none, {}, None, {}, cn(cdf=cc(["seventh-round"], False)))[0] == "rien"
    a, c, _ = decider(J, soir, coupe_ok, idx, ch_none, {}, None, {}, cn(cdf=cc(["seventh-round"], False, "partiel", 91, 10)))
    assert a == "notifier" and c == ["ucl"], (a, c)
    a, c, _ = decider(J, soir, coupes_none, [], ch_none, {"cdf": 5}, None, {}, cn(cdf=cc(["eighth-round"], True)))
    assert a == "notifier" and c == ["cdf"] and titre_message(c) == "Nouveaux résultats disponibles en Coupe de France"
    # pro inconnu (None) = nommée ; 32es : toujours, même si `pro` est faux ; mélange de tours : nommée dès qu'un tour est au-delà du 8e
    assert decider(J, soir, coupes_none, [], ch_none, {"cdf": 5}, None, {}, cn(cdf=cc(["seventh-round"], None)))[0] == "notifier"
    assert decider(J, soir, coupes_none, [], ch_none, {"cdf": 5}, None, {}, cn(cdf=cc(["round-of-64"], False)))[0] == "notifier"
    assert decider(J, soir, coupes_none, [], ch_none, {"cdf": 5}, None, {}, cn(cdf=cc(["eighth-round", "round-of-64"], False)))[0] == "notifier"
    # partiel : attendre le soir, accepté à 12 h UTC le lendemain ; complet pas encore publié : attendre
    part_cn = cn(cdf=cc(["round-of-64"], True, "partiel", 16, 12))
    assert decider(J, soir, coupes_none, [], ch_none, {}, None, {}, part_cn)[0] == "attendre"
    assert decider(J, lendemain, coupes_none, [], ch_none, {}, None, {}, part_cn)[0] == "notifier"
    assert decider(J, soir, coupes_none, [], ch_none, {"cdf": 3}, None, {}, cn(cdf=cc(["round-of-64"], True)))[0] == "attendre"
    # Trophée des champions : toujours nommé, avec la Ligue 1 ; ordre du message : Ligue 1 puis coupes nationales
    a, c, _ = decider(J, soir, coupes_none, [], ch_l1, {"fl1": 1, "tdc": 1}, None, {}, cn(tdc=cc(["2026-french-super-cup"], False, matchs=1, termines=1, edition="2026")))
    assert a == "notifier" and sorted(c) == ["fl1", "tdc"], (a, c)
    assert titre_message(["tdc", "fl1", "cdf", "ucl"]) == "Nouveaux résultats disponibles en LDC, Ligue 1, Coupe de France et Trophée des champions"
    # jour sans état de coupes nationales : jamais attendu
    assert decider(J, soir, coupe_ok, idx, ch_none, {}, None, {}, {})[0] == "notifier"
    # publication vérifiée : coupes/<clé>/<édition>/index.json, champ `termines` du jour
    vus_cn: List[str] = []
    def f_cn(url: str) -> Any:
        vus_cn.append(url)
        return [{"date": J, "termines": 4}, {"date": "2026-11-12", "termines": 9}]
    assert publies_coupes_nationales(J, cn(cdf=cc(["round-of-64"], True), tdc=cc([], None, edition="2026")), f_cn) == {"cdf": 4, "tdc": 4}
    assert vus_cn == [DEPOT_DONNEES + "coupes/cdf/2026-27/index.json", DEPOT_DONNEES + "coupes/tdc/2026/index.json"], vus_cn
    import coupes_nationales as _cn
    assert TOURS_REGIONAUX == _cn.TOURS_REGIONAUX and COUPES_NATIONALES == list(_cn.COUPES_FR), "constantes à garder alignées"

    # publication vérifiée sur l'index publié de l'édition : internationales/<comp>/<édition>/index.json, champ `termines` du jour
    vus: List[str] = []
    def f_idx(url: str) -> Any:
        vus.append(url)
        return [{"date": J, "termines": 8}, {"date": "2026-11-12", "termines": 3}]
    assert publies_internationales(J, ei(ldn=ic(matchs=8, termines=8, france=True), cdm=ic(matchs=2, termines=2)), f_idx) == {"ldn": 8}
    assert vus == [DEPOT_DONNEES + "internationales/ldn/2027/index.json"]

    # notifier() : push unique, enregistré ; échec du push = code 1, rien d'enregistré
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        chemin = os.path.join(d, "n.json")
        envois: List[List[str]] = []
        fetch = lambda url: (ch_l1 if url.endswith("etat_championnats.json") else  # noqa: E731
                             [{"date": J, "termines": 1}] if url.endswith("index.json") else None)
        k = dict(maintenant=soir, fetch=fetch, etat_soirees=coupe_ok, chemin=chemin, topic="t")
        cwd = os.getcwd()
        os.chdir(d)
        try:
            os.makedirs("soirees")
            with open("soirees/index.json", "w") as f:
                json.dump(idx, f)
            assert notifier(J, envoyer=lambda c: envois.append(c) or True, **k) == 0
            assert envois == [["ucl", "fl1"]] and _lire(chemin, {})[J]["notifie"] is True
            assert notifier(J, envoyer=lambda c: envois.append(c) or True, **k) == 0 and len(envois) == 1
            os.remove(chemin)
            assert notifier(J, envoyer=lambda c: False, **k) == 1 and not os.path.exists(chemin)
            # simulation (sans topic) : marqué quand même (sinon le battement relancerait sans fin)
            assert notifier(J, envoyer=lambda c: False, **dict(k, topic="")) == 0 and _lire(chemin, {})[J]["notifie"]
        finally:
            os.chdir(cwd)
    print("[OK] notification_jour : tests passés")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Notification commune du jour (coupes + championnats)")
    ap.add_argument("--date")
    ap.add_argument("--veille", action="store_true")
    ap.add_argument("--test", action="store_true")
    a = ap.parse_args()
    if a.test:
        _test()
    elif a.veille:
        for j in veille():
            print(j)
    elif a.date:
        sys.exit(notifier(a.date))
    else:
        ap.print_help()
