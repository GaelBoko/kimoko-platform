# 0093 — Export autonome d'un document : paquet BagIt, pierres tombales, `verify_export.py`, lien signé

- Statut : proposé
- Date : 30/12/2026
- Tâche : E13.4a (paquet, table, vérificateur) ; E13.4b (endpoints, tâche, lien, expiration, révocation)
- Règles concernées : INV-1, INV-4, INV-5, INV-6, INV-11 ; H-02, H-20 ; API-06 ; ADR 0031, 0039, 0091

## Contexte

`ROADMAP.md` E13.4 demande un export autonome d'un document (BagIt, Dublin Core, PREMIS, manifestes) et un script `verify_export.py` sans dépendance au code de la plateforme. Le critère d'acceptation : l'export d'un document scellé se vérifie hors plateforme. Le pack ne fixe ni la disposition du paquet, ni le sort des pages retirées, ni la table de suivi. `API_SPECIFICATION.md` (API-06) prévoit une « URL de téléchargement présignée » sur `GET /exports/{id}`. Le plan d'E13.4 a été validé par le propriétaire (choix C1 à C12).

## Décision

1. **Périmètre (C1)** : tout document qui a au moins une page archivée, scellé ou non ; l'état du document est noté dans `index.json`. Les brouillons ne sortent jamais.
2. **Paquet BagIt 1.0 (RFC 8493)**, construit par le domaine pur `archiving/domain/export_package.py` avec la seule bibliothèque standard :
   - à la racine : `bagit.txt`, `bag-info.txt` (`Payload-Oxum`), `manifest-sha256.txt`, `tagmanifest-sha256.txt`, `index.json`, `dc.xml` (Dublin Core, `oai_dc`), `premis.xml` (PREMIS 3 : un objet par fichier avec son empreinte, un évènement par scellement, retrait et export, l'agent logiciel `kimoko`), `verify_export.py` ;
   - sous `data/pages/<numéro sur 4 chiffres>/` : `manifest.json` (le manifeste scellé, dont la SHA-256 est `sealed_hash`), `rendition.pdf`, `blocks/<position>.*` (fichier du bloc, ou forme canonique d'un bloc texte dont la SHA-256 est `content_sha256`), `consents/<id>.*`.
3. **Page retirée (C3)**, effacée ou non : une pierre tombale dans `index.json` (numéro, `sealed_hash`, date de scellement, date de retrait, mention publique, effacement oui ou non) et un évènement PREMIS `deaccession` ; aucun fichier sous `data/`. Le vérificateur refuse un paquet qui contient un fichier d'une page retirée.
4. **Preuves de consentement incluses (C4)** : le manifeste scellé porte leur empreinte (ADR 0031), le sceau ne se vérifie pas sans elles.
5. **Ni texte reconnu, ni dérivés (C5)** : ils ne sont pas scellés (H-20).
6. **Dublin Core `creator` (C10)** : le nom affiché de l'auteur, puisque l'export est privé. Seul le nom technique du logiciel figure dans le paquet (`CLAUDE.md` §0.3).
7. **Intégrité (INV-11)** : le domaine refuse un manifeste dont l'empreinte n'est pas `sealed_hash` (`ExportIntegrityError`, futur `EXPORT_INTEGRITY_FAILED`) ; la tâche d'E13.4b vérifie le paquet complet avec `verify_export.py` avant de le déclarer `ready`. Tout écart donne `failed`, jamais `ready`.
8. **`verify_export.py` (C12)** : Python 3.9 ou plus récent, bibliothèque standard seule, lit un ZIP ou un dossier extrait, contrôle les deux manifestes BagIt, `Payload-Oxum`, chaque `sealed_hash`, la présence de chaque contenu scellé et l'absence de contenu des pages retirées. Source : `backend/src/kimoko/modules/archiving/export_tools/verify_export.py` (embarqué dans chaque paquet). Copie identique dans `backend/scripts/verify_export.py`, vérifiée par un test. Pas de dossier de premier niveau `tools/` (`CLAUDE.md` §6).
9. **Table `app.document_export`** : six états (`requested`, `building`, `ready`, `failed`, `expired`, `revoked`), transitions et états terminaux garantis par trigger, aucune suppression, RLS d'organisation plus politiques restrictives « demandeur seul », un export en cours par document et par demandeur (C9). Le ZIP est un `file_object` de rôle `export_package` (nouvelle valeur de `file_role`).
10. **Écart à API-06 (C2)** : `GET /exports/{id}` ne donne pas une URL S3 présignée mais un **lien signé de 60 s servi par l'API**, qui déchiffre en flux un ZIP stocké chiffré dans `working`. Une URL présignée exposerait un objet en clair ou demanderait de stocker le paquet en clair ; le lien signé garde le chiffrement au repos et la vérification des droits à chaque téléchargement. Livré en E13.4b ; `API_SPECIFICATION.md` est à jour.
11. **Paramètres (C9)** : durée de vie 7 jours, taille maximale 5 Gio, en paramètres d'organisation (E13.4b). **Révocation (C11)** : tout retrait de page, avec ou sans effacement, révoque les exports prêts du document (E13.4b). Livré en E13.4b2, voir point 13.
12. **Réalisation (E13.4b1)** :
    - le ZIP est chiffré en flux vers `working` (rien en clair sur un disque, même temporaire : `worker-default` a 1 Gio de mémoire et `/tmp` y est un `tmpfs`), puis relu par segments déchiffrés (`EncryptedReader`) pour que `verify_export.py` contrôle l'objet réellement stocké ;
    - la clé d'objet porte l'identifiant de l'export (`{org}/{document}/{export}/export_package.zip`), pas l'empreinte : elle n'est connue qu'à la fin du flux ; un nouvel essai réécrit le même objet ;
    - la tâche relit les droits du demandeur (INV-4) ; le second facteur attesté lors de la demande est porté par l'évènement, et par le lien signé pour le téléchargement (SEC-01) ;
    - avant `ready`, le document est verrouillé et ses pages relues : un retrait survenu pendant la construction fait recommencer la tâche ;
    - tout se passe dans une transaction : l'état `building` n'est pas visible de l'extérieur, un export passe de `requested` à `ready` ou `failed` ;
    - un export `ready` dont l'échéance est passée est montré `expired`, sans lien, avant même la purge quotidienne.
13. **Fin de vie (E13.4b2)** :
    - la tâche quotidienne `archiving.expire_exports` (01:20 UTC, une transaction par export) passe à `expired` les exports `ready` dont `expires_at` est dépassé. L'échéance est fixée quand le paquet est prêt (trigger) : changer `export.ttl_days` ne vaut que pour les exports suivants ;
    - `archiving.on_page_withdrawn` passe à `revoked` **tous** les exports `ready` du document, y compris un export construit juste après le retrait si l'évènement est traité en retard : il suffit de le redemander, l'inverse laisserait sortir une page retirée ;
    - l'état d'abord, l'objet ensuite : si le stockage refuse la suppression, l'export est quand même terminé (donc plus téléchargeable) et la tâche quotidienne supprime le paquet plus tard ; `file_object.purged_at` n'est posé qu'une fois l'objet supprimé ;
    - **délai validé par Gael le 01/01/2027** : une demande encore `requested` après **24 heures** (`export.request_timeout_hours`, 1 à 168) passe à `failed` avec `EXPORT_TIMED_OUT`. Les essais de la tâche de construction s'épuisent en quelques minutes ; sans ce délai, `uq_document_export_in_progress` bloquerait le demandeur pour toujours. Une demande en cours de construction est verrouillée, donc sautée. La tâche étant quotidienne, l'attente réelle est de 24 à 48 heures ;
    - limite : un paquet écrit par une construction interrompue n'a pas de ligne `file_object` ; il est supprimé à l'abandon de la demande, en un seul essai. S'il échoue, il reste dans `working` un objet chiffré que rien ne désigne.

## Options écartées

- Métadonnées (`dc.xml`, `premis.xml`, `index.json`) sous `data/` : elles se mêleraient au contenu archivé et fausseraient `Payload-Oxum` ; en fichiers d'étiquette, elles restent couvertes par `tagmanifest-sha256.txt`.
- Exporter le contenu d'une page retirée non effacée : contraire au retrait (H-02) ; la pierre tombale suffit à prouver que la page a existé et a été scellée.
- `bagit-python` comme dépendance : inutile en production ; au plus un oracle de test en développement (C7, facultatif, non retenu en E13.4a).
- URL S3 présignée (lettre d'API-06) : voir point 10.
- Seuls les documents scellés : un document en archive vivante a aussi des pages scellées à préserver.
- Vérifier le ZIP dans un fichier temporaire en clair : écarté, il irait sur un disque ou saturerait la mémoire du worker.

## Conséquences (code, données, migration, réversibilité)

- Code : `archiving/domain/export_package.py` (pur), `archiving/export_tools/verify_export.py` et sa copie `backend/scripts/verify_export.py`. E13.4b ajoute les endpoints, la tâche `archiving.on_export_requested`, le lien signé, l'expiration quotidienne et la révocation.
- Données : `document_export` garde la trace de tout export, même expiré ou révoqué ; le paquet est purgé de `working`.
- Migration `e13_4a_private_document_export`, réversible : la descente reconstruit `file_role` sans `export_package` et échoue, volontairement, s'il reste un fichier de ce rôle.
- Journal (E13.4b) : `EXPORT_CREATED`, `EXPORT_FAILED`, `EXPORT_EXPIRED`, `EXPORT_REVOKED` ; codes d'erreur `EXPORT_IN_PROGRESS`, `EXPORT_TOO_LARGE`, `EXPORT_INTEGRITY_FAILED`.
