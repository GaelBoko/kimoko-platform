# 0021 — Clé de données d'organisation et suivi des téléversements (H-32)

- Statut : accepté (06/12/2026)
- Date : 05/12/2026
- Tâche : E3.3 (E3.3a)
- Règles concernées : SEC-05, SEC-07 à SEC-10, DB-07, DB-09, API-09, INV-4, INV-5, **H-32** (nouvelle hypothèse)

## Contexte

Les fichiers `working` et `derivatives` sont chiffrés par la **DEK d'organisation** (SECURITY_MODEL §9.2), mais le pack ne dit pas où cette DEK enveloppée est conservée : `page_key` ne couvre que les pages archivées (E5). Par ailleurs `upload` (DATABASE_DESIGN §7) n'a pas de colonne pour l'état de vérification que `GET /uploads/{id}` doit exposer, y compris quand aucun fichier n'est créé (`hash_mismatch`, `rejected_type`).

## Décision

🟡 **HYPOTHÈSE H-32** : une organisation a **une** DEK d'organisation active, enveloppée par le `KeyProvider` et conservée dans la table `organization_key` (une ligne par organisation : `kek_ref`, `wrapped_dek`, `created_at`). Elle est créée à la première utilisation. La ligne ne change pas ; un changement de KEK (rotation) se fera par un réenveloppement, prévu par une tâche ultérieure (aucune colonne de version à ajouter : `kek_ref` porte la version).

- `organization_key` : RLS `tenant_isolation`, `app_rw` n'a que `SELECT` et `INSERT` (aucune modification ni suppression). Deux créations simultanées : une seule ligne gagne (`ON CONFLICT DO NOTHING`), l'autre relit la ligne gagnante.
- `upload` suit le DDL du pack, plus une colonne `scan_state` (même type et mêmes règles de non-retour que `file_object`, trigger partagé) : écart au DDL à signaler. Un `upload` n'est visible que de son créateur (politique RESTRICTIVE, comme les notifications), en plus de l'isolation d'organisation.
- **Séquence de téléversement** : le navigateur écrit le **clair** dans `working` sous une clé de transit (`working_key`) par URL présignées ; la vérification (E3.3c, `ingestion.verify_upload`, worker `ingest`) lit ce clair, contrôle taille, empreinte et type réel, **réécrit le fichier chiffré** (DEK d'organisation) sous sa clé définitive adressée par contenu, enregistre `file_object` et supprime l'objet de transit. Le clair ne reste donc dans MinIO que le temps de la vérification, dans un bucket sans accès public ni lecture par un autre service.
- **Où vit le flux d'upload** : dans `ingestion`, pas dans `storage`. Les endpoints `/uploads` ont besoin des dépendances d'authentification et de droits d'`identity`, et `storage` (même couche, sans dépendance) ne peut pas l'importer. Le graphe de dépendances de `ARCHITECTURE.md` §5.1 gagne l'arête `ingestion → identity` (et `check_module_boundaries.py`) ; la table `upload` appartient donc à `ingestion`, `storage` garde `file_object`, les clés, l'enveloppe et le port `ObjectStore`. `UploadCompleted` est émis et consommé par `ingestion`. Écart au pack, signalé.
- Types et limites : constantes du domaine (`storage/domain/uploads.py`) tant qu'aucun écran n'ajuste les limites ; elles deviendront des paramètres d'organisation (`organization.settings`) sans changer l'API.

## Options écartées

- **DEK par fichier dans `file_object`** : plus de clés à enveloppeler et à faire tourner, aucun bénéfice : l'effacement cryptographique se fait par page (archive), pas par fichier de travail.
- **Dériver la DEK d'organisation de la KEK sans la stocker** : impossible avec OpenBao transit sans clé dérivée par contexte, et la rotation changerait la clé.
- **Chiffrer côté navigateur** : demanderait de confier une clé au client et empêcherait l'antivirus et la vérification du type.

## Conséquences (code, données, migration, réversibilité)

- Migration `e3_3_private_upload` : `organization_key`, `upload` ; down testé.
- Le fichier en clair existe brièvement dans `working` (transit) ; une purge des téléversements expirés ou abandonnés est à prévoir (E3.3c).
- Remplaçable : changer d'emplacement de la DEK n'affecte que `OrganizationKeys`.
