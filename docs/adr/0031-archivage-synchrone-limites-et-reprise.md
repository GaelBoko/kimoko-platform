# 0031 — Archivage synchrone : taille limitée, reprise après échec, précisions

- Statut : accepté (08/12/2026) ; point 1 (500 Mio) remplacé par 0034
- Date : 08/12/2026
- Tâche : E5.1, E5.4
- Règles concernées : INV-1, INV-2, R5, R7

## Contexte

Le contrat d'archivage est synchrone : les fichiers de la page sont rechiffrés pendant la requête, document verrouillé. Par ailleurs, après une transaction annulée, un nouvel essai retrouverait sous la même clé d'objet un contenu chiffré avec une clé de page jamais enregistrée, donc illisible.

## Décision

1. Le total des fichiers d'une page à archiver est limité à **500 Mio** (réglable) ; au-delà, l'archivage est refusé avec un code d'erreur dédié. Valeur à revoir après mesure.
2. L'écriture dans `archive` se fait **sous le verrou du document** ; un objet qu'aucune ligne `file_object` ne référence est **remplacé** (nouvelle version du bucket), jamais réutilisé.
3. Un brouillon qui n'est pas le premier peut être archivé : il prend le numéro suivant.
4. L'empreinte de chaque preuve de consentement entre dans le manifeste ; le fichier reste à sa place jusqu'à E10.
5. L'archivage d'une page d'erratum journalise `PAGE_ERRATUM_ADDED` ; l'endpoint d'erratum reste en E8.

## Options écartées

- **Archivage asynchrone** : change le contrat d'API.
- **Enregistrer la clé de page avant d'écrire les objets** : une clé resterait attachée à un brouillon, qui doit rester supprimable.

## Conséquences (code, données, migration, réversibilité)

- Les versions remplacées non référencées sont des orphelins (ADR 0028).
- Nouveau code d'erreur à ajouter à `API_SPECIFICATION.md` en E5.4.
- Le plafond est un réglage ; le relever ne demande aucune migration.
