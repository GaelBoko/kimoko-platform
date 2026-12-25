# 0075 — Pages publiques : médias de bloc, redirections et positions

- Statut : proposé
- Date : 25/12/2026
- Tâche : E11.4b
- Règles concernées : API_SPECIFICATION §10.1, §10.2 ; DEP-12, H-02, H-18, INV-8 ; ADR 0069, 0070, 0071

## Contexte

`API_SPECIFICATION.md` §10.1 prévoit des fichiers par page (`files/{kind}`, `302`) et §10.2 montre, dans un bloc image, `media.light` et `media.thumbnail` sous un chemin `…/files/…`. Or la copie publique ne garde qu'**un fichier par bloc** (`pub.block.media_key` : copie légère d'une image, PDF nettoyé d'un bloc PDF) ; la copie légère de la page est absente en phase 1 (ADR 0069). Un chemin au niveau de la page ne permet pas de distinguer deux images d'une même page. Le pack ne dit pas non plus comment servir les positions de mots, ni la durée des URL présignées, ni le format de `date.label` (§10.2), alors que les énumérations sont traduites côté client (§2).

## Décision

1. **Média d'un bloc.** Nouvelle route `GET /public/v1/publications/{org_slug}/{slug}/pages/{number}/blocks/{position}/media` : `302` vers `pub.block.media_key`. Dans la page, `media.light` pointe vers cette route ; `media.thumbnail` vaut `null` en phase 1. Écart à l'exemple de §10.2, documenté.
2. **Redirections.** Fichiers de page et médias de bloc répondent `302` vers une URL présignée du bucket `public` (compte lecteur, signature `s3v4` sur `S3_PRESIGN_ENDPOINT`, valide 300 s) avec `Cache-Control: no-store` : une redirection mise en cache pointerait vers une URL expirée. `public_copy` n'est servi que si `download_terms = download_allowed`, sinon `404` ; une clé absente (dont `light_copy` d'une page, ADR 0069) répond `404`.
3. **Positions de mots.** Lues par l'API dans le bucket et renvoyées en JSON (`200`, en-têtes de cache publics, `ETag`), sans redirection ; `404` s'il n'y en a pas ; un objet de plus de 20 Mio est traité comme absent (même plafond que le publisher).
4. **Pas de `date.label`.** L'exemple de §10.2 le montrait ; il n'est pas renvoyé : `start`, `end` et `precision` suffisent, le formatage est laissé au client (§2). Écart documenté.
5. **Page.** Navigation en sautant les numéros non publiés ; citation telle qu'enregistrée (H-18) ; page retirée : `200` avec `withdrawn_notice` et sans bloc (H-02) ; erratum et `corrects` sous la forme `{number, permalink}` ; permalien `{KIMOKO_PUBLIC_URL}/p/{org}/{slug}/{numéro}`.
6. **Liste.** Ordre `number` ou `chronology` (pages sans date en dernier, puis par numéro), curseur signé ; champs : `number`, `title`, `date`, `is_partial`, `withdrawn`, `thumbnail`.
7. **Citation.** `/cite` : `text` (citation et permalien), `ris` (CRLF, `TY  - GEN`), `bibtex` (`@misc`, caractères échappés), `csl-json` (type `document`, `issued` en `date-parts` selon la précision), chacun avec son type de média.
8. **`/ready`** sonde le bucket `public` avec le client lecteur.

## Options écartées

- **Chemins au niveau de la page pour les images** : ne distinguent pas deux images d'une page.
- **Redirection pour les positions** : le portail les lit pour surligner la page ; les servir directement, déjà filtrées par le publisher (ADR 0068), évite un aller-retour et une URL qui expire, et garde les en-têtes de cache publics.
- **Cacher la redirection** : URL présignée expirée servie à des visiteurs.
- **Ajouter une vignette par bloc** : exige une génération et une colonne de plus dans `pub.block` ; reporté.

## Conséquences (code, données, migration, réversibilité)

- **Code** : `public_api/routers/pages.py`, `bucket.py`, `citation.py`, `repositories/pages.py`, `responses.py`, `schemas.py` ; contrat `openapi-public.json` régénéré.
- **Données** : aucune migration.
- **Contrat** : une route de plus que §10.1 ; `media.thumbnail` toujours `null` et `date.label` absent. Ajouter une vignette par bloc plus tard est compatible (le champ existe).
- **Exploitation** : les URL présignées durent 300 s ; `S3_PRESIGN_ENDPOINT` doit être joignable par les visiteurs.
- **Réversibilité** : simple, aucun état persistant.
