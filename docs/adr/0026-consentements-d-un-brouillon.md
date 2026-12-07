# 0026 — Les consentements d'un brouillon sont supprimés avec lui

- Statut : accepté (choix de Gael du 07/12/2026)
- Date : 07/12/2026
- Tâche : E4.5c
- Règles concernées : INV-1, INV-6, H-11, `SECURITY_MODEL.md` §14.3

## Contexte

Un consentement n'est jamais modifié, seulement révoqué ; la base interdisait aussi de le supprimer (`DATABASE_DESIGN.md` §3.2, §14). Comme il référence une page ou un bloc, un brouillon portant un consentement ne pouvait plus être supprimé, alors que « l'effacement d'un brouillon est une suppression » (`SECURITY_MODEL.md` §14.3).

## Décision

Supprimer un bloc ou une page **en construction** supprime ses consentements, dans la même transaction. Le journal garde leur trace : `CONSENT_RECORDED`, puis `CONSENT_DELETED_DRAFT` (identifiants seulement). Dès qu'une page est archivée ou retirée, aucun consentement ne se supprime : il se révoque.

La règle est tenue par la base : `trg_a_consent_immutable` n'accepte `DELETE` que si toutes les pages concernées sont `draft` ; `trg_consent_same_page` impose qu'un consentement de bloc porte la page de ce bloc.

## Options écartées

- **Refuser la suppression du brouillon** : rend indélébile un contenu jamais archivé.
- **Exiger d'abord la révocation** : une étape de plus pour un consentement qui n'a rien couvert.

## Conséquences (code, données, migration, réversibilité)

- Migration `e4_5c_private_draft_consents` (réversible) ; `app_rw` reçoit `DELETE` sur `consent`.
- La preuve téléversée reste dans le stockage privé, sans référence.
- Le test de table qui attendait un refus de `DELETE` sur le consentement d'un brouillon a été adapté ; le refus sur une page archivée est vérifié par `test_consents_api.py`.
