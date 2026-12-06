# Module `storage`

Objets, empreintes, chiffrement d'enveloppe, clés de page, intégrité, réplication.

Phase 1. Structure : `docs/ARCHITECTURE.md` §6.1 ; façade : `api.py`. Événements émis et consommés : `docs/ARCHITECTURE.md` §4 et §11.

Livré en E3.1 et E3.2 : port `ObjectStore` et adaptateur S3 (`providers/s3.py`, MinIO), clés adressées par contenu (`domain/keys.py`), table `file_object` (`repositories/files.py`) et `FileService.record`. Chiffrement d'enveloppe (`domain/envelope.py`, format dans `docs/storage-format.md`) et fournisseurs de clés `LocalKeyProvider` et `OpenBaoKeyProvider` (E3.2). Téléversement en E3.3.
