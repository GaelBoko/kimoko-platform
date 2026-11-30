# Document global — Gestion d'archivage orientée recherche

Nov 29, 2026 · @Gael BK

Ce document réunit en un seul texte les cinq documents de travail du projet : la [Vision](https://claude.ai/artifact/PtWYekhZZwTYUqaD3PzZwR), la [Spécification du noyau (MVP)](https://claude.ai/artifact/E68Ja9TkJSuNzH6GiWn758), la [Gouvernance du portail public et module Publication](https://claude.ai/artifact/JnPteo2ChA3ULevyqaWpj3), l'[Espace d'immersion et de recherche](https://claude.ai/artifact/B4jsuxJGaZe3AK42zu7MeZ) et les [Concepts complémentaires](https://claude.ai/artifact/MBikY6UxuJbj7xefiW1p5J). Toutes les décisions prises par Gael jusqu'au 23/11 y sont intégrées et marquées ✅. Ce qui est marqué **(proposition)** vient de Claude et reste à valider. Les redondances entre documents ont été supprimées ; les incohérences restantes sont listées en section 7.

## Table des matières

1. Vision : finalité, piliers, publics et principes
2. Le noyau (MVP) : documents, pages, scellement et règles de gestion
3. Le module Publication et le portail public partagé
4. L'espace d'immersion et de recherche
5. Concepts complémentaires : traçabilité, patrimoine de connaissances, veille, transmission, décision, découverte
6. Décisions arrêtées, phasage et ordre des priorités
7. Incohérences relevées et questions encore ouvertes

## 1. Vision : finalité, piliers, publics et principes

### 1.1 L'idée en une phrase

Une plateforme qui permet de préserver un patrimoine documentaire, de l'éditer et de le publier page par page, de relier des connaissances dispersées, de s'y immerger pour les comprendre et les confronter, et d'en faire naître de nouvelles idées, chaque contenu affichant clairement son statut et ses sources. On ne cherche plus seulement où se trouve une information, mais ce qu'elle signifie, ce qu'elle contredit, ce qu'elle complète et ce qu'elle permet de découvrir.

Une GED permet de retrouver ce que l'on sait déjà. Cette plateforme doit aussi faire découvrir ce que l'on n'avait pas pensé à chercher, puis transformer ces découvertes en hypothèses documentées, testées et réintégrées au patrimoine. Ce n'est donc pas une GED avec de l'IA en plus, mais un laboratoire numérique de connaissances qui repose sur une GED solide.

**Objectif de la plateforme : rendre les archives publiques.** Seul ce qui est archivé peut être visible, et uniquement ce que son auteur autorise, en entier ou en partie. La plateforme sert aussi à éditer des livres et d'autres projets liés aux archives ✅.

### 1.2 Problèmes visés et proposition de valeur

| Problème | Réponse de la plateforme |
| --- | --- |
| Connaissances dispersées entre documents, services et disciplines ; fonds difficiles d'accès (scans, fonds non indexés) | Préserver et organiser le patrimoine documentaire |
| La recherche par mots-clés ne révèle ni les liens, ni les contradictions, ni les angles morts | Connecter les connaissances dispersées, y compris entre disciplines éloignées |
| Aucun espace pour faire mûrir une intuition jusqu'à un résultat | Faire émerger, structurer et éprouver de nouvelles idées |
| Les assistants IA mélangent faits sourcés et spéculations | Un statut explicite et des sources pour chaque contenu |

### 1.3 Les quatre piliers

| Pilier | Rôle | Question | Briques principales |
| --- | --- | --- | --- |
| 1. Archivage et édition | Préserver le patrimoine | « Qu'avons-nous ? » | Import et numérisation, OCR, métadonnées, plan de classement, droits, traçabilité, édition page par page, scellement, publication |
| 2. Recherche relationnelle | Connecter les connaissances | « Qu'est-ce qui est lié à quoi ? » | Page et passage exacts, recherche par le sens, extraction d'entités, patrimoine de connaissances (graphe), relations entre passages |
| 3. Immersion | Apprendre, questionner, confronter | « Que disent les sources, et où divergent-elles ? » | Dialogue avec une IA qui pose aussi des questions, réglages de pluralité, vues thèse et antithèse |
| 4. Innovation et découverte | Faire émerger et éprouver | « Et si… ? » | Découverte de l'inconnu, laboratoire d'idées, cycle de maturation, partage en équipe |

Chaque pilier dépend de la qualité du précédent : sans métadonnées fiables, pas de liens fiables ; sans liens fiables, pas de confrontation sérieuse ; sans confrontation, les « découvertes » ne sont que du bruit.

### 1.4 Les cinq niveaux de progression

Ils décrivent le parcours de l'utilisateur, de la recherche à l'innovation, et traversent les piliers.

| Niveau | Objectif | Fonctions principales | Rôle de l'IA et garde-fou |
| --- | --- | --- | --- |
| 1. Retrouver | Identifier l'existant | Plein texte et par le sens, y compris dans les scans ; filtres ; extrait et lien direct vers la page | Reformule, résume ; tout résumé renvoie aux passages d'origine |
| 2. Relier | Découvrir les liens | Fiches (concept, personne, lieu, événement), graphe, liens entre disciplines, chronologies | Propose des liens avec le passage qui les justifie ; lien IA distinct d'un lien validé |
| 3. Confronter | Comparer les positions | Vue comparative, détection des contradictions, carte des débats | Présente chaque position honnêtement ; aucune position gagnante sans justification |
| 4. Découvrir | Rapprochements inattendus, questions non résolues, angles morts | Découverte de l'inconnu (section 5.7) | Pistes « Et si… ? » toujours au statut Idée émergente, jamais présentées comme découvertes |
| 5. Innover | Formuler et tester | Hypothèse formulée, recherche ciblée, protocole, résultats même négatifs, capitalisation | Le résultat devient un document archivé qui alimente les niveaux 1 à 4 |

Exemple (conservation des aliments) : le système rapproche propriétés antibactériennes de plantes, techniques traditionnelles africaines, emballages biodégradables et matériaux naturels, puis propose : « Et si certaines techniques traditionnelles pouvaient être améliorées grâce aux propriétés de matériaux naturels étudiés ailleurs ? » C'est une hypothèse à examiner, pas une découverte.

### 1.5 Modèle de statuts des contenus

Chaque contenu porte trois informations distinctes, toujours visibles (badge, couleur, icône), y compris dans les réponses de l'IA :

- **Le statut** (ce que le contenu prétend être) : fait documenté, interprétation, hypothèse, idée émergente, résultat expérimental.
- **L'origine** : une personne, l'IA, ou les deux.
- **Le niveau de validation** (où il en est) : voir l'incohérence n° 4 en section 7 sur la liste exacte des valeurs.

| Statut | Définition | Exigences minimales |
| --- | --- | --- |
| Fait documenté | Affirmation appuyée par des sources identifiées de la base | Lien vers la source précise (document, page, passage) |
| Interprétation | Lecture, synthèse ou mise en relation de sources | Sources utilisées et auteur |
| Hypothèse | Proposition explicite et testable | Énoncé, sources d'appui, ce qui la réfuterait |
| Idée émergente | Intuition pas encore formalisée | Origine (personne, immersion, IA) |
| Résultat expérimental | Issu d'une expérimentation documentée | Protocole, données, date, auteurs, résultat |

Règles :

- Toute réponse publiée doit être sourcée ; à défaut, elle porte l'indicatif visible **« Non sourcé »** tant qu'aucune source n'est ajoutée ✅.
- L'IA propose, elle ne valide jamais, et ne peut pas marquer un contenu « fait documenté » sans source vérifiable.
- Validation graduée ✅ : l'auteur peut attribuer « fait documenté » si la source est vérifiable dans la base ; « nouvelle connaissance » exige la relecture d'un ou deux pairs indépendants ; un comité ou un archiviste référent tranche les cas contestés. Le nom des valideurs et la date s'affichent ; tout lecteur peut contester avec un argument sourcé.
- Chaque changement de statut est tracé (qui, quand, pourquoi). Le scellement est indépendant du statut : une hypothèse scellée reste une hypothèse.

### 1.6 Publics et pilote

| Public | Besoin principal | Piliers prioritaires |
| --- | --- | --- |
| Universités | Valoriser la recherche, former, relier les disciplines | 2, 3, 4 |
| Centres de recherche | Faire émerger et tester des pistes | 2, 4 |
| Administrations | Conserver et retrouver les archives, conformité | 1, 2 |
| Entreprises (R&D) | Exploiter le savoir interne, innover | 2, 4 |
| Bibliothèques et centres d'archives | Préserver et rendre accessible | 1, 2, 3 |
| Organismes de formation | Apprendre par immersion | 3 |
| Auteurs et communautés | Construire leur mémoire, éditer | 1 |

**Pilote retenu ✅** : un fonds communautaire comme Mouyondzi, porté par un laboratoire universitaire (histoire, anthropologie, sciences sociales) avec la communauté. Critères : douleur réelle, porteur motivé sur place, corpus limité (quelques centaines à quelques milliers de pages), droits clairs, résultats visibles en trois à six mois.

Types de contenus au départ ✅ : texte saisi, image (photo ou scan) et PDF ; audio court très tôt pour les savoirs oraux, avec transcription ; vidéo plus tard, sauf extraits courts. Formats de conservation : TIFF ou JPEG haute qualité, PDF/A, WAV ou FLAC, plus une version légère pour la consultation.

### 1.7 Ambition et démarrage

La cible est une plateforme mutualisée de grande taille (100 millions de documents ou plus, 500 To à 1 Po, 1 000 à 5 000 utilisateurs simultanés). **Décision ✅** : le modèle de données est conçu pour cette cible, mais on construit d'abord le noyau minimal pour le pilote, puis on monte en charge après des essais réels. Le projet est **indépendant d'EduCatalog** ✅. Le socle n'utilise **pas DevExpress XAF** : uniquement des briques open source hébergeables sur site ✅.

### 1.8 Risques et parades

| Risque | Parades retenues ✅ |
| --- | --- |
| Crédibilité scientifique | Citation obligatoire, « Non sourcé », statuts, traçabilité, signalement d'erreur |
| Rapprochements sans intérêt | Justifier chaque rapprochement par des passages précis ; écarter l'évident et le trop lointain ; 3 à 5 pistes classées ; partir de la question du chercheur ; faire noter les pistes (pertinente, banale, absurde) |
| Qualité des données d'entrée | Contrôle à l'entrée, score de qualité par document, enrichissement IA validé par un archiviste, file de reprise, fonds pilote de bonne qualité |
| Paternité et propriété intellectuelle | Contributions horodatées, IA indiquée comme origine et non comme auteur, idées privées par défaut, charte de contribution, mode confidentiel avant brevet, validation par un juriste |
| Savoirs traditionnels | Consentement préalable, libre et éclairé de la communauté ; principes CARE ; attribution visible (étiquettes de type Local Contexts) ; savoirs sacrés jamais publiés et archivés seulement à la demande de la communauté ; partage des avantages (esprit du protocole de Nagoya et du traité OMPI 2024) ; médiateurs locaux |
| Données personnelles et archives réglementées | Archiver sans publier, puis n'autoriser que les pages ou blocs publiables |
| Périmètre trop large | Noyau minimal, un seul pilote, liste de non-objectifs, critère de passage mesurable par phase, réutilisation de briques existantes, fondations difficiles à changer conçues dès le départ |
| Coût et hébergement de l'IA | Analyse calculée une seule fois à l'archivage, modèle adapté à la tâche, couche IA unique remplaçable, modèles ouverts sur site possibles, plusieurs modes de déploiement, données clients jamais utilisées pour l'entraînement, quotas par organisation, usage en connexion faible |
| Adoption | Intégration aux outils existants (RIS, BibTeX), standards (Dublin Core, OAI-PMH, PDF/A, DOI, ORCID), connexion avec le compte de l'établissement, ambassadeurs, accès simple pour les chercheurs individuels |
| Normes d'archivage | OAIS (ISO 14721), ISO 15489, ISAD(G), EAD, Dublin Core, PREMIS ; contrôles d'intégrité et trois copies ; formats pérennes ; certification à terme (CoreTrustSeal, ISO 16363) ; un archiviste dans l'équipe |
| Hébergement et réglementation | Cartographier les lois du pays du pilote, choisir le pays d'hébergement par client, chiffrer et journaliser dès la première version, contrats types, validation par un juriste local |

### 1.9 Nom et maquettes (propositions)

Le nom n'est pas choisi. Pistes : **Palabre** (l'arbre à palabre), **Kanda** (« clan, lignée » en kikongo, à vérifier), Scellia, Mémoire Vive, Archipel. Éviter « Griot ». Critères : 2 à 3 syllabes, prononçable en français, anglais et langues locales, marque et domaine disponibles (OAPI).

Écrans prioritaires du noyau, à tester avec 5 utilisateurs du pilote avant développement : Mes documents, Atelier d'un document, Éditeur de page (blocs, visibilité et source par bloc), Archiver la page (aperçu, contrôles, confirmation), Vue publique, Recherche et immersion, Espace d'idées.

## 2. Le noyau (MVP) : documents, pages, scellement et règles de gestion

Le noyau permet à un auteur de **créer ou importer un document, d'y ajouter des pages, de les archiver (donc de les sceller), d'autoriser leur publication, et de les retrouver**. Il vise le pilote, mais son modèle de données vise la plateforme cible (plusieurs organisations, gros volumes).

### 2.1 Document, page, bloc

- Un **document** est un projet destiné à être publié : un livre en écriture, un fonds d'archives, le document d'un village comme « Mouyondzi », un projet de recherche.
- Une **page** contient des **blocs** (texte, image, PDF, audio court). Elle peut être datée (jour, mois, année ou décennie) ou non ; les pages datées alimentent la vue chronologique.
- Un **passage** est une portion d'un bloc, repérée par la position des mots dans l'OCR. C'est l'unité utilisée par la recherche relationnelle et l'immersion.
- Deux façons de créer un document ✅ : **création directe** (pages ajoutées au fil du temps) ou **import d'un fichier existant** (Word, Excel, PowerPoint, PDF, image, lot d'images).
- **Tout est fichier physique** : après archivage, chaque page existe sous forme d'un fichier (PDF/A ou image), de ses métadonnées et de son texte reconnu. Un document scellé peut être exporté vers un autre système sans dépendre de la plateforme.

### 2.2 Les états du document

Sceller une page est automatique à l'archivage ; sceller un document est un geste volontaire et définitif ✅.

| État | Situation | Ce qui peut être public | Ce que l'auteur peut encore faire |
| --- | --- | --- | --- |
| En construction | Aucune page archivée | Rien | Créer et préparer des pages |
| Archivé (archive vivante) | Au moins une page archivée | Les pages archivées, et parmi elles ce que l'auteur autorise | Ajouter des pages à la fin |
| Scellé | Clôturé par l'auteur | Tout ou partie, selon l'autorisation | Plus rien |

Archivé ou scellé ne veut pas dire public ✅ : l'auteur autorise le document entier, des pages, ou des paragraphes et blocs.

### 2.3 Règles de gestion

**Pages**

- **R1.** Une page en construction est modifiable et visible uniquement par son auteur (et ses contributeurs invités).
- **R2.** Archiver une page la scelle : contenu figé, empreinte SHA-256, horodatage, identité de la personne qui archive. Irréversible.
- **R3.** Une page archivée ne peut être ni modifiée, ni remplacée, ni supprimée. Une erreur se corrige par une page d'erratum ajoutée en fin de document, avec un renvoi affiché à côté de la page concernée.
- **R4.** Chaque page archivée existe physiquement : fichier, métadonnées, texte reconnu (OCR ou transcription).
- **R5.** Contrôles avant archivage : titre, date ou mention « non datée », auteur, source ou acceptation de « Non sourcé », droits et consentements (personnes photographiées, savoirs communautaires). Aperçu exact et confirmation « Cette page deviendra définitive ».
- **R6.** Une page archivée garde son numéro pour toujours : citation stable (ex. « Mouyondzi, page 12, archivée le 23/11/2026 »).

**Documents**

- **R7.** Les pages s'ajoutent uniquement à la fin d'un document non scellé. L'ordre des pages archivées est définitif ; les pages en construction peuvent être réordonnées entre elles, après la dernière page archivée **(proposition)**.
- **R8.** L'état du document découle de ses pages (tableau 2.2).
- **R9.** Sceller un document est réservé à l'auteur (ou à un responsable pour un fonds institutionnel), avec confirmation forte. Avant le scellement, chaque page en construction est archivée ou supprimée.

**Import**

- **R10.** Importer un fichier crée un document lié à ce fichier.
- **R11.** Le fichier est converti en représentation archivable (PDF/A ou images paginées), que l'auteur vérifie page par page et accepte.
- **R12.** À l'acceptation, chaque page devient une page archivée, donc scellée. L'original et la représentation sont conservés séparément, chacun avec son empreinte, avec l'identification du moteur de conversion.
- **R13.** Tant qu'il n'est pas scellé, un document importé peut recevoir de nouvelles pages à la fin, chacune créée physiquement ✅.

**Publication** (détaillée en section 3)

- **R14.** Rien n'est public par défaut. Seul le contenu archivé peut être publié, du document entier jusqu'au bloc.
- **R15.** Autoriser « le document entier » inclut automatiquement les pages archivées plus tard, sauf choix contraire de l'auteur ✅.
- **R16.** La version publique est produite à part (copie publique séparée, texte et index publics distincts, API publique distincte) ✅. Comme une page archivée ne change plus, sa copie publique se génère une seule fois ; si la page entière est publiée, on réutilise son fichier archivé **(proposition)**.
- **R17.** Chaque autorisation, suspension, retrait ou expiration est historisé.

**Sources et traçabilité** (règle transversale dès le noyau ✅)

- **R18.** Chaque bloc peut porter une ou plusieurs sources ; un bloc publié sans source affiche « Non sourcé ».
- **R19.** Le modèle de données prévoit dès maintenant le statut, l'origine et le niveau de validation d'un contenu, ainsi que le type de source (section 5.1), même si l'interface reste simple.
- **R20.** Toute opération est inscrite dans un journal en ajout seul, où chaque entrée contient l'empreinte de la précédente.
- **R21.** Les autorisations s'appliquent avant toute recherche, tout affichage et tout traitement automatique, y compris l'envoi de contenu à un modèle d'IA. Les données de chaque organisation sont strictement isolées.

### 2.4 Rôles du noyau

| Rôle | Peut faire |
| --- | --- |
| Visiteur | Consulter et rechercher le contenu publié ; s'il crée un compte, il relève de l'organisation principale ✅ |
| Auteur | Créer et importer des documents, archiver des pages, autoriser la publication dans le cadre de son organisation ✅, sceller ses documents |
| Contributeur invité **(proposition)** | Préparer des pages dans le document d'un auteur ; l'auteur archive |
| Administrateur d'organisation | Gérer utilisateurs et rôles, consulter le journal, gérer les cas exceptionnels |

### 2.5 Parcours et critères d'acceptation

| N° | En tant que… je veux… | Critères d'acceptation |
| --- | --- | --- |
| P1 | Auteur, créer un document | Titre et description ; le document apparaît « en construction » dans Mes documents |
| P2 | Auteur, ajouter une page | Blocs texte, image, PDF ou audio ; date facultative ; ajout à la fin |
| P3 | Auteur, archiver une page | Contrôles R5, aperçu, confirmation ; cadenas, empreinte, date d'archivage |
| P4 | Auteur, importer un fichier | Conversion, aperçu page par page, acceptation ; document créé avec ses pages archivées |
| P5 | Auteur, autoriser la publication | Choix document, pages ou blocs ; demande transmise au module Publication |
| P6 | Auteur, sceller un document | Aucune page en construction ; confirmation forte ; « Ajouter une page » disparaît |
| P7 | Auteur, corriger une erreur | Page d'erratum liée à la page fautive ; renvoi visible |
| P8 | Visiteur, consulter | Pages publiées dans l'ordre ou en chronologie ; citation stable |
| P9 | Visiteur, rechercher | Document, numéro de page, extrait, contexte ; ouverture sur la page ; aucun contenu non publié |
| P10 | Auteur, chercher dans ses archives | Recherche aussi dans son contenu archivé non publié |
| P11 | Auteur sur le terrain, collecter hors connexion | Photos, textes, audios en pages en construction, synchronisés au retour du réseau **(proposition)** |
| P12 | Administrateur, gérer son organisation | Inviter, attribuer des rôles, consulter le journal |

### 2.6 Modèle de données du noyau

| Entité | Attributs principaux |
| --- | --- |
| Organisation | nom, pays d'hébergement, paramètres |
| Utilisateur, Rôle | identité, organisation, rôles, ORCID facultatif |
| Document | titre, description, auteur, organisation, état, origine (directe ou import), date de scellement, scellé par |
| Page | document, numéro d'ordre, titre, date et précision, état, date d'archivage, archivée par, empreinte, fichier physique, texte reconnu, page corrigée (erratum) |
| Bloc | page, ordre, type, contenu ou fichier, statut, origine, niveau de validation, sources |
| Source | type de source (typologie, section 5.1), référence, lien éventuel vers une page archivée, indicateurs factuels |
| Fichier importé | original et empreinte, format, représentation archivable et empreinte, moteur de conversion, accepté par, accepté le |
| Consentement | page ou bloc, personne ou communauté, type, preuve, date |
| Journal | horodatage, utilisateur, opération, objet, empreinte de l'entrée précédente |

L'entité « Autorisation de publication » et la « Version publique » du premier jet du noyau sont remplacées par le module Publication (section 3.5).

### 2.7 Ce que contient une page stockée (proposition)

| Dans l'espace privé (toujours) | Dans l'espace des publications (si publiée) |
| --- | --- |
| **Original** : le fichier importé tel quel, s'il y en a un | **Copie publique** : uniquement les blocs autorisés |
| **Représentation archivable** : la page scellée (PDF/A ou image), avec son empreinte | **Copie de présentation publique** : version légère et miniature |
| **Copie de présentation** : version légère, régénérable | **Texte public** : l'OCR limité aux blocs publiés |
| **Texte reconnu** : OCR ou transcription, avec la position de chaque mot | **Métadonnées publiques** autorisées |
| **Métadonnées** : titre, date, auteur, sources, statut, consentements, empreintes | **Empreinte** de la copie publique et historique |

Seuls l'original, la représentation archivable et leurs empreintes font foi. Les copies de présentation et les textes reconnus sont des dérivés, recalculables (meilleur OCR) sans toucher à la page scellée.

### 2.8 Exigences techniques

- Briques open source uniquement, installables sur site ou chez un hébergeur du pays ✅.
- Application unique découpée en modules ; PostgreSQL ; stockage objet compatible S3 (MinIO) ; recherche plein texte dans PostgreSQL au départ, OpenSearch ou pgvector ensuite.
- OCR (Tesseract ou PaddleOCR), transcription (Whisper) et extraction d'entités calculés une seule fois à l'archivage.
- Trois copies des fichiers archivés, dont une hors site ; vérification périodique des empreintes.
- Données chiffrées, accès journalisés, registre des traitements.
- Interface en français, utilisable sur téléphone en connexion faible (application web progressive) ; API ouverte et moissonnage OAI-PMH.
- Couche IA interne unique, remplaçable, qui applique statuts et « Non sourcé ».
- Dimensionnement pilote : environ 10 000 pages et 50 utilisateurs.

### 2.9 Hors périmètre de la première version

Recherche relationnelle avancée, immersion et dialogue IA, laboratoire d'idées, validation par les pairs, vidéo (sauf extraits courts), architecture distribuée (Kafka, Kubernetes).

### 2.10 Critères de réussite du pilote (proposition)

- Au moins 500 pages archivées et 30 utilisateurs actifs en six mois.
- La recherche retrouve la bonne page dans la grande majorité des cas testés.
- Aucune page archivée altérée (empreintes vérifiées).
- Une partie du fonds publiée et consultée.
- Des retours qui confirment l'intérêt de passer à la phase 2.

## 3. Le module Publication et le portail public partagé

Principe : **l'organisation décide, la plateforme contrôle et diffuse, le public consulte.** Le portail est un service central de diffusion multi-organisations, pas l'écran public de la GED d'une organisation.

### 3.1 Décisions de gouvernance ✅

| Sujet | Décision |
| --- | --- |
| Qui autorise | L'auteur, dans le cadre de son organisation. Tout auteur appartient à une organisation. Les visiteurs qui créent un compte, y compris les auteurs indépendants, relèvent de l'organisation principale, celle qui exploite la plateforme |
| Contrôle | Automatique : la plateforme exécute des contrôles techniques et documentaires avant toute mise en ligne |
| Visibilité | Un portail public partagé : toutes les organisations y publient, chacune clairement identifiée |
| Version publique | Copie publique séparée (pas d'assemblage à la volée) |
| Retrait et expiration | Retenus. Retirer une publication ne touche pas la page archivée, qui reste scellée dans l'espace privé |

Autres principes : la publication est un domaine métier autonome (pas un simple indicateur « public ») ; le droit de publier est distinct du droit de lire ; un visiteur ne peut jamais obtenir un extrait d'une page privée, même indirectement ; l'administration centrale n'a aucun accès implicite aux fonds privés ; une publication référence des **pages archivées précises**, ce qui garantit l'immutabilité sans gestion de versions.

### 3.2 Les trois espaces

| Espace | Contenu | Accès |
| --- | --- | --- |
| Espace documentaire privé (par organisation) | Originaux, documents, pages, blocs, OCR privé, métadonnées, habilitations, consentements | Utilisateurs de l'organisation selon leurs droits |
| Espace central des publications | Demandes, autorisations, résultats de contrôle, copies publiques, index public, historique | Service central de publication |
| Portail public partagé | Uniquement les copies publiques et leurs métadonnées publiques | Tout le monde |

Flux : l'auteur sélectionne et autorise, le service central contrôle, génère la copie publique, indexe et trace, puis le portail diffuse. L'organisation principale publie ses propres documents comme n'importe quelle organisation.

### 3.3 Cycle de vie d'une publication

1. **Brouillon** : choix du périmètre (document, pages ou blocs archivés).
2. **En attente d'autorisation** : un utilisateur habilité doit valider.
3. **Autorisé** : périmètre explicitement autorisé, avec acceptation d'une déclaration de responsabilité.
4. **Contrôle automatique** : la plateforme exécute les règles.
5. **Rejeté ou en attente de correction** : un contrôle bloquant a échoué ou est incertain.
6. **Prêt à publier** : contrôles obligatoires réussis, copie publique générée.
7. **Publié** : visible sur le portail et dans l'index public.
8. **Suspendu, retiré ou expiré** : plus accessible ; historique conservé.

Pour une autorisation qui couvre les pages futures (R15), chaque nouvelle page archivée passe sa propre campagne de contrôles avant d'être publiée **(proposition)**.

### 3.4 Contrôles automatiques

| Famille | Exemples |
| --- | --- |
| Intégrité | Fichier présent, empreintes vérifiées, page bien archivée |
| Périmètre | Correspondance exacte entre l'autorisé et le publié |
| Sécurité | Antivirus, formats autorisés, fichiers actifs ou suspects |
| Confidentialité | Données personnelles, numéros d'identité, signatures, informations sensibles |
| Métadonnées cachées | Propriétés, commentaires, annotations, pièces jointes |
| Qualité | Lisibilité, pages manquantes, erreurs de conversion |
| Identification | Organisation émettrice et droits de diffusion renseignés |
| Consentements | Consentement enregistré pour les personnes identifiables et les savoirs communautaires ; aucun savoir sacré ou réservé ; aucune fiche de personne vivante sans consentement |
| Sources | Blocs sans source repérés pour afficher « Non sourcé » |

Chaque contrôle conserve son résultat, sa gravité, la version de la règle et ses preuves. Un contrôle incertain ou non exécuté n'est jamais un succès. Les contrôles ne remplacent pas la responsabilité de celui qui autorise.

### 3.5 Modèle de données du module

Toutes les entités portent l'identifiant de l'organisation.

| Entité | Rôle | Attributs principaux |
| --- | --- | --- |
| PublicationRequest | Demande | organisation, document, demandée par, date, état, inclut les pages futures |
| PublicationScopeItem | Élément du périmètre | demande, type (document, page, bloc), page ou bloc archivé visé |
| PublicationAuthorization | Autorisation | demande, autorisée par, rôle, date, déclaration acceptée |
| PublicationPolicy | Règle de contrôle | code, nom, active, gravité, version |
| PublicationCheckRun | Campagne de contrôles | demande ou page, début, fin, version du moteur, résultat |
| PublicationCheckResult | Résultat d'un contrôle | campagne, type, résultat, gravité, détails, preuve |
| Publication | Publication effective | organisation, document, date, état, date d'expiration, conditions de téléchargement |
| PublicRepresentation | Copie publique | publication, emplacement, empreinte, nombre de pages, format |
| PublicationPage | Page source et page publique | publication, page archivée source, numéro public, blocs inclus |
| PublicationHistory | Historique | publication, événement, date, acteur, détails |

### 3.6 Portail public partagé

Chaque publication affiche : organisation émettrice, titre et description, catégorie et type, date de publication, date du document si connue, nombre de pages publiques, conditions de consultation et de téléchargement, date d'expiration éventuelle, citation stable de chaque page. L'index public ne contient que les métadonnées publiques et le texte des pages publiées. On cherche dans toutes les organisations, avec des filtres (organisation, type, catégorie, période, domaine). Chaque organisation peut avoir sa page de présentation.

Le retrait déclenche : désactivation de l'accès, retrait de l'index public, invalidation des liens et caches, suppression ou mise hors ligne de la copie publique selon la politique de conservation, inscription dans l'historique. Les copies déjà téléchargées ne peuvent pas être récupérées.

### 3.7 Mise en œuvre technique

- Un module « Publication » dans l'application principale, avec ses tables PostgreSQL, relié au module documentaire par références (Page, Bloc).
- Des workers indépendants pour les contrôles, la génération des copies et l'indexation ; traitements asynchrones, idempotents et rejouables.
- Une outbox transactionnelle pour propager publication et retrait ; une file de tâches simple pour le pilote, Kafka plus tard si besoin.
- Copies publiques dans un compartiment de stockage séparé ; index public distinct ; API publique qui ne lit que les copies et l'index publics.
- Écrans d'administration par organisation, et une supervision centrale (politiques, anomalies) sans accès au contenu privé.

## 4. L'espace d'immersion et de recherche

L'immersion est un **environnement de travail intellectuel** autour d'un thème, d'une question ou d'une hypothèse. Elle aide l'utilisateur à aller au-delà de sa question initiale **sans jamais lui retirer la maîtrise de sa réflexion**. Cinq capacités : explorer, rapprocher, confronter, dialoguer, produire. Elle arrive en phase 2.

### 4.1 Règles d'accès et de fiabilité

- Seul le contenu archivé entre dans une immersion ; on ne cite jamais un brouillon. Un visiteur ne voit que le publié ; un membre d'organisation voit aussi l'archivé auquel il a droit.
- Aucun document n'est copié : un passage référence sa page et son bloc archivés.
- Les droits s'appliquent aussi aux extraits, synthèses, réponses de l'IA et livrables. Une immersion ne donne jamais accès à un document privé parce qu'un autre participant en a extrait un passage.
- Le système ne fabrique jamais d'opposition non documentée, n'invente jamais de référence, et affiche « Non sourcé » sur toute affirmation sans source.
- Les résultats de l'IA sont tracés (modèle, version, sources utilisées) pour rester explicables.

### 4.2 Organisation de l'espace

| Zone | Fonction |
| --- | --- |
| Espace de travail | Mes immersions, leur état (en cours, en pause, collaborative), sources, passages, hypothèses |
| Explorateur thématique | Thèmes, sous-thèmes et pistes proposées, modifiables par l'utilisateur |
| Vue relationnelle | Passages regroupés par relation, avec source, auteur, page, pertinence et justification ; l'utilisateur déplace, épingle, exclut ou reclasse sans toucher la source |
| Dialogue | Questions du système et de l'utilisateur, réponses, approfondissements |
| Laboratoire d'idées | Observations, questions ouvertes, hypothèses, idées, problématiques, pistes d'expérimentation, conclusions |
| Synthèse | Production des livrables |

Une immersion garde son historique complet et peut être mise en pause puis reprise.

### 4.3 Le moteur relationnel

Chaque passage conserve : document, page archivée, bloc, position, texte, référence bibliographique, droits applicables. Liste unifiée des relations **(proposition)** :

| Famille | Relations |
| --- | --- |
| Accord | Similitude, complémentarité, explication |
| Désaccord | Opposition (contradiction), nuance, exception |
| Logique | Causalité, généralisation, application (cas concret) |
| Cadre | Contexte, chronologie, définition |

Une relation peut relier deux passages ou plus. Chaque relation proposée par l'IA affiche sa justification et reste « proposée » tant qu'une personne ne l'a pas validée.

### 4.4 Le moteur de pluralité

| Réglage | Options |
| --- | --- |
| Orientation | Neutre, thèse, antithèse, synthèse, critique, alternative |
| Ouverture du champ | Sujet strict, sujet élargi, interdisciplinaire, exploration libre |
| Sources | Scientifiques, institutionnelles, historiques, témoignages, rapports techniques, écoles de pensée, toutes |
| Contexte | Historique, géographique |
| Profondeur | Étendue de l'exploration |

L'utilisateur peut demander à tout moment « l'autre aspect » d'une question. La **fiabilité** d'une source (section 5.1) reste distincte de sa **pertinence**. L'exploration libre est le pont vers la découverte de l'inconnu.

### 4.5 Le dialogue

Sept catégories de questions posées par le système : compréhension, précision, confrontation, ouverture, raisonnement, créativité, vérification. Après chaque réponse, le système peut préciser, relancer une recherche, proposer une contradiction, ouvrir un thème, proposer une synthèse ou inviter à formuler une hypothèse. Exemple : dans une immersion sur les déchets agricoles, la réponse « coût et transport » mène le système à chercher les passages qui confirment ou nuancent ces deux facteurs, puis à suggérer des unités décentralisées. Les réponses de l'utilisateur sont des contributions, pas des faits : elles entrent au niveau « proposition ».

### 4.6 Le laboratoire d'idées et le cycle d'une idée

Une idée devient un objet indépendant de la conversation. Elle commence privée, puis peut être partagée (moi, équipe, communauté). Cycle :

| Étape | Statut | Ce que fait l'utilisateur | Ce que fournit la plateforme |
| --- | --- | --- | --- |
| Idée | Idée émergente | Note une intuition ou retient une suggestion | Capture rapide, rattachement aux sources |
| Hypothèse | Hypothèse | Formule un énoncé testable | Modèle de formulation, ce qui la réfuterait |
| Recherche documentaire | Hypothèse | Rassemble les sources favorables, contraires, complémentaires | Recherche ciblée |
| Confrontation | Hypothèse et interprétations | Examine les arguments contraires | Vue comparative, contradictions |
| Expérimentation | Hypothèse | Conçoit et mène un test | Modèle de protocole |
| Résultat | Résultat expérimental | Enregistre les résultats, même négatifs | Dépôt des données |
| Nouvelle connaissance | Fait documenté (après validation) | Fait valider et publie | Archivage, réintégration dans le patrimoine |

Une idée peut aussi être mise en veille, abandonnée ou réfutée ; ces états sont conservés, car une piste écartée a une valeur scientifique. L'espace d'idées peut d'abord être manuel, avant les suggestions de l'IA.

### 4.7 Collaboration

| Rôle | Capacités |
| --- | --- |
| Initiateur | Créer et configurer l'immersion |
| Participant | Explorer, répondre, contribuer, voter pour prioriser des pistes |
| Chercheur | Ajouter sources, analyses, hypothèses |
| Encadreur | Poser des questions, orienter |
| Validateur | Examiner et valider les contributions |
| Observateur | Consulter sans modifier |

Les rôles sont configurables par organisation et par immersion. On distingue toujours les contributions individuelles des conclusions collectives. **Votes (option A) ✅** : un vote sert uniquement à prioriser les pistes de recherche, jamais à valider une connaissance ; la validation reste celle des validateurs et des sources. Une synthèse automatique des convergences, divergences et questions non résolues, avec ses sources, peut être livrée comme document de l'immersion.

### 4.8 Livrables

Dossier thématique, synthèse comparative, rapport de recherche, bibliographie commentée, analyse contradictoire, rapport d'hypothèses, document de propositions. Chaque affirmation renvoie à sa source, sa page et son passage. Un livrable devient un document de la plateforme, archivable puis publiable via le module Publication **(proposition)**.

### 4.9 Déroulement d'une immersion

1. Création : sujet, question ou hypothèse.
2. Configuration : angles, pluralité, sources, profondeur.
3. Exploration : récupération des passages accessibles.
4. Rapprochement : regroupement par relation et pertinence.
5. Immersion interactive : consulter, comparer, annoter, répondre.
6. Approfondissement : nouvelles pistes, éléments manquants.
7. Émergence d'idées : structuration dans le laboratoire.
8. Capitalisation : contributions conservées, livrables archivés, éventuellement publiés.

### 4.10 Modèle de données et architecture

| Domaine | Entités |
| --- | --- |
| Immersions | Immersion, ImmersionSession, ImmersionParticipant, ImmersionConfiguration, ImmersionTheme, ImmersionHistory |
| Recherche et relations | ResearchQuery, ResearchResult, DocumentExcerpt, ExcerptRelation, ExcerptGroup, ExcerptRanking, ResearchSource |
| Dialogue | ImmersionQuestion, ImmersionResponse, DialogueTurn, KnowledgeContribution, KnowledgeValidation, ResearchAnnotation |
| Laboratoire | ResearchIdea, ResearchHypothesis, ResearchProblem, ExperimentProposal, ResearchConclusion, IdeaRelation |

DocumentExcerpt référence une Page et un Bloc archivés et la position du passage ; KnowledgeContribution porte le statut, le niveau de validation et l'origine ; toutes les entités portent l'organisation.

Architecture : interface Immersion (web, technologie selon le langage retenu), API Immersion, moteur de recherche (plein texte et par le sens, filtré par les droits avant tout résultat), moteurs relationnel, de dialogue et de connaissances séparés, services communs (PostgreSQL, index, recherche vectorielle, stockage objet, couche IA unique).

### 4.11 Orientations sur l'usage (avis de Claude, à confirmer)

| Question | Orientation |
| --- | --- |
| Mode d'utilisation | Les deux, en commençant par l'individuel en phase 2, le collaboratif ensuite |
| Qui dirige | Pilotage partagé : l'utilisateur garde toujours la main |
| Devenir de la connaissance produite | Base commune après validation ; passage au public seulement via le module Publication |
| Comportement de l'IA | Adaptatif, avec un réglage que l'utilisateur peut baisser |

## 5. Concepts complémentaires

Sur les sept concepts proposés, trois prolongent l'existant (traçabilité, laboratoire collaboratif, découverte de l'inconnu) et quatre sont nouveaux (patrimoine de connaissances, veille, transmission, moteur de décision). Le laboratoire collaboratif est déjà couvert par la section 4.7.

### 5.1 La traçabilité : une règle du noyau ✅

La traçabilité n'est pas un module ultérieur mais une **règle transversale présente dès le noyau**, car elle conditionne la crédibilité du reste. L'essentiel est déjà en place : sources par bloc et passage repéré dans l'OCR, référence à une page archivée (qui rend inutile la gestion de versions), date et auteur en métadonnées, statut et niveau de validation, relations « opposition » et « nuance » affichées à côté de l'affirmation, empreintes et journal.

**Fiabilité des sources ✅** : une typologie plutôt qu'une note chiffrée, qui pénaliserait injustement les savoirs oraux et communautaires.

- Types : publication évaluée par des pairs, document institutionnel, ouvrage, rapport technique, témoignage, source orale, document personnel.
- Indicateurs factuels : auteur identifié, date connue, nombre de sources qui corroborent ou contredisent.
- Attribution : l'auteur propose le type à l'archivage, un validateur ou un archiviste le confirme, la corroboration est calculée automatiquement.

### 5.2 Le patrimoine de connaissances (priorité 2)

Au-delà des documents, il conserve les **connaissances qui en sont extraites** : personnes, lieux, événements, institutions, périodes, théories, découvertes, et leurs relations. C'est la forme concrète du graphe de connaissances du pilier 2, et le lien naturel entre archivage, recherche, immersion et innovation.

Une **fiche** est la page de synthèse créée pour une entité repérée dans les archives. Par exemple, la fiche « Jean M., chef de village » réunit son nom, ses dates, les lieux et personnes liés, et les pages archivées qui parlent de lui. Elle est construite automatiquement à partir des pages, puis validée.

Fonctionnalités : concepts communs à plusieurs documents, liens entre personnes, événements, idées et institutions, évolution d'une connaissance dans le temps, toutes les sources d'une affirmation, repérage de ce qui est insuffisamment documenté.

Règles :

- Les entités ne sont extraites que des pages archivées, une seule fois, à l'archivage.
- Chaque entité et chaque relation garde le lien vers les passages qui la fondent, avec statut et niveau de validation. L'IA propose, une personne valide.
- **Visibilité stricte ✅** : une fiche n'apparaît à un utilisateur que si au moins une de ses sources lui est accessible, et n'affiche que ce que ces sources établissent (ni nombre total de sources, ni liens fondés sur des documents privés). Sur le portail public, une fiche ne s'appuie que sur des pages publiées.
- **Fiches de personnes vivantes privées par défaut ✅**, avec consentement pour toute publication.
- Pour le pilote Mouyondzi : fiches des familles, lieux, événements et dates du village, nourries par les pages archivées et leur chronologie.

### 5.3 La transmission des connaissances (priorité 3)

Transformer les archives en ressources pédagogiques : parcours d'apprentissage, questions de compréhension, études de cas, exercices, chronologies, comparaisons de théories, parcours adaptés au niveau. C'est le plus proche du terrain Mouyondzi (transmettre l'histoire du village aux jeunes et aux écoles) et des organismes de formation.

- Une ressource générée est un livrable : un document de la plateforme, archivable et publiable via le module Publication.
- Chaque question ou exercice renvoie aux pages sources ; l'IA n'invente pas de contenu non sourcé.
- Elle ne s'appuie que sur du contenu dont la publication ou l'usage pédagogique est autorisé.

### 5.4 La veille intelligente (après la transmission)

Un utilisateur définit un sujet à surveiller (par exemple « l'histoire de Mouyondzi ») ; le système lui signale les nouveautés : découverte, réglementation, contradiction avec une connaissance antérieure, évolution d'une théorie, tendance émergente.

**Corpus surveillé ✅ : tout**, c'est-à-dire les pages de son organisation, le portail public partagé (qui relève de l'organisation principale) et des sources externes via des connecteurs. Restent à préciser : quelles sources externes, et avec quels droits d'usage.

- Une alerte ne porte que sur du contenu que l'utilisateur a le droit de voir ; elle ne révèle jamais l'existence d'un document privé d'une autre organisation.
- Une alerte interne se déclenche à l'archivage ou à la publication d'une page, jamais sur du contenu en construction.
- Une alerte « contradiction » renvoie aux deux passages en cause.

### 5.5 Le moteur de décision (phase 4)

Aider une organisation à décider à partir de son patrimoine : études et expériences antérieures, comparaison selon les contextes, avantages, inconvénients et risques, scénarios, éléments manquants. L'humain décide. Garde-fous **(proposition)** : chaque scénario affiche ses sources, hypothèses et trous documentaires, et un scénario sans source n'est pas présenté ; le système compare sans recommander de choix par défaut ; une décision prise peut être archivée avec son dossier. Il vise surtout administrations et entreprises.

### 5.6 Parcours types

- **Chercheur** : retrouve les documents sur « conservation des aliments », ouvre la fiche du concept, compare les études contradictoires, reçoit un rapprochement inattendu (idée émergente), le reformule en hypothèse, le partage, mène une expérimentation ; le résultat est archivé.
- **Archiviste** : dépose un fonds, l'IA propose métadonnées et classement au niveau « proposé », il valide ou corrige, le fonds devient interrogeable.
- **Étudiant** (proposition) : suit un parcours d'immersion guidé, obtient des réponses sourcées, garde ses questions.
- **Décideur** (proposition) : tableau de bord des pistes, hypothèses en test, résultats récents, sujets peu documentés.

### 5.7 La découverte de l'inconnu

Nom proposé pour la fonction phare du pilier Innovation **(proposition)**. Cinq questions types : sujets très documentés mais peu reliés, contradictions inexpliquées, domaines qui gagneraient à être rapprochés, informations manquantes dans un corpus, hypothèses nouvelles à étudier. Elle repose sur le patrimoine de connaissances : sans graphe, impossible de voir ce qui manque.

## 6. Décisions arrêtées, phasage et ordre des priorités

### 6.1 Ordre des priorités ✅

L'ordre retenu est celui de Claude, « car on affine le travail » :

1. **Traçabilité**, comme règle du noyau (déjà en grande partie décidée).
2. **Patrimoine de connaissances**, avec la recherche relationnelle, en phase 2. C'est le prochain concept à détailler.
3. **Transmission**, utile tout de suite au pilote.
4. **Veille**, ensuite.

### 6.2 Phasage consolidé

Le phasage ci-dessous reprend la carte des domaines des Concepts complémentaires (le plus récent), ajustée à l'ordre des priorités ✅. Les phases restent des propositions.

| Phase | Contenu | Piliers |
| --- | --- | --- |
| 1 (noyau) | Archivage, édition, scellement ; publication sur le portail partagé ; traçabilité ; niveau Retrouver | 1 et transversal |
| 2 | Recherche relationnelle ; patrimoine de connaissances ; immersion individuelle | 2 et 3 |
| 3 | Transmission, puis veille ; immersion collaborative (laboratoire collectif) ; laboratoire d'idées | 3, 4 et transversal |
| 4 | Découverte de l'inconnu et innovation avancée ; moteur de décision | 4 et nouveau domaine |

Critère de passage de la phase 1 à la phase 2 **(proposition)** : 500 pages archivées et 30 utilisateurs actifs.

### 6.3 Registre des décisions

| Sujet | Décision ✅ | Source |
| --- | --- | --- |
| Lien avec EduCatalog | Projet indépendant | Vision |
| Ce qu'est un document | Création directe ou import d'un fichier, dont les pages deviennent des pages scellées | Vision |
| Visibilité | Archivé ou scellé ne veut pas dire public ; l'auteur autorise le document, des pages ou des blocs | Vision |
| Pages ajoutées à un import | Possibles tant que le document n'est pas scellé, chacune créée physiquement | Vision |
| Page scellée | Ne peut plus être modifiée, car modifier veut dire remplacer | Vision |
| Réponses sans source | Publiables avec l'indicatif « Non sourcé » | Vision |
| Autorité de validation | Validation graduée ; l'IA ne valide jamais | Vision |
| Pilote | Fonds communautaire type Mouyondzi, porté par un laboratoire universitaire | Vision |
| Types de contenus au départ | Texte, image, PDF, audio court ; vidéo plus tard | Vision |
| Démarrage | Modèle de données pour la cible, noyau construit d'abord pour le pilote | Vision |
| Socle technique | Open source, hébergeable sur site ; pas de DevExpress XAF | Vision |
| Parades aux risques | Toutes les parades de la section 1.8 | Vision |
| Publication des pages futures | « Document entier » inclut les pages archivées plus tard, sauf choix contraire (R15) | Noyau |
| Qui autorise la publication | L'auteur, dans le cadre de son organisation ; comptes publics rattachés à l'organisation principale | Gouvernance |
| Version publique | Copie publique séparée | Gouvernance |
| Retrait et expiration | Retenus ; la page archivée reste scellée | Gouvernance |
| Contrôle de publication | Automatique | Gouvernance |
| Portail | Portail public partagé entre organisations | Gouvernance |
| Traçabilité | Règle transversale dès le noyau | Concepts, Q1 |
| Fiabilité des sources | Typologie et indicateurs factuels ; l'auteur propose, un validateur confirme | Concepts, Q2 |
| Visibilité des fiches | Règle stricte | Concepts, Q3 |
| Fiches de personnes vivantes | Privées par défaut | Concepts, Q4 |
| Corpus de la veille | Tout : organisation, portail public, sources externes | Concepts, Q5 |
| Votes | Option A : prioriser les pistes, jamais valider | Concepts, Q6 |
| Ordre des priorités | Traçabilité, patrimoine, transmission, puis veille | Concepts, Q7 |

## 7. Incohérences relevées et questions encore ouvertes

### 7.1 Incohérences entre les documents sources

Douze incohérences ont été relevées. Sept sont déjà réglées par une décision plus récente ou corrigées dans ce document (marquées Résolue ou Corrigée) ; les autres demandent un choix de ta part (marquées À trancher).

| N° | Incohérence | Où | Traitement dans ce document |
| --- | --- | --- | --- |
| 1 | Qui autorise : « l'auteur » (Vision, Noyau) contre « l'organisation propriétaire » (tableau de gouvernance et règles invariantes de la Gouvernance) | Vision, Noyau, Gouvernance | **Résolue** par la décision du 23/11 : l'auteur, dans le cadre de son organisation. Les règles invariantes « seule l'organisation (ou ses délégués) autorise » sont à lire dans ce sens |
| 2 | Retrait d'une publication : « question ouverte » dans la Vision et le Noyau (question 3), « retenu » dans la Gouvernance | Vision, Noyau, Gouvernance | **Résolue** : retrait et expiration retenus |
| 3 | Version publique : le fil de commentaires de R16 propose un assemblage des blocs à la volée avec un seul index filtré (plus léger), resté sans réponse ; la Gouvernance décide la copie séparée | Noyau (commentaire R16), Gouvernance | **Résolue** : copie séparée, générée une seule fois par page. La proposition d'assemblage est abandonnée |
| 4 | Le noyau définit les entités « Autorisation de publication » et « Version publique », que le module Publication remplace | Noyau, Gouvernance | **Résolue** : seul le modèle du module Publication est gardé (section 3.5) |
| 5 | Phasage : la Vision prévoit phase 2 = relier et confronter, phase 3 = espace d'idées, phase 4 = découvrir et innover ; les Concepts placent l'immersion individuelle en phase 2 et le laboratoire collaboratif « phase 2 ou 3 » puis « phase 3 » | Vision, Concepts | **Résolue** par le phasage consolidé (section 6.2), aligné sur l'ordre des priorités |
| 6 | Niveaux de validation : « proposé, revu, validé, contesté, réfuté » (Vision) contre « proposition, à examiner, validée, rejetée (et contestée ?) » (Immersion) | Vision, Immersion | **À trancher.** Proposition : proposition, à examiner, validée, contestée, rejetée |
| 7 | La Vision écrit, à propos des savoirs traditionnels, « comme une page archivée est publique et définitive », alors que la règle validée dit qu'archivé ne veut pas dire public | Vision, section 9 | **Corrigée** ici : une page archivée est définitive, et peut devenir publique ; le consentement doit donc être réglé avant l'archivage |
| 8 | Le pilier 1 de la Vision cite « versions » et « durées de conservation » parmi ses briques, alors qu'une page archivée ne change jamais et ne peut pas être supprimée | Vision, section 3 | **Corrigée** ici : « versions » retiré ; les durées de conservation sont à rediscuter avec la question 7.2-1 |
| 9 | R3 interdit toute suppression d'une page archivée, mais la Vision laisse ouverte la question d'un retrait dans les cas extrêmes (obligation légale, données personnelles, savoir sacré), et les lois sur les données personnelles peuvent l'imposer | Vision, Noyau | **À trancher** (question 7.2-1) |
| 10 | Les pages futures sont publiées automatiquement (R15 validée), mais la Gouvernance demande encore si elles le sont sans nouvelle validation humaine après les contrôles | Noyau, Gouvernance | **À trancher** (question 7.2-4). Proposition : contrôles automatiques obligatoires, sans nouvelle validation humaine sauf contrôle incertain |
| 11 | La veille couvre les sources externes (décision), alors que la recommandation initiale soulignait que cela « change la nature du projet » (droits, coût, fiabilité) | Concepts | **Décision appliquée**, mais il faut définir les sources externes et leurs droits d'usage avant la phase 3 |
| 12 | La Vision demande des parcours guidés pour l'étudiant et un accès simple aux chercheurs individuels, mais l'Immersion demande encore si les visiteurs ont accès à l'immersion sur le contenu publié | Vision, Immersion | **À trancher** (question 7.2-9) |

### 7.2 Questions encore ouvertes

**Modèle documentaire**

1. Peut-on retirer une page archivée dans des cas extrêmes (obligation légale, données personnelles, savoir sacré) ? Si oui, qui décide, et une mention « page retirée » reste-t-elle visible ?
2. La page d'erratum en fin de document convient-elle pour corriger une erreur ?
3. Les pages en construction peuvent-elles être réordonnées (R7) ? Peut-on regrouper des pages en chapitres et archiver un groupe d'un coup ?
4. Les pages ajoutées après autorisation sont-elles publiées sans nouvelle validation humaine après les contrôles ?
5. Le rôle de contributeur invité est-il nécessaire dès la première version ? Qui archive et qui scelle quand plusieurs personnes contribuent ?
6. Faut-il des niveaux intermédiaires entre privé et public (équipe, personnes nommées, établissement) ?
7. Un document scellé peut-il recevoir une suite sous forme d'un document lié (tome 2) **(proposition)** ?

**Publication et portail**

8. Consentements côté public : preuve obligatoire avant publication, ou déclaration de l'organisation ? Faut-il une modération du portail par l'exploitant (signalement de contenus illégaux) ?

**Immersion et connaissances**

9. Les visiteurs (organisation principale) ont-ils accès à l'immersion sur le contenu publié ?
10. Les livrables deviennent-ils automatiquement des documents de la plateforme ?
11. Liste finale des niveaux de validation (incohérence n° 6).
12. Veille : quelles sources externes, avec quels droits d'usage ?

**Projet et technique**

13. Nom de la plateforme et positionnement en une phrase.
14. Langage du socle applicatif (par exemple .NET avec ASP.NET Core, ou autre).
15. Pays et partenaire du pilote.
16. Modèle de déploiement (en ligne, sur site, hybride), pays visés et langues.
17. Modèle économique (abonnement par organisation, par utilisateur, licence).
