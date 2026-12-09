# RCT-E4-27 — Parcours clavier et lecteur d'écran de l'éditeur de page

| | |
|---|---|
| Tâche | F9 |
| Version minimale | `epic/E4-front` après fusion de F9 ; images `web` et `api` reconstruites (`make dev`) |
| Durée | ~30 min |
| Règles vérifiées | H-01, H-11, accessibilité (WCAG 2.1.1, 2.4.3, 2.4.7, 4.1.3) |

## Objectif

Parcourir l'éditeur d'une page **sans souris** : qualifier un bloc, demander un examen, lire l'historique, régler la sensibilité, enregistrer et révoquer des consentements, citer et retirer une source, déplacer, enregistrer, ajouter et supprimer un bloc. Le focus ne se perd jamais, chaque résultat est annoncé.

## Prérequis

[RCT-E4-24](RCT-E4-24-editeur-en-registre.md), [RCT-E4-25](RCT-E4-25-qualifier-un-bloc-dans-l-editeur.md) et [RCT-E4-26](RCT-E4-26-sensibilite-et-consentements-dans-l-editeur.md) jouées : une page en construction avec deux blocs de texte. **Une pile avec stockage objet** pour l'étape 8. Débrancher la souris (ou ne pas y toucher). Lecteur d'écran facultatif (NVDA) pour la colonne « Annonce ».

## Étapes

| N° | Action (clavier seul) | Résultat attendu | Annonce | OK/KO | Observé |
|---|---|---|---|---|---|
| 1 | Tab depuis le titre de la page | Ordre : fiche, puis pour chaque bloc ↑ ↓ Supprimer, texte, Enregistrer, Qualifier, Historique, sources, Sensibilité ; anneau de focus visible partout. | | | |
| 2 | Entrée sur « Qualifier le bloc 1 » | Le focus entre sur le premier statut ; le bouton annonce « développé ». Flèches : changent le statut. | « Qualifier le bloc 1, bouton, développé » | | |
| 3 | Valider sans raison (Entrée sur « Enregistrer la qualification ») | Le focus va à la raison, signalée invalide. | | | |
| 4 | Saisir la raison, valider | Formulaire fermé, focus sur « Qualifier le bloc 1 ». | « Qualification enregistrée. » | | |
| 5 | Rouvrir, saisir une raison, « Demander un examen » | Dialogue ; le focus est sur « Annuler » ; Tab reste dans le dialogue. | Titre du dialogue lu | | |
| 6 | Échap | Dialogue fermé, focus sur « Demander un examen ». | | | |
| 7 | Rouvrir, confirmer | Focus sur « Qualifier le bloc 1 » ; le bloc est « En examen ». | « Qualification enregistrée. » | | |
| 8 | « Historique de la qualification » : Entrée, puis Espace | S'ouvre (développé), liste lue, se referme ; le focus reste sur le bouton. | | | |
| 9 | « Sensibilité et consentements du bloc 2 » : Entrée, liste de sensibilité (flèches), « Enregistrer la sensibilité » | Le focus reste sur le bouton. | « Sensibilité enregistrée. » | | |
| 10 | « Enregistrer un consentement » : personne, nom, valider | Formulaire fermé, focus sur « Enregistrer un consentement ». | « Consentement enregistré. » | | |
| 11 | Idem : flèche droite sur « Une communauté », « Pièce justificative » (Entrée ouvre le sélecteur de fichier), valider | Idem, avec « Pièce jointe ». | « Consentement enregistré. » | | |
| 12 | « Révoquer le consentement de … » : Entrée, Échap | Focus rendu au bouton « Révoquer ». | | | |
| 13 | Entrée, Tab, Entrée (« Révoquer le consentement ») | Consentement « Non valide » ; le bouton a disparu, le focus est sur « Enregistrer un consentement ». | « Consentement révoqué. » | | |
| 14 | « Ajouter une source », type (flèches), référence, « Citer cette source » | Focus sur « Ajouter une source ». | « Source ajoutée. » | | |
| 15 | « Retirer la source 1 » | Focus sur « Ajouter une source » (le bouton retiré a disparu). | « Source retirée. » | | |
| 16 | « Monter le bloc 2 » | Le focus reste sur le bouton du bloc déplacé. | « Le bloc est maintenant en position 1. » | | |
| 17 | Modifier le texte, « Enregistrer le bloc » | Le focus reste sur le bouton (grisé). | « Bloc 1 enregistré. » | | |
| 18 | Saisir un nouveau bloc, « Ajouter le bloc » | Focus dans le champ « Nouveau bloc de texte », vidé. | « Bloc 3 ajouté. » | | |
| 19 | « Supprimer le bloc 3 », confirmer | Focus sur le titre « Blocs de la page ». | | | |
| 20 | À 375, 768, 1440 px, panneaux ouverts | Pas de défilement horizontal ; cibles ≥ 44 px. | | | |

## Limites connues

- Le sélecteur de fichier est celui du système : le choix du fichier lui-même n'est pas pilotable au clavier par l'application.
- Les messages d'annonce restent affichés jusqu'à la prochaine action du même panneau ; ils ne s'effacent pas seuls.
- Aucun lien d'évitement (« Aller au contenu ») : l'en-tête compte quatre arrêts avant la page.
- Les champs de date natifs ont plusieurs arrêts de tabulation (jour, mois, année, calendrier).
- Pas de passage NVDA réel : l'annonce est vérifiée dans l'arbre d'accessibilité et dans le DOM (`role="status"`), pas à l'oreille.

## Remise en état

`make reset-dev` si besoin.

## Historique

| Date | Version | Testeur | Résultat | Remarques |
|---|---|---|---|---|
