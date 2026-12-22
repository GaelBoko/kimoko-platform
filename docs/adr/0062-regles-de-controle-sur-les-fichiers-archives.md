# 0062 — Règles de contrôle exécutées sur le contenu archivé, avant la copie publique

- Statut : proposé
- Date : 22/12/2026
- Tâche : E10.3c
- Règles concernées : INV-8, INV-11, DB-17, DB-27 ; ARCH-01

## Contexte

Le dossier décrit des règles de contrôle qui portent sur la copie publique (antivirus, formats, métadonnées cachées), alors que cette copie n'existe qu'à partir d'E11 (publisher). Sans règle exécutée avant, aucune demande ne peut devenir `ready` (INV-11). Option retenue par Gael : exécuter les règles en E10 sur le **contenu archivé du périmètre**, et que le publisher revérifie sur la copie générée en E11.

## Décision

1. **E10.3c1** : `security.antivirus` lit l'état d'analyse de chaque fichier du périmètre (blocs et PDF/A des pages), posé par ClamAV à l'entrée ; un fichier non `clean` n'est jamais publié (infecté : `failed`, rejet définitif ; pas encore analysé : `uncertain`). `privacy.pii` lit le texte des blocs retenus (saisi ou reconnu) avec des reconnaisseurs **locaux** (e-mail, IBAN valide, téléphone) : confiance haute `failed`, moyenne `uncertain`. `quality.legibility` (avertissement) signale une page vide ou un texte reconnu sous le seuil de la règle (0,5 par défaut, paramétrable). Les détails ne contiennent que des types, des scores et des compteurs (DB-17).
2. **E10.3c2** (à suivre) : `integrity.hash` (recalcul des empreintes, par la vérification de scellé d'E5.8), `security.formats` et `hidden_metadata.strip` sur les fichiers déchiffrés. Elles restent `skipped` d'ici là (ADR 0060).
3. Les noms de personnes (reconnaissance d'entités, Presidio et spaCy `fr_core_news_lg`) ne sont **pas** ajoutés ici : dépendance lourde à justifier par un ADR propre.
4. Arête `publication → ingestion` ajoutée au graphe (lecture du texte reconnu, `page_text`). `ingestion` est une couche inférieure à `publication` : aucun cycle.
5. Le publisher (E11) rejoue les règles qui portent sur la copie (formats, métadonnées, empreintes) sur le fichier généré.

## Options écartées

- Reporter ces règles à E11 : aucune demande `ready` avant E11, E10 sans démonstration P5.
- Ajouter Presidio et spaCy maintenant : dépendance et modèles lourds, hors de la tâche.

## Conséquences (code, données, migration, réversibilité)

Façades `documents.api.read_block_texts` et `ingestion.api.read_recognized_texts`, `CatalogBlock.file_id`, `CatalogPage.archival_file_id`. Aucune migration. Réversible règle par règle (`skipped` de nouveau).
