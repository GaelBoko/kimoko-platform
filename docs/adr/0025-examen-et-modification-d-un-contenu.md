# 0025 — Un contenu modifié ou privé d'une source n'est plus examiné ; un contenu examiné ne change de statut que par l'archiviste (H-35)

- Statut : accepté
- Date : 07/12/2026
- Tâche : E4.5b
- Règles concernées : INV-7, R19, H-01, DOM-08, **H-35** (nouvelle hypothèse)

## Contexte

Statut et niveau de validation sont indépendants (`DOMAIN_MODEL.md` §7). Le pack ne dit pas ce que devient une validation quand ce qui a été examiné change :

- un auteur pourrait faire valider une « hypothèse » puis la requalifier en « fait documenté », qui s'afficherait « validé » ;
- un brouillon examiné reste modifiable : le texte validé pourrait être remplacé en gardant le badge.

## Décision

🟡 **HYPOTHÈSE H-35** :

1. Modifier le **contenu** d'un bloc (texte ou fichier) ramène sa validation à `proposed`, quel que soit son niveau. L'historique (`status_change`) et le journal le notent avec la raison codée `content_changed`.
2. Dès qu'un bloc n'est plus `proposed`, son **statut** ne se change que par un archiviste (`403` pour l'auteur).

3. **Retirer une source** d'un bloc ramène aussi sa validation à `proposed`, quel que soit son niveau, avec la raison codée `source_removed` (décision de Gael du 08/12/2026). Remplacer une source ou changer sa localisation passe par un retrait.

L'ajout d'une source, la légende, la langue et la sensibilité ne remettent pas la validation en cause.

## Options écartées

- **Laisser la validation en place** : un badge « validé » couvrirait un contenu que personne n'a examiné.
- **Interdire de modifier un bloc examiné** : bloquerait le travail sur un brouillon.

## Conséquences (code, données, migration, réversibilité)

- `provenance.domain.trust` (`EXAMINER_ROLES`) et `documents.services.examination.reset_validation` ; aucune colonne nouvelle.
- Le retour à `proposed` n'est pas une transition de `validation_transition_rule` : c'est un effet de la modification ou du retrait, jamais demandé par l'API.
- Écarté : laisser la validation après un retrait de source ; le badge couvrirait un contenu privé de ce qui a été examiné.
