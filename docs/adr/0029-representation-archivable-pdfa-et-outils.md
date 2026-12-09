# 0029 — Représentation archivable PDF/A-3b et outils dans l'image principale

- Statut : accepté (08/12/2026)
- Date : 08/12/2026
- Tâche : E5.2
- Règles concernées : R5, INV-1, H-19, H-20

## Contexte

- L'aperçu d'archivage est synchrone et annonce `pdfa_valid` : veraPDF doit être appelé par l'API. `ROADMAP.md`, `SECURITY_MODEL.md` et `CLAUDE.md` §5 le placent pourtant dans `worker-ingest`, alors que `ARCHITECTURE.md` et `DEPLOYMENT.md` le placent dans l'image principale.
- Le dossier technique (§8.5) convertit les PDF (OCRmyPDF) et l'audio (FLAC) à l'archivage, avec des outils absents de l'API, et fait d'une image seule la représentation archivable.
- « L'aperçu est exactement la représentation archivable qui sera scellée » (R5), alors que le numéro n'est attribué qu'à l'archivage.

## Décision

1. **WeasyPrint et veraPDF sont dans l'image `kimoko-backend`** et servent l'aperçu. Ils ne lisent que des PDF produits par Kimoko et des fichiers déjà `clean`. Toute autre conversion reste dans `worker-ingest`.
2. **Les fichiers d'origine sont scellés sans conversion.** La représentation archivable est toujours un PDF/A-3b : images affichées, PDF d'origine joint, audio décrit par sa légende et son empreinte.
3. **Ni le numéro ni la date d'archivage ne sont imprimés** dans le PDF ; ils figurent dans le manifeste et à l'écran.
4. **L'aperçu est conservé** chiffré dans `working`, puis scellé tel quel : le rendu n'est pas reproductible à l'octet près (mesuré en E5.2a).
5. **Outils** : WeasyPrint (BSD) ; veraPDF 1.30.3 (MPL 2.0), archive Java copiée de l'image officielle épinglée par empreinte ; JRE Debian sans interface ; polices Noto (`fonts-noto-core`, OFL), **sans CJK**. Un caractère sans police fait échouer la validation : il n'est jamais scellé comme une case vide.

## Mesures du prototype (E5.2a, conteneur limité à 2 CPU et 1 Go, sans réseau)

| Mesure | Résultat |
|---|---|
| Rendu d'une page courte | 0,2 à 0,4 s |
| Validation veraPDF | 2,0 à 2,6 s (3,7 à 5,8 s sans l'archive de classes de la JVM) |
| Pic de mémoire d'une validation | environ 80 Mio |
| Image `kimoko-backend` | 550 Mo à 1,06 Go (129 à 268 Mo compressés) |

L'aperçu dépasse la cible de 2 s et reste loin de la limite de 10 s (`PREVIEW_TIMEOUT`).

## Options écartées

- **Aperçu asynchrone** par `worker-ingest` : change le contrat d'API.
- **veraPDF en service séparé** (JVM permanente) : plus rapide, mais un service d'infrastructure de plus.
- **Conversions à l'archivage** : outils et fichiers non maîtrisés dans l'API.

## Conséquences (code, données, migration, réversibilité)

- E5.2b limite le nombre de validations simultanées et utilise les mêmes options de JVM que la construction de l'image.
- `public-api` partage l'image et reçoit donc ces outils sans les utiliser : à revoir si une image publique distincte est créée.
- Une organisation écrivant en chinois, japonais ou coréen demandera d'ajouter `fonts-noto-cjk`.
- Les pages déjà scellées ne dépendent d'aucun de ces outils : ils peuvent être remplacés sans toucher à l'archive.
