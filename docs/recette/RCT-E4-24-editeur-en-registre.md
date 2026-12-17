# RCT-E4-24 — « Éditeur de page » présenté en registre

| | |
|---|---|
| Tâche | F5 |
| Version minimale | `epic/E4-front` après fusion de F5 ; image `web` reconstruite (`make dev`) |
| Durée | ~20 min |
| Règles vérifiées | P2, H-07, R18, INV-1 (affichage) |

## Objectif

La page en construction se lit comme un registre : fiche repliée, blocs numérotés, une seule action principale, dialogue de suppression ; sur ordinateur comme sur téléphone, en clair comme en sombre.

## Prérequis

[RCT-E4-13](RCT-E4-13-blocs-de-texte.md) et [RCT-E4-19](RCT-E4-19-citer-des-sources-dans-l-editeur.md) jouées : une page en construction de l'auteur avec deux blocs de texte, dont un sans source.

## Étapes

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 1 | Ouvrir la page depuis l'atelier | Titre, « En construction » souligné en pointillés ; « Fiche de la page » **repliée**, avec la date, la section et l'auteur en résumé ; « Blocs de la page » avec le rang de chaque bloc dans la marge. | | |
| 2 | Regarder les boutons | Un seul bouton plein : « Ajouter le bloc ». | | |
| 3 | Ouvrir « Fiche de la page » | Le curseur est dans « Titre » ; « Enregistrer » devient le seul bouton plein (inactif sans changement) ; « Ajouter le bloc » passe en bordure ; le résumé devient « Fermer ». | | |
| 4 | Fermer la fiche | Elle se replie ; « Ajouter le bloc » redevient le bouton plein. | | |
| 5 | Au clavier, « Supprimer » le bloc 2, puis Échap | Dialogue « Supprimer le bloc 2 ? » ; il se ferme, rien n'est supprimé, le focus revient sur « Supprimer ». | | |
| 6 | Recommencer et choisir « Supprimer le bloc » | Le bloc disparaît, les rangs se renumérotent, le focus va au titre « Blocs de la page ». | | |
| 7 | « Ajouter une source » sur un bloc sans source, « Citer cette source » sans rien saisir | Les deux champs manquants sont signalés sous eux, le focus va au premier. | | |
| 8 | Sur un téléphone (ou à 375 px) | Aucun défilement horizontal ; flèches et « Supprimer » passent sous le titre du bloc ; le dialogue tient à l'écran. | | |
| 9 | Passer le système en mode sombre | Texte lisible partout, dialogue et formulaire de source compris. | | |
| 10 | Ouvrir la page avec un compte sans droit de modification | « Vous pouvez lire cette page, pas la modifier. » ; ni boutons de modification ni ajout. | | |

## Limites connues

- Les blocs fichier (vignette avec format, taille et empreinte) ne sont pas jouables sans stockage objet : voir [RCT-E4-14](RCT-E4-14-ajouter-un-fichier.md) et [RCT-E4-16](RCT-E4-16-ouvrir-et-legender-un-fichier.md) sur une pile complète.
- L'envoi d'un fichier montre une barre de progression et « n sur 3 », pas trois rails séparés comme la maquette.
- Le nom du fichier n'est pas affiché : l'API ne le donne pas.
- Pendant qu'un formulaire de source est ouvert, « Ajouter le bloc » reste le bouton plein (une seule action principale par écran).

## Remise en état

`make reset-dev` si besoin.

## Historique

| Date | Version | Testeur | Résultat | Remarques |
|---|---|---|---|---|
| 09/12/2026 | `task/front-F5-editor` | Claude | non jouée | Écran capturé et mesuré sur une pile jetable ; couvert par `apps/web/tests/pageEditor.test.tsx`, `pageBlocks.test.tsx`, `sources.test.tsx` ; P1 et P2 (sans l'étape image) passent contre l'API réelle |
| 09/12/2026 | `epic/E4-front` (16a0d25) | Claude | non jouée | Étape image de P2 faite par script sur une pile d'audit avec stockage : PNG envoyé, vérifié (antivirus), bloc image ajouté avec empreinte et type ; faux PNG refusé (« n'a pas été conservé ») |
