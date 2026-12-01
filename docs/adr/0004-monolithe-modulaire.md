# 0004 — Monolithe modulaire, façades `api.py`, contrats d'import

- Statut : accepté (par Gael le 01/12/2026)
- Date : 30/11/2026
- Tâche : E0 (E0.1, E0.5)
- Règles concernées : décision ✅ « application unique découpée en modules » ; précisions ARCH-01, ARCH-02

## Contexte

Le document global impose une application unique découpée en modules et exclut Kafka et Kubernetes en phase 1 ✅. Les phases 2 à 4 ajouteront des modules (`knowledge`, `ai`, `immersion`, `laboratory`, `transmission`, `watch`) : leurs frontières doivent être figées dès maintenant pour éviter un enchevêtrement impossible à défaire.

## Décision

- Un seul dépôt, un seul paquet Python `kimoko`, des modules sous `backend/src/kimoko/modules/<module>/` avec la structure commune de `CLAUDE.md` §7.2 (`api.py`, `router.py`, `domain/`, `services/`, `repositories/`, `models.py`, `schemas.py`, `tasks.py`, `handlers.py`, `policies.py`, `README.md`).
- Un module n'importe un autre module **que par son `api.py`** ; il est seul propriétaire de ses tables.
- Ordre des couches imposé (`CLAUDE.md` §7.2, `docs/ARCHITECTURE.md` §5), sans cycle ; `domain/` est pur (aucune E/S).
- Communication asynchrone entre modules par événement de domaine écrit dans l'outbox, dans la même transaction (détail : ADR 0005).
- Les modules des phases 2+ existent dès E0 comme paquets vides (`__init__.py` + `README.md` d'une ligne) et figurent dans les contrats d'import.
- **ARCH-01** : `page` et `block` sont créées par `documents` ; la transition vers `archived` et l'écriture du sceau appartiennent à `archiving`, via l'opération réservée `documents.api.mark_page_archived(...)`, appelable uniquement par `archiving`.
- **ARCH-02** : les réactions aux événements sont dans `handlers.py`, distinct de `tasks.py`.
- Vérification automatique : `import-linter` et `backend/scripts/check_module_boundaries.py`, exécutés par `make lint` et la CI. Les modifier pour faire passer un changement est interdit (`CLAUDE.md` §14).

## Options écartées

| Option | Raison |
|---|---|
| Microservices | Contraire à la décision ✅ ; coût d'exploitation et de cohérence transactionnelle injustifié. |
| Monolithe sans frontières vérifiées | Les frontières s'érodent dès les premières tâches ; l'extraction future d'un module devient impossible. |
| Découpage par couches techniques globales (`models/`, `services/` au niveau du projet) | Mélange les domaines et masque la propriété des tables. |

## Conséquences (code, données, migration, réversibilité)

- Ajouter un module ou une dépendance entre modules passe par la skill `/ajouter-module` et, si l'ordre des couches change, par un ADR.
- Un module peut être extrait en service plus tard en remplaçant sa façade par un client, sans toucher aux autres modules.
- Réversibilité : bonne vers un découpage en services ; le retour à un monolithe sans frontières n'est pas envisagé.
