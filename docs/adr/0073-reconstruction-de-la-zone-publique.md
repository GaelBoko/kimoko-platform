# 0073 — Reconstruction de la zone publique (`publisher rebuild`)

- Statut : proposé
- Date : 25/12/2026
- Tâche : E11.3c
- Règles concernées : INV-3, INV-5, INV-6, H-23 ; ADR 0003, 0071, 0072 ; DEP-09

## Contexte

L'ADR 0003 pose que la zone publique est entièrement dérivée et jetable : `kimoko publisher rebuild --org <slug>` la refait à partir de la zone privée. E11.3c livre cette commande. Le pack ne dit pas :

- ce qu'il faut faire quand un fichier refait n'a plus la clé ou l'empreinte enregistrée ;
- le sort d'une publication `suspended`, dont l'état public n'est pas défini pour une reconstruction ;
- comment journaliser l'opération ;
- comment éviter qu'une publication tourne pendant une reconstruction, alors que le ménage du bucket `public` et de `pub` supprimerait ses objets.

Le rendu des fichiers publics est déterministe (vérifié sur deux conteneurs). `app_rw` ne peut pas modifier `public_representation.public_object_key`, `public_representation.sha256` ni `publication_page.public_sha256`.

## Décision

1. **Écart d'empreinte ou de clé : `mismatch`.** Chaque publication `published` est refaite dans sa propre transaction privée (verrouillée `FOR UPDATE`) à partir de ses pages, blocs et dates enregistrés. Si un fichier refait porte une clé ou une empreinte différente de celle de `public_representation`, ou si une page porte un `public_sha256` différent, rien n'est écrit pour cette publication. Son état public reste tel quel et la commande la signale `mismatch`. Les colonnes concernées ne peuvent pas être corrigées par `app_rw` : une correction silencieuse serait impossible et un écart doit être vu.
2. **Les publications `suspended` sont absentes de la zone publique** (hypothèse isolée, restrictive, H-23). Seules les publications `published` sont refaites. Toute publication `pub` active qui n'est pas `published` côté privé est retirée de `pub` (`withdraw_publication`, historique et empreintes conservés) et son cache est purgé.
3. **Journal `PUBLIC_ZONE_REBUILT`.** Objet `organization`, acteur système `system:publisher`, compteurs seulement : `rebuilt`, `withdrawn`, `refused`, `deleted_objects` (INV-6). Aucune ligne `publication_history` : la reconstruction ne change l'état d'aucune publication. L'entrée est écrite dans la transaction qui tient le verrou de l'organisation.
4. **Verrou d'organisation.** `pg_advisory_xact_lock(hashtextextended('kimoko.publisher:{organization_id}', 0))`. Chaque publication (`publish_ready_request`) le prend en mode partagé, la reconstruction en mode exclusif pour toute sa durée. Aucune publication ne tourne donc pendant une reconstruction, et plusieurs publications peuvent encore se suivre entre elles.
5. **Objets orphelins.** Tout objet sous `{organization_id}/` du bucket `public` que ne nomme aucun fichier enregistré (non supprimé, page non retirée) d'une publication `published` est supprimé. Le préfixe seul délimite l'organisation (INV-5) : les autres organisations ne sont ni lues ni touchées.
6. **Contenu repris tel qu'enregistré.** Pages, blocs, dates et slug enregistrés servent d'entrée. Le périmètre de la demande n'est pas résolu de nouveau (INV-3 : seul ce qui a été publié est refait ; les pages futures relèvent d'E11.7). Les identifiants des blocs `pub` sont réattribués à chaque écriture (ADR 0071) : la reproduction « exacte » les exclut.
7. **Exécution et codes de sortie.** La commande tourne dans le conteneur `worker-publisher`, seul porteur des identifiants d'écriture publics : `docker compose exec worker-publisher kimoko publisher rebuild --org <slug>`. Code 0 : reconstruction complète. Code 1 : au moins une publication refusée (`mismatch`, `source_missing`, `archived_files_not_intact`…), les autres sont faites. Code 2 : erreur de configuration ou slug inconnu.

## Options écartées

- **Mettre à jour la clé ou l'empreinte enregistrées** : `app_rw` n'en a pas le droit, et ce serait effacer la trace d'un défaut de déterminisme ou d'une altération.
- **Republier une publication `suspended`** : elle redeviendrait visible alors que la modération l'a retirée.
- **Une ligne `publication_history` par reconstruction** : l'historique décrit le cycle de vie d'une publication, qui ne change pas ici.
- **Verrou par publication seulement** : le ménage du bucket peut supprimer l'objet d'une publication en cours d'écriture.
- **Résoudre de nouveau le périmètre de la demande** : le résultat pourrait contenir des pages jamais autorisées ou nouvellement archivées (INV-3).

## Conséquences

- **Code** : `publisher/rebuild.py` (`rebuild_organization`), `publisher/repositories/recorded.py` (lectures des lignes enregistrées), `publisher/service.py` (verrou partagé), `publisher/repositories/private_writes.py` (`lock_publisher`), `publisher/bucket.py` (`list_keys`), `cli.py` (`publisher rebuild`), `AuditOperation.PUBLIC_ZONE_REBUILT`.
- **Données** : aucune migration.
- **Exploitation** : pendant une reconstruction, une publication attend le verrou. Une publication refusée reste dans l'état public qu'elle avait : l'exploitant analyse le code rapporté.
- **Réversibilité** : simple. La zone publique reste dérivée ; un nouvel appel refait le même état.
