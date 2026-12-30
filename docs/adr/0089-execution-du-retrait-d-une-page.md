# 0089 — Exécution du retrait d'une page archivée

- Statut : accepté
- Date : 28/12/2026
- Tâche : E12.4b
- Règles concernées : H-02, INV-1, INV-2, INV-4, INV-6, INV-9, DOM-14

## Contexte

E12.4a (ADR 0088) livre la demande de retrait et ses deux approbations, sans exécution : la seconde approbation laisse la demande `approved`. Le contrat de `API_SPECIFICATION.md` §9.13 prévoit l'exécution à la seconde approbation (`state: "executed"`), et `ARCHITECTURE.md` §12.8 décrit une seule transaction : page `withdrawn`, quarantaine, journal, outbox `PageWithdrawn`.

E12.4b est découpée en deux PR pour rester sous 600 lignes :

- **E12.4b1** (cette PR) : l'exécution dans la zone privée.
- **E12.4b2** : la mention publique au numéro de la page (`publication.on_page_withdrawn`, bâti sur le corps d'E12.3), la lecture de la quarantaine par les deux approbateurs, et la décision C (un erratum dont la seule source est une page retirée s'affiche « Non sourcé »).

## Décision

1. **La seconde approbation exécute, dans sa transaction.** `PageWithdrawalService.approve` remplit le siège, puis, si les deux sièges sont remplis : la page passe de `archived` à `withdrawn` (`documents.api.mark_page_withdrawn`), `executed_at` est écrit, `PAGE_WITHDRAWN` est journalisé, puis `PageWithdrawn` part dans l'outbox. La réponse est `200` avec `state: "executed"`. L'état `approved` ne s'observe plus ; le filtre `?state=approved` reste accepté et rend une liste vide. Cette décision remplace le point 6 de l'ADR 0088.
2. **Seule écriture sur une page archivée (INV-1).** Seul `state` change ; numéro, empreinte, date d'archivage et blocs restent tels quels. Le numéro reste réservé (INV-2). Rien n'est écrit dans `block`. `trg_a_page_immutable` (E5.5) n'autorise que `archived → withdrawn` sans autre changement, et `withdrawn` est définitif.
3. **Aucun droit vérifié dans `documents` pour ce passage.** Les deux approbations sont la décision. `mark_page_withdrawn` lit l'organisation, met à jour la page seulement si elle est `archived` (sinon `409 PAGE_NOT_ARCHIVED`) et renvoie son document pour l'évènement.
4. **Journal (INV-6).** `PAGE_WITHDRAWN` sur l'objet `page` : `withdrawal_id`, `document_id`, `reason_code`, `crypto_shred`. Jamais le motif, la mention ni le contenu.
5. **Évènement `PageWithdrawn`** : `page_id`, `document_id`, `withdrawal_id`, `reason_code`, `crypto_shred`. `withdrawal_id` s'ajoute aux champs du pack : le publisher (E12.4b2) lit la mention publique dans la demande, et `storage` (E12.4c) relie l'effacement à sa demande.
6. **Quarantaine.** Les lectures privées excluaient déjà le contenu d'une page `withdrawn` : `GET /pages/{id}` rend `blocks: []` et aucun consentement ; les fichiers de blocs, le texte reconnu et les dérivés répondent `404` ; la recherche privée, la chronologie, la file de recherche de sceau et la publication ne retiennent que les pages `archived`. E12.4b1 ne change aucune de ces lectures. Les approbateurs n'ont pas encore leur accès : c'est E12.4b2. D'ici là, la règle est plus stricte que le pack, jamais plus large.
7. **Recherche privée.** Elle ne lit que les pages `archived` (`search.repositories.hits`) : la page retirée en sort dès le commit, sans tâche.
8. **Garde-fou ajouté en base (décision de Gael, 28/12/2026).** Le trigger `trg_page_withdrawn_approved` (migration `e12_4b_private_withdrawn_guard`) refuse `archived → withdrawn` sans une demande `page_withdrawal` de la même organisation pour cette page, approuvée deux fois et non annulée (`withdrawal_not_approved`). `executed_at` n'est pas exigé, car le service met la page à `withdrawn` avant d'écrire `executed_at`, dans la même transaction. C'est une seconde garantie, à côté de `trg_a_page_immutable`. Les tests qui retirent une page en SQL passent par `tests/fixtures/withdrawals.withdraw_page`, qui écrit d'abord une demande approuvée deux fois.

## Options écartées

- **Une tâche asynchrone d'exécution après l'approbation** : laisserait une demande `approved` et une page `archived` entre les deux, sans gain ; le pack demande une seule transaction.
- **Tout livrer dans une PR** : plus de 600 lignes.

## Conséquences (code, données, migration, réversibilité)

- Code : `archiving.services.withdrawal` (`_execute`), `archiving.events.PageWithdrawn`, `archiving.repositories.withdrawals.execute`, `documents.api.mark_page_withdrawn`, `documents.repositories.pages.mark_withdrawn`.
- Données : une page retirée l'est pour toujours. La demande garde ses dates ; l'empreinte, le numéro et le journal sont conservés.
- Migration : `e12_4b_private_withdrawn_guard` (trigger et fonction ; le downgrade les supprime).
- Tant qu'E12.4b2 n'est pas fusionnée, aucun handler n'écoute `PageWithdrawn` : une copie publique de la page reste en ligne. **Ne pas livrer E12.4b1 en production sans E12.4b2.**
