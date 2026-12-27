# RCT-E12-03 — Consulter les publications

| | |
|---|---|
| Tâche | E12.1c1 |
| Version minimale | `main` après fusion d'E12.1c1 |
| Durée | ~40 min |
| Règles vérifiées | R17, INV-4, INV-5, INV-9, H-21, API-03, ADR 0085 |

## Objectif

Vérifier la lecture des publications : liste filtrée et paginée, détail avec `ETag` et lien public, historique chronologique, motif réservé à ceux qui ont `publication.authorize`, `404` pour un document non lisible ou une autre organisation.

## Prérequis

- `make dev`, `make migrate` et `make seed`.
- Ben (auteur), un autre auteur de la même organisation (Awa), Dieudonné (archiviste), Chloé (`org_admin`), un membre d'une autre organisation.
- Au moins trois publications de Ben : une `published`, une `suspended` (motif « Signalement à vérifier avant de poursuivre la diffusion. »), une `withdrawn` (motif de retrait valide) ; un document de Ben non lisible par Awa (brouillon). `PUB`, `PUB_S`, `PUB_W` : leurs identifiants.
- `API=https://api.kimoko.localhost/api/v1` (`curl -k` si besoin), jeton de chaque personne, en-tête `X-Organization-Id`. Dieudonné (archiviste) et Chloé (`org_admin`) ont besoin d'un jeton avec second facteur (`+mfa`) : sans lui, `403 MFA_REQUIRED` sur les routes de lecture.

## Données

Fictives.

## Étapes

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 1 | Ben : `GET $API/publications` | `200` ; ses publications, tri `published_at` décroissant. | | |
| 2 | Ben : `?state=suspended`, puis `?document_id=<doc>`, puis `?state=inconnu` | Seules les publications de l'état, puis du document ; `422 VALIDATION_ERROR` pour l'état inconnu. | | |
| 3 | Awa : `GET $API/publications` | Seules les publications des documents qu'elle peut lire (H-21) ; aucune publication d'un brouillon de Ben. | | |
| 4 | Dieudonné et Chloé : `GET $API/publications` avec puis sans second facteur | Avec : toutes les publications de l'organisation. Sans : `403 MFA_REQUIRED`. | | |
| 5 | Membre d'une autre organisation : `GET $API/publications` | `200`, liste vide. | | |
| 6 | Pagination : `?limit=1`, puis le `next_cursor` renvoyé, jusqu'à la fin | Chaque page a 1 élément ; pas de doublon ni d'oubli ; dernière page sans curseur. | | |
| 7 | Ben : `GET $API/publications/<PUB>` (`curl -i`) | `200` ; `id`, demande, document, `state: published`, `public_slug`, dates, `download_terms`, `include_future_pages`, `public_url`, pages publiées (numéro, dates), `can` ; en-tête `ETag`. | | |
| 8 | Détail de `PUB_S` (suspendue) | `state: suspended`, **pas de `public_url`** ; `can.resume` selon le rôle. | | |
| 9 | Détail de `PUB_W` (retirée) | `state: withdrawn`, `ended_at`, `public_url: null`, pages avec `withdrawn_at` renseigné, `can` sans action. | | |
| 10 | `can` pour Ben, Dieudonné, Chloé sur `PUB` | `withdraw` : les trois ; `suspend` et `resume` : Chloé seule ; `update` : selon `publication.authorize` (le `PATCH` lui-même n'arrive qu'en E12.1c2). | | |
| 11 | Noter l'`ETag` de `PUB` ; refaire le `GET` | Même `ETag`. Après une suspension puis reprise par Chloé, l'`ETag` a changé (la demande a été modifiée). | | |
| 12 | Awa : détail d'une publication du brouillon non lisible ; membre d'une autre organisation : détail de `PUB` ; identifiant inexistant | `404` dans les trois cas, même corps. | | |
| 13 | Ben : `GET $API/publications/<PUB_S>/history` | `200` ; `items` dans l'ordre chronologique (`occurred_at`, `id` ; publication, `SUSPENDED`…), propres à cette publication ; `SUSPENDED` avec `details.reason` = le motif. Avec `?limit=1` : `next_cursor` jusqu'à la fin. | | |
| 14 | Chloé et Dieudonné : l'historique de `PUB_S` et de `PUB_W` | Mêmes entrées ; motif visible s'ils ont `publication.authorize` sur le document, sinon évènement sans motif. | | |
| 15 | Awa (lit le document, sans `publication.authorize`) : l'historique de `PUB_W` | Évènement `WITHDRAWN` présent, **sans** la clé `details.reason`. | | |
| 16 | Autre organisation : l'historique de `PUB_W` | `404`. | | |
| 17 | Canari : chercher le texte des motifs dans les réponses d'Awa et de l'autre organisation, et dans `docker logs` de l'API | Aucune occurrence côté Awa et autre organisation ; aucune dans les journaux. | | |
| 18 | `SELECT count(*) FROM app.audit_log` avant et après les lectures | Inchangé (lecture seule). | | |

## Remise en état

Base de développement seulement : `make reset-dev` puis `make migrate seed`.

## Historique

| Date | Version | Testeur | Résultat | Remarques |
|---|---|---|---|---|
| 27/12/2026 | task/E12.1c1-read-publications | | non jouée | Écrite avec la tâche (démos en pause). |
