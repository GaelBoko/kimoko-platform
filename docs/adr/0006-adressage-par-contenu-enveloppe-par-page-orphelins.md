# 0006 — Adressage par contenu, enveloppe par page, effacement cryptographique, orphelins

- Statut : accepté (06/12/2026) ; point 4 remplacé par [0028](0028-verrou-par-defaut-de-l-archive-et-purge-des-orphelins.md)
- Date : 06/12/2026
- Tâche : E3.7
- Règles concernées : INV-1, INV-3, INV-6, SEC-05, DB-06, DB-07, H-02, H-32 (ADR 0021), ADR 0022

## Contexte

E3 a livré le stockage chiffré (`ObjectStore`, conteneur KMKE, `FileService`, `fixity_check`). Quatre choix y sont déjà inscrits dans le code ; E5 (archivage), E5.7 (balayage des orphelins) et le retrait H-02 vont s'appuyer dessus. Cet ADR les fige, y compris les zones où le pack laissait une ambiguïté.

## Décision

**1. Adressage par contenu.** Une clé d'objet est `{org}[/{document}/{page}]/{role}/{sha256}.{ext}` (`content_key`). Le SHA-256 est celui du **clair** (SECURITY_MODEL §9.4). L'écriture est **unique** (`If-None-Match: *`) : réécrire le même contenu sous la même clé est sans effet (`ObjectExistsError`, absorbé), ce qui rend les reprises idempotentes. Le préfixe commence par l'organisation : **pas de déduplication entre organisations** (elle révélerait à l'une qu'un fichier existe chez l'autre). La clé d'objet fait partie des données authentifiées du chiffrement (`object_context`) : un objet recopié sous une autre clé ne se déchiffre plus. Conséquence : le chiffré d'un même clair diffère d'une écriture à l'autre ; seul le clair est comparable (`fixity_check`, E3.6).

**2. Enveloppe par niveau de clé.** `working` et `derivatives` : DEK d'**organisation** (ADR 0021, `organization_key`). `archive` : DEK **par page** (`page_key.wrapped_dek`, enveloppée par la KEK de l'organisation), imposé par `ck_file_object_archive_encryption`. Conteneur unique KMKE v1 (`docs/storage-format.md`) ; le fournisseur de clés (OpenBao ou local) reste derrière `KeyProvider`.

**3. Effacement cryptographique (H-02).** Il se fait en supprimant `page_key.wrapped_dek` (transition unique `wrapped_dek → NULL`, `shredded_at`, `shredded_by`), avec l'entrée `PAGE_CRYPTO_SHREDDED`, uniquement sur motif légal ou donnée personnelle, **irréversible**. L'objet `archive` reste en place (jamais de suppression physique, INV-1) mais devient illisible, copies de sauvegarde comprises. Ce qui dérive de la page et vit sous la DEK d'**organisation** (texte OCR, miniatures, versions légères, entrées d'index) n'est pas rendu illisible par cette opération : le service de retrait **supprime explicitement** ces dérivés (bucket `derivatives`, suppression permise) et leurs lignes d'index dans la même opération ; leurs sauvegardes ne sont pas couvertes et suivent la rétention des sauvegardes (à documenter dans le runbook de retrait, E13).

**4. Orphelins.** Un orphelin est un objet de `archive` qui n'a **aucune** ligne `file_object` après 24 h (écrit, puis la transaction de base a échoué). Pour qu'il reste supprimable sans contourner Object Lock : l'archivage écrit l'objet **sans rétention**, enregistre `file_object` dans la transaction, **puis** pose la rétention GOVERNANCE (`set_retention`, DEP-11) ; un objet sans ligne n'a donc jamais de rétention. `storage.orphan_sweep` (quotidienne, file `fixity`) utilise le **compte de service dédié** `s3_orphan_sweeper` (seul à pouvoir supprimer dans `archive`, jamais sur un objet sous rétention ni référencé), liste les objets de plus de 24 h, vérifie l'absence de ligne puis supprime et journalise (opération `ORPHAN_PURGED` à ajouter au catalogue en E5.7, identifiants seulement). Dans `working`, le transit en clair d'un téléversement est purgé par `ingestion.cleanup_uploads` (E3.3c).

## Options écartées

- Adressage par identifiant aléatoire : perd l'idempotence des reprises et la vérification par la clé.
- Déduplication globale par empreinte : fuite d'existence entre organisations.
- Un seul niveau de clé (DEK d'organisation pour l'archive) : impossible d'effacer une page sans effacer toute l'organisation.
- Rétention posée à l'écriture : les orphelins ne pourraient être supprimés qu'en contournant le verrou.

## Conséquences (code, données, migration, réversibilité)

- Aucune migration ni code nouveau dans cette tâche : l'ADR documente `content_key`, `object_context`, `organization_key`, `file_object` et `fixity_check` (E3) et fixe le contrat de `page_key`, `PageWithdrawalService` et `storage.orphan_sweep` (E5, E5.7).
- E5 doit écrire sans rétention puis poser la rétention après le commit (l'actuel `put_stream(retain_until=…)` reste utilisable pour les objets sans orphelin possible, par exemple un manifeste écrit après le commit).
- À reprendre dans `docs/runbooks/` (retrait, restauration) avec E13.
- Réversibilité : les clés d'objet et le conteneur sont des formats de données : tout changement passe par une version du conteneur et une migration d'objets, pas par une modification silencieuse.
