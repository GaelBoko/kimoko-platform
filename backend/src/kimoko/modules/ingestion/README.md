# Module `ingestion`

Téléversements, antivirus, conversion, OCR, transcription, dérivés.

Livré en E3.3b : `domain/uploads.py` (usages, types et limites), `services/uploads.py` (`UploadService` : annonce, URL présignées de parts, reprise, assemblage), `router.py` (`/uploads`), table `upload`.

Livré en E3.3c : `services/verification.py` (taille, empreinte, type réel, ZIP, réécriture chiffrée), `handlers.py`, purge des envois abandonnés. Livré en E3.4 : `providers/clamd.py` (INSTREAM), `services/scan.py`, événement `UploadVerified`.

Phase 1. Structure : `docs/ARCHITECTURE.md` §6.1 ; façade : `api.py` (vide jusqu'à l'epic qui implémente le module). Événements émis et consommés : `docs/ARCHITECTURE.md` §4 et §11.
