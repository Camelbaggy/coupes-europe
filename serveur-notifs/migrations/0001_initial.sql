-- Serveur de notifications : schéma initial (D1 / SQLite). Les dates sont des millisecondes Unix (UTC).

-- Appareils Android enregistrés. Le secret d'appareil n'est jamais stocké en clair (SHA-256 hexadécimal).
CREATE TABLE appareils (
  id          TEXT PRIMARY KEY,
  secret_hash TEXT NOT NULL,
  jeton_fcm   TEXT NOT NULL UNIQUE,
  compte_uid  TEXT,                          -- étape 4 : identifiant Firebase Auth, vide tant que l'appareil est anonyme
  plateforme  TEXT NOT NULL DEFAULT 'android',
  version_appli TEXT,
  cree_le     INTEGER NOT NULL,
  maj_le      INTEGER NOT NULL,
  actif_le    INTEGER NOT NULL
);
CREATE INDEX appareils_compte ON appareils(compte_uid);

-- Réglages par appareil (JSON validé par src/reglages.js, version du modèle dans `version`).
CREATE TABLE reglages (
  appareil_id TEXT PRIMARY KEY REFERENCES appareils(id) ON DELETE CASCADE,
  version     INTEGER NOT NULL,
  json        TEXT NOT NULL,
  maj_le      INTEGER NOT NULL
);

-- Compétitions à relever pour chaque appareil (dérivées des réglages : compétitions, indications des équipes et joueurs, option française).
CREATE TABLE abonnements_comp (
  appareil_id TEXT NOT NULL REFERENCES appareils(id) ON DELETE CASCADE,
  competition TEXT NOT NULL,
  PRIMARY KEY (appareil_id, competition)
);
CREATE INDEX abonnements_competition ON abonnements_comp(competition);

-- Dernier état connu de chaque match relevé (anti-doublon : `notifies`, `buts`, `rouges` listent ce qui est déjà traité).
CREATE TABLE matchs_suivis (
  comp        TEXT NOT NULL,
  id          TEXT NOT NULL,
  jour        TEXT NOT NULL,                 -- jour de Paris du coup d'envoi (AAAA-MM-JJ)
  debut       INTEGER NOT NULL,
  statut      TEXT NOT NULL,                 -- pre | in | post
  nom_statut  TEXT,
  dom_id      TEXT, ext_id TEXT, dom_nom TEXT, ext_nom TEXT, dom_abbr TEXT, ext_abbr TEXT,
  score_dom   INTEGER NOT NULL DEFAULT 0,
  score_ext   INTEGER NOT NULL DEFAULT 0,
  tab_dom     INTEGER, tab_ext INTEGER,
  notifies    TEXT NOT NULL DEFAULT '[]',    -- clés d'événements de match déjà décidées (rappel, ko, mt, fin, compo)
  buts        TEXT NOT NULL DEFAULT '[]',    -- clés des buts déjà décidés
  rouges      TEXT NOT NULL DEFAULT '[]',    -- clés des cartons rouges déjà décidés
  buts_generiques INTEGER NOT NULL DEFAULT 0,-- buts annoncés sans détail (le détail arrivé ensuite est absorbé sans renvoi)
  attente_depuis INTEGER,                    -- première minute où le score a dépassé les buts détaillés
  compo_essai INTEGER,                       -- dernier essai de lecture des compositions
  maj_le      INTEGER NOT NULL,
  PRIMARY KEY (comp, id)
);
CREATE INDEX matchs_suivis_jour ON matchs_suivis(jour, statut);

-- Cadence de relevé de chaque compétition.
CREATE TABLE competitions_etat (
  comp           TEXT PRIMARY KEY,
  prochain_releve INTEGER NOT NULL DEFAULT 0,
  dernier_releve INTEGER NOT NULL DEFAULT 0,
  en_direct      INTEGER NOT NULL DEFAULT 0,
  erreurs        INTEGER NOT NULL DEFAULT 0
);

-- File d'envoi : une ligne par notification décidée (`cle` unique par appareil = dernier garde-fou contre le doublon).
CREATE TABLE envois (
  id          INTEGER PRIMARY KEY AUTOINCREMENT,
  appareil_id TEXT NOT NULL REFERENCES appareils(id) ON DELETE CASCADE,
  cle         TEXT NOT NULL,
  prio        INTEGER NOT NULL DEFAULT 1,    -- 0 = but / résultat, 1 = le reste
  titre       TEXT NOT NULL,
  corps       TEXT NOT NULL,
  data        TEXT NOT NULL,                 -- JSON (valeurs en chaînes, pour FCM)
  cree_le     INTEGER NOT NULL,
  essais      INTEGER NOT NULL DEFAULT 0,
  etat        TEXT NOT NULL DEFAULT 'attente', -- attente | envoye | abandon
  fini_le     INTEGER,
  UNIQUE (appareil_id, cle)
);
CREATE INDEX envois_attente ON envois(etat, prio, id);

-- Valeurs de référence relues rarement (clubs français, correspondances prouvées) et jeton OAuth FCM.
CREATE TABLE cache_ref (
  cle  TEXT PRIMARY KEY,
  json TEXT NOT NULL,
  maj_le INTEGER NOT NULL
);

-- Journal court (purgé après 3 jours).
CREATE TABLE journal (
  id    INTEGER PRIMARY KEY AUTOINCREMENT,
  t     INTEGER NOT NULL,
  niveau TEXT NOT NULL,
  msg   TEXT NOT NULL
);
CREATE INDEX journal_t ON journal(t);
