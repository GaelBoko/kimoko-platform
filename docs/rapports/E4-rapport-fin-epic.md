# Rapport de fin d'epic E4 — Documents, pages et blocs en construction

- Date : 08/12/2026
- Branche : `epic/E4-documents` (front `epic/E4-front` fusionné, 11534eb), **pas encore fusionnée dans `main`**
- Rédigé par : Claude Code, pour Gael

**État : toutes les tâches sont fusionnées, mais l'epic n'est pas close.** Le critère bloquant « P1 et P2 passent en test e2e » n'est pas vérifié : les parcours sont écrits, ils n'ont pas été exécutés en entier sur le code fusionné.

Vérifications du 08/12/2026 sur 11534eb : 1227 tests back-end réussis (suite complète) ; 117 tests de la PWA et 6 du portail ; ruff, mypy strict, import-linter, frontières de modules, noms interdits, ESLint, Prettier, TypeScript et build front sans erreur.

## Ce qui est livré

| Tâche | Contenu |
|---|---|
| E4.1a–b | Tables `document`, `document_member`, `page`, `block`, `source_type`, `source`, `block_source`, `consent`, `status_change`, `validation_transition_rule`, triggers et RLS |
| E4.2 | Documents : création, « Mes documents », lecture, modification (ETag / `If-Match`) |
| E4.3 | Pages en construction : ajout, modification, suppression, réordonnancement |
| E4.4a–b | Texte riche à schéma fermé, limite de taille des requêtes, blocs texte, image, PDF et audio |
| E4.5a–c | Sources, statut et validation d'un bloc, consentements avec preuve et nom chiffré ; retrait d'une source qui annule l'examen |
| E4.6 | Contributeurs invités, visibilité `org` / `restricted` |
| E4.7a–h | PWA : « Mes documents », « Atelier », « Éditeur de page », envoi de fichiers avec reprise, badges de confiance, sources, invités, parcours Playwright P1 et P2 |
| F0–F2b | Consignes et rôles du front, corrections d'audit, socle visuel « Le Registre » avec palette sombre |

Fiches [RCT-E4-01](../recette/RCT-E4-01-creer-un-document.md) à 07 (API) et 10 à 20 (écrans), toutes **non jouées** (démonstrations en pause) ; certaines étapes des fiches 19 et 20 ont été essayées par un navigateur piloté sur une pile jetable.

ADR [0023](../adr/0023-brouillons-des-fonds-institutionnels.md) à [0027](../adr/0027-contributeurs-invites.md), tous acceptés (H-33 à H-36, consentements d'un brouillon).

## Critères d'acceptation

| Critère | Vérifié par | Réserve |
|---|---|---|
| ⛔ P1 et P2 passent en test e2e | `frontend/e2e/tests/p1-…`, `p2-…` | **Non vérifié** : pas d'exécution complète. Aucun workflow CI ne les lance (`.github/workflows/e2e.yml` absent) |
| ⛔ Brouillon visible de l'auteur et des invités seulement (R1, DOM-12) | `test_documents_api.py`, `test_pages_api.py`, `test_guests_api.py` | Fonds institutionnels : chacun voit aussi les brouillons qu'il a créés (H-33) |
| ⛔ Un invité ne peut ni archiver ni sceller | `test_access_policy.py` (refus d'archiver) | Testé sur la matrice des droits seulement, et pour l'archivage : les endpoints arrivent en E5 et E8 |
| Deux modifications concurrentes → 412 | `test_pages_api.py` | — |
| Document `restricted` lisible des seules personnes prévues (SEC-02) | `test_guests_api.py` | — |
| `validated` / `rejected` sans `validated_by` refusé par la base (DB-12) | `test_document_tables.py` (`ck_block_validated_fields`) | — |
| ProseMirror trop gros ou trop profond refusé (SEC-11) | `test_richtext.py`, `test_blocks_api.py` | — |

## Écarts et limites à connaître

- **Pas de mise en forme dans l'écran** (gras, titres, listes, liens) : l'éditeur riche n'est pas ajouté ; un texte déjà mis en forme reste en lecture seule.
- **Sans écran** : changement de statut et de validation, confirmation du type de source, consentements et sensibilité d'un bloc (disponibles par l'API).
- **Manques de l'API signalés par le front** : nom d'un fichier ajouté, adresse des invités.
- **Envoi de fichiers** : empreinte calculée en mémoire (risque sur téléphone pour un gros fichier) ; reprise tant que la page reste ouverte seulement.
- **Droits** : un administrateur peut inviter une autre personne, qui verra les brouillons (opération journalisée) ; une réadhésion réactive une ancienne invitation (ADR 0027).
- **Mise en page** : les maquettes de « Mes documents », de l'Atelier et de l'Éditeur ne sont pas toutes appliquées (F3 à F5).
- **Non livrés** : export d'une source, lecture d'une preuve de consentement (E10), citation d'une page.

## Reporté (avec sa tâche cible)

- Triggers d'immutabilité, `trg_document_state` et `trg_documented_fact_requires_source` : E5.5. Ils devront laisser évoluer le statut et la validation d'un bloc archivé.
- **INV-7** : retirer la seule source archivée d'un « fait documenté » d'origine IA n'est pas refusé (aucune IA n'écrit avant la phase 2) : à traiter avec E5.5.
- Trigger de document scellé : E8.
- Limitation de débit (sondage des adresses de membres) : E15.
- Réadhésion et anciennes invitations : E13.

## Pour clore l'epic

1. Exécuter P1 et P2 sur la pile de développement (images reconstruites, base migrée, `author@dev.local` avec le rôle `author`, `guest@dev.local` membre) et noter le résultat ici.
2. Jouer les fiches quand les démonstrations reprennent.
3. Fusionner `epic/E4-documents` dans `main`, sur décision de Gael.
4. Démarrer E5, sur instruction.
