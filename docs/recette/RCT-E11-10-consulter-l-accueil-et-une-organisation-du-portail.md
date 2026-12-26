# RCT-E11-10 — Consulter l'accueil et une organisation du portail

| | |
|---|---|
| Tâche | E11.6a |
| Version minimale | `main` après fusion d'E11.6a |
| Durée | ~45 min |
| Règles vérifiées | INV-3, INV-9, API-17, DEP-10, ADR 0003, 0074, 0078 |

## Objectif

Vérifier que le portail affiche l'accueil et la page d'une organisation à partir de la seule API publique, avec ses tris, sa pagination et ses messages d'erreur, qu'il reste utilisable au clavier, sur petit écran et en mode sombre, qu'un retrait est visible au rechargement, et que le conteneur ne reçoit rien de la zone privée.

Limites connues de cette tâche : la recherche, dont le champ de l'accueil, est jouée par [RCT-E11-15](RCT-E11-15-rechercher-dans-le-portail.md) ; les écrans de publication et de page (`/p/…`, E11.6b) sont joués par [RCT-E11-13](RCT-E11-13-lire-et-citer-une-page-publiee.md) ; pas de « Signaler » (E12.2) ; pas de mentions légales (texte attendu) ; la présentation d'une organisation n'est pas affichée (aucun format défini pour `public_profile`).

## Prérequis

- `make dev`, `make migrate` et `make seed` ; `public-api`, `worker-publisher` et `portal` tournent.
- Au moins une publication `published` (voir RCT-E11-04), avec une date de document et une description.
- Un document privé non publié dont le titre contient `canarie11f`.
- Certificat de développement installé (RCT-00). Raccourcis : `PORTAL=https://portail.kimoko.localhost` (ajouter `-k` à `curl` si besoin) ; `SQL_PUB='docker exec -u postgres kimoko-database psql -d kimoko_public -c'`. `<org>` et `<slug>` désignent la publication de départ.

## Données

Plus de 20 publications sont nécessaires à la pagination. Plutôt que d'en publier 22, copier la publication de départ **dans la base publique de développement** (les copies n'ont pas de page) :

```bash
$SQL_PUB "INSERT INTO pub.publication SELECT r.* FROM pub.publication p, generate_series(1,22) AS n,
  LATERAL jsonb_populate_record(p, jsonb_build_object('id', gen_random_uuid(), 'slug', 'recette-'||n,
  'title', 'Recette '||lpad(n::text,2,'0'), 'published_at', now() - n * interval '1 day')) AS r
  WHERE p.slug = '<slug>' AND p.is_active"
$SQL_PUB "UPDATE pub.publication SET document_date_start = NULL, document_date_end = NULL, date_precision = NULL WHERE slug = 'recette-1'"
$SQL_PUB "UPDATE pub.publication SET title = repeat('Anticonstitutionnellement', 8) WHERE slug = 'recette-2'"
$SQL_PUB "UPDATE pub.publication SET document_date_start = '1958-03-01', document_date_end = '1962-11-30', date_precision = 'year' WHERE slug = 'recette-3'"
```

La pagination des organisations (plus de 20 organisations publiantes) n'est pas jouée ici.

## Étapes

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 1 | Ouvrir `$PORTAL/` | Menu « Accueil » (page active) et « Recherche » ; signature de Kimoko en titre, champ « Chercher dans les pages publiées », « Publications récentes » (20 au plus, la plus récemment publiée d'abord), liste « Organisations », pied de page « Kimoko, portail public des archives publiées ». | | |
| 2 | Lire les entrées | Marge : jour, mois et année **de publication**. Sous le titre : description, organisation, type, « Document : … » (à sa précision ; `recette-3` : « 1958 – 1962 »), « 1 page publiée » ou « n pages publiées ». | | |
| 3 | Repérer `recette-1` et `recette-2` | « Document sans date » ; le titre très long passe à la ligne, sans barre de défilement horizontale. | | |
| 4 | « Publications plus anciennes », puis « Revenir au début de la liste » | La suite s'affiche (`?cursor=…`), sans doublon ni oubli ; retour à `/`. | | |
| 5 | Cliquer le nom de l'organisation | `/o/<org>` : « Retour à l'accueil », « Organisation », son nom en titre (et dans l'onglet), « Publications ». Aucune présentation affichée. | | |
| 6 | Tris « Publication récente », « Titre », « Date du document » | Ordre récent ; alphabétique ; dates croissantes, sans date en dernier. Le tri actif est souligné. En tri par date, la marge montre l'année du document ou « Sans date ». | | |
| 7 | Sur chaque tri : « Publications suivantes » | Le tri est conservé (`sort` et `cursor` dans l'adresse) ; « Revenir au début de la liste » garde le tri. | | |
| 8 | Désactiver JavaScript, rejouer les étapes 4, 6 et 7 | Même comportement. Réactiver JavaScript ensuite. | | |
| 9 | Ouvrir `$PORTAL/?cursor=abc`, puis `$PORTAL/o/<org>?cursor=abc` | « Cette suite de liste n'est plus valable » ; « Revenir au début de la liste » ramène à la liste. | | |
| 10 | Ouvrir `$PORTAL/o/inconnue` ; puis `curl -sk -o /dev/null -w '%{http_code}\n' $PORTAL/o/inconnue` | « Page introuvable », « Aller à l'accueil » ; code `404`. Sans JavaScript, la page reste vide (limite connue). | | |
| 11 | Cliquer le titre d'une publication | `/p/<org>/<slug>` : la page de la publication s'affiche (détail : RCT-E11-13). Pour une copie `recette-…`, sans page : « Aucune page à afficher. » | | |
| 12 | `docker stop kimoko-public-api`, recharger `/` et `/o/<org>` ; `curl -sk -i $PORTAL/` ; `docker ps --filter name=kimoko-portal` | « Le portail ne répond pas », « Réessayer » ; code `200` avec `<meta name="robots" content="noindex">` ; aucun message technique ; le portail reste `healthy`. | | |
| 13 | `docker start kimoko-public-api`, attendre qu'il soit sain, « Réessayer » | La liste revient. | | |
| 14 | `curl -sk -i $PORTAL/` | `Cache-Control` contient `private, no-cache, no-store`. | | |
| 15 | `$SQL_PUB "UPDATE pub.publication SET is_active = false WHERE slug = 'recette-4'"`, recharger `/` | `Recette 04` a disparu immédiatement (aucun cache). | | |
| 16 | Débit : `for i in $(seq 1 320); do curl -sk -o /dev/null $PORTAL/public/v1/publications; done`, puis recharger `/` dans la même minute | « Trop de demandes » : le portail a transmis l'adresse du visiteur. | | |
| 17 | Dans la même minute : `docker exec kimoko-portal node -e "fetch('http://public-api:8000/public/v1/publications').then(r=>console.log(r.status))"` ; attendre une minute, recharger | `200` : le compteur du conteneur n'est pas celui du visiteur. Puis le portail répond de nouveau. | | |
| 18 | Au clavier seulement, depuis le haut de `/` : Tab, Entrée, puis Tab jusqu'au bas | Premier arrêt : « Aller au contenu », qui saute au contenu ; ensuite tous les liens sont atteignables, dans l'ordre, avec un contour visible. | | |
| 19 | Fenêtre de 375 px de large : `/` et `/o/<org>` | Une colonne (organisations sous les publications), aucun défilement horizontal, liens faciles à toucher. | | |
| 20 | Passer le système en mode sombre, recharger | Fond sombre, textes, liens et contours lisibles. | | |
| 21 | `docker inspect kimoko-portal --format "{{json .Config.Env}}"` puis `--format "{{json .NetworkSettings.Networks}}"` | `KIMOKO_PUBLIC_API_URL` est la seule variable Kimoko ; aucune `PRIVATE_*`, `PUBLIC_DATABASE_*`, `S3_*`, `OPENBAO_*` ; seul le réseau `kimoko_edge`. | | |
| 22 | Santé : `docker ps --filter name=kimoko-portal` ; `curl -sk $PORTAL/api/health` | `(healthy)` ; `{"status":"ok"}`. | | |
| 23 | Canari : `$SQL_PUB "UPDATE pub.organization SET presentation = '{\"note\":\"canarie11g\"}' WHERE slug = '<org>'"` ; puis `curl -sk $PORTAL/ $PORTAL/o/<org> \| grep -c -e canarie11f -e canarie11g` | `0` : ni le document privé ni la présentation du profil public n'apparaissent. | | |
| 24 | `docker logs kimoko-portal 2>&1 \| grep -c -e canarie11 -e cursor` | `0`. | | |

## Remise en état

Base de développement seulement : `$SQL_PUB "DELETE FROM pub.publication WHERE slug LIKE 'recette-%'"` et `$SQL_PUB "UPDATE pub.organization SET presentation = '{}' WHERE slug = '<org>'"` (valeur vide ; si l'organisation avait une présentation, la relever avant l'étape 23 et la remettre) ; ou `make reset-dev` puis `make dev migrate seed`. Repasser le système en mode clair.

## Historique

| Date | Version | Testeur | Résultat | Remarques |
|---|---|---|---|---|
| 26/12/2026 | task/E11.6a-portal-foundation | | non jouée | Écrite avec la tâche (démos en pause). |
| 26/12/2026 | task/E11.6b-publication-page | | non jouée | Limites et étape 11 : les écrans `/p/…` existent. |
| 26/12/2026 | task/E11.6c1-search | | non jouée | Limites et étape 1 : menu « Recherche » et champ de l'accueil. |
