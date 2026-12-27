# RCT-E11-13 — Lire et citer une page publiée

| | |
|---|---|
| Tâche | E11.6b |
| Version minimale | `main` après fusion d'E11.6b |
| Durée | ~75 min (dont ~30 min de préparation) |
| Règles vérifiées | INV-3, INV-8, INV-9, H-02, H-18, DEP-10, ADR 0003, 0072, 0075, 0078, parcours P8 |

## Objectif

Vérifier que le portail affiche une publication et ses pages (deux ordres, numéros d'origine), chaque bloc avec ses marques de confiance, la citation stable sous quatre formes et le fichier public quand le téléchargement est autorisé, sans jamais montrer un contenu exclu.

Limites connues de cette tâche : l'API ne renvoie encore aucune source, donc un bloc sourcé affiche « Source enregistrée, détail non disponible » ; PDF sans aperçu ; la recherche est jouée par [RCT-E11-15](RCT-E11-15-rechercher-dans-le-portail.md) et le surlignage de la page ouverte par [RCT-E11-16](RCT-E11-16-surligner-la-page-trouvee.md) ; pas de « Signaler » (E12.2) ; le retrait d'une page arrive avec E12 (simulé ici par `UPDATE`) ; l'API ne donne pas les dimensions des images ; sans JavaScript, « Copier la citation » n'apparaît pas (le texte reste sélectionnable) et une adresse introuvable rend une page vide avec un statut `404`.

## Prérequis

- `make dev`, `make migrate` et `make seed` ; `public-api`, `worker-publisher` et `portal` tournent.
- Certificat de développement installé (RCT-00). Raccourcis : `PORTAL=https://portail.kimoko.localhost` (ajouter `-k` à `curl` si besoin) ; `PUB=$PORTAL/public/v1` ; `SQL_PUB='docker exec -u postgres kimoko-database psql -d kimoko_public -c'`. `<org>` et `<slug>` désignent la publication.

## Données

Un document de Ben **non scellé**, avec une date et une description. Ses pages, archivées dans cet ordre :

| Page | Contenu | Comment l'obtenir |
|---|---|---|
| 1 | Titre, date 1962. Bloc texte A **avec une source** ; bloc texte B contenant `canarie11h` | Source : RCT-E4-19 ; archivage : RCT-E5-04 |
| 2 | **Ni titre ni date** ; un bloc texte **sans source** | « Archiver quand même, avec la mention Non sourcé » (RCT-E5-04) |
| 3 | Un bloc texte quelconque, **non publié** (numéro sauté) | — |
| 4 | Titre, date 1958. Un bloc **image** avec légende et un bloc **PDF** | RCT-E4-14 ; image sans EXIF, sinon lever le doute (RCT-E10-06) |
| 5 | **Erratum de la page 2** | RCT-E8-06 |

Publier ensuite (RCT-E10-05 puis RCT-E11-04) : périmètre par sélection des pages 1, 2, 4 et 5, **bloc B exclu** ; **titre public identique au titre du document** (la citation reprend le titre public : sans cela, l'étape 14 ne peut pas comparer) ; licence « CC BY 4.0 » ; **téléchargement autorisé**. La demande passe à `published`.

## Étapes

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 1 | Depuis `$PORTAL/`, cliquer le titre de la publication | `/p/<org>/<slug>` : fil d'Ariane, titre, description ; « Document » (date, type, catégorie ; type et catégorie sont des liens vers la recherche, sauf valeur de plus de 100 caractères), « Publication » (jour, « 4 pages publiées »), « Droits » (« CC BY 4.0 : réutilisation libre en citant l'auteur », « Téléchargement autorisé ») ; « Pages ». | | |
| 2 | Lire la liste | Ordre « Numéro de page » actif : 1, 2, 4, 5 (**pas de 3**). Page 2 : « Page 2 », « Sans date ». Page 1 : « Extrait ». Vignette à droite pour les pages qui en ont une. | | |
| 3 | « Chronologie », puis « Numéro de page » | `?order=chronology` : 1958 (page 4), 1962 (page 1), puis les pages sans date ; la marge montre l'année ou « Sans date », et chaque entrée rappelle « Page n ». Retour à l'ordre par numéro. | | |
| 4 | Plus de 50 pages : `$SQL_PUB "INSERT INTO pub.page SELECT r.* FROM pub.page p, generate_series(101,160) AS n, LATERAL jsonb_populate_record(p, jsonb_build_object('id', gen_random_uuid(), 'number', n)) AS r WHERE p.publication_id = (SELECT id FROM pub.publication WHERE slug = '<slug>' AND is_active) AND p.number = 4"` ; recharger, « Pages suivantes », « Revenir à la première page de la liste », dans les deux ordres ; puis `?cursor=abc` ; enfin `$SQL_PUB "DELETE FROM pub.page WHERE number BETWEEN 101 AND 160"` | 50 entrées, la suite sans doublon ni oubli, ordre conservé ; « Cette suite de liste n'est plus valable » avec `cursor=abc`. | | |
| 5 | `curl -sk $PUB/publications/<org>/<slug>/pages/1`, puis ouvrir la valeur de `permalink` | La page 1 du portail s'affiche : « page 1 » en marge, titre, date, « Scellé », « Archivée le … ». Dans le source HTML, `<link rel="canonical">` = `permalink` ; l'onglet porte le titre de la page et celui de la publication. | | |
| 6 | `curl -sk "$PORTAL/oai?verb=ListRecords&metadataPrefix=oai_dc"`, ouvrir le `dc:identifier` en `…/p/<org>/<slug>` de la publication | La page de la publication (étape 1). | | |
| 7 | Page 1 : bloc A, alerte d'extrait | « Extrait. Une partie seulement de cette page est publiée. » ; un seul bloc ; statut, origine et validation affichés (texte et icône) ; « Source enregistrée, détail non disponible », pas « Non sourcé ». | | |
| 8 | « Page suivante » (page 2), puis encore « Page suivante » | Page 2 : « Page 2 », « Sans date », bloc marqué **« Non sourcé »** (INV-8). Puis page **4** : la navigation saute le 3. « Page précédente » ramène à 2. | | |
| 9 | Page 2, « Lire l'erratum, page 5 », puis « Lire la page 2 » | Page 2 : « Cette page a été corrigée. La page d'origine reste telle qu'elle a été archivée. » Page 5 : « Cette page corrige la page 2. » Les deux liens fonctionnent. | | |
| 10 | Page 4 : image, puis « Ouvrir le PDF » ; `curl -sk -i $PUB/publications/<org>/<slug>/pages/4/blocks/<position>/media` pour chacun (`<position>` lue dans `$PUB/publications/<org>/<slug>/pages/4`) | Image et légende affichées ; le PDF s'ouvre, sans aperçu dans la page. `302` avec `Location` sur `files.kimoko.localhost` et `Cache-Control: no-store`. | | |
| 11 | Sur la page 1, « Copier la citation », coller dans un éditeur de texte | « Citation copiée. » ; le texte collé est la citation affichée, un point, puis le lien permanent. L'identifiant public `<org>/<slug>/p/1` est affiché. | | |
| 12 | « RIS », « BibTeX », « CSL-JSON » | Trois fichiers `<slug>-p1.ris`, `.bib`, `.json` ; chacun contient la citation et le lien permanent. | | |
| 13 | `curl -sk "$PUB/cite/<org>/<slug>/1"` | Même texte que celui collé à l'étape 11. | | |
| 14 | Dans l'application, en auteur, ouvrir la page 1 archivée et lire la citation (RCT-E5-04, « Citer ») | **Même citation** que sur le portail, sans le lien (H-18). « Citer » copie comme avant. | | |
| 15 | Page 1, « Télécharger en PDF » ; puis « Vérifier le fichier » ; `curl -skL -o copie.pdf $PUB/publications/<org>/<slug>/pages/1/files/public_copy && sha256sum copie.pdf` | Le PDF contient le bloc A seulement. L'empreinte calculée = « Empreinte SHA-256 de la copie publique ». | | |
| 16 | `$SQL_PUB "UPDATE pub.publication SET download_terms = 'view_only', license = 'Licence maison' WHERE slug = '<slug>'"` ; recharger la publication et la page 1 ; rejouer le `curl` de l'étape 15 avec `-i` sans `-L` | « Licence maison » (telle quelle), « Consultation seule » ; « Consultation seule : l'organisation n'autorise pas le téléchargement. » ; ni bouton ni empreinte ; `404`. Remettre `download_allowed` et `CC-BY-4.0`. | | |
| 17 | Noter `$SQL_PUB "SELECT public_copy_key, light_copy_key FROM pub.page WHERE public_identifier = '<org>/<slug>/p/2'"`, puis `$SQL_PUB "UPDATE pub.page SET is_withdrawn_notice = true, withdrawn_notice = 'Page retirée (recette).', public_copy_key = NULL, light_copy_key = NULL WHERE public_identifier = '<org>/<slug>/p/2'"` ; recharger la liste et la page 2 | Liste : « Page retirée », « Son numéro et sa citation restent valables ». Page 2 : mêmes numéro, citation et exports ; le message ; aucun bloc, aucun fichier ; navigation intacte (H-02). Remettre les valeurs notées, `is_withdrawn_notice = false`, `withdrawn_notice = NULL`. | | |
| 18 | `for a in 3 012 0 12a 999; do curl -sk -o /dev/null -w "$a %{http_code}\n" $PORTAL/p/<org>/<slug>/$a; done` ; puis `$PORTAL/p/<org>/inconnue` | `404` partout ; dans le navigateur, « Page introuvable », « Aller à l'accueil ». | | |
| 19 | `$SQL_PUB "UPDATE pub.publication SET expires_at = now() - interval '1 day' WHERE slug = '<slug>'"` ; ouvrir la publication et la page 1 ; remettre `expires_at = NULL` | « Page introuvable » immédiatement, pour les deux (aucun cache). | | |
| 20 | `docker stop kimoko-public-api` ; recharger la publication et la page 1 ; `curl` de `/p/<org>/<slug>/012` ; `docker start kimoko-public-api`, puis « Réessayer » | « Le portail ne répond pas », sans message technique ; `012` répond toujours `404` (l'API n'est pas interrogée) ; la même page revient. | | |
| 21 | Au clavier seulement : publication puis page 1 (Tab, Entrée) | « Aller au contenu » d'abord ; liens, bouton de copie et « Vérifier le fichier » atteignables dans l'ordre, contour visible ; « Citation copiée. » annoncé par un lecteur d'écran. | | |
| 22 | Fenêtre de 375 px : publication, pages 1 et 4 ; sur la page 1, « Citer cette page » en haut ; puis page 1 en 1280 px | Une colonne, aucun défilement horizontal (image et citation comprises) ; le bouton mène au bloc de citation. En 1280 px, ce bouton n'apparaît pas : la citation est à côté. | | |
| 23 | Système en mode sombre, recharger | Textes, alertes, marques de confiance et contours lisibles. | | |
| 24 | Désactiver JavaScript : ordres, navigation, erratum, exports, téléchargement ; `/p/<org>/inconnue` | Tout fonctionne ; « Copier la citation » n'apparaît pas (texte sélectionnable) ; adresse introuvable : page vide, statut `404`. Réactiver JavaScript. | | |
| 25 | Canari : `for u in $PORTAL/p/<org>/<slug> $PORTAL/p/<org>/<slug>/1 $PUB/cite/<org>/<slug>/1 "$PUB/cite/<org>/<slug>/1?format=ris" "$PUB/cite/<org>/<slug>/1?format=bibtex" "$PUB/cite/<org>/<slug>/1?format=csl-json"; do curl -sk "$u"; done \| grep -c canarie11h` ; chercher `canarie11h` dans `copie.pdf` (lecteur PDF) et dans les trois fichiers de l'étape 12 | `0` et aucune occurrence : le bloc exclu n'est nulle part (INV-3, INV-9). | | |
| 26 | `docker logs kimoko-portal 2>&1 \| grep -c canarie11h` ; même chose pour `kimoko-public-api` | `0` (DEP-10). | | |

## Couverture automatique

`frontend/e2e/tests/p8-p9-portal.spec.ts` (Chromium, 1 280 et 375 px) joue sur ses propres données une partie des étapes 1, 3, 7, 8, 10 (image seulement), 11, 14, 15 (contenu du PDF, sans l'empreinte), 22, 24 et 25. Il étend le canari à l'API publique, à l'OAI-PMH, aux positions des mots et au texte, aux images et aux métadonnées du PDF. Les autres étapes restent à jouer à la main.

## Remise en état

Base de développement seulement : remettre les valeurs des étapes 4, 16, 17 et 19 si elles ne l'ont pas été, redémarrer `public-api` s'il est arrêté, effacer `copie.pdf` ; ou `make reset-dev` puis `make dev migrate seed`. Repasser le système en mode clair et réactiver JavaScript.

## Historique

| Date | Version | Testeur | Résultat | Remarques |
|---|---|---|---|---|
| 26/12/2026 | task/E11.6b-publication-page | | non jouée | Écrite avec la tâche (démos en pause). |
| 26/12/2026 | task/E11.6c1-search | | non jouée | Limites et étape 1 : type et catégorie devenus des liens. |
| 26/12/2026 | task/E11.6c2-highlight | | non jouée | Limites : surlignage livré, renvoi vers RCT-E11-16. |
| 27/12/2026 | task/E11.6d-e2e-portal | | non jouée | Couverture automatique ajoutée ; parcours P8 joués sur une pile jetable, OK sur ordinateur et mobile. |
