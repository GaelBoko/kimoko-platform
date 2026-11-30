---
name: rediger-adr
description: Rédiger un ADR Kimoko dans docs/adr/ quand une hypothèse nouvelle, un écart au pack, une dépendance structurante, un changement d'API incompatible ou un choix difficile à défaire apparaît pendant une tâche.
---

# Rédiger un ADR

## Quand un ADR est obligatoire (`CLAUDE.md` §12.5)

- une ambiguïté nouvelle tranchée pendant une tâche (`CLAUDE.md` §4, dernier paragraphe) ;
- tout écart au pack ou au dossier technique, même mineur ;
- une nouvelle dépendance structurante ou un service d'infrastructure (Redis, Kafka, Elasticsearch… interdits sans ADR accepté, `CLAUDE.md` §5, §14) ;
- un module hors catalogue ou une dépendance entre modules hors graphe (`docs/ARCHITECTURE.md` §4, §5.1) ;
- un changement incompatible d'API → `/v2` (`docs/API_SPECIFICATION.md` §15.2) ;
- une migration non réversible (`docs/DATABASE_DESIGN.md` §20.1) ;
- le remplacement d'une hypothèse H-xx décidé par Gael (`CLAUDE.md` §4 point 4).

## Ce qu'un ADR ne fait pas

Il ne tranche **jamais** une question métier (`CLAUDE.md` §10.8). Il ne peut pas affaiblir un invariant INV-1 à INV-12 ni une décision ✅ : dans ce cas, s'arrêter et demander (`CLAUDE.md` §3, règle d'arrêt ; §12.6).

## Rédaction

1. Numéro : suivant de `docs/adr/` (numérotation continue). Les numéros 0001 à 0009 sont prévus par `ARCHITECTURE.md` §21 ; respecter leur objet.
2. Fichier `docs/adr/NNNN-titre-court.md`, en français, gabarit exact de `CLAUDE.md` §12.5 :
   - Statut, Date (JJ/MM/AAAA), Tâche, Règles concernées (INV-x, H-xx, Rxx) ;
   - Contexte ; Décision ; Options écartées ; Conséquences (code, données, migration, réversibilité).
3. Pour une ambiguïté : retenir l'option la plus prudente (la plus restrictive en droits, la plus réversible) et l'isoler (paramètre d'organisation, table de référence ou service dédié), comme une hypothèse (`CLAUDE.md` §4).
4. Statut **proposé**. Seule une personne le passe à « accepté » (`CLAUDE.md` §12.5).
5. Un ADR remplacé n'est jamais modifié : on le marque « remplacé par NNNN ».

## Après

- Citer l'ADR dans la PR et, au besoin, dans le code (commentaire court en anglais citant la règle).
- Mettre à jour les fichiers du pack concernés dans la même PR (`CLAUDE.md` §2.2, §16), notamment le tableau du §4 si une H-xx est remplacée.
