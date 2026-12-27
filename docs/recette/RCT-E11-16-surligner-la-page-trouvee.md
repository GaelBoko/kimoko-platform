# RCT-E11-16 — Surligner la page trouvée

| | |
|---|---|
| Tâche | E11.6c2 |
| Version minimale | `main` après fusion d'E11.6c2 |
| Durée | ~90 min (dont ~45 min de préparation) |
| Règles vérifiées | INV-3, INV-9, DEP-10, ADR 0041, 0068, 0076, parcours P9 |

## Objectif

Vérifier que la page ouverte depuis un résultat de recherche surligne les mots trouvés (texte, images reconnues, pages d'un PDF scanné), sans JavaScript, et qu'aucun contenu exclu ni mot cherché ne fuit.

Limites connues de cette tâche : les PDF avec couche texte n'ont pas de positions (le portail le dit sans chercher dans le PDF) ; les PDF ne comptent pas dans le nombre de passages ; un mot coupé en fin de ligne par la reconnaissance n'est pas retrouvé ; 50 pages au plus sont lues par PDF scanné ; une page illisible d'un PDF scanné décale les numéros des suivantes (défaut côté serveur, à signaler) ; l'ouverture à la bonne page par `#page=N` n'est attendue que dans Chromium (Firefox et Safari non testés).

## Prérequis

- `make dev`, `make migrate` et `make seed` ; `public-api`, `worker-ingest`, `worker-publisher` et `portal` tournent, avec une image `worker-ingest` qui contient Tesseract (RCT-E6-03).
- Certificat de développement installé (RCT-00). Raccourcis : `PORTAL=https://portail.kimoko.localhost` (ajouter `-k` à `curl` si besoin) ; `PUB=$PORTAL/public/v1` ; `SQL_PUB='docker exec -u postgres kimoko-database psql -d kimoko_public -c'`. `<org>` et `<slug>` désignent la publication.
- Navigateur de type Chromium (Chrome, Edge).

## Données

Toutes fictives. Les images et le PDF scanné se fabriquent hors du dépôt, dans `~/recette-e11-16`, avec Pillow (dépendance du serveur). Sous Linux, remplacer `arial.ttf` par `DejaVuSans.ttf`.

```bash
cd backend && uv run python - <<'EOF'
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

out = Path.home() / "recette-e11-16"
out.mkdir(exist_ok=True)
font = ImageFont.truetype("arial.ttf", 64)

def sheet(*lines):
    image = Image.new("RGB", (1600, 600), "white")
    draw = ImageDraw.Draw(image)
    for row, line in enumerate(lines):
        draw.text((80, 100 + 140 * row), line, font=font, fill="black")
    return image

sheet("Le marché du village", "ouvre le samedi matin.").save(out / "image.png")
sheet("Note réservée au marché", "canarie11k").save(out / "exclue.png")
scan = [sheet("Registre du marché"), sheet("Liste des familles"), sheet("Taxes du marché")]
scan[0].save(out / "scan.pdf", save_all=True, append_images=scan[1:])
EOF
```

Créer aussi `couche-texte.pdf` avec un traitement de texte (« Enregistrer au format PDF ») : une ligne « Le marché couvert », texte sélectionnable.

Un document non scellé, dont les pages sont archivées dans cet ordre (RCT-E4-14, RCT-E5-04) :

| Page | Blocs |
|---|---|
| 1 | A, texte : « Au marché de Poto-Poto, les marchés ouvrent à l'aube. Le MARCHE ferme à midi. Les élèves de l'école y passent. » ; B, image `image.png` ; C, image `exclue.png` (**à exclure**) |
| 2 | D, PDF `scan.pdf` |
| 3 | E, PDF `couche-texte.pdf` |

**Attendre la reconnaissance du texte avant de publier** : le publisher copie les positions qui existent à ce moment. Sur chaque page archivée, la section « Texte reconnu » doit montrer un texte pour B, C, D et E (RCT-E6-09). Publier ensuite (RCT-E10-05 puis RCT-E11-04) par sélection des pages 1 à 3, **bloc C exclu** ; lever les doutes éventuels des contrôles (RCT-E10-06). La demande passe à `published`.

## Étapes

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 1 | `$PORTAL/recherche?q=march%C3%A9`, puis cliquer le titre du résultat de la page 1 | L'adresse est `/p/<org>/<slug>/1?q=march%C3%A9`, suivie de `&formes=marches` si l'extrait marque « marchés ». | | |
| 2 | Lire le haut de la page, puis le bloc A | Bandeau « Passages surlignés pour « marché » : 4 », « Aller au premier », « Retirer le surlignage ». Dans A : « marché », « marchés » et « MARCHE » surlignés ; le reste du texte et sa mise en forme inchangés. | | |
| 3 | Regarder l'image B | Un cadre autour de « marché », bien placé sur le mot, qui le laisse lisible. | | |
| 4 | « Aller au premier » | La page défile jusqu'au premier « marché » du bloc A. | | |
| 5 | « Retirer le surlignage » | Adresse `/p/<org>/<slug>/1` sans paramètre ; ni bandeau, ni surlignage, ni cadre ; page comme avant la tâche. | | |
| 6 | Ouvrir à la main `…/1?q=MARCHE`, puis `…/1?q=eleves`, puis `…/1?q=ecole` | `MARCHE` : mêmes passages qu'à l'étape 2 sans les `formes`, soit « MARCHE » et « marché » (texte et image), pas « marchés » ; le nombre affiché correspond aux marques et cadres (3). `eleves` : « élèves » ; `ecole` : « école » dans « l'école ». | | |
| 7 | Chercher `marchés` sur `/recherche`, ouvrir la page 1 | « marchés » surligné, ainsi que les autres formes marquées dans l'extrait (`formes=marche`) ; nombre affiché = marques + cadres. | | |
| 8 | `…/1?q=le%20de%20a` ; puis `…/1?q=march%C3%A9%20-aube` | Première adresse : ni bandeau ni surlignage (mots vides, lettre seule). Seconde : « marché » surligné, « aube » non (mot exclu). | | |
| 9 | `…/1?q=introuvablexyz` | « Aucun passage surligné pour « introuvablexyz » », pas d'« Aller au premier » ; « Retirer le surlignage » présent. | | |
| 10 | `…/2?q=march%C3%A9` | « « marché » se trouve dans un PDF de cette page » ; sous le PDF, « « marché » dans ce PDF : page 1 page 3 » (pas de page 2). « Aller au premier » mène à cette ligne. | | |
| 11 | Cliquer « page 3 » (Chromium) | Le PDF s'ouvre à la page 3 : le lien finit par `/media#page=3` et le fragment survit à la redirection. Noter le comportement si un autre navigateur est essayé. | | |
| 12 | `…/2?q=familles` puis `…/2?q=introuvablexyz` | `familles` : « page 2 » seule. `introuvablexyz` : « Aucun passage surligné pour « introuvablexyz » », aucune ligne sous le PDF. | | |
| 13 | `…/3?q=march%C3%A9` | « Aucun passage surligné pour « marché » » ; sous le PDF : « Pages non indiquées pour « marché » : utilisez la recherche du lecteur PDF. » | | |
| 14 | Source HTML de `…/1?q=march%C3%A9` : chercher `rel="canonical"` ; puis ouvrir `…/1?q=%3Cscript%3Ealert(1)%3C%2Fscript%3E%20march%C3%A9` | Lien canonique = permalien sans `q`. Aucune alerte ni mise en forme ; le texte de l'adresse apparaît tel quel dans le bandeau, « marché » reste surligné. | | |
| 15 | Positions absentes : noter `$SQL_PUB "SELECT word_positions_key FROM pub.page WHERE public_identifier = '<org>/<slug>/p/1'"`, puis `$SQL_PUB "UPDATE pub.page SET word_positions_key = NULL WHERE public_identifier = '<org>/<slug>/p/1'"` ; recharger `…/1?q=march%C3%A9` ; remettre la valeur notée | La page s'affiche sans erreur : texte surligné (« : 3 »), image sans cadre. Après remise de la valeur : « : 4 » et le cadre revient. | | |
| 16 | `docker stop kimoko-public-api` ; recharger `…/1?q=march%C3%A9` ; `docker start kimoko-public-api`, puis « Réessayer » | « Le portail ne répond pas » ; après « Réessayer », la page revient **avec** `q` (et `formes`) et le surlignage. | | |
| 17 | Simuler un retrait de la page 1 (étape 17 de RCT-E11-13, sur la page 1), ouvrir `…/1?q=march%C3%A9`, puis remettre les valeurs | « Page retirée », aucun bandeau ni surlignage. | | |
| 18 | Au clavier seulement, depuis le résultat : Tab jusqu'à « Aller au premier » (Entrée), puis « Retirer le surlignage », puis « page 1 » du PDF de la page 2 | Liens atteignables dans l'ordre, contour visible, chaque lien agit. | | |
| 19 | Fenêtre de 375 px : pages 1 et 2 avec `q` | Aucun défilement horizontal ; le cadre reste sur le mot de l'image réduite ; bandeau et liens « page N » passent à la ligne et restent faciles à toucher. | | |
| 20 | Système en mode sombre, recharger | Bandeau, surlignage, cadre et liens lisibles ; le mot encadré reste lisible sur l'image. | | |
| 21 | Désactiver JavaScript : étapes 1 à 5, puis 10. Réactiver | Même comportement, sans exception. | | |
| 22 | Canari : `curl -sk "$PUB/publications/<org>/<slug>/pages/1/positions" \| grep -c canarie11k` ; `curl -sk "$PORTAL/p/<org>/<slug>/1?q=march%C3%A9" \| grep -c canarie11k` ; `curl -sk "$PUB/publications/<org>/<slug>/pages/1" \| grep -c canarie11k` ; chercher `canarie11k` sur `/recherche` | La réponse des positions est un JSON qui contient le bloc de l'image B et pas celui de C ; `0` partout ; « Aucune page trouvée » (INV-3, INV-9). | | |
| 23 | Ouvrir `…/1?q=canarie11k` | « Aucun passage surligné pour « canarie11k » », aucun cadre : le mot ne vient que de l'adresse. | | |
| 24 | Ouvrir `…/1?q=zzrecettesecrete`, puis `for c in $(docker ps --format '{{.Names}}' \| grep kimoko); do echo "$c $(docker logs $c 2>&1 \| grep -c zzrecettesecrete)"; done` | `0` pour chaque conteneur, proxy compris : les mots cherchés ne sont pas journalisés (DEP-10). | | |

Que `/positions` n'est pas appelé sans `q` ne s'observe pas à la main (l'API publique ne journalise pas ses accès) : les tests automatiques du portail le couvrent.

## Couverture automatique

`frontend/e2e/tests/p8-p9-portal.spec.ts` (Chromium, 1 280 et 375 px) joue sur ses propres données les étapes 1, 2, 4 et 5, et une partie des étapes 3 (un cadre présent, sa place non vérifiée), 19, 21 et 22. Aucun PDF n'y est surligné. Les autres étapes restent à jouer à la main.

## Remise en état

Base de développement seulement : remettre les valeurs des étapes 15 et 17 si elles ne l'ont pas été, redémarrer `public-api` s'il est arrêté, supprimer `~/recette-e11-16` ; ou `make reset-dev` puis `make dev migrate seed`. Repasser le système en mode clair et réactiver JavaScript.

## Historique

| Date | Version | Testeur | Résultat | Remarques |
|---|---|---|---|---|
| 26/12/2026 | task/E11.6c2-highlight | | non jouée | Écrite avec la tâche (démos en pause). |
| 27/12/2026 | task/E11.6d-e2e-portal | | non jouée | Couverture automatique ajoutée ; surlignage joué par P9 sur une pile jetable, OK sur ordinateur et mobile. |
