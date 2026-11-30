---
name: vocabulaire-kimoko
description: Nommer correctement un concept, un texte d'interface, une clé i18n, une table, un champ, un endpoint ou un code d'erreur dans Kimoko. Applique le glossaire officiel, les trois niveaux de nom et la règle du nom de produit.
---

# Tenir le vocabulaire de Kimoko

À utiliser chaque fois qu'on nomme quelque chose : identifiant, colonne, enum, endpoint, texte d'interface, documentation, exemple, conteneur, paquet.

## 1. Nom du produit (non négociable)

- Le nom officiel et définitif est **Kimoko**. L'ancien nom abandonné ne s'écrit **nulle part** : ni code, ni interface, ni documentation, ni exemple, ni fichier généré. Seuls `CLAUDE.md` §0 et l'ADR 0009 peuvent le citer ; `scripts/check_forbidden_names.py` fait échouer `make lint` et la CI sur toute autre occurrence, sans tenir compte de la casse.
- Trois niveaux de nom (`CLAUDE.md` §0.1) :
  - marque « Kimoko » (communication, portail, écran de connexion) ;
  - interface : vocabulaire du glossaire officiel via i18n ; le nom vient de la clé `app.name`, jamais en dur ;
  - technique : `kimoko`, `kimoko-`, `kimoko_`, `KIMOKO_`, `@kimoko/`, modules `kimoko.modules.<module>`.
- Les noms standards des technologies (`POSTGRES_*`, `OTEL_*`, `KC_*`, schémas `app` et `pub`) ne se renomment pas.
- Aucun élément de marque dans un contenu scellé (PDF/A, manifeste, copie publique d'une page) ; seul `"software": {"name": "kimoko"}` figure au manifeste (`CLAUDE.md` §0.3).

## 2. Espaces

Archives, Publications, Recherche, Connaissances, Immersions, Transmission, Veille, Laboratoire sont des **espaces** de Kimoko, pas des produits. Le menu affiche le nom court ; « Kimoko Archives » est réservé à la communication (`CLAUDE.md` §0.2).

## 3. Glossaire

- Correspondance terme d'interface → identifiant technique : `docs/DOMAIN_MODEL.md` §2 (source de vérité dans le dépôt) et le résumé de `CLAUDE.md` §15.
- Termes français dans l'interface, identifiants anglais dans le code, l'API et la base (`CLAUDE.md` §9.1).
- **Ne jamais inventer de synonyme** ni de terme concurrent (`CLAUDE.md` §14, §15).
- Confusions fréquentes :
  - « membre de Kimoko » (`app_user`) ≠ « membre de l'organisation » (`membership`) ≠ « immergé » (`immersion_participant`, phase 2) ;
  - « Chercheur » n'est pas un rôle de permission en phase 1 ;
  - un document « en construction » est `in_construction`, une page « en construction » est `draft` ;
  - seul `passed` est un succès de contrôle ;
  - « Non sourcé » → `is_unsourced`.

## 4. Formes techniques

- Python : modules et fonctions `snake_case`, classes `PascalCase`, services `<Nom>Service`, tâches `<module>.<verbe>_<objet>` (`CLAUDE.md` §9.2).
- Base : tables au singulier, contraintes `ix_`, `uq_`, `fk_`, `ck_`, `trg_` (`docs/DATABASE_DESIGN.md` §2).
- API : champs `snake_case` identiques au domaine, ressources au pluriel, `operation_id` `<module>_<verbe>_<objet>`, codes d'erreur en majuscules stables (`docs/API_SPECIFICATION.md` §2, §13, §15.1).

## 5. Un terme manque

Ne pas en créer un en silence. Le signaler dans la PR ; si un choix technique s'impose, ADR proposé (skill `rediger-adr`). Le glossaire officiel relève de Gael.
