# 0059 — `publication` dépend de la façade `identity`

- Statut : proposé
- Date : 22/12/2026
- Tâche : E10.2b
- Règles concernées : ARCH-01 (graphe des dépendances), INV-4, INV-5

## Contexte

Les routeurs des demandes de publication (`/publication-requests`) ont besoin de l'`AccessPolicy` de la requête, des sessions de base et de la clé d'idempotence, que `identity.api` fournit. Le graphe de ARCHITECTURE §5.1 n'autorisait pas `publication → identity`. `archiving`, `ingestion` (ADR 0021) et `search` (ADR 0055) ont reçu la même arête pour la même raison.

## Décision

Ajouter l'arête `publication → identity` au graphe (ARCHITECTURE §5.1 et `scripts/check_module_boundaries.py`). `identity` est une couche inférieure à `publication` : le contrat de couches n'est pas touché, aucun cycle n'apparaît.

## Options écartées

- **Passer par `documents`** : détour qui masque la dépendance réelle.
- **Déplacer `access_policy` dans `core`** : refonte hors périmètre.

## Conséquences (code, données, migration, réversibilité)

Une ligne de graphe, une ligne du script. Aucun effet sur les données. Réversible si le contexte d'accès passe un jour dans `core`. Le `publisher` reste soumis à sa propre règle (écrivain de la zone publique) : cette arête ne le concerne pas.
