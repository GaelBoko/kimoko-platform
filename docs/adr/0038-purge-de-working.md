# 0038 — Purge des fichiers inutilisés de `working`

- Statut : proposé
- Date : 11/12/2026
- Tâche : E5.7b
- Règles concernées : INV-1, INV-6 ; complète les ADR [0033](0033-apercu-d-archivage-jeton-lien-et-plafond.md) (point 7) et [0035](0035-noyau-du-scellement-manifeste-et-cle-de-page.md) (point 5)

## Contexte

`working` garde des objets que plus rien n'utilise : aperçus d'archivage non confirmés, copies de travail d'une page désormais scellée, fichiers d'un bloc ou d'un brouillon supprimé. Aucun document ne fixait quand les supprimer. Les délais, la désactivation par défaut et la limite ont été validés par Gael le 11/12/2026.

## Décision

1. **Ce qui part** : un objet de `working` que ne référence aucun bloc, aucune page ni aucun consentement (révoqué compris).

   | Rôle | Délai |
   |---|---|
   | `archival_rendition` (aperçu) | 24 h après son enregistrement |
   | `block_file`, `consent_proof` | 7 jours après son enregistrement **et** son dernier envoi |

   Les autres rôles ne sont jamais purgés (les imports relèvent d'E6).
2. **La ligne `file_object` reste** ; `purged_at` dit que l'objet n'existe plus. Renvoyer le même contenu réécrit l'objet et efface `purged_at`.
3. **Pas de croisement avec un attachement** : attacher un fichier verrouille sa ligne en partage, la purge la verrouille en exclusivité puis revérifie. Un fichier purgé répond `UNKNOWN_FILE`. Le trigger `trg_file_object_purge` refuse en plus de purger un fichier référencé.
4. **Désactivée par défaut** (`WORKING_PURGE_ENABLED`) ; au plus 500 fichiers par passage, le reste au suivant.
5. Chaque suppression est journalisée (`WORKING_FILE_PURGED`, rôle du fichier seulement).

## Options écartées

- **Règle de cycle de vie MinIO** : elle ne sait pas si un bloc référence encore l'objet.
- **Supprimer la ligne `file_object`** : le rôle applicatif n'en a pas le droit, et les envois la référencent.
- **Abandonner le passage au-delà d'une limite**, comme pour les orphelins : un gros arriéré est normal ici.

## Conséquences (code, données, migration, réversibilité)

- Migration `e5_7b_private_working_purge` (colonne, contrainte, index, trigger, droit), réversible. Les objets supprimés ne reviennent pas.
- La tâche `storage.working_purge` est portée par `ingestion`, qui peut interroger `documents` ; `storage` ne connaît que le port `FileUse`.
- Un fichier détaché d'un bloc plus de 7 jours après son envoi part au passage suivant : il faut le renvoyer pour le réutiliser.
- Toute future table qui référence un fichier de `working` doit être ajoutée à `referenced_files` et au trigger.
