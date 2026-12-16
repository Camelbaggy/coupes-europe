-- Réglages v2 (niveaux par règle) : phase et indications françaises des matchs suivis, résultats retenus pour le résumé groupé.

-- Phase du match (`knockout` = élimination directe ; vide = inconnue) et indications de l'agenda version 2 (1 / 0 ; vide = inconnu).
ALTER TABLE matchs_suivis ADD COLUMN phase TEXT;
ALTER TABLE matchs_suivis ADD COLUMN dom_fr INTEGER;
ALTER TABLE matchs_suivis ADD COLUMN ext_fr INTEGER;
ALTER TABLE matchs_suivis ADD COLUMN sel INTEGER;

-- Résultats retenus pour le résumé « Nouveaux résultats » d'un appareil. Clé primaire = anti-doublon : un match n'entre qu'UNE fois dans un résumé de
-- l'appareil. `envoye_le` vide = en attente ; renseigné = déjà parti (gardé 3 jours puis purgé, pour que le match ne puisse pas y rentrer deux fois).
CREATE TABLE resume_attente (
  appareil_id TEXT NOT NULL REFERENCES appareils(id) ON DELETE CASCADE,
  comp        TEXT NOT NULL,
  match_id    TEXT NOT NULL,
  dom_nom     TEXT NOT NULL,
  ext_nom     TEXT NOT NULL,
  score_dom   INTEGER NOT NULL,
  score_ext   INTEGER NOT NULL,
  tab_dom     INTEGER,
  tab_ext     INTEGER,
  fin_le      INTEGER NOT NULL,             -- minute où la fin du match a été vue
  envoye_le   INTEGER,
  PRIMARY KEY (appareil_id, comp, match_id)
);
CREATE INDEX resume_attente_etat ON resume_attente(envoye_le, appareil_id);
