# 0003 — Séparation physique des zones privée et publique, publisher seule passerelle

- Statut : accepté (par Gael le 01/12/2026)
- Date : 30/11/2026
- Tâche : E0.5
- Règles concernées : INV-3, INV-4, INV-5, INV-9 ; R14, R16, R21 ; H-12, H-23

## Contexte

Décisions ✅ du document global (§3.1) : rien n'est public par défaut ; seul l'archivé peut être publié ; la version publique est une **copie publique séparée** (texte, index et API publics distincts), pas un assemblage à la volée ; un visiteur ne peut jamais obtenir un extrait d'une page privée, même indirectement ; un portail public partagé reçoit les publications de toutes les organisations.

Un simple indicateur « public » sur les tables privées ferait reposer la confidentialité sur l'absence de bug dans chaque requête. Une fuite serait alors définitive.

## Décision

Deux zones physiquement séparées, une seule passerelle (`docs/ARCHITECTURE.md` §3) :

- **Zone privée** : API privée, workers, base `kimoko_private`, buckets `working`, `archive`, `derivatives`, Keycloak, OpenBao, ClamAV.
- **Zone publique** : API publique en lecture seule (rôle PostgreSQL `public_reader`), base `kimoko_public` (schéma `pub`), bucket `public`, portail Next.js.
- **Seule passerelle** : le worker `publisher` (`modules/publication/publisher/`), avec le rôle `publisher_writer` et la clé d'écriture du bucket `public`. Ces identifiants ne sont injectés **que** dans `worker-publisher`.
- `public-api` et `main_public_api.py` n'importent jamais `kimoko.modules.*` et ne reçoivent aucune variable `PRIVATE_*`, `S3_PRIVATE_*`, `OPENBAO_*`, `KEY_*`.
- La copie publique est générée une fois (une page archivée ne change plus), nettoyée (métadonnées cachées), et supprimée au retrait ou à l'expiration (H-23).
- En pilote, une seule instance PostgreSQL et MinIO héberge les deux zones ; l'isolation repose sur des bases, rôles, clés et réseaux Docker distincts sans droits croisés. Instances séparées recommandées après le pilote.

## Options écartées

| Option | Raison |
|---|---|
| Colonne `is_public` sur les tables privées, API publique filtrant | Une seule erreur de filtre expose un contenu privé ; contraire à la décision ✅ « copie publique séparée ». |
| Vue SQL publique sur la base privée | Le service public aurait un identifiant vers la zone privée. |
| Génération des pages publiques à la volée depuis le privé | Même risque, et coût répété pour un contenu qui ne change plus. |

## Conséquences (code, données, migration, réversibilité)

- Deux arbres de migrations Alembic (`private`, `public`) et deux bases.
- Tests obligatoires : `tests/security/test_compose_isolation.py` (variables par service), contrats `import-linter`, tests canaris (aucune fuite vers le public, un compteur ou une autre organisation).
- `kimoko publisher rebuild --org <slug>` permet de reconstruire la zone publique à partir de la zone privée : la zone publique est entièrement dérivée et jetable.
- Réversibilité : faible et voulue ; tout assouplissement exige un nouvel ADR accepté.
