# 0039 — Vérification du sceau d'une page

- Statut : proposé
- Date : 11/12/2026
- Tâche : E5.8
- Règles concernées : INV-1, INV-4, INV-6, INV-11 ; API-08 ; complète l'ADR [0035](0035-noyau-du-scellement-manifeste-et-cle-de-page.md)

## Contexte

API-08 prévoit `POST /pages/{id}/seal:verify`, asynchrone, sans dire ce qui est vérifié ni où lire le résultat. `GET /pages/{id}/seal`, décrit dans la spécification, n'avait pas été réalisé. `fixity_check` (E3.6) porte sur des fichiers, pas sur des pages. Les trois premiers choix ont été validés par Gael le 11/12/2026.

## Décision

1. **Le résultat se lit sur `GET /pages/{id}/seal`**, réalisé avec cette tâche. Il se déduit du dernier contrôle de chaque fichier de la page : un échec connu l'emporte (`failed`), puis un fichier jamais contrôlé (`never_checked`), puis un contrôle qui n'a pas abouti (`error`). Seul `ok` est un succès.
2. **Ce qui est vérifié** : chaque fichier de la page (manifeste, PDF/A, fichiers des blocs), déchiffré avec la clé de la page et haché de nouveau ; l'empreinte du manifeste contre `page_seal` et `page.sealed_hash` ; les blocs en base (position, type, texte, fichier) contre le manifeste. **Un écart entre la base et le manifeste est enregistré comme `mismatch` du fichier manifeste.**
3. **Demandes en rafale** : la tâche ne calcule rien si une vérification concluante (`ok` ou `failed`) de la page est postérieure à la demande. Un verrou consultatif empêche deux calculs simultanés de la même page.
4. Le manifeste n'est servi que si son empreinte est celle du sceau.
5. Les fichiers sont tous lus avant la première écriture, pour ne pas tenir le verrou du journal pendant la lecture.

## Options écartées

- **Une table des vérifications de page**, comme `audit_verification` : une migration pour une information que `fixity_check` porte déjà.
- **Vérifier dans la requête HTTP** : jusqu'à 50 Mio à déchiffrer.
- **Comparer aussi les métadonnées, les sources et les consentements au manifeste** : ils sont protégés par les triggers d'immutabilité, et certains évoluent légitimement (révocation d'un consentement).

## Conséquences (code, données, migration, réversibilité)

- Aucune migration. Nouvel événement `SealVerificationRequested`, traité sur la file `fixity`.
- `FixityService` sépare la lecture (`examine`) de l'enregistrement (`record`) et lit les objets `page_dek` quand l'appelant fournit la clé.
- Le balayage périodique de l'archive (E13) devra vérifier les pages par ce service : un contrôle du seul fichier manifeste enregistrerait `ok` et masquerait un écart de texte.
- Tout lecteur d'une page peut demander sa vérification. La limite de débit générale reste à poser.
