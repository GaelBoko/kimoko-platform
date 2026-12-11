# 0036 — Archivage groupé : reprise, ordre et paramètre

- Statut : proposé
- Date : 11/12/2026
- Tâche : E5.6
- Règles concernées : H-07, API-13, INV-1, INV-2

## Contexte

L'archivage groupé enchaîne une transaction par page (H-07). Trois points ne sont pas fixés par les documents : ce que devient un lot interrompu, ce que veut dire « dans l'ordre d'affichage des brouillons », et la réponse quand l'organisation a désactivé l'archivage groupé.

## Décision

1. **Reprise.** La réponse idempotente n'est enregistrée qu'à la fin du lot. Quand le lot est renvoyé, une page déjà scellée est rapportée `archived` seulement si elle l'a été par la même personne, à partir de l'aperçu que désigne son jeton, et si ce jeton est encore valide. Sinon elle est `failed` avec `PAGE_SEALED`.
2. **Ordre.** La sélection suit l'ordre de l'écran (pages archivées par numéro, puis brouillons par position). Elle peut sauter des brouillons, sans les intervertir ni répéter une page.
3. **Paramètre.** `archiving.allow_bulk_archive` à autre chose que `true` refuse le lot entier avec `403 FORBIDDEN_ACTION`. Absent, il vaut `true`. L'archivage page par page reste possible.

## Options écartées

- Enregistrer la clé d'idempotence au début : une clé sans réponse bloquerait la reprise.
- S'arrêter sur la première page déjà archivée : l'utilisateur devrait recomposer le lot après chaque coupure.
- Exiger des brouillons contigus : l'archivage page par page ne l'exige pas.

## Conséquences (code, données, migration, réversibilité)

Aucune migration. La règle d'ordre et le nom du paramètre sont dans `archiving/domain/bulk.py`, la reprise dans `archiving/services/bulk.py`. Un jeton dure 15 minutes : au-delà, la reprise rapporte `PAGE_SEALED` et l'utilisateur relance le lot sans les pages déjà archivées.
