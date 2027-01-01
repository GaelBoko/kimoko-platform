# Fiches de recette de Kimoko

Ces fiches permettent à une personne de **tester elle-même chaque version** de Kimoko sur la
stack de développement (`make dev`), sans lire le code. Chaque fiche décrit un scénario de A à
Z : ce qu'il faut préparer, chaque action, et ce qu'on doit observer.

Elles complètent les tests automatiques (`make ci`) sans les remplacer : un test automatique
vérifie une règle, une fiche vérifie qu'un parcours réel fonctionne de bout en bout.

## Comment jouer une fiche

1. Préparer le poste une fois : [RCT-00](RCT-00-preparer-le-poste.md).
2. Se placer sur la version à tester (branche ou étiquette indiquée dans la fiche), puis
   relancer la stack comme le demande la section « Prérequis » de la fiche.
3. Suivre les étapes **dans l'ordre**. Pour chacune, comparer avec le « Résultat attendu » et
   cocher **OK** ou **KO**.
4. Au premier **KO** : noter ce qui a été observé (capture d'écran, heure, message affiché) dans
   la colonne « Observé » et continuer si les étapes suivantes restent jouables.
5. Reporter le résultat global dans le tableau « Historique » en bas de la fiche (date, version,
   testeur, OK/KO).

Les comptes, mots de passe et données utilisés sont **fictifs** et n'existent que sur la stack de
développement. Ne jamais jouer une fiche avec des données réelles du pilote.

## Index

État : **jouable** = la fiche peut être jouée sur la version indiquée ; **à venir** = la fiche
sera écrite avec la tâche qui livre le comportement.

| Fiche | Scénario | Tâche | Depuis | État |
|---|---|---|---|---|
| [RCT-00](RCT-00-preparer-le-poste.md) | Préparer le poste de recette | E0 | E0 | jouable |
| [RCT-E0-01](RCT-E0-01-stack-et-sante.md) | Démarrer la stack et vérifier la santé des services | E0 | E0 | jouable |
| [RCT-E1-01](RCT-E1-01-connexion-et-second-facteur.md) | Se connecter à Kimoko, second facteur des comptes sensibles | E1.2 | E1.2d | jouable |
| [RCT-E1-02](RCT-E1-02-amorcer-installation.md) | Amorcer une installation (`kimoko bootstrap`) et se connecter comme premier administrateur | E1.5f | E1.5f | jouable |
| [RCT-E1-03](RCT-E1-03-profil-et-organisation.md) | Consulter son profil (`/me`), le modifier, lire son organisation | E1.5b | E1.5b | jouable |
| [RCT-E1-04](RCT-E1-04-connexion-application.md) | Se connecter à l'application et choisir l'organisation active | E1.6 | E1.6a | jouable |
| [RCT-E1-05](RCT-E1-05-gerer-les-membres.md) | Gérer les membres : rôles, retrait, dernier administrateur protégé | E1.5d | E1.5d2 | jouable |
| [RCT-E1-06](RCT-E1-06-inviter-un-membre.md) | Inviter un membre, accepter l'invitation | E1.5e | E1.5e2 | jouable (non jouée) |
| RCT-E1-07 | Démonstration de l'epic E1 : isolation entre deux organisations | E1 | — | à venir |
| [RCT-E2-01](RCT-E2-01-verifier-le-journal.md) | Vérifier la chaîne du journal et détecter une altération (`kimoko audit verify`) | E2.2a | E2.2a | jouable (non jouée) |
| [RCT-E2-02](RCT-E2-02-distribuer-les-evenements.md) | Distribuer les événements de l'outbox (`worker-default`) | E2.3b | E2.3b | jouable (partielle) |
| [RCT-E2-03](RCT-E2-03-purger-les-invitations.md) | Purger les invitations expirées (`identity.cleanup_invitations`) | E2.4b | E2.4b | jouable (non jouée) |
| [RCT-E2-04](RCT-E2-04-verifier-le-journal-depuis-l-api.md) | Vérifier le journal depuis l'API (`POST /audit:verify`, `/platform/audit:verify`), consulter le rapport, tâche quotidienne `audit.verify_chain` | E2.2b | E2.2b2 | jouable (non jouée) |
| [RCT-E2-05](RCT-E2-05-rejouer-une-action.md) | Rejouer une action avec la même `Idempotency-Key` (même réponse, `409` si autre corps) | E2.5 | E2.5a | jouable (non jouée) |
| [RCT-E2-06](RCT-E2-06-recevoir-une-notification-par-e-mail.md) | Recevoir une notification par e-mail, couper l'e-mail d'un type pour l'organisation | E2.6 | E2.6b | jouable (non jouée) |
| [RCT-E2-07](RCT-E2-07-demonstration-epic-e2.md) | Démonstration de l'epic E2 : 1 000 opérations, altération détectée, worker tué | E2 | E2.8 | jouable (non jouée) |
| [RCT-E3-01](RCT-E3-01-televerser-un-fichier.md) | Téléverser un fichier en parts présignées, reprendre après une coupure | E3.3 | E3.3b | jouable (non jouée) |
| [RCT-E3-02](RCT-E3-02-verifier-un-televersement.md) | Vérification d'un téléversement : empreinte, type réel, ZIP, chiffrement, antivirus | E3.3, E3.4 | E3.3c, E3.4 | jouable (non jouée) |
| [RCT-E3-03](RCT-E3-03-relire-un-fichier-prive.md) | Relire un fichier privé par un lien signé de 60 secondes | E3.5 | E3.5 | jouable (non jouée) |
| [RCT-E3-04](RCT-E3-04-verifier-l-integrite-d-un-fichier.md) | Vérifier l'intégrité d'un fichier stocké (intact, altéré, absent) | E3.6 | E3.6 | jouable (non jouée) |
| [RCT-E3-05](RCT-E3-05-demonstration-epic-e3.md) | Démonstration de l'epic E3 (500 Mo repris, EICAR, SVG, octets chiffrés) | E3 | E3.7 | jouable (non jouée) |
| [RCT-E4-01](RCT-E4-01-creer-un-document.md) | Créer et modifier un document, brouillon invisible des autres (P1) | E4.2 | E4.2 | jouable (non jouée) |
| [RCT-E4-02](RCT-E4-02-ajouter-des-pages.md) | Ajouter, modifier, réordonner et supprimer des pages en construction (P2) | E4.3 | E4.3 | jouable (non jouée) |
| [RCT-E4-03](RCT-E4-03-composer-une-page-avec-des-blocs.md) | Composer une page avec des blocs de texte et de fichier (P2) | E4.4 | E4.4 | jouable (non jouée) |
| [RCT-E4-04](RCT-E4-04-citer-des-sources.md) | Citer, réutiliser et retirer une source ; invisible des autres (R18) | E4.5a | E4.5a | jouable (non jouée) |
| [RCT-E4-05](RCT-E4-05-qualifier-et-valider-un-bloc.md) | Qualifier un bloc, demander un examen, historique (R19) | E4.5b | E4.5b | jouable (non jouée) |
| [RCT-E4-06](RCT-E4-06-enregistrer-un-consentement.md) | Consentement avec preuve, nom protégé, révocation, suppression du brouillon | E4.5c | E4.5c | jouable (non jouée) |
| [RCT-E4-07](RCT-E4-07-inviter-un-contributeur.md) | Inviter un membre sur un document, puis le retirer (H-08) | E4.6 | E4.6 | jouable (non jouée) |
| RCT-E4-08, RCT-E4-09 | Numéros non attribués : la ROADMAP n'a pas de tâche E4.8 ; ne pas les réutiliser | — | — | vides (décision du 13/12/2026) |
| [RCT-E4-10](RCT-E4-10-mes-documents.md) | « Mes documents » dans l'application : lister, créer, modifier, conflit | E4.7a | E4.7a | jouable (non jouée) |
| [RCT-E4-11](RCT-E4-11-atelier.md) | « Atelier » : ajouter, déplacer et supprimer des pages en construction | E4.7b | E4.7b | jouable (non jouée) |
| [RCT-E4-12](RCT-E4-12-editeur-de-page.md) | « Éditeur de page » : titre, date, section, auteur, conflit de version | E4.7c | E4.7c | jouable (non jouée) |
| [RCT-E4-13](RCT-E4-13-blocs-de-texte.md) | « Éditeur de page » : blocs de texte, mise en forme préservée, conflit de version (P2) | E4.7d | E4.7d | jouable (non jouée) |
| [RCT-E4-14](RCT-E4-14-ajouter-un-fichier.md) | « Éditeur de page » : ajouter une image, un PDF et un son (P2) | E4.7e | E4.7e | jouable (non jouée) |
| [RCT-E4-15](RCT-E4-15-fichier-refuse-ou-envoi-interrompu.md) | « Éditeur de page » : fichier refusé, envoi interrompu et repris | E4.7e | E4.7e | jouable (non jouée) |
| [RCT-E4-16](RCT-E4-16-ouvrir-et-legender-un-fichier.md) | « Éditeur de page » : ouvrir un fichier et modifier sa légende | E4.7e | E4.7e | jouable (non jouée) |
| [RCT-E4-17](RCT-E4-17-confort-de-navigation.md) | Naviguer dans l'application : titres, mobile, erreurs en français, retour après reconnexion | F1 | F1 | jouable (non jouée) |
| [RCT-E4-18](RCT-E4-18-apparence-le-registre.md) | Apparence « Le Registre » : couleurs, polices, français et lingala | F2 | F2 | jouable (non jouée) |
| [RCT-E4-19](RCT-E4-19-citer-des-sources-dans-l-editeur.md) | « Éditeur de page » : statut d'un bloc, citer et retirer une source (R18) | E4.7f | E4.7f | jouable (non jouée) |
| [RCT-E4-20](RCT-E4-20-inviter-un-contributeur-dans-l-atelier.md) | « Atelier » : inviter un contributeur par son adresse puis le retirer (H-08) | E4.7g | E4.7g | jouable (non jouée) |
| [RCT-E4-21](RCT-E4-21-ajouter-un-gros-fichier.md) | « Éditeur de page » : ajouter un très gros fichier sans figer ni fermer l'application | E4.7e | E4.7e | jouable (non jouée) |
| [RCT-E4-22](RCT-E4-22-mes-documents-en-registre.md) | « Mes documents » en registre : marge de dates, filtres, vide, panne, mobile et sombre | F3 | F3 | jouable (non jouée) |
| [RCT-E4-23](RCT-E4-23-atelier-en-registre.md) | « Atelier » en registre : rangs, une action principale, dialogues de retrait, mobile et sombre | F4 | F4 | jouable (non jouée) |
| [RCT-E4-24](RCT-E4-24-editeur-en-registre.md) | « Éditeur de page » en registre : fiche repliée, blocs, dialogue de suppression, fichiers, mobile et sombre | F5 | F5 | jouable (non jouée) |
| [RCT-E4-25](RCT-E4-25-qualifier-un-bloc-dans-l-editeur.md) | « Qualifier un bloc » : statut avec raison, demande d'examen, historique, verrou H-35, mobile et sombre | F6 | F6 | jouable (non jouée) |
| [RCT-E4-26](RCT-E4-26-sensibilite-et-consentements-dans-l-editeur.md) | « Sensibilité et consentements » d'un bloc : sensibilité, consentement avec pièce, révocation, mobile et sombre | F7 | F7 | jouable (non jouée) |
| [RCT-E4-27](RCT-E4-27-parcours-clavier-de-l-editeur.md) | Éditeur de page au clavier et au lecteur d'écran : qualifier, consentements, sources, blocs, focus et annonces | F9 | F9 | jouable (non jouée) |
| [RCT-E4-28](RCT-E4-28-consentements-d-une-page-entiere.md) | Consentements d'une page entière : enregistrer, lister, révoquer, ETag relu | F11 | F11 | jouable (non jouée) |
| [RCT-E4-29](RCT-E4-29-boutons-aria-disabled-et-focus.md) | Boutons occupés ou inactifs : focus conservé au clavier, annonce « Envoi en cours… » | F13 | F13 | jouable (non jouée) |
| [RCT-E4-30](RCT-E4-30-preparer-les-comptes-et-lancer-p1-p2.md) | Préparer les comptes et lancer les parcours P1 et P2 (clôture d'E4) | E4 | E4 | reportée (étapes 2 à 5) |
| [RCT-E5-01](RCT-E5-01-apercu-d-archivage.md) | Aperçu d'archivage d'une page : contrôles, PDF/A, jeton (P3) | E5.3 | E5.3 | jouable (non jouée) |
| [RCT-E5-02](RCT-E5-02-archiver-une-page.md) | Archiver et sceller une page : numéro, sceau, idempotence, jeton (P3) | E5.4c | E5.4c | jouable (non jouée) |
| [RCT-E5-03](RCT-E5-03-archiver-plusieurs-pages.md) | Archiver plusieurs pages d'un coup : ordre, arrêt au premier échec, reprise (P3) | E5.6 | E5.6 | jouable (non jouée) |
| [RCT-E5-04](RCT-E5-04-archiver-depuis-l-editeur.md) | « Archiver la page » dans l'éditeur : contrôles, aperçu, confirmation, sceau et citation (P3) | E5.9 | E5.9 | jouée par script le 13/12/2026 |
| [RCT-E5-05](RCT-E5-05-purger-les-orphelins.md) | Purger les objets orphelins de l'archive : compte dédié, désactivation par défaut | E5.7a | E5.7a | jouable (non jouée) |
| [RCT-E5-06](RCT-E5-06-archiver-plusieurs-pages-depuis-l-atelier.md) | Archiver plusieurs pages depuis l'atelier : sélection, aperçus, confirmation unique, arrêt et reprise (P3) | E5.9 | E5.9 | jouée par script le 13/12/2026 |
| [RCT-E5-07](RCT-E5-07-purger-working.md) | Purger les fichiers inutilisés de `working` : désactivation par défaut, brouillons intacts | E5.7b | E5.7b | jouable (non jouée) |
| [RCT-E5-08](RCT-E5-08-verifier-le-sceau-d-une-page.md) | Vérifier le sceau d'une page archivée : manifeste, recalcul des empreintes, résultat | E5.8 | E5.8 | jouable (non jouée) |
| [RCT-E6-01](RCT-E6-01-texte-natif-d-une-page.md) | Texte reconnu d'une page archivée : texte natif des blocs de texte, une ligne courante, sceau intact | E6.1a | E6.1a | jouable (non jouée) |
| [RCT-E6-02](RCT-E6-02-texte-d-un-pdf.md) | Texte d'un PDF archivé : couche texte lue dans l'archive, PDF scanné sans texte, sceau intact | E6.1b | E6.1b | jouable (non jouée) |
| [RCT-E6-03](RCT-E6-03-ocr-d-une-image-et-d-un-scan.md) | OCR d'une image et d'un PDF scanné : texte et positions des mots, PDF à texte non relu, sceau intact | E6.1c | E6.1c | jouable (non jouée) |
| [RCT-E6-04](RCT-E6-04-transcription-d-un-enregistrement.md) | Transcription d'un enregistrement audio : texte et horodatage des mots, sceau intact | E6.1d | E6.1d | jouable (non jouée) |
| [RCT-E6-05](RCT-E6-05-miniatures-et-versions-legeres.md) | Miniatures et versions légères d'une page archivée : WebP sans métadonnées, PDF, sceau intact | E6.3a | E6.3a | jouable (non jouée) |
| [RCT-E6-06](RCT-E6-06-copie-legere-opus.md) | Copie légère Opus d'un enregistrement archivé : sans étiquettes, jamais plus lourde, sceau intact | E6.3b | E6.3b | jouable (non jouée) |
| [RCT-E6-07](RCT-E6-07-relancer-la-reconnaissance.md) | Relancer la reconnaissance du texte après un changement de moteur : texte ajouté, ancien conservé, sceau intact | E6.4 | E6.4 | jouable (non jouée) |
| [RCT-E6-08](RCT-E6-08-lire-le-texte-reconnu.md) | Lire le texte reconnu et les dérivés d'une page archivée par l'API : ordre, texte courant, liens de 60 s, droits | E6.5 | E6.5 | jouable (non jouée) |
| [RCT-E6-09](RCT-E6-09-lire-le-texte-reconnu-a-l-ecran.md) | Lire à l'écran le texte reconnu d'une page archivée : moteur et qualité, tranches, liens de 60 s | E6.5 (front) | E6.5 | jouable (non jouée) |
| [RCT-E7-01](RCT-E7-01-tables-d-import.md) | Tables d'import : états, un import actif par document, aperçus de pages, gardes de la base | E7.1 | E7.1 | jouable (non jouée) |
| [RCT-E7-02](RCT-E7-02-image-de-conversion.md) | Image de conversion `worker-ingest` : LibreOffice sans réseau ni droits, outils écartés absents, mesures | E7.2a | E7.2a | jouable (non jouée) |
| [RCT-E7-03](RCT-E7-03-fournisseurs-de-conversion.md) | Fournisseurs de conversion d'un import : règles, PDF, images, ZIP, LibreOffice | E7.2b | E7.2b | jouable (non jouée) |
| [RCT-E7-04](RCT-E7-04-conversion-d-un-import.md) | Conversion d'un import : aperçus par page, échecs avec code, garde contre les macros | E7.2c | E7.2c | jouable (non jouée) |
| [RCT-E7-05](RCT-E7-05-creer-et-lire-un-import.md) | Créer un import (nouveau document ou ajout), le suivre, lire ses aperçus et ses liens signés | E7.3a | E7.3a | jouable (non jouée) |
| [RCT-E7-06](RCT-E7-06-revue-et-rejet-d-un-import.md) | Revue d'un import : modifier titre, date et sensibilité d'une page, la marquer vérifiée, rejeter l'import | E7.3b | E7.3b | jouable (non jouée) |
| [RCT-E7-07](RCT-E7-07-acceptation-d-un-import.md) | Accepter un import : pages archivées dans l'ordre, refus (pages non vérifiées, consentement), échec qui garde les pages archivées | E7.3c | E7.3c | jouable (non jouée) |
| [RCT-E7-08](RCT-E7-08-importer-un-fichier-a-l-ecran.md) | Importer un fichier depuis l'application : envoi, conversion, revue page par page, acceptation ou rejet, refus, hors connexion | E7.4 (front) | E7.4 | jouable (non jouée) |
| [RCT-E8-01](RCT-E8-01-sceller-un-document.md) | Sceller un document : confirmation typée, refus (brouillons, aucune page, import en cours, droits), plus aucune page ensuite | E8.1 | E8.1 | jouable (non jouée) |
| [RCT-E8-02](RCT-E8-02-sceller-un-document-a-l-ecran.md) | Sceller un document depuis l'application : avertissement, phrase de confirmation, brouillons qui bloquent, plus aucune page ensuite, hors connexion | E8.1 (front) | E8.1 | jouable (non jouée) |
| [RCT-E8-03](RCT-E8-03-corriger-par-un-erratum.md) | Corriger une page archivée par un erratum : brouillon en fin de document, refus (cible non archivée, document scellé, droits), renvoi visible après archivage seulement | E8.2 | E8.2 | jouable (non jouée) |
| [RCT-E8-04](RCT-E8-04-lire-un-document-dans-le-temps.md) | Lire un document dans le temps : pages archivées datées puis non datées, intervalle `from`/`to` par chevauchement, pagination, refus (422, curseur, 404) | E8.3 | E8.3 | jouable (non jouée) |
| [RCT-E8-05](RCT-E8-05-lire-un-document-dans-le-temps-a-l-ecran.md) | Lire un document dans le temps depuis l'application : pages datées puis non datées, période, période à l'envers, suite, hors connexion, document introuvable | E8.3 (front) | E8.3 | jouable (non jouée) |
| [RCT-E8-06](RCT-E8-06-corriger-par-un-erratum-a-l-ecran.md) | Corriger une page archivée par un erratum depuis l'application : préparer, ouvrir l'éditeur, renvois dans les deux sens, invitée, hors connexion, document scellé | E8.2 (front) | E8.2 | jouable (non jouée) |
| [RCT-E8-07](RCT-E8-07-lier-un-document-a-sa-suite.md) | Lier un document à sa suite : refus de boucle (2 et 3 maillons, chaîne cachée), « suite de » et « suivi par » au détail, document scellé continué, cible illisible | E8.4 | E8.4 | jouable (non jouée) |
| [RCT-E8-08](RCT-E8-08-lier-un-document-a-sa-suite-a-l-ecran.md) | Lier un document à sa suite depuis l'application : champ « Suite de », liens « Suite de » / « Suivi par », refus de boucle, document scellé | E8.4 (front) | E8.4 | jouable (non jouée) |
| [RCT-E9-01](RCT-E9-01-rechercher-dans-mes-archives.md) | Rechercher dans mes archives : mot trouvé (accents, formes), extrait, citation, brouillon d'un autre auteur, document `restricted` et autre organisation invisibles, curseur, aucune trace dans les journaux | E9.1, E9.2 | E9.2 | jouable (non jouée) |
| [RCT-E9-02](RCT-E9-02-rechercher-a-l-ecran.md) | Rechercher depuis l'application : extrait surligné, citation, ouverture de la page au passage, brouillons, filtres, pagination, autre auteur, second facteur | E9.3 (front) | E9.3 | jouable (non jouée) |
| [RCT-E9-03](RCT-E9-03-rejouer-le-jeu-d-evaluation-de-la-recherche.md) | Rejouer le jeu d'évaluation de la recherche : `make eval-search`, score par catégorie, ratés listés, échec sous 90 % | E9.4 | E9.4 | jouable (non jouée) |
| [RCT-E10-01](RCT-E10-01-demander-la-publication.md) | Demander la publication : brouillon, périmètre résolu et avertissements, modification avec `If-Match`, soumission, annulation, 404 pour tout autre que l'auteur, brouillon et bloc `sacred` refusés, aucune trace dans les journaux | E10.2a, E10.2b | E10.2b | jouable (non jouée) |
| [RCT-E10-02](RCT-E10-02-autoriser-et-controler-une-publication.md) | Autoriser une publication : déclaration, licence, droits (404, second facteur), contrôles lancés puis lus sans contenu, demande à corriger tant que des règles manquent, relance, événement `PublicationReady` | E10.3a, E10.3b, E11.3b1 | E11.3b1 | jouable (non jouée) |
| [RCT-E10-03](RCT-E10-03-lever-un-controle-incertain.md) | Lever un contrôle incertain : droits (404, second facteur), refus de `failed`, `error`, `skipped`, avertissement, déjà levé, ancienne campagne, levée suivie de `ready` et de `PublicationReady`, raison absente du journal | E10.4a, E11.3b1 | E11.3b1 | jouable (non jouée) |
| [RCT-E10-04](RCT-E10-04-parametrer-les-regles-de-controle.md) | Paramétrer les règles de contrôle : droit `policy.manage` (second facteur), lecture des 14 règles, nouvelle version par `PUT`, refus de désactiver une règle bloquante ou d'activer une règle de la phase 2, paramètre inconnu, effet d'un seuil sur `privacy.pii`, journal sans valeurs | E10.4b | E10.4b | jouable (non jouée) |
| [RCT-E10-05](RCT-E10-05-preparer-et-autoriser-une-publication-a-l-ecran.md) | Préparer et autoriser une publication à l'écran : périmètre tout ou sélection, blocs sacrés en texte, licence et déclaration, enregistrement, conflit 412, hors connexion sans envoi ni rejeu, autorisation et contrôles en cours, abandon, 404 | E10.5a | E10.5a | jouable (non jouée) |
| [RCT-E10-06](RCT-E10-06-lire-les-controles-et-lever-un-doute-a-l-ecran.md) | Lire les contrôles et lever un doute à l'écran : contrôles en cours sans compteur, « Doute à lever » et « Doute levé » jamais « Réussi », aucun extrait, réussites repliées, lien vers le bloc, relance, raison de 10 à 1 000 caractères, ancienne campagne, hors connexion, tableau ou cartes | E10.5b | E10.5b | jouable (non jouée) |
| [RCT-E10-07](RCT-E10-07-parametrer-les-regles-a-l-ecran.md) | Paramétrer les règles de contrôle à l'écran : lien réservé, second facteur, 14 règles par famille sans code technique, seuil en pourcentage, désactiver puis réactiver une règle non bloquante, règle bloquante toujours active, phase 2 non activable, hors connexion, tableau ou cartes | E10.5c | E10.5c | jouable (non jouée) |
| [RCT-E11-01](RCT-E11-01-tables-de-la-base-publique.md) | Tables de la base publique : six tables `pub.*`, `public_reader` en lecture seule, écriture de `publisher_writer`, slug réutilisable après retrait, contrôle OAI et clés étrangères sans cascade | E11.1 | E11.1 | jouable (non jouée) |
| [RCT-E11-02](RCT-E11-02-tables-privees-du-publisher.md) | Tables privées du publisher : numéro public égal au numéro archivé (R6), page d'un autre document refusée, historique en ajout seul, mises à jour limitées à la fin de vie, slug réutilisable après retrait, isolation | E11.2a | E11.2a | jouable (non jouée) |
| [RCT-E11-03](RCT-E11-03-demarrer-le-publisher.md) | Démarrer le publisher : conteneur sain, connecté en `publisher_writer`, seul porteur des identifiants d'écriture publics, réseaux `private` et `public`, arrêt au démarrage si une variable manque ou si le bucket est absent, colonne `public_representation.block_id` | E11.3a | E11.3a | jouable (non jouée) |
| [RCT-E11-04](RCT-E11-04-publier-une-demande-prete.md) | Publier une demande prête : bloc exclu absent de `pub` et du bucket, lignes privées, journal `PUBLICATION_PUBLISHED`, rejeu sans doublon, slug déjà pris refusé sans rien écraser, page archivée pendant la campagne écartée (E11.7a) | E11.3b3, E11.7a | E11.3b3 | jouable (non jouée) |
| [RCT-E11-05](RCT-E11-05-reconstruire-la-zone-publique.md) | Reconstruire la zone publique : état identique, orphelin supprimé, suspendue absente, journal `PUBLIC_ZONE_REBUILT`, codes de sortie 0/1/2, verrou d'organisation | E11.3c | E11.3c | jouable (non jouée) |
| [RCT-E11-06](RCT-E11-06-consulter-le-catalogue-public.md) | Consulter le catalogue public : organisations, publications, filtres, tris, curseurs, cache et `ETag`, CORS, `404` à la fin de vie, `429` avec `Retry-After`, canari | E11.4a | E11.4a | jouable (non jouée) |
| [RCT-E11-07](RCT-E11-07-consulter-une-page-publique.md) | Consulter une page publique : liste, ordre numéro ou chronologie, page, navigation, média de bloc (`302`, `no-store`), positions, citation (4 formats), page retirée, canari | E11.4b | E11.4b | jouable (non jouée) |
| [RCT-E11-08](RCT-E11-08-rechercher-dans-le-portail-public.md) | Rechercher dans les publications publiques : plusieurs organisations, accents, titre seul insuffisant, filtres, curseur, extrait `<mark>`, `total_estimate`, débit, canari (suspendue, expirée, retirée) | E11.4c | E11.4c | jouable (non jouée) |
| [RCT-E11-09](RCT-E11-09-moissonner-en-oai-pmh.md) | Moissonner en OAI-PMH : six verbes, `GET` et `POST`, sets, Dublin Core, moissonnage sélectif, `resumptionToken`, enregistrements supprimés (retrait, suspension, expiration), erreurs du protocole, débit, validateur externe, canari | E11.5 | E11.5 | jouable (non jouée) |
| [RCT-E11-10](RCT-E11-10-consulter-l-accueil-et-une-organisation-du-portail.md) | Consulter le portail : accueil, organisation, trois tris, pagination, dates, pannes et `404`, `429`, clavier, 375 px, mode sombre, retrait visible au rechargement, conteneur sans variable privée, canari | E11.6a | E11.6a | jouable (non jouée) |
| [RCT-E11-11](RCT-E11-11-controler-une-page-future.md) | Contrôler une page future d'une publication « document entier » : campagne limitée à la page, `PublicationPageReady` si tout passe, sinon demande toujours `published`, `CHECK_FAILED` et notification `publication_needs_correction`, réglage d'organisation, `include_future_pages` et périmètre restreint, page archivée pendant la campagne écartée puis rattrapée, canari | E11.7a | E11.7a | jouable (non jouée) |
| [RCT-E11-12](RCT-E11-12-publier-une-page-future.md) | Publier une page future : ajout par le publisher sans nouvelle validation, pages en ligne inchangées, `PAGE_ADDED` et `PUBLICATION_PAGE_ADDED`, rejeu sans doublon, renvois d'erratum dans les deux sens, bloc sacré absent, page bloquée ou choix coupé sans ajout, `publisher rebuild` sans écart, canari | E11.7b | E11.7b | jouable (non jouée) |
| [RCT-E11-13](RCT-E11-13-lire-et-citer-une-page-publiee.md) | Lire et citer une page publiée : publication (deux ordres, numéros sautés), blocs et marques de confiance, « Non sourcé », erratum, image et PDF, citation et exports, téléchargement et empreinte, page retirée, `404`, clavier, 375 px, sans JavaScript, canari | E11.6b | E11.6b | jouable (non jouée) |
| [RCT-E11-14](RCT-E11-14-decider-sur-une-page-future-bloquee.md) | Décider sur une page future bloquée : `future_pages` dans la demande, levée d'un doute qui envoie la page au publisher, `failed` jamais levé, nouveau contrôle de la page, refus `run_in_progress`, `page_published`, `future_pages_off`, `404` hors document ou organisation, canari | E11.7c | E11.7c | jouable (non jouée) |
| [RCT-E11-15](RCT-E11-15-rechercher-dans-le-portail.md) | Rechercher dans le portail : champ de l'accueil, filtres (organisation, années, type, catégorie), pages ou publications, pagination, messages, extrait en texte, `429`, `noindex`, clavier, 375 px, sans JavaScript, canari | E11.6c1 | E11.6c1 | jouable (non jouée) |
| [RCT-E11-16](RCT-E11-16-surligner-la-page-trouvee.md) | Surligner la page trouvée : lien du résultat, mots dans le texte (accents, pluriels, mots ignorés), cadres sur les images, pages d'un PDF scanné, PDF avec couche texte, positions absentes, clavier, 375 px, mode sombre, sans JavaScript, canari | E11.6c2 | E11.6c2 | jouable (non jouée) |
| [RCT-E11-17](RCT-E11-17-demarrer-l-organisation-canari.md) | Démarrer l'organisation canari : `kimoko bootstrap-canary` et `make seed`, organisation, membre sans connexion possible, page archivée scellée et brouillon, relance sans changement, refus en `prod`, mot `kimokocanari` introuvable sur le portail, l'API publique et OAI-PMH, test `test_canary_leak.py` | E11.8 | E11.8 | jouable (non jouée) |
| [RCT-E12-01](RCT-E12-01-retirer-une-publication.md) | Retirer une publication : motif (10 à 1000 caractères), droits (`404` pour un tiers, `428` sans clé), `202`, copie publique supprimée (portail, recherche, bucket, OAI `deleted`), page archivée intacte, historique avec motif, journal sans motif, expiration à `expires_at` | E12.1a | E12.1a | jouable (non jouée) |
| [RCT-E12-02](RCT-E12-02-suspendre-et-reprendre-une-publication.md) | Suspendre et reprendre une publication : `org_admin` seul (`404` pour l'auteur), motif, `202`, zone publique purgée (portail `404`, recherche, bucket, OAI `deleted`), reprise à l'identique, page archivée pendant la suspension publiée après la reprise, `409` | E12.1b | E12.1b | jouable (non jouée) |
| [RCT-E12-03](RCT-E12-03-consulter-les-publications.md) | Consulter les publications : liste filtrée et paginée par droits de lecture, détail avec `ETag` et lien public (absent si suspendue), `can`, historique chronologique, motif réservé à `publication.authorize`, `404` autre organisation | E12.1c1 | E12.1c1 | jouable (non jouée) |
| [RCT-E12-04](RCT-E12-04-modifier-une-publication.md) | Modifier une publication : prolonger, raccourcir, supprimer l'échéance, `422` date passée, `428`/`412`, `409` publication retirée, droits (`404`), publication suspendue modifiée puis reprise avec les nouvelles options, portail à jour, pages futures, historique `UPDATED`, journal | E12.1c2 | E12.1c2 | jouable (non jouée) |
| [RCT-E12-05](RCT-E12-05-signaler-un-contenu.md) | Signaler un contenu public : jeton anti-robot (3 s à 30 min, usage unique), origine du portail exigée, `202` identique pour un contenu inconnu ou non public (INV-9), `422`, `429`, aucune lecture par `public_reader`, canaris | E12.2a1 | E12.2a1 | jouable (non jouée) |
| [RCT-E12-06](RCT-E12-06-relever-les-signalements.md) | Relever les signalements : tâche toutes les 5 min, ligne publique supprimée, contact scellé, historique `REPORTED`, journal `PUBLICATION_REPORTED` et notification des `org_admin` sans message ni contact, rejouable, ligne orpheline écartée, RLS, droits de `app_rw` | E12.2a2 | E12.2a2 | jouable (non jouée) |
| [RCT-E12-07](RCT-E12-07-traiter-un-signalement.md) | Traiter un signalement : file réservée à l'`org_admin` (second facteur, liste vide pour les autres), jamais le contact, curseur, résolution de 10 à 1000 caractères, traité une fois (`409 REPORT_ALREADY_HANDLED`), contact effacé (SEC-16), action `suspend` ou `withdraw` avec la résolution pour motif, transition impossible sans effet, journal sans texte | E12.2b | E12.2b | jouable (non jouée) |
| [RCT-E12-08](RCT-E12-08-retrait-apres-revocation-d-un-consentement.md) | Retrait d'une page après la révocation d'un consentement : page retirée du portail, de la recherche, du bucket et d'OAI-PMH, autres pages intactes, renvois d'erratum effacés, historique `PAGE_REMOVED`, journal `PUBLICATION_PAGE_REMOVED` (acteur système), rejeu sans effet, publication suspendue côté privé seulement, dernière page → publication retirée, page archivée intacte | E12.3 | E12.3 | jouable (non jouée) |
| [RCT-E12-09](RCT-E12-09-demander-le-retrait-d-une-page.md) | Demander le retrait d'une page archivée : droits (`404` pour un tiers ou une autre organisation), page archivée seulement, textes et `crypto_shred` contrôlés, une demande ouverte par page, deux approbateurs distincts, état `approved` sans exécution, page intacte, décision B (demandeur seul dans le rôle), annulation, journal sans textes, canari | E12.4a | E12.4a | jouable (non jouée) |
| [RCT-E12-10](RCT-E12-10-executer-le-retrait-d-une-page.md) | Exécuter le retrait d'une page : la seconde approbation exécute, page `withdrawn` avec numéro, empreinte et date conservés, `409 WITHDRAWAL_ALREADY_EXECUTED` ensuite, contenu non servi (canari), numéro jamais réutilisé, `PAGE_WITHDRAWN` et `PageWithdrawn` sans textes | E12.4b1 | E12.4b1 | jouable (non jouée) |
| [RCT-E12-11](RCT-E12-11-voir-une-publication.md) | Voir une publication à l'écran : « Sur le portail » (publiée, suspendue, reprise, retirée), auteur et autres lecteurs, motif réservé, « Introuvable » sans droit de lecture, document jamais publié, hors connexion, 375 px et clavier | E12.5a | E12.5 | jouable (non jouée) |
| [RCT-E12-12](RCT-E12-12-mention-publique-d-une-page-retiree.md) | Mention publique d'une page retirée : `200` avec la mention seule au même numéro, ni titre, ni bloc, ni fichier, ni recherche, renvois d'erratum effacés, `public_page_count` sans la mention, bloc sourcé par la seule page retirée « Non sourcé » sans écriture privée, `PAGE_REMOVED` cause `page_withdrawn`, rejeu sans effet, rebuild et reprise refont la mention, dernière page → publication retirée, canari | E12.4b2 | E12.4b2 | jouable (non jouée) |
| [RCT-E12-13](RCT-E12-13-lire-une-page-en-quarantaine.md) | Lire une page retirée en quarantaine : contenu rendu aux deux approbateurs seuls (`withdrawal.quarantine_read`), chaque lecture journalisée `PAGE_QUARANTINE_READ` sans texte, mention seule pour l'auteur et un autre archiviste, `404` hors organisation, `MFA_REQUIRED` sans second facteur, bloc sourcé par la seule page retirée « Non sourcé » dans l'espace privé, canari | E12.4b3 | E12.4b3 | jouable (non jouée) |
| [RCT-E12-14](RCT-E12-14-retirer-une-publication-a-l-ecran.md) | Retirer une publication à l'écran : bouton selon `can.withdraw` (auteur, archiviste, administrateur, suspendue ; aucun pour un simple lecteur), conséquences et motif obligatoire, abandon et focus, erreur réseau, double clic, `409` entre deux fenêtres, hors connexion, portail et recherche publique, page archivée intacte, nouvelle demande, 375 px et clavier | E12.5b | E12.5b | jouable (non jouée) |
| [RCT-E12-15](RCT-E12-15-suspendre-et-reprendre-a-l-ecran.md) | Suspendre et reprendre une publication à l'écran : boutons réservés à l'administrateur (`can.suspend`, `can.resume`), conséquences, motif obligatoire lu par l'auteur et masqué à l'archiviste, portail et recherche sans mention de la suspension, reprise, seconde suspension, retrait d'une publication suspendue, `409`, hors connexion, double clic, 375 px et clavier | E12.5c | E12.5c | jouable (non jouée) |
| [RCT-E12-17](RCT-E12-17-modifier-les-options-a-l-ecran.md) | Modifier les options d'une publication à l'écran : bouton selon `can.update`, formulaire prérempli, seul le champ changé envoyé, date passée et suppression de la date, pages archivées plus tard (absentes pour une sélection), publication suspendue, abandon et focus, `412` et rechargement entre deux fenêtres, erreur réseau et « Réessayer », hors connexion, double clic, portail, 375 px et clavier | E12.5d | E12.5d | jouable (non jouée) |
| [RCT-E12-16](RCT-E12-16-effacement-cryptographique-d-une-page.md) | Effacement cryptographique d'une page retirée : clé effacée une fois (`PAGE_CRYPTO_SHREDDED`), texte reconnu et dérivés supprimés, texte saisi des blocs vidé (`PAGE_DERIVATIVES_ERASED`), bucket `archive` intact, quarantaine fermée aux approbateurs (`content_erased`), numéro et empreinte conservés, effacement refusé hors cas prévu, retrait sans effacement garde la clé | E12.4c | E12.4c | jouable (non jouée) |
| [RCT-E13-01](RCT-E13-01-remplacer-le-registre-des-traitements.md) | Remplacer le registre des traitements : lecture avec `ETag`, `PUT` complet par différence, `428` sans `If-Match`, `412 VERSION_CONFLICT`, `422` (texte vide, catégorie absente, nom en double), `403` auteur et sans second facteur, isolation entre organisations, journal en nombres seulement | E13.5a | E13.5a | jouable (non jouée) |
| [RCT-E13-02](RCT-E13-02-controler-l-integrite-des-copies.md) | Contrôler l'intégrité des copies : tâche `storage.fixity_sweep` à 03:00, lot du jour `ceil(N/30)` des pages les moins récemment vérifiées, `kimoko storage fixity-sweep` (`--page`, `--all`, `--copy`), objet altéré détecté, journal `FIXITY_FAILED`, notification des `org_admin` et `archivist`, ligne `error` `fixity_alert`, pages retirées sautées, interrupteur `FIXITY_SWEEP_ENABLED`, canari ; réplique avec E13.3 | E13.2a | E13.2a | jouable (non jouée) |
| [RCT-E13-03](RCT-E13-03-lire-les-rapports-d-integrite.md) | Lire les rapports d'intégrité : `GET /admin/fixity-reports`, archiviste et administrateur, `403` auteur, filtres `outcome` et `from`, curseur lié aux filtres, couverture à 30 jours par copie, isolation entre organisations, aucun contenu | E13.2b | E13.2b | jouable (non jouée) |
| [RCT-E13-04](RCT-E13-04-superviser-la-plateforme-sans-contenu.md) | Superviser la plateforme sans contenu : `GET /platform/anomalies` (superviseur seul) et `/platform/metrics` (deux rôles de plateforme), nombres par organisation, canari marqué `is_canary`, `403` org_admin et exploitant, `MFA_REQUIRED`, `422` avec `X-Organization-Id` ou `since` hors fenêtre, aucun canari ni identifiant de contenu dans les réponses et les journaux, refus hors portée de plateforme | E13.5b | E13.5b | jouable (non jouée) |
| [RCT-E13-05](RCT-E13-05-moderer-une-publication-depuis-la-plateforme.md) | Modérer une publication depuis la plateforme : `GET /platform/publications?org=&slug=`, suspension et reprise par `platform_operator` (`202`, sans `document_id` ni titre), portail vidé puis refait, journal de l'organisation avec `via: platform` et sans motif, `409` à la répétition, `403` superviseur et administrateur, `MFA_REQUIRED`, `422` avec `X-Organization-Id`, `404` sur la route de l'organisation et après un retrait, refus hors portée de plateforme | E13.5c | E13.5c | jouable (non jouée) |
| [RCT-E13-06](RCT-E13-06-exporter-un-document.md) | Exporter un document et suivre la fin de vie de l'export : demande, lien signé de 60 s, vérification hors plateforme par `verify_export.py`, `404` hors demandeur, `expired` après `export.ttl_days`, `revoked` après le retrait d'une page (avec ou sans effacement), paquet supprimé de `working`, demande sans suite abandonnée (`EXPORT_TIMED_OUT`), journal sans contenu | E13.4b2 | E13.4b2 | jouable (non jouée) |
| [RCT-E13-08](RCT-E13-08-lire-le-journal-de-l-organisation.md) | Lire le journal de l'organisation : `GET /audit`, administrateur avec second facteur, `403` auteur et archiviste, filtres (objet, opération, acteur, période), curseur lié aux filtres, `404` pour une autre organisation, aucun contenu ni donnée personnelle | E13.1a | E13.1a | jouable (non jouée) |
| [RCT-E14-01](RCT-E14-01-garder-l-ecran-pendant-une-coupure.md) | Garder l'écran et la saisie pendant une coupure (réseau, service de connexion, veille) ; session expirée seulement sur refus ; déconnexion, changement d'organisation, jetons jamais stockés, 375 px et clavier | E14.1 (correctif) | E14.1 | jouable (non jouée) |
| [RCT-E14-02](RCT-E14-02-installer-l-application.md) | Installer l'application et la mettre à jour : service worker, application seule en cache, installation, bandeau de nouvelle version, autre onglet, hors connexion, écran introuvable, 375 px et clavier ; gestes téléphone à jouer plus tard | E14.1 (E14.1a) | E14.1 | jouable (non jouée) |
| [RCT-E14-03](RCT-E14-03-ouvrir-l-application-sans-reseau.md) | Ouvrir l'application sans réseau : écran « Pas de réseau » sans aucun document, retour à l'écran demandé, service de connexion arrêté, déconnexion bloquée hors ligne, application installée, jetons jamais stockés, 375 px et clavier | E14.1 (E14.1b) | E14.1 | jouable (non jouée) |
| [RCT-E14-04](RCT-E14-04-deconnexion-avec-collectes.md) | Se déconnecter d'un appareil qui garde des collectes non envoyées : effacement des données locales, service de connexion arrêté, hors ligne ; avertissement, retour et collectes d'une autre personne à jouer avec E14.2b | E14.2 (E14.2a) | E14.2 | jouable en partie (non jouée) |

## Écrire une fiche

Toute tâche qui livre un comportement observable (écran, endpoint, commande, règle visible)
ajoute ou met à jour sa fiche dans la même PR (`CLAUDE.md` §13). Nom de fichier :
`RCT-E<epic>-<NN>-<objet>.md`. Modèle :

```markdown
# RCT-E<n>-<NN> — <Titre du scénario>

| | |
|---|---|
| Tâche | E<n>.<m> |
| Version minimale | <commit, branche ou étiquette> |
| Durée | ~<n> min |
| Règles vérifiées | INV-x, Rxx, SEC-xx, parcours Px |

## Objectif
Ce que la fiche démontre, en une ou deux phrases.

## Prérequis
- État de la stack, commandes à lancer avant, comptes nécessaires.

## Données
Comptes, fichiers ou valeurs utilisés (fictifs).

## Étapes
| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 1 | … | … | | |

## Remise en état
Comment revenir à l'état initial pour rejouer la fiche.

## Historique
| Date | Version | Testeur | Résultat | Remarques |
|---|---|---|---|---|
```
