# Module `publication`

Demandes, autorisations, contrôles, copie publique, publisher, retrait, expiration, suspension, signalements.

Fin de vie (E12.1a, ADR 0083) : `services/lifecycle.py` retire et fait expirer une publication ; le publisher supprime ensuite la copie publique (`publisher/ending.py`, handlers `publication.unpublish` et `publication.unpublish_expired`). Tâche quotidienne `publication.expire_due` (`tasks.py`).

Modération par l'exploitant (E13.5c, ADR 0095) : `GET /platform/publications?org=&slug=`, `POST /platform/publications/{id}/suspend|resume` (`platform_operator`, contexte de plateforme) ; localisation par les fonctions `SECURITY DEFINER` `app.platform_publication_locate` et `app.platform_publication_find` (`repositories/moderation.py`, ressource `PlatformPublicationTarget` de `domain/moderation.py`), puis `PublicationLifecycleService.move_by_platform` dans une transaction de l'organisation, sans lire le document ; journal de l'organisation avec `via: platform`.

Phase 1. Structure : `docs/ARCHITECTURE.md` §6.1 ; façade : `api.py` (vide jusqu'à l'epic qui implémente le module). Événements émis et consommés : `docs/ARCHITECTURE.md` §4 et §11.
