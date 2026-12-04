# RCT-E1-06 — Inviter un membre, accepter l'invitation

| | |
|---|---|
| Tâche | E1.5e (E1.5e0 boîte de réception de dev, E1.5e1 API, E1.5e2 écrans) |
| Version minimale | `epic/E1-identity` après fusion d'E1.5e2 |
| Durée | ~20 min |
| Règles vérifiées | H-28 (ADR 0016), SEC-01, DEP-14, INV-5, ADR 0019 |

## Objectif

Vérifier qu'un administrateur invite une adresse avec des rôles depuis l'écran « Membres » ;
que la personne reçoit l'e-mail de première connexion (dans la boîte de développement) ; qu'elle
voit l'invitation en se connectant et ne reçoit ses rôles qu'en l'**acceptant** ; qu'un membre
déjà présent ne peut pas être réinvité ; qu'un rôle sensible impose le second facteur dès la
première connexion.

## Prérequis

- [RCT-E1-05](RCT-E1-05-gerer-les-membres.md) jouée (second facteur de `admin@dev.local` enrôlé).
- Stack démarrée avec `make dev` **depuis cette version**, puis `make migrate` (table
  `invitation`).
- Deux fenêtres de navigation : une normale (administrateur), une **privée** (personne invitée).

## Données

| Valeur | |
|---|---|
| Administrateur | `admin@dev.local`, mot de passe `kimoko-dev-password`, avec son second facteur |
| Adresses à inviter | `zoe.invitee@dev.local` (auteur), `ali.archives@dev.local` (archiviste) |
| Boîte de réception de dev | `https://mail.kimoko.localhost` |

## Étapes

| N° | Action | Résultat attendu | OK / KO | Remarques |
|---|---|---|---|---|
| 1 | Fenêtre normale : se connecter à `https://app.kimoko.localhost/` comme `admin@dev.local` (code à usage unique), puis **Gérer les membres** | L'écran « Membres de Plateforme » affiche le bloc **Inviter une personne** au-dessus de la liste | | |
| 2 | Saisir `Zoe.Invitee@dev.local`, cocher **Auteur**, cliquer **Envoyer l'invitation** | Message « Invitation enregistrée pour zoe.invitee@dev.local, valable jusqu'au … » (14 jours plus tard) ; Zoé n'apparaît **pas** dans la liste des membres | | |
| 3 | Ouvrir `https://mail.kimoko.localhost` | Un e-mail de Kimoko adressé à `zoe.invitee@dev.local` contient un lien de mise à jour du compte | | |
| 4 | Fenêtre privée : ouvrir le lien de l'e-mail, confirmer l'adresse et choisir un mot de passe | Keycloak confirme la mise à jour du compte | | |
| 5 | Fenêtre privée : `https://app.kimoko.localhost/`, **Se connecter** comme `zoe.invitee@dev.local` | Accueil avec **Invitations en attente** : « Plateforme vous invite », « Rôles proposés : Auteur », date de validité. « Mes rôles » ne montre que Visiteur | | |
| 6 | Cliquer **Accepter l'invitation de Plateforme** | Le bloc d'invitations disparaît ; « Mes rôles dans cette organisation » montre Auteur et Visiteur | | |
| 7 | Fenêtre normale : recharger l'écran « Membres » | `zoe.invitee@dev.local` apparaît avec Auteur et Visiteur | | |
| 8 | Réinviter `zoe.invitee@dev.local` avec **Archiviste référent** | Alerte « Cette personne est déjà membre de l'organisation : modifiez ses rôles dans la liste. » | | |
| 9 | Inviter `author@dev.local` avec **Auteur** | Même alerte : un membre existant ne se réinvite pas | | |
| 10 | Inviter `ali.archives@dev.local` avec **Archiviste référent** ; dans la boîte de dev, ouvrir le nouveau lien et choisir un mot de passe ; puis se connecter avec ce compte dans une nouvelle fenêtre privée | Après le mot de passe, Keycloak demande d'**enrôler un second facteur** (code à usage unique) : le rôle sensible a placé le compte dans `mfa-required` dès l'invitation | | |
| 11 | Ali : accepter l'invitation, puis se déconnecter et se reconnecter avec son code | Ali est archiviste de Plateforme | | |
| 12 | (Depuis E2.6c, `worker-default` reconstruit.) Fenêtre normale : retirer Zoé de l'organisation, puis la réinviter avec **Auteur** | Message « Invitation enregistrée … » | | |
| 13 | Ouvrir `https://mail.kimoko.localhost` | Un e-mail de Kimoko à `zoe.invitee@dev.local`, sujet « Kimoko : une invitation à rejoindre « Plateforme » » : nom de l'organisation, date de validité, lien `https://app.kimoko.localhost/` ; **aucun** lien Keycloak de mise à jour du compte, aucun rôle cité | | |
| 14 | Fenêtre privée : se connecter comme Zoé | L'invitation de Plateforme attend sur l'accueil ; la refuser en ne faisant rien ne change rien | | |

## Remise en état

- Retirer Zoé et Ali depuis l'écran « Membres » (**Retirer de l'organisation**). Leurs comptes
  Keycloak restent ; Ali reste dans `mfa-required` (H-30, ADR 0018).
- Les e-mails de la boîte de dev disparaissent au redémarrage de `smtp-relay`.
- Pour tout remettre à zéro : `make reset-dev` (détruit les données de développement), puis
  `make dev` et `make bootstrap`.

## Historique

| Date | Version | Testeur | Résultat | Remarques |
|---|---|---|---|---|
| 04/12/2026 | `task/E2.6c-invitation-email` | Claude Code | Non jouée (démonstrations en pause) | Étapes 12 à 14 ajoutées ; couvertes par `tests/integration/identity/test_invitation_email.py` |
| 03/12/2026 | `task/E1.5e2-invitations-web` | Claude Code | Non jouée (démonstrations en pause à la demande de Gael) | Couverte par `tests/integration/identity/test_invitations_api.py` (API : invitation, réinvitation, 409, 422, 403/404, acceptation, expiration, concurrence, canari) et les tests Vitest « invitations (E1.5e) ». La boîte `https://mail.kimoko.localhost` répond (E1.5e0) |
