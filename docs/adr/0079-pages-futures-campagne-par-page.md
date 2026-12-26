# 0079 — Pages futures : campagne limitée à la page, demande laissée `published`

- Statut : proposé
- Date : 26/12/2026
- Tâche : E11.7a
- Règles concernées : INV-3, INV-6, INV-11, INV-12, R15, H-03, H-31 ; ADR 0036, 0072, 0073

## Contexte

R15 veut qu'une publication « document entier » inclue les pages archivées plus tard, sauf choix contraire de l'auteur (H-03). Une page future n'est publiée que si tous les contrôles bloquants sont `passed` (INV-11). E11.7 est découpée en trois PR : E11.7a (cette décision : la campagne de la page), E11.7b (le publisher ajoute la page à la publication en ligne), E11.7c (décision humaine sur une page bloquée).

Trois points demandent une décision :

- **Faille INV-11.** `publish_ready_request` résolvait de nouveau le périmètre « document entier » avec l'état du moment. Une page archivée entre le début de la campagne et la publication était publiée sans avoir été contrôlée.
- **État de la demande.** ARCHITECTURE §12.7 et DOMAIN_MODEL §9.14 disent que la demande « passe en `needs_correction` pour cette page ». Or la machine à états de la demande est celle du document entier : `published → needs_correction` n'existe pas, et ce passage masquerait l'état publié des autres pages.
- **Nom et emplacement.** Le pack nomme le paramètre `publication.workflows.future_pages`, mais aucun module de ce nom n'existe. H-03 doit être isolée (CLAUDE.md §4).

## Décision

1. **Faille corrigée.** `checked_pages` (publisher) écarte toute page dont `archived_at` est postérieur au `started_at` de la campagne. L'égalité compte comme contrôlée, car la campagne lit le document après son début. Choix prudent : une page archivée pendant la campagne est écartée elle aussi et suit le circuit des pages futures.
2. **Domaine pur** `publication/domain/future_pages.py`. Une page est candidate si :
   - la demande est `published` et `include_future_pages` est vrai ;
   - le périmètre a un élément `document` non exclu, et aucun élément page ou bloc non exclu ;
   - le réglage plat `publication.auto_publish_future_pages` vaut `true` (absent = vrai ; toute autre valeur = non, comme l'ADR 0036) ;
   - la page est `archived`, archivée strictement après le début de la campagne de la demande, ni exclue, ni déjà dans `publication_page`, ni déjà dotée d'une campagne de page.
3. **Service** `publication/services/future_pages.py` (`check_future_pages`), qui porte H-03. Pour chaque publication `published` du document, la demande est verrouillée (`FOR UPDATE`) et une campagne limitée à la page est lancée (`publication_check_run.page_id`, acteur système `system:future-pages`, journal `PUBLICATION_CHECKED` par `run_campaign`).
   - **Tout `passed`** : événement `PublicationPageReady` (`request_id`, `publication_id`, `document_id`, `page_id`, `run_id`) dans l'outbox. Il n'a pas d'abonné tant qu'E11.7b n'est pas livrée : il est inoffensif.
   - **Sinon** : la page n'est pas publiée. La demande **reste `published`** (aucune transition, aucune migration). Une entrée `publication_history` `CHECK_FAILED` (`page_id`, `run_id`, `outcome`) est écrite, et la notification `publication_needs_correction` part vers `requested_by` (objet `publication_request`, paramètres `page_id` et `page_number`). Elle est in-app par défaut ; l'organisation peut activer la copie par e-mail (H-31).
   - Les pages déjà publiées restent en ligne.
4. **Déclencheurs**, file `default` (examen des fichiers, aucune écriture publique) :
   - `publication.on_page_archived` (`PageArchived`) ;
   - `publication.on_publication_published` (`PublicationPublished`) : rattrape les pages écartées par la décision 1 dont le `PageArchived` est arrivé avant la publication.
5. **Publication suspendue** : aucune page future n'est examinée. Le rattrapage se fera à la reprise (E12.1).
6. **`publication.on_document_sealed` n'est pas codé.** Après le scellement, aucune page ne peut plus être archivée (INV-10), donc plus de `PageArchived`. Une page archivée juste avant reste une page future légitime.
7. **Façades.** `CatalogPage` (`documents`) porte `archived_at` ; `archiving.api` exporte `PageArchived`.

## Options écartées

- **Transition `published → needs_correction`** : elle changerait la machine à états de la demande et masquerait l'état publié des autres pages. L'état « à corriger » de la page est porté par sa campagne, `CHECK_FAILED` et la notification.
- **Campagne au moment de la publication sur toutes les pages** : coûteux, et faux pour les pages arrivées après la campagne.
- **Rejouer l'événement `PageArchived`** : il n'existe pas de rejeu ; d'où `on_publication_published`.
- **Publier dans le même handler que la campagne** : ce handler tourne sur `default`, et seul le publisher écrit la zone publique (INV-3). La publication de la page revient à E11.7b, sur le worker du publisher, sous le verrou de l'ADR 0073.

## Conséquences

- **Code** : `publication/domain/future_pages.py`, `publication/services/future_pages.py`, `publication/repositories/publications.py`, `publication/handlers.py`, `publication/events.py` (`PublicationPageReady`), `publisher/service.py` (`checked_pages`), `documents/repositories/catalog.py`, `archiving/api.py`.
- **Données** : aucune migration, aucun changement d'API.
- **Écarts au pack** : le pack dit que la demande passe en `needs_correction` (ARCHITECTURE §12.7, DOMAIN_MODEL §6.4 et §9.14) ; elle reste `published`. Il nomme `publication.workflows.future_pages` ; H-03 vit dans `services/future_pages.py`. Les deux points sont corrigés dans le pack avec cet ADR.
- **Journal** : `PUBLICATION_CHECKED` (campagne de la page). `PUBLICATION_PAGE_ADDED` et `PAGE_ADDED` viennent avec E11.7b.
- **Réversibilité** : sans abonné à `PublicationPageReady`, l'événement est inoffensif. Retirer les handlers ne touche aucune donnée publiée.
- **Points ouverts** : décision humaine sur une page bloquée (E11.7c) ; rattrapage à la reprise d'une publication suspendue (E12.1).
