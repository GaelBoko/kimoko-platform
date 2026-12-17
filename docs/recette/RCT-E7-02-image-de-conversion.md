# RCT-E7-02 — Image de conversion `worker-ingest`

| | |
|---|---|
| Tâche | E7.2a |
| Version minimale | `main` après fusion d'E7.2a |
| Durée | ~20 min (dont la construction de l'image) |
| Règles vérifiées | SEC-09, ADR 0048, CLAUDE.md §10.3 |

## Objectif

Vérifier que l'image `kimoko-backend-ingest` convertit des fichiers bureautiques en PDF sous les limites de production (sans réseau, utilisateur non root, système de fichiers en lecture seule), et qu'elle ne contient pas les outils écartés par l'ADR 0048.

## Prérequis

Docker démarré, poste éveillé pendant la construction (une veille coupe le réseau du build). Quatre fichiers fictifs : un `.docx` de 5 pages, un `.odt`, un `.xlsx` et un `.pptx`, dans un dossier `samples/`.

## Étapes

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 1 | `docker build -f backend/Dockerfile.ingest -t kimoko-backend-ingest:essai backend` | Construction réussie : l'étape finale convertit un petit document en PDF. Image d'environ 3,4 Go. | | |
| 2 | `docker run --rm --entrypoint sh kimoko-backend-ingest:essai -c 'id -u; soffice --version'` | `10001` ; `LibreOffice 7.4.7.2`. | | |
| 3 | `docker run --rm --entrypoint sh kimoko-backend-ingest:essai -c 'which ocrmypdf gs qpdf exiftool mat2'` | Aucune ligne : aucun des cinq outils n'est installé. | | |
| 4 | Convertir le `.docx` en PDF : `docker run --rm --network none --read-only --tmpfs /tmp:rw,size=512m --cpus 2 --memory 1g …` avec un `HOME` et un `XDG_CACHE_HOME` dans `/tmp`, un profil copié depuis `/opt/kimoko/libreoffice-profile`, puis `soffice --headless --norestore -env:UserInstallation=file:///tmp/profil --convert-to pdf` | PDF de 5 pages en 3 à 5 s ; pic de mémoire d'environ 170 Mio. | | |
| 5 | Idem pour l'`.odt`, le `.xlsx` et le `.pptx` | PDF produits, mêmes ordres de grandeur ; le classeur peut donner plus de pages. | | |
| 6 | Ouvrir le PDF du `.docx` : accents, police | « Élise », « François », « Procès-verbal » lisibles, sans case vide. | | |
| 7 | Sans `HOME` inscriptible : lancer `soffice --version` sous l'utilisateur de l'image | Avertissements `dconf` et `Fontconfig` : c'est normal, le fournisseur d'E7.2b fixera `HOME` et `XDG_CACHE_HOME`. | | |
| 8 | `uv run pytest tests/security/test_ingest_image.py -q` | 7 tests verts. | | |

**Limite connue** : le blocage des macros n'est pas démontré (ADR 0048, « Limite constatée ») ; ne pas déclarer cette vérification faite.

## Remise en état

`docker rmi kimoko-backend-ingest:essai`.

## Historique

| Date | Version | Résultat | Observations |
|---|---|---|---|
