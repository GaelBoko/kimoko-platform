# Module `archiving`

Aperçu et archivage d'une page, scellement du document, import, erratum, retrait exceptionnel.

Phase 1. Structure : `docs/ARCHITECTURE.md` §6.1 ; façade : `api.py` (vide jusqu'à l'epic qui implémente le module). Événements émis et consommés : `docs/ARCHITECTURE.md` §4 et §11.

Livré en E13.2a (ADR 0092) : `SealVerification` vérifie une copie au choix (base comparée au manifeste sur la principale seulement) ; `ArchiveFixitySweep` (`services/fixity_sweep.py`) contrôle les pages archivées d'une organisation sur une copie, une transaction par page, les `ceil(N/30)` moins récemment vérifiées chaque jour.
