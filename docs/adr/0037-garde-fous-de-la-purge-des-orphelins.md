# 0037 — Garde-fous de la purge des orphelins

- Statut : proposé
- Date : 11/12/2026
- Tâche : E5.7a
- Règles concernées : INV-1, INV-6, DEP-11 ; complète l'[ADR 0028](0028-verrou-par-defaut-de-l-archive-et-purge-des-orphelins.md)

## Contexte

`storage.orphan_sweep` supprime les objets de `archive` qu'aucune ligne `file_object` ne référence. Si la base est restaurée à un instant antérieur, les pages scellées depuis n'ont plus de ligne : la purge les détruirait. Les documents ne couvrent pas ce cas.

## Décision

1. **Désactivée par défaut.** La tâche ne fait rien sans `ORPHAN_SWEEP_ENABLED=true`. La procédure de restauration impose de la couper (`DEPLOYMENT.md` §16.4).
2. **Limite par passage.** Plus de 100 versions orphelines : rien n'est supprimé, la tâche échoue et l'écrit dans les journaux (`orphan_sweep_aborted`).
3. **Reconnaissance stricte.** Seules les clés `{org}/{document}/{page}/{rôle}/{sha256}.{ext}` d'une organisation connue sont examinées. Une clé référencée n'est jamais touchée, anciennes versions comprises.
4. **Compte minimal.** `svc-orphan-sweeper` peut lister et supprimer dans `archive`, avec contournement de la rétention ; il ne peut ni lire ni écrire un objet, ni accéder aux autres buckets. MinIO exige `s3:DeleteObject` en plus de `s3:DeleteObjectVersion`.

## Options écartées

- Activer par défaut : une restauration oubliée suffirait à détruire des pages.
- Limite en pourcentage : sur une petite archive, quelques pages perdues resteraient sous le seuil comme au-dessus.

## Conséquences (code, données, migration, réversibilité)

- Aucune migration. Tant que la tâche est désactivée, les orphelins s'accumulent sans risque.
- Au-delà de 100 orphelins légitimes, une intervention est nécessaire ; il n'existe pas encore de commande pour forcer un passage.
- La limite ne protège pas une restauration qui ne ferait perdre que quelques objets : le point 1 reste la protection principale.
- L'alerte sur l'échec de la tâche sera branchée avec la supervision (E13, E15.4).
