# RCT-E3-02 — Vérification d'un téléversement : empreinte, type réel, ZIP, chiffrement, antivirus

| | |
|---|---|
| Tâche | E3.3c, E3.4 |
| Version minimale | `epic/E3-storage` après fusion d'E3.3c ; images `api` et `worker-ingest` reconstruites (libmagic) |
| Durée | ~25 min |
| Règles vérifiées | API-09, SEC-05, SEC-07, SEC-08, SEC-09, critères ⛔ d'E3 « objets privés illisibles sans DEK » et « SVG, HEIC, ZIP dangereux refusés » |

## Objectif

Téléverser de vrais fichiers, constater que `GET /uploads/{id}` passe à `scanning` (accepté) ou à `hash_mismatch` / `rejected_type` (refusé), et que le bucket `working` ne contient que des octets chiffrés.

## Prérequis

- Prérequis de [RCT-E3-01](RCT-E3-01-televerser-un-fichier.md) ; `make dev` avec les services `worker-ingest` et `clamav` (images `worker-ingest` à construire).
- Fichiers d'essai : `vrai.png` (une vraie image PNG), `faux.png` (octets aléatoires nommés `.png`), `image.svg` (SVG avec `<script>`), `images.zip` (deux PNG), `piege.zip` (une entrée `../x.png`, ou une entrée `notes.txt`).
- Fonction d'aide : annoncer, envoyer les parts, `complete` (étapes 1 à 9 de RCT-E3-01), puis interroger `GET $API/uploads/<id>`.

## Étapes

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 1 | Téléverser `vrai.png` (`image/png`, `block_file`) | Après quelques secondes `scan_state` = `scanning` et `file_id` renseigné. | | |
| 2 | Console MinIO, bucket `working` : objet `<ORG>/block_file/<sha256>.png` ; télécharger-le et lancer `file` dessus | Taille supérieure à celle du PNG ; `data` (pas un PNG) ; le contenu lisible n'apparaît pas (`strings`). | | |
| 3 | Même bucket, `<ORG>/uploads/<id>` | Absent : le transit en clair est supprimé. | | |
| 4 | Téléverser `faux.png` annoncé `image/png` | `scan_state` = `rejected_type`, pas de `file_id`, aucun objet conservé. | | |
| 5 | Téléverser `vrai.png` en annonçant une fausse empreinte (64 zéros) | `scan_state` = `hash_mismatch`, aucun objet conservé. | | |
| 6 | Téléverser `image.svg` annoncé `image/png` | `rejected_type`. | | |
| 7 | Téléverser `images.zip` (`application/zip`, `import`) | `scanning`. | | |
| 8 | Téléverser `piege.zip` (chemin `..`, ou entrée non image, ou bombe) | `rejected_type`. | | |
| 9 | Téléverser un fichier contenant la chaîne de test EICAR (`printf '%s' 'X5O!P%@AP[4\PZX54(P^)7CC)7}$EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*' > eicar.pdf`, annoncé `application/pdf`) | Type réel : texte, donc `rejected_type` avant l'antivirus. Pour atteindre ClamAV, joindre EICAR à la fin d'un vrai PDF/PNG : `scan_state` = `infected`, objet supprimé de `working`. | | |
| 10 | Un fichier sain (étape 1) | `scanning` puis `clean` (ClamAV, `kimoko-clamav` démarré). | | |
| 11 | Arrêter le conteneur `clamav`, téléverser un fichier sain | Reste `scanning` (le job est rejoué) ; redémarrer clamav : passe à `clean`. Jamais `clean` sans verdict. | | |
| 12 | Journal du worker | Lignes `upload_verified` / `upload_rejected` avec l'identifiant et la raison, sans nom de fichier ni contenu. | | |

## Remise en état

Rien (objets chiffrés sous clé adressée par contenu ; les transits abandonnés sont annulés par `ingestion.cleanup_uploads`).

## Historique

| Date | Version | Testeur | Résultat | Remarques |
|---|---|---|---|---|
| 06/12/2026 | `task/E3.3c-verify-upload` | Claude | non jouée | Démonstrations en pause ; scénario couvert par `tests/integration/ingestion/test_verify_upload.py` |
