# Module `admin`

Journal (consultation), intégrité, registre des traitements, supervision, file des signalements.

Phase 1. Structure : `docs/ARCHITECTURE.md` §6.1 ; façade : `api.py`. Événements émis et consommés : `docs/ARCHITECTURE.md` §4 et §11.

Livré en E2.2b : rapports de vérification des chaînes du journal (table `audit_verification`), tâche quotidienne `audit.verify_chain` (`tasks.py`), `POST /audit:verify`, `POST /platform/audit:verify` et leurs rapports (`router.py`), règle de `audit.verify` (`policies.py`). Émet et consomme `AuditVerificationRequested` (`events.py`, `handlers.py`).

Livré en E13.2a (ADR 0092) : tâche quotidienne `storage.fixity_sweep` (`tasks.py`, 03:00, file `fixity`, `FIXITY_SWEEP_ENABLED`) sur chaque copie configurée, commande `kimoko storage fixity-sweep` ; handler `admin.on_fixity_failed` (`handlers.py`) : notification `fixity_failed` aux `org_admin` et `archivist`, ligne `error` `fixity_alert` dans le journal technique.
Livré en E13.5a : registre des traitements de l'organisation (`GET` et `PUT /admin/processing-register`, `ETag` et `If-Match`, remplacement par différence, journal en nombres seulement ; `domain/processing_register.py`, `repositories/processing_register.py`, `services/processing_register.py`, ADR 0096).
Livré en E13.5b : supervision de plateforme sans contenu (`GET /platform/anomalies`, `central_supervisor` ; `GET /platform/metrics`, deux rôles de plateforme), des nombres par organisation tirés des fonctions `SECURITY DEFINER` `app.platform_anomalies` et `app.platform_pilot_metrics` ; règle `PlatformAggregatesRule` (`policies.py`), `domain/supervision.py`, `repositories/supervision.py`, `services/supervision.py`, ADR 0094.
Livré en E13.2b : permission `fixity.read` et `GET /admin/fixity-reports` (liste des contrôles d'intégrité par curseur, couverture à 30 jours par copie ; `repositories/fixity_reports.py`, `services/fixity_reports.py`, ADR 0092).
E13.5c (ADR 0095) : la modération de plateforme (`/platform/publications`) vit dans le module `publication` ; elle n'ajoute rien à `admin`, seulement deux fonctions à la liste exacte DB-25.
Livré en E13.1a : lecture du journal de l'organisation (`GET /audit`, filtres, curseur par `seq` ; `services/audit_journal.py`, requête dans `core.audit`), règle `AuditReadRule` (`policies.py`) : `org_admin` et `archivist` (matrice suivie), ADR 0099 ; `GET /documents/{id}/audit` reporté.
