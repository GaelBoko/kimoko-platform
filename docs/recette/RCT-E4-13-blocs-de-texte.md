# RCT-E4-13 — « Éditeur de page » : composer une page avec des blocs de texte (P2)

| | |
|---|---|
| Tâche | E4.7d |
| Version minimale | `epic/E4-front` après fusion d'E4.7d ; `api` et `web` reconstruits (`make dev`) |
| Durée | ~20 min |
| Règles vérifiées | P2, R1, API-03, SEC-11 |

## Objectif

Écrire les blocs de texte d'une page en construction dans l'application, les modifier, les déplacer et les supprimer, et voir qu'une modification concurrente n'est pas écrasée.

## Prérequis

[RCT-E4-11](RCT-E4-11-atelier.md) jouée : un document de l'auteur `author@dev.local` avec au moins une page en construction. Étape 10 seulement : les variables `API`, `ORG` et `TOKEN_A` de [RCT-E4-03](RCT-E4-03-composer-une-page-avec-des-blocs.md).

## Étapes

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 1 | Dans l'atelier, cliquer le titre d'une page | Sous la description de la page : « Blocs de la page », « Aucun bloc sur cette page. », « Nouveau bloc de texte ». | | |
| 2 | Saisir `Le marché ouvre le samedi.`, Entrée, `Les pirogues arrivent.`, une ligne vide, `Mɔsaka, bankɔ́kɔ.`, puis « Ajouter le bloc » | « Bloc 1 · Texte » avec le texte et ses sauts de ligne ; le champ de saisie se vide. | | |
| 3 | Ajouter un second bloc `Second bloc.` | « Bloc 2 · Texte » à la suite. | | |
| 4 | Ouvrir « Fiche de la page », renseigner « Section », « Enregistrer » | « Modifications enregistrées. », **sans** message de conflit. | | |
| 5 | Modifier le texte du bloc 2, « Enregistrer le bloc 2 », puis `↑` sur le bloc 2 | Le texte est enregistré, puis le bloc passe en première position, sans conflit. | | |
| 6 | « Supprimer » le bloc 1, puis « Supprimer le bloc » dans le dialogue | Il reste un bloc, numéroté 1. | | |
| 7 | « Retour à l'atelier », rouvrir la page | Le bloc et son texte sont identiques, y compris les sauts de ligne et les caractères ɔ. | | |
| 8 | Ouvrir la page dans deux onglets ; ajouter un bloc dans le premier, puis modifier et enregistrer le bloc 1 dans le second | Le second annonce qu'une autre modification a été enregistrée, **garde la saisie** et propose de recharger. | | |
| 9 | « Recharger la version actuelle (remplace ma saisie) » | Les deux blocs du serveur s'affichent. | | |
| 10 | Ajouter par l'API (`POST $API/pages/<page>/blocks` avec `If-Match`) un bloc contenant un titre : `{"type":"text","text_content":{"type":"doc","content":[{"type":"heading","attrs":{"level":2},"content":[{"type":"text","text":"Un titre"}]}]}}`, puis rouvrir la page | Le texte s'affiche **sans champ de saisie**, avec l'explication sur la mise en forme ; il peut être déplacé ou supprimé. | | |

## Limites connues

- Pas encore de mise en forme (gras, titres, listes, liens) : l'éditeur riche n'est pas ajouté.
- Fichiers (image, PDF, audio) : voir [RCT-E4-14](RCT-E4-14-ajouter-un-fichier.md).
- Ni source, ni mention « Non sourcé », ni sensibilité : E4.5.

## Remise en état

`make reset-dev` si besoin.

## Historique

| Date | Version | Testeur | Résultat | Remarques |
|---|---|---|---|---|
| 07/12/2026 | `task/E4.7d-page-blocks` | Claude | non jouée | Démonstrations en pause. Couvert par `apps/web/tests/pageBlocks.test.tsx` (API simulée) ; étapes 1 à 9 essayées par un navigateur piloté contre l'API réelle sur une pile jetable |
