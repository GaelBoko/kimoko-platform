# RCT-E12-17 — Modifier les options d'une publication à l'écran

| | |
|---|---|
| Tâche | E12.5d |
| Version minimale | `task/E12.5d-publication-options` |
| Durée | ~1 h |
| Règles vérifiées | R17, H-03, API-03, INV-1, INV-5, §10.1 (hors connexion), ADR 0085 |

## Objectif

Vérifier que la section « Sur le portail » propose « Modifier les options » à qui peut autoriser la
publication, que le formulaire part des options en cours et n'envoie que ce qui change, que les
refus et les modifications faites ailleurs sont dits clairement, et que le portail suit.

## Ce que cette version ne couvre pas

- Le titre public, la licence et les pages choisies ne se modifient pas ici.
- La réponse perdue après un enregistrement réussi ne se provoque pas à la main (tests
  automatiques).
- La demande de second facteur **au moment de l'action** non plus (voir
  [RCT-E12-14](RCT-E12-14-retirer-une-publication-a-l-ecran.md), « Ce que cette version ne couvre
  pas »).
- Les détails côté serveur (`428`, `412`, `404`, `409`, historique, journal, rattrapage des pages)
  sont vérifiés par [RCT-E12-04](RCT-E12-04-modifier-une-publication.md).

## Prérequis

Ceux de [RCT-E12-14](RCT-E12-14-retirer-une-publication-a-l-ecran.md) : mêmes versions des
services, mêmes comptes et mêmes rôles (voir aussi
[RCT-E12-11](RCT-E12-11-voir-une-publication.md)), `guest@dev.local` avec « Visiteur » et
« Auteur » comme simple lecteur. Workers `default` et `publisher` actifs, second facteur enrôlé pour
`admin@dev.local` et `archivist@dev.local`, une fenêtre (ou un profil) par personne.

## Données

Mot de passe, adresses de l'application et du portail : ceux de RCT-E12-14. Tout est fictif.

Avec `author@dev.local`, préparer deux documents hors fonds institutionnel, puis les publier comme
dans RCT-E12-11 (licence « CC BY-NC 4.0 », « Consultation seule »). Attendre « Publiée » et noter
les adresses.

| Document | Contenu et publication | Sert à |
|---|---|---|
| A « Carnets du marché de Mbessi (fictif) » | une page archivée, document **entier**, « Inclure aussi les pages archivées plus tard » **décoché**, fin le 31/12/2027 | toutes les étapes |
| B « Chants du fleuve (fictif) » | deux pages archivées, **une seule** page choisie, sans date de fin | sélection |

Après un enregistrement, le portail peut mettre un moment à suivre. Recharger une page de
l'application (F5) ferme la session : cliquer « Se connecter ».

## Étapes

### Qui voit le bouton, et le formulaire (document A)

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 1 | Auteur, puis `admin@dev.local` : écran Publication de A | « Modifier les options » est proposé aux deux. F12 → Réseau → détail de la publication : `"update": true`. | | |
| 2 | `archivist@dev.local`, puis `guest@dev.local` : même écran | Section lisible, **sans** « Modifier les options » ; `"update": false`. | | |
| 3 | Auteur : cliquer « Modifier les options » | Le formulaire remplace les informations et les autres actions de la section. Focus sur « Téléchargement » (« Consultation seule »), « Fin de la publication » au 31/12/2027, case « Inclure aussi les pages archivées plus tard » décochée avec « Chaque nouvelle page est contrôlée avant d'être publiée. Les pages déjà publiées le restent si vous désactivez cette option. » Note « Le titre public, la licence et les pages choisies ne se modifient pas ici. Pour les changer, retirez cette publication, puis préparez une nouvelle demande. » Boutons « Enregistrer les options » et « Annuler ». | | |
| 4 | Choisir « Téléchargement autorisé », « Annuler ». Rouvrir, puis « Enregistrer les options » sans rien changer | Aucun `PATCH`. Le formulaire se ferme, focus sur « Modifier les options » ; à la réouverture, « Consultation seule ». | | |

### Enregistrer (auteur, document A)

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 5 | Ouvrir, choisir « Téléchargement autorisé » seul, **double-cliquer** sur « Enregistrer les options » | **Un seul** `PATCH`, `200`, avec `If-Match`, sans `Idempotency-Key` ; corps : `download_terms` seul. « Options enregistrées. Le portail sera mis à jour dans un moment. » Focus sur « Sur le portail » ; « Téléchargement autorisé » ; fin inchangée. | | |
| 6 | Après un moment : page de A sur le portail | Sous les droits : « Téléchargement autorisé ». Mêmes pages, mêmes textes. | | |
| 7 | Ouvrir, mettre la **date du jour** comme fin, enregistrer | Sous le champ, qui prend le focus : « La date de fin doit être dans le futur. » La saisie est conservée. Corriger en 30/06/2027 : le message disparaît ; enregistrer : « 30 juin 2027 » dans la section. | | |
| 8 | Après un moment : page de A sur le portail | « jusqu’au … » avec la nouvelle fin. Noter le jour affiché : le portail l'écrit en UTC, et la publication finit à 00 h, heure du poste, le jour choisi ; à l'est de Greenwich il affiche donc le 29 juin. | | |
| 9 | Ouvrir, vider la date (Suppr sur le jour, le mois et l'année), enregistrer | Corps : `"expires_at": null`. Plus de ligne « Fin de la publication » dans la section, ni de « jusqu’au » sur le portail après un moment. | | |
| 10 | Ouvrir, cocher « Inclure aussi les pages archivées plus tard », enregistrer. Puis archiver une deuxième page dans A | « Pages archivées plus tard » : « Incluses, après contrôle ». Après les contrôles, la page 2 apparaît sur le portail ; la page 1 n'a pas changé (INV-1). | | |

### Sélection et publication suspendue

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 11 | Auteur : écran Publication de B, « Modifier les options » | **Pas** de case « Inclure aussi les pages archivées plus tard ». Changer le téléchargement et enregistrer : le corps ne contient pas `include_future_pages`. | | |
| 12 | `admin@dev.local` : suspendre B ([RCT-E12-15](RCT-E12-15-suspendre-et-reprendre-a-l-ecran.md)). Auteur : recharger, modifier le téléchargement, enregistrer | « Modifier les options » reste proposé. « Options enregistrées. Elles s'appliqueront sur le portail à la reprise de la publication. » Portail toujours introuvable. | | |
| 13 | `admin@dev.local` : « Reprendre la publication » | Après un moment, la page revient sur le portail avec les **nouvelles** options. | | |

### Clavier, 375 px, hors connexion, erreur réseau (auteur, document A)

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 14 | Au **clavier seul** : ouvrir, parcourir, cocher ou décocher, « Annuler » | Focus visible ; liste, date, case et les deux boutons atteints ; à la fermeture, focus sur « Modifier les options ». | | |
| 15 | F12 → mode appareil, **375 px** : section et formulaire, avec le message de date refusée | Tout est lisible, sans défilement horizontal ; les boutons restent atteignables. | | |
| 16 | F12 → Réseau → *Offline* (sans recharger) | Message hors connexion de la section ; « Modifier les options » visible, grisé, inactif (clic et Entrée n'ouvrent rien). | | |
| 17 | Rétablir, ouvrir, changer une option, passer *Offline*, enregistrer | « Vous êtes hors connexion. Les options ne peuvent pas être enregistrées sans réseau. », aucune requête. Au retour du réseau, **rien ne part tout seul**, le choix est conservé. « Annuler ». | | |
| 18 | Ouvrir, changer une option, bloquer `*/api/v1/publications/*` (*Request blocking*), enregistrer | « L'action n'a pas abouti. Vérifiez votre connexion, puis réessayez : votre saisie est conservée. », avec « Réessayer ». Choix conservé. | | |
| 19 | Retirer le blocage, « Réessayer » | `200`, message de succès, focus sur « Sur le portail », nouvelle valeur affichée. | | |

### Deux fenêtres (auteur et `admin@dev.local`, document A)

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 20 | Auteur : ouvrir le formulaire et changer le téléchargement. Administrateur : changer la date de fin et enregistrer. Auteur : enregistrer | `PATCH` `412`. « Cette publication a été modifiée ailleurs depuis que vous l'avez ouverte. Vos choix n'ont pas été enregistrés. Rechargez-la, puis refaites vos choix. », focus sur ce message, avec « Recharger la publication ». La date de l'administrateur n'est pas écrasée. | | |
| 21 | « Recharger la publication » | Le formulaire montre les valeurs en cours (date de l'administrateur, ancien téléchargement), message disparu, focus sur « Téléchargement ». Refaire le choix et enregistrer : `200`, le corps ne contient que `download_terms`. | | |
| 22 | Auteur : rouvrir et changer une option. Administrateur : retirer la publication. Auteur : enregistrer, puis « Recharger la publication » si le bouton est proposé | Le formulaire disparaît (parfois dès le retour sur la fenêtre) ; « Cette publication a changé d'état entre-temps. Votre action n'a pas été faite. Voici son état actuel. », focus sur ce message. « Retirée », sans « Modifier les options ». | | |
| 23 | Relire la console de chaque fenêtre | Aucune erreur inattendue (seules la requête bloquée, le `422` et le `412` peuvent apparaître). | | |

## Remise en état

Rétablir le réseau et retirer le blocage de requêtes. Base de développement seulement :
`make reset-dev` puis `make migrate seed` (efface tout ; refaire ensuite les prérequis).

## Historique

| Date | Version | Testeur | Résultat | Remarques |
|---|---|---|---|---|
| 28/12/2026 | task/E12.5d-publication-options | | non jouée | Écrite avec la tâche (démos en pause). |
