# RCT-E12-05 — Signaler un contenu public

| | |
|---|---|
| Tâche | E12.2a1 |
| Version minimale | `main` après fusion d'E12.2a1 |
| Durée | ~30 min |
| Règles vérifiées | ARCH-07, INV-3, INV-9, H-12, API-18, ADR 0074, ADR 0086 |

## Objectif

Vérifier qu'un visiteur peut signaler un contenu publié et que le signalement est déposé dans la zone publique. Points contrôlés :

- le jeton anti-robot : usage unique, valable de 3 s à 30 min ;
- l'origine du portail est exigée ;
- la réponse `202` est identique pour un contenu inconnu ou non public (INV-9) ;
- la limite de débit ;
- le message et le contact n'apparaissent nulle part dans la zone publique ni dans les journaux.

La relève vers l'organisation est vérifiée par RCT-E12-06 ; le traitement (liste, résolution) relève d'E12.2b.

## Prérequis

- `make dev`, `make migrate` et `make seed`.
- Alembic public à `e12_2a_public_incoming_report`. Le secret `infra/compose/secrets/report_challenge_key` est créé par `make dev` (`gen-dev-secrets.sh`).
- Une publication `published` de Ben (auteur), d'identifiant public `<org>/<slug>`, avec une page publiée de numéro connu `N`. Une publication `withdrawn` `<org>/<slug_w>`.
- Raccourcis :
  - `PUBURL=https://portail.kimoko.localhost/public/v1` (ajouter `-k` à `curl` si besoin) ;
  - `ORIGIN=https://portail.kimoko.localhost` ;
  - `SQL_PUB='docker exec -u postgres kimoko-database psql -d kimoko_public -c'`.
- Obtenir un jeton : `T=$(curl -sk $PUBURL/reports/challenge | jq -r .challenge_token)`, puis **attendre au moins 3 secondes** avant de l'utiliser.
- Envoyer un signalement :
  ```
  curl -sk -i -X POST $PUBURL/reports -H "Origin: $ORIGIN" -H 'Content-Type: application/json' \
    -d '{"publication":"<org>/<slug>","page_number":N,"reason":"error","message":"MSG-RCT-E12-05","contact":"visiteur@example.org","challenge_token":"'$T'"}'
  ```
- La limite est de 5 signalements par heure et par IP : au besoin, relancer `public-api` entre deux groupes d'étapes (`docker restart kimoko-public-api`), ce qui vide aussi les jetons déjà servis.

## Données

Fictives. Le message `MSG-RCT-E12-05` et le contact `visiteur@example.org` servent de canaris.

## Étapes

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 1 | `curl -sk -i $PUBURL/reports/challenge` | `200` ; `{"challenge_token": "…"}` ; en-tête `Cache-Control: no-store`. | | |
| 2 | Envoyer un signalement avec le jeton **aussitôt** obtenu (moins de 3 s) | `400`, `code: REPORT_CHALLENGE_INVALID`. Rien dans `$SQL_PUB "SELECT count(*) FROM pub.incoming_report"`. | | |
| 3 | Attendre 3 s, renvoyer avec le même jeton | `202`, `{"received": true}`, `Cache-Control: no-store`. Une ligne dans `pub.incoming_report`. | | |
| 4 | Renvoyer une seconde fois avec le même jeton | `400 REPORT_CHALLENGE_INVALID` (usage unique). | | |
| 5 | Nouveau jeton, envoi sans en-tête `Origin`, puis avec `Origin: https://ailleurs.example` | `400 REPORT_CHALLENGE_INVALID` dans les deux cas ; rien d'écrit. | | |
| 6 | Jeton modifié (un caractère changé) ; jeton `abc` | `400 REPORT_CHALLENGE_INVALID`. | | |
| 7 | Corps invalide : `reason: "spam"`, puis un champ inconnu `"x": 1`, puis un message de 4001 caractères | `422` à chaque fois. | | |
| 8 | Nouveaux jetons, quatre signalements : publication `<org>/inconnue`, publication retirée `<org>/<slug_w>`, page `9999` de la publication publiée, autre organisation `autre/<slug>` | Les quatre réponses sont **identiques** à l'étape 3 (`202`, même corps). `pub.incoming_report` n'a pas de ligne de plus (INV-9). | | |
| 9 | En tant que `public_reader` : `docker exec -u postgres kimoko-database psql -d kimoko_public -c "SET ROLE public_reader; SELECT * FROM pub.incoming_report"` | `permission denied` : la zone publique ne relit pas les signalements. | | |
| 10 | Canaris : `docker logs kimoko-public-api`, réponses `GET $PUBURL/publications`, recherche `GET "$PUBURL/search?q=MSG-RCT-E12-05"`, OAI-PMH | Aucune occurrence de `MSG-RCT-E12-05` ni de `visiteur@example.org`. | | |
| 11 | Débit : après `docker restart kimoko-public-api`, six signalements valides en moins d'une heure | Cinq `202`, puis `429 RATE_LIMITED` avec `Retry-After`. Les `GET` publics restent servis. | | |

## Remise en état

Base de développement seulement : `make reset-dev` puis `make migrate seed`.

## Historique

| Date | Version | Testeur | Résultat | Remarques |
|---|---|---|---|---|
| 28/12/2026 | task/E12.2a1-receive-reports | | non jouée | Écrite avec la tâche (démos en pause). |
