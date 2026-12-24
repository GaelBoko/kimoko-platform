# 0072 — Publication d'une demande prête : événement, raccordements, rejeu et transaction

- Statut : proposé
- Date : 23/12/2026
- Tâche : E11.3b (E11.3b1, E11.3b2, E11.3b3)
- Règles concernées : INV-3, INV-8, INV-9, INV-11, R16, H-18, H-23 ; ADR 0003, 0068, 0069, 0070, 0071

## Contexte

E11.3a (ADR 0071) a posé les briques d'écriture de la zone publique. E11.3b publie une demande passée à `ready`. Pour cela, il faut répondre à six questions que le pack ne tranche pas :

- **Déclencheur.** ARCHITECTURE §10 nomme la tâche `publication.generate_public_copy` (déclencheur « campagne `ready` »), mais aucun événement ne porte ce passage. Une demande entre en `ready` de deux façons : à la fin d'une campagne (`complete_campaign`, handler sur la file `default`) et par la levée d'un doute (`POST /publication-check-results/{id}/override`).
- **Chargement du handler.** La règle `publisher-only` (`scripts/check_module_boundaries.py`) interdit d'importer `publication/publisher/` hors du publisher et des points d'entrée. Un handler placé dans `publication/handlers.py` ne pourrait donc pas l'appeler. Or `worker.module_blueprints` ne charge que les `kimoko.modules.<m>.handlers` et `.tasks`.
- **Ressources des tâches.** `JobResources` est dans `core`, qui ne peut nommer ni `PublicZone` ni `PublisherSettings`. Les façades `storage.api.object_store` et `key_provider` sont typées pour `ApiSettings | WorkerSettings`.
- **Rejeu.** L'ordre d'écriture (ARCHITECTURE §12.6 : bucket, puis `pub`, puis zone privée) laisse une fenêtre : `pub` peut être validé alors que la transaction privée est annulée. Au rejeu, aucune ligne privée n'existe encore. De nouveaux identifiants créeraient alors une seconde publication active dans `pub`.
- **Durée de transaction.** Le rendu d'une page partielle peut durer jusqu'à 120 s (ADR 0069, 0070), alors que le handler s'exécute dans un `UnitOfWork` privé.
- **Contenu public.** Il reste trois points ouverts : une seconde publication du même document, les renvois d'erratum vers une page non publiée et l'enregistrement OAI qu'exige `write_publication`.

## Décision

1. **Événement `PublicationReady`** (`request_id`, `document_id`, `run_id`), écrit dans l'outbox dans la même transaction que chacun des deux passages à `ready` :
   - par `complete_campaign` quand la campagne laisse passer ;
   - par la levée d'un doute quand la demande va `needs_correction → checking → ready`.

   Charge utile : identifiants seulement (jamais la raison de la levée). Sans abonné, le répartiteur ne crée aucun job : l'événement peut précéder son handler.
2. **Handler dans le publisher.** `publication/publisher/handlers.py` porte le `blueprint` du publisher. `worker.EXTRA_HANDLERS` le charge après les `handlers.py` et `tasks.py` des modules (`worker.py` est un point d'entrée, autorisé par `publisher-only`). Le handler `publication.generate_public_copy` s'abonne à `PublicationReady` sur la file `publication` (E11.3b3). Le nom reprend celui d'ARCHITECTURE §10.
3. **Ressources.**
   - `JobResources.public_zone: object | None` n'est rempli que par `worker-publisher`. Il est typé `object` parce que `core` ne nomme pas le publisher, et le handler le restreint par `isinstance(PublicZone)`.
   - `PublicZone.settings` (`PublisherSettings`, `None` seulement dans les tests des écritures publiques) donne au publisher le stockage privé et le service de clés.
   - Les façades `storage.api` acceptent un `Protocol` structurel de réglages au lieu de types nommés.
4. **Lecture privée par les façades** (E11.3b1). Ce sont des lectures sans contrôle de droits, pour l'acteur système, dans un `UnitOfWork` à la portée de l'organisation (la RLS isole) :
   - `documents` : document, pages et blocs du périmètre avec leurs métadonnées publiques ;
   - `identity` : slug et nom de l'organisation ;
   - `archiving` : rendu HTML sûr du texte ProseMirror, et `SealVerification.examine` pour relire et déchiffrer les fichiers. Un fichier non intact refuse la publication.
5. **Rejeu sans doublon.**
   - Si une `publication` privée existe pour la demande (`request_id` unique), le publisher reprend ses identifiants et ceux de ses `publication_page`.
   - Sinon, il cherche dans `pub` une publication active de même organisation et même slug : il reprend son `id`, et les identifiants de pages par numéro.
   - Dans les autres cas, il crée de nouveaux identifiants par `core.ids`.

   Les clés du bucket (ADR 0071) et les lignes `pub` restent ainsi identiques d'un passage à l'autre.
6. **Une seule transaction privée.** Tout le travail se fait dans la transaction du handler, la demande verrouillée (`FOR UPDATE`) :
   - relecture de l'état et de la dernière campagne (INV-11) ;
   - nouvelle résolution du périmètre (INV-3) ;
   - lecture, rendu, écriture du bucket, puis de `pub` (une transaction publique) ;
   - écritures privées : `publication`, `publication_page`, `public_representation` avec `block_id`, `publication_history` `PUBLISHED`, journal `PUBLICATION_PUBLISHED`, outbox `PublicationPublished`, `ready → published` ;
   - enfin, la purge du cache.

   Le verrou empêche une annulation ou un retrait concurrent pendant le rendu. Aucun `idle_in_transaction_session_timeout` n'est configuré aujourd'hui.
7. **Seconde publication du même document.** Le slug public est celui du document, et `uq_publication_active_slug` refuse une seconde publication active. Dans ce cas, le job échoue et reste visible à la supervision. Point ouvert : aucun suffixe n'est inventé.
8. **Erratum.** `errata_page_number` et `corrects_page_number` ne sont renseignés dans `pub` que si l'autre page est publiée dans la même publication. Sinon, le numéro révélerait l'existence d'une page privée (INV-9).
9. **OAI.** Un Dublin Core minimal (titre, organisation, identifiant, date, langue, licence) est écrit dès E11.3b. Le format complet et sa validation viennent en E11.5.
10. **Découpage** : E11.3b1 (événement, raccordements, façades de lecture), E11.3b2 (assemblage pur de `PublicationContent` et des lignes `public_representation`, écritures privées), E11.3b3 (service, handler, tests canari, « Non sourcé » (INV-8), idempotence et rendu WeasyPrint réel).

**Garde de slug (E11.3b3, validée par Gael).** Elle complète les décisions 1, 5 et 7 :

- Avant toute écriture, une publication privée active (`published`, `suspended`) de même organisation et même slug, mais d'une autre demande, refuse la publication (`slug_taken`).
- Les identifiants d'une publication `pub` active de même slug ne sont repris que si aucune ligne privée d'une autre demande ne les porte. Sinon, le publisher écraserait le contenu `pub` d'une autre publication avant que l'insertion privée n'échoue sur `uq_publication_active_slug`. Ce cas refuse aussi (`slug_taken`).

## Options écartées

- **Handler dans `publication/handlers.py`** : il ne peut pas importer le publisher (`publisher-only`). Assouplir la règle ouvrirait les identifiants publics à tout le module.
- **Typer `JobResources.public_zone` dans `core`** : `core` n'a pas le droit de nommer le publisher.
- **Identifiants uuid5 dérivés de la demande** : rejeu simple, mais écart à la règle « identifiants par `core.ids` » (UUIDv7).
- **Écrire la ligne privée `publication` avant `pub`** : l'état privé dirait « publié » avant que ce soit vrai (ARCHITECTURE §12.6).
- **Rendu hors transaction, puis revérification avant écriture** : la transaction serait plus courte, mais il faudrait deux lectures et un contrôle de concurrence de plus. Option à reprendre si un délai d'inactivité de transaction est configuré.
- **Suffixe automatique du slug** : il changerait l'identifiant public stable (H-18). C'est une décision métier.

## Conséquences

- **Code** : `publication/events.py` (`PublicationReady`), `services/campaigns.py` et `services/requests.py` (émission), `worker.py` (`EXTRA_HANDLERS`, `job_resources(public_zone=…)`), `core/jobs.py` (`public_zone`), `publisher/zone.py` (`settings`), `publisher/handlers.py` (`blueprint`), façades `documents`, `identity`, `archiving` et `storage`.
- **Données** : aucune migration en E11.3b1. Les écritures privées et publiques arrivent en E11.3b2 et E11.3b3.
- **Exploitation** : une transaction privée peut rester ouverte pendant le rendu, soit environ 120 s par page partielle au plus. À surveiller quand un délai d'inactivité sera fixé (DEPLOYMENT).
- **E11.3b2** : `publisher/assembly.py` (pur) construit `PublicationContent`, les lignes `publication_page` et `public_representation`, et les fichiers à téléverser avec leurs clés. `media_key` = `light_copy` pour une image, copie nettoyée pour un PDF de bloc ; audio refusé ; un média ou une copie manquants refusent la page. Citation sous le titre public de la demande. `validated_by_name` = `display_name` du membre. Sources publiques et attributions vides en phase 1. Errata (décision 8) : le plus récent si plusieurs. Dublin Core minimal : `title`, `publisher`, `identifier`, `date`, `language`, et `rights` si licence. `resolve_ids` applique la décision 1. `publisher/repositories/private_writes.py` écrit les lignes privées (`insert_publication`, `existing_publication`).
- **E11.3b3** : `publisher/service.py` (`publish_ready_request`) et le handler `publication.generate_public_copy` (file `publication`, `worker-publisher`). Étapes, dans la transaction privée, la demande verrouillée :
  1. rien ne se passe si la demande n'est plus `ready` ou si la campagne de l'événement n'est plus la dernière ;
  2. les règles bloquantes de la campagne doivent être `passed` (INV-11) ;
  3. le périmètre est résolu de nouveau (INV-3) et la source privée lue ;
  4. garde de slug (complément de la décision 7) ;
  5. copie du contenu : choix des blocs (INV-8, INV-12), lecture des fichiers par `SealVerification.examine`, fichiers publics par le `PublicCopyMaker` ;
  6. assemblage, puis écritures dans l'ordre d'ARCHITECTURE §12.6 : bucket `public`, `pub`, lignes privées, journal, outbox, `ready → published`, purge du cache.

  Codes de `PublishError` : `slug_taken`, `checks_not_ready`, `source_missing`, `organization_missing`, `nothing_to_publish`, `archived_files_not_intact`, `block_type_not_publishable`. Acteur système `system:publisher`. Journal `PUBLICATION_PUBLISHED` (objet `publication` ; `request_id`, `run_id`, `pages`, `partial_pages`, `files`) et événement `PublicationPublished` (`publication_id`, `request_id`, `document_id`) dans la même transaction. Les positions des mots viennent de `ingestion.api.read_word_positions`, car elles sont hors du sceau (H-20) : le seau `derivatives` et la clé de l'organisation sont lus par le publisher, et le copieur les filtre avant tout (ADR 0068). Un `PublicCopyMaker` est créé par job et fermé à la fin (`finally`). Une zone sans réglages ou sans `public_zone` fait échouer le job (`RuntimeError`), jamais une publication vide.
- **Réversibilité** : l'événement sans abonné est inoffensif. Retirer `EXTRA_HANDLERS` ou `public_zone` ne touche aucune donnée.
- **Points ouverts** : seconde publication active du même document (décision 7) ; audio non publiable (ADR 0067) ; XMP des images incluses dans un PDF non parcourus (ADR 0069) ; dates de la publication NULL (`app.document` n'a pas de dates).
