# RCT-E4-23 — « Atelier » présenté en registre

| | |
|---|---|
| Tâche | F4 |
| Version minimale | `epic/E4-front` après fusion de F4 ; image `web` reconstruite (`make dev`) |
| Durée | ~15 min |
| Règles vérifiées | P2, H-07, H-08, INV-10 (affichage) |

## Objectif

Le document et ses pages en construction se lisent comme un registre ; chaque retrait se confirme dans un dialogue de l'application ; sur ordinateur comme sur téléphone, en clair comme en sombre.

## Prérequis

[RCT-E4-11](RCT-E4-11-atelier.md) et [RCT-E4-20](RCT-E4-20-inviter-un-contributeur-dans-l-atelier.md) jouées : un document en construction de l'auteur, avec trois pages et un invité.

## Étapes

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 1 | Ouvrir le document | Titre, état souligné en pointillés, visibilité ; section « Atelier » : rang de chaque page en pointillés dans la marge ; la ligne d'ajout porte le rang suivant. | | |
| 2 | Cliquer le titre d'une page, puis revenir | L'éditeur de cette page s'ouvre. | | |
| 3 | Regarder les boutons | Un seul bouton plein : « Ajouter la page ». | | |
| 4 | « Modifier le document » | « Enregistrer » devient le seul bouton plein (inactif sans changement) ; « Ajouter la page » passe en bordure. | | |
| 5 | Au clavier, « Supprimer » une page, puis Échap | Dialogue « Supprimer « … » ? » ; il se ferme, rien n'est supprimé, le focus revient sur « Supprimer ». | | |
| 6 | Recommencer et choisir « Supprimer la page » | La page disparaît, les rangs se renumérotent, le focus va au titre « Atelier ». | | |
| 7 | « Retirer » l'invité, « Annuler », puis recommencer avec « Retirer l'invitation » | Rien à l'annulation ; la personne disparaît à la confirmation. | | |
| 8 | Sur un téléphone (ou à 375 px) | Aucun défilement horizontal ; les flèches et « Supprimer » passent sous le titre ; le dialogue tient à l'écran. | | |
| 9 | Passer le système en mode sombre | Texte lisible partout, dialogue compris. | | |

## Limites connues

- Document scellé (cadenas « Scellé », « Document scellé : plus aucune page ne peut y être ajoutée. ») : aucun document ne peut encore être scellé depuis l'application ; cet état n'est pas jouable ici.
- Les pages archivées ne sont pas listées : l'archivage n'existe pas encore (E5).
- La liste des invités ne montre pas leur adresse : l'API ne la donne pas.

## Remise en état

`make reset-dev` si besoin.

## Historique

| Date | Version | Testeur | Résultat | Remarques |
|---|---|---|---|---|
| 08/12/2026 | `task/front-F4-workshop` | Claude | non jouée | Écran capturé et mesuré sur une pile jetable (état scellé posé en base) ; couvert par `apps/web/tests/workshop.test.tsx` et `guests.test.tsx` |
