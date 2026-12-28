# RCT-E12-15 — Suspendre et reprendre une publication à l'écran

| | |
|---|---|
| Tâche | E12.5c |
| Version minimale | `task/E12.5c-suspend-publication` |
| Durée | ~1 h |
| Règles vérifiées | R17, H-23, API-17, INV-1, INV-5, INV-9, §10.1 (hors connexion), ADR 0083, ADR 0084, ADR 0085 |

## Objectif

Vérifier que la section « Sur le portail » propose « Suspendre la publication » et « Reprendre la
publication » à la seule administration de l'organisation, que les dialogues disent les
conséquences, que la suspension retire la publication du portail et de la recherche publique sans
que le public sache pourquoi, que la reprise la remet, et que les refus sont dits clairement.

## Ce que cette version ne couvre pas

- La modification des options. À partir d'E12.5d, « Modifier les options » apparaît aux personnes qui
  peuvent autoriser la publication : ne pas noter KO sa présence (voir
  [RCT-E12-17](RCT-E12-17-modifier-les-options-a-l-ecran.md)).
- La demande de second facteur **au moment de l'action** ne se provoque pas à la main (voir
  [RCT-E12-14](RCT-E12-14-retirer-une-publication-a-l-ecran.md), « Ce que cette version ne couvre
  pas »).
- Les détails côté serveur (bucket public, OAI-PMH, historique, journal, pages archivées pendant la
  suspension, `404`, `409`) sont vérifiés par
  [RCT-E12-02](RCT-E12-02-suspendre-et-reprendre-une-publication.md).
- L'archiviste sur un fonds institutionnel n'est pas rejoué ici.

## Prérequis

Ceux de [RCT-E12-14](RCT-E12-14-retirer-une-publication-a-l-ecran.md) : mêmes versions des
services, mêmes comptes et mêmes rôles (voir aussi
[RCT-E12-11](RCT-E12-11-voir-une-publication.md)), `guest@dev.local` avec « Visiteur » et
« Auteur » comme simple lecteur. Workers `default` et `publisher` actifs, second facteur enrôlé pour
`admin@dev.local` et `archivist@dev.local`, une fenêtre (ou un profil) par personne.

## Données

Mot de passe, adresses de l'application et du portail : ceux de RCT-E12-14. Tout est fictif.

Avec `author@dev.local`, préparer trois documents hors fonds institutionnel, chacun avec une page
archivée puis publié en entier, comme dans RCT-E12-11. Attendre « Publiée » et noter l'adresse de
chaque document et de chaque page du portail.

| Document | Mot à écrire dans le texte | Sert à |
|---|---|---|
| A « Carnets du marché de Mbessi (fictif) » | `tamarinier` | suspension, reprise, seconde suspension |
| B « Chants du fleuve (fictif) » | `pirogue` | retrait d'une publication suspendue |
| C « Métiers du village (fictif) » | `enclume` | deux fenêtres (`409`) |

- Motif 1 : « Vérification demandée par la famille d'un témoin fictif cité page 1. »
- Motif 2 : « Nouvelle vérification fictive demandée par un second témoin. »
- Motif de retrait : « Un témoin fictif a demandé le retrait de ses propos. »

## Étapes

Recharger une page (F5) ferme la session de l'application : cliquer « Se connecter », on revient au
même écran. Après une suspension ou une reprise, le portail peut mettre un moment à suivre.

### Qui voit quels boutons (document A, « Publiée »)

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 1 | `admin@dev.local` : ouvrir A par son adresse, « Voir la publication » | Section « Sur le portail », « Publiée » : « Voir sur le portail », « Suspendre la publication » et « Retirer la publication ». Pas de « Reprendre la publication ». F12 → Réseau → détail de la publication : `"suspend": true`, `"resume": false`. | | |
| 2 | Auteur : même écran | « Retirer la publication », **sans** « Suspendre la publication ». | | |
| 3 | `archivist@dev.local` : même écran | « Retirer la publication », sans « Suspendre la publication ». | | |
| 4 | `guest@dev.local` : même écran | Section lisible, ni « Suspendre », ni « Reprendre », ni « Retirer ». | | |

### Dialogue de suspension, motif et abandon (administrateur, document A)

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 5 | Cliquer « Suspendre la publication » | Dialogue « Suspendre la publication ? » avec trois conséquences : « La copie publique sera supprimée du portail. Cela peut prendre un peu de temps. » ; « Le public verra une page introuvable, sans mention de la suspension. » ; « Un administrateur pourra reprendre la publication plus tard. » Champ « Motif (obligatoire) », aide : « De 10 à 1 000 caractères. L'auteur du document pourra lire ce motif, jamais le public. N'y recopiez pas le contenu du document. » Boutons « Revenir » et « Suspendre la publication ». | | |
| 6 | Confirmer avec le champ vide, puis avec « trop », puis avec trois lettres entourées de dix espaces | « Le motif doit compter de 10 à 1 000 caractères. » sous le champ, qui prend le focus. Le dialogue reste ouvert. Aucun appel `suspend`. | | |
| 7 | Coller un texte de 1 200 caractères | Le champ s'arrête à 1 000 caractères. | | |
| 8 | Saisir le motif 1, « Revenir ». Rouvrir, puis Échap | Aucun appel `suspend`, état « Publiée », focus sur « Suspendre la publication ». À la réouverture, champ vide et sans erreur. | | |

### Clavier, 375 px, hors connexion (avant de suspendre A)

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 9 | Au **clavier seul** : ouvrir le dialogue, parcourir, revenir | Focus visible et enfermé dans le dialogue ; motif, « Revenir » et « Suspendre la publication » atteints ; à la fermeture, focus sur le bouton d'origine. | | |
| 10 | F12 → mode appareil, **375 px** : écran et dialogue | Tout est lisible, sans défilement horizontal ; les trois actions et le bas du dialogue restent atteignables. | | |
| 11 | F12 → Réseau → *Offline* (sans recharger) | Message hors connexion de la section (comme à l'étape 11 de RCT-E12-14) ; « Suspendre la publication » et « Retirer la publication » grisés et inactifs, clic et Entrée n'ouvrent rien. | | |
| 12 | Rétablir, ouvrir le dialogue, saisir le motif 1, passer *Offline*, confirmer | Confirmation inactive, dans le dialogue : « Vous êtes hors connexion. La publication ne peut pas être suspendue sans réseau. », aucune requête. Au retour du réseau, **rien ne part tout seul**. « Revenir ». | | |

### Erreur réseau, double clic et suspension

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 13 | Bloquer les requêtes `*/suspend` (*Request blocking*), confirmer avec le motif 1 | « L'action n'a pas abouti. Vérifiez votre connexion, puis réessayez : votre saisie est conservée. », avec « Réessayer ». Motif conservé, état « Publiée ». | | |
| 14 | Retirer le blocage, **double-cliquer** sur « Suspendre la publication » dans le dialogue | **Un seul** appel `POST …/suspend`, `202`, pas d'erreur `409`. | | |
| 15 | Regarder l'écran | « Publication suspendue. La copie publique est en cours de suppression : elle peut rester visible un peu de temps. » État « Suspendue » ; « La copie publique est supprimée du portail pendant la suspension. La suppression peut prendre un peu de temps. Ensuite, le public voit une page introuvable, sans mention de la suspension. » (sans « Seul un administrateur peut la reprendre. ») ; « Titre public », « Publiée le », « Suspendue le » (date en français), « Motif » avec le motif 1, les options. Actions : « Reprendre la publication » (bouton principal) et « Retirer la publication ». Plus de « Voir sur le portail » ni de « Suspendre la publication ». Le focus est sur le titre « Sur le portail ». | | |

### Ce que lisent les autres, et le public

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 16 | Auteur : recharger l'écran Publication de A | « Suspendue », le même texte suivi de « Seul un administrateur peut la reprendre. » ; « Suspendue le » et « Motif » (motif 1). Seul « Retirer la publication » : **pas** de « Reprendre la publication ». | | |
| 17 | `archivist@dev.local` : même écran | « Suspendue » et « Suspendue le », **aucune** ligne « Motif » ; « Retirer la publication » seulement. F12 → réponse de `…/history` : pas de `reason`. | | |
| 18 | `guest@dev.local` : même écran | « Suspendue », sans motif et sans aucun bouton d'action. | | |
| 19 | Après une minute, sans connexion : la page du portail notée, puis `tamarinier` sur `/recherche` | Page introuvable, comme pour une adresse inconnue ; la recherche ne trouve rien. **Aucune mention** de suspension, de motif ni de modération (API-17, INV-9). | | |

### Reprise

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 20 | `admin@dev.local` : « Reprendre la publication » | Dialogue « Reprendre la publication ? », **sans** champ de motif, avec : « La même copie publique sera remise sur le portail, avec les options actuelles. Cela peut prendre un peu de temps. » ; « Les contrôles ne sont pas relancés sur les pages déjà publiées. » ; « Si les pages archivées plus tard sont incluses, celles de la période de suspension seront contrôlées avant d'être ajoutées. » Boutons « Revenir » et « Reprendre la publication ». | | |
| 21 | « Revenir », rouvrir, Échap. Puis *Offline* | Aucun appel `resume`, focus sur « Reprendre la publication ». Hors connexion, « Reprendre » et « Retirer » grisés et inactifs. Rétablir : rien ne part. | | |
| 22 | Ouvrir le dialogue, **double-cliquer** sur « Reprendre la publication » | **Un seul** `POST …/resume`, `202`. « Publication reprise. La copie publique est en cours de remise sur le portail : cela peut prendre un peu de temps. » État « Publiée » ; plus de « Suspendue le », de « Motif » ni de texte sur la suspension ; « Voir sur le portail », « Suspendre » et « Retirer » de retour. | | |
| 23 | Après une minute, ouvrir la page du portail et chercher `tamarinier` | La page est de retour, avec le même texte et la même citation. La page archivée du document n'a pas changé (INV-1). | | |

### Seconde suspension, puis retrait d'une publication suspendue

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 24 | `admin@dev.local` : suspendre A de nouveau avec le motif 2 | Le dialogue s'ouvre vide. Après confirmation : « Suspendue », « Motif » montre le **motif 2** et non le motif 1. | | |
| 25 | Auteur : recharger l'écran de A | « Motif » : motif 2. | | |
| 26 | `admin@dev.local` : suspendre B (motif 1) | « Suspendue ». | | |
| 27 | Auteur : écran Publication de B, « Retirer la publication », motif de retrait | « Retirée », « Publication retirée… » et « Motif » avec le motif de retrait, comme dans RCT-E12-14. Plus de « Suspendue le » ni de texte sur la suspension. | | |
| 28 | `admin@dev.local` : recharger l'écran de B | « Retirée » ; ni « Reprendre » ni « Suspendre ». La page du portail reste introuvable, `pirogue` ne donne rien. | | |

### État changé entre-temps (`409`, document C)

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 29 | Deux fenêtres côte à côte sur C : `admin@dev.local` et l'auteur. Chez l'administrateur, ouvrir le dialogue de suspension et saisir le motif 1. Ouvrir une **seconde** fenêtre d'administration sur C et la garder ouverte | Toutes voient « Publiée ». | | |
| 30 | Dans la seconde fenêtre, suspendre C (motif 2). Puis confirmer dans la première | `409 PUBLICATION_INVALID_TRANSITION` ; dialogue fermé ; « Cette publication a changé d'état entre-temps. Votre action n'a pas été faite. Voici son état actuel. », focus sur ce message. État « Suspendue » avec le motif 2. | | |
| 31 | Dans la première fenêtre, ouvrir « Reprendre la publication ». Chez l'auteur, recharger puis retirer C. Confirmer la reprise | `409` ; même message ; état « Retirée » avec le motif de retrait, aucun bouton « Reprendre ». | | |
| 32 | F12 → historique de C | Une seule entrée `SUSPENDED` et une seule `WITHDRAWN`, aucune `RESUMED`. | | |

### Dernières vérifications

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 33 | À **375 px**, revoir l'écran « Suspendue » (auteur et administrateur) et le dialogue de reprise | Lisible, sans défilement horizontal. | | |
| 34 | Au **clavier seul** : ouvrir et fermer le dialogue de reprise sur une publication suspendue (A) | Focus visible, enfermé dans le dialogue, rendu au bouton d'origine. | | |
| 35 | Relire la console de chaque fenêtre | Aucune erreur inattendue (seules la requête bloquée et les `409` peuvent apparaître). | | |

## Remise en état

Rétablir le réseau et retirer le blocage de requêtes. Base de développement seulement :
`make reset-dev` puis `make migrate seed` (efface tout ; refaire ensuite les prérequis).

## Historique

| Date | Version | Testeur | Résultat | Remarques |
|---|---|---|---|---|
| 28/12/2026 | task/E12.5c-suspend-publication | | non jouée | Écrite avec la tâche (démos en pause). |
