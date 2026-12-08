# 0023 — Brouillons des fonds institutionnels : chacun voit les siens (H-33)

- Statut : accepté
- Date : 07/12/2026
- Tâche : E4.3
- Règles concernées : R1, INV-4, DOM-04, DOM-12, **H-33** (nouvelle hypothèse)

## Contexte

Deux précisions du pack se heurtent sur les fonds institutionnels :

- **DOM-04** : les archivistes et les administrateurs peuvent aussi y créer des pages (matrice des droits : `page.draft.write` = `inst`) ;
- **R1 / DOM-12** : un brouillon n'est visible que de l'auteur du document et des invités ; « un archiviste ou un administrateur ne voit pas les brouillons d'un auteur ».

Pris à la lettre ensemble, un archiviste ni auteur ni invité pourrait créer un brouillon qu'il ne pourrait ensuite ni relire ni corriger.

## Décision

🟡 **HYPOTHÈSE H-33** : sur un fonds institutionnel, l'archiviste ou l'administrateur d'organisation qui n'est ni auteur ni invité **voit et modifie les seuls brouillons qu'il a lui-même créés**. L'auteur et les invités actifs voient tous les brouillons, y compris ceux-là. Quand la personne perd le rôle, elle perd l'accès à ces brouillons.

- La visibilité d'un brouillon est une seule condition SQL (`documents.policies.draft_visibility`), appliquée aux lectures, aux comptages et au réordonnancement (INV-4).
- La position d'un brouillon renvoyée par l'API est son **rang parmi les brouillons visibles**, pour que sa valeur ne révèle pas le nombre de brouillons cachés.
- Un réordonnancement permute les seules places des brouillons visibles ; les autres gardent la leur.
- La lecture du document reste inchangée : un fonds institutionnel **sans page archivée** n'est lisible que de son auteur et de ses invités, donc DOM-04 ne s'y applique qu'après la première page archivée, ou sur invitation.

## Options écartées

- **Les archivistes voient tous les brouillons d'un fonds institutionnel** : contredit DOM-12 et élargit les droits.
- **Écriture réservée à l'auteur et aux invités** : annule DOM-04 et la matrice des droits.

## Conséquences (code, données, migration, réversibilité)

- Aucune colonne nouvelle (`page.created_by` existe). Changer de décision ne modifie que `draft_visibility` et ses tests.
- La matrice donne `inst` seul à l'archiviste et à l'administrateur : sans le rôle `author` ni invitation, ils n'écrivent pas de page dans un document **non** institutionnel, même s'ils en sont l'auteur. À confirmer par Gael avec cet ADR.
