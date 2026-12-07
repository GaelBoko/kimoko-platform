# 0024 — Visibilité des sources : les siennes et celles d'un bloc lisible (H-34)

- Statut : proposé
- Date : 07/12/2026
- Tâche : E4.5a
- Règles concernées : R1, INV-4, INV-9, SEC-03, **H-34** (nouvelle hypothèse)

## Contexte

`API_SPECIFICATION.md` §8.7 prévoit une « recherche de sources de l'organisation » sous la permission `document.read`. Or une source est saisie en composant un brouillon : sa référence (« Entretien avec … ») dit ce que l'auteur est en train d'écrire. La montrer à toute l'organisation exposerait le contenu des brouillons (R1) et de documents `restricted`.

Autre divergence relevée : le même tableau demande `page.draft.write` pour `POST /sources`, alors que la matrice (`SECURITY_MODEL.md` §5.3) a la permission `source.create`.

## Décision

🟡 **HYPOTHÈSE H-34** : une source est visible de **la personne qui l'a créée** et de **quiconque lit un bloc qui la cite** (mêmes droits que le bloc, dans la même requête SQL). Elle s'applique à la recherche, à la lecture, à la confirmation du type et à la liaison par identifiant : citer une source suppose de la voir.

`POST /sources` exige `source.create` (la matrice fait foi pour les droits) ; lier une source à un bloc exige en plus `page.draft.write` sur le document.

## Options écartées

- **Toutes les sources de l'organisation** : fuite du contenu des brouillons.
- **Référentiel partagé après archivage seulement** : empêche de réutiliser ses propres sources en rédaction.

## Conséquences (code, données, migration, réversibilité)

- Une condition SQL unique (`provenance.repositories.sources`), alimentée par `documents` (blocs lisibles). Élargir la visibilité ne change que cette condition ; aucune donnée à migrer.
- Un archiviste ne confirme un type qu'une fois la source citée par une page qu'il lit, en pratique après l'archivage.
- Un administrateur d'organisation sans rôle `author` ni `archivist` peut lier une source existante sur un fonds institutionnel, pas en créer (`source.create` : « — » dans la matrice).
- Deux auteurs peuvent saisir deux fois la même référence ; le dédoublonnage relève de la phase 2.
