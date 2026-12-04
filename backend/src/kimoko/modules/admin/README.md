# Module `admin`

Journal (consultation), intégrité, registre des traitements, supervision, file des signalements.

Phase 1. Structure : `docs/ARCHITECTURE.md` §6.1 ; façade : `api.py`. Événements émis et consommés : `docs/ARCHITECTURE.md` §4 et §11.

Livré en E2.2b : rapports de vérification des chaînes du journal (table `audit_verification`), tâche quotidienne `audit.verify_chain` (`tasks.py`), `POST /audit:verify`, `POST /platform/audit:verify` et leurs rapports (`router.py`), règle de `audit.verify` (`policies.py`). Émet et consomme `AuditVerificationRequested` (`events.py`, `handlers.py`).
