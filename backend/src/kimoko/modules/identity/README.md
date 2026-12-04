# Module `identity`

Utilisateurs, organisations, adhésions, rôles, invitations, provisionnement juste à temps.

Phase 1. Structure : `docs/ARCHITECTURE.md` §6.1 ; façade : `api.py` (dépendance FastAPI `authenticated_user`, `AuthenticationService`, règle `require_second_factor` de SEC-01). Événements émis et consommés : `docs/ARCHITECTURE.md` §4 et §11.

Handlers (`handlers.py`, E2.6b) : `identity.on_notification_created` (file `default`) envoie la copie par e-mail d'une notification quand son type et le paramètre d'organisation `notifications.email.<type>` la demandent (H-31, ADR 0020). `identity.on_active_account_invited` (E2.6c) écrit à un compte déjà actif qu'une invitation l'attend ; événement émis : `ActiveAccountInvited`.
