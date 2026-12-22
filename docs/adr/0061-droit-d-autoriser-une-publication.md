# 0061 — Qui autorise une publication, et qui lit la demande

- Statut : proposé
- Date : 22/12/2026
- Tâche : E10.3b
- Règles concernées : INV-4, INV-5, R14, DOM-07 ; SECURITY_MODEL.md §5.3

## Contexte

La matrice donne `publication.authorize` : auteur `own`, archiviste `inst`, administrateur `all`. Seul l'auteur du document crée une demande (`publication.request`, E10.2a). Il faut dire qui autorise, qui peut lire la demande qu'il autorise, et où tourne la campagne.

## Décision

1. **Autoriser** : l'auteur du document ; l'archiviste d'un fonds institutionnel ; l'administrateur d'organisation, sur tout document de l'organisation. Tout autre appelant : `404`. La déclaration est conservée avec la personne et son rôle (`publication_authorization`).
2. **Lire** une demande (`GET`) : qui peut la créer ou l'autoriser. Créer, modifier, soumettre, annuler : l'auteur seul. La liste reste celle de l'auteur ; la file de l'archiviste vient avec l'écran (E10.5).
3. **Exécution** : `authorize` et `recheck` ouvrent la campagne et émettent un évènement ; un handler sur la file `default` la remplit. La file `publication` est isolée (publisher, E11) : les règles lisent la base seulement, le placement des règles à outils se décide en E10.3c.

## Options écartées

- Autoriser dans la requête HTTP : les règles à outils (E10.3c) ne le permettent pas.
- Réserver `authorize` à l'auteur : contredit la matrice.

## Conséquences (code, données, migration, réversibilité)

`PublicationAuthorizeRule` (`policies.py`), évènements `PublicationAuthorized` et `PublicationRecheckRequested`, handlers `publication.on_authorized` et `publication.on_recheck_requested`. Aucune migration. Réversible.
