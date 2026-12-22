# 0063 — Contrôles sur les fichiers déchiffrés : empreintes, formats, métadonnées cachées

- Statut : proposé
- Date : 22/12/2026
- Tâche : E10.3c2
- Règles concernées : INV-1, INV-11, DB-17, DB-27 ; ADR 0062 (suite), 0039

## Contexte

Les règles `integrity.hash`, `security.formats` et `hidden_metadata.strip` restaient `skipped` (ADR 0060, 0062) : aucune demande ne pouvait devenir prête. Elles lisent les fichiers archivés, chiffrés par la clé de leur page. Le dossier place les deux dernières sur la **copie** publique, qui n'existe qu'en E11.

## Décision

1. **Où.** Les handlers `publication.on_authorized` et `publication.on_recheck_requested` tournent sur `default`, donc sur `worker-default`, qui détient le magasin privé et le service de clés. Ils construisent `SealVerification` (archiving) et le passent à la campagne (`examiner`). Sans réglages (`settings` absents), les trois règles répondent `skipped` : jamais un succès (INV-11).
2. **`integrity.hash`** : `SealVerification.examine`, **en lecture seule** (ni `fixity_check`, ni journal, ni évènement). Il recalcule l'empreinte de chaque fichier de chaque page du périmètre et compare le manifeste à ce que la base détient. Écart d'empreinte, objet absent, conteneur illisible, manifeste en désaccord : `failed` (la demande reste corrigeable, pas de rejet définitif). Erreur technique de lecture ou page sans scellé : `error`.
3. **`security.formats`** : le type réel (octets magiques) doit être autorisé et de la même famille que le type enregistré ; un PDF ne contient ni JavaScript, ni action de lancement ou d'ouverture, ni action supplémentaire, ni formulaire, ni média riche (`pypdf`). Contenu actif ou type refusé : `failed`. Fichier non lu : `error`. PDF illisible ou chiffré : `uncertain`.
4. **`hidden_metadata.strip`** : le fichier archivé garde ses métadonnées (INV-1) ; le publisher les retirera de la copie (E11) et rejouera la règle sur elle. En E10 la règle **détecte** ce qui peut désigner une personne ou un lieu : EXIF (auteur, appareil, GPS), XMP, IPTC, commentaires et texte des images ; auteur, mots-clés, propriétés personnalisées, annotations, pièces jointes des PDF. Les propriétés posées par le producteur (titre, dates, logiciel, XMP du PDF/A) ne sont pas signalées. Un fichier qui en porte : `uncertain`, jusqu'à la levée humaine (E10.4). Les pièces jointes du PDF/A d'une page (les PDF des blocs, PDF/A-3b) sont son contenu : non signalées sur le rôle `archival_rendition`. L'audio n'est pas inspecté : `skipped` (`NOT_AVAILABLE`).
5. **Détails** : types, genres et compteurs seulement (DB-17). Un fichier de plus de 50 Mio n'est pas lu : `error`.
6. **Dépendances de modules** : `publication → archiving` (façade `archiving.api`) et `publication → storage` ; `archiving` est une couche inférieure : aucun cycle, aucune nouvelle couche.

## Options écartées

- Lire le dernier `fixity_check` : `never_checked` donne un `uncertain` permanent pour toute page jamais vérifiée.
- Enregistrer un `fixity_check` à chaque campagne : écritures et journal à chaque contrôle, ce n'est pas la fonction de la campagne.
- `hidden_metadata.strip` à `passed` avec un compteur : affaiblit INV-11 (le publisher peut échouer à retirer).
- exiftool, mat2, qpdf : absents de l'image de `worker-default` ; à voir en E11 pour *retirer*, pas pour détecter.

## Conséquences (code, données, migration, réversibilité)

Aucune migration. `SealVerification.examine` (archiving), `domain/inspection.py` et trois règles (publication). Une photo avec EXIF bloque la demande jusqu'à la levée humaine : c'est le comportement prudent voulu, à mesurer au pilote. Réversible.
