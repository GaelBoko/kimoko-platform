# PRODUCT.md — Kimoko : vision, membres, parcours et périmètre

> **Rôle de ce fichier** : dire *pourquoi* Kimoko existe, *pour qui*, *ce que la phase 1 doit permettre* et *ce qu'elle ne fait pas*. Il cadre le produit ; il ne fixe aucune règle technique.
> **Version** 1.0 — 30/11/2026 · **Pack** : Pack Claude Code · **Source** : document global de Kimoko (§1, §2, §3.1, §6, §7.2), hors dépôt.
> **Priorité** : en cas de doute, les décisions métier ✅ du document global et les invariants de `CLAUDE.md` §3 priment sur ce fichier (`CLAUDE.md` §2.2). Ce fichier n'invente aucune décision : il les rassemble.

---

## Sommaire

1. [Vision](#1-vision)
2. [Problèmes visés et proposition de valeur](#2-problèmes-visés-et-proposition-de-valeur)
3. [Piliers, niveaux de progression et espaces](#3-piliers-niveaux-de-progression-et-espaces)
4. [Pour qui](#4-pour-qui)
5. [Le pilote](#5-le-pilote)
6. [Principes produit](#6-principes-produit)
7. [Phase 1 (MVP pilote) : périmètre](#7-phase-1-mvp-pilote--périmètre)
8. [Parcours prioritaires de la phase 1](#8-parcours-prioritaires-de-la-phase-1)
9. [Hors périmètre de la phase 1](#9-hors-périmètre-de-la-phase-1)
10. [Critères de réussite du pilote](#10-critères-de-réussite-du-pilote)
11. [Phases suivantes](#11-phases-suivantes)
12. [Questions encore ouvertes](#12-questions-encore-ouvertes)

---

## 1. Vision

**Phrase de présentation officielle** : « Kimoko est une plateforme de mémoire, de recherche et de connaissances qui permet de préserver les archives, de publier les contenus autorisés, de relier les savoirs dispersés et de s'immerger dans les sources pour comprendre, confronter et faire émerger de nouvelles idées documentées. »

**Promesse** : « Kimoko transforme les archives dispersées en connaissances accessibles, reliées et transmissibles. »

Kimoko est un mot d'origine kongo associé à la causerie, à la parole partagée, au dialogue et à la transmission d'expériences. **Kimoko commence par la source et se poursuit par la conversation.**

Une GED permet de retrouver ce que l'on sait déjà. Kimoko doit aussi faire découvrir ce que l'on n'avait pas pensé à chercher, puis transformer ces découvertes en hypothèses documentées, testées et réintégrées au patrimoine. Ce n'est pas une GED avec de l'IA en plus, mais un **laboratoire numérique de connaissances qui repose sur une GED solide**.

**Objectif de la plateforme ✅** : rendre les archives publiques. Seul ce qui est archivé peut être visible, et uniquement ce que son auteur autorise, en entier ou en partie. Kimoko sert aussi à éditer des livres et d'autres projets liés aux archives.

**Ambition ✅** : une plateforme mutualisée de grande taille (cible : 100 millions de documents ou plus, 500 To à 1 Po, 1 000 à 5 000 membres simultanés). Le modèle de données est conçu pour cette cible, mais on construit d'abord le noyau minimal pour le pilote, puis on monte en charge après des essais réels.

## 2. Problèmes visés et proposition de valeur

| Problème | Réponse de Kimoko |
|---|---|
| Connaissances dispersées entre documents, services et disciplines ; fonds difficiles d'accès (scans, fonds non indexés) | Préserver et organiser le patrimoine documentaire |
| La recherche par mots-clés ne révèle ni les liens, ni les contradictions, ni les angles morts | Connecter les connaissances dispersées, y compris entre disciplines éloignées |
| Aucun espace pour faire mûrir une intuition jusqu'à un résultat | Faire émerger, structurer et éprouver de nouvelles idées |
| Les assistants IA mélangent faits sourcés et spéculations | Un statut explicite et des sources pour chaque contenu |

## 3. Piliers, niveaux de progression et espaces

### 3.1 Les quatre piliers

| Pilier | Question | Phase |
|---|---|---|
| 1. Archivage et édition | « Qu'avons-nous ? » | 1 |
| 2. Recherche relationnelle | « Qu'est-ce qui est lié à quoi ? » | 2 |
| 3. Immersion | « Que disent les sources, et où divergent-elles ? » | 2, puis 3 |
| 4. Innovation et découverte | « Et si… ? » | 3, puis 4 |

Chaque pilier dépend de la qualité du précédent : sans métadonnées fiables, pas de liens fiables ; sans liens fiables, pas de confrontation sérieuse ; sans confrontation, les « découvertes » ne sont que du bruit. **C'est pourquoi la phase 1 se concentre entièrement sur le pilier 1 et sur la traçabilité.**

### 3.2 Les cinq niveaux de progression du membre

Retrouver → Relier → Confronter → Découvrir → Innover. La phase 1 couvre le niveau **Retrouver** (recherche plein texte, extrait et lien direct vers la page).

### 3.3 Les espaces de Kimoko

Les domaines fonctionnels sont des **espaces** de Kimoko, pas des produits séparés (détail : `CLAUDE.md` §0.2).

| Espace | Rôle | Phase |
|---|---|---|
| Archives | Préserver, organiser, archiver et sceller les sources | 1 |
| Publications | Contrôler, autoriser et diffuser certains contenus archivés | 1 |
| Recherche | Retrouver documents, pages, blocs et passages précis | 1, puis 2 |
| Connaissances | Relier personnes, lieux, événements, concepts, institutions et sources | 2 |
| Immersions | Explorer un thème, confronter des points de vue, dialoguer avec les sources | 2, puis 3 |
| Transmission | Transformer les connaissances en parcours pédagogiques | 3 |
| Veille | Surveiller nouvelles sources, évolutions, contradictions, questions émergentes | 3 |
| Laboratoire | Faire évoluer une intuition vers idée, hypothèse, protocole, résultat, connaissance validée | 2 (manuel), 3 |

Le portail public partagé s'appelle Kimoko ; il présente le contenu de l'espace Publications.

## 4. Pour qui

### 4.1 Publics visés (à terme)

| Public | Besoin principal | Piliers prioritaires |
|---|---|---|
| Universités | Valoriser la recherche, former, relier les disciplines | 2, 3, 4 |
| Centres de recherche | Faire émerger et tester des pistes | 2, 4 |
| Administrations | Conserver et retrouver les archives, conformité | 1, 2 |
| Entreprises (R&D) | Exploiter le savoir interne, innover | 2, 4 |
| Bibliothèques et centres d'archives | Préserver et rendre accessible | 1, 2, 3 |
| Organismes de formation | Apprendre par immersion | 3 |
| Auteurs et communautés | Construire leur mémoire, éditer | 1 |

### 4.2 Qui utilise la phase 1

Toute personne qui a un compte est un **membre de Kimoko** ; ses rôles dépendent de son organisation (**membre de l'organisation**). Le public sans compte est **visiteur**. Kimoko est **multi-organisations** : chaque organisation est strictement isolée ; les visiteurs qui créent un compte, y compris les auteurs indépendants, relèvent de l'**organisation principale**, celle qui exploite la plateforme ✅.

| Rôle | Ce qu'il attend de la phase 1 |
|---|---|
| Auteur | Constituer son fonds page par page ou par import, le figer de façon prouvable, décider seul de ce qui est publié |
| Contributeur invité | Préparer des pages dans le document d'un auteur, sans jamais archiver (H-08) |
| Archiviste | Garantir la qualité des fonds institutionnels, les consentements, la double validation des retraits |
| Administrateur d'organisation | Gérer les membres, les rôles, les paramètres, la modération et consulter le journal |
| Visiteur | Consulter et rechercher le contenu publié sur le portail, citer une page de façon stable |
| Supervision et exploitation de la plateforme | Surveiller et maintenir l'instance, **sans aucun accès aux contenus privés** |

Rôles techniques, permissions et matrice complète : `CLAUDE.md` §1.3 et `docs/SECURITY_MODEL.md`.

## 5. Le pilote

- **Pilote retenu ✅** : un fonds communautaire comme Mouyondzi, porté par un laboratoire universitaire (histoire, anthropologie, sciences sociales) avec la communauté.
- **Critères de choix** : douleur réelle, porteur motivé sur place, corpus limité (quelques centaines à quelques milliers de pages), droits clairs, résultats visibles en trois à six mois.
- **Dimensionnement** : environ 10 000 pages et 50 membres.
- **Contenus au départ ✅** : texte saisi, image (photo ou scan) et PDF ; audio court très tôt pour les savoirs oraux, avec transcription ; vidéo plus tard, sauf extraits courts.
- **Formats de conservation** : TIFF ou JPEG haute qualité, PDF/A, WAV ou FLAC, plus une version légère pour la consultation.
- **Conditions de terrain** : téléphone, connexion faible ou absente (application web progressive, collecte hors connexion).

## 6. Principes produit

Ils guident chaque choix d'interface et de fonctionnalité. Leur traduction technique (invariants INV-1 à INV-12) est dans `CLAUDE.md` §3.

1. **La source précède l'interprétation.** Chaque bloc peut porter une ou plusieurs sources ; un contenu publié sans source affiche « Non sourcé » ✅.
2. **Chaque affirmation montre son statut, son origine et son niveau de validation**, toujours visibles (badge, couleur, icône), y compris dans les réponses de l'IA.
3. **Ce qui est archivé ne bouge plus, et on peut le prouver.** Archiver une page la scelle : contenu figé, empreinte, horodatage, identité de la personne qui archive. Une erreur se corrige par une page d'erratum.
4. **L'archivé n'est pas automatiquement public ; la publication nécessite une autorisation** de l'auteur, du document entier jusqu'au bloc ✅.
5. **L'IA propose, mais ne valide jamais seule.** Une idée n'est jamais présentée comme une découverte.
6. **La contradiction est une information utile** : un contenu contesté reste visible avec son statut et ses sources contraires.
7. **Les savoirs communautaires ne sont pas séparés de leurs communautés** : consentement préalable, libre et éclairé ; principes CARE ; un savoir sacré n'est jamais publié.
8. **Souveraineté** : briques open source uniquement, hébergeables sur site ou chez un hébergeur du pays ✅ ; données clients jamais utilisées pour l'entraînement d'un modèle.
9. **Tout est fichier physique** : une page archivée existe sous forme d'un fichier (PDF/A ou image), de ses métadonnées et de son texte reconnu ; un document scellé s'exporte et se vérifie sans la plateforme.
10. **Le membre garde la maîtrise de sa réflexion.**

## 7. Phase 1 (MVP pilote) : périmètre

La phase 1 est le **noyau** : un auteur crée ou importe un document, y ajoute des pages, les archive (donc les scelle), autorise leur publication sur le portail partagé et les retrouve. Elle est réalisée par les epics **E0 à E15** de `docs/ROADMAP.md`.

| Capacité | Contenu | Règles |
|---|---|---|
| Documents et pages | Création directe ou import ; pages composées de blocs texte, image, PDF, audio court ; pages datées ou « non datées » ; vue chronologique | R1, R7, R8, R13 |
| Archivage et scellement | Contrôles préalables, aperçu exact, confirmation ; empreinte SHA-256, horodatage, journal ; numéro définitif ; scellement volontaire et définitif d'un document ; erratum | R2–R6, R9 |
| Import | Word, Excel, PowerPoint, PDF, image, lot d'images ; conversion en représentation archivable vérifiée page par page ; original et représentation conservés | R10–R12 |
| Texte reconnu | OCR et transcription calculés une seule fois à l'archivage | — |
| Publication contrôlée | Autorisation par l'auteur (document, pages, blocs) ; contrôles automatiques ; copie publique séparée ; retrait, expiration, suspension historisés | R14–R17 |
| Portail public partagé | Toutes les organisations y publient, chacune identifiée ; citation stable ; OAI-PMH | — |
| Recherche plein texte | Côté auteur (y compris archivé non publié) et côté public (publié seulement), droits appliqués avant la recherche | R21 |
| Traçabilité | Sources par bloc, « Non sourcé », statut / origine / validation prévus dans le modèle, journal chaîné en ajout seul | R18–R20 |
| Administration | Membres, rôles, paramètres, modération, journal | — |
| Terrain | PWA utilisable en connexion faible ; collecte hors connexion synchronisée sans doublon | — |
| Intégrité et sauvegarde | Trois copies dont une hors site ; vérification périodique des empreintes ; données chiffrées | — |

**Écrans prioritaires** (maquettes à tester avec cinq membres du pilote avant développement) : Mes documents, Atelier d'un document, Éditeur de page (blocs, visibilité et source par bloc), Archiver la page (aperçu, contrôles, confirmation), Vue publique, Recherche.

## 8. Parcours prioritaires de la phase 1

| N° | Parcours | Résultat attendu |
|---|---|---|
| P1 | Auteur, créer un document | Le document apparaît « en construction » dans *Mes documents* |
| P2 | Auteur, ajouter une page | Blocs texte, image, PDF ou audio ; date facultative ; ajout à la fin |
| P3 | Auteur, archiver une page | Contrôles préalables, aperçu, confirmation ; cadenas, empreinte, date |
| P4 | Auteur, importer un fichier | Conversion, aperçu page par page, acceptation ; pages archivées |
| P5 | Auteur, autoriser la publication | Choix document / pages / blocs ; demande transmise au module Publication |
| P6 | Auteur, sceller un document | Aucune page en construction ; confirmation forte ; plus d'ajout possible |
| P7 | Auteur, corriger une erreur | Page d'erratum liée à la page fautive ; renvoi visible |
| P8 | Visiteur, consulter | Pages publiées dans l'ordre ou en chronologie ; citation stable |
| P9 | Visiteur, rechercher | Document, numéro de page, extrait, contexte ; aucun contenu non publié |
| P10 | Auteur, chercher dans ses archives | Y compris son contenu archivé non publié |
| P11 | Auteur sur le terrain, collecter hors connexion | Pages en construction synchronisées au retour du réseau, sans doublon |
| P12 | Administrateur, gérer son organisation | Inviter, attribuer des rôles, consulter le journal |

Préconditions, effets et erreurs de chaque parcours : `docs/DOMAIN_MODEL.md` §9. Critères d'acceptation vérifiables : `docs/ROADMAP.md`.

## 9. Hors périmètre de la phase 1

Ne pas coder, même partiellement, avant instruction explicite (`CLAUDE.md` §1.5). Les noms, tables réservées et frontières de modules prévus sont en revanche respectés dès maintenant.

- Recherche relationnelle avancée et recherche par le sens (passages, embeddings, entités, graphe).
- Couche IA, immersion et dialogue avec une IA.
- Patrimoine de connaissances, fiches de connaissance.
- Laboratoire d'idées, validation par les pairs, contestation sourcée.
- Transmission et veille.
- Découverte de l'inconnu, moteur de décision.
- Vidéo (sauf extraits courts).
- Niveaux de visibilité intermédiaires entre privé et public (H-09).
- Chapitres (un `section_label` libre suffit, H-07).
- Horodatage qualifié RFC 3161 (H-17), identifiants ARK/DOI (H-18).
- Architecture distribuée : pas de Kafka, pas de Kubernetes, pas de microservices ✅.
- DevExpress XAF et toute brique non open source ✅.

## 10. Critères de réussite du pilote

Proposition du document global, qui sert aussi de critère de passage à la phase 2 :

- Au moins **500 pages archivées** et **30 membres actifs** en six mois.
- La recherche retrouve la bonne page dans la grande majorité des cas testés.
- **Aucune page archivée altérée** (empreintes vérifiées).
- Une partie du fonds publiée et consultée.
- Des retours qui confirment l'intérêt de passer à la phase 2.

## 11. Phases suivantes

Ordre des priorités ✅ : traçabilité (règle du noyau), puis patrimoine de connaissances avec la recherche relationnelle, puis transmission, puis veille.

| Phase | Contenu | Piliers |
|---|---|---|
| 1 (noyau) | Archivage, édition, scellement ; publication sur le portail partagé ; traçabilité ; niveau Retrouver | 1 et transversal |
| 2 | Recherche relationnelle ; patrimoine de connaissances ; immersion individuelle | 2 et 3 |
| 3 | Transmission, puis veille ; immersion collaborative ; laboratoire d'idées | 3, 4 et transversal |
| 4 | Découverte de l'inconnu et innovation avancée ; moteur de décision | 4 |

Détail par epics : `docs/ROADMAP.md`.

## 12. Questions encore ouvertes

Points non tranchés par le document global. Les sujets produit déjà couverts par une hypothèse de travail sont listés dans `docs/adr/0001-hypotheses-initiales.md` ; ceux-ci n'ont **aucune** valeur par défaut et ne bloquent pas la phase 1 :

- Pays et partenaire du pilote.
- Modèle de déploiement commercial (en ligne, sur site, hybride), pays visés et langues.
- Modèle économique (abonnement par organisation, par membre, licence).
- Disponibilité de la marque et du nom de domaine (OAPI), à vérifier avant toute communication publique.

Une réponse à l'une de ces questions qui touche le code passe par un ADR (`CLAUDE.md` §12.5).
