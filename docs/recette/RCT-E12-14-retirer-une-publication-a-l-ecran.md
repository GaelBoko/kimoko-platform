# RCT-E12-14 — Retirer une publication à l'écran

| | |
|---|---|
| Tâche | E12.5b |
| Version minimale | `task/E12.5b-withdraw-publication` |
| Durée | ~1 h |
| Règles vérifiées | R17, H-23, API-17, INV-1, INV-5, INV-9, §10.1 (hors connexion), ADR 0083, ADR 0085 |

## Objectif

Vérifier que la section « Sur le portail » de l'écran Publication propose « Retirer la
publication » seulement aux personnes à qui l'API le permet (`can.withdraw`), que le dialogue dit
les conséquences et exige un motif, que le retrait fait disparaître la publication du portail et de
la recherche publique sans toucher la page archivée, et que les refus sont dits clairement.

## Ce que cette version ne couvre pas

- Aucun bouton pour suspendre, reprendre ou modifier une publication (E12.5c et E12.5d). La
  suspension se fait ici par l'API. À partir d'E12.5c, l'administrateur voit « Suspendre la
  publication » et « Reprendre la publication » ([RCT-E12-15](RCT-E12-15-suspendre-et-reprendre-a-l-ecran.md)) :
  ne pas les noter KO. À partir d'E12.5d, « Modifier les options » apparaît aussi : ne pas noter KO sa
  présence (voir [RCT-E12-17](RCT-E12-17-modifier-les-options-a-l-ecran.md)).
- La demande de second facteur **au moment du retrait** ne se provoque pas à la main : un
  administrateur ou un archiviste sans second facteur reçoit ce refus dès la lecture, et l'écran ne
  lui montre alors aucun bouton (étape 29). Le refus à l'envoi relève des tests automatiques.
- Les détails côté serveur (bucket public, OAI-PMH, historique, journal, `404`, `409`) sont vérifiés
  par [RCT-E12-01](RCT-E12-01-retirer-une-publication.md).

## Prérequis

Ceux de [RCT-E12-11](RCT-E12-11-voir-une-publication.md) : [RCT-00](RCT-00-preparer-le-poste.md)
et [RCT-E1-02](RCT-E1-02-amorcer-installation.md) jouées, `make dev` et `make migrate` sur cette
version, workers `default` et `publisher` actifs (`docker ps --filter name=kimoko-worker`), second
facteur enrôlé pour `admin@dev.local` et `archivist@dev.local`, Chrome ou Edge, Git Bash, une
fenêtre (ou un profil) par personne.

`make seed` ne crée aucun de ces comptes ni aucun document. Les rôles sont ceux de RCT-E12-11, avec
une différence : `guest@dev.local` reçoit ici aussi « Auteur » (avec `admin@dev.local`, « Gérer les
membres »). Cette personne sert de simple lecteur : elle lit les documents des autres sans pouvoir
retirer leurs publications.

## Données

Mot de passe des comptes : `kimoko-dev-password`. Application : `https://app.kimoko.localhost/`.
Portail : `https://portail.kimoko.localhost/` (recherche : `/recherche`). Tout est fictif.

Avec `author@dev.local`, préparer quatre documents hors fonds institutionnel, chacun avec une page
archivée puis publié en entier, comme dans RCT-E12-11 (licence « CC BY-NC 4.0 », « Consultation
seule »). Attendre « Publiée » et noter l'adresse de chaque document et de chaque page du portail.

| Document | Mot à écrire dans le texte | Sert à |
|---|---|---|
| A « Carnets du marché de Mbessi (fictif) » | `tamarinier` | retrait par l'auteur |
| B « Chants du fleuve (fictif) » | `pirogue` | retrait par l'archiviste |
| C « Récits de la veillée (fictif) » | `lanterne` | publication suspendue, retrait par l'administrateur |
| D « Métiers du village (fictif) » | `enclume` | retrait depuis deux fenêtres (`409`) |

Motif valide : « Un témoin fictif a demandé le retrait de ses propos. »

Pour les appels à l'API (suspension de C), préparer `API`, `T`, `ORG`, `H` et `PUB` comme dans
RCT-E12-11, « Préparer les appels à l'API ».

## Étapes

Recharger une page (F5) ferme la session de l'application : cliquer « Se connecter », on revient au
même écran.

### Qui voit le bouton

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 1 | Auteur : document A, « Voir la publication » | Section « Sur le portail », état « Publiée », « Voir sur le portail » et « Retirer la publication ». | | |
| 2 | `archivist@dev.local`, puis `admin@dev.local` : ouvrir A par son adresse, « Voir la publication » | « Retirer la publication » est proposé aux deux. | | |
| 3 | `guest@dev.local` (« Visiteur » et « Auteur », pas auteur de A) : même parcours | La section est lisible, **sans** « Retirer la publication ». F12 → Réseau → réponse du détail de la publication : `"withdraw": false`. | | |

### Dialogue, motif et abandon (auteur, document A)

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 4 | Cliquer « Retirer la publication » | Dialogue « Retirer la publication ? » avec quatre conséquences : « La copie publique sera supprimée du portail et de la recherche publique. Cela peut prendre un peu de temps. » ; « Le retrait est définitif. Pour publier de nouveau, il faudra une nouvelle demande. » ; « Les pages archivées ne changent pas. » ; « Un contenu déjà consulté ou copié ne peut pas être repris. » Champ « Motif (obligatoire) », aide : « De 10 à 1 000 caractères. Lu seulement par les personnes qui peuvent autoriser cette publication. N'y recopiez pas le contenu du document. » Boutons « Revenir » et « Retirer la publication ». | | |
| 5 | Confirmer avec le champ vide, puis avec « Erreur », puis avec trois lettres entourées de dix espaces | « Le motif doit compter de 10 à 1 000 caractères. » sous le champ, qui prend le focus. Le dialogue reste ouvert. F12 → Réseau : **aucun** appel `withdraw`. | | |
| 6 | Coller un texte de 1 200 caractères | Le champ s'arrête à 1 000 caractères. | | |
| 7 | Saisir le motif valide, puis « Revenir » | Dialogue fermé, focus sur « Retirer la publication », état « Publiée », aucun appel `withdraw`. | | |
| 8 | Rouvrir le dialogue, puis Échap | À l'ouverture, le champ est vide, sans message d'erreur. Échap ferme le dialogue ; même focus qu'à l'étape 7. | | |

### Clavier, petit écran, hors connexion (document A, avant de le retirer)

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 9 | Au **clavier seul** (Tab, Maj+Tab, Entrée) : ouvrir le dialogue, parcourir, revenir | Focus visible et enfermé dans le dialogue ; motif, « Revenir » et « Retirer la publication » atteints ; à la fermeture, focus sur le bouton d'origine. | | |
| 10 | F12 → mode appareil, **375 px** : écran, dialogue, message de motif refusé | Tout est lisible, sans défilement horizontal ; le bas du dialogue reste atteignable. | | |
| 11 | Fermer le dialogue. F12 → Réseau → *Offline* (sans recharger) | « Vous êtes hors connexion. Vous relisez la dernière version chargée de cette publication. » ; « Retirer la publication » reste visible mais grisé et inactif : clic et Entrée n'ouvrent rien. | | |
| 12 | Rétablir, ouvrir le dialogue, saisir le motif valide, passer *Offline*, confirmer | Confirmation inactive, « Vous êtes hors connexion. La publication ne peut pas être retirée sans réseau. » dans le dialogue, aucune requête. Au retour du réseau, **rien ne part tout seul**. Puis « Revenir ». | | |

### Erreur réseau et double clic, retrait par l'auteur

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 13 | F12 → Réseau → bloquer les requêtes `*/withdraw` (*Request blocking*). Confirmer avec le motif valide | « L'action n'a pas abouti. Vérifiez votre connexion, puis réessayez : votre saisie est conservée. », avec un bouton « Réessayer ». Motif toujours là, état « Publiée ». | | |
| 14 | Retirer le blocage. **Double-cliquer** sur « Retirer la publication » dans le dialogue | **Un seul** appel `POST …/withdraw`, `202`. Pas de message d'erreur `409`. | | |
| 15 | Regarder l'écran | « Publication retirée. La copie publique est en cours de suppression : elle peut rester visible un peu de temps. » État « Retirée » ; « Titre public », « Publiée le », « Retirée le » (date du jour en français), « Motif » avec le texte saisi ; « Les pages archivées n'ont pas changé. Pour publier de nouveau, préparez une nouvelle demande. » ; « Préparer une publication » disponible. Plus de « Voir sur le portail » ni de « Retirer la publication ». Le focus est sur « Sur le portail » et l'adresse contient `?request=`. | | |
| 16 | Après une minute : ouvrir la page du portail notée, puis chercher `tamarinier` sur `/recherche` | Page introuvable, sans motif ni mention du retrait ; la recherche ne trouve rien. | | |
| 17 | Revenir au document A et ouvrir sa page archivée | La page est toujours archivée, avec le même numéro, le même texte, la même empreinte et la même date (INV-1). | | |
| 18 | Depuis l'écran Publication, « Préparer une publication » et autoriser une nouvelle demande ([RCT-E10-05](RCT-E10-05-preparer-et-autoriser-une-publication-a-l-ecran.md)) | La nouvelle demande est acceptée ; après les contrôles, « Sur le portail » montre de nouveau « Publiée », avec « Retirer la publication » et sans l'ancien motif. Dès « Préparer une publication », « Publication retirée… » a disparu et le focus est sur le titre de l'écran. | | |

### Archiviste, puis administrateur sur une publication suspendue

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 19 | `archivist@dev.local` : écran Publication de B, retirer avec le motif valide | `202` ; message de succès, « Retirée » et « Retirée le ». **Aucune** ligne « Motif » (hors fonds institutionnel, l'archiviste ne relit pas son motif) et pas de « Préparer une publication ». | | |
| 20 | Auteur : écran Publication de B | « Retirée », « Motif » avec le texte de l'archiviste, « Préparer une publication ». Après une minute, `pirogue` introuvable sur le portail. | | |
| 21 | Suspendre C par l'API (jeton de `admin@dev.local`, `Idempotency-Key: rct-e12-14-suspendre`). Auteur : recharger l'écran Publication de C | État « Suspendue » ; « Retirer la publication » reste proposé à l'auteur. Ouvrir le dialogue puis « Revenir », sans retirer. | | |
| 22 | `admin@dev.local` : écran Publication de C, retirer avec le motif valide | « Retirée », message de succès, « Motif » visible. Plus de « Suspendue le » ni de texte sur la suspension. La page du portail reste introuvable et `lanterne` ne donne rien. | | |

### État changé entre-temps (`409`)

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 23 | Auteur et `admin@dev.local`, **deux fenêtres côte à côte** sur l'écran Publication de D. Chez l'auteur, ouvrir le dialogue et saisir un motif | Les deux voient « Publiée ». | | |
| 24 | Chez l'administrateur, retirer D avec « Demande de la communauté fictive, reçue par courrier. » Ne pas recharger chez l'auteur | « Retirée » chez l'administrateur. | | |
| 25 | Chez l'auteur, confirmer | `409 PUBLICATION_INVALID_TRANSITION` ; dialogue fermé ; « Cette publication a changé d'état entre-temps. Votre action n'a pas été faite. », suivi de « Voici son état actuel. » une fois l'état relu ; avant, ni état ni bouton. Focus sur ce message. L'écran montre « Retirée » avec le motif de l'**administrateur**, et « Préparer une publication ». | | |
| 26 | F12 → Réseau → historique de la publication D | Une seule entrée `WITHDRAWN`. | | |

Variante facultative de l'étape 25 : avant de confirmer, bloquer dans F12 les requêtes `*/publications?*` (la liste). Le
message se termine par « Son état actuel n'a pas pu être relu. », avec « Réessayer » et sans aucun
état. Retirer le blocage, puis « Réessayer » : l'état « Retirée » s'affiche.

### Dernières vérifications

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 27 | À **375 px**, revoir l'écran « Retirée » avec un motif long | Lisible, sans défilement horizontal. | | |
| 28 | Relire la console de chaque fenêtre | Aucune erreur inattendue (seules la requête bloquée et la `409` peuvent apparaître). | | |
| 29 | Facultatif, avec un administrateur ou un archiviste **sans** second facteur sur sa session (première connexion juste après l'enrôlement) : écran Publication d'une publication | Bandeau « Cette action demande un second facteur d'authentification (clé de sécurité ou code à usage unique). » avec « Se reconnecter avec un second facteur » ; ni section « Sur le portail », ni bouton de retrait. Après reconnexion, les deux apparaissent. | | |

## Remise en état

Rétablir le réseau et retirer le blocage de requêtes. Base de développement seulement :
`make reset-dev` puis `make migrate seed` (efface tout ; refaire ensuite les prérequis). Un retrait
est définitif : pour rejouer, publier de nouveau.

## Historique

| Date | Version | Testeur | Résultat | Remarques |
|---|---|---|---|---|
| 28/12/2026 | task/E12.5b-withdraw-publication | | non jouée | Écrite avec la tâche (démos en pause). |
