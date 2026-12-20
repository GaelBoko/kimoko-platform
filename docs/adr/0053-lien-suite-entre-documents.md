# 0053 — Lien « suite » entre documents : refus de cycle, verrou, lecture dans les deux sens

- Statut : proposé
- Date : 19/12/2026
- Tâche : E8.4
- Règles concernées : H-10, DOM-02, INV-4, INV-5, INV-9, DB-23 ; complète le trigger `trg_document_continuation_org` (E4.1a)

## Contexte

Un document peut être la suite d'un autre (`continues_document_id`, H-10). Depuis E4.1/E4.2, la cible doit être lisible par l'appelant et de la même organisation, mais rien n'empêche une boucle (A suite de B, B suite de A), ni de lire la chaîne dans le sens inverse. Gael a validé le plan le 19/12/2026 (a, b, c).

## Décision

1. **Cycle refusé en 422.** `422 VALIDATION_ERROR`, `errors[0]` = `continues_document_id` / `CYCLE`. Le service suit la chaîne depuis la cible (CTE récursif, `UNION`, toute l'organisation, **sans filtre de droits** : la réponse est un oui ou un non, jamais un contenu, donc une boucle passant par un document caché est refusée aussi).
2. **Deux couches.** Le trigger `check_document_continuation` répète le parcours (erreur `continuation_cycle`, traduite en le même 422) pour tout écrivain qui ne passe pas par le service. Aucun cycle n'est possible à la création (aucun document ne pointe encore vers le nouveau).
3. **Verrou consultatif.** `pg_advisory_xact_lock(hashtextextended('document_continuation:' || organisation, 0))`, pris par le service puis par le trigger quand le lien change : deux `PATCH` concurrents sont sérialisés, le second voit le lien du premier (READ COMMITTED, parcours après le verrou). Le verrou est par organisation : un lien change rarement.
4. **Cible illisible.** Le `422 INVALID` existant est gardé (la cible est dans le corps, un `404` y serait trompeur) ; le `404` désigne le document de l'URL.
5. **Lecture.** Le détail gagne `continues` (`{id, slug, title, state}` ou `null` si illisible) et `followed_by` (liste, mêmes champs). `followed_by` est filtré par `AccessPolicy.filter_query` avant tri (`created_at`, `id`) et limite (50) ; aucun compteur, aucune unicité (plusieurs suites possibles).
6. **Scellé.** Un document scellé peut être continué (rien n'est écrit sur lui, le lien est porté par la suite) ; son propre lien reste figé (`DOCUMENT_SEALED`, DB-23).
7. **Journal.** Aucune nouvelle opération.

## Options écartées

- **Service seul**, avec le même verrou : un écrivain direct en SQL pourrait fermer une boucle.
- **Parcours filtré par les droits** : une boucle passant par un document caché serait acceptée.
- **Un 404 pour une cible illisible** : trompeur pour un champ du corps, et change un contrat existant.
- **Contrainte d'unicité sur `continues_document_id`** : un fonds peut avoir deux suites (par exemple une édition et une traduction).

## Conséquences (code, données, migration, réversibilité)

- Migration `e8_4_private_continuation_cycle` : remplace la fonction du trigger (aucune table modifiée) ; le `downgrade` rétablit la version E4.1a.
- Le verrou ne sérialise que les écritures de lien dans une organisation.
- Une chaîne très longue coûte un parcours linéaire par modification de lien ; acceptable (chaînes de quelques maillons).
- Front : lecture « suivi par » et « suite de », message pour `CYCLE`.
