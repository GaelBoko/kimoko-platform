# RCT-E4-26 — « Sensibilité et consentements » d'un bloc dans l'éditeur

| | |
|---|---|
| Tâche | F7 |
| Version minimale | `epic/E4-front` après fusion de F7 ; images `web` et `api` reconstruites (`make dev`) |
| Durée | ~25 min |
| Règles vérifiées | H-11, INV-12 (affichage), R1 |

## Objectif

Régler la sensibilité d'un bloc, enregistrer et révoquer des consentements (avec pièce justificative pour une communauté), et voir que le nom d'une personne n'est lisible que de l'auteur.

## Prérequis

[RCT-E4-24](RCT-E4-24-editeur-en-registre.md) et [RCT-E4-06](RCT-E4-06-enregistrer-un-consentement.md) jouées : une page en construction de l'auteur avec deux blocs de texte. Pour l'étape 8 : un PDF ou une image fictifs et **une pile avec stockage objet**.

## Étapes

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 1 | Regarder le bas de chaque bloc | Une ligne repliée « Sensibilité et consentements » avec un résumé (« Aucune · aucun consentement »). | | |
| 2 | L'ouvrir | Panneau : liste de sensibilité, « Enregistrer la sensibilité » (inactif sans changement), consentements, « Enregistrer un consentement ». | | |
| 3 | Choisir « Personne identifiable », enregistrer | « Sensibilité enregistrée. » ; résumé mis à jour à la fermeture. | | |
| 4 | Choisir « Sacré » | Case « Archivage demandé par la communauté » et note « Il n'est jamais publié. » ; la mention « jamais publiable » reste visible pour « Restreint » et « Sacré ». | | |
| 5 | « Enregistrer un consentement », valider sans nom | « Écrivez le nom. » sous le champ, le focus y va, aucune requête. | | |
| 6 | Saisir un nom fictif, type « Droit à l'image », enregistrer | Formulaire fermé, le consentement apparaît **avec le nom** ; résumé « 1 consentement valide ». | | |
| 7 | Choisir « Une communauté », saisir un nom, valider sans pièce | Type « Consentement communautaire », « Pièce justificative (obligatoire) », message « Joignez la pièce… », aucune requête. | | |
| 8 | Joindre un PDF, enregistrer | Progression « Envoi de la pièce : n % », puis le consentement avec « Pièce jointe ». Un fichier refusé : message de refus, rien n'est enregistré. | | |
| 9 | « Révoquer » sur le premier | Dialogue « Révoquer le consentement de … ? » ; Échap l'annule ; confirmer : « Non valide », plus de bouton « Révoquer ». | | |
| 10 | Avec un compte qui n'a pas le droit de lire les noms | « Vous ne pouvez pas lire les noms… », consentements sans nom ni bouton. | | |
| 11 | Page sans droit de modification | Sensibilité affichée sans formulaire, ni « Enregistrer un consentement » ni « Révoquer ». | | |
| 12 | À 375 px, en mode sombre | Aucun défilement horizontal, champs en une colonne, texte lisible. | | |

## Limites connues

- Consentements d'un **bloc** seulement ; ceux d'une page entière (`page_id`) n'ont pas d'écran.
- L'API n'expose aucun droit « gérer les consentements » : l'action est visible dès que la page est modifiable, l'API répond 403 si besoin.
- La pièce justificative ne peut pas être relue (lecture prévue en E10) ; l'écran n'indique que « Pièce jointe ».
- Un consentement révoqué n'a pas de bouton pour être rétabli : il faut en enregistrer un nouveau.
- L'étape 8 exige un stockage objet, ClamAV et les workers `default` et `ingest` (sans le worker `default`, la vérification reste « en cours » : l'événement n'est jamais dispatché).

## Remise en état

`make reset-dev` si besoin.

## Historique

| Date | Version | Testeur | Résultat | Remarques |
|---|---|---|---|---|
| 09/12/2026 | `task/front-F7-consents` | Claude | non jouée | Étapes 1 à 7, 9, 11 et 12 faites par script sur une pile jetable (API réelle), sans l'envoi de pièce ; couvert par `apps/web/tests/rights.test.tsx` |
| 09/12/2026 | `epic/E4-front` (16a0d25) | Claude | non jouée | Étape 8 faite par script sur une pile d'audit avec MinIO, ClamAV et workers : consentement communautaire enregistré avec sa pièce PDF (`consent_proof` vérifiée `clean`, « Pièce jointe » affichée) ; faux PNG refusé, rien conservé |
