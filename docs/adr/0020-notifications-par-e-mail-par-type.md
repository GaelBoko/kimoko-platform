# 0020 — Copie des notifications par e-mail, choisie par type et par organisation (H-31)

- Statut : accepté
- Date : 04/12/2026
- Tâche : E2.6 (E2.6b)
- Règles concernées : DB-20, DEP-06, ARCH-02, ARCH-04, SEC-06, INV-4, INV-9, CLAUDE.md §9.4, **H-31** (nouvelle hypothèse)

## Contexte

La tâche E2.6 prévoit un « service d'envoi (in-app ; e-mail via le relais SMTP) » (DB-20, DEP-06). Le pack ne dit pas quelles notifications partent aussi par e-mail. Gael a tranché le principe le 04/12/2026 : **par type de notification, en données**, avec un défaut du catalogue que chaque organisation peut surcharger. Le détail (forme du paramètre, moment de la décision, contenu de l'e-mail, garanties de livraison) reste à fixer.

## Décision

🟡 **HYPOTHÈSE H-31** : chaque type de notification déclare s'il part aussi par e-mail (`notification_kind(code, email=…)`, défaut `False`). Une organisation surcharge ce choix par le paramètre booléen `notifications.email.<type>` de `organization.settings` (DOMAIN_MODEL §14). Toute autre valeur qu'un booléen est ignorée et le défaut s'applique.

Mise en œuvre :

- `Notifier.notify(uow, actor, …)` écrit la notification **et** l'événement `NotificationCreated` (identifiant seul) dans la même transaction que l'opération qui notifie.
- Le handler idempotent `identity.on_notification_created` (file `default`, donc `worker-default`, seul processus qui reçoit le relais SMTP et `KIMOKO_APP_URL`) relit la notification et **lit le paramètre au moment de l'envoi** : un changement de réglage vaut pour les notifications pas encore traitées.
- Il n'écrit qu'à un compte non désactivé et encore membre actif de l'organisation.
- Contenu : sujet « Kimoko : <titre du type> » et un court texte dans la langue du membre (`app_user.locale`, français à défaut), avec un lien `KIMOKO_APP_URL/notifications/{id}`. Jamais les `params`, l'objet ni un contenu documentaire : l'écran relit l'objet avec les droits du lecteur (INV-4, INV-9). Le titre vient de la clé `notifications.<type>.title` si le module producteur l'a déclarée, sinon d'un titre générique.
- Envoi par `smtplib` (bibliothèque standard, aucune dépendance), dans un thread ; STARTTLS et authentification quand le relais les propose.
- Un type inconnu du worker fait échouer le job (visible dans Procrastinate) au lieu d'être ignoré : un type se déclare dans un module que les workers importent.

## Options écartées

- **Tout envoyer par e-mail, ou rien** : ne distingue pas une alerte qui attend une action (approbation d'un retrait) d'une information.
- **Préférence par membre** : plus fine, mais demande un écran et une table ; peut s'ajouter plus tard par-dessus ce réglage (le réglage d'organisation resterait le plafond).
- **Décider à l'écriture (événement émis seulement si l'e-mail est voulu)** : figerait le réglage au moment de la notification et obligerait chaque producteur à lire les paramètres.
- **Colonne `emailed_at`** pour un envoi exactement une fois : un e-mail ne se reprend pas ; un envoi suivi d'un commit raté le renverrait quand même. On accepte « au moins une fois », plutôt qu'une perte silencieuse.
- **Bibliothèque SMTP asynchrone (aiosmtplib)** : une dépendance de plus pour un volume faible ; un thread suffit.

## Conséquences

- Code : `core/notifications.py` (`NotificationKind.email`, `email_enabled`, `NotificationCreated`), `core/mail.py` (`Mailer`, `SmtpMailer`), `core.jobs.JobResources` (`mailer`, `app_url`), `core.handlers.ReceivedEvent.resources`, `identity/handlers.py`, `identity/services/notification_email.py`.
- Configuration : `KIMOKO_APP_URL` exigée par `worker-default` en plus de SMTP et `MAIL_FROM`.
- Données : aucune migration ; un événement d'outbox par notification.
- Livraison au moins une fois : un membre peut, rarement, recevoir deux fois le même e-mail (commit raté après l'envoi).
- Le relais n'impose pas encore TLS : un réglage de déploiement l'exigera pour la production (à traiter avec DEPLOYMENT, DEP-06).
- Réversible : retirer le handler suffit à revenir aux notifications dans l'application seules.
