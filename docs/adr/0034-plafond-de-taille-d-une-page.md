# 0034 — Plafond de taille d'une page à archiver : 50 Mio

- Statut : proposé
- Date : 09/12/2026
- Tâche : E5.3
- Règles concernées : R5, INV-11, ADR 0029, ADR 0031 (point 1), ADR 0033 (point 5)

## Contexte

L'ADR 0031 limite le total des fichiers d'une page à archiver à 500 Mio, « valeur à revoir après mesure ». L'aperçu est synchrone (ADR 0029) : le rendu PDF/A puis la validation veraPDF se font dans l'API, sous le délai de 10 s (`PREVIEW_TIMEOUT`), dans un conteneur limité à 2 CPU et 1 Go de mémoire, sans réseau. Les limites de téléversement par fichier (image 200 Mio, PDF 500 Mio, audio 200 Mio) sont plus hautes que ce plafond.

## Mesures (09/12/2026, image `kimoko-backend`, 2 CPU, 1 Go, swap compris, 2 processus de rendu)

| Charge | Rendu | Validation | Pic mémoire | Résultat |
|---|---|---|---|---|
| 100 Mio de PDF joints (5 × 20 Mio, incompressibles) | 15,7 s | 5,0 s | 506 Mio | PDF/A valide, délai de 10 s dépassé |
| 200 Mio de PDF joints | — | — | > 1 Go | échec mémoire (OOM) |
| 500 Mio de PDF joints | — | — | > 1 Go | conteneur tué |
| 100 Mio d'images (5 scans de 24 Mpx) | 6,3 s | 3,1 s | 399 Mio | PDF/A valide, 9,4 s au total |
| 200 Mio d'images | 12,0 s | 6,7 s | 707 Mio | PDF/A valide, délai dépassé (18,7 s) |
| 500 Mio d'images | — | — | > 1 Go | échec mémoire (OOM) |

Une mesure par cas, sans répétition ; les PDF sont des octets aléatoires (pire cas). Le palier de 50 Mio n'a pas été mesuré : il est déduit des précédents.

## Décision

1. 🟡 `ARCHIVE_MAX_PAGE_BYTES` vaut **50 Mio** par défaut (52 428 800 octets). Il remplace les 500 Mio de l'ADR 0031 (point 1) et la valeur provisoire de l'ADR 0033 (point 5).
2. Au-delà, l'aperçu et l'archivage sont refusés avec `413 PAGE_TOO_LARGE`, avant tout déchiffrement.
3. La valeur reste un réglage : l'augmenter ne demande aucune migration, mais exige une nouvelle mesure et, au-delà de 100 Mio, un délai d'aperçu plus long ou un autre chemin d'archivage.

## Options écartées

- **200 Mio** : hors délai dans tous les cas mesurés sauf un, et hors mémoire pour les PDF joints.
- **100 Mio** : tient en mémoire, mais ne respecte les 10 s que pour des images.
- **500 Mio** : impossible dans ce conteneur.
- **Archivage asynchrone des grosses pages** : écarté par l'ADR 0031 (change le contrat d'API) ; à rouvrir si le plafond gêne.

## Conséquences (code, données, migration, réversibilité)

- Aucune migration. `config.py` et `.env.example` mis à jour.
- **Écart de cohérence à traiter** : un fichier peut être téléversé jusqu'à 200 Mio (image) ou 500 Mio (PDF) mais une page dépassant 50 Mio ne s'archive pas. L'auteur ne le découvre qu'à l'aperçu. À signaler à l'écran (E5.9) et à arbitrer : baisser les limites de téléversement, ou accepter ce décalage.
- Les pages qui dépassent le plafond restent des brouillons jusqu'à ce que leurs fichiers soient allégés.
