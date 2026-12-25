# RCT-E11-07 — Consulter une page publique

| | |
|---|---|
| Tâche | E11.4b |
| Version minimale | `main` après fusion d'E11.4b |
| Durée | ~40 min |
| Règles vérifiées | INV-3, INV-8, INV-9, H-02, H-18, API-17, ADR 0075 ; API_SPECIFICATION §10.1, §10.2 |

## Objectif

Vérifier que l'API publique sert la liste des pages d'une publication (ordre par numéro ou chronologique), la page publique avec sa navigation, ses blocs et leurs marques de confiance, les médias de bloc et les fichiers par `302` non cachés, les positions de mots, les quatre formats de citation, et qu'une page retirée répond `200` sans bloc.

## Prérequis

- `make dev`, `make migrate` et `make seed` ; `public-api` et `worker-publisher` tournent.
- Une publication `published` (voir RCT-E11-04) dont : au moins quatre pages archivées, une page non publiée entre deux pages publiées (numéro sauté), une page sans date, une page avec un bloc image et un bloc PDF, une page avec texte reconnu (positions), un bloc sans source ; le mot `canarie11c` dans un document privé non publié.
- Raccourcis : `PUB=https://portail.kimoko.localhost/public/v1` (ajouter `-k` à `curl` si besoin) ; `SQL_PUB='docker exec -u postgres kimoko-database psql -d kimoko_public -c'`. `<org>` et `<slug>` désignent la publication, `<n>` un numéro de page.

## Étapes

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 1 | `curl -sk "$PUB/publications/<org>/<slug>/pages"` | Pages publiées par numéro croissant ; chaque entrée : `number`, `title`, `date`, `is_partial`, `withdrawn`, `thumbnail`. Le numéro de la page non publiée est absent. Aucun identifiant interne. | | |
| 2 | `…/pages?order=chronology` | Pages datées par date croissante, pages sans date en dernier, départagées par numéro ; `422` pour `order=autre`. | | |
| 3 | `?limit=1`, puis `?limit=1&cursor=<next_cursor>` ; curseur altéré ; curseur repris avec `order=chronology` | Une page par requête sans doublon ni oubli ; `400 INVALID_CURSOR` dans les deux autres cas. | | |
| 4 | `curl -sk -i …/pages/<n>` | `200` ; `number`, `title`, `date` (`start`, `end`, `precision`, sans `label`), `archived_at`, `citation` (`text`, `public_identifier` au format `{org}/{slug}/p/{n}`), `permalink`, `blocks`, `download_allowed`, `public_sha256`, `navigation`. En-têtes : `Cache-Control: public, s-maxage=300`, `ETag`, `Surrogate-Key`. | | |
| 5 | Page voisine du numéro sauté | `navigation.previous_number` / `next_number` sautent le numéro non publié. | | |
| 6 | Blocs de la page | Chaque bloc : `position`, `type`, marques `trust` (statut, origine, validation), `unsourced`, `sources`. Un bloc sans source : `unsourced: true` (INV-8). Un bloc texte porte `html` sans script ni style en ligne. | | |
| 7 | Bloc image : `media.light` | Pointe vers `…/pages/<n>/blocks/<position>/media` ; `media.thumbnail` est `null`. | | |
| 8 | `curl -sk -i …/pages/<n>/blocks/<position>/media` (image, puis bloc PDF) | `302`, `Location` vers une URL présignée du bucket `public`, `Cache-Control: no-store`. L'URL ouvre l'image légère ou le PDF nettoyé. Position inexistante ou bloc texte : `404`. | | |
| 9 | Valider l'expiration : suivre `Location` après plus de 300 s | Refus du stockage (URL expirée) ; une nouvelle requête sur la route donne une URL valide. | | |
| 10 | `…/pages/<n>/files/thumbnail`, `light_copy`, `public_copy` | `thumbnail` : `302` si la vignette existe. `light_copy` d'une page : `404` (absente en phase 1, ADR 0069). `public_copy` : `404` si `download_terms` ≠ `download_allowed`, `302` sinon. `kind` inconnu : `422`. | | |
| 11 | `…/pages/<n>/positions` (page avec texte reconnu), puis page sans positions | `200` JSON, en-têtes de cache publics, `ETag` ; `304` avec `If-None-Match`. Page sans positions : `404`. | | |
| 12 | `curl -sk "$PUB/cite/<org>/<slug>/<n>"` puis `?format=ris`, `?format=bibtex`, `?format=csl-json`, `?format=autre` | `text/plain` : citation et permalien ; RIS en CRLF avec `TY  - GEN` ; BibTeX `@misc` avec caractères spéciaux échappés ; CSL-JSON de type `document` avec `issued` en `date-parts` selon la précision ; `422` pour un format inconnu. Chaque réponse porte son type de média. | | |
| 13 | Page avec erratum : consulter la page fautive puis la page d'erratum | `erratum` = `{number, permalink}` sur la première ; `corrects` sur la seconde. | | |
| 14 | Page retirée (RCT-E11-04 ou `UPDATE` de dev sur `pub.page`) | `200` avec `withdrawn_notice`, `blocks` vide, `withdrawn: true` dans la liste ; `/files` et `/media` : `404`. | | |
| 15 | Numéro inconnu, non publié, publication inconnue, expirée ou retirée | `404` problem+json identique dans tous les cas ; aucune mention de modération (API-17). | | |
| 16 | `curl -sk $PUB/ready` | `200`, `bucket: ok` ; arrêter MinIO puis relancer : `503` tant que le bucket est injoignable. | | |
| 17 | Canari : chercher `canarie11c` dans toutes les réponses des étapes 1 à 15 et dans `docker logs kimoko-public-api` | Aucune occurrence : ni contenu privé ni titre dans les journaux techniques (INV-3, INV-9, DEP-10). | | |

## Remise en état

Base de développement seulement : annuler les `UPDATE` de l'étape 14, relancer MinIO si arrêté, ou `make reset-dev` puis `make migrate seed`.

## Historique

| Date | Version | Testeur | Résultat | Remarques |
|---|---|---|---|---|
| 25/12/2026 | task/E11.4b-public-api-pages | | non jouée | Écrite avec la tâche (démos en pause). |
