# RCT-E12-11 — Voir une publication à l'écran

| | |
|---|---|
| Tâche | E12.5a |
| Version minimale | `task/E12.5-publication-view` |
| Durée | ~45 min |
| Règles vérifiées | R17, H-21, INV-4, INV-5, INV-9, §10.1 (hors connexion), ADR 0085 |

## Objectif

Vérifier que l'écran Publication montre, en tête, la section « Sur le portail » (état, titre public,
dates, pages publiées, options, motif, lien vers le portail) à toute personne qui lit le document,
et que le motif d'un retrait ou d'une suspension n'est montré qu'à qui peut autoriser la
publication.

## Ce que cette version ne couvre pas

Aucun bouton pour retirer, suspendre, reprendre ou modifier une publication (E12.5b à E12.5d). La
suspension, la reprise et le retrait se font ici par l'API.

À partir d'E12.5d, « Modifier les options » apparaît aux personnes qui peuvent autoriser la
publication : ne pas noter KO sa présence, y compris à l'étape 2 (voir
[RCT-E12-17](RCT-E12-17-modifier-les-options-a-l-ecran.md)).

Le retrait à l'écran (E12.5b) est vérifié par
[RCT-E12-14](RCT-E12-14-retirer-une-publication-a-l-ecran.md). À partir de cette version,
« Retirer la publication » apparaît aux personnes qui peuvent retirer : ne pas noter KO son
apparition aux étapes 2, 6, 7 et 11.

La suspension et la reprise à l'écran (E12.5c) sont vérifiées par
[RCT-E12-15](RCT-E12-15-suspendre-et-reprendre-a-l-ecran.md). À partir de cette version,
l'administrateur voit aussi « Suspendre la publication » (étape 7) et « Reprendre la publication »
(étape 11) : ne pas les noter KO.

## Prérequis

- [RCT-00](RCT-00-preparer-le-poste.md) et [RCT-E1-02](RCT-E1-02-amorcer-installation.md) jouées ;
  `make dev` et `make migrate` sur cette version ; les workers `default` et `publisher` tournent
  (`docker ps --filter name=kimoko-worker`).
- `make seed` ne crée aucun de ces comptes ni aucun document (il crée seulement l'organisation
  canari). Les comptes `@dev.local` viennent de la stack de développement ; il faut leur donner leurs
  rôles :
  1. se connecter une fois avec `author@dev.local`, `archivist@dev.local` et `guest@dev.local`
     (chaque première connexion crée un membre « Visiteur » de l'organisation `plateforme`) ;
  2. avec `admin@dev.local`, « Gérer les membres » : ajouter « Auteur » à `author@dev.local` et
     « Archiviste référent » à `archivist@dev.local`, puis « Enregistrer les rôles ».
     `guest@dev.local` reste « Visiteur » seulement.
- Second facteur enrôlé pour `admin@dev.local` et `archivist@dev.local`
  ([RCT-E1-01](RCT-E1-01-connexion-et-second-facteur.md)).
- Chrome ou Edge ; Git Bash. Une fenêtre (ou un profil) par personne évite de se déconnecter à
  chaque étape.

## Données

Mot de passe des comptes : `kimoko-dev-password`. Application : `https://app.kimoko.localhost/`.
Portail : `https://portail.kimoko.localhost/`.

À préparer avec `author@dev.local` (documents hors fonds institutionnel) :

- **Document A** « Carnets du marché de Mbessi (fictif) » : deux pages archivées
  ([RCT-E5-04](RCT-E5-04-archiver-depuis-l-editeur.md)), la page 2 avec deux blocs de texte. Le
  publier ([RCT-E10-05](RCT-E10-05-preparer-et-autoriser-une-publication-a-l-ecran.md)) :
  garder « Tout le document » (pas « Une sélection ») avec les pages futures cochées, décocher
  un bloc de la page 2, titre public « Carnets du marché de Mbessi, 1958 à 1962 », licence
  « CC BY-NC 4.0 », « Consultation seule », fin au 31/12/2027. Attendre « Publiée ».
- **Document B** « Notes de la veillée (fictif) » : une page archivée, jamais publié.
- **Document C** « Chants du fleuve (fictif) » : une page archivée, publié par « Une sélection » de
  cette seule page. Attendre « Publiée ».

Noter l'adresse de chaque document (`…/documents/<identifiant>`) : les autres personnes l'ouvrent
directement.

Motif de suspension : « Vérification demandée par la famille d'un témoin cité page 2. » Motif de
retrait : « Un témoin fictif a demandé le retrait de ses propos. »

### Préparer les appels à l'API

Dans la fenêtre de la personne qui agit : F12 → **Réseau**, cliquer un appel `/api/v1/…`, copier les
en-têtes de requête `Authorization` (sans le mot `Bearer`) et `X-Organization-Id`. Le jeton dure
quelques minutes : sur un `401`, le recopier.

```bash
API=https://app.kimoko.localhost/api/v1
DOC='<identifiant du document A>'
T='<jeton>'
ORG='<X-Organization-Id>'
H=(-H "Authorization: Bearer $T" -H "X-Organization-Id: $ORG")

curl -sk "${H[@]}" "$API/publications?document_id=$DOC"   # relever « id »
PUB='<identifiant de la publication>'

# Suspendre (jeton de admin@dev.local)
curl -sk -i -X POST "$API/publications/$PUB/suspend" "${H[@]}" \
  -H "Content-Type: application/json" -H "Idempotency-Key: rct-e12-11-suspendre" \
  -d "{\"reason\": \"Vérification demandée par la famille d'un témoin cité page 2.\"}"

# Reprendre (jeton de admin@dev.local)
curl -sk -i -X POST "$API/publications/$PUB/resume" "${H[@]}" \
  -H "Idempotency-Key: rct-e12-11-reprendre"

# Retirer (jeton de archivist@dev.local)
curl -sk -i -X POST "$API/publications/$PUB/withdraw" "${H[@]}" \
  -H "Content-Type: application/json" -H "Idempotency-Key: rct-e12-11-retirer" \
  -d '{"reason": "Un témoin fictif a demandé le retrait de ses propos."}'
```

Si `curl` refuse les accents du motif (`422` ou texte abîmé sous Git Bash), écrire le corps JSON en
UTF-8 dans un fichier et le passer avec `--data-binary @fichier`. Pour rejouer un appel avec un autre
corps ou une autre publication, changer la valeur de `Idempotency-Key`.

## Étapes

Recharger une page (F5) ferme la session de l'application : cliquer « Se connecter », on revient au
même écran.

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 1 | Auteur : ouvrir le document A | Lien « Voir la publication ». | | |
| 2 | Cliquer « Voir la publication » | En tête de l'écran Publication, section « Sur le portail », état « Publiée » : « Titre public », « Publiée le » (date en français), « Pages publiées » (« 2 pages : 1 et 2. Page 2 : en partie. »), « Licence » (« CC BY-NC 4.0 : réutilisation non commerciale en citant l'auteur »), « Téléchargement » (Consultation seule), « Fin de la publication » (31 décembre 2027), « Pages archivées plus tard » (Incluses, après contrôle). **Aucun** bouton « Modifier les options », « Suspendre la publication » ou « Retirer la publication » (boutons des versions suivantes : voir « Ce que cette version ne couvre pas »). | | |
| 3 | Cliquer « Voir sur le portail » | Nouvel onglet sur la publication du portail, titre public identique ; l'application reste ouverte dans son onglet. | | |
| 4 | Auteur : document C, « Voir la publication » | Une seule page publiée ; la ligne « Pages archivées plus tard » est **absente** (publication d'une sélection). | | |
| 5 | Auteur : document B, puis son écran Publication | Pas de lien « Voir la publication » ; pas de section « Sur le portail » ; la préparation d'une publication reste proposée comme avant. | | |
| 6 | `archivist@dev.local` (membre qui lit, hors auteur) : ouvrir le document A par son adresse, puis « Voir la publication » | Même section « Sur le portail » qu'à l'étape 2. Écran sans erreur : ni formulaire de préparation enregistrable, ni bouton d'action. | | |
| 7 | `admin@dev.local` : même parcours | Même section, sans bouton d'action dans cette version. En dessous, la demande en lecture seule (« Ce qui sera publié », « Présentation sur le portail »). | | |
| 8 | `guest@dev.local` (« Visiteur » seulement) : ouvrir l'adresse du document A, puis la même adresse suivie de `/publication` | Document : « Introuvable, ou vous n'y avez pas accès. » Publication : « Cette demande est introuvable. Elle n'existe pas, ou vous n'y avez pas accès. » Ni titre, ni état, ni rien de la publication (INV-5, INV-9). | | |
| 9 | Suspendre la publication A par l'API (jeton de `admin@dev.local`) | `202`, `"state": "suspended"`. | | |
| 10 | Auteur : recharger l'écran Publication de A | État « Suspendue » ; « La copie publique est supprimée du portail pendant la suspension. La suppression peut prendre un peu de temps. Ensuite, le public voit une page introuvable, sans mention de la suspension. Seul un administrateur peut la reprendre. » ; « Suspendue le » ; « Motif » avec le texte saisi ; titre, « Publiée le » et options toujours là. Pas de « Voir sur le portail ». | | |
| 11 | `admin@dev.local` : même écran | « Suspendue », « Suspendue le » et « Motif » visibles ; la phrase « Seul un administrateur peut la reprendre. » n'apparaît pas ; aucun bouton « Reprendre la publication » dans cette version. | | |
| 12 | `archivist@dev.local` : même écran | « Suspendue » et « Suspendue le » visibles, **aucune** ligne « Motif ». F12 → Réseau → réponse de `…/history` : pas de `reason`. | | |
| 13 | Après une minute, ouvrir la publication sur le portail (adresse de l'étape 3) | Page introuvable. | | |
| 14 | Reprendre par l'API (jeton de `admin@dev.local`), puis recharger l'écran de l'auteur | `202` ; état « Publiée », plus de motif ni de date de suspension, « Voir sur le portail » de retour. | | |
| 15 | Retirer la publication A par l'API avec le jeton de `archivist@dev.local` | `202`, `"state": "withdrawn"`. | | |
| 16 | Auteur : revenir au document A, le recharger, puis « Voir la publication » | État « Retirée » ; « Titre public », « Publiée le », « Retirée le », « Motif » avec le texte saisi ; « Les pages archivées n'ont pas changé. Pour publier de nouveau, préparez une nouvelle demande. » ; « Préparer une publication » disponible. Pas de « Voir sur le portail ». | | |
| 17 | `archivist@dev.local` (qui vient de retirer) : même écran | « Retirée » et « Retirée le », **aucune** ligne « Motif » (il ne peut pas relire son propre motif hors fonds institutionnel) ; pas de « Préparer une publication ». | | |
| 18 | `admin@dev.local` : même écran | « Retirée », « Motif » visible. | | |
| 19 | Auteur, en ligne sur l'écran Publication de C : F12 → Réseau → *Offline*, sans recharger. Puis rétablir | Les informations déjà lues restent affichées ; « Vous êtes hors connexion. Vous relisez la dernière version chargée de cette publication. » ; « Voir sur le portail » est grisé et inactif ; aucune requête d'écriture. Au retour du réseau, le bandeau disparaît. | | |
| 20 | F12 → mode appareil, **375 px**. Revoir les écrans des étapes 2 et 16, avec un motif long | Tout est lisible, sans défilement horizontal ; les libellés restent associés à leurs valeurs. | | |
| 21 | Au **clavier seul** (Tab, Maj+Tab, Entrée), depuis le document C : « Voir la publication », puis « Voir sur le portail » | Liens atteints et activés, focus visible, ordre de lecture logique. Aucune erreur dans la console. | | |

## Remise en état

Rétablir le réseau. Base de développement seulement : `make reset-dev` puis `make migrate seed`
(efface tout ; refaire ensuite les prérequis). Un retrait est définitif : pour rejouer, publier de
nouveau le document.

## Historique

| Date | Version | Testeur | Résultat | Remarques |
|---|---|---|---|---|
| 28/12/2026 | task/E12.5-publication-view | | non jouée | Écrite avec la tâche (démos en pause). |
