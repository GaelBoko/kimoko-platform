# RCT-E3-01 — Téléverser un fichier en parts présignées, reprendre après une coupure

| | |
|---|---|
| Tâche | E3.3b |
| Version minimale | `epic/E3-storage` après fusion d'E3.3b |
| Durée | ~20 min |
| Règles vérifiées | API-09, SEC-07, SEC-08, INV-5, critère ⛔ d'E3 « fichier en parts reprises après coupure » (la vérification et le chiffrement arrivent en E3.3c) |

## Objectif

Annoncer un téléversement, envoyer les parts directement à MinIO, en perdre une, reprendre avec de nouvelles URL, puis assembler le fichier. Vérifier les refus (SVG, taille) et que le téléversement est invisible des autres membres.

## Prérequis

- [RCT-00](RCT-00-preparer-le-poste.md) jouée ; `make dev` ; migration `e3_3_private_upload` appliquée (`make migrate` puis images `migrate` et `api` reconstruites : voir RCT-00) ; installation amorcée ([RCT-E1-02](RCT-E1-02-amorcer-installation.md)).
- Un jeton d'un auteur de l'organisation active (`TOKEN`) et son `ORG` (identifiant de l'organisation) ; `API=http://localhost:8080/api/v1` (proxy de développement).
- Un fichier d'essai de 12 Mio : `head -c 12582912 /dev/urandom > essai.png` (à partir d'E3.3c ce contenu aléatoire est refusé à la vérification : voir [RCT-E3-02](RCT-E3-02-verifier-un-televersement.md)), et son empreinte `SHA=$(sha256sum essai.png | cut -d' ' -f1)`.

## Étapes

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 1 | `curl -s -X POST $API/uploads -H "Authorization: Bearer $TOKEN" -H "X-Organization-Id: $ORG" -H "Idempotency-Key: $(uuidgen)" -H "Content-Type: application/json" -d "{\"filename\":\"essai.png\",\"media_type\":\"image/png\",\"size_bytes\":12582912,\"sha256\":\"$SHA\",\"purpose\":\"block_file\"}"` | `201` ; `part_size` = 5242880 ; trois parts avec URL ; `expires_at`. Noter `upload_id`. | | |
| 2 | Même appel avec `"media_type":"image/svg+xml"` | `415 UNSUPPORTED_MEDIA_TYPE`. | | |
| 3 | Même appel avec `"size_bytes":210000000` | `422 FILE_TOO_LARGE`. | | |
| 4 | Même appel sans l'en-tête `Idempotency-Key` | `428 IDEMPOTENCY_KEY_REQUIRED`. | | |
| 5 | Envoyer la part 1 : `head -c 5242880 essai.png \| curl -s -X PUT --data-binary @- "<URL part 1>"` | Code 200. | | |
| 6 | `curl -s -X POST $API/uploads/<id>/complete -H … ` (en-têtes d'authentification et d'organisation) | `422 UPLOAD_INCOMPLETE` : il manque des parts. | | |
| 7 | `curl -s -X POST $API/uploads/<id>/parts:refresh -H …` | `200`, seulement les parts 2 et 3, nouvelles URL. | | |
| 8 | Envoyer les parts 2 et 3 (`tail -c +5242881 essai.png \| head -c 5242880`, puis `tail -c +10485761 essai.png`) | Codes 200. | | |
| 9 | `complete` | `202`, `scan_state` = `pending`, en-tête `Location`. | | |
| 10 | `complete` une seconde fois | `202` identique (aucun effet de plus). | | |
| 11 | `curl -s $API/uploads/<id>` avec le jeton d'un autre membre de la même organisation | `404`. | | |
| 12 | Dans Mailpit/MinIO : l'objet existe sous `<ORG>/uploads/<id>` dans le bucket `working` (console MinIO ou `mc stat`) | Taille 12582912. | | |

## Remise en état

Les objets de transit non vérifiés sont purgés par la tâche de purge des téléversements (E3.3c). Rien d'autre.

## Historique

| Date | Version | Testeur | Résultat | Remarques |
|---|---|---|---|---|
| 05/12/2026 | `task/E3.3b-upload-api` | Claude | non jouée | Démonstrations en pause ; scénario couvert par `tests/integration/ingestion/test_uploads_api.py` (MinIO et PostgreSQL réels) |
