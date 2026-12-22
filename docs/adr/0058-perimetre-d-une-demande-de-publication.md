# 0058 — Périmètre d'une demande de publication : résolution, gel et demandeur

- Statut : proposé
- Date : 22/12/2026
- Tâche : E10.2a
- Règles concernées : INV-3, INV-12, R14, H-03, DOM-07, API-14 ; DATABASE_DESIGN.md §12, §23

## Contexte

E10.2 résout le périmètre d'une demande de publication (API_SPECIFICATION §9.6). Le pack laisse quatre points ouverts ou contradictoires : le sens d'un périmètre qui combine `document`, `page` et `block` ; la manière de remplacer le périmètre d'un brouillon alors que E10.1 n'a donné à `app_rw` ni `UPDATE` ni `DELETE` sur `publication_scope_item` ; le trigger `trg_publication_scope_archived` (§23), oublié en E10.1 ; qui peut demander une publication (la matrice donne `all` à l'archiviste, DOMAIN_MODEL §9.11 écrit « auteur sur ses documents, archiviste », la décision du 22/12/2026 ne retient que l'auteur).

## Décision

1. **Résolution** (`publication.domain.scope`, pure, recalculée à la lecture ; le périmètre stocké reste celui demandé). Un élément `document` couvre toutes les pages archivées. Dès qu'un élément `page` ou `block` non exclu existe, il restreint : le périmètre est exactement ces pages (avec tous leurs blocs) et ces blocs (seuls). Un élément `excluded` retire sa page ou son bloc. Les blocs `sacred` et `restricted` sont exclus d'office et comptés dans l'avertissement `SENSITIVE_BLOCKS_EXCLUDED_BY_DEFAULT` ; nommés explicitement : `422 SACRED_NOT_PUBLISHABLE`. Une page ou un bloc nommé (exclu ou non) qui n'est pas archivé : `422 SCOPE_NOT_ARCHIVED`, avec la liste. Les avertissements ne sont stockés nulle part.
2. **Trigger `trg_publication_scope_archived`** (BEFORE INSERT) : ajouté par `e10_2_private_publication_scope`, tel que §23. Il s'applique aussi à un élément `excluded`, pour que la base et le service disent la même chose.
3. **Gel du périmètre** : nouveau trigger `trg_publication_scope_draft` (BEFORE INSERT OR DELETE sur `publication_scope_item`) : le périmètre ne change que tant que la demande est `draft` (`publication_scope_frozen`, rendu `409 PUBLICATION_INVALID_TRANSITION`). `app_rw` reçoit `DELETE` sur cette table (écart à « aucune suppression » de §12) : le périmètre d'un brouillon est remplacé en bloc, `UPDATE` reste refusé.
4. **Demandeur** : seul l'auteur du document demande, modifie, soumet et annule une demande, même si la matrice donne `all` à l'archiviste (la règle de `publication/policies.py` n'accepte que `author_id = utilisateur`). Tout autre cas est un `404`, comme une ressource d'une autre organisation. 🟡 Si Gael rouvre la question, la règle est le seul endroit à changer ; la matrice (§5.3) et DOMAIN_MODEL §9.11 sont à aligner alors.
5. **Soumission d'un périmètre vide** : un périmètre qui ne couvre aucune page est refusé à `submit` (`422 VALIDATION_ERROR`, champ `scope`, code `EMPTY`). Hypothèse prudente, non décidée par le pack ; levée si les pages futures (E10.3, E11) doivent autoriser une demande vide.
6. **Journal** : `PUBLICATION_REQUESTED` (création, déjà au catalogue), `PUBLICATION_SUBMITTED` et `PUBLICATION_CANCELLED` (nouveaux). Événements `PublicationRequestSubmitted` et `PublicationRequestCancelled`. La modification d'un brouillon n'est pas journalisée.

## Options écartées

- Stocker la résolution (copie des pages et blocs) : elle serait périmée dès qu'une page est archivée ou retirée ; H-03 et E11 règlent les pages futures.
- `UPDATE` des éléments de périmètre : plusieurs états à garder cohérents (cible, exclusion) pour un gain nul.
- Laisser l'archiviste demander : contraire à la décision du 22/12/2026.

## Conséquences (code, données, migration, réversibilité)

- Migration `e10_2_private_publication_scope` réversible (triggers, fonctions et `DELETE` retirés au `downgrade`).
- `documents.api` gagne `read_publishable_document` et `read_scope_catalog` ; `publication` ne lit jamais les tables de `documents`.
- Une demande `awaiting_authorization` dont une page est retirée avant l'autorisation se lit sans résolution (`scope_error`), l'autorisation (E10.3) la refusera.
