# 0080 — Le publisher ajoute une page future à la publication en ligne

- Statut : proposé
- Date : 26/12/2026
- Tâche : E11.7b
- Règles concernées : INV-3, INV-5, INV-6, INV-9, INV-11, INV-12, R15, H-03 ; ADR 0071, 0072, 0073, 0079

## Contexte

E11.7a (ADR 0079) lance une campagne limitée à une page future. Quand tout est `passed`, elle émet `PublicationPageReady` (`request_id`, `publication_id`, `document_id`, `page_id`, `run_id`), mais cet événement n'a pas encore d'abonné. E11.7b ajoute la page à la publication en ligne sans nouvelle validation humaine (R15).

Le pack ne tranche pas cinq points :

- **Écriture de `pub`.** `write_publication` réécrit une publication entière et supprime les pages absentes du contenu fourni. Il ne convient donc pas à l'ajout d'une seule page.
- **Délai entre la campagne et le job.** L'auteur peut couper `include_future_pages`, l'organisation peut couper `publication.auto_publish_future_pages`, et la publication peut être suspendue entre les deux.
- **Renvois d'erratum.** La page ajoutée peut corriger une page publiée. Elle peut aussi être corrigée par un erratum déjà publié, ce qui arrive quand l'erratum est passé avant elle.
- **Cohérence avec `publisher rebuild`.** La reconstruction (ADR 0073) refait la publication à partir des lignes enregistrées. Elle ne doit trouver aucun écart après un ajout.
- **Signalement.** Rien n'indique s'il faut un événement de domaine pour l'ajout, ni que faire d'un refus du publisher.

## Décision

1. **Handler `publication.add_future_page`** dans `publication/publisher/handlers.py`, abonné à `PublicationPageReady`, file `publication` (`worker-publisher`). Sans `PublicZone` ou sans ses réglages, le job échoue, comme `publication.generate_public_copy`.
2. **Service `publisher/future_pages.py` (`add_future_page`)**, dans la transaction privée du handler :
   - **Verrous.** D'abord le verrou d'organisation en mode partagé (ADR 0073), puis la demande et enfin la publication, chacune `FOR UPDATE`.
   - **Revérifications.** Le job ne fait rien et réussit si l'une des conditions suivantes n'est plus remplie :
     - la demande et la publication sont `published` ;
     - le périmètre est toujours « document entier » avec `include_future_pages` ;
     - le réglage `publication.auto_publish_future_pages` est toujours actif (H-03 revérifiée : choix le plus prudent) ;
     - la campagne de l'événement est la plus récente de la page (`checks.read_last_page_run`) ;
     - la page n'a jamais été dans la publication (une page retirée n'est jamais rajoutée).
   - **INV-11.** Toutes les règles bloquantes actives de cette campagne sont `passed`, revérifiées ; sinon `PublishError("checks_not_ready")`.
   - **INV-3 et INV-12.** Le périmètre de la demande est résolu de nouveau, puis seule cette page est gardée : un bloc exclu ou sacré reste hors de la copie, même si la campagne est passée. Les fichiers sont produits par `build_page_inputs`, comme pour une publication.
   - **Rejeu.** L'identifiant de la page `pub` de même numéro est repris s'il existe : c'est le cas d'un `pub` écrit dont la transaction privée a été annulée. On garde ainsi les mêmes clés et on évite un doublon. Sinon, un nouvel identifiant vient de `core.ids`.
   - **Écritures** dans l'ordre d'ARCHITECTURE §12.6 :
     - bucket `public` ;
     - `pub`, en une transaction publique ;
     - lignes privées : `publication_page`, `public_representation`, historique `PAGE_ADDED` (`page_id`, `run_id`, `number`, `is_full_page`, `file_count`) et journal `PUBLICATION_PAGE_ADDED` (objet `publication`, identifiants et compteurs seulement) ;
     - enfin la purge du cache.
3. **`public_zone.add_page`.** Il écrit la page, ses blocs et son `search_entry`, et met à jour les renvois d'erratum des pages publiées concernées. Il recompte `public_page_count` sur `pub.page` et avance `updated_at` et le `datestamp` OAI, ce qui permet aux moissonneurs de voir le changement. Aucune autre page n'est touchée, et `published_at` reste celui de la publication.
4. **Erratum** (ADR 0072, décision 8, dans les deux sens). Un numéro n'est renseigné que si l'autre page est publiée dans la même publication (INV-9). La règle est celle d'`assembly._errata` :
   - la nouvelle page reçoit `corrects_page_number` ;
   - la page qu'elle corrige reçoit `errata_page_number` si la nouvelle page en est l'erratum le plus récent ;
   - un erratum déjà publié de la nouvelle page reçoit `corrects_page_number`, et la nouvelle page reçoit son `errata_page_number`.

   `CatalogPage` (façade `documents`) porte `corrects_page_id` pour ce calcul.
5. **Cohérence avec `publisher rebuild`.** Les fichiers ne dépendent pas de la date du jour (`today` ne sert qu'aux contrôles de nettoyage). Les renvois suivent la même règle, et la reconstruction relit les mêmes `publication_page`. Une reconstruction après un ajout refait donc la même zone publique, à `updated_at` et `datestamp` près, sans `mismatch`.
6. **Aucun nouvel événement de domaine.** Le pack n'en nomme pas et aucun abonné n'en a besoin. L'historique et le journal suffisent.
7. **Refus du publisher.** Un fichier non intact, un bloc audio (ADR 0067) ou une publication absente de `pub` (`public_publication_missing`, que répare `publisher rebuild`) font échouer le job. Celui-ci reste visible à la supervision, comme `publish_ready_request`. E11.7b n'écrit ni `CHECK_FAILED` ni notification : le retour vers l'auteur relève d'E11.7c.

## Options écartées

- **Réutiliser `write_publication`.** Il faudrait refaire toutes les pages déjà publiées et leurs fichiers à chaque ajout. Ce serait coûteux et risqué : une page dont la copie ne se referait plus à l'identique serait réécrite.
- **Ne pas revérifier H-03 au moment du job.** Une page serait publiée alors que l'auteur ou l'organisation vient de couper le mécanisme.
- **Émettre `PublicationPageAdded`.** Aucun abonné, et un nom absent du pack.
- **Notifier l'auteur dès E11.7b sur un refus du publisher.** La décision humaine sur une page bloquée est le périmètre d'E11.7c.

## Conséquences

- **Code** :
  - `publication/publisher/future_pages.py` et `publisher/handlers.py` (`add_page`) ;
  - `publisher/assembly.py` : `assemble_page` et `public_publication`, extraits sans changer `assemble` ;
  - `publisher/repositories/public_zone.py` : `add_page`, `PageLinks`, `page_id_by_number`, `publication_is_active` ;
  - `publisher/repositories/private_writes.py` : `insert_page`, insertions communes avec `insert_publication` ;
  - `publication/repositories/checks.py` : `read_last_page_run` ;
  - `documents/repositories/catalog.py` : `CatalogPage.corrects_page_id`.
- **Données** : aucune migration. `PAGE_ADDED` et `PUBLICATION_PAGE_ADDED` existaient déjà.
- **API** : aucun changement.
- **Réversibilité** : retirer le handler rend `PublicationPageReady` de nouveau inoffensif. Les pages ajoutées restent des pages publiées ordinaires, que `publisher rebuild` sait refaire.
- **Points ouverts** :
  - décision humaine sur une page bloquée, nouveau contrôle et lecture des campagnes de page dans l'API (E11.7c) ;
  - rattrapage à la reprise d'une publication suspendue (E12.1) ;
  - audio non publiable (ADR 0067).
