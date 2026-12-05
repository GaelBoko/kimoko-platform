# Module `storage`

Objets, empreintes, chiffrement d'enveloppe, clés de page, intégrité, réplication.

Phase 1. Structure : `docs/ARCHITECTURE.md` §6.1 ; façade : `api.py`. Événements émis et consommés : `docs/ARCHITECTURE.md` §4 et §11.

Livré en E3.1 : port `ObjectStore` et adaptateur S3 (`providers/s3.py`, MinIO), clés adressées par contenu (`domain/keys.py`), table `file_object` (`repositories/files.py`) et `FileService.record`. Chiffrement d'enveloppe en E3.2, téléversement en E3.3.
