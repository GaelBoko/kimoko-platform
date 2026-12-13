# Rapport de fin d'epic E5 — Archivage et scellement d'une page

- Date : 13/12/2026
- Branche : `epic/E5-archiving` (22a674f) **plus E5.8**, écrit depuis `task/E5.8-seal-verify` (3f2396a). Rien n'est fusionné dans `main`.
- Rédigé par : Claude Code, pour Gael

**État : le back-end de l'epic est complet, l'epic n'est pas close.**

- **E5.8 (PR n°14)** : au 13/12, `origin/epic/E5-archiving` ne contient pas encore 3f2396a. Tu m'as indiqué que la PR était fusionnée, mais le remote ne le montre pas. Ce rapport la compte comme **en attente de fusion** (à corriger si la fusion apparaît).
- **Front E5.9** : il est dans `epic/E5-front` (12be025), pas dans `epic/E5-archiving`.
- **Critère bloquant ⛔ « P3 passe en e2e »** : non vérifié. Aucun parcours P3 n'est écrit (`frontend/e2e/tests` ne contient que P1 et P2).

Vérifications : dernière suite complète sur la branche E5.8, 1498 tests back-end réussis. Elle a montré deux incidents, tous deux verts au second passage : un échec intermittent de `test_org_a_cannot_write_for_org_b[page]` et une coupure de connexion Docker sous Windows dans `test_blocks_api.py`. Ruff, mypy strict, import-linter, frontières de modules et noms interdits sont sans erreur. Je n'ai pas relancé la suite pour ce rapport, qui ne touche que de la documentation. Le front n'a pas été relancé non plus.

Avancement de la phase 1 : environ 43 tâches sur 93, soit **46 %**.

## Ce qui est livré

| Tâche | Contenu |
|---|---|
| E5.1 | Contrôles avant archivage R5 (`prechecks.py`), droits et fichiers (ADR 0032) |
| E5.2a–b | Prototype puis rendu PDF/A (WeasyPrint) et validation veraPDF dans l'image `kimoko-backend` (ADR 0029) |
| E5.3 | `POST /pages/{id}/archive:preview` et `archive_token` ; lien d'aperçu et plafond (ADR 0033, 0034) |
| E5.4a | Tables `page_seal`, `page_key` et droits associés |
| E5.4b | Noyau du scellement : manifeste canonique (RFC 8785), `sealed_hash`, clé de page (ADR 0035) |
| E5.4c | `POST /pages/{id}/archive` transactionnel : numéro vérifié, copie vers `archive` sous Object Lock, scellé, journal, outbox, idempotence |
| E5.5 | Triggers d'immutabilité de la page, du bloc et des sources d'un bloc, `trg_document_state`, `trg_documented_fact_requires_source` |
| E5.6 | Archivage groupé : une transaction par page, 50 pages maximum, arrêt au premier échec, reprise (ADR 0036) |
| E5.7a | `storage.orphan_sweep` avec compte de service dédié, désactivé par défaut (ADR 0037) |
| E5.7b | Purge des fichiers inutilisés de `working`, brouillons intacts (ADR 0038) |
| E5.8 | `POST /pages/{id}/seal:verify` (202, asynchrone) et `GET /pages/{id}/seal` ; réutilise `fixity_check`, sans migration (ADR 0039) *— en attente de fusion* |
| E5.9 | Front : scellé, citation et droit d'archiver une page, archivage groupé conditionné par `can.archive_pages` *— sur `epic/E5-front`* |

Fiches de recette : [RCT-E5-01](../recette/RCT-E5-01-apercu-d-archivage.md), [02](../recette/RCT-E5-02-archiver-une-page.md), [03](../recette/RCT-E5-03-archiver-plusieurs-pages.md), [05](../recette/RCT-E5-05-purger-les-orphelins.md), [07](../recette/RCT-E5-07-purger-working.md) et [08](../recette/RCT-E5-08-verifier-le-sceau-d-une-page.md), toutes **non jouées** (démonstrations en pause). Les fiches 04 et 06 sont celles du front ; elles ne sont pas sur la branche de l'epic.

ADR : [0028](../adr/0028-verrou-par-defaut-de-l-archive-et-purge-des-orphelins.md) à [0031](../adr/0031-archivage-synchrone-limites-et-reprise.md) **acceptés** ; [0032](../adr/0032-controles-avant-archivage-droits-et-fichiers.md) à [0039](../adr/0039-verification-du-sceau-d-une-page.md) **proposés**, à accepter ou à corriger par une personne.

## Critères d'acceptation

| Critère | Vérifié par | Réserve |
|---|---|---|
| ⛔ P3 passe en e2e ; INV-1, INV-2, INV-6, INV-7 couverts par des tests d'invariants | `tests/invariants/test_inv_01`, `02`, `06`, `07` | **E2e non vérifié** : aucun parcours P3 écrit ni exécuté, et aucun workflow CI e2e. Les quatre tests d'invariants existent |
| ⛔ Toute modification d'une page archivée (API **et** SQL direct) échoue | `test_inv_01_page_immutable.py` (SQL avec `app_rw` et API), `test_immutability_triggers.py` | — |
| ⛔ Deux archivages concurrents dans un même document : numéros consécutifs distincts | `test_inv_02_page_number.py` (`asyncio.gather`) | — |
| ⛔ Le manifeste re-haché est égal à `sealed_hash` | `test_seal_verify_api.py` (relecture et re-hachage du manifeste), `test_manifest.py` | Couvert par E5.8, donc dépend de sa fusion |
| ⛔ Le PDF/A passe veraPDF | `test_pdfa_toolchain.py`, `test_rendition.py` | Tests qui lancent veraPDF, dans l'image qui le contient |
| Brouillon modifié après l'aperçu → `ARCHIVE_TOKEN_STALE` | `test_archive_api.py`, `test_bulk_archive_api.py` | — |
| Objet du bucket `archive` non supprimable avec `svc-private` | `test_s3_object_store.py::test_the_archive_is_locked_and_never_deleted`, `test_orphan_sweep.py` | Le verrou est testé avec MinIO réel ; le compte `svc-private` n'est pas nommé dans ce test. À confirmer sur la pile de développement |
| Archivage groupé de 51 pages refusé (API-13) | `test_bulk_archive_api.py` | — |

## Écarts et limites à connaître

- **Pas d'exécution manuelle** : la démonstration 🎬 de P3 (archiver, modifier en API et en SQL, supprimer l'objet dans MinIO, re-hacher le manifeste) n'a pas été jouée sur `make dev`.
- **Limites d'envoi et de taille** : les plafonds de téléversement et le plafond de page (ADR 0034) ne sont pas encore accordés avec le plafond de 50 Mio de l'archivage.
- **`FILE_ACCESSED`** : un lien d'aperçu n'est journalisé qu'une fois, pas à chaque lecture.
- **Vérification du sceau** : elle n'est pas limitée en débit (une rafale de demandes est regroupée, mais n'est pas refusée).
- **Test intermittent** : `test_org_a_cannot_write_for_org_b[page]` échoue parfois à la suite complète et passe seul ; cause non élucidée.
- **Front** : l'écran d'archivage d'une page (modal, aperçu, contrôles) et l'e2e P3 ne sont pas livrés ; seuls le scellé, la citation, le droit d'archiver et l'archivage groupé le sont.

## Reporté (avec sa tâche cible)

- **ADR 0030 / H-02** : retrait d'une source d'un fait documenté et retrait exceptionnel d'une page → E12.
- **Balayage E13** : il devra utiliser le service de vérification du sceau d'E5.8, pas un recalcul à part.
- **Limitation de débit** de la vérification du sceau et de l'archivage → E15.
- **E2e P3 et workflow CI e2e** → à décider avec la clôture de l'epic.

## Pour clore l'epic

1. Fusionner la PR n°14 (E5.8) dans `epic/E5-archiving`, puis confirmer qu'elle y figure.
2. Fusionner `epic/E5-front` dans `epic/E5-archiving`.
3. Écrire et exécuter le parcours P3 en e2e, puis noter le résultat ici.
4. Jouer les fiches et la démonstration P3 quand les démonstrations reprennent.
5. Accepter ou corriger les ADR 0032 à 0039.
6. Fusionner `epic/E5-archiving` dans `main`, sur décision de Gael.
7. Démarrer E6, sur instruction.
