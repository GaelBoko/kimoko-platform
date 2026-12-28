# Module `admin`

Journal (consultation), intégrité, registre des traitements, supervision, file des signalements.

Phase 1. Structure : `docs/ARCHITECTURE.md` §6.1 ; façade : `api.py`. Événements émis et consommés : `docs/ARCHITECTURE.md` §4 et §11.

Livré en E2.2b : rapports de vérification des chaînes du journal (table `audit_verification`), tâche quotidienne `audit.verify_chain` (`tasks.py`), `POST /audit:verify`, `POST /platform/audit:verify` et leurs rapports (`router.py`), règle de `audit.verify` (`policies.py`). Émet et consomme `AuditVerificationRequested` (`events.py`, `handlers.py`).

Livré en E13.2a (ADR 0092) : tâche quotidienne `storage.fixity_sweep` (`tasks.py`, 03:00, file `fixity`, `FIXITY_SWEEP_ENABLED`) sur chaque copie configurée, commande `kimoko storage fixity-sweep` ; handler `admin.on_fixity_failed` (`handlers.py`) : notification `fixity_failed` aux `org_admin` et `archivist`, ligne `error` `fixity_alert` dans le journal technique.
