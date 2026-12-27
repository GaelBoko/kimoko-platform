# RCT-E11-15 — Rechercher dans le portail

| | |
|---|---|
| Tâche | E11.6c1 |
| Version minimale | `main` après fusion d'E11.6c1 |
| Durée | ~75 min (dont ~20 min de préparation) |
| Règles vérifiées | INV-3, INV-9, API-17, DEP-10, ADR 0003, 0074, 0076, 0078, parcours P9 |

## Objectif

Vérifier que le portail cherche dans les pages publiées de toutes les organisations, filtre par organisation, période, type et catégorie, explique chaque cas sans résultat ou en erreur, fonctionne sans JavaScript et ne montre ni ne journalise rien de privé.

Limites connues de cette tâche : l'extrait n'a pas de « … » (l'API ne dit pas si le texte est coupé) ; avec un mot, une période porte sur la date de **début** de la page, alors que sans mot une publication est retenue dès que la période de son document chevauche la période demandée.

## Prérequis

- `make dev`, `make migrate` et `make seed` ; `public-api`, `worker-publisher` et `portal` tournent.
- Deux organisations ayant chacune une publication `published` (RCT-E11-04) dont une page contient `marché`. Dans la première, la page 1 contient `marché`, ainsi qu'une autre page **sans date**.
- Certificat de développement installé (RCT-00). Raccourcis : `PORTAL=https://portail.kimoko.localhost` (ajouter `-k` à `curl` si besoin) ; `SQL_PUB='docker exec -u postgres kimoko-database psql -d kimoko_public -c'`. `<org>` et `<slug>` désignent la première publication.

## Données

- Une page **non publiée** (ou un bloc exclu) de la première publication contient `canarie11j`.
- Noter les valeurs d'origine avant de les changer, puis donner à la première publication un type, une catégorie et la période 1958 – 1962, et à sa page 1 la même période (base publique de développement seulement) :

```bash
$SQL_PUB "SELECT doc_type, category, document_date_start, document_date_end, date_precision FROM pub.publication WHERE slug = '<slug>' AND is_active"
$SQL_PUB "SELECT page_date_start, page_date_end, date_precision FROM pub.page WHERE public_identifier = '<org>/<slug>/p/1'"
$SQL_PUB "UPDATE pub.publication SET doc_type = 'Registre', category = 'Commerce', document_date_start = '1958-01-01', document_date_end = '1962-12-31', date_precision = 'year' WHERE slug = '<slug>' AND is_active"
$SQL_PUB "UPDATE pub.page SET page_date_start = '1958-01-01', page_date_end = '1962-12-31', date_precision = 'year' WHERE public_identifier = '<org>/<slug>/p/1'"
$SQL_PUB "UPDATE pub.search_entry SET doc_type = 'Registre', category = 'Commerce' WHERE publication_id = (SELECT id FROM pub.publication WHERE slug = '<slug>' AND is_active)"
$SQL_PUB "UPDATE pub.search_entry SET page_date_start = '1958-01-01' WHERE page_id = (SELECT id FROM pub.page WHERE public_identifier = '<org>/<slug>/p/1')"
```

- Pour la pagination, copier la page 1 dans la base publique (les copies n'ont pas de bloc) ; le mot `recettepage` n'existe que dans les copies. `search_vector` est une colonne générée : elle n'est pas copiée.

```bash
copies() { $SQL_PUB "WITH c AS (INSERT INTO pub.page SELECT r.* FROM pub.page p, generate_series($1,$2) AS n,
    LATERAL jsonb_populate_record(p, jsonb_build_object('id', gen_random_uuid(), 'number', n,
    'public_identifier', '<org>/<slug>/p/' || n)) AS r
    WHERE p.public_identifier = '<org>/<slug>/p/1' RETURNING id)
  INSERT INTO pub.search_entry (page_id, publication_id, organization_id, category, doc_type, page_date_start, title_cache, public_text)
  SELECT c.id, s.publication_id, s.organization_id, s.category, s.doc_type, s.page_date_start, s.title_cache, s.public_text || ' recettepage'
  FROM c CROSS JOIN pub.search_entry s
  WHERE s.page_id = (SELECT id FROM pub.page WHERE public_identifier = '<org>/<slug>/p/1')"; }
```

## Étapes

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 1 | Ouvrir `$PORTAL/` | Menu « Accueil », « Recherche », « Accueil » marqué comme page active. Sous le texte d'introduction : « Chercher dans les pages publiées », bouton « Rechercher ». | | |
| 2 | Y saisir `marché`, Entrée | `/recherche?q=march%C3%A9` ; « Recherche » active dans le menu ; « Environ n pages » ; résultats des deux organisations. | | |
| 3 | Lire un résultat, puis cliquer son titre | Numéro de page en marge, titre (ou « Page n »), extrait avec le mot surligné, titre de la publication (lien), organisation, « Date : … » ou « Sans date ». Le titre ouvre `/p/<org>/<slug>/<n>?q=march%C3%A9` (avec `formes=…` si l'extrait marque d'autres formes), page surlignée ([RCT-E11-16](RCT-E11-16-surligner-la-page-trouvee.md)). | | |
| 4 | Chercher `MARCHE` | Mêmes résultats (accents et casse ignorés). | | |
| 5 | « Organisation » : choisir la première, « Appliquer les filtres » ; puis « Toutes les organisations » | `org=<org>` dans l'adresse, ses pages seules, l'estimation suit ; puis tous les résultats reviennent. Le mot est conservé. | | |
| 6 | `q=marché`, « De l'année » `1958`, « à l'année » `1962` ; puis « De l'année » `1960` seul | La page 1 (1958 – 1962) est trouvée, puis **ne l'est plus** avec 1960 (date de début). Les pages sans date disparaissent dès qu'une année est indiquée. | | |
| 7 | Vider le mot, garder `1960` en « De l'année », « Appliquer les filtres » | « Publications correspondantes » : la première publication **est** listée (sa période chevauche), avec son organisation, sa date et son nombre de pages ; tri du plus récemment publié. | | |
| 8 | Publication `/p/<org>/<slug>` : cliquer « Registre », puis revenir et cliquer « Commerce » | `/recherche?type=Registre` puis `?category=Commerce` : « Publications correspondantes » ; « Filtres choisis », « Type : Registre » (ou « Catégorie : Commerce »), « Retirer ce filtre ». | | |
| 9 | Sur `?type=Registre`, saisir `marché`, « Rechercher » ; puis « Retirer ce filtre » | Des pages, `q` et `type` dans l'adresse ; après retrait, `q` seul reste. | | |
| 10 | `copies 101 125`, puis `?q=recettepage` ; « Résultats suivants » ; « Revenir au début de la liste » ; enfin `?q=recettepage&cursor=abc` | « Environ 25 pages » ; 20 résultats puis 5, sans doublon ; retour au début. Avec `cursor=abc` : « Cette suite de liste n'est plus valable », dont le lien reprend `q=recettepage`. | | |
| 11 | `copies 1001 2000`, recharger `?q=recettepage` ; puis `$SQL_PUB "DELETE FROM pub.search_entry WHERE page_id IN (SELECT id FROM pub.page WHERE number >= 1001)"` et `$SQL_PUB "DELETE FROM pub.page WHERE number >= 1001"` | « 1 000 pages ou plus », 20 résultats. Après suppression : « Environ 25 pages ». | | |
| 12 | `$SQL_PUB "UPDATE pub.search_entry SET public_text = 'balisageonze 2 < 3 et 5 > 4 & \"fin\" &lt;b&gt; <script>alert(1)</script>' WHERE page_id = (SELECT id FROM pub.page WHERE public_identifier = '<org>/<slug>/p/101')"`, chercher `balisageonze` | Aucune alerte, aucune mise en forme : `2 < 3`, `5 > 4`, `&`, les guillemets et `&lt;b&gt;` sont affichés tels quels ; la balise `script` n'est ni exécutée ni interprétée. | | |
| 13 | Chercher `introuvablexyz` ; puis le même mot avec « De l'année » `1960` ; « Chercher sans les filtres » ; puis `?from=1700&to=1701` | « Aucune page trouvée » et « Essayez un autre mot, … » ; le bouton n'apparaît qu'avec un filtre et garde le mot. Sans mot : « Aucune publication trouvée » et « Retirez un filtre ou élargissez la période. … ». | | |
| 14 | `?q=marché&from=abc` ; `?to=0` ; `?q=marché&from=1962&to=1958` ; `?q=` suivi de 201 lettres `a` | « Indiquez une année en chiffres, par exemple 1958. » (deux fois), « La première année doit être antérieure ou égale à la seconde. », « La recherche est limitée à 200 caractères. » ; champ en cause marqué ; aucune liste de résultats. | | |
| 15 | `docker stop kimoko-public-api` ; ouvrir `/recherche`, puis `?q=marché&org=<org>` ; `docker start kimoko-public-api`, « Réessayer » | Formulaire vide : affiché, sans liste d'organisations. Avec un mot : « Le portail ne répond pas » ; « Réessayer » garde le mot et le filtre, et la liste des résultats revient. | | |
| 16 | `for i in $(seq 1 320); do curl -sk -o /dev/null $PORTAL/public/v1/publications; done`, puis aussitôt `?q=marché&org=<org>` | La recherche répond malgré le refus de la liste des organisations : la liste « Organisation » ne contient que « Toutes les organisations » et `<org>` (son slug), toujours choisi. | | |
| 17 | Après une minute : `for i in $(seq 1 65); do curl -sk -o /dev/null "$PORTAL/recherche?q=march%C3%A9"; done`, puis recharger `?q=marché` | « Trop de demandes », « Réessayer » (60 recherches par minute et par adresse). Après une minute, les résultats reviennent. | | |
| 18 | `curl -sk "$PORTAL/recherche?q=march%C3%A9" \| grep -c 'content="noindex"'` ; même chose avec `?type=Registre`, puis avec `/recherche` | Au moins `1` pour les deux premières ; `0` pour le formulaire vide. | | |
| 19 | Au clavier seulement : `/recherche`, saisir, filtrer, ouvrir un résultat ; puis fenêtre de 375 px ; puis système en mode sombre | Tous les champs et liens atteignables dans l'ordre, contour visible ; 375 px : une colonne, aucun défilement horizontal ; sombre : champs, surlignage et messages lisibles. | | |
| 20 | Désactiver JavaScript : accueil, recherche, filtres, « Retirer ce filtre », « Résultats suivants » (`recettepage`). Réactiver | Même comportement ; la page active reste marquée dans le menu. | | |
| 21 | Canari : chercher `canarie11j` ; puis `docker logs kimoko-portal 2>&1 \| grep -c -e canarie11j -e recettepage` et la même commande pour `kimoko-public-api` | « Aucune page trouvée », aucun extrait ; `0` dans les deux journaux (INV-9, DEP-10). | | |

## Couverture automatique

`frontend/e2e/tests/p8-p9-portal.spec.ts` (Chromium, 1 280 et 375 px) joue sur ses propres données une partie des étapes 1, 2, 3, 13, 19 (375 px), 20 et 21 (sans les journaux), avec une seule organisation et sans filtre. Les autres étapes restent à jouer à la main.

## Remise en état

Base de développement seulement : `$SQL_PUB "DELETE FROM pub.search_entry WHERE page_id IN (SELECT id FROM pub.page WHERE number >= 101)"`, puis `$SQL_PUB "DELETE FROM pub.page WHERE number >= 101"` ; remettre les valeurs notées dans « Données » (`pub.publication`, `pub.page`, et `doc_type`, `category`, `page_date_start` de `pub.search_entry`) ; ou `make reset-dev` puis `make dev migrate seed`. Redémarrer `public-api` s'il est arrêté, réactiver JavaScript, repasser en mode clair.

## Historique

| Date | Version | Testeur | Résultat | Remarques |
|---|---|---|---|---|
| 26/12/2026 | task/E11.6c1-search | | non jouée | Écrite avec la tâche (démos en pause). |
| 26/12/2026 | task/E11.6c2-highlight | | non jouée | Limites et étape 3 : le lien d'un résultat surligne la page ouverte. |
| 27/12/2026 | task/E11.6d-e2e-portal | | non jouée | Couverture automatique ajoutée ; parcours P9 joués sur une pile jetable, OK sur ordinateur et mobile. |
