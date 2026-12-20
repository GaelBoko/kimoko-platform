# Rapport de fin d'epic E8 — Scellement du document, erratum, chronologie

- Date : 20/12/2026
- Branche : `docs/E8-rapport-fin-epic`, depuis `main` (3ac7f0b)
- Rédigé par : Claude Code, pour Gael

**État : les quatre tâches de l'epic (back-end et front) sont fusionnées dans `main`. L'epic n'est pas close : le critère « P6 et P7 passent en e2e » n'est pas satisfait (voir « Critères d'acceptation »).**

Avancement de la phase 1 : non recalculé ici. La dernière valeur notée est 57 % avant E8.4 ; elle doit être recalculée depuis `docs/ROADMAP.md`.

## Ce qui est livré

| Tâche | Back-end | Front |
|---|---|---|
| E8.1 Sceller un document | PR n°40 (82cc556) : `DocumentSealService`, trigger `trg_a_document_sealed`, migration `E8_1_document_seal` (ADR 0052) | PR n°42 (b90c1fd) : scellement depuis l'écran du document |
| E8.2 Erratum | PR n°44 (3b1951b) : `POST /pages/{id}/errata`, vue `v_page_errata`, `corrects_page` et `errata` au détail d'une page, migration `E8_2_page_errata` | PR n°47 (7e62f34) : « Préparer un erratum » et renvois dans les deux sens |
| E8.3 Chronologie | PR n°45 (2e65d54) : `GET /documents/{id}/timeline`, tri par date de début puis numéro, non datées à part, `from`/`to` par chevauchement, curseur | PR n°46 (2f7091f) : écran « Lire dans le temps » |
| E8.4 Lien « suite » | PR n°48 (12784ac) : refus de cycle en 422 (service et trigger, verrou consultatif), `continues` et `followed_by` au détail, migration `E8_4_document_continuation_cycle` (ADR 0053) | PR n°49 (3ac7f0b) : « Suite de » et « Suivi par », champ de modification, message de boucle |

Fiches de recette : [RCT-E8-01](../recette/RCT-E8-01-sceller-un-document.md) à [RCT-E8-08](../recette/RCT-E8-08-lier-un-document-a-sa-suite-a-l-ecran.md), toutes indexées, **aucune n'a été jouée**. Les numéros pairs côté écran n'existent pas partout : 01 et 02 (sceller), 03 et 06 (erratum), 04 et 05 (chronologie), 07 et 08 (suite).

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
