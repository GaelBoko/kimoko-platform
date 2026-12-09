# Rapport de fin d'epic E4 — Documents, pages et blocs en construction

- Date : 08/12/2026 ; mise à jour du front le 09/12/2026 (F3 à F14)
- Branche : `epic/E4-documents` (front `epic/E4-front` fusionné jusqu'à 11534eb à la date du 08/12), **pas encore fusionnée dans `main`**. Depuis, le front a continué sur `epic/E4-front` (1121363, 09/12) : voir « Mise à jour du front » ; ces tâches **ne sont pas** dans `epic/E4-documents`.
- Rédigé par : Claude Code, pour Gael

**État : toutes les tâches sont fusionnées, mais l'epic n'est pas close.** Le critère bloquant « P1 et P2 passent en test e2e » n'est pas vérifié : les parcours sont écrits, ils n'ont pas été exécutés en entier sur le code fusionné.

Vérifications du 08/12/2026 sur 11534eb (le front a été revérifié le 09/12, voir plus bas) : 1227 tests back-end réussis (suite complète) ; 117 tests de la PWA et 6 du portail ; ruff, mypy strict, import-linter, frontières de modules, noms interdits, ESLint, Prettier, TypeScript et build front sans erreur.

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
| F3–F14 | Voir « Mise à jour du front (09/12/2026) » |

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
- **Sans écran** : confirmation du type de source (disponible par l'API). Le statut d'un bloc, sa sensibilité et les consentements (de bloc et de page) ont maintenant un écran (F6, F7, F11).
- **Manques de l'API signalés par le front** : nom d'un fichier ajouté, adresse des invités.
- **Envoi de fichiers** : l'empreinte est maintenant calculée par tranches de 512 Kio (plus de fichier entier en mémoire) ; reprise tant que la page reste ouverte seulement.
- **Droits** : un administrateur peut inviter une autre personne, qui verra les brouillons (opération journalisée) ; une réadhésion réactive une ancienne invitation (ADR 0027).
- **Non livrés** : export d'une source, lecture d'une preuve de consentement (E10), citation d'une page.

## Mise à jour du front (09/12/2026)

Branche `epic/E4-front`, 1121363, poussée. Une tâche = une branche fusionnée `--no-ff`.

| Tâche | Contenu | Fiche |
|---|---|---|
| F3, F4, F5 | « Mes documents », l'Atelier et l'Éditeur de page présentés en registre | RCT-E4-22, 23, 24 |
| F6 | Qualifier un bloc (statut, raison, examen, historique) | RCT-E4-25 |
| F7 | Sensibilité d'un bloc, enregistrer et révoquer ses consentements | RCT-E4-26 |
| F8 | Contrôle des parcours sur stockage réel | (retouches des fiches 24 et 26) |
| F9 | Clavier et lecteur d'écran de l'éditeur : focus conservé, résultats annoncés | RCT-E4-27 |
| F10 | LCP : routes chargées à la demande, formats de date partagés, pas de requête de favicon | — |
| F11 | Consentements d'une page entière (la relecture de la page suit le changement d'ETag) | RCT-E4-28 |
| F12 | Revue de cohérence : formats de date partagés, clé i18n inutilisée retirée | — |
| F13 | `aria-disabled` et garde dans le gestionnaire au lieu de `disabled` natif sur les boutons d'envoi | RCT-E4-29 |
| F14 | Métadonnées OIDC statiques : plus d'aller-retour `.well-known` à la connexion | — |
| (hors tâche F) | Empreinte des gros fichiers par tranches ; « Réessayer » relit la liste après un rafraîchissement échoué | RCT-E4-21 |

Vérifications du 09/12/2026 sur 1121363 : PWA 167 tests, portail 6 tests, ESLint, TypeScript, Prettier, `check_forbidden_names` et build sans erreur. Contrôles en navigateur réel sur une pile jetable (375, 768 et 1440 px) : axe sans violation, aucune erreur console sur les écrans contrôlés ; Membres et invitations non vérifiés à F13 (administrateur avec second facteur absent de la pile), couverts par tests unitaires seulement.

Fiches RCT-E4-21 à 29 : **non jouées**. Les fiches RCT-E4-08 et 09 n'existent pas (numéros sautés entre 07 et 10) ; à décider s'il faut les écrire ou les laisser vides.

**Performance (LCP de « Mes documents »)** : mesuré à froid, CPU ×4, 1,6 Mbps, 150 ms : médiane **3 892 ms** avant F14, **3 792 ms** après. La cible de 2,5 s n'est **pas atteinte**. Pistes non faites : lancer la lecture des documents en parallèle de `me` (revue de sécurité INV-5 nécessaire), police `texte-600` (34 Ko, impact sur le LCP non démontré), calcul JS entre `token` et `me` (à profiler).

**Rappel** : `e2e.yml` est toujours absent de `.github/workflows` ; P1 et P2 ne sont toujours pas exécutés en entier (critère bloquant inchangé).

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
