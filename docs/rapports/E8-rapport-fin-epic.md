# Rapport de fin d'epic E8 — Scellement du document, erratum, chronologie

- Date : 20/12/2026
- Branche : `docs/E8-rapport-fin-epic`, depuis `main` (3ac7f0b)
- Rédigé par : Claude Code, pour Gael

**État : les quatre tâches de l'epic (back-end et front) sont fusionnées dans `main`. L'epic n'est pas close : le critère « P6 et P7 passent en e2e » n'est pas satisfait (voir « Critères d'acceptation »).**

Avancement de la phase 1 : **54 tâches sur 93, soit environ 58 %**. C'est le décompte des rapports précédents (53 sur 93 après E8.3, plus E8.4). Il n'a pas été recompté ligne par ligne dans `docs/ROADMAP.md` : toutes ses lignes de tâche ne portent pas la mention « (faite) » et une recherche simple y trouve 90 lignes, pas 93 ; l'écart n'est pas expliqué.

## Ce qui est livré

| Tâche | Back-end | Front |
|---|---|---|
| E8.1 Sceller un document | PR n°40 (82cc556) : `DocumentSealService`, trigger `trg_a_document_sealed`, migration `E8_1_document_seal` (ADR 0052) | PR n°42 (b90c1fd) : scellement depuis l'écran du document |
| E8.2 Erratum | PR n°44 (3b1951b) : `POST /pages/{id}/errata`, vue `v_page_errata`, `corrects_page` et `errata` au détail d'une page, migration `E8_2_page_errata` | PR n°47 (7e62f34) : « Préparer un erratum » et renvois dans les deux sens |
| E8.3 Chronologie | PR n°45 (2e65d54) : `GET /documents/{id}/timeline`, tri par date de début puis numéro, non datées à part, `from`/`to` par chevauchement, curseur | PR n°46 (2f7091f) : écran « Lire dans le temps » |
| E8.4 Lien « suite » | PR n°48 (12784ac) : refus de cycle en 422 (service et trigger, verrou consultatif), `continues` et `followed_by` au détail, migration `E8_4_document_continuation_cycle` (ADR 0053) | PR n°49 (3ac7f0b) : « Suite de » et « Suivi par », champ de modification, message de boucle |

Fiches de recette : [RCT-E8-01](../recette/RCT-E8-01-sceller-un-document.md) à [RCT-E8-08](../recette/RCT-E8-08-lier-un-document-a-sa-suite-a-l-ecran.md), toutes indexées, **aucune n'a été jouée**. Par sujet (API puis écran) : 01 et 02 (sceller), 03 et 06 (erratum), 04 et 05 (chronologie), 07 et 08 (suite).

ADR : [0052](../adr/0052-sceller-un-document.md) et [0053](../adr/0053-lien-suite-entre-documents.md), tous deux **proposés**, à accepter par Gael. E8.2 et E8.3 n'ont pas d'ADR.

## Critères d'acceptation

| Critère | Vérifié par | Réserve |
|---|---|---|
| ⛔ P6 et P7 passent en e2e | — | **Non satisfait.** Il n'existe que `p1-create-document.spec.ts` et `p2-compose-pages.spec.ts` dans `frontend/e2e/tests/`. Aucun scénario e2e de scellement ni d'erratum. |
| ⛔ INV-10 couvert par un test d'invariant | `backend/tests/invariants/test_inv_10_document_sealed.py` | — |
| Sceller avec un brouillon restant → `DRAFT_PAGES_REMAIN` | `test_inv_10_document_sealed.py` (brouillon), `tests/integration/archiving/test_document_seal_api.py` (code d'erreur) | — |
| Sceller sans page archivée est refusé (DOM-06) | `test_inv_10_document_sealed.py` (document sans page archivée ; page retirée comptée comme archivée) | — |
| ⛔ Après scellement, aucune page ni erratum ne s'ajoute, par l'API comme en SQL direct (DOM-09) | `test_inv_10_document_sealed.py` (SQL direct et API), `tests/integration/documents/test_erratum_api.py` | Le refus de l'erratum à l'écran se joue à la main (course entre deux onglets, RCT-E8-06). |
| Un document scellé ne change plus, sauf sa visibilité interne (DB-23) | `test_inv_10_document_sealed.py` | — |

Autres couvertures : `test_page_errata_sql.py` (erratum en SQL), `test_timeline_api.py` et `test_timeline_rules.py`, `test_continuation_api.py`, `test_document_continuation_sql.py` et `test_continuation_rules.py`. Côté front : `sealDocument.test.tsx`, `erratum.test.tsx`, `timeline.test.tsx`, `continuation.test.tsx`.

## Écarts et limites à connaître

- **Pas d'e2e P6/P7** (voir ci-dessus). C'est le seul critère de l'epic non satisfait.
- **Aucune démonstration 🎬 jouée** (erratum, renvoi, scellement, disparition du bouton « Ajouter une page », refus de l'API). Les fiches existent, les démonstrations sont en pause.
- **Champ « Suite de » limité** : la liste des candidats est la première page de la liste des documents, sans recherche ni pagination. Un document plus ancien ne peut pas être choisi à l'écran.
- **Timeline, points signalés dans la PR n°46** : `PageOut` n'a ni statut, ni origine, ni niveau de validation, ni identifiant de citation, ni `is_unsourced` ; la timeline n'affiche donc pas `ContentBadges`, `Citation` ni `Unsourced`. Le numéro de la page corrigée n'est pas dans `PageOut` alors que `CorrectedPageOut {id, number}` existe au schéma. « Lire dans le temps » n'est pas dans `docs/glossary.md` (à confirmer ou ajouter). Rendu à 375 px et contrastes de la timeline non mesurés.
- **Test instable côté front** : `pageEditor.test.tsx` a dépassé son délai une fois sous charge pendant la suite complète d'E8.4 ; il passe seul.

## Vérifications du back-end sur E8.4

Suite complète du back-end lancée sur `cb7f321` (E8.4, avant la fusion), le 19/12/2026 : **1963 réussis, 5 ignorés, 4 échecs et 7 erreurs**, en 20 h 43 d'horloge pour plus de 40 min de processeur au dernier relevé (le poste a été mis en veille). La suite n'est donc **pas verte telle quelle**.

À la relance des tests concernés, tous réussissent sauf un :

- `test_handlers.py` et `test_rerun_recognition.py` : 19 réussis ; `test_dispatcher`, `test_me_api`, `test_members_api`, `test_archive_api` : réussis. Les erreurs de la suite complète étaient intermittentes. Chaque cause n'a pas été relue une par une ; la mise en veille du poste est l'explication la plus plausible, **non vérifiée**.
- `tests/integration/core/test_audit_log.py::test_a_thousand_concurrent_operations_make_a_gap_free_valid_chain` : échec `QueuePool limit of size 20 overflow 10 reached, connection timed out, timeout 30.00` (482 opérations sur 1000). Sur `cb7f321` il a échoué deux fois (dans un lot de 37 tests, puis seul en 76 s) et réussi deux fois (33 s et 38 s). Sur `7e62f34` (avant E8.4) il a réussi trois fois sur trois (41 s, 44 s, 57 s).

**Conclusion prudente** : le test dépend du débit de la machine (1000 opérations, pool de 20 connexions, délai de 30 s). Rien dans E8.4 ne touche au journal. Ce lien n'est pas prouvé : cinq passages seulement, un seul échec reproduit hors suite, cause de la lenteur non identifiée. À traiter comme un défaut de test instable (délai ou taille du pool de la fixture), hors périmètre d'E8.

Vérifications propres à E8.4 : migration `e8_4_private_continuation_cycle` testée en montée et descente (`tests/integration/migrations`), 34 tests ciblés réussis (documents, continuation, migrations) après correction du trigger pour laisser l'auto-référence au CHECK `ck_document_not_self_continuation`. Le test de deux `PATCH` concurrents donne un 200 et un 422 ; on ne sait pas si le 422 vient du service ou du trigger (même réponse).

## Reporté (avec sa tâche cible)

- **Scénarios e2e P6 et P7** : à écrire (tâche à décider).
- **Statut, origine, validation et citation dans la timeline** : après évolution de `PageOut` côté back.
- **Recherche ou pagination du champ « Suite de »** : sur instruction.

## Pour clore l'epic

1. Décider où écrire les scénarios e2e P6 et P7, et les ajouter.
2. Jouer les fiches RCT-E8-01 à 08 quand les démonstrations reprennent.
3. Accepter ou corriger les ADR 0052 et 0053.
4. Trancher les points de la timeline (glossaire, `PageOut`).
5. Recalculer l'avancement de la phase 1, puis démarrer E9 (recherche privée) sur instruction.
