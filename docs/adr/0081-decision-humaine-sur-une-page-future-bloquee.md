# 0081 — Décision humaine sur une page future bloquée

- Statut : proposé
- Date : 26/12/2026
- Tâche : E11.7c
- Règles concernées : INV-5, INV-6, INV-11, R15, H-03, H-31 ; ADR 0064, 0079, 0080

## Contexte

Une page future dont la campagne n'est pas `passed` n'est pas publiée, et la demande reste `published` (ADR 0079). Jusqu'ici, elle restait bloquée sans issue :

- `check_future_pages` ne contrôle jamais une deuxième fois une page qui a déjà une campagne ;
- la levée d'un doute (`POST /publication-check-results/{id}/override`, ADR 0064) refusait les résultats d'une campagne de page. `read_last_run` ignore ces campagnes (`not_latest_run`), et la levée exigeait une demande `needs_correction` ;
- `POST /publication-requests/{id}/recheck` n'accepte qu'une demande `needs_correction` ;
- `GET /publication-requests/{id}` ne montrait pas les campagnes de page.

## Décision

1. **Levée d'un doute sur une page.** L'endpoint reste le même, avec le même corps et les mêmes droits. Quand le résultat appartient à une campagne de page :
   - **Conditions.** La demande et sa publication sont `published` (sinon `409 PUBLICATION_INVALID_TRANSITION`). La campagne est la dernière terminée de la page, et le résultat est `uncertain`, bloquant et pas encore levé (sinon `409 CHECK_NOT_OVERRIDABLE`, avec les mêmes raisons qu'ADR 0064). Ces règles vont dans la fonction pure `domain/override.decide_page_override`.
   - **Effets.** Le résultat est levé. L'historique reçoit `CHECK_OVERRIDDEN` (`page_id`, `run_id`, `result_id`, `policy_code`, `page_ready`), avec `actor_id` égal au membre qui décide. Le journal reçoit `PUBLICATION_CHECK_OVERRIDDEN`, avec en plus `page_id` et `page_ready` ; il garde la longueur de la raison, jamais son texte.
   - **Suite.** Si la campagne de la page devient prête, `PublicationPageReady` part et le publisher ajoute la page (ADR 0080). La demande ne change pas d'état. Aucune notification n'est envoyée, puisque la personne vient d'agir.
   - **Réponse.** Elle porte en plus `page_id` et `page_ready`.
2. **Nouveau contrôle d'une page : `POST /publication-requests/{id}/pages/{page_id}/recheck`.**
   - **Forme.** 202, `Idempotency-Key` acceptée, droits d'`authorize`. Une page absente du document, ou une demande d'une autre organisation, donne `404`.
   - **Refus.** `409 PUBLICATION_INVALID_TRANSITION` si la demande ou sa publication n'est pas `published`. Le même code, avec `extensions.reason`, couvre les autres cas :
     - `future_pages_off` : `include_future_pages` est coupé, le périmètre n'est plus « document entier », ou le réglage `publication.auto_publish_future_pages` est coupé ;
     - `page_published` : la page est déjà publiée ;
     - `run_in_progress` : sa campagne court encore ;
     - `page_not_blocked` : la page est prête, n'a jamais été une page future, n'est plus archivée ou est exclue.
   - **Effets.** L'endpoint ouvre une campagne de page (`finished_at` nul) et émet `PublicationPageRecheckRequested` (`request_id`, `publication_id`, `document_id`, `page_id`, `run_id`).
   - **Suite.** Le handler `publication.on_page_recheck_requested` (file `default`) remplit la campagne : les règles lisent les fichiers, ce qui ne se fait jamais dans la requête HTTP. La sortie est partagée avec les pages futures (`services/future_pages._conclude`) :
     - tout `passed` : `PublicationPageReady` ;
     - sinon : `CHECK_FAILED` et la notification `publication_needs_correction` (H-31).
   - **Réponse.** `{ request_id, page_id, check_run_id, state: "checking" }`, avec un en-tête `Location` vers la demande.
   - **Journal.** Comme pour `recheck`, l'ouverture n'écrit rien au journal : c'est la campagne qui journalise `PUBLICATION_CHECKED`.
3. **Lecture.** `GET /publication-requests/{id}` porte `future_pages`, optionnel dans le contrat pour ne pas casser les clients existants. Pour chaque page future qui a une campagne, il donne :
   - `page_id` et `number` ;
   - `state` : `checking`, `blocked`, `ready` ou `published` ;
   - `last_check_run`, au même format que la dernière campagne de la demande : résultats, cibles et `overridable` ;
   - `can_recheck` : l'appelant peut autoriser, la demande est `published` et la page est `blocked`.
4. **`PATCH /publications/{id}` (`include_future_pages`) est reporté à E12.1**, avec les autres endpoints `/publications`, dont aucun n'existe encore côté privé.

## Options écartées

- **Un corps `{ "page_id" }` sur `recheck`** : cela mélange deux machines à états dans une seule action.
- **Un nouveau code d'erreur** : `PUBLICATION_INVALID_TRANSITION` avec `extensions.reason` suffit, comme pour `CHECK_NOT_OVERRIDABLE`.
- **Notifier lors d'une levée** : c'est la personne qui vient d'agir qui serait notifiée.
- **Faire passer la demande en `needs_correction`** : c'est déjà écarté par l'ADR 0079.
- **Un drapeau `can.decide_future_pages` sur la demande** : un champ obligatoire de plus dans `can` casserait les clients existants. `can_recheck` par page est plus précis.

## Conséquences

- **Code** :
  - `publication/services/future_page_decisions.py` ;
  - `services/requests.py` : `override` distingue les campagnes de page, et `recheck_page`, `get` portent `future_pages` ;
  - `services/future_pages.py` : `fill_page_recheck` et `_conclude` ;
  - `domain/override.py` et `domain/future_pages.py` (`FuturePageState`, `recheck_refusal`) ;
  - `events.py` (`PublicationPageRecheckRequested`) et `handlers.py` ;
  - `repositories/checks.py` (`read_result` renvoie le `page_id`, `last_page_runs`) et `repositories/publications.py` (`online_publication`, `publication_of_request`, `insert_history(actor_id)`).
- **Données** : aucune migration. `publication_check_run.page_id`, `CHECK_OVERRIDDEN` et la notification existaient déjà. `publication_history.actor_id` est désormais renseigné pour une décision humaine.
- **API** : un endpoint de plus, des champs optionnels de plus (`future_pages`, et `page_id`/`page_ready` dans la réponse de la levée). Les contrats et les clients TS sont régénérés.
- **Réversibilité** : retirer l'endpoint et le handler rend à une page bloquée l'état d'E11.7b. Une levée déjà faite reste une décision humaine journalisée.
- **Points ouverts** : rattrapage des pages futures à la reprise d'une publication suspendue, et `PATCH /publications/{id}` (E12.1).
