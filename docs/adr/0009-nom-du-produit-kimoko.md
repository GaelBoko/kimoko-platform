# 0009 — Nom du produit : Kimoko

- Statut : accepté (décision ✅ de Gael du 30/11/2026)
- Date : 30/11/2026
- Tâche : E0.5 (contrôle automatique en E0.1)
- Règles concernées : `CLAUDE.md` §0 et §14 ; document global §1.9 et §9

## Contexte

Le nom officiel et définitif de la plateforme est **Kimoko**, mot d'origine kongo associé à la causerie, à la parole partagée, au dialogue et à la transmission d'expériences. L'ancien nom de code est abandonné. Un nom de produit qui réapparaît dans le code, les identifiants techniques ou des fichiers générés est coûteux à retirer une fois diffusé (paquets, images, realm, bases).

## Décision

- Trois niveaux de nom, qui ne se mélangent pas (`CLAUDE.md` §0.1) :
  - **Marque** : « Kimoko » (capitale initiale), dans la communication, le portail, l'écran de connexion, la documentation fonctionnelle ;
  - **Interface** : vocabulaire français du glossaire officiel (`docs/glossary.md`), via i18n ; le nom du produit vient de la clé `app.name`, jamais en dur ;
  - **Technique** : `kimoko` (paquet Python, commande, realm Keycloak, manifeste), `kimoko-` (dépôt `kimoko-platform`, images, conteneurs, clients Keycloak), `kimoko_` (bases), `KIMOKO_` (variables propres au produit), `@kimoko/` (paquets npm).
- Les noms standards des technologies et dépendances (`POSTGRES_*`, `OTEL_*`, `KC_*`, rôles PostgreSQL, schémas `app` et `pub`…) ne sont pas renommés.
- Les domaines fonctionnels sont des **espaces** de Kimoko, pas des marques séparées.
- Aucun élément de marque (nom, signature, logo) n'entre dans un contenu scellé (PDF/A d'une page archivée, manifeste, copie publique) ; seul le nom technique du logiciel figure dans le manifeste.
- L'ancien nom n'est cité que dans `CLAUDE.md` §0 (règle de nommage). Cet ADR ne le reproduit pas volontairement.
- Contrôle automatique : `backend/scripts/check_forbidden_names.py`, exécuté par `make lint` et la CI, échoue sur toute occurrence de l'ancien nom, sans tenir compte de la casse, hors des emplacements autorisés.

## Options écartées

| Option | Raison |
|---|---|
| Conserver l'ancien nom comme nom technique interne | Deux noms coexistants finissent par fuir dans l'interface et les exports. |
| Règle écrite sans contrôle automatique | Une consigne non vérifiée est oubliée ; le contrôle coûte une ligne en CI. |
| Marques séparées par espace (« Kimoko Archives » dans le menu) | Décision ✅ : le menu affiche le nom court ; la forme longue est réservée à la communication. |

## Conséquences (code, données, migration, réversibilité)

- E0.1 crée `check_forbidden_names.py` ; un test vérifie qu'il échoue sur une occurrence factice.
- La disponibilité de la marque et du nom de domaine (OAPI) reste à vérifier avant toute communication publique ; elle ne bloque pas le développement.
- Changer à nouveau de nom exigerait un nouvel ADR et une migration des identifiants techniques (paquets, images, bases, realm) : réversibilité faible, d'où la règle stricte.
