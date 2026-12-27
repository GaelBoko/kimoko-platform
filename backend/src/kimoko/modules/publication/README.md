# Module `publication`

Demandes, autorisations, contrôles, copie publique, publisher, retrait, expiration, suspension, signalements.

Fin de vie (E12.1a, ADR 0083) : `services/lifecycle.py` retire et fait expirer une publication ; le publisher supprime ensuite la copie publique (`publisher/ending.py`, handlers `publication.unpublish` et `publication.unpublish_expired`). Tâche quotidienne `publication.expire_due` (`tasks.py`).

Phase 1. Structure : `docs/ARCHITECTURE.md` §6.1 ; façade : `api.py` (vide jusqu'à l'epic qui implémente le module). Événements émis et consommés : `docs/ARCHITECTURE.md` §4 et §11.
