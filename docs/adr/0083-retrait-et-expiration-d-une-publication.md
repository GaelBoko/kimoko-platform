# 0083 — Retrait et expiration d'une publication

- Statut : accepté
- Date : 26/12/2026
- Tâche : E12.1a
- Règles concernées : R17, H-23, API-17, INV-1, INV-3, INV-9, DOM-11 ; ADR 0067, 0072, 0073

## Contexte

E12.1 livre la fin de vie d'une publication. La tâche est découpée en trois : E12.1a (retirer et laisser expirer), E12.1b (suspendre et reprendre), E12.1c (lire et modifier une publication : `GET /publications`, `GET /publications/{id}`, `/history`, `PATCH`).

Le pack laisse cinq points ouverts :

- `DOMAIN_MODEL.md` §9.15 dit que la suspension laisse « copie conservée », alors que l'ADR 0073 (décision 2) retire de la zone publique toute publication qui n'est pas `published` ;
- le retrait doit-il supprimer la copie publique dans la requête HTTP, ou seulement changer l'état ? INV-3 réserve l'écriture publique au publisher ;
- où garder le motif d'un retrait sans le mettre dans le journal ;
- quand et comment une publication expire (API-17 la masque déjà dès `expires_at`) ;
- `ARCHITECTURE.md` et `DEPLOYMENT.md` nomment la tâche `publication.expire_due` (00:15, `publisher`) et trois évènements (`PublicationWithdrawn`, `PublicationExpired`, `PublicationSuspended`).

## Décision

1. **Suspension (réalisée en E12.1b).** La zone publique est purgée comme pour un retrait (cohérent avec l'ADR 0073). La « copie conservée » de `DOMAIN_MODEL.md` §9.15 désigne les enregistrements **privés** (`publication_page`, `public_representation` sans `deleted_at`) : ils permettent de refaire la copie à l'identique à la reprise. La reprise n'est pas écrite en E12.1a.
2. **Retrait asynchrone.** `POST /publications/{id}/withdraw` change l'état dans une transaction privée : publication et demande passent à `withdrawn` avec `ended_at`, `publication_history` reçoit `WITHDRAWN`, le journal reçoit `PUBLICATION_WITHDRAWN`, l'outbox reçoit `PublicationWithdrawn`. Réponse `202`. Seul le publisher supprime la copie publique (INV-3), par le handler `publication.unpublish` (file `publication`, `worker-publisher`).
3. **Handler.** Il suit l'état privé du moment, pas l'évènement : sous le verrou d'organisation pris en partage (ADR 0073) et la publication verrouillée, il ne fait rien tant que la publication est `published`. Il est rejouable. Ordre :
   1. `pub` : `withdraw_publication` supprime pages, blocs et entrées de recherche, rend la publication inactive et marque l'enregistrement OAI-PMH `deleted` ;
   2. objets du bucket `public` sous `{organization_id}/{publication_id}/` ;
   3. `deleted_at` des `public_representation` privées, pour `withdrawn` ou `expired` seulement (H-23 : enregistrements et empreintes restent) ;
   4. purge du cache.
4. **Motif du retrait.** 10 à 1000 caractères après `strip`. Le texte va dans `publication_history.details.reason` (base privée). Le journal ne garde que `reason_length` (INV-6).
5. **Expiration.** Tâche quotidienne `publication.expire_due`, 00:15 UTC, file `publication` (`worker-publisher`), verrou de tâche, comme le prévoient ARCHITECTURE §10.3 et DEPLOYMENT §19. Une transaction par publication, acteur système `system:publication-expiry`, historique `EXPIRED` sans acteur. Le service relit et verrouille chaque publication : une publication retirée, suspendue ou prolongée entre-temps est ignorée. `public-api` masque déjà la publication dès `expires_at` (API-17) ; la tâche déplace l'état et fait supprimer la copie.
6. **Évènements et handlers du pack.** `PublicationWithdrawn` et `PublicationExpired` (`publication_id`, `request_id`, `document_id`). Un handler ne s'abonne qu'à un type d'évènement (`core.handlers.event_handler`) : le `publication.unpublish` d'ARCHITECTURE §10.3 est déclaré deux fois, `publication.unpublish` (retrait) et `publication.unpublish_expired` (expiration), avec le même corps (`publisher/ending.py`). La suspension (E12.1b) ajoutera `PublicationSuspended` de la même façon.
7. **Droits.** `publication.withdraw` : auteur du document (`own`), archiviste et `org_admin` (`all`). Tout autre appelant reçoit `404`. `Idempotency-Key` obligatoire (`428`). `409 PUBLICATION_INVALID_TRANSITION` hors `published` et `suspended`. La page archivée n'est jamais lue ni modifiée (INV-1).
8. **Reporté.** `/platform/publications/{id}/suspend|resume` (API-11) vient en E13.

## Options écartées

- **Garder les lignes `pub` avec `is_active = false` pour une suspension** : laisse du contenu dans la zone publique, contre l'esprit d'INV-9, et donne deux régimes de reconstruction (ADR 0073).
- **Supprimer la copie publique dans la requête HTTP** : l'API privée écrirait dans la zone publique (INV-3).
- **Un évènement par cause** (`PublicationWithdrawn`, `PublicationExpired`) : deux handlers identiques.
- **Le motif dans le journal** : le texte est libre et peut contenir des données personnelles (INV-6).
- **Expiration par `public-api` seule** : la copie resterait dans `pub` et le bucket après la date.
- **Tâche rattachée à la file `publication`** : elle n'écrit pas dans la zone publique ; seul son handler le fait.

## Conséquences (code, données, migration, réversibilité)

- Code : `domain/publication_state.py`, `services/lifecycle.py`, `publisher/ending.py`, `tasks.py`, règle `PublicationWithdrawRule`, route `withdraw`, évènements `PublicationWithdrawn` et `PublicationExpired`, `mark_files_deleted`.
- Aucune migration : `state`, `ended_at` et `deleted_at` sont déjà modifiables par `app_rw` (ADR 0067).
- Un retrait est irréversible : republier est une nouvelle demande. La copie publique n'est pas rétablie par `publisher rebuild` (seules les publications `published` sont refaites).
- Le journal gagne les détails de `PUBLICATION_WITHDRAWN` et `PUBLICATION_EXPIRED` : `request_id`, `document_id`, `from_state`, `to_state`, puis `reason_length` ou `expires_at`.
- Écart signalé : `ARCHITECTURE.md`, `DEPLOYMENT.md` et `DOMAIN_MODEL.md` parlaient de `publication.expire_due`, `publication.unpublish` et de trois évènements ; ils sont alignés sur cet ADR.
- Une panne du publisher laisse l'état privé `withdrawn` et la copie en place jusqu'au prochain essai du job ; la file rejoue. Pendant ce délai, `public-api` masque déjà la publication seulement en cas d'expiration (API-17). Point à surveiller en recette.
