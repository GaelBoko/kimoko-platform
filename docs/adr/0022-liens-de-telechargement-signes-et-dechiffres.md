# 0022 — Liens de téléchargement signés, déchiffrés par l'API

- Statut : accepté (06/12/2026)
- Date : 06/12/2026
- Tâche : E3.5
- Règles concernées : SEC-05, SEC-10, INV-4, INV-5, INV-11, H-32 (ADR 0021)

## Contexte

`SECURITY_MODEL.md` §12.5 et `API_SPECIFICATION.md` (`:download-url`) prévoient une URL présignée S3 de 60 s sur l'objet, avec en-têtes `nosniff` et `sandbox`. Mais les objets privés sont chiffrés au repos (§9.2, conteneur KMKE, ADR 0021) : une URL présignée sur l'objet livrerait du chiffré au navigateur, et S3 ne permet pas de poser `X-Content-Type-Options` ni `Content-Security-Policy` sur la réponse. Les deux textes se contredisent ; l'invariant de confidentialité au repos prime (CLAUDE.md §2.2).

## Décision

Le lien de téléchargement est **signé par l'application** et pointe vers l'API : `GET /api/v1/files/content/{token}`. Le jeton (`claims.HMAC`) porte organisation, fichier, échéance (60 s), mode (`inline`/`attachment`) et nom ; l'HMAC est calculé avec une clé dérivée de la DEK de l'organisation (aucun nouveau secret). L'API vérifie signature, échéance et que le fichier est `clean` (INV-11), déchiffre en flux et sert avec le type réel, `nosniff`, `Content-Disposition` (`attachment` sauf images et PDF), `Content-Security-Policy: sandbox` en ligne, `Cache-Control: private, no-store`. Toute erreur répond `404`. Le module propriétaire de la ressource contrôle ses droits **avant** d'appeler `FileDownloads.issue`, qui journalise `FILE_ACCESSED` pour un original dans la même transaction.

## Options écartées

- URL présignée S3 sur l'objet chiffré : illisible, en-têtes impossibles.
- Copie en clair éphémère servie par URL présignée : du clair au repos, même brièvement.
- Flux authentifié par jeton d'accès (`Authorization`) : ne fonctionne pas pour `<img>`, `<audio>`, ouverture dans un onglet.

## Conséquences

- Les octets passent par l'API (pas de CDN direct) ; pas de requête `Range` pour l'instant (200 complet) : à ajouter avec la lecture audio si besoin, les segments de 64 Kio le permettent.
- Aucune migration. `OrganizationKeys.dek(create=False)` évite de créer une clé pour un identifiant d'organisation non vérifié.
- À mettre à jour quand E4 branche `/pages/{id}/files/{file_id}:download-url` : même service, droits `document.read` / `file.original.read`.
- Pour la copie publique (bucket `public`, non chiffré), l'URL présignée ou la redirection du portail reste valable (E11).
