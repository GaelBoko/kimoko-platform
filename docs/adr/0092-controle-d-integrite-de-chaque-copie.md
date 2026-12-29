# 0092 — Contrôle d'intégrité quotidien de chaque copie et alerte

- Statut : accepté
- Date : 28/12/2026
- Tâche : E13.2a (E13.2b suivra : permission `fixity.read` et rapports)
- Règles concernées : INV-1, INV-5, INV-6, INV-11 ; DB-06 ; H-02 ; ADR 0006, 0028, 0037, 0039

## Contexte

`SECURITY_MODEL.md` §10 et `DEPLOYMENT.md` §11.2 demandent que 100 % des objets `archive` soient vérifiés sur chaque copie au moins tous les 30 jours, et qu'un échec déclenche une alerte. En E13.2, le code fournissait déjà :

- la vérification d'un objet (`FixityService`, E3.6), avec la table `fixity_check`, le journal et l'évènement `FixityFailed` ;
- la vérification d'une page à la demande (`SealVerification`, E5.8, ADR 0039).

Il manquait :

- le balayage quotidien ;
- l'alerte : aucun handler ne consommait `FixityFailed` ;
- la lecture d'une autre copie que la principale.

Deux contraintes s'ajoutent :

- les objets de l'archive sont chiffrés par la clé de leur page (`page_dek`), donc la vérification passe par `archiving`, qui détient cette clé ;
- aucune réplique n'existe encore : la réplication MinIO arrive avec E13.3.

Gael a validé les choix recommandés du plan E13.2 le 28/12/2026.

## Décision

1. **Copies vérifiées** : la principale, plus la réplique si elle est configurée (`KIMOKO_STORAGE_BUCKET_ARCHIVE_REPLICA`). La copie hors site (restic) passe à E13.3. Le scénario « altérer la réplique » ne sera complet qu'avec la vraie réplication.
2. **Accès à la réplique** : un compte MinIO dédié, `svc-fixity-reader`, avec `s3:GetObject` seul sur le bucket de la réplique (`infra/minio/policies/svc-fixity-reader.json`). `svc-private` n'y a aucun droit. La réplique garde les clés d'objet de la principale ; le contexte de chiffrement (`object_context`) reste celui de l'objet principal.
3. **Emplacement du code** :
   - la vérification par page est dans `archiving` (`SealVerification.sweep`, `ArchiveFixitySweep`) ;
   - la tâche `storage.fixity_sweep` est dans `admin/tasks.py`, sur le modèle de `storage.orphan_sweep`, car elle parcourt les organisations ;
   - `FixityService` et `SealVerification` reçoivent la copie à leur construction (`copy_location`, `primary` par défaut).
4. **Comparaison base ↔ manifeste** : sur la copie principale seulement. Sur la réplique, seuls les objets sont hachés de nouveau.
5. **Lot quotidien** : pour chaque organisation et chaque copie, `ceil(N/30)` pages archivées, N étant le nombre de pages archivées de l'organisation. Les pages vérifiées le moins récemment sur cette copie passent d'abord ; celles jamais vérifiées passent avant toutes les autres. La date d'une page est celle de son manifeste, vérifié avec les autres fichiers à chaque passage.
6. **Une transaction par page**, sous le verrou de vérification de la page (`seal.lock_verification`) : un balayage et une vérification demandée ne calculent jamais la même page en même temps. Chaque fichier donne une ligne `fixity_check` et une entrée de journal. Un fichier `missing`, `unreadable` ou `mismatch` émet `FixityFailed` ; un `error` est enregistré mais n'est jamais un succès (INV-11). Une page dont la vérification lève une exception est journalisée techniquement et comptée ; les pages suivantes sont vérifiées.
7. **Pages retirées sautées** : elles ne sont pas listées (`documents.list_archived_page_ids`), et une page retirée nommée explicitement est comptée `skipped`. Il n'y a plus rien de scellé à comparer, parfois plus de clé (effacement cryptographique, H-02).
8. **Tâche planifiée** : tous les jours à 03:00 UTC, file `fixity`, verrou `storage.fixity_sweep`. Elle est activée par défaut ; `FIXITY_SWEEP_ENABLED=false` la coupe. Contrairement à `storage.orphan_sweep`, elle ne supprime rien et peut rester active après une restauration.
9. **Alerte** : le handler `admin.on_fixity_failed` (file `default`) fait deux choses :
   - il envoie la notification `fixity_failed` à chaque `org_admin` et `archivist` actif de l'organisation (objet `file_object`, paramètre `copy_location`). La copie par e-mail est active par défaut ; l'organisation peut la couper (H-31) ;
   - il écrit une ligne `error` `fixity_alert` dans le journal technique, pour Loki et Alertmanager.

   L'alerte ne porte que des identifiants et le nom de la copie. Pas de métrique Prometheus pour l'instant.
10. **Vérification ciblée** : nouvelle commande `kimoko storage fixity-sweep --org <slug> [--copy primary|replica] [--page <id> | --all]`. Sans `--page` ni `--all`, elle traite le lot du jour. Code de sortie : 1 si une page n'est pas intacte, 2 pour une erreur de configuration. `verify-file` ne change pas.
11. **Aucune migration** : `fixity_check.copy_location` accepte déjà `primary`, `replica` et `offsite`. Pas d'index supplémentaire au pilote. La lecture du dernier contrôle d'un fichier filtre désormais sur la copie : l'intégrité affichée d'une page est celle de la copie principale.

## Options écartées

- **Vérifier objet par objet dans `storage`** : impossible pour l'archive, car `storage` n'a pas la clé de la page.
- **Lire la réplique avec `svc-private`** : un compte qui écrit dans l'archive principale n'a pas à atteindre la réplique. Une erreur ou une compromission toucherait alors les deux copies.
- **Désactiver la tâche par défaut**, comme les purges : elle ne fait que lire, et le contrôle d'intégrité est une garantie, pas une option.
- **Notifier tous les membres** : l'alerte concerne l'exploitation des fonds. Elle va aux rôles qui en ont la charge.

## Conséquences

- Code : `storage` (copie paramétrable, `replica_store`, `last_checked`), `archiving` (`sweep`, `ArchiveFixitySweep`, `seal.manifest_files`), `admin` (tâche, handler, notification `fixity_failed`), `identity` (`members_with_roles`), commande `kimoko storage fixity-sweep`.
- Configuration : `FIXITY_SWEEP_ENABLED`, `KIMOKO_STORAGE_BUCKET_ARCHIVE_REPLICA`, `S3_REPLICA_ENDPOINT`, `S3_FIXITY_READER_ACCESS_KEY_FILE`, `S3_FIXITY_READER_SECRET_KEY_FILE` (worker-default). `infra/minio/init.sh` crée `svc-fixity-reader` seulement si un bucket de réplique est nommé. Les secrets de ce compte et la composition de production sont à câbler avec E13.3.
- Données : aucune migration ; des lignes `fixity_check` de copie `replica` apparaissent dès qu'une réplique est configurée.
- Réversibilité : couper la tâche (`FIXITY_SWEEP_ENABLED=false`) ou vider le bucket de réplique suffit. Les lignes écrites restent, comme tout contrôle.
- Suite : E13.2b ajoute la permission `fixity.read` et `GET /admin/fixity-reports` (couverture à 30 jours par copie), calculés depuis `fixity_check`.

## E13.2b (réalisé)

- Permission `fixity.read` (archiviste, administrateur d'organisation ; matrice §5.3 : 34 permissions). Le test de matrice passe de 33 à 34 lignes ; aucune cellule n'est affaiblie.
- `GET /admin/fixity-reports` : liste de `fixity_check` de l'organisation, du plus récent au plus ancien (curseur `(checked_at, id)` lié aux filtres `from` et `outcome`), et couverture à 30 jours par copie (fichiers distincts vérifiés, fichiers en échec, dernière vérification, sur les fichiers du bucket `archive`). Aucune nouvelle table, aucune migration ; la copie `primary` figure toujours dans la couverture.
- La réponse ne contient ni empreinte observée, ni clé d'objet, ni contenu : test canari dans `test_fixity_reports_api.py`.
