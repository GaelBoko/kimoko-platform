# 0028 — Verrou par défaut de l'archive et purge des orphelins

- Statut : accepté (08/12/2026)
- Date : 08/12/2026
- Tâche : E5 (plan), mise en œuvre E5.4b et E5.7
- Règles concernées : INV-1, SEC-05, DEP-11 ; remplace le point 4 de l'[ADR 0006](0006-adressage-par-contenu-enveloppe-par-page-orphelins.md)

## Contexte

L'ADR 0006 (point 4) suppose qu'un objet écrit sans rétention n'est pas verrouillé : un orphelin resterait supprimable sans contourner Object Lock. Or le bucket `archive` porte une rétention **par défaut** GOVERNANCE de 100 ans (`infra/minio/init.sh`) : tout objet est verrouillé dès son écriture. La prémisse est fausse.

## Décision

1. La rétention par défaut du bucket `archive` est **conservée** : aucun objet n'y est jamais sans protection, même une fraction de seconde.
2. L'archivage n'a plus besoin de poser la rétention après le commit.
3. `storage.orphan_sweep` utilise un compte de service dédié, `svc-orphan-sweeper`, seul à disposer de `s3:BypassGovernanceRetention`, comme le prévoient `DEPLOYMENT.md` et `ARCHITECTURE.md`. Son secret n'est monté que dans `worker-default`.
4. Il ne supprime qu'un objet de plus de 24 h qu'**aucune** ligne `file_object` ne référence, et journalise chaque suppression (`ORPHAN_PURGED`).

Les points 1 à 3 de l'ADR 0006 restent en vigueur.

## Options écartées

- **Retirer la rétention par défaut** : aucun compte de contournement, mais un objet resterait non protégé si le processus tombait avant la pose de la rétention.

## Conséquences (code, données, migration, réversibilité)

- E5.7 crée le compte, sa politique et ses secrets de développement ; les tests prouvent qu'un objet référencé n'est jamais purgé.
- Le compte de purge est puissant : une erreur dans la vérification des références détruirait une page scellée. La vérification est faite organisation par organisation, sous RLS, et un doute (erreur de lecture, préfixe inconnu) interdit la suppression.
- Réversibilité : retirer le compte laisse seulement les orphelins en place.
