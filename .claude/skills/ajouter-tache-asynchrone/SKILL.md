---
name: ajouter-tache-asynchrone
description: Ajouter une tâche Procrastinate, un événement de domaine ou un handler Kimoko (outbox transactionnelle, idempotence, organization_id, files et workers, traitements lourds hors requête HTTP).
---

# Ajouter une tâche asynchrone, un événement ou un handler

## Quand

- Un traitement lourd (OCR, conversion, rendu, contrôles, génération publique, empreinte d'un gros fichier) : toujours en tâche, **jamais dans une requête HTTP** (`CLAUDE.md` §7.3).
- Une réaction d'un module à ce qui se passe dans un autre : événement de domaine + handler, jamais un appel synchrone hors façade (`CLAUDE.md` §7.2).

## Événement de domaine

1. Vérifier qu'il figure au catalogue (`docs/ARCHITECTURE.md` §11, `docs/DOMAIN_MODEL.md` §11). Sinon l'y ajouter dans la même PR.
2. L'écrire dans l'outbox (`core.events`) **dans la même transaction** que la modification métier (`ARCHITECTURE.md` §9.1, `CLAUDE.md` §9.2).
3. Charge utile : identifiants et métadonnées seulement, jamais de contenu documentaire ni de donnée personnelle (`CLAUDE.md` §3).

## Tâche ou handler

- Tâche : `modules/<m>/tasks.py`, nom `<module>.<verbe>_<objet>` (`CLAUDE.md` §9.2). Handler d'événement : `modules/<m>/handlers.py` (ARCH-02, `ARCHITECTURE.md` §6.1).
- Handler : toujours `core.handlers.event_handler` (idempotence `processed_event`, ARCH-04, `ARCHITECTURE.md` §9.2) ; l'effet s'écrit avec le `UnitOfWork` reçu, jamais dans une autre transaction.
- Choisir la file et le worker selon `ARCHITECTURE.md` §10.1. Conversions et OCR uniquement dans `worker-ingest`, sans réseau sortant (`CLAUDE.md` §10.3, `SECURITY_MODEL.md` §12.4). Écriture dans la zone publique uniquement depuis le worker `publisher` (`CLAUDE.md` §7.1).
- Respecter les règles communes de `ARCHITECTURE.md` §10.2 : idempotente, rejouable, porte `organization_id`.
- Le worker fixe `app.current_org_id` depuis la charge utile et passe par un `UnitOfWork` (`CLAUDE.md` §10.1).
- Acteur : l'utilisateur déclencheur ou un acteur système nommé aux permissions explicitement listées, jamais « tous les droits » (`SECURITY_MODEL.md` §6.3).
- Une tâche qui traverse les organisations suit `DATABASE_DESIGN.md` §4.5.
- Tâche planifiée : l'ajouter au tableau de `docs/DEPLOYMENT.md` §19.

## Tests

- Unitaires sur la logique, intégration avec Testcontainers.
- Idempotence : un événement rejoué n'a qu'un effet métier (`tests/integration/core/`, `ARCHITECTURE.md` §20).
- Traitements réels lents (OCR, transcription) marqués `@pytest.mark.slow` (`CLAUDE.md` §11).

## Terminé quand

- Catalogue des tâches (`ARCHITECTURE.md` §10.3) et des événements (§11) à jour.
- Définition de « terminé » complète : `CLAUDE.md` §13.
