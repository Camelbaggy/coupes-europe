-- Comptes (étape 4, connexion Google) : données synchronisées entre les appareils d'une même personne.
-- On ne garde que l'identifiant Firebase (`uid` = `sub` du jeton) et l'adresse e-mail (pour l'afficher). `appareils.compte_uid` existe depuis 0001.
CREATE TABLE comptes (
  uid         TEXT PRIMARY KEY,
  email       TEXT,
  donnees     TEXT NOT NULL,                 -- JSON validé par src/compte.js (favoris, notifs, réglages v2, affichage)
  maj_client  INTEGER NOT NULL,              -- horodatage de la dernière modification (horloge de l'appareil) : « dernier écrit gagne »
  maj_le      INTEGER NOT NULL,              -- réception par le serveur
  cree_le     INTEGER NOT NULL
);
