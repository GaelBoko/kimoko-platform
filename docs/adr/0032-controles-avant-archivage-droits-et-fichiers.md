# 0032 — Contrôles avant archivage : consentements, fichiers, contenu

- Statut : proposé
- Date : 09/12/2026
- Tâche : E5.1
- Règles concernées : R5, INV-11, INV-12, DOM-10, `DOMAIN_MODEL.md` §8.3 et §9.5

## Contexte

`DOMAIN_MODEL.md` §8.3 et §9.5 listent les sept contrôles mais laissent plusieurs points ouverts : quel consentement suffit pour quelle sensibilité, ce que vaut un consentement de la page entière, comment traiter une analyse antivirus encore en cours, et ce qu'est « un bloc » quand un texte est vide.

## Décision

🟡 **HYPOTHÈSE H-37** — les lectures les plus restrictives :

1. **Consentement d'une personne** (`identifiable_person`) : un consentement valide (ni révoqué ni expiré) dont le sujet est une personne, attaché au bloc **ou à la page**. Le type (`image_rights`, `personal_data`…) et la portée n'importent pas à l'archivage ; la publication, elle, exigera `archive_and_publish` (E10).
2. **Savoir communautaire** (`community_knowledge`) : un consentement valide dont le sujet est une communauté, **avec pièce justificative**, attaché au bloc ou à la page.
3. **Savoir sacré** (`sacred`) : la demande « à la demande de la communauté » **et** un consentement valide `community_fpic` de portée **exactement** `archive_only`, avec preuve, attaché **au bloc lui-même** (un consentement de la page ne suffit pas). Une portée plus large est refusée : elle contredirait INV-12.
4. **Fichiers** : seul `clean` réussit. `pending` et `scanning` donnent `uncertain` (on peut réessayer, INV-11) ; `infected`, `hash_mismatch`, `rejected_type` ou un type sans rapport avec le bloc donnent `failed` ; un fichier que le service n'a pas pu décrire donne `error`. Un refus l'emporte sur un doute, qui l'emporte sur une erreur de lecture.
5. **Contenu** : un bloc texte vide (espaces seulement) ne compte pas comme contenu ; un bloc fichier compte. La page doit contenir au moins un contenu.
6. **Date** : « Non datée » est une réponse valide et c'est la valeur par défaut ; le contrôle n'échoue que si une précision est donnée sans date (ou si la précision est inconnue : `error`).
7. La validité d'un consentement est décidée par le service, qui possède l'horloge ; le domaine reçoit un indicateur.

## Options écartées

- **Consentement de page valable pour un savoir sacré** : une personne pourrait sceller un contenu sacré sans avoir pensé à lui.
- **Analyse en cours = échec** : l'auteur croirait sa page refusée alors qu'il suffit d'attendre.
- **Imposer une date explicite** : le modèle n'a qu'une valeur `undated` par défaut, sans état « jamais renseignée » ; l'écran devra inviter à choisir (E5.9).

## Conséquences (code, données, migration, réversibilité)

- `archiving.domain.prechecks` ; aucune migration. Un seul endroit à changer si une règle s'assouplit.
- `CheckOutcome` est défini dans `archiving` ; E10 (contrôles de publication) le reprendra, ou le déplacera dans `core` sans changer ses valeurs.
- Le contrôle `pdfa_valid` n'est pas ici : il vient du validateur (E5.3) et s'ajoute à la liste ; `can_archive` exige `passed` pour tous.
