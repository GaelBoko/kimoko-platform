# Rapport de fin d'epic E2 — Journal chaîné et outbox

- Date : 05/12/2026
- Branche : `epic/E2-audit-outbox`, poussée sur `origin`, pas encore fusionnée dans `main`
- Rédigé par : Claude Code, pour Gael

**État :** toutes les tâches d'E2 sont fusionnées dans `epic/E2-audit-outbox`. 776 tests backend collectés ; derniers lancements ciblés verts, avec l'instabilité signalée plus bas.

## Ce qui est livré

| Tâche | Contenu |
|---|---|
| E2.1a–c | Table `audit_log` en ajout seul (triggers, RLS), `core.hashing` (JCS), `AuditLog.append` chaîné, journal branché dans identity |
| E2.2a–b | `verify_chain`, `kimoko audit verify`, table `audit_verification`, `POST /audit:verify` (202) et rapport consultable, tâche quotidienne `audit.verify_chain` |
| E2.3a–b | `outbox_event`, `core.events`, dispatcher Procrastinate (`LISTEN/NOTIFY` + filet de 2 s), purges, service Compose `worker-default` |
| E2.4a–b | `processed_event`, `@event_handler`, `core.retry_stalled_jobs`, purge des invitations expirées |
| E2.5a–b | `idempotency_key`, middleware `Idempotency-Key` (409, 428), appliqué aux POST d'identity et à la PWA |
| E2.6a–c | Table `notification`, `Notifier`, `GET /notifications`, `POST /notifications/{id}/read`, e-mail par type (H-31), e-mail d'invitation à un compte actif |
| E2.7 | Battement de cœur du worker, `kimoko worker-healthcheck`, healthcheck Compose de `worker-default` |
| E2.8 | ADR 0005, fiche de démonstration RCT-E2-07, ce rapport |

Fiches : [RCT-E2-01](../recette/RCT-E2-01-verifier-le-journal.md) à [RCT-E2-07](../recette/RCT-E2-07-demonstration-epic-e2.md). ADR [0005](../adr/0005-outbox-et-procrastinate.md) et [0020](../adr/0020-notifications-par-e-mail-par-type.md), **tous deux proposés** : à accepter.

## Critères d'acceptation

| Critère | Vérifié par |
|---|---|
| ⛔ 1 000 opérations concurrentes : chaîne valide sans trou de `seq` | `tests/integration/core/test_audit_log.py` (instable sous charge, voir écarts) |
| ⛔ Toute modification manuelle d'une entrée est détectée | `tests/integration/core/test_audit_chain.py` |
| ⛔ `UPDATE`/`DELETE` sur `audit_log` avec `app_rw` échoue | `tests/invariants/test_inv_06_audit_append_only.py` |
| ⛔ Événement traité une fois même si le worker redémarre | `tests/integration/core/test_handlers.py` + `killable_worker.py` (processus tué avant puis après commit) |

Vérifiés par tests automatiques seulement : la démonstration 🎬 (RCT-E2-07) n'est pas jouée, les démos étant en pause.

## Écarts et divergences à connaître

- **Livraison au moins une fois des e-mails** : le relais SMTP n'accuse pas réception dans la transaction ; un crash entre l'envoi et la marque peut dupliquer un e-mail (ADR 0005, 0020).
- **TLS du relais non imposé** : STARTTLS/AUTH seulement s'ils sont proposés ; à trancher avec DEP-06 avant la production.
- **PR au-dessus de 600 lignes** : E2.1b (~790), E2.2a (846), E2.2b2 (~840), E2.3b (~1 000, dont SQL tiers de 640), E2.5a (~1 000), E2.6b (~960) ; les tests et la documentation en forment une bonne part.
- **Test des 1 000 opérations instable** sous charge Windows (échoue dans une suite complète, passe seul) : à surveiller en CI, ne pas l'affaiblir.
- **DDL complété** : colonnes `actor_id`/`actor_system` sur `outbox_event` ; `response_headers` (Location seul) sur `idempotency_key`.
- **Nom de la tâche quotidienne** `audit.verify_chain` (nom du pack) et non `admin.…`.
- **Tâche ajoutée au catalogue** : `core.retry_stalled_jobs` (nécessaire à « worker redémarré »).
- **Journal d'audit** : `_clean` des tests désactive `trg_a_append_only` sur la base de test jetable ; pas d'entrée pour la purge des invitations ni pour la demande de vérification (aucune opération au catalogue).
- **RLS** : `RESTRICTIVE_POLICIES` ajouté au test général de forme exacte (notifications).
- **Limite connue** : la suppression des dernières entrées du journal n'est pas détectable avant l'ancrage RFC 3161 (H-17, phase 2).

## Reporté (avec sa tâche cible)

- Rejeu manuel d'un événement en échec, alerte critique sur chaîne rompue et gel des opérations : E13.
- Écran PWA des notifications (le lien `/notifications/{id}` n'a pas d'écran) : premier producteur ou E13.
- Sondes de `worker-ingest` et `worker-publisher` : avec leurs services (E3, E11) ; le mécanisme est prêt (`heartbeat.beating` est lancé par tout worker).
- Deux acceptations d'invitation simultanées avec la même clé : la seconde peut recevoir 404.

## Risques et points ouverts

- Tests sous Windows : ne pas reconstruire un conteneur pendant `pytest`.
- ADR 0005 et 0020 à accepter ; H-31 à confirmer.

## Pour clore l'epic

1. Jouer RCT-E2-07 quand les démos reprennent.
2. Fusionner `epic/E2-audit-outbox` dans `main`, sur décision de Gael.
3. Démarrer E3, sur instruction.
