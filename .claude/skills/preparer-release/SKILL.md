---
name: preparer-release
description: Préparer une version Kimoko et son plan de retour arrière : versionnement, vérifications avant staging, procédure de mise à jour, sauvegarde, tests de fumée, rollback sans perte de page archivée.
---

# Préparer une release et son retour arrière

Claude Code **prépare** : notes de version, liste de contrôle, vérifications locales et en CI. Il n'exécute jamais une commande contre un environnement autre que le développement local ou les conteneurs de test (`CLAUDE.md` §8.4). Toute action sur staging ou production est faite par une personne.

## 1. Contenu de la version

- Version sémantique `MAJEUR.MINEUR.CORRECTIF` : un ensemble cohérent d'images + migrations + contrats OpenAPI (`docs/DEPLOYMENT.md` §15.1).
- Notes de version en français : epics et tâches livrés, migrations (réversibles ou non), changements de contrat, nouvelles variables de configuration (`DEPLOYMENT.md` §8.2), runbooks touchés.
- Un changement d'API incompatible n'entre pas dans `/v1` (`docs/API_SPECIFICATION.md` §15.2).

## 2. Vérifications avant de proposer la version

- `make ci` vert (lint, tests, migrations up/down, build) et `make images` (`CLAUDE.md` §8.1).
- Analyse des dépendances et images (pip-audit, pnpm audit, Trivy, gitleaks) sans alerte bloquante (`docs/SECURITY_MODEL.md` §20).
- Migrations : liste de contrôle `docs/DATABASE_DESIGN.md` §20.2 ; toute migration non réversible a son ADR et impose une fenêtre de maintenance sans écriture (`DEPLOYMENT.md` §15.3).
- Avant la première mise en production du pilote : critères de sortie de phase 1 (`docs/ROADMAP.md` §5.1) et règle « pas de donnée réelle avant E13 et E15 » (`ROADMAP.md` §1 point 6).

## 3. Procédure à joindre

Reprendre les neuf étapes de `DEPLOYMENT.md` §15.2 (staging et recette P1–P12, annonce, sauvegarde vérifiée, maintenance, `migrate`, redémarrage progressif, tests de fumée et vérification de la chaîne d'audit, surveillance 24 h), en précisant pour cette version ce qui est concerné.

## 4. Plan de retour arrière

Pour chaque cas de `DEPLOYMENT.md` §15.3, dire lequel s'applique et comment :

- sans migration : images précédentes par empreinte ;
- migration réversible : `alembic downgrade` vers la révision précédente, puis images précédentes ;
- migration non réversible : restauration PITR, avec perte des opérations intermédiaires.

**Une page archivée après la mise à jour ne doit jamais être perdue par un retour arrière** : en cas de doute, corriger en avant (DEP-17).

## 5. Restitution

Une PR ou un document qui contient : numéro de version, notes, liste de contrôle cochée, procédure, plan de retour arrière. Les runbooks concernés (`DEPLOYMENT.md` §20, `docs/runbooks/`) sont mis à jour dans la même PR.
