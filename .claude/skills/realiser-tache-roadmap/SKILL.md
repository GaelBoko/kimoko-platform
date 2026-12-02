---
name: realiser-tache-roadmap
description: Réaliser une tâche ou démarrer un epic de la roadmap Kimoko (E0 à E15, ex. « fais E5.4 », « tâche suivante »). Couvre le choix de la tâche, le plan court, l'ordre d'implémentation, la PR et la définition de « terminé ».
---

# Réaliser une tâche de la roadmap

À utiliser dès qu'on demande d'avancer le plan : « fais la tâche suivante », « attaque E7 », « réalise E5.4 ».

## 1. Identifier la tâche

1. Ouvrir `docs/ROADMAP.md` §0 (mode d'emploi) et §3.1 (ordre de référence).
2. Prendre **la prochaine tâche non terminée dans l'ordre**. Ne jamais en sauter une sans instruction explicite (`CLAUDE.md` §12.1).
3. Vérifier qu'elle est de phase 1. Une tâche de phase 2+ ne se code pas sans instruction explicite (`CLAUDE.md` §1.5, §14 ; `ROADMAP.md` §1 point 5).
4. Si la demande couvre plusieurs tâches : une tâche = une branche = une PR, enchaînées (`CLAUDE.md` §9.6).

## 2. Lire avant d'écrire

Pour la tâche retenue, lire dans l'ordre :

- la ligne de la tâche, sa colonne **Références**, l'objectif, la ligne **Couvre**, la démonstration 🎬 et les **critères d'acceptation** de l'epic (`ROADMAP.md` §4, epic concerné) ;
- chaque section du pack citée en référence, ainsi que les précisions ARCH-, DOM-, DB-, API-, SEC-, DEP- associées (`ROADMAP.md` §9) ;
- les invariants qui naissent ou se renforcent dans cet epic (`ROADMAP.md` §8) et leur intitulé exact (`CLAUDE.md` §3) ;
- les hypothèses H-xx qui s'appliquent (`CLAUDE.md` §4).

Selon la nature de la tâche, enchaîner avec le skill dédié : `ajouter-module`, `ecrire-migration`, `ajouter-endpoint-api`, `ajouter-tache-asynchrone`, `ajouter-ecran-front`.

## 3. Plan court (tâche non triviale)

Avant de coder une tâche qui touche plusieurs fichiers, une migration, une règle ou la sécurité, présenter un plan (`CLAUDE.md` §12.2) :

- fichiers créés ou modifiés ;
- migration éventuelle ;
- tests prévus (unitaires, intégration, invariants, canaris) ;
- invariants et hypothèses concernés ;
- points ouverts ou divergences entre documents (règle de priorité `CLAUDE.md` §2.2).

## 4. Ordre d'implémentation

Suivre `CLAUDE.md` §12.3 : domaine pur et tests unitaires → dépôts et migration → services (droits, journal, outbox) → routeur → front. Petits commits Conventional Commits en anglais, portée = module (`CLAUDE.md` §9.6). Tests ciblés au fur et à mesure (`CLAUDE.md` §8.4).

Rester dans le périmètre : aucune refactorisation opportuniste. Si le périmètre réel dépasse deux fois la taille prévue, s'arrêter et demander (`CLAUDE.md` §12.6). Une tâche trop grosse se découpe en `E5.4a`, `E5.4b` (`ROADMAP.md` §0).

## 5. Clore

1. Dérouler la définition de « terminé » point par point (`CLAUDE.md` §13), puis le skill `verifier-invariants`.
2. Branche `task/E<n>.<m>-<objet>`, titre de PR `[E<n>.<m>] <résumé en français>`, description en français : objectif, tâche, invariants et hypothèses, migrations, tests ajoutés, divergences (`CLAUDE.md` §9.6, §12.4).
3. Si la tâche livre un comportement observable : écrire ou mettre à jour sa fiche dans `docs/recette/` (modèle et index dans `docs/recette/README.md`), en jouer soi-même ce qui peut l'être sur la stack et le noter dans l'« Historique » de la fiche ; donner le lien de la fiche dans le compte rendu.
4. Fin d'epic : jouer la démonstration 🎬 sur `make dev` + `make seed` et vérifier chaque critère ⛔ ; le signaler dans la PR (`ROADMAP.md` §1 point 4).

## Arrêts obligatoires

S'arrêter et demander dans les cas de `CLAUDE.md` §12.6, en particulier si la tâche semble exiger d'affaiblir un invariant (règle d'arrêt, `CLAUDE.md` §3).
