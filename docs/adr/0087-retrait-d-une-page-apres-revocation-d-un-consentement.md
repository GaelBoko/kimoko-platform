# 0087 — Retrait d'une page après la révocation d'un consentement

- Statut : accepté
- Date : 28/12/2026
- Tâche : E12.3
- Règles concernées : H-11, H-23, INV-1, INV-3, INV-5, INV-6, INV-9, INV-12 ; ADR 0067, 0072, 0073, 0080, 0083, 0084

## Contexte

E12.3 donne suite à l'événement `ConsentRevoked` (émis par `provenance` quand un consentement est révoqué). Le pack ne dit pas la même chose partout :

- `ARCHITECTURE.md` (handler `publication.on_consent_revoked`) parle de retirer « les pages concernées » ;
- `DOMAIN_MODEL.md` (§ consentement, tableau des actions) et `SECURITY_MODEL.md` (droits des personnes) parlent de retirer « les publications concernées ».

Le pack ne précise pas non plus :

- ce que devient une page quand le consentement ne porte que sur un de ses blocs ;
- ce que devient une publication dont la dernière page est retirée ;
- ce qui s'affiche au numéro retiré ;
- comment traiter une publication suspendue ;
- quelle opération inscrire au journal.

Gael a tranché ces sept points (choix recommandés validés le 28/12/2026).

## Décision

1. **La page est retirée, pas la publication.** Les autres pages restent en ligne. `DOMAIN_MODEL.md` et `SECURITY_MODEL.md` sont corrigés en ce sens.
2. **Un consentement sur un bloc retire toute la page**, même si le bloc était exclu de la publication. C'est l'option la plus prudente : la personne concernée ne doit plus voir la page qui la mentionne.
3. **Une publication sans page est retirée par le système** : `PublicationLifecycleService.withdraw_emptied`, acteur `system:consent-revocation`. Le motif est un code de cause fixe (`consent_revoked`) dans l'historique et le journal, jamais une personne ni un texte libre.
4. **Aucune mention publique au numéro retiré.** Le portail répond `404`. Les renvois d'erratum vers ce numéro sont effacés (INV-9) : `corrects_page_number` est mis à NULL, et `errata_page_number` est recalculé sur les errata restants.
5. **Toute révocation retire la page**, quelle que soit la portée du consentement révoqué.
6. **Nouvelle opération de journal `PUBLICATION_PAGE_REMOVED`.** Ses détails :
   - `request_id`, `state`, `files` (nombre d'objets supprimés du bucket) ;
   - `page_id`, `number` (numéro public), `cause`, `consent_id`.

   Ni motif ni personne n'y figurent. L'historique `PAGE_REMOVED` (déjà permis par `ck_publication_history_event`) porte les mêmes champs, sans acteur.
7. **Une publication suspendue n'est changée que côté privé.** La zone publique est déjà vide (ADR 0084). La reprise (`republish`) ne recopie pas la page, car elle exclut les pages dont `withdrawn_at` est rempli.

**Réalisation**

`publication.on_consent_revoked` (file `publication`, `worker-publisher`) appelle `publisher/page_removal.py`. Ce module est réutilisable par E12.4, `on_page_withdrawn`. Le traitement se fait dans cet ordre :

1. Le verrou publisher de l'organisation est pris en mode partagé (ADR 0073).
2. Pour chaque publication `published` ou `suspended` qui contient la page avec `withdrawn_at` NULL :
   1. la demande puis la publication sont verrouillées (`FOR UPDATE`) ;
   2. si la publication est `published`, la page est retirée de la zone publique : `pub.search_entry`, `pub.block`, `pub.page`, renvois d'erratum, `public_page_count` recompté, `datestamp` OAI mis à jour, puis les objets du préfixe `{org}/{publication}/{page}/` du bucket `public` sont supprimés ;
   3. côté privé : `publication_page.withdrawn_at` est rempli, `public_representation.deleted_at` des fichiers de la page aussi, puis l'historique `PAGE_REMOVED` et le journal `PUBLICATION_PAGE_REMOVED` sont écrits ;
   4. si plus aucune page ne reste, la publication est retirée par le système ;
   5. le cache est purgé.

Un rejeu ne trouve plus de page à retirer et ne change rien. `publisher rebuild` et `republish` refont le même état, et `add_future_page` ne reprend jamais une page retirée.

Aucune migration : les droits de mise à jour sur `withdrawn_at`, `deleted_at`, `state` et `ended_at` existent depuis E11.2a. L'opération de journal n'est contrainte que par un motif d'écriture.

## Options écartées

- **Retirer toute la publication.** Cette option prive le public des pages non concernées, sans gain pour la personne concernée.
- **Ne retirer que le bloc concerné.** La page reste reconnaissable par son contexte et son numéro, ce qui est contraire à H-11 dans le doute.
- **Laisser une mention « page retirée » au numéro.** Une telle mention signale qu'un contenu existait ; elle est écartée (choix 4).
- **Écrire la zone publique d'une publication suspendue.** Rien n'y est en ligne, et la reprise suffit.

## Conséquences

- **Code** : `publisher/page_removal.py`, handler `publication.on_consent_revoked`, `public_zone.remove_page`, fonctions privées dans `private_writes.py`, `PublicationLifecycleService.withdraw_emptied`, opération `PUBLICATION_PAGE_REMOVED` dans `core/audit.py`.
- **Données** : aucune migration.
- **Réversibilité** : une page retirée ne revient pas dans la même publication. L'auteur peut demander une nouvelle publication après un nouveau consentement. La page archivée et son sceau ne sont jamais touchés (INV-1).
- **Point ouvert** : une seconde publication active du même document est refusée par `uq_publication_active_slug`. Le cas « page dans deux publications » est donc traité par la boucle, mais il n'est pas testé de bout en bout.
