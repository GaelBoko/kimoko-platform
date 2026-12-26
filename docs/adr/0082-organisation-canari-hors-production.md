# 0082 — Organisation canari hors production et test anti-fuite en CI

- Statut : proposé
- Date : 26/12/2026
- Tâche : E11.8
- Règles concernées : SEC-19, INV-3, INV-6, INV-9, ROAD-05 ; ADR 0003

## Contexte

SEC-19 (`SECURITY_MODEL.md` §19) prévoit en production une organisation canari non visible, qui porte des chaînes canari, et une sonde quotidienne qui les cherche dans l'API publique et OAI-PMH. ROAD-05 (E11.8) demande que le canari soit éprouvé dès E11, en `dev` et `staging`, avec un test anti-fuite exécuté en CI. La sonde et le déploiement en production relèvent d'E15.6.

Deux écarts de documentation :

- `DEPLOYMENT.md` §5 (étape 11) prévoit `kimoko bootstrap-canary` pour la production seulement ;
- `DATABASE_DESIGN.md` §18.3 annonce un `kimoko seed-dev` complet (deux organisations, tous les rôles, tous les états, chaînes canari), alors que `seed-dev` est vide depuis E0.

## Décision

1. **Commande** `kimoko bootstrap-canary --slug canari --name "Organisation canari"`, idempotente. Acceptée en `dev` et `staging`, refusée en `test` et en `prod` (la production arrive en E15.6, avec la sonde quotidienne). `kimoko seed-dev` (`make seed`) appelle la même logique et se limite pour l'instant à l'organisation canari.
2. **Contenu** :
   - une organisation non principale, au pays d'hébergement de l'organisation principale (un `kimoko bootstrap` préalable est exigé) ;
   - un auteur **sans compte Keycloak** : sujet synthétique `canary:<slug>`, adresse `canary@<slug>.invalid`, donc aucune connexion possible. Il est visiteur de l'organisation principale (tout compte l'est ✅) et auteur de l'organisation canari ;
   - un document privé, jamais publié, avec une page **archivée par le vrai service d'archivage** (`archive_reviewed`) et une page en construction ;
   - des chaînes `kimokocanari <16 hex aléatoires>` dans le titre et la description du document, et dans le titre, l'auteur et le texte des pages.
3. **Le mot fixe `kimokocanari`** permet à la sonde d'E15.6 de chercher ce seul mot dans la recherche publique et OAI-PMH, sans stocker les chaînes aléatoires.
4. **Aucune migration.** L'organisation est « non visible » parce qu'elle ne publie rien (INV-3) ; aucun drapeau n'est ajouté.
5. **Journal (INV-6)** : nouvelle opération `ORGANIZATION_CREATED` dans la chaîne de l'organisation canari, acteur système `system:canary` ; `USER_PROVISIONED` et `ROLE_GRANTED` comme pour `bootstrap`.
6. **Test `tests/security/test_canary_leak.py`** (livré en E11.8b, seconde PR de la tâche), exécuté en CI à chaque PR. Il démarre l'organisation canari par le vrai service, et une autre organisation publie une page avec un bloc exclu canari par le publisher réel. Il vérifie l'absence des chaînes :
   - dans toutes les réponses de l'API publique (catalogue, organisations, publications, pages, page, positions des mots, `/cite`, `/search`) et les six verbes OAI-PMH ;
   - dans toutes les colonnes `text`, `jsonb` et `text[]` de toutes les tables de `pub` (liste lue dans `information_schema`) ;
   - dans les objets du bucket public (octets, texte et métadonnées des PDF) ;
   - dans la recherche privée d'une autre organisation.

   Il vérifie aussi que `total_estimate` (public, et privé d'un tiers) ne change pas au démarrage de l'organisation canari (INV-9).
7. **Écart signalé** : le seed complet de `DATABASE_DESIGN.md` §18.3 n'est pas réalisé par E11.8 ; il reste à planifier.

## Options écartées

- **Brouillons seuls** (aucune page archivée) : n'éprouverait ni l'archivage, ni l'index de recherche privé, ni les compteurs.
- **Chaînes stockées dans une table** : une donnée de plus à protéger et à migrer ; le mot fixe suffit à la sonde.
- **Commande permise en production dès maintenant** : la production n'a pas encore de sonde (E15.6) ; un canari sans sonde donne une fausse assurance.
- **Opération de journal propre au canari** : `ORGANIZATION_CREATED` sert à toute création d'organisation ; l'acteur `system:canary` suffit à distinguer l'origine.
- **Seed complet dans cette tâche** : dépasse nettement le périmètre d'E11.8.

## Conséquences

- Code : commande CLI, logique partagée avec `seed-dev`, test de sécurité. Pas de migration. Cible `make canary`.
- Le document canari est en `internal_visibility = restricted` (H-21) : même les autres auteurs de l'organisation ne le lisent pas.
- Codes de sortie de la commande : 0 succès (journal technique `canary_organization_ready`, identifiants seulement) ; 1 refus d'environnement (`bootstrap_canary_refused`) ou organisation principale absente (`bootstrap_canary_main_organization_missing`) ; 2 configuration ou arguments invalides. `seed-dev` reste limité à `dev` et journalise `seeded=["canary_organization"]`.
- Modules : `admin` dépend désormais aussi de `documents` et `archiving`, par leurs `api.py` (autorisé par les couches ; `backend/scripts/check_module_boundaries.py` mis à jour, `ARCHITECTURE.md` §5.1).
- Test (E11.8b) : `tests/security/test_canary_leak.py` utilise le vrai rendu WeasyPrint quand il est disponible, sinon un double qui produit un vrai PDF avec tout ce qu'il reçoit (texte et métadonnées) ; il n'est jamais sauté. Il ne publie qu'une page partielle.
- Données : une organisation canari en `dev` et `staging` ; rejouer la commande ne change rien.
- Journal : nouvelle opération `ORGANIZATION_CREATED` au catalogue (`DOMAIN_MODEL.md` §12).
- Documentation : `SECURITY_MODEL.md` §19 (§20 avec E11.8b), `DEPLOYMENT.md` §5 et §16, `DATABASE_DESIGN.md` §18.3.
- Réversibilité : la commande n'a pas d'effet en production ; E15.6 lèvera la restriction et ajoutera la sonde.
