# 0005 — Outbox transactionnelle + Procrastinate, handlers idempotents

- Statut : proposé
- Date : 05/12/2026
- Tâche : E2.8 (réalisée en E2.3 à E2.7)
- Règles concernées : INV-6, ARCH-02, ARCH-04, ARCH-05, ARCH-06, DB-03, DB-21, DEP-04, H-31

## Contexte

Les modules communiquent par événements de domaine (CLAUDE.md §7.2). Un effet asynchrone (e-mail, publication, indexation) ne doit être ni perdu si le processus s'arrête après le commit, ni appliqué deux fois si le worker redémarre. Le pack impose PostgreSQL sans Redis ni Kafka (CLAUDE.md §5).

## Décision

1. **Outbox transactionnelle** : `Outbox.add(uow, actor, event)` écrit une ligne `outbox_event` dans la transaction métier (comme `AuditLog.append`). Le trigger `trg_outbox_notify` émet `NOTIFY outbox`. Un événement non distribué ne peut pas être supprimé (`trg_outbox_keep_pending`).
2. **Distribution par Procrastinate**, qui vit dans la même base : `core.dispatch_outbox` crée un job par abonné et marque `dispatched_at` dans une même transaction (un savepoint par événement ; arrêt au premier échec, 10 tentatives). Réveil par `LISTEN outbox` ; filet périodique toutes les 2 s (`queueing_lock` + `lock` : un passage en attente, un en cours).
3. **Handlers idempotents** : `@event_handler(blueprint, Event, name="<module>.<nom>", queue=…)`. `run_handler` insère d'abord `(event_id, handler_name)` dans `processed_event` (`ON CONFLICT DO NOTHING`) : marque et effet sont validés dans la même transaction, ou aucun des deux. Livraison **au moins une fois** pour les effets hors base (e-mail), **exactement une fois** pour les effets en base.
4. **Reprise des jobs orphelins** : `core.retry_stalled_jobs` (chaque minute) remet en `todo` les jobs de workers sans battement de cœur Procrastinate depuis 30 s.
5. **Files et workers** : `default`, `outbox`, `fixity` sur `worker-default` ; `ingest` et `publication` isolées, jamais combinées avec une autre file (credentials et réseau).
6. **Santé** : chaque worker réécrit un fichier de battement toutes les 5 s sur sa boucle d'événements ; `kimoko worker-healthcheck` échoue au-delà de 30 s (DEP-04).
7. **Purges** : événements distribués après 90 jours, marques `processed_event` après la même durée, jobs réussis supprimés à la fin.

## Options écartées

- **Redis/Celery, Kafka** : service d'infrastructure supplémentaire interdit sans ADR (CLAUDE.md §14) ; Procrastinate suffit au volume du pilote.
- **Publier directement après le commit** : perd l'événement si le processus s'arrête entre les deux.
- **Exactement-une-fois pour les e-mails** : impossible sans accusé du relais SMTP ; on accepte un doublon rare plutôt qu'une perte.
- **Sonde HTTP interne du worker** : un port de plus à protéger ; le fichier suffit.

## Conséquences (code, données, migration, réversibilité)

- Tables `outbox_event`, `processed_event`, schéma `procrastinate` (copie versionnée du SQL de la bibliothèque, testée contre la version installée : une montée de version exige une migration).
- Un handler ne doit dépendre d'aucun ordre global ; il relit l'état courant.
- Un événement en échec définitif reste visible ; rejeu manuel et alerte reportés (E13).
- Migrer vers un bus (Kafka, phase 4) ne remplace que le dispatcher.
