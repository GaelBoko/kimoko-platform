# RCT-E5-06 — Archiver plusieurs pages depuis l'atelier

| | |
|---|---|
| Tâche | E5.9 (archivage groupé) |
| Version minimale | Front avec l'archivage groupé ; images `web` et `api` reconstruites, base migrée (`make dev`) |
| Durée | ~15 min |
| Règles vérifiées | P3, H-07, INV-1 (affichage), INV-2, INV-11, ADR 0036 |

## Objectif

Choisir plusieurs pages dans l'atelier, relire leurs aperçus, les archiver en une fois, et comprendre ce qui s'est passé si l'archivage s'arrête.

## Prérequis

Compte auteur. Un document en construction avec quatre pages `P1` à `P4`, chacune avec un auteur et un bloc de texte sourcé, sauf `P2` dont le bloc n'a pas de source. Données fictives.

## Étapes

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 1 | Ouvrir le document, « Archiver plusieurs pages… » | Une case par page ; plus de flèches, de « Supprimer » ni d'ajout de page. | | |
| 2 | Cocher `P4`, `P2`, `P1` | « 3 pages choisies (20 au plus) ». | | |
| 3 | « Vérifier les 3 pages » | « Préparation de l'aperçu 1 sur 3… », puis `P2` signalée sans source ; pas de bouton d'archivage. | | |
| 4 | Sous `P2`, « Retirer du lot » | Deux pages prêtes, numéros en pointillés, dans l'ordre `P1`, `P4`. | | |
| 5 | Ouvrir un aperçu | Le PDF s'ouvre dans un nouvel onglet. | | |
| 6 | « Archiver définitivement 2 pages » sans cocher la case | Rien n'est archivé, un message demande de cocher. | | |
| 7 | Dans un second onglet, modifier `P4` ; cocher et archiver dans le premier | « 1 page archivée sur 2 » ; `P1` a son numéro en trait plein ; `P4` « Modifiée depuis son aperçu ». | | |
| 8 | « Reprendre avec la page restante », cocher, archiver | « 1 page archivée », numéro suivant celui de `P1`. | | |
| 9 | « Sceau et citation » | La page archivée s'ouvre avec son sceau. | | |
| 10 | Retour à l'atelier | Seules `P2` et `P3` restent, sans cases à cocher. | | |
| 11 | En contributeur invité, ouvrir le document ; puis, en auteur, avec `archiving.allow_bulk_archive` à `false` dans les paramètres de l'organisation | Pas de bouton « Archiver plusieurs pages… » dans les deux cas. | | |
| 12 | 375, 768, 1440 px, clair et sombre, au clavier seul | Pas de défilement horizontal ; le focus reste dans la fenêtre. | | |

## Limites connues

- L'écran limite le lot à 20 pages (l'API en accepte 50).
- Contrôlé dans Chrome le 13/12/2026 par script (pile d'audit avec stockage) : étapes 1 à 12, sans écart après correction du focus. Parcours à la main non joué.

## Remise en état

Une page archivée ne se supprime pas : `make reset-dev` pour repartir de zéro.

## Historique

| Date | Version | Testeur | Résultat | Remarques |
|---|---|---|---|---|
| 13/12/2026 | `0e7f23f` | Script Playwright (Claude) | OK, étapes 1 à 12 | Défauts trouvés puis corrigés : focus à l'ouverture et à la fermeture, noms accessibles des liens |
