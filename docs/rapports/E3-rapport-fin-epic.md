# Rapport de fin d'epic E3 — Stockage, téléversement, antivirus, chiffrement

- Date : 06/12/2026
- Branche : `epic/E3-storage`, poussée sur `origin`, pas encore fusionnée dans `main`
- Rédigé par : Claude Code, pour Gael

**État :** toutes les tâches d'E3 sont fusionnées dans `epic/E3-storage`. Derniers lancements par blocs verts : 853 tests (unitaires, contrat, invariants, sécurité, `core`, migrations, `storage`, `ingestion`) ; les blocs `identity` et `entrypoints` n'ont pas été relancés depuis E3.3c.

## Ce qui est livré

| Tâche | Contenu |
|---|---|
| E3.1a–b | Table `file_object` (enums, trigger d'état d'analyse), port `ObjectStore` et adaptateur S3/MinIO (écriture unique, multipart, rétention GOVERNANCE), `FileService`, clés adressées par contenu |
| E3.2 | Conteneur KMKE v1 (AES-256-GCM par segments), `KeyProvider` local et OpenBao, `docs/storage-format.md` |
| E3.3a–c | `organization_key` (H-32), `upload`, API `/uploads` (annonce, parts présignées, reprise, `complete`), `ingestion.verify_upload` (taille, empreinte, type réel, ZIP, réécriture chiffrée), purge des envois abandonnés |
| E3.4 | `UploadVerified`, `ingestion.scan_upload` (clamd `INSTREAM`), service Compose `worker-ingest` sans sortie réseau |
| E3.5 | Liens de lecture signés de 60 s, `GET /files/content/{token}` (déchiffrement en flux, `nosniff`, `sandbox`), `FILE_ACCESSED` |
| E3.6 | `fixity_check` (ajout seul), `FixityService`, `kimoko storage verify-file`, `FixityFailed` |
| E3.7 | ADR 0006, fiche de démonstration RCT-E3-05, ce rapport |

Fiches : [RCT-E3-01](../recette/RCT-E3-01-televerser-un-fichier.md) à [RCT-E3-05](../recette/RCT-E3-05-demonstration-epic-e3.md), non jouées (démos en pause). ADR [0006](../adr/0006-adressage-par-contenu-enveloppe-par-page-orphelins.md), [0021](../adr/0021-cle-d-organisation-et-televersement.md) et [0022](../adr/0022-liens-de-telechargement-signes-et-dechiffres.md), **tous proposés, à accepter**.

## Critères d'acceptation

| Critère | Vérifié par | Réserve |
|---|---|---|
| ⛔ 500 Mo en parts reprises après coupure, y compris après expiration des URL | `test_uploads_api.py` (12 Mio, part manquante, `parts:refresh`) | Pas de test à 500 Mo ni d'expiration réelle des URL : à jouer en démonstration |
| Empreinte fausse → `UPLOAD_HASH_MISMATCH` | `test_verify_upload.py` | Exposé comme `scan_state = hash_mismatch` sur `GET /uploads/{id}` (la vérification est asynchrone), pas comme erreur HTTP |
| ⛔ EICAR refusé ; aucun fichier non vérifié lisible par un autre service | `test_scan_upload.py`, `test_download_file.py` (lien refusé tant que non `clean`) | Le scanner est simulé en test ; le vrai ClamAV n'est vérifié que par la fiche (non jouée) |
| ⛔ Objets privés illisibles sans DEK | `test_verify_upload.py` (octets bruts sans contenu, déchiffrement avec la clé), `test_fixity.py` | — |
| SVG et HEIC refusés ; ZIP hors limites ou traversée refusés | `tests/unit/ingestion/test_verification.py`, `test_verify_upload.py` | — |

## Écarts et divergences à connaître

- **Lien de lecture signé par l'application, non URL présignée S3** (ADR 0022) : les objets sont chiffrés, S3 ne peut ni les déchiffrer ni poser `nosniff`/`sandbox`. Écart à `SECURITY_MODEL.md` §12.5 et `API_SPECIFICATION.md`, mis à jour. Pas de requête `Range`.
- **Flux d'upload dans `ingestion`, arête `ingestion → identity`** (ADR 0021) ; `upload` gagne une colonne `scan_state` par rapport au DDL.
- **H-32 : DEK d'organisation** dans `organization_key` (ADR 0021, proposé).
- **Chiffrement au repos en transit** : le clair d'un téléversement existe dans `working` (clé de transit) jusqu'à la vérification ; supprimé ensuite, purge horaire des abandons.
- **Pas de journal d'audit des téléversements** (aucune opération au catalogue) ; `FILE_ACCESSED` est écrit à l'émission du lien, non à chaque lecture.
- **Limites de clamd** : `StreamMaxLength`/`MaxFileSize`/`MaxScanSize` à 1100M par `CLAMD_CONF_*`, **non vérifié sur l'image pinnée** ; sans cela, les fichiers de plus de 25 Mo seraient refusés par clamd (job rejoué sans fin).
- **`worker-ingest` ajouté à Compose** (2 CPU / 2 Go en dev, contre 4 / 8 dans `DEPLOYMENT.md`) ; image `Dockerfile.ingest` jamais construite ni démarrée ici ; libmagic ajouté aux deux Dockerfiles.
- **Audio MP4/WebM** : libmagic ne distingue pas un conteneur audio d'une vidéo ; le type annoncé est conservé pour ces deux types.
- **Contrôle des doublons de contenu par organisation** seulement (pas de déduplication inter-organisations, ADR 0006).
- **CI** : les tests MinIO exigent l'image locale `kimoko-minio:RELEASE.2025-10-15T17-29-55Z` (ignorés si absente) ; à construire dans la CI.
- **PR au-dessus de 600 lignes** : E3.3b, E3.3c, E3.4, E3.5 (tests et documentation en forment une bonne part).
- **Fixity** : seule la copie `primary` ; objets `page_dek` non lisibles avant E5 ; balayage planifié reporté en E13.2.
- **Tests** : le test des 1 000 opérations du journal reste instable sous charge Windows (déjà signalé en E2) ; lancer `pytest` par blocs.

## Reporté (avec sa tâche cible)

- `UploadRule` pour les invités (`guest_contributor`) : E4 vérifie les invitations réelles.
- Journal d'audit des imports (`IMPORT_UPLOADED`) : E6.
- Conversions, OCR et sondes d'autres workers : E6, E11.
- `storage.orphan_sweep` (E5.7), `storage.fixity_sweep` et copies de réplique (E13.2), rotation de KEK.
- Écran de téléversement de la PWA : E4/E6.

## Risques et points ouverts

- Vérifier clamd à 1 Gio et la construction de `Dockerfile.ingest` avant toute démonstration.
- Stack de développement non migrée au-delà de `e2_*` : `make migrate` et reconstruction des images avant de jouer les fiches.
- Les URL présignées de parts passent par `s3_presign_endpoint` : à valider derrière le proxy (`files.<domaine>`, DEP-02).

## Pour clore l'epic

1. Accepter (ou amender) les ADR 0006, 0021, 0022.
2. Jouer RCT-E3-05 quand les démos reprennent.
3. Fusionner `epic/E3-storage` dans `main`, sur décision de Gael.
4. Démarrer E4, sur instruction.
