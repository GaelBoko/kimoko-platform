# RCT-E2-07 — Démonstration de l'epic E2 : journal chaîné et outbox

| | |
|---|---|
| Tâche | E2.8 (démonstration 🎬 de l'epic) |
| Version minimale | `epic/E2-audit-outbox` après fusion d'E2.8 |
| Durée | ~25 min |
| Règles vérifiées | INV-6, R20, ARCH-04, DEP-04 ; les quatre critères ⛔ d'E2 |

## Objectif

Rejouer la démonstration de la roadmap : 1 000 opérations concurrentes donnent une chaîne valide ; une altération est détectée au bon `seq` ; un worker tué pendant un événement ne l'applique qu'une fois ; la sonde signale un worker bloqué.

## Prérequis

- [RCT-00](RCT-00-preparer-le-poste.md) jouée ; `make dev` et `make migrate` sur la version indiquée, images `api` et `worker-default` reconstruites ; installation amorcée ([RCT-E1-02](RCT-E1-02-amorcer-installation.md)).

## Étapes

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 1 | `cd backend && uv run pytest tests/integration/core/test_audit_log.py -q` | Le test des 1 000 opérations concurrentes passe : chaîne valide, `seq` sans trou. (Relancer seul si la machine est chargée.) | | |
| 2 | `make audit-verify` | Code de sortie 0, toutes les chaînes valides. | | |
| 3 | Altérer une entrée : voir [RCT-E2-01](RCT-E2-01-verifier-le-journal.md) étapes d'altération (propriétaire des tables, trigger désactivé). | La modification est faite. | | |
| 4 | `make audit-verify` | Code de sortie 1, rupture signalée au `seq` modifié. Remettre l'entrée en état. | | |
| 5 | `UPDATE`/`DELETE` sur `audit_log` avec `app_rw` | Refus (trigger d'ajout seul, INV-6). | | |
| 6 | Worker tué pendant un événement : `cd backend && uv run pytest tests/integration/core/test_handlers.py -k killed -q` | Tué avant puis après le commit, l'effet est appliqué une seule fois (`processed_event`). | | |
| 7 | `docker ps --filter name=kimoko-worker-default --format '{{.Status}}'` | `(healthy)`. | | |
| 8 | Simuler un worker bloqué : `docker exec kimoko-worker-default kill -STOP 1`, attendre 60 s, relancer la commande de l'étape 7 | `(unhealthy)`. | | |
| 9 | `docker exec kimoko-worker-default kill -CONT 1`, attendre 20 s | De nouveau `(healthy)`. | | |

## Remise en état

Étape 4 : restaurer l'entrée modifiée ou `make reset-dev`. Étape 9 : rien.

## Historique

| Date | Version | Testeur | Résultat | Remarques |
|---|---|---|---|---|
| 05/12/2026 | `epic/E2-audit-outbox` | Claude | non jouée | Démonstrations en pause ; les étapes 1, 5, 6 sont couvertes par les tests automatiques ; sonde (7) vérifiée à la main sur E2.7 |
