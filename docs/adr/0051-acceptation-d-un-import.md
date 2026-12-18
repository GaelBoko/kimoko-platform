# 0051 — Acceptation d'un import : une page par aperçu, droits du créateur, échec final

- Statut : proposé
- Date : 18/12/2026
- Tâche : E7.3c
- Règles concernées : R5, R12, R13, DOM-10, INV-1, INV-2, INV-6, INV-10, INV-11, INV-12, API-15 ; complète les ADR [0047](0047-import-etats-et-un-import-actif-par-document.md), [0049](0049-import-garde-macros-et-evenements-de-conversion.md) et [0050](0050-revue-d-un-import-et-rejet.md)

## Contexte

Après la revue (ADR 0050), `POST /imports/{id}/accept` doit archiver les pages de l'import, dans l'ordre, chacune dans sa propre transaction (API-15, R12). Gael a validé le 18/12/2026 les recommandations ci-dessous (questions 1 à 5 du plan).

## Décision

1. **Requête.** `ImportService.accept` : créateur seul, `Idempotency-Key` obligatoire, `awaiting_review` (`409 IMPORT_NOT_REVIEWABLE`), toutes les pages vérifiées (`422 IMPORT_PAGES_NOT_REVIEWED`, index dans `pages`), puis `CONSENT_REQUIRED` (point 4). `awaiting_review → accepting`, `unsourced_accepted` enregistré, `ImportAccepted` dans l'outbox, même transaction. Réponse `202`, `state = accepting` (l'exemple de §9.8, qui montrait `accepted`, est corrigé).
2. **Traitement.** `archiving.on_import_accepted` (file `default`, `worker-default` qui embarque WeasyPrint et veraPDF, ADR 0029) appelle `ImportAcceptance.run`. Par aperçu, dans l'ordre : (a) transaction « brouillon » : verrou du document, page `draft` à la fin avec un bloc `pdf` (ou `image` si la représentation est une image) portant la représentation de la page, puis `created_page_id` écrit une seule fois (trigger E7.1) ; (b) `PageArchiveService.archive_reviewed` : mêmes contrôles R5 (INV-11), même PDF/A, même `PageSealer` que l'archivage manuel, sans jeton, la revue page par page tenant lieu d'aperçu (§9.10). Le numéro est donné au scellement (INV-2) et `PAGE_ARCHIVED` est journalisé dans la même transaction (INV-6). Une page déjà scellée par un passage précédent (`PAGE_SEALED`) est sautée.
3. **Reprise et échec.** Un refus métier (`KimokoError`) arrête la suite : l'import passe en `failed` avec `error_code`, `IMPORT_ACCEPT_FAILED` est journalisé, les pages déjà archivées le restent (INV-1) et le brouillon de la page en cause reste dans le document en construction. Une panne d'infrastructure n'est pas attrapée : la tâche est rejouée (5 essais) et reprend là où elle s'est arrêtée, sans doublon. À la dernière page : `accepted`, `accepted_by`, `accepted_at`, `IMPORT_ACCEPTED`. **Un import `failed` est final** (ADR 0047) : refaire l'import ajoute tout le fichier à la suite des pages déjà archivées ; l'auteur supprime à la main les doublons qu'il ne veut pas, ou n'importe que la fin. Aucune reprise partielle n'est ajoutée.
4. **Consentements.** Aucun consentement ne peut être saisi sur une page qui n'existe pas encore. L'acceptation est donc refusée (`422 CONSENT_REQUIRED`, index dans `pages`) pour toute page `identifiable_person` ou `community_knowledge`, les deux sensibilités dont le contrôle `rights_and_consents` exige un consentement (DOM-10). L'auteur écrit ces pages à la main. `sacred` reste refusé dès la revue (ADR 0050, INV-12).
5. **Contrôles R5 sans mode d'import.** Les valeurs par défaut de DOM-10 suffisent à passer les sept contrôles : titre « {titre du document} — page n », « non datée », auteur = nom du créateur du document, « Non sourcé » accepté pour l'ensemble de l'import (`unsourced_accepted` posé sur chaque page).
6. **Droits.** Le traitement agit avec les droits de l'auteur qui a accepté, relus en base (`identity.api.member_policy`, jamais un jeton), sans second facteur. Un auteur dont l'adhésion a pris fin entre-temps fait échouer l'import (`FORBIDDEN_ACTION`) au lieu d'être obéi.
7. **Ajout concurrent (R13).** Pendant `accepting`, le document peut recevoir d'autres pages ; le numéro étant donné au scellement sous le verrou du document, ils ne se heurtent pas, mais les numéros des pages importées peuvent s'intercaler avec ceux de pages archivées à la main. Aucun verrou n'interdit l'ajout : `documents` est une couche inférieure à `archiving` et ne connaît pas la table des imports (🟡 isolé dans `ImportAcceptance`). Un scellement du document pendant `accepting` est refusé tant qu'une page est en construction ; s'il passe entre deux pages, la page suivante échoue en `DOCUMENT_SEALED` (INV-10) et l'import en `failed`.
8. **Journal** (nouvelle opération au catalogue) : `IMPORT_ACCEPT_FAILED` (`error_code`, `created_pages`). Aucun contenu documentaire.

## Options écartées

- **`BulkArchiveService`** : il exige un jeton d'aperçu par page et des brouillons déjà ordonnés ; l'import n'a ni l'un ni l'autre.
- **Tout archiver dans une transaction** : un import de centaines de pages tiendrait un verrou de document et rendrait l'échec tout ou rien, contre API-15.
- **Interdire l'ajout de page pendant `accepting`** : exige une garde dans `documents` vers une table d'`archiving` (couche supérieure) ou un trigger et une migration.
- **Relancer un import en échec** : contraire à ADR 0047, sans besoin exprimé.

## Conséquences (code, données, migration, réversibilité)

- Aucune migration. `PageArchiveService` accepte `tokens=None` (worker) ; `archive` et `preview` partagent désormais `_render` et `_seal`, sans changement de contrat.
- Un import dont toutes les tentatives de la tâche échouent par panne d'infrastructure reste `accepting` : aucune tâche de rattrapage n'existe (point ouvert pour la supervision, E13).
- Le rendu et la validation tournent dans `worker-default` (un processus WeasyPrint, un veraPDF à la fois, 60 s par page) ; la capacité de ce worker (1 CPU, 1 Go) est à surveiller sur un gros import.
