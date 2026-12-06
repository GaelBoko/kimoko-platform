# RCT-E3-03 — Relire un fichier privé par un lien signé de 60 secondes

| | |
|---|---|
| Tâche | E3.5 |
| Version minimale | `epic/E3-storage` après fusion d'E3.5 ; images `api` et `worker-ingest` reconstruites |
| Durée | ~15 min |
| Règles vérifiées | SEC-10, INV-6 (`FILE_ACCESSED`), INV-11, INV-5, ADR 0022 |

## Objectif

Relire un fichier téléversé et sain par un lien court, constater les en-têtes de service, le déchiffrement et le journal ; vérifier les refus.

## Prérequis

[RCT-E3-02](RCT-E3-02-verifier-un-televersement.md) jouée : un téléversement `clean` (`UPLOAD`) de `vrai.png` par l'auteur `TOKEN` ; `API`, `ORG` comme dans RCT-E3-01.

## Étapes

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 1 | `curl -s $API/uploads/$UPLOAD/download-url -H "Authorization: Bearer $TOKEN" -H "X-Organization-Id: $ORG"` | `200` `{url, expires_at}` ; `url` = `/api/v1/files/content/…`. | | |
| 2 | `curl -s -D - -o relu.png "http://localhost:8080$URL"` (sans jeton) | `200` ; `Content-Type: image/png` ; `X-Content-Type-Options: nosniff` ; `Content-Security-Policy: sandbox` ; `Content-Disposition: inline; filename*=…` ; `Cache-Control: private, no-store`. | | |
| 3 | `sha256sum relu.png vrai.png` | Empreintes identiques (déchiffré). | | |
| 4 | Attendre 61 s, rejouer l'étape 2 | `404`. | | |
| 5 | Modifier un caractère du lien | `404`. | | |
| 6 | Même demande de lien avec le jeton d'un autre membre de l'organisation, puis d'une autre organisation | `404`. | | |
| 7 | Demander un lien pour un téléversement non `clean` (arrêter `clamav` avant) | `404`. | | |
| 8 | Journal : `kimoko audit verify` puis lecture de `audit_log` | Une entrée `FILE_ACCESSED` par lien émis, sans nom de fichier ni contenu ; chaîne intacte. | | |

## Remise en état

Rien.

## Historique

| Date | Version | Testeur | Résultat | Remarques |
|---|---|---|---|---|
| 06/12/2026 | `task/E3.5-file-download` | Claude | non jouée | Démonstrations en pause ; couvert par `tests/integration/ingestion/test_download_file.py` |
