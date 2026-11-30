---
name: ajouter-module
description: Créer un nouveau module backend Kimoko sous kimoko.modules.<module> ou ajouter une dépendance entre modules. Structure hexagonale légère, façade api.py, couches import-linter, README du module.
---

# Ajouter un module (ou une dépendance entre modules)

## Avant tout

- Le module doit figurer au catalogue (`docs/ARCHITECTURE.md` §4) et dans l'arborescence de référence (`CLAUDE.md` §6). Un module hors catalogue exige un ADR (skill `rediger-adr`).
- Un module de phase 2+ (`knowledge`, `ai`, `immersion`, `laboratory`, `transmission`, `watch`) n'existe que comme **paquet vide** : `__init__.py` + `README.md` d'une ligne, aucune logique (`CLAUDE.md` §6, `ARCHITECTURE.md` §18).
- Nom Python : `kimoko.modules.<module>` en `snake_case`. Aucune autre forme (`CLAUDE.md` §0.1).

## Structure à créer

Reprendre exactement l'arborescence de `docs/ARCHITECTURE.md` §6.1 : `api.py`, `router.py`, `domain/`, `services/`, `repositories/`, `models.py`, `schemas.py`, `tasks.py`, `handlers.py` (ARCH-02), `policies.py`, `README.md`. Rôle de chaque fichier : `CLAUDE.md` §7.2.

Règles à respecter (`ARCHITECTURE.md` §6.2, §6.3) :

- `domain/` est pur : pas d'E/S, pas de SQLAlchemy ; seulement stdlib, Pydantic/dataclasses, `core.ids`, `core.clock`, `core.errors`.
- Les services reçoivent leurs dépendances par injection et renvoient des DTO ou dataclasses, jamais des modèles ORM.
- `api.py` n'expose que services, DTO et exceptions du module ; jamais un modèle ORM ni un dépôt.
- `policies.py` enregistre les règles auprès de `AccessPolicy` (`SECURITY_MODEL.md` §6).

## Placer le module dans les couches

1. Situer le module dans l'ordre des couches (`CLAUDE.md` §7.2, `ARCHITECTURE.md` §5.2). Un module ne dépend que des couches inférieures.
2. Mettre à jour le contrat `layers` d'`import-linter` et vérifier `scripts/check_module_boundaries.py` (`ARCHITECTURE.md` §5.3).
3. Toute nouvelle dépendance entre modules passe **par `api.py`** et doit apparaître dans le graphe autorisé (`ARCHITECTURE.md` §5.1). Si elle n'y est pas : ADR + mise à jour du graphe dans la même PR.
4. Communication asynchrone : événement de domaine via l'outbox (skill `ajouter-tache-asynchrone`).
5. `public_api/` n'importe jamais `kimoko.modules.*` (`CLAUDE.md` §7.2, §14).

## README du module

Une page : responsabilité, façade exposée, événements émis et consommés (`ARCHITECTURE.md` §6.1, §11).

## Terminé quand

- `make lint` est vert (ruff, mypy strict, import-linter, frontières de modules, noms interdits).
- Le domaine a ses tests unitaires (couverture ≥ 90 %, `CLAUDE.md` §11).
- `ARCHITECTURE.md` (§4, §5.1, §22) est mis à jour si le catalogue ou le graphe change.
- Définition de « terminé » complète : `CLAUDE.md` §13.
