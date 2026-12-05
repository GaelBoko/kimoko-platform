# RCT-E2-06 — Recevoir une notification par e-mail (`identity.on_notification_created`)

| | |
|---|---|
| Tâche | E2.6b |
| Version minimale | `epic/E2-audit-outbox` après fusion d'E2.6b |
| Durée | ~10 min |
| Règles vérifiées | DB-20, DEP-06 (seule sortie : le relais SMTP), H-31 / ADR 0020 (e-mail par type, réglage d'organisation), SEC-06 (aucune adresse dans les journaux), INV-4 / INV-9 (aucun contenu dans l'e-mail) |

## Objectif

Vérifier qu'une notification d'un type « envoyé par e-mail » arrive dans la boîte de réception du
membre, en texte simple, avec un titre dans sa langue et un lien vers l'application, **sans**
aucun paramètre ni contenu ; que l'organisation peut couper l'e-mail d'un type ; et qu'un type
inconnu du worker n'est jamais ignoré en silence (job en échec, visible).

> Aucun module ne produit encore de notification en phase 1 à ce stade (les premiers producteurs
> arrivent avec l'import, la publication et les retraits). La recette déclare donc un type de test
> `recette_e2_06` dans un petit script lancé **dans** le conteneur `worker-default` (même
> configuration SMTP que le worker), qui écrit une notification puis exécute le service d'envoi.
> Le worker lui-même, qui ne connaît pas ce type, laisse son job en échec : c'est l'étape 6.

## Prérequis

- [RCT-00](RCT-00-preparer-le-poste.md) jouée ; stack démarrée (`make dev`), migrée (révision
  `e2_6_private_notification`), amorcée (`make bootstrap` : organisation `plateforme`, compte
  `admin@dev.local`), `worker-default` reconstruit (`$DC up -d --build worker-default`).
- Abréviations : `DC="docker compose --project-directory infra/compose -f infra/compose/docker-compose.yml"`
  et `SQL="docker exec -u postgres kimoko-database psql -d kimoko_private -Atc"`.
- Enregistrer le script ci-dessous dans un fichier hors du dépôt, par exemple `/tmp/rct-e2-06.py` :

```python
import asyncio, os
from uuid import UUID
from kimoko import worker
from kimoko.core import db, ids
from kimoko.core.audit import AuditActor
from kimoko.core.db import DbScope, UnitOfWork
from kimoko.core.notifications import Notifier, notification_kind
from kimoko.modules.identity.services.notification_email import send_notification_email


async def main() -> None:
    plan = worker.plan(["default"])
    s = plan.settings
    engine = db.create_engine(
        s.private_database_url, s.private_database_password_file,
        application_name="kimoko-recette", pool_size=1,
    )
    sessions = db.session_factory(engine)
    resources = worker.job_resources(plan, sessions)
    kind = notification_kind("recette_e2_06", email=True)
    org, user = UUID(os.environ["ORG"]), UUID(os.environ["USR"])
    scope = DbScope.for_organization(org)
    async with UnitOfWork(sessions, scope) as uow:
        notification = await Notifier().notify(
            uow, AuditActor.system_actor("system:recette"), recipient=user, kind=kind,
            object_type="document", object_id=ids.new_id(), params={"ref": "canari-rct-e2-06"},
        )
    async with UnitOfWork(sessions, scope) as uow:
        outcome = await send_notification_email(
            uow, org, notification, mailer=resources.mailer, app_url=resources.app_url
        )
    print(notification, outcome.value)
    await engine.dispose()

asyncio.run(main())
```

## Données

| Valeur | Utilisation |
|---|---|
| `admin@dev.local` | Destinataire (membre de `plateforme`) |
| `canari-rct-e2-06` | Paramètre de la notification : ne doit **jamais** apparaître dans l'e-mail ni les journaux |
| `https://mail.kimoko.localhost` | Boîte de réception de dev (Mailpit, ADR 0019) |

## Étapes

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 1 | `ORG=$($SQL "SELECT id FROM app.organization WHERE slug='plateforme'"); USR=$($SQL "SELECT id FROM app.app_user WHERE email='admin@dev.local'"); echo $ORG $USR` | Deux identifiants. | | |
| 2 | `docker exec -i -e ORG=$ORG -e USR=$USR kimoko-worker-default python - < /tmp/rct-e2-06.py` | Une ligne `notification_email … outcome=sent` (identifiants seulement, **pas d'adresse**), puis `<id> sent`. | | |
| 3 | Ouvrir `https://mail.kimoko.localhost` | Un e-mail à `admin@dev.local`, sujet « Kimoko : Vous avez une nouvelle notification ». | | |
| 4 | Ouvrir l'e-mail | Texte simple, sans pièce jointe : le titre, un lien `https://app.kimoko.localhost/notifications/<id de l'étape 2>`, la mention « cet e-mail ne reprend aucun contenu ». Le mot `canari` n'apparaît nulle part. | | |
| 5 | Couper l'e-mail de ce type pour l'organisation : `$SQL "UPDATE app.organization SET settings = settings \|\| '{\"notifications.email.recette_e2_06\": false}' WHERE slug='plateforme'"`, puis rejouer l'étape 2 | `outcome=email_disabled`, puis `<id> email_disabled` ; aucun nouvel e-mail dans Mailpit. | | |
| 6 | Après une minute : `$SQL "SELECT status, attempts FROM procrastinate.procrastinate_jobs WHERE task_name='identity.on_notification_created'"` | Les jobs du worker sont `todo` (en attente de nouvel essai) ou `failed` après 5 essais : le worker ne connaît pas le type `recette_e2_06` et refuse de deviner. Aucun e-mail supplémentaire. | | |
| 7 | `docker logs kimoko-worker-default 2>&1 \| grep -c dev.local` | `0` : aucune adresse dans les journaux du worker. | | |

## Remise en état

`$SQL "UPDATE app.organization SET settings = settings - 'notifications.email.recette_e2_06' WHERE slug='plateforme'"` ;
`$SQL "DELETE FROM procrastinate.procrastinate_jobs WHERE task_name='identity.on_notification_created' AND status IN ('todo','failed')"` (base de développement seulement).
Les notifications de recette restent non lues dans `GET /notifications` ; elles n'ont aucun effet.

## Historique

| Date | Version | Testeur | Résultat | Remarques |
|---|---|---|---|---|
| 04/12/2026 | `task/E2.6b-notification-email` | Claude | non jouée | Démonstrations en pause. Vérification technique faite : étapes 1 à 4 et 6 observées sur la stack (e-mail reçu dans Mailpit, sans canari, job du worker en nouvel essai). Comportement couvert par `tests/integration/identity/test_notification_email.py` et `tests/unit/core/test_mail.py` |
