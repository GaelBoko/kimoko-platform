# 0060 — Règle de contrôle absente : `skipped` ; rejet définitif seulement sur `failed`

- Statut : proposé
- Date : 22/12/2026
- Tâche : E10.3a
- Règles concernées : INV-11, INV-12, DB-17, DB-27, DOM-07 ; API-12

## Contexte

La campagne de contrôles d'E10.3a n'implémente que les règles qui lisent la base (`integrity.archived`, `scope.exact`, `identification.org_rights`, `consent.required`, `consent.sacred`, `sources.unsourced`, `privacy.signatures`). Les règles à outils (`integrity.hash`, `security.antivirus`, `security.formats`, `privacy.pii`, `hidden_metadata.strip`) et `quality.legibility` arrivent en E10.3c, alors que leurs lignes sont déjà actives dans `publication_policy` (E10.1). Par ailleurs, `is_rejected` (E10.1) lit « une règle qui rejette n'est pas `passed` » : une règle `security.antivirus` non exécutée serait donc comptée comme un rejet définitif, état terminal.

## Décision

1. Une politique active **sans règle implémentée** donne un résultat `skipped` (`details.reason = NOT_AVAILABLE`), jamais `passed` (INV-11). Si elle est bloquante, la demande ne peut pas devenir `ready` : tant qu'E10.3c n'est pas livrée, aucune publication ne passe, ce qui est voulu.
2. Une règle qui lève une exception donne un résultat `error` dont les détails ne nomment aucune cause (DB-17).
3. Le passage à `rejected` (terminal) ne se décide que sur un résultat **`failed`** d'une règle `rejects_definitively`. Un `skipped`, un `error` ou un `uncertain` laisse la demande en `needs_correction`. `is_rejected` n'est pas modifiée ; le moteur le lui applique aux seuls résultats `failed`.
4. Les règles lues sont les règles **globales** (dernière version de chaque code, active). Une règle d'organisation ne fait que paramétrer une règle globale sans pouvoir la désactiver (API-12) : cela vient avec E10.4.
5. `quality.legibility` est reportée à E10.3c : elle lit `page_text` (module `ingestion`), ce qui demande une arête `publication → ingestion` que cet ADR n'ouvre pas encore ; elle donne `skipped` en attendant.

## Options écartées

- Considérer une règle absente comme `passed` : viole INV-11.
- Rejeter sur tout résultat non `passed` d'une règle de rejet : rend `rejected` (terminal) atteignable par une simple indisponibilité d'outil.

## Conséquences (code, données, migration, réversibilité)

`publication.domain.checking` (moteur, `next_state`) et `publication.domain.rules`. Aucune migration. Réversible : implémenter une règle remplace son `skipped` ; aucune donnée à corriger.
