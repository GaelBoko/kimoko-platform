---
name: verifier-invariants
description: Vérifier avant PR qu'un changement Kimoko respecte les 12 invariants INV-1 à INV-12, les interdits absolus et les contrôles automatiques (tests d'invariants, canaris, frontières de modules, check_forbidden_names).
---

# Vérifier les invariants et les interdits

À dérouler sur le diff avant d'ouvrir une PR, et dès qu'un test d'invariant ou de sécurité échoue.

## 1. Quels invariants sont touchés

Pour chaque fichier modifié, se demander lequel des douze invariants de `CLAUDE.md` §3 il approche. Repères :

| Si le diff touche… | Invariants à revoir |
|---|---|
| `page`, `block`, archivage, erratum, retrait | INV-1, INV-2, INV-10 |
| publication, publisher, zone publique, portail | INV-3, INV-8, INV-9, INV-11, INV-12 |
| requête, liste, recherche, compteur, export, notification | INV-4, INV-5, INV-9 |
| opération métier, journal | INV-6 |
| statut, origine, validation, IA | INV-7 |
| contrôles de publication | INV-11 |
| sensibilité, consentements | INV-12 |

L'epic qui crée ou renforce chaque invariant est dans `docs/ROADMAP.md` §8.

## 2. Double garantie

Chaque invariant touché doit rester garanti **à deux niveaux** : applicatif **et** structurel (contrainte, trigger, droits, séparation physique), selon les colonnes de `CLAUDE.md` §3. Un changement qui retire l'un des deux niveaux est un défaut.

## 3. Tests

- `tests/invariants/test_inv_NN_<nom>.py` ajouté ou mis à jour, vérifiant **par l'API et par SQL direct** avec `app_rw` (`CLAUDE.md` §11).
- Test canari si des données sont exposées (`docs/SECURITY_MODEL.md` §20).
- `make test-invariants` vert.
- **Ne jamais** modifier, affaiblir, `skip`, `xfail` ou supprimer un test d'invariant ou de sécurité pour le faire passer (`CLAUDE.md` §11, §14). Un échec sans cause évidente dans le code de la tâche : s'arrêter et demander (`CLAUDE.md` §12.6).

## 4. Contrôles automatiques

`make lint` doit être vert, en particulier (`docs/ARCHITECTURE.md` §20) :

- `import-linter` et `scripts/check_module_boundaries.py` (couches, façades, domaine pur, ORM confiné, publisher seul écrivain) ;
- `scripts/check_forbidden_names.py` : aucune occurrence de l'ancien nom du produit hors des deux endroits autorisés (`CLAUDE.md` §0) ; aucun namespace `Kimoko.Xxx`, aucun `.sln` ;
- `tests/security/test_compose_isolation.py` si `infra/` change.

## 5. Interdits absolus

Relire la liste de `CLAUDE.md` §14 ligne par ligne contre le diff. Points souvent manqués :

- `datetime.now()` ou identifiant généré hors `core.clock` / `core.ids` ;
- post-filtrage de résultats déjà classés ou comptés ;
- contrôle `uncertain`, `error` ou `skipped` traité comme succès ;
- contenu documentaire ou donnée personnelle dans un journal ;
- type d'API écrit à la main côté TypeScript.

## Résultat

Lister dans la description de PR : invariants touchés, test correspondant pour chacun, hypothèses appliquées (`CLAUDE.md` §9.6, §12.4).
