# RCT-E3-05 — Démonstration de l'epic E3 : stockage, téléversement, antivirus, chiffrement

| | |
|---|---|
| Tâche | E3.7 (démonstration 🎬 de l'epic) |
| Version minimale | `epic/E3-storage` après fusion d'E3.7 ; images `api`, `migrate`, `worker-default`, `worker-ingest` reconstruites ; migration `e3_6_private_fixity_check` appliquée |
| Durée | ~45 min |
| Règles vérifiées | API-09, SEC-05, SEC-07 à SEC-10, DB-06, INV-6, INV-11 ; les cinq critères ⛔ d'E3 |

## Objectif

Rejouer la démonstration de la roadmap : un fichier de 500 Mo envoyé en parts, réseau coupé à mi-parcours puis repris ; EICAR refusé ; SVG refusé ; octets bruts de MinIO chiffrés.

## Prérequis

[RCT-00](RCT-00-preparer-le-poste.md) jouée ; `make dev`, `make migrate`, `make bootstrap` ; [RCT-E3-01](RCT-E3-01-televerser-un-fichier.md) comprise ; ClamAV démarré et signatures à jour (`freshclam` healthy) ; vérifier que clamd accepte 1 Gio (`StreamMaxLength`, voir rapport d'epic).

## Étapes

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 1 | Créer un PDF de 500 Mio valide, annoncer (`block_file`, `application/pdf`), envoyer les parts ; couper le réseau (ou arrêter MinIO) à mi-parcours ; `parts:refresh` après la coupure et après expiration des URL (15 min) | Seules les parts manquantes sont renvoyées ; `complete` répond `202`. | | |
| 2 | `GET /uploads/{id}` jusqu'à stabilisation | `scanning` puis `clean` ; `file_id` renseigné. | | |
| 3 | Console MinIO : télécharger l'objet `<ORG>/block_file/<sha>.pdf` | Octets chiffrés (`KMKE`, pas `%PDF`) ; l'objet de transit `uploads/<id>` n'existe plus. | | |
| 4 | Annoncer une empreinte fausse | `hash_mismatch`, rien de conservé. | | |
| 5 | Envoyer un SVG (annoncé `image/png`), puis un fichier `.heic` | `rejected_type` ; `415` à l'annonce si le type annoncé est `image/svg+xml` ou `image/heic`. | | |
| 6 | Envoyer un ZIP avec `../x.png`, un ZIP avec un `.txt`, un ZIP bombe | `rejected_type` chacun (SEC-09). | | |
| 7 | Envoyer un PDF valide dont la fin contient la chaîne EICAR | `infected`, objet supprimé de `working`. | | |
| 8 | Arrêter `clamav`, envoyer un fichier sain | Reste `scanning` ; redémarrer clamav : `clean`. | | |
| 9 | [RCT-E3-03](RCT-E3-03-relire-un-fichier-prive.md) : lien signé, en-têtes, expiration à 60 s, `FILE_ACCESSED` | Conforme. | | |
| 10 | [RCT-E3-04](RCT-E3-04-verifier-l-integrite-d-un-fichier.md) : `kimoko storage verify-file` intact puis altéré | `ok` puis `unreadable` (code 1). | | |
| 11 | `make audit-verify` | Chaînes valides. | | |

## Remise en état

`make reset-dev` si besoin (supprime les volumes de développement).

## Historique

| Date | Version | Testeur | Résultat | Remarques |
|---|---|---|---|---|
| 06/12/2026 | `epic/E3-storage` | Claude | non jouée | Démonstrations en pause ; critères couverts par les tests automatiques (rapport d'epic) |
