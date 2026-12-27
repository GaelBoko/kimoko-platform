# 0084 — Suspension et reprise d'une publication

- Statut : accepté
- Date : 27/12/2026
- Tâche : E12.1b
- Règles concernées : R17, DOM-11, API-17, H-23, INV-3, INV-9, INV-11 ; ADR 0067, 0073, 0079, 0083

## Contexte

E12.1b livre la suspension et la reprise d'une publication, après le retrait et l'expiration (ADR 0083). Le pack laisse des points ouverts :

- `ARCHITECTURE.md` §12.8 décrit une suspension en `is_active=false` avec objets conservés, alors que l'ADR 0073 retire de la zone publique toute publication qui n'est pas `published` ;
- que faut-il faire à la reprise : refaire la copie, relancer les contrôles ? Comment échouer sans rendre la publication illisible pour l'auteur ?
- une page archivée pendant la suspension n'est pas suivie par H-03 (la publication n'est pas `published`) ; une page « prête » au moment de la suspension serait perdue ;
- `ARCHITECTURE.md` §10.3 nomme un seul handler `publication.unpublish` pour `PublicationSuspended`, mais `core.handlers` n'abonne une tâche qu'à un seul type d'évènement.

## Décision

1. **Endpoints.** `POST /publications/{id}/suspend` (corps `{ "reason" }`, 10 à 1000 caractères après `strip`) et `POST /publications/{id}/resume` (sans corps). `202`, `Idempotency-Key` obligatoire, réponse `{ id, request_id, state, ended_at: null }`. Refus `409 PUBLICATION_INVALID_TRANSITION` (`extensions.from`, `extensions.to`) : suspension seulement depuis `published`, reprise seulement depuis `suspended`. Permission `publication.suspend` : `org_admin` de l'organisation ; tout autre appelant, auteur compris, reçoit `404`. Les routes `/platform/publications/{id}/suspend|resume` (API-11, `platform_operator`) restent en E13.
2. **Service.** Dans une transaction, la demande et la publication passent ensemble `published ⇄ suspended` ; `ended_at` reste nul (l'état n'est pas terminal). Historique `SUSPENDED` (motif dans `details.reason`) ou `RESUMED` ; journal `PUBLICATION_SUSPENDED` (seulement `reason_length`, jamais le texte, INV-6) ou `PUBLICATION_RESUMED` (DOM-11) ; évènement `PublicationSuspended` ou `PublicationResumed` dans l'outbox.
3. **Purge plutôt que `is_active=false`.** `publication.unpublish_suspended` (sur `PublicationSuspended`) purge la zone publique comme un retrait : `pub`, objets du bucket `public`, cache, OAI-PMH `deleted`. Il ne marque pas `deleted_at` sur les fichiers privés : l'état n'est pas terminal et ces enregistrements servent à refaire la copie.
4. **Reprise = copie refaite à l'identique, sans recontrôle.** `publication.republish` (sur `PublicationResumed`) refait la copie enregistrée, avec la logique de `kimoko publisher rebuild` (ADR 0073), sans relancer les contrôles : le contenu autorisé est celui déjà contrôlé (INV-11 reste respecté, aucun contrôle non `passed` n'est ajouté). Si la copie ne peut plus être refaite à l'identique (source manquante, écart d'empreinte), la tâche échoue et reste visible dans la file ; la publication reste `published` côté privé mais absente du portail jusqu'à `kimoko publisher rebuild`. Aucune copie approximative n'est servie (INV-9). Après la copie, `public_zone.mark_republished` met `pub.publication.updated_at` et la `datestamp` OAI-PMH à l'instant de la reprise : sinon la date restait celle de la première publication, antérieure à la suppression, et un moissonnage incrémental ne verrait jamais l'enregistrement revenir (règle de date d'API_SPECIFICATION §OAI). `kimoko publisher rebuild` n'est pas changé.
5. **Rattrapage des pages futures.** `publication.on_publication_resumed` (file `default`, sur `PublicationResumed`) lance les campagnes des pages archivées pendant la suspension (H-03, ADR 0079) et réémet `PublicationPageReady` pour les pages dont la dernière campagne est entièrement `passed` mais qui ne sont pas publiées : une page prête au moment de la suspension aurait sinon été perdue. Risque connu : si une `PublicationPageReady` réémise passait avant `publication.republish` (mis en file plus tôt, et qui tient le verrou de la publication), `publication.add_future_page` échoue (`public_publication_missing`) de façon visible ; `kimoko publisher rebuild` répare.
6. **Pendant la suspension.** `public-api` répond `404` à la publication, sans mention de modération (API-17) ; l'enregistrement OAI-PMH est servi comme supprimé.
7. **Un nom de tâche par évènement.** `core.handlers.event_handler` n'abonne une tâche qu'à un type d'évènement : le `publication.unpublish` du pack pour `PublicationSuspended` est déclaré sous le nom `publication.unpublish_suspended`, avec le même corps de purge (`publisher/ending.py`), comme `publication.unpublish_expired` (ADR 0083).

## Options écartées

- **`is_active=false` en gardant `pub` et le bucket** : laisse du contenu dans la zone publique pendant la modération (INV-9) et ajoute un second régime de reconstruction (ADR 0073).
- **Relancer les contrôles à la reprise** : le contenu n'a pas changé ; un contrôle `uncertain` ou `error` bloquerait une reprise légitime et le résultat ne serait pas plus sûr.
- **Échec silencieux ou copie approximative à la reprise** : contraire à INV-9 et à la traçabilité ; l'échec reste visible.
- **Laisser les pages futures sans rattrapage** : une page prête avant la suspension ne serait jamais publiée.
- **Un seul handler pour plusieurs évènements** : impossible avec `core.handlers`.

## Conséquences (code, données, migration, réversibilité)

- Code : `services/lifecycle.py` (suspension, reprise), `publisher/ending.py` (purge partagée), `publisher/rebuild.py` (`republish_publication`), `publisher/repositories/public_zone.py` (`mark_republished`), `services/future_pages.py` (`announce_ready_pages`), handlers `publication.unpublish_suspended`, `publication.republish` et `publication.on_publication_resumed`, règle `PublicationSuspendRule`, routes `suspend` et `resume`, évènements `PublicationSuspended` et `PublicationResumed`.
- Aucune migration : valeurs `SUSPENDED` et `RESUMED` de `publication_history`, état `suspended` et opérations d'audit déjà présents.
- Réversible : la suspension se reprend ; `withdraw` reste possible depuis `suspended` (ADR 0083).
- Écart signalé : `ARCHITECTURE.md` §12.8 (« `is_active=false`, objets conservés ») et §10.3 (un seul `publication.unpublish`) sont alignés sur cet ADR ; `DOMAIN_MODEL.md` §9.15 (« copie conservée ») est précisé.
- Une panne de la republication laisse la publication `published` côté privé et absente du portail jusqu'au prochain essai ou à `kimoko publisher rebuild`. Point à surveiller en recette.
