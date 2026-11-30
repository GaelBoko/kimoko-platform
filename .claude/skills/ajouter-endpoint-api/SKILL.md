---
name: ajouter-endpoint-api
description: Ajouter ou modifier un endpoint de l'API Kimoko (privée /api/v1, publique /public/v1, OAI-PMH) : contrat OpenAPI, permissions via AccessPolicy, idempotence, erreurs problem+json, 404, client TS régénéré.
---

# Ajouter ou modifier un endpoint

## 1. Le contrat d'abord

1. Retrouver l'endpoint dans le catalogue (`docs/API_SPECIFICATION.md` §8 privée, §10 publique, §11 OAI-PMH) et, pour une action critique, son contrat détaillé (§9). S'il n'existe pas, il faut l'y ajouter dans la même PR.
2. Un endpoint réservé aux phases 2–4 (§14) ne se crée pas.
3. Appliquer les principes communs (§2) et les conventions de `CLAUDE.md` §9.5 :
   - ressources au pluriel ; action métier en `POST /<ressource>/{id}/<action>`, jamais un `PATCH state=…` ; variantes en suffixe `:<verbe>` (API-01) ;
   - `Idempotency-Key` obligatoire sur les `POST` d'action, `ETag` / `If-Match` sur les `PATCH` (§5) ;
   - pagination par curseur, aucun compteur exact au public (§6) ;
   - traitement long : `202 Accepted` + ressource d'état, jamais d'attente d'OCR ou de conversion dans la requête ;
   - champs `snake_case` anglais identiques au domaine (`DOMAIN_MODEL.md` §2).

## 2. Code

- `router.py` : déclaration seulement, aucune règle métier, **aucune vérification de droits** (`CLAUDE.md` §7.2, §10.1).
- Service : ordre de vérification de `docs/SECURITY_MODEL.md` §6.2 (TenantContext → chargement via `filter_query` → `require` → règles du domaine → écriture, journal, outbox).
- Permission : la cellule correspondante de la matrice (`SECURITY_MODEL.md` §5.3). Ressource inaccessible ou d'une autre organisation → **404** (`API_SPECIFICATION.md` §4, `CLAUDE.md` §10.1).
- Erreurs : exception typée de `core/errors.py`, code métier stable de `API_SPECIFICATION.md` §13 et `DOMAIN_MODEL.md` §13 ; un nouveau code s'ajoute aux deux tables et à `core/errors.py`.
- Opération métier : `AuditLog.append(...)` dans la même transaction ; nouvelle opération ajoutée au catalogue (`DOMAIN_MODEL.md` §12, `SECURITY_MODEL.md` §11).
- Schémas Pydantic avec `extra="forbid"` en entrée ; `operation_id` `<module>_<verbe>_<objet>`, tags, toutes les réponses d'erreur, en-têtes requis, descriptions en français (`API_SPECIFICATION.md` §15.1).
- API publique : lecture seule, rôle `public_reader`, aucun import de `kimoko.modules.*` (`CLAUDE.md` §7.1, §14).

## 3. Compatibilité

Vérifier la table de `API_SPECIFICATION.md` §15.2. Renommer, supprimer, changer un type ou un code d'erreur existant → `/v2` + ADR (skill `rediger-adr`).

## 4. Tests (`API_SPECIFICATION.md` §15.3)

- snapshot OpenAPI (`tests/contract/test_openapi_snapshot.py`) après `make openapi` ;
- `test_error_codes.py` ; Schemathesis sans `500` ;
- parité 404 (`tests/security/test_not_found_parity.py`) ;
- cellules de la matrice de permissions (`tests/security/test_permission_matrix.py`) ;
- idempotence (même clé → même réponse, un seul effet) et concurrence `If-Match` (un `200`, un `412`) quand ils s'appliquent ;
- **test canari** si l'endpoint expose des données (`CLAUDE.md` §11).

## Terminé quand

- `make openapi` exécuté : `contracts/*.json` et `frontend/packages/api-*` régénérés, jamais modifiés à la main (`CLAUDE.md` §6).
- `docs/API_SPECIFICATION.md` à jour si le contrat documenté change.
- Définition de « terminé » complète : `CLAUDE.md` §13.
