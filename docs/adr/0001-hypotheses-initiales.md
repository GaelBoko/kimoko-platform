# 0001 — Hypothèses initiales H-01 à H-24

- Statut : accepté (par Gael le 01/12/2026 ; H-14 déjà acceptée, voir ADR 0002)
- Date : 30/11/2026
- Tâche : E0.5
- Règles concernées : H-01 à H-24 ; INV-1, INV-3, INV-7, INV-12 ; R3, R7, R14–R18, R21

## Contexte

Le document global laisse ouvertes cinq incohérences (§7.1) et plusieurs questions (§7.2). Pour que l'implémentation avance sans choix silencieux, le dossier technique (`docs/dossier-technique.md` §1) fixe une valeur par défaut pour chacune, marquée 🟡. Le dossier demande de les reporter dans cet ADR au premier commit.

## Décision

Les hypothèses ci-dessous sont implémentées **telles qu'écrites** et **isolées** à l'endroit indiqué, pour qu'un changement de décision n'impose pas de refonte (`CLAUDE.md` §4). Le texte de référence complet de chaque hypothèse est dans le dossier technique ; ce tableau en est le résumé.

| ID | Sujet | Valeur retenue | Isolée dans |
|---|---|---|---|
| H-01 | Niveaux de validation | `proposed`, `under_review`, `validated`, `contested`, `rejected`. « Réfuté » est un état du cycle d'une idée (`refuted`), pas un niveau. Transitions en données. | Enum `validation_level` + table `validation_transition_rule` |
| H-02 | Retrait d'une page archivée | Oui, sans suppression silencieuse : état `withdrawn` pour motif légal, données personnelles ou savoir sacré ; double validation (administrateur + archiviste ou DPO) ; numéro réservé ; mention « Page retirée » visible ; empreinte et journal conservés ; contenu en quarantaine ; destruction éventuelle par effacement cryptographique | `archiving` → `PageWithdrawalService`, table `page_withdrawal`, état `withdrawn` de `page_state` |
| H-03 | Pages ajoutées après une autorisation « document entier » | Publiées sans nouvelle validation si tous les contrôles bloquants sont `passed` ; sinon `needs_correction` et auteur notifié ; désactivable (`include_future_pages = false`) | Paramètre `publication.auto_publish_future_pages` (défaut `true`) + `publication.workflows.future_pages` |
| H-04 | Sources externes de la veille | Aucune en phases 1 et 2 ; en phase 3, métadonnées et liens seulement, depuis des sources à licence ouverte déclarée | Module `watch`, table `external_source_connector` (`license` obligatoire) |
| H-05 | Visiteurs et immersion | Phase 2 : mode individuel, lecture seule, contenu publié uniquement, quota IA ; pas d'immersion collaborative | Rôle `visitor` + politique `immersion.visitor_mode` ; index public seulement |
| H-06 | Page d'erratum | Oui : page normale avec `corrects_page_id` ; renvoi calculé sur la page corrigée | `page.corrects_page_id` |
| H-07 | Ordre des pages et chapitres | Réordonnancement des pages en construction, après la dernière archivée ; numéro définitif à l'archivage ; pas de chapitres (`section_label` libre) ; archivage groupé = une transaction par page | `documents`, `archiving` |
| H-08 | Contributeur invité | Oui en phase 1 ; seul l'auteur archive et scelle (ou un administrateur pour un fonds institutionnel) | Rôle `guest_contributor` via `document_member` |
| H-09 | Niveaux entre privé et public | Non en phase 1 ; colonne `audience` (`org`, `public`) extensible | Colonne `audience` |
| H-10 | Suite d'un document scellé | Oui : lien « Suite de… / Suite : … » | `document.continues_document_id` |
| H-11 | Consentements côté public | Déclaration obligatoire pour toute personne identifiable ; pièce justificative obligatoire pour les savoirs communautaires ; `sacred` jamais publiable | Contrôle bloquant `consent` |
| H-12 | Modération du portail | Signalement public vers la file de l'organisation émettrice ; l'exploitant peut suspendre une publication sans accès au contenu privé | `pub.incoming_report`, `publication_report` (ADR 0007) |
| H-13 | Livrables d'immersion | Pas automatiques : action explicite « Enregistrer comme document » | Module `immersion` (phase 2) |
| H-14 | Langage du socle | Python 3.12 (FastAPI) et TypeScript (React) — **acceptée ✅ le 30/11/2026** | ADR 0002 |
| H-15 | Déploiement | Sur site ou chez un hébergeur du pays, Docker Compose pour le pilote ; une instance = plusieurs organisations | `infra/`, `docs/DEPLOYMENT.md` |
| H-16 | Langues | Interface en français, i18n prête (`fr` puis `en`) ; `language` BCP 47 par bloc | `core.i18n`, `frontend/packages/i18n` |
| H-17 | Horodatage | Serveur UTC (NTP) + journal chaîné en phase 1 ; RFC 3161 en option phase 2 | `core.clock`, interface `TimestampAuthority` |
| H-18 | Identifiants pérennes | UUIDv7 interne + identifiant public `{org_slug}/{doc_slug}/p/{numéro}` ; ARK/DOI en phase 3 | `core.ids`, `publication`, table `persistent_identifier` (réservée) |
| H-19 | Bloc PDF multi-pages | Conservé tel quel (PDF/A) et affiché comme une seule page ; l'import, lui, découpe un PDF page par page | `archiving`, `ingestion` |
| H-20 | Ordre des opérations à l'archivage | OCR et transcription hors empreinte de scellement ; le sceau porte sur le manifeste de la page | `archiving.domain.manifest` |
| H-21 | Lecture interne d'une organisation | Un auteur lit ses documents et les pages archivées des autres documents de son organisation, jamais les brouillons d'autrui ; `internal_visibility` = `org` (défaut) ou `restricted` | `documents.policies`, colonne `internal_visibility` |
| H-22 | Source ajoutée après archivage | Par annotation de source datée et attribuée (phase 2), sans altérer la page | Table `source_annotation` (réservée) |
| H-23 | Retrait ou expiration d'une publication | Suppression de la copie publique ; historique et empreinte conservés dans `publication_history` | `publication.publisher` |
| H-24 | Photos en connexion faible | L'original est toujours envoyé ; une version réduite d'abord pour l'aperçu | `frontend/apps/web/src/offline/` |

## Options écartées

Pour chaque hypothèse, l'option écartée est l'absence de valeur par défaut : elle bloquerait l'implémentation ou laisserait Claude Code choisir en silence, ce que `CLAUDE.md` §2.2 interdit. Les alternatives propres à chaque sujet sont discutées dans `docs/dossier-technique.md` §1.

## Conséquences (code, données, migration, réversibilité)

- Chaque hypothèse est citée dans le code à l'endroit où elle s'applique (commentaire `# H-xx : …`) et dans la PR concernée.
- Si Gael tranche autrement, un **nouvel ADR remplace** l'hypothèse ; cet ADR n'est pas modifié, la ligne concernée est marquée « remplacée par NNNN » dans l'index.
- Le lieu d'isolation indiqué limite le coût d'un changement à un paramètre, une table de référence ou un service.
