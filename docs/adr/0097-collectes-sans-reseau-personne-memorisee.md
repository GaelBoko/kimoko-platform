# 0097 — Collectes sans réseau : l'appareil retient la dernière personne connectée

- Statut : proposé
- Date : 28/12/2026
- Tâche : E14.2a
- Règles concernées : SEC-17, INV-4, INV-5, DOM-15, H-24

## Contexte

Depuis E14.1b, l'application ouverte sans réseau n'affiche que l'écran « Pas de réseau » : la session est gardée en mémoire seulement. La collecte sur le terrain (parcours P11) doit pourtant être possible sans réseau.

## Décision

- L'appareil retient l'identifiant et l'organisation active de la dernière personne connectée, jamais un jeton. Cette personne pourra ouvrir ses collectes sans réseau (écran d'E14.2b).
- Les collectes sont des documents nouveaux, rangés par personne et organisation dans une base locale (Dexie). Une autre personne n'en voit aucune.
- La déconnexion efface tout ce que l'appareil garde. S'il reste des collectes non envoyées, y compris celles d'une autre personne, un avertissement le dit avant : « Revenir » ou « Effacer et se déconnecter ».
- Une session expirée n'efface rien.
- Les documents envoyés sont supprimés de l'appareil après 7 jours (SEC-17).
- `fake-indexeddb` est ajouté en dépendance de test seulement.

## Options écartées

- Garder un jeton sur l'appareil : interdit (`ARCHITECTURE.md` §16.2).
- Garder les collectes des autres personnes à la déconnexion : contraire à la purge complète de `SECURITY_MODEL.md` §16.
- Modifier sans réseau un brouillon du serveur : écarté pour E14.2.

## Conséquences (code, données, migration, réversibilité)

- Sans réseau, l'identité affichée n'est pas vérifiée : qui tient l'appareil déverrouillé lit les collectes de la dernière personne connectée. Rien d'irréversible n'est possible hors connexion.
- Les collectes ne sont pas chiffrées par l'application sur l'appareil.
- La personne qui se déconnecte peut effacer les collectes non envoyées d'une autre, après avertissement.
- Aucune migration côté serveur. L'envoi (`/sync/drafts`) vient avec E14.3.
