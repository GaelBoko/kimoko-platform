# Glossaire officiel de Kimoko

> **Rôle de ce fichier** : copie dans le dépôt du glossaire officiel (document global §8, hors dépôt), pour que Claude Code y ait accès. Ce glossaire est la **référence unique** : les termes français sont ceux de l'interface et de la documentation fonctionnelle ; les noms techniques anglais sont ceux du code, de l'API et de la base. **Aucun autre terme ne doit désigner ces concepts.**
> **Version** 1.0 — 30/11/2026 · **Correspondance technique détaillée** (enums, colonnes, états) : `docs/DOMAIN_MODEL.md` §2 et `CLAUDE.md` §15 · **Skill** : `/vocabulaire-kimoko`.
> **Maintenance** : ce fichier suit le document global. Un terme qui change ici change dans la même PR dans `DOMAIN_MODEL.md` §2, `CLAUDE.md` §15, les fichiers i18n et, si un identifiant technique change, par une migration et un ADR.

## 1. Les personnes

| Terme (interface) | Définition | Nom technique |
|---|---|---|
| **Membre de Kimoko** | Toute personne qui a un compte | `app_user` |
| **Membre de l'organisation** | Rattachement d'un membre à une organisation, porteur de rôles | `membership` |
| **Visiteur** | Public, avec ou sans compte (rattaché à l'organisation principale) | `visitor` |
| **Auteur** | Crée, rédige, archive, scelle et autorise la publication de ses documents | `author` |
| **Contributeur (invité)** | Prépare des pages en construction sur un document où il est invité | `guest_contributor` |
| **Archiviste** | Archiviste référent de l'organisation | `archivist` |
| **Administrateur d'organisation** | Membres, rôles, paramètres, modération, journal | `org_admin` |
| **Chercheur** | Terme descriptif d'un membre qui mène des recherches ; rôle d'immersion à partir de la phase 2, pas un rôle de permission | `researcher` (rôle d'immersion) |
| **Immergé** | Personne qui participe à une immersion, et uniquement cela | `immersion_participant` |
| **Initiateur, Participant, Chercheur, Encadreur, Validateur, Observateur** | Rôles d'un immergé (document global §4.7) | `initiator`, `participant`, `researcher`, `mentor`, `validator`, `observer` |

« Immergé » n'est **jamais** synonyme de membre ou d'utilisateur.

## 2. Les contenus et les connaissances

| Terme (interface) | Définition | Nom technique |
|---|---|---|
| **Document** | Ensemble ordonné de pages, propriété d'une organisation, avec un auteur | `document` |
| **Page** | Unité d'archivage d'un document : en construction, archivée ou retirée | `page` |
| **Bloc** | Élément d'une page (texte, image, PDF, audio), porteur de sources, statut et sensibilité | `block` |
| **Passage** | Extrait d'une page archivée, unité de la recherche par le sens et des relations | `passage` |
| **Source** | Origine d'une information, typée et citée par un bloc | `source` |
| **Archive vivante** | Document qui a au moins une page archivée et peut encore recevoir des pages à la fin | `document_state = archived` |
| **Page archivée** | Page figée, scellée et numérotée pour toujours | `page_state = archived` |
| **Document scellé** | Document fermé définitivement : plus aucune page ne peut y être ajoutée | `document_state = sealed` |
| **Publication** | Diffusion autorisée et contrôlée d'un contenu archivé sur le portail | `publication` |
| **Copie publique** | Version nettoyée et séparée d'un contenu publié, seule visible du public | `public_representation` |
| **Patrimoine de connaissances** | Ensemble des connaissances reliées tirées des pages archivées | module `knowledge` |
| **Fiche de connaissance** | Synthèse d'une personne, d'un lieu, d'un événement, d'un concept ou d'une institution, fondée uniquement sur des sources accessibles | `entity_sheet` |
| **Relation** | Lien justifié entre deux passages ou deux entités | `passage_relation`, `entity_relation` |
| **Immersion** | Environnement de travail intellectuel autour d'un thème, d'une question ou d'une hypothèse | `immersion` |
| **Piste** | Direction de recherche proposée par l'IA ou un immergé ; une piste n'est pas une connaissance | `lead` |
| **Idée émergente** | Statut d'un contenu : idée nouvelle, non démontrée | `emerging_idea` |
| **Interprétation** | Statut d'un contenu : lecture d'une ou plusieurs sources | `interpretation` |
| **Confrontation** | Mise en regard de points de vue ou de sources divergents | `confrontation` |
| **Hypothèse** | Proposition à vérifier (statut d'un contenu ou étape du Laboratoire) | `hypothesis` |
| **Résultat expérimental** | Statut d'un contenu : résultat d'une expérience ou d'un protocole | `experimental_result` |
| **Connaissance validée** | Contenu validé par des personnes habilitées | `validation_level = validated` |
| **Transmission** | Espace des parcours pédagogiques et ressources de transmission | module `transmission` |
| **Veille** | Espace de surveillance de sujets et d'alertes | module `watch` |
| **Traçabilité** | Capacité à retrouver l'origine, l'auteur, le contexte et l'historique de tout contenu | module `provenance`, journal `audit_log` |
| **Consentement** | Accord documenté d'une personne ou d'une communauté | `consent` |
| **Validation** | Niveau de confiance attribué par des personnes : proposé, en examen, validé, contesté, rejeté | `validation_level` |
| **Contenu non sourcé** | Contenu sans source, toujours affiché avec la mention « Non sourcé » | `is_unsourced` |

## 3. Noms du produit

| Niveau | Forme |
|---|---|
| Marque | « Kimoko » |
| Espaces | Archives, Publications, Recherche, Connaissances, Immersions, Transmission, Veille, Laboratoire |
| Portail public partagé | Kimoko |
| Technique | `kimoko`, `kimoko-`, `kimoko_`, `KIMOKO_`, `@kimoko/` |

Règle de nommage et ancien nom interdit : `CLAUDE.md` §0 et `docs/adr/0009-nom-du-produit-kimoko.md`.
