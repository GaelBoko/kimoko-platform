# RCT-E12-08 — Retrait d'une page après la révocation d'un consentement

| | |
|---|---|
| Tâche | E12.3 |
| Version minimale | `main` après fusion d'E12.3 |
| Durée | ~40 min |
| Règles vérifiées | H-11, H-23, INV-1, INV-3, INV-5, INV-6, INV-9, INV-12, ADR 0087 |

## Objectif

Vérifier que la révocation d'un consentement retire sa page de toutes les publications qui la contiennent : zone publique, bucket, recherche et OAI-PMH. Les autres pages doivent rester en ligne, la page archivée intacte, et la publication doit être retirée par le système quand plus aucune page ne reste.

## Prérequis

- `make dev`, `make migrate` et `make seed` ; les workers `default` et `publisher` tournent.
- Ben (auteur), un membre d'une autre organisation.
- Un document « Mouyondzi » publié **en entier** avec trois pages archivées :
  - la page 2 porte le texte `canarie123` et un consentement `ACCORD` sur un de ses blocs (voir RCT-E4-06) ;
  - la page 3 est un erratum de la page 2.
- `PUB` désigne la publication.
- Raccourcis : `API`, `PUBURL`, `SQL_PRIV`, `SQL_PUB` comme dans RCT-E12-02.

## Données

Fictives.

## Étapes

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 1 | Avant : pages 1, 2, 3 sur le portail, `curl -sk "$PUBURL/search?q=canarie123"`, `$SQL_PUB "SELECT number, corrects_page_number, errata_page_number FROM pub.page ORDER BY number"`, `$SQL_PUB "SELECT public_page_count FROM pub.publication"` | Trois pages, renvois 2 ↔ 3, recherche trouve la page 2, compte 3. | | |
| 2 | Le membre de l'autre organisation : `POST $API/consents/$ACCORD/revoke` | `404` ; rien ne change. | | |
| 3 | Ben : `POST $API/consents/$ACCORD/revoke` | `200`, `valid` = `false`. | | |
| 4 | Attendre, puis `$SQL_PRIV "SELECT status FROM procrastinate.procrastinate_jobs WHERE task_name = 'publication.on_consent_revoked' ORDER BY id DESC LIMIT 1"` | `succeeded`. Aucun texte de page dans `docker logs kimoko-worker-publisher`. | | |
| 5 | Portail : page 2, `curl -sk -i $PUBURL/publications/<org>/<slug>/pages/2`, recherche `canarie123` | `404`, sans mention de retrait ; la recherche ne trouve rien. | | |
| 6 | Pages 1 et 3 sur le portail | Toujours affichées ; la page 3 ne renvoie plus vers la page 2. | | |
| 7 | `$SQL_PUB` (requête de l'étape 1) | Pages 1 et 3, aucun renvoi ; `public_page_count` = 2. | | |
| 8 | Bucket `public` sous `<organization_id>/<PUB>/` | Plus aucun objet de la page 2 ; ceux des pages 1 et 3 présents. | | |
| 9 | OAI-PMH `ListRecords` | L'enregistrement de la publication est servi, sans le texte `canarie123`, avec une date mise à jour. | | |
| 10 | `$SQL_PRIV "SELECT public_number, withdrawn_at FROM app.publication_page WHERE publication_id = '<PUB>' ORDER BY public_number"` et `deleted_at` dans `app.public_representation` | Page 2 : `withdrawn_at` rempli, ses fichiers `deleted_at` remplis ; pages 1 et 3 inchangées. | | |
| 11 | Historique : `$SQL_PRIV "SELECT event, actor_id, details FROM app.publication_history WHERE publication_id = '<PUB>' ORDER BY occurred_at DESC LIMIT 1"` | `PAGE_REMOVED`, sans acteur, `details` : `page_id`, `number` = 2, `cause` = `consent_revoked`, `consent_id`. | | |
| 12 | Journal : `$SQL_PRIV "SELECT actor_system, details FROM app.audit_log WHERE operation = 'PUBLICATION_PAGE_REMOVED'"` | Une ligne, acteur `system:consent-revocation` ; ni texte ni nom de personne. | | |
| 13 | La page archivée : `$SQL_PRIV "SELECT state, number, sealed_hash FROM app.page WHERE document_id = '<DOC>' ORDER BY number"` | Inchangée (INV-1). | | |
| 14 | Relancer le job (rejouer l'événement) ou attendre un nouvel essai | Rien ne change : pas de seconde ligne `PAGE_REMOVED`. | | |
| 15 | Reconstruire la copie publique : `uv run kimoko publisher rebuild --org <slug>` | Même état public qu'à l'étape 7 (la page 2 ne revient pas). | | |
| 16 | **Publication suspendue.** Sur une autre publication à deux pages, suspendre (RCT-E12-02), révoquer le consentement d'une page, puis reprendre | Pendant la suspension, seule la zone privée change ; après la reprise, seule l'autre page est publiée. | | |
| 17 | **Dernière page.** Sur une publication à une page, révoquer son consentement | Publication `withdrawn`, demande `withdrawn`, historique `WITHDRAWN` avec `details.cause` = `consent_revoked`, journal `PUBLICATION_WITHDRAWN`, portail `404`, OAI `deleted`. | | |
| 18 | Chercher `canarie123` dans `kimoko_public`, le bucket `public`, `app.audit_log` et `docker logs` des workers | Aucune occurrence. | | |

## Remise en état

Base de développement seulement : `make reset-dev` puis `make migrate seed`.

## Historique
| Date | Version | Testeur | Résultat | Remarques |
|---|---|---|---|---|
