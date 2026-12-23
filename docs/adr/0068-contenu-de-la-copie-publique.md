# 0068 — Contenu de la copie publique d'une page

- Statut : proposé
- Date : 23/12/2026
- Tâche : E11.2b
- Règles concernées : INV-3, INV-8, INV-12, R16, R18, H-18

## Contexte

Le publisher (E11.3) doit savoir, pour chaque page couverte par une publication autorisée, quels blocs, quel texte et quelles positions de mots vont dans la zone publique. `DOMAIN_MODEL.md` §9.13 fixe le principe (page entière ou extrait, « Non sourcé » calculé, texte public limité aux blocs publiés) sans préciser la règle de l'extrait, le format des positions publiques ni le traitement d'un bloc sensible qui arriverait jusqu'au générateur. Ce domaine pur est livré dans `publication/domain/public_copy.py`.

## Décision

1. **Seconde vérification INV-12.** Un bloc gardé dont la sensibilité est `sacred` ou `restricted` (`NEVER_PUBLISHED_SENSITIVITIES`) fait refuser **toute la page** (`SACRED_NOT_PUBLISHABLE`), au lieu d'être écarté en silence : un trou dans la première vérification (le périmètre, E10.2a) ne doit jamais passer inaperçu. Une page qui n'est pas `archived` est refusée de la même façon (`SCOPE_NOT_ARCHIVED`, INV-3).
2. **Extrait.** `is_partial` est vrai dès qu'un bloc de la page n'est pas publié (hors périmètre, exclu ou sensible). Faux : la page entière est publiée et E11.2c réutilise son fichier archivé (R16).
3. **« Non sourcé » (INV-8, R18).** `is_unsourced` vaut vrai si le bloc n'a aucune source, que la page porte `unsourced_accepted` ou non : l'acceptation permet l'archivage, elle ne retire pas la mention.
4. **Texte public.** Texte reconnu courant (`page_text`) des seuls blocs gardés, dans l'ordre des positions, séparés par une ligne vide ; sans les légendes, comme l'index privé d'E9.
5. **Positions publiques, version 1.** `{"version": 1, "blocks": [{"position", "offset", "unit", …}]}`. Seules les clés autorisées sont recopiées : `t`, `b`, `o`, `s`, `e` pour un mot, `page`, `width`, `height` pour une page en pixels. Le moteur, sa version et les confiances (`c`, `p`, `i`) sont retirés. Les décalages des mots restent relatifs au bloc ; `offset` donne le début du bloc dans le texte public. Une forme inconnue lève une erreur : le publisher échoue plutôt que de publier ce qu'il ne connaît pas.
6. **Page sans bloc gardé** : aucune copie publique.
7. **Identifiant et citation (H-18).** Le domaine construit `{org_slug}/{doc_slug}/p/{numéro}` en vérifiant les motifs des slugs de la base et un numéro positif. Le texte de la citation est traduit par le service d'E11.3 avec `documents.api.citation_text` (en `fr`) : aucun domaine n'importe `core.i18n`.

## Options écartées

- Écarter en silence un bloc sensible au générateur : masquerait une défaillance du contrôle de périmètre.
- Retirer « Non sourcé » quand `unsourced_accepted` est vrai : contraire à R18.
- Inclure les légendes dans le texte public : divergence avec l'index privé.
- Recalculer chaque décalage de mot dans le texte public : plus coûteux et sans gain pour le surlignage.
- Publier une page vide quand tous ses blocs sont écartés.

## Conséquences

- Code : domaine pur sans E/S ni migration ; tests unitaires et Hypothesis (canari absent du texte et des positions).
- Données : le format des positions publiques est versionné ; un changement de version justifie une régénération (§9.13).
- Réversibilité : totale tant qu'aucune copie publique n'est écrite (E11.3).
