# 0019 — Boîte de réception de développement (Mailpit)

- Statut : accepté (par Gael le 03/12/2026)
- Date : 03/12/2026
- Tâche : E1.5e (E1.5e0)
- Règles concernées : DEP-06, DEP-20, ADR 0010

## Contexte

Les invitations (E1.5e) créent un compte Keycloak et lui font envoyer un e-mail de première connexion (vérification de l'adresse, choix du mot de passe). La passerelle d'administration (E1.5c) le demande à Keycloak, qui l'envoie par SMTP. En développement, `.env.example` désigne un relais `smtp-relay:1025` qui n'existe pas, et le realm de dev n'a aucun serveur SMTP. Résultat : inviter une adresse inconnue répond `503`, et le parcours d'invitation ne peut être essayé ni par les développeurs ni par Gael dans les fiches de recette.

En production, le relais est fourni par l'exploitant et constitue la seule sortie de la zone privée (DEP-06).

## Décision

- **Développement seulement** : service Compose `smtp-relay` fondé sur Mailpit (`axllent/mailpit`, licence MIT), version épinglée par empreinte. Mailpit garde les messages en mémoire (500 au plus), ne les relaie **jamais** (aucune configuration de relais) et accepte toute authentification SMTP. Il reprend le nom et le port déjà prévus dans `.env.example`, si bien que `api` et `worker-default` n'ont rien à changer.
- Réseaux : `private` (expéditeurs Keycloak, `api`, `worker-default`) et `edge` (interface web derrière le proxy). Les deux sont internes : Mailpit n'a aucune sortie.
- Interface web servie par Caddy sur `https://mail.kimoko.localhost`, dans un fichier de sites de développement (`infra/caddy/dev/mail.caddy`) importé par motif (`import /etc/caddy/dev/*.caddy`) et monté seulement par `docker-compose.yml`.
- Realm de dev : le script `create-dev-users.sh` (DEP-20) règle `smtpServer` vers `smtp-relay:1025`, ce qui s'applique aussi à une stack existante sans `make reset-dev`.
- `docker-compose.prod.yml` met `smtp-relay` dans le profil `development-only` et redéfinit les volumes du proxy sans le dossier `dev` (`!override`). Deux tests de `tests/security/test_compose_isolation.py` le vérifient.

## Options écartées

- **Aucun relais en dev, e-mail désactivé** : le parcours d'invitation ne serait pas jouable, et une erreur ignorée en dev masquerait un vrai défaut.
- **Écrire l'e-mail dans les journaux** : contraire à SEC-06 (pas de lien d'action ni d'adresse dans les journaux).
- **MailHog** : n'est plus maintenu.
- **Interface publiée sur un port de l'hôte** : seul le proxy publie des ports (test de Compose).

## Conséquences

- Un service de plus en dev (≈ 30 Mo de mémoire, limite de 128 Mo).
- L'interface de Mailpit n'a pas d'authentification : elle n'est joignable que sur le poste de développement (domaine `*.localhost`). Elle montre les liens d'activation des comptes invités, ce qui est voulu en dev.
- Aucun effet en staging ou en production : le service et le site n'y existent pas. `SMTP_HOST` y désigne le relais de l'exploitant (DEP-06).
- Réversible : retirer le service, le fichier `infra/caddy/dev/mail.caddy` et le réglage du realm.
