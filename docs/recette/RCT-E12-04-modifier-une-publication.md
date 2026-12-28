# RCT-E12-04 — Modifier une publication

| | |
|---|---|
| Tâche | E12.1c2 |
| Version minimale | `main` après fusion d'E12.1c2 |
| Durée | ~50 min |
| Règles vérifiées | R17, H-03, INV-1, INV-5, API-03, ADR 0085 |

## Objectif

Vérifier le `PATCH /publications/{id}` : prolonger, raccourcir ou supprimer l'échéance, changer les conditions de téléchargement, activer les pages futures ; `If-Match` (`428`, `412`), droits (`404`), états refusés (`409`), publication suspendue corrigée avant reprise, zone publique à jour, historique `UPDATED` et journal.

## Prérequis

- `make dev`, `make migrate` et `make seed` ; portail démarré.
- Ben (auteur), Awa (autre auteur de la même organisation), Chloé (`org_admin`, jeton `+mfa`), un membre d'une autre organisation.
- Une publication `PUB` de Ben en ligne (`published`) sur un document dont toutes les pages sont archivées, créée sans pages futures (`include_future_pages` faux) ; une publication `PUB_S` suspendue par Chloé ; une publication `PUB_W` retirée. `DOC` : le document de `PUB`.
- `API=https://api.kimoko.localhost/api/v1` (`curl -k` si besoin), jeton de chaque personne, en-tête `X-Organization-Id`.

## Données

Fictives.

## Étapes

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 1 | Ben : `GET $API/publications/<PUB>` (`curl -i`), noter `ETag` (`E1`), `expires_at`, `download_terms` | `200` ; `can.update` vrai. | | |
| 2 | Ben : `PATCH` `{"expires_at": "<dans 30 jours>"}` avec `If-Match: E1` | `200`, `PublicationOut` avec la nouvelle échéance ; nouvel `ETag` `E2` différent de `E1`. | | |
| 3 | Raccourcir : `PATCH` `{"expires_at": "<dans 1 jour>"}` avec `If-Match: E2` | `200` ; échéance avancée ; `ETag` `E3`. | | |
| 4 | Supprimer : `PATCH` `{"expires_at": null}` avec `If-Match: E3` | `200` ; `expires_at: null` ; `ETag` `E4`. | | |
| 5 | `PATCH` `{"expires_at": "<hier>"}` avec `If-Match: E4` | `422 VALIDATION_ERROR` (`expires_at`, `NOT_IN_THE_FUTURE`) ; rien n'a changé (`GET` : même `ETag`). | | |
| 6 | `PATCH` `{}` (aucun champ), puis `{"download_terms": null}` | `422 VALIDATION_ERROR` : champ `body`, code `EMPTY` ; puis champ `download_terms`, code `INVALID`. | | |
| 7 | `PATCH` sans `If-Match` | `428`. | | |
| 8 | `PATCH` avec `If-Match: E1` (périmé) | `412`. | | |
| 9 | Modifier `download_terms` (valeur valide) avec le bon `If-Match` ; renvoyer ensuite la même valeur avec le nouvel `ETag` | `200` ; `GET` détail : nouvelle valeur ; échéance inchangée. Le second `PATCH` répond `200` avec le même `ETag` et ne laisse aucune trace (étapes 19 et 20). | | |
| 10 | Awa (lit le document, sans `publication.authorize`) : `PATCH` de `PUB` | `404`. Membre d'une autre organisation : `404`. Identifiant inexistant : `404` (même corps). | | |
| 11 | Chloé (`org_admin`, `+mfa`) : `PATCH` de `PUB` | `200` (`publication.authorize`). | | |
| 12 | Ben : `PATCH` de `PUB_W` (retirée) | `409 PUBLICATION_INVALID_TRANSITION`. Même résultat pour une publication `expired`. | | |
| 13 | Portail : ouvrir la publication `PUB` après les étapes 2 à 9 | Le portail reflète l'échéance et les conditions de téléchargement à jour (sans nouveau fichier : mêmes pages, mêmes empreintes). | | |
| 14 | `PUB_S` (suspendue) : Ben `PATCH` `{"expires_at": "<dans 60 jours>", "download_terms": <valeur différente>}` | `200` ; état toujours `suspended` ; portail `404` toujours. | | |
| 15 | Chloé reprend `PUB_S` (`POST .../resume`) | `202` ; la copie est refaite avec les **nouvelles** options : portail avec la nouvelle échéance et les nouvelles conditions. | | |
| 16 | `PUB` : activer `include_future_pages` (`PATCH` `{"include_future_pages": true}`), puis archiver une nouvelle page de `DOC` | `200` ; la nouvelle page est publiée sur le portail après archivage sans nouvelle autorisation (si tous les contrôles bloquants sont `passed`, H-03). | | |
| 17 | Remettre `include_future_pages` à faux sur `PUB`, archiver une autre page | La page n'est pas publiée automatiquement. | | |
| 18 | Page archivée de `DOC` : empreinte et contenu avant/après les `PATCH` | Inchangés (INV-1). | | |
| 19 | Ben : `GET $API/publications/<PUB>/history` | Une entrée `UPDATED` par `PATCH` réussi (acteur Ben, `details` : `{ "<champ>": { "from": …, "to": … } }` pour chaque champ modifié), dans l'ordre chronologique ; aucune pour les `PATCH` refusés (étapes 5 à 8, 12) ni pour un `PATCH` sans changement (étape 9). | | |
| 20 | Journal de l'organisation (`audit_log`) | Une opération `PUBLICATION_UPDATED` par `PATCH` réussi, avec `request_id`, `document_id`, `state`, `fields` (noms) et, si l'échéance a changé, la nouvelle date `expires_at` ; jamais `download_terms` ; chaîne valide (`make audit-verify`). | | |
| 21 | Canari : chercher la valeur de `download_terms` et le titre du document dans `audit_log` et dans `docker logs` de l'API | Aucune occurrence. | | |
| 22 | `kimoko publisher rebuild --org <slug>` | Aucune erreur d'écart entre demande et publication ; copie identique aux options à jour. | | |

## Remise en état

Base de développement seulement : `make reset-dev` puis `make migrate seed`.

## Historique

| Date | Version | Testeur | Résultat | Remarques |
|---|---|---|---|---|
| 27/12/2026 | task/E12.1c2-patch-publication | | non jouée | Écrite avec la tâche (démos en pause). |
