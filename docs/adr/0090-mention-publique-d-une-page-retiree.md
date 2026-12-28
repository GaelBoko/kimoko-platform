# 0090 — Mention publique d'une page retirée et sources retirées

- Statut : proposé
- Date : 28/12/2026
- Tâche : E12.4b2, E12.4b3
- Règles concernées : H-02, H-23, INV-1, INV-2, INV-3, INV-6, INV-8, INV-9, ADR 0072 (décision 8), ADR 0073, ADR 0087, ADR 0089

## Contexte

Depuis E12.4b1 (ADR 0089), la seconde approbation exécute le retrait d'une page et émet `PageWithdrawn`, mais aucun handler ne l'écoute : la copie publique de la page reste en ligne. Le pack prévoit `publication.on_page_withdrawn` (`ARCHITECTURE.md` §10.3), qui « remplace la page publique par la mention de retrait ». Le schéma public a déjà les colonnes `pub.page.is_withdrawn_notice` et `withdrawn_notice` (`ck_pub_page_notice`), lues par l'API publique et le portail.

La décision C d'E12.4, validée par Gael, demande en plus qu'un bloc dont la seule source est une page retirée s'affiche « Non sourcé », sans rien écrire dans la zone privée.

E12.4b2 est découpée en deux PR :
- **E12.4b2** (cet ADR) : la mention publique et la décision C ;
- **E12.4b3** : la lecture de la quarantaine par les deux approbateurs (lecture journalisée) et le champ `withdrawal` de `GET /pages/{id}`.

## Décision

1. **Handler `publication.on_page_withdrawn`** (file `publication`, `worker-publisher`). Il réutilise le corps d'E12.3 (`page_removal.remove_page_from_publications`), avec un paramètre `notice`. Pour chaque publication `published` ou `suspended` qui montre la page :
   - côté privé, comme après une révocation : `publication_page.withdrawn_at`, `deleted_at` sur ses fichiers, historique `PAGE_REMOVED` avec la cause `page_withdrawn` et `withdrawal_id`, journal `PUBLICATION_PAGE_REMOVED` par l'acteur système `system:page-withdrawal` ;
   - côté public, pour une publication `published` : la ligne `pub.page` garde son identifiant, son numéro (INV-2), sa date d'archivage, sa citation et son identifiant public ; elle devient la mention (`is_withdrawn_notice`, `withdrawn_notice` = la mention publique de la demande). Le titre, les dates, les clés de fichiers, l'empreinte, les blocs et l'entrée de recherche disparaissent, puis les objets du bucket sont supprimés ;
   - une publication qui n'a plus de page est retirée par le système, comme en E12.3.
2. **Renvois d'erratum.** Une mention ne corrige rien et n'est l'erratum de personne. Les renvois suivent la règle du retrait d'une page (ADR 0072, décision 8), pour que `publisher rebuild` refasse les mêmes lignes.
3. **Nombre de pages.** `public_page_count` ne compte plus les mentions : une mention n'est pas une page de la copie.
4. **Reconstruction et reprise.** La zone publique reste dérivée de la zone privée seule (ADR 0073). `recorded.recorded_notices` lit les pages retirées d'une publication dont l'historique porte `PAGE_REMOVED` avec la cause `page_withdrawn`. Une page retirée par une révocation de consentement ne laisse aucune mention (ADR 0087). La mention est réécrite après la copie, à la date du retrait. Une publication suspendue retrouve donc la mention à sa reprise.
5. **Décision C.** Dans la lecture du publisher (`documents.read_publication_source`), une source dont `archived_page_id` désigne une page `withdrawn` ne compte plus : une copie refaite affiche « Non sourcé » (INV-8). Pour la copie en ligne, le handler met `pub.block.is_unsourced` à vrai sur les blocs des publications `published` dont toutes les sources sont des pages retirées. Rien n'est écrit dans la zone privée (`block_source` et `source` restent intacts).
6. **Lecture de la mention.** Le publisher lit seulement la mention publique (`archiving.read_withdrawal_notices`), jamais le motif ni le contenu de la page. Ni la mention ni le motif n'entrent dans le journal (INV-6).

7. **Quarantaine (E12.4b3).** `page.quarantine.read` (grant `request_approver`) n'est accordée qu'aux **deux personnes qui ont approuvé** la demande exécutée, tant qu'elles tiennent le rôle `archivist` ou `org_admin`. Un autre archiviste ou administrateur, l'auteur et le demandeur ne voient que la mention (choix le plus restrictif : « approbateurs de la demande », `SECURITY_MODEL.md` §5.3). `archiving` remplit le port `documents.PageWithdrawals` (comme `PageSeals`) : `documents` ne dépend pas d'`archiving`.
   - `GET /pages/{id}` rend le champ **optionnel** `withdrawal` (`withdrawn_at`, `public_notice`, `quarantine_read`) pour une page `withdrawn`, `null` sinon ; les blocs et consentements ne sont rendus qu'à un approbateur.
   - Le lien de téléchargement d'un fichier d'une page retirée est réservé aux approbateurs (`404` sinon).
   - Chaque lecture d'un approbateur est journalisée dans sa transaction : `PAGE_QUARANTINE_READ` sur la page, `withdrawal_id`, `document_id` et, pour un fichier, `file_id` (INV-6). Les lectures des autres ne sont pas journalisées : elles ne montrent rien du contenu.
   - Le second facteur est exigé : un approbateur sans lui reçoit `MFA_REQUIRED` plutôt que la page sans contenu (SEC-01, fail closed).
   - Le texte reconnu et les dérivés d'une page retirée restent en `404` pour tous (plus strict que le pack, point ouvert).
8. **Décision C côté privé (E12.4b3).** Le drapeau `unsourced` des blocs lus dans l'espace privé ignore les sources qui désignent une page `withdrawn` : le bloc s'affiche « Non sourcé », sans écriture. Le même drapeau sert aux transitions de validation (`trust`), qui deviennent plus strictes pour ces blocs. La même règle (`documents.repositories.blocks.NO_LIVE_SOURCE`) vaut pour le catalogue d'une demande de publication : le contrôle `sources.unsourced` compte ces blocs comme « Non sourcé ».

## Options écartées

- **Supprimer la ligne publique comme en E12.3** : contraire à H-02, qui garde la mention visible au numéro de la page.
- **Écrire la mention dans une nouvelle colonne privée** : l'historique `PAGE_REMOVED` et la demande de retrait suffisent, et aucune migration n'est nécessaire.
- **Retirer de `block_source` la source qui désigne une page retirée** : ce serait une écriture privée, que la décision C exclut, et `block_source` d'une page archivée est immuable (INV-1).
- **Compter les mentions dans `public_page_count`** : le catalogue annoncerait des pages sans contenu.
- **Ouvrir la quarantaine à tout archiviste et administrateur de l'organisation** : plus large que « approbateurs de la demande ».
- **Un endpoint dédié à la lecture de la quarantaine** : le contrat (`API_SPECIFICATION.md` §7.2) la place dans `GET /pages/{id}`.

## Conséquences (code, données, migration, réversibilité)

- Code :
  - `publication.publisher.handlers.on_page_withdrawn`, `publisher.withdrawn_page`, `page_removal` (paramètre `notice`) ;
  - `assembly.assemble_notice`, `rows.PubNotice`, `public_zone.write_notice` et `mark_unsourced`, `recorded.recorded_notices`, `rebuild._notices` ;
  - `archiving.api.read_withdrawal_notices` et `PageWithdrawn` exporté ;
  - `documents.api.read_blocks_left_unsourced`, et `source_count` de `publication_source` qui ne compte que les sources vivantes.
- Aucune migration : les colonnes de la mention existent depuis E11.1, et `publisher_writer` a déjà les droits sur `pub`.
- Données : la mention est publique par nature. Le texte de la page retirée sort de `pub` et du bucket (test canari `test_canary_leak_page_withdrawal`).
- Un bloc dont la seule source est une page retirée reste « Non sourcé » pour toujours, car un retrait est définitif.
- Réversible par une PR qui retire le handler. Les mentions déjà écrites disparaîtraient alors au prochain `publisher rebuild`.
- Ne pas livrer E12.4b1 en production sans cette PR.
