# 0088 — Demande de retrait d'une page archivée et double validation

- Statut : accepté
- Date : 28/12/2026
- Tâche : E12.4a
- Règles concernées : H-02, INV-1, INV-4, INV-5, INV-6, DB-15, DOM-14, R-retrait (`DOMAIN_MODEL.md` §5.10)

## Contexte

H-02 ouvre une seule sortie à une page archivée : le retrait exceptionnel (`archived → withdrawn`), demandé pour un motif codé, approuvé par deux personnes distinctes, puis exécuté (contenu en quarantaine, mention publique, effacement cryptographique si imposé). E12.4 est découpée : **E12.4a** livre la demande, les deux approbations et l'annulation, **sans exécution** ; **E12.4b** livrera l'exécution (passage à `withdrawn`, quarantaine, retrait de la copie publique, effacement cryptographique).

Points ouverts : le pack nomme trois approbateurs possibles (administrateur, archiviste, DPO) alors que Kimoko n'a pas de rôle DPO ; la note de `DATABASE_DESIGN.md` §10 « approbateurs différents du demandeur si possible » ne dit pas quand c'est possible ; le contrat de la seconde approbation (`API_SPECIFICATION.md` §9.13) suppose une exécution immédiate.

## Décision

1. **Table `app.page_withdrawal`** au DDL de référence (`DATABASE_DESIGN.md` §10), type `app.withdrawal_reason`, `uq_page_withdrawal_open` (une seule demande ouverte par page). Ajouts : `ck_withdrawal_admin_pair` et `ck_withdrawal_archivist_pair` (approbateur et date ensemble), `ck_withdrawal_texts` (textes non vides), trigger `trg_page_withdrawal_page` (la page doit être `archived` à l'insertion : `page_not_archived`), trigger `trg_page_withdrawal_once` (texte, motif, page et demandeur figés ; chaque approbation, l'exécution et l'annulation écrites une fois ; plus rien après exécution ou annulation : `withdrawal_immutable`), triggers de refus de `DELETE` et `TRUNCATE`, RLS `tenant_isolation` (`ENABLE` et `FORCE`). `app_rw` : `SELECT`, `INSERT`, et `UPDATE` limité aux colonnes d'approbation, `executed_at` et `cancelled_at`. Migration réversible.
2. **Pas de colonne d'état.** L'état est dérivé des dates : `executed` si `executed_at`, `cancelled` si `cancelled_at`, `approved` si les deux sièges sont remplis, sinon `awaiting_approvals`.
3. **Deux sièges, `org_admin` et `archivist`** (`approved_by_admin`, `approved_by_archivist`). Pas de DPO : **écart à H-02**, Kimoko n'a pas ce rôle en phase 1. Un DPO futur occuperait un siège par un nouveau rôle et un ADR.
4. **Attribution du siège.** L'approbateur remplit un siège libre dont il a le rôle ; s'il a les deux rôles, le siège administrateur d'abord. Une personne n'approuve qu'une fois (`ck_withdrawal_distinct_approvers` et règle du domaine). Sinon `403 WITHDRAWAL_APPROVAL_INVALID`.
5. **Décision B (Gael, 28/12/2026) : le demandeur approuve seulement s'il est seul dans le rôle.** Pour un siège, si un autre membre actif de l'organisation a le rôle du siège (en dehors de l'approbateur de l'autre siège), le demandeur ne peut pas le remplir ; s'il a les deux rôles, le siège suivant est essayé. Sinon il le remplit et le journal porte `requester_approved: true`.
6. **La seconde approbation n'exécute pas** : la demande passe à `approved` (« approuvée, en attente d'exécution ») et `executed_at` reste nul. Aucun code d'erreur nouveau (`WITHDRAWAL_NOT_EXECUTABLE` écarté). E12.4b exécutera les demandes `approved`.
7. **Droits.** Demander : `page.withdraw.request` (auteur de la page, archiviste, administrateur), sur le document de la page ; sinon `404`. La page est lue avec les droits de l'appelant (`documents.api.read_withdrawal_subject`). Approuver : `page.withdraw.approve` (archiviste, administrateur), second facteur exigé. Lire : les approbateurs voient toutes les demandes de l'organisation, le demandeur les siennes, les autres reçoivent `404` et une liste vide (filtre dans le `WHERE`, INV-4). Annuler : le demandeur ou l'administrateur (`403 FORBIDDEN_ACTION` pour un autre approbateur), tant que le retrait n'est pas exécuté (`409 WITHDRAWAL_ALREADY_EXECUTED`) ; annuler une demande déjà annulée la renvoie telle quelle.
8. **Textes.** `reason_text` de 10 à 2000 caractères et `public_notice` de 10 à 500, après suppression des espaces de bord ; `crypto_shred` seulement pour `legal_obligation` et `personal_data` (DB-15) ; sinon `422 VALIDATION_ERROR` avec chaque champ fautif.
9. **Journal (INV-6).** `PAGE_WITHDRAWAL_REQUESTED` (`page_id`, `document_id`, `reason_code`, `crypto_shred`), `PAGE_WITHDRAWAL_APPROVED` (`page_id`, `seat`, `requester_approved`, `state`) et nouvelle opération **`PAGE_WITHDRAWAL_CANCELLED`** (`page_id`), ajoutée au catalogue (`DOMAIN_MODEL.md` §12). Jamais le motif, la mention ni le contenu de la page.
10. **INV-1.** E12.4a n'écrit ni dans `page` ni dans `block`.
11. **Endpoints** : `POST /pages/{id}/withdrawal-requests` (`201`, `Idempotency-Key` acceptée), `GET /withdrawal-requests?state=&cursor=&limit=`, `GET /withdrawal-requests/{id}`, `POST /withdrawal-requests/{id}/approve` (`Idempotency-Key` obligatoire), `POST /withdrawal-requests/{id}/cancel` (`Idempotency-Key` acceptée). La réponse ne contient jamais le contenu de la page.

## Options écartées

- **Refuser toujours le demandeur comme approbateur** : bloque une petite organisation qui n'a qu'un archiviste ou qu'un administrateur.
- **Toujours l'accepter** : affaiblit la double validation quand une autre personne peut approuver.
- **Exécuter à la seconde approbation dès E12.4a** : l'exécution (quarantaine, copie publique, clés) est le cœur d'E12.4b ; la livrer à moitié laisserait une page `withdrawn` sans quarantaine.
- **Colonne `state`** : redondante avec les dates et source d'incohérence.
- **Rôle DPO dès maintenant** : nouveau rôle de permission, hors périmètre de la phase 1.

## Conséquences (code, données, migration, réversibilité)

- Code : `archiving/domain/withdrawal.py`, `services/withdrawal.py`, `repositories/withdrawals.py`, `policies.py`, `withdrawal_router.py` ; `documents.api.read_withdrawal_subject` ; `identity.api.role_holders` ; correspondances d'erreurs `page_not_archived` et `uq_page_withdrawal_open`.
- Données : une table nouvelle, aucune donnée modifiée.
- Migration : `e12_4a_private_page_withdrawal`, réversible (`DROP` de la table, des fonctions et du type).
- E12.4b : passera `executed_at`, la page à `withdrawn` et appellera l'effacement cryptographique.
