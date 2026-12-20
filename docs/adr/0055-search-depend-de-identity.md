# 0055 — `search` dépend de la façade `identity`

- Statut : proposé
- Date : 20/12/2026
- Tâche : E9.2
- Règles concernées : ARCH-01 (graphe des dépendances), INV-4, INV-5

## Contexte

Le routeur `GET /search` a besoin de l'`AccessPolicy` de la requête (organisation active, rôles lus en base) et des sessions de base, que `identity.api` fournit (`access_policy`, `database_sessions`). Le graphe de ARCHITECTURE §5.1 n'autorisait que `search → documents`. `archiving` et `ingestion` ont reçu la même arête pour la même raison (ADR 0021).

## Décision

Ajouter l'arête `search → identity` au graphe (ARCHITECTURE §5.1 et `scripts/check_module_boundaries.py`). `identity` est une couche inférieure à `search` : le contrat de couches n'est pas touché, et aucun cycle n'apparaît.

## Options écartées

- **Faire passer les dépendances par `documents`** : détour qui masque la dépendance réelle.
- **Déplacer `access_policy` dans `core`** : refonte hors périmètre ; `identity` porte déjà le contexte de requête.

## Conséquences (code, données, migration, réversibilité)

Une ligne de graphe, une ligne du script. Aucun effet sur les données. Réversible en retirant l'arête si le contexte d'accès passe un jour dans `core`. `docs/dossier-technique.md` (§ graphe) garde l'ancien tracé : le pack prime (§2.2).
