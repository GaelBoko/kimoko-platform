# Effacement cryptographique d'une page retirée (H-02)

- Dernière vérification : jamais exercé (rédigé le 28/12/2026, E12.4c, ADR 0091)
- Rôles concernés : `org_admin` et `archivist` de l'organisation (décision), `platform_operator` (suivi technique, **aucun accès au contenu**)

## Symptômes

Une obligation légale (décision de justice, demande d'effacement de données personnelles) impose de rendre définitivement illisible une page archivée. L'effacement n'est **pas** une opération d'exploitation : il découle d'une demande de retrait de la page dont le champ `crypto_shred` est vrai, approuvée par l'administrateur et l'archiviste (`POST /pages/{id}/withdrawal-requests`, puis deux `…/approve`). Ce runbook sert à vérifier qu'il a bien eu lieu, et à savoir ce qui reste.

## Impact

- **Irréversible** : la clé de la page n'existait qu'en un exemplaire, enveloppé, dans `app.page_key`. Une fois effacée, les fichiers archivés de la page (manifeste, PDF/A, images, PDF, audio) ne sont plus lisibles par personne, approbateurs compris.
- Le texte reconnu, les positions des mots et les dérivés (miniatures, versions légères, audio) de la page sont supprimés (décision A).
- Le texte saisi dans les blocs (`text_plain`, `caption`, `text_content`) est vidé dans la même transaction (option 2, décision de Gael du 28/12/2026, ADR 0091) : seule exception à INV-1, que la base n'accepte que pour une page `withdrawn` dont la clé est effacée.
- La page garde son numéro et sa mention publique ; son empreinte, sa demande de retrait et le journal restent.

## Diagnostic

Préconditions, à vérifier avant de conclure à une panne :

1. La demande de retrait est exécutée (`executed_at` renseigné) et porte `crypto_shred` (motif `legal_obligation` ou `personal_data` seulement, DB-15).
2. La page est `withdrawn`.
3. Les workers `default` tournent : l'effacement est fait par deux tâches, `storage.on_page_withdrawn` puis `ingestion.on_page_crypto_shredded`, après la seconde approbation.

Dans le journal de l'organisation, pour la page (identifiants seulement) :

- `PAGE_WITHDRAWN` avec `crypto_shred: true` ;
- `PAGE_CRYPTO_SHREDDED` (`withdrawal_id`, `document_id`) ;
- `PAGE_DERIVATIVES_ERASED` (`withdrawal_id`, nombres de blocs vidés, de textes, de dérivés et de fichiers).

S'il manque l'une des deux dernières entrées, chercher la tâche correspondante en échec (runbook `outbox-bloquee.md`).

## Actions

- Aucune action manuelle sur la base, le stockage ou OpenBao : **ne jamais** mettre `wrapped_dek` à NULL à la main (la base le refuse d'ailleurs hors du cas prévu : `page_key_shred_refused`), ne jamais vider le texte d'un bloc à la main (la base le refuse avant l'effacement de la clé : `page_sealed`), ne jamais supprimer d'objet du bucket `archive` (Object Lock, INV-1).
- Une tâche en échec se relance : les deux tâches sont rejouables (une clé déjà effacée ne l'est pas deux fois ; un bloc déjà vidé n'est pas compté de nouveau ; un objet dérivé déjà absent n'est pas une erreur).
- **Sauvegardes** : les sauvegardes de la base (pgBackRest) contiennent l'ancienne clé enveloppée jusqu'à la fin de leur rétention. Si l'obligation légale l'exige, noter la date à laquelle la dernière sauvegarde antérieure à l'effacement expirera, et ne restaurer aucune sauvegarde antérieure sans décision de l'organisation (une restauration ancienne rendrait la page lisible tant que la KEK de l'organisation existe).

## Vérification

- `GET /pages/{id}` par l'un des deux approbateurs : `withdrawal.content_erased = true`, `quarantine_read = false`, aucun bloc.
- Dans la base (exploitant technique, identifiants et nombres seulement) : `SELECT count(*) FROM app.block WHERE page_id = '<page>' AND (text_plain IS NOT NULL OR caption IS NOT NULL)` rend `0`.
- Le portail montre la mention au numéro de la page (E12.4b2).
- `make audit-verify` : la chaîne du journal de l'organisation est intacte.
- Ce qui reste, à mentionner dans la réponse à l'obligation légale :
  - les objets chiffrés du bucket `archive` (illisibles) ;
  - les fiches des fichiers (`file_object` : identifiant, taille, empreinte) ;
  - les métadonnées des blocs (type, position, langue, statut, sensibilité), sans leur texte, vidé (ADR 0091, point 7) ;
  - les sauvegardes jusqu'à leur expiration.

## Communication

L'organisation informe la personne ou l'autorité à l'origine de la demande, avec la date de `PAGE_CRYPTO_SHREDDED` comme preuve et la liste de ce qui reste. Aucun contenu de la page, aucune donnée personnelle dans les échanges techniques ni dans les tickets.
