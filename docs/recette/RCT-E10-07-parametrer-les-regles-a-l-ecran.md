# RCT-E10-07 — Paramétrer les règles de contrôle à l'écran

| | |
|---|---|
| Tâche | E10.5c |
| Version minimale | `main` après fusion d'E10.5c |
| Durée | ~20 min |
| Règles vérifiées | API-12 et INV-11 (une règle ne s'affaiblit pas), ADR 0065, §10.1 (aucune action hors connexion), `Idempotency-Key`, accessibilité (tableau, `role="status"`, focus) |

## Objectif

Vérifier qu'un administrateur d'organisation consulte les 14 règles de contrôle de publication, règle un seuil et désactive puis réactive une règle non bloquante depuis l'application. Aucune règle bloquante ne peut être désactivée, aucune règle prévue en phase 2 ne peut être activée. Aucun code technique n'est affiché. Rien ne part hors connexion.

## Prérequis

- `make dev` à jour de `main` (E10.4b et E10.5c) ; `make seed` fait.
- Comptes `admin@dev.local` (avec second facteur enrôlé), `author@dev.local` (sans `policy.manage`), mot de passe `kimoko-dev-password` (fictifs, stack de développement seulement).
- Contrat de l'API : RCT-E10-04.

## Étapes

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 1 | Se connecter en `author@dev.local`, ouvrir l'accueil | Aucun lien « Règles de contrôle de publication ». | | |
| 2 | Se connecter en `admin@dev.local` sans présenter le second facteur, ouvrir le lien puis `/publication-policies` | Le bandeau du second facteur seul ; ni liste ni message d'erreur de l'écran. | | |
| 3 | Présenter le second facteur, ouvrir l'écran à 1200 px | Tableau groupé en 9 familles (Intégrité … Sources), 14 règles avec libellés français, gravité, état, origine « Règle commune », seuil. Aucun code (`privacy.pii`…) ni nom brut du serveur. « Fichiers sains » et le contrôle des savoirs sacrés portent « Un échec refuse définitivement la demande. ». | | |
| 4 | Lire « Fiches de personnes vivantes » | État « Prévue en phase 2 », aucun bouton « Modifier ». Seules 4 règles ont « Modifier » : Données personnelles, Signatures manuscrites, Lisibilité, Sources. | | |
| 5 | « Modifier » sur Données personnelles | Formulaire sous la ligne, focus dans le champ du seuil (en %), mention « Cette règle est bloquante : elle reste toujours active. », pas de case « Règle active ». Les autres « Modifier » sont inactifs. « Enregistrer » inactif tant que rien ne change. | | |
| 6 | Saisir `101`, enregistrer ; puis `95,55` | « Saisissez un nombre de 0 à 100, avec au plus une décimale. » sous le champ, focus sur le champ, aucune requête (onglet Réseau). | | |
| 6b | Saisir `0,6` | Avertissement sous le champ : « Ce seuil est inférieur à 1 %… ». Il ne bloque pas l'enregistrement. Il disparaît en saisissant `95`. | | |
| 7 | Saisir `95`, appuyer sur Entrée | « Règle « Données personnelles » enregistrée (version 1). » dans le formulaire, qui reste ouvert ; focus sur « Fermer » ; seuil « 95 % » et origine « Réglage de l'organisation, version 1 » dans la ligne ; la page ne saute pas. Onglet Réseau : `PUT …/publication-policies/privacy.pii`, corps `{"parameters":{"high_confidence":0.95},"is_active":true}`, en-tête `Idempotency-Key`. « Fermer » replie le formulaire et rend le focus à « Modifier ». | | |
| 8 | « Modifier » sur Lisibilité : saisir `60`, décocher « Règle active », enregistrer | État « Désactivée par l'organisation », seuil « 60 % ». Le corps envoyé contient `min_quality_score: 0.6` et `is_active: false`. | | |
| 9 | Rouvrir Lisibilité, recocher « Règle active », enregistrer | État « Active », version 2, seuil 60 % conservé. | | |
| 10 | Rouvrir Lisibilité, vider le champ, enregistrer | Seuil « Valeur par défaut ». | | |
| 11 | Ouvrir l'écran dans deux onglets ; dans le second, régler Données personnelles à 90 ; dans le premier, régler à 80 | L'enregistrement réussit (pas d'`If-Match`, ADR 0065) ; l'écran affiche la version suivante. Seule une écriture strictement simultanée donne « Cette règle a été modifiée en même temps… », la saisie étant conservée (couvert par Vitest). | | |
| 12 | Couper le réseau (DevTools hors ligne) | Note « Vous êtes hors connexion… » ; la liste reste lisible ; « Modifier » et « Enregistrer » inactifs. Rétablir le réseau : aucune requête partie seule. | | |
| 13 | Écran à 375 px puis à 1200 px, thème sombre | Cartes (famille, puis règle) en dessous de 640 px, tableau au-dessus, mêmes informations. Aucun débordement horizontal, cibles d'au moins 44 px, aucune erreur console. | | |
| 14 | Clavier seul | Ordre logique ; « Modifier » porte `aria-expanded` ; « Annuler » rend le focus au bouton ; lecteur d'écran : le statut « enregistrée » est annoncé. | | |

## Remise en état

`make reset-dev` (jamais en dehors du développement) : les versions de règle de l'organisation ne se suppriment pas (ajout seul).

## Historique

| Date | Version | Résultat | Observations |
|---|---|---|---|
| 23/12/2026 | task/E10.5c-publication-policies | non jouée | Écrite avec la tâche ; démos en pause. Parcours couverts par les tests Vitest de `tests/policies/`. |
