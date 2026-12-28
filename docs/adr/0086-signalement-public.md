# 0086 — Signalement d'un contenu public : réception et relève

- Statut : proposé
- Date : 27/12/2026
- Tâche : E12.2a (E12.2a1, E12.2a2)
- Règles concernées : INV-3, INV-5, INV-6, INV-9, H-12, ARCH-07, DB-13, SEC-16, API-18 ; ADR 0074, 0084

## Contexte

Un visiteur doit pouvoir signaler un contenu publié (`POST /public/v1/reports`, `API_SPECIFICATION.md` §10.3). Le pack fixe la table `pub.incoming_report` (seule écriture depuis la zone publique, ARCH-07), la table privée `app.publication_report` (contact chiffré), la relève par le publisher et la limite de débit. Il demande un « jeton anti-robot » sans en décrire le mécanisme, ne nomme pas la tâche de relève, ne prévoit ni opération d'audit pour le dépôt d'un signalement ni notification, et renvoie la purge à trois ans (SEC-16) sans tâche.

E12.2 est découpée : **E12.2a** livre la réception (**E12.2a1** : table publique, jeton, `POST /reports`) et la relève (**E12.2a2** : table privée, tâche du publisher, traces) ; **E12.2b** livre le traitement par l'organisation (liste, lecture, résolution).

## Décision

1. **Jeton anti-robot sans tiers.** `GET /public/v1/reports/challenge` rend `{challenge_token}` (`Cache-Control: no-store`). Le jeton est l'encodage base64url de `émis (8 octets) + nonce (16 octets) + HMAC-SHA256`, la signature portant sur un préfixe de domaine `kimoko.report-challenge.v1` suivi de l'heure et du nonce. Il est valable **de 3 s à 30 min** après son émission et **ne sert qu'une fois** (nonce mémorisé par le processus `public-api`). Un jeton refusé parce que trop jeune n'est pas consommé. Aucun service tiers (pas de captcha externe).
2. **Clé dédiée.** Un secret propre à `public-api` : variable `REPORT_CHALLENGE_KEY_FILE` (marquée `[UNIQUEMENT public-api]` dans `.env.example`), secret `report_challenge_key` monté dans ce seul conteneur (`docker-compose.yml`, déclaré dans `docker-compose.prod.yml`), créé en développement par `gen-dev-secrets.sh` (sans toucher aux secrets existants). 32 octets au moins, une clé par ligne : la première signe, toutes vérifient (rotation annuelle avec chevauchement, comme les autres clés HMAC). Le préfixe de domaine reste dans la signature. La zone privée ne voit jamais cette clé.
3. **Origine.** `POST /reports` exige l'en-tête `Origin` égal à l'origine du portail (`KIMOKO_PUBLIC_URL`), comme `SECURITY_MODEL.md` le demande pour les formulaires publics. Origine absente ou autre, jeton absent, falsifié, expiré ou déjà servi : **`400 REPORT_CHALLENGE_INVALID`**, sans rien écrire. CORS par chemin : `GET` ouverts à toute origine sur toutes les routes, comme avant ; sur `/public/v1/reports` seulement, `POST` et l'en-tête `Content-Type` acceptés pour la seule origine du portail (aucune origine si l'URL du portail n'est pas configurée). La route revérifie l'en-tête `Origin` pour les clients qui sautent le contrôle préalable.
4. **Réponse uniforme (INV-9).** Une fois le jeton accepté, la réponse est toujours **`202 {"received": true}`**. La ligne n'est écrite que si la publication est active, non expirée, de l'organisation indiquée, et, si un numéro de page est donné, si cette page est publiée (pas un avis de retrait). Sinon rien n'est écrit et la réponse est identique : on ne révèle pas l'existence d'un contenu non public.
5. **Débit.** La règle `public_reports` (5 par heure et par IP, ADR 0074) s'applique au seul `POST /public/v1/reports`, avant la règle générale.
6. **Relève.** Tâche périodique `publication.collect_incoming_reports` (file `publication`, toutes les 5 minutes, verrou de même nom, worker `publisher`). Par lot de 200, dans l'ordre d'arrivée : création de `app.publication_report` (même identifiant, `ON CONFLICT DO NOTHING` : rejouable), contact **scellé** par la clé de l'organisation (DB-13, contexte lié à l'identifiant du signalement), message **en clair**, puis suppression de la ligne publique. Une ligne dont la publication n'existe plus en privé est supprimée sans suite (journal technique avec identifiants seulement).
7. **Traces.** Dans la transaction de création : évènement d'historique `REPORTED`, opération d'audit **`PUBLICATION_REPORTED`** (nouvelle, ajoutée au catalogue), notification de chaque `org_admin` de l'organisation par le nouveau type **`publication_reported`**. Le message et le contact n'entrent ni dans l'historique, ni dans le journal, ni dans la notification : seulement le motif, le numéro de page, et deux booléens (`has_message`, `has_contact`).
8. **Droits.** `pub.incoming_report` : `INSERT` seul pour `public_reader` ; `SELECT` et `DELETE` seuls pour `publisher_writer` (les privilèges par défaut d'E0.6 sont révoqués explicitement). `app.publication_report` : RLS (`ENABLE`, `FORCE`, `tenant_isolation`) ; `app_rw` a `SELECT`, `INSERT` et `UPDATE` sur les seules colonnes de traitement (`handled_by`, `handled_at`, `resolution`, `reporter_contact_enc`), ni `DELETE` ni `TRUNCATE`.
9. **Purge à trois ans (SEC-16) reportée.** Elle demande l'effacement de `reporter_contact_enc` (colonne déjà modifiable par `app_rw`) ; la tâche sera ajoutée avec le traitement (E12.2b) ou en E13.

## Options écartées

- **Captcha d'un tiers** : envoie l'adresse IP du visiteur à un service extérieur, contraire à la souveraineté.
- **Réutiliser la clé des curseurs de `public-api`** avec un préfixe de domaine : évite un secret, mais lie la rotation des curseurs à celle des jetons et mélange deux usages sous une même clé.
- **`404` pour une publication inconnue** : révèle ce qui existe (INV-9).
- **Message chiffré** : il doit être lu par l'organisation pour traiter le signalement et ne désigne pas le visiteur ; seul le contact est une donnée personnelle.
- **Relève à chaque requête** : ferait écrire `public-api` dans la zone privée, interdit (INV-3).

## Conséquences

- Code : `public_api/report_challenge.py`, `public_api/routers/reports.py`, `public_api/repositories/reports.py` ; `publication/publisher/reports.py` et sa tâche ; façade `identity.api.organization_administrators`.
- Migrations : `e12_2a_public_incoming_report` (publique) et `e12_2a_private_publication_report` (privée, type `app.report_reason`). Réversibles. La migration publique est livrée avec E12.2a1, la migration privée avec E12.2a2 (seule la relève l'utilise). La migration privée a pour parent `e11_3a_private_repr_block`, comme celle d'E12.1c2 (`e12_1c2_private_pub_options`) : elle sera rattachée à `e12_1c2_private_pub_options` une fois E12.1c2 fusionnée (`down_revision` et tête attendue dans `tests/integration/migrations/test_migrations.py`).
- Infrastructure : variable `REPORT_CHALLENGE_KEY_FILE` et secret `report_challenge_key` (`infra/compose/docker-compose.yml`, `docker-compose.prod.yml`, `.env.example`, `scripts/gen-dev-secrets.sh`) ; en production, créer `/etc/kimoko/secrets/report_challenge_key` avant la mise à jour, sinon `public-api` ne démarre pas.
- Nonces mémorisés en mémoire : avec plusieurs processus `public-api`, un jeton pourrait servir une fois par processus ; la limite de débit par IP reste la borne. Un registre partagé sera à prévoir si `public-api` passe à plusieurs instances.
- Le contact reste en clair dans `pub.incoming_report` jusqu'à la relève (5 minutes au plus en fonctionnement normal) ; la ligne est illisible pour `public_reader`.
- Divergences signalées : mécanisme du jeton absent du pack ; `DATABASE_DESIGN.md` disait « lors d'une suspension : `is_active = false` seulement », contraire à l'ADR 0084 (corrigé) ; tâche de relève non nommée ; opération `PUBLICATION_REPORTED` et notification `publication_reported` absentes du pack.
