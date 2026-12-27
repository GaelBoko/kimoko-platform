# RCT-E10-06 — Lire les contrôles et lever un doute à l'écran

| | |
|---|---|
| Tâche | E10.5b |
| Version minimale | `main` après fusion d'E10.5b |
| Durée | ~20 min |
| Règles vérifiées | INV-11 (seul « Réussi » est un succès), INV-9 (aucun extrait), §10.1 (aucune action hors connexion), `Idempotency-Key`, accessibilité (`role="status"`, dialogue) |

## Objectif

Vérifier que l'auteur lit les résultats des contrôles d'une demande de publication dans la section 4 « Contrôles », relance les contrôles après correction et lève un doute avec une raison. Seul « Réussi » est présenté comme un succès. Aucun extrait de contenu n'est affiché. Rien ne part hors connexion.

## Prérequis

- `make dev` à jour de `main` : l'API expose `/api/v1/publication-requests` et le worker exécute les contrôles. `make seed` fait. Connexion en `author@dev.local`.
- Un document de l'auteur avec une page archivée contenant :
  - un bloc marqué « personne identifiable » sans consentement de publication ;
  - un bloc de texte contenant un numéro de téléphone seul (doute sur `privacy.pii`) ;
  - un bloc sans source.
- Écran de préparation d'E10.5a connu (RCT-E10-05).
- La publication effective, le portail et le retrait relèvent d'E11.

## Étapes

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 1 | Préparer la demande (tout le document, licence, déclaration) et autoriser | La section « Contrôles » apparaît en tête. « Contrôles en cours » est annoncé, sans compteur « N sur M ». Le point bat. Avec « réduire les animations » du système, le point est fixe. | | |
| 2 | Attendre la fin des contrôles | État « À corriger ». Résumé « N règles réussies sur M ». « Consentements » en « Échec », cible « Page 1, bloc 1 », message traduit sans extrait. « Données personnelles » en « Doute à lever » avec « numéro de téléphone ». Les règles réussies sont repliées. La ligne « blocs sans source » porte la mention « Non sourcé ». | | |
| 3 | Chercher dans la page le texte des blocs, un code technique (`consent.required`, `uncertain`, `blocking`) ou un score | Rien de tout cela n'est affiché, y compris règles réussies dépliées et dialogue ouvert. | | |
| 4 | « Afficher les règles réussies » | Les règles réussies s'affichent, seules en « Réussi » (couleur de succès). Une issue « Non exécuté » ou « Erreur de contrôle » n'est jamais présentée comme un succès ni repliée. | | |
| 5 | Cliquer « Aller à la page 1, bloc 1 » | L'éditeur de la page s'ouvre. Si les blocs étaient déjà lus, le bloc visé a le focus. | | |
| 6 | Passer hors connexion, revenir à l'écran | « Relancer les contrôles » et « Décider : lever le doute » sont inactifs, avec une phrase hors connexion. Aucune requête ne part, ni au clic ni au retour du réseau. | | |
| 7 | En ligne, « Décider : lever le doute » sur « Données personnelles » | Dialogue « Lever le doute · Données personnelles, Page 1, bloc 2 ». Le focus est dans le champ « Raison ». | | |
| 8 | Saisir 5 caractères et valider | « La raison doit compter de 10 à 1 000 caractères. » Rien n'est envoyé. | | |
| 9 | Saisir une raison valide, valider, puis appuyer sur Échap pendant l'envoi | Le dialogue reste ouvert pendant l'envoi. Ensuite il se ferme, « Doute levé. D'autres points restent à corriger. » est annoncé. La ligne affiche « Doute levé », jamais « Réussi », et n'est pas comptée dans les règles réussies. | | |
| 10 | Enregistrer le consentement de publication du bloc 1, revenir et cliquer « Relancer les contrôles » | « Contrôles relancés. » puis « Contrôles en cours ». À la fin : « Plus aucune règle bloquante n'empêche la publication. » (état « Prête », puis « Publiée » sans recharger si `worker-publisher` tourne). | | |
| 11 | Dans un second onglet, relancer les contrôles d'une demande à corriger, puis lever un doute dans le premier onglet | Message « Les contrôles ont été relancés depuis. Voici les nouveaux résultats. ». Le dialogue se ferme et la demande est relue. | | |
| 12 | Se connecter avec un compte qui lit la demande sans pouvoir l'autoriser | Ni « Relancer » ni « Lever le doute ». Le texte « réservés à l'auteur du document et aux administrateurs » s'affiche. | | |
| 13 | Écran à 375 px puis à 1200 px, thème sombre | Cartes en dessous de 640 px, tableau au-dessus, avec les mêmes informations dans le même ordre. Aucun débordement horizontal. Cibles d'au moins 44 px. Aucune erreur console. | | |
| 14 | Clavier seul : parcourir la section et le dialogue | Ordre logique. Le repli porte `aria-expanded`. Échap ferme le dialogue hors envoi, puis le focus revient au bouton. | | |

## Remise en état

Abandonner les demandes créées, ou `make reset-dev`.

## Historique

| Date | Version | Résultat | Observations |
|---|---|---|---|
| 23/12/2026 | task/E10.5b-publication-checks | non jouée | Écrite avec la tâche. La stack locale tournait sur une image du 08/12 sans les endpoints de publication. Les parcours sont couverts par `publicationChecks.test.tsx` (Vitest) et par l'e2e `p5-publish-checks.spec.ts` (écrit, non joué). |
| 27/12/2026 | task/E11.6d-e2e-portal | non jouée | Étape 10 : l'écran suit la demande jusqu'à « Publiée ». `p5-publish-checks.spec.ts` corrigé et joué, OK sur ordinateur et mobile. |
