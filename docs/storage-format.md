# Format de stockage chiffré de Kimoko

> Version du format : **1** · Créé en E3.2 · Référence : `SECURITY_MODEL.md` §9, `ARCHITECTURE.md` §15.
> Ce document suffit à relire un fichier chiffré hors de la plateforme (export, restauration). L'implémentation de référence est `backend/src/kimoko/modules/storage/domain/envelope.py`.

## 1. Principe

Chaque fichier privé est stocké dans un **conteneur** : un en-tête suivi de segments AES-256-GCM. La clé de données (DEK, 32 octets) est propre à une page archivée (bucket `archive`) ou à l'organisation (buckets `working` et `derivatives`). Elle n'est jamais stockée en clair : seule sa forme enveloppée l'est, avec la référence de la clé d'enveloppe (KEK) qui l'a enveloppée (`page_key.kek_ref`).

Les empreintes SHA-256 (scellement, manifeste, `file_object.sha256`) sont calculées sur le **clair**. Chiffrer ou rechiffrer ne les change jamais.

## 2. Conteneur

Entiers en gros-boutiste.

```
en-tête (16 octets)
  0..3    "KMKE"                (magie)
  4       version               (1)
  5..8    taille de segment     (u32, 65 536 par défaut)
  9..15   préfixe de nonce      (7 octets aléatoires, uniques par conteneur)
segment i (i = 0, 1, …)
  texte chiffré                 (taille de segment, sauf le dernier : 0 à taille de segment)
  étiquette GCM                 (16 octets)
```

- **Nonce** du segment `i` (12 octets) : `préfixe (7) | i (u32) | dernier (1 octet : 0 ou 1)`. Le dernier segment porte `1`.
- **Données authentifiées** (AAD) de chaque segment : l'en-tête complet, suivi du **contexte** (les octets de `bucket/clé d'objet`, en UTF-8). Un conteneur recopié sous une autre clé ne se déchiffre donc pas.
- Le dernier segment existe toujours. Il est vide seulement pour un clair vide ; un clair dont la taille est un multiple exact de la taille de segment se termine par un segment plein marqué « dernier ».
- Taille du conteneur : `16 + taille du clair + 16 × max(1, ⌈clair / segment⌉)`.

Toute troncature, suppression, duplication, permutation, extension ou modification d'un octet fait échouer l'authentification (`EnvelopeError`). Un segment n'est rendu qu'une fois authentifié.

Le même conteneur protège les **colonnes sensibles** (DB-13), sous la clé de l'organisation : pour `consent.subject_label_enc`, le contexte est `consent.subject_label:` suivi des 16 octets de l'identifiant du consentement, de sorte qu'une valeur recopiée sur une autre ligne ne se déchiffre pas.

## 3. Clés

| Élément | Valeur |
|---|---|
| Algorithme de données | AES-256-GCM |
| KEK | une par organisation, dans OpenBao (`transit/keys/org-<id>`, versionnée) ; `LocalKeyProvider` en développement et pilote |
| Référence | `transit/keys/org-<id>:v<n>` (OpenBao), `local/keys/org-<id>:v1` (local) |
| DEK enveloppée OpenBao | le texte chiffré transit (`vault:v<n>:…`, UTF-8) |
| DEK enveloppée locale | `nonce (12) | AES-256-GCM(DEK)`, clé = HKDF-SHA256(clé maître, info `kimoko/kek/<kek_ref>`), AAD = `<organisation>|<kek_ref>` |

Déchiffrer à la main : retrouver `kek_ref` et la DEK enveloppée (`page_key`), obtenir la DEK (OpenBao : `POST /v1/transit/decrypt/org-<id>`), lire l'en-tête, puis déchiffrer chaque segment avec le nonce et l'AAD ci-dessus.

## 4. Effacement cryptographique (H-02)

Supprimer la DEK enveloppée (`page_key.wrapped_dek`) rend les objets de la page illisibles, sans les supprimer du bucket verrouillé. Le conteneur n'a aucun autre moyen d'être ouvert.

## 5. Évolutions

Un changement incompatible incrémente la version de l'en-tête ; les lecteurs refusent une version inconnue. Les conteneurs de la version 1 restent lisibles tant que le code de lecture est conservé.
