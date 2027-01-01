# Décisions d'architecture (ADR) de Kimoko

> Un ADR garde la trace d'une décision difficile à défaire, pour qu'elle ne soit pas remise en cause à chaque session. Règles de rédaction : `CLAUDE.md` §12.5. Skill associée : `/rediger-adr`.

## Règles

- Un fichier par décision : `NNNN-titre-court.md`, numérotation continue, jamais réutilisée.
- Statuts : **proposé** → **accepté** (par une personne, jamais par Claude Code) ; un ADR accepté n'est plus modifié : s'il change, un nouvel ADR le **remplace** et l'ancien passe au statut « remplacé par NNNN ».
- Un ADR rédigé par Claude Code reste **proposé** tant qu'une personne ne l'a pas accepté.
- Un ADR accepté peut remplacer une hypothèse H-xx ; il prime alors sur elle (`CLAUDE.md` §2.2).
- Toute création ou changement de statut met à jour l'index ci-dessous dans la même PR.

## Index

| N° | Titre | Statut | Epic | Fichier |
|---|---|---|---|---|
| 0001 | Hypothèses initiales H-01 à H-24 | accepté | E0.5 | [0001-hypotheses-initiales.md](0001-hypotheses-initiales.md) |
| 0002 | Stack technique : Python 3.12 (FastAPI) et TypeScript (React) | accepté | E0.5 | [0002-stack.md](0002-stack.md) |
| 0003 | Séparation physique des zones privée et publique, publisher seule passerelle | accepté | E0.5 | [0003-separation-privee-publique.md](0003-separation-privee-publique.md) |
| 0004 | Monolithe modulaire, façades `api.py`, contrats d'import | accepté | E0 | [0004-monolithe-modulaire.md](0004-monolithe-modulaire.md) |
| 0005 | Outbox transactionnelle + Procrastinate, handlers idempotents | accepté | E2.8 | [0005-outbox-et-procrastinate.md](0005-outbox-et-procrastinate.md) |
| 0006 | Adressage par contenu, enveloppe par page, effacement cryptographique, orphelins | accepté (point 4 remplacé par 0028) | E3.7 | [0006-adressage-par-contenu-enveloppe-par-page-orphelins.md](0006-adressage-par-contenu-enveloppe-par-page-orphelins.md) |
| 0007 | Signalements publics en ajout seul | à rédiger | E12.2 | — |
| 0008 | Observabilité et filtrage des journaux | accepté | E0.3 | [0008-observabilite-et-filtrage-des-journaux.md](0008-observabilite-et-filtrage-des-journaux.md) |
| 0009 | Nom du produit : Kimoko | accepté | E0.5 | [0009-nom-du-produit-kimoko.md](0009-nom-du-produit-kimoko.md) |
| 0010 | Stack Compose de développement : MinIO depuis les sources, `svc-orphan-sweeper` en E3, scripts PostgreSQL, réseaux `ingress`/`edge` | accepté | E0.2 | [0010-stack-compose-de-developpement.md](0010-stack-compose-de-developpement.md) |
| 0011 | Socle `core` : `MigrateSettings`, variables par file, catalogues i18n par clés, rotation HMAC, URI de problème relative | accepté | E0.3 | [0011-socle-core-choix-e0-3.md](0011-socle-core-choix-e0-3.md) |
| 0012 | CI d'E0 : périmètre livré, étapes reportées (Trivy, Schemathesis, axe-core, e2e), `images.yml`, `Dockerfile.ingest` autonome | accepté | E0.4 | [0012-ci-e0-perimetre-et-ecarts.md](0012-ci-e0-perimetre-et-ecarts.md) |
| 0013 | Périmètre personnel : lire ses propres adhésions sans organisation active (H-25) | accepté | E1.2 | [0013-perimetre-personnel-adhesions.md](0013-perimetre-personnel-adhesions.md) |
| 0014 | Validation des jetons d'accès (PyJWT, adresse interne des clés) et attestation du second facteur (H-26) | accepté | E1.2 | [0014-validation-jetons-et-second-facteur.md](0014-validation-jetons-et-second-facteur.md) |
| 0015 | Flux de connexion Keycloak avec second facteur conditionnel, groupe `mfa-required` (H-27) | accepté | E1.2 | [0015-flux-mfa-keycloak.md](0015-flux-mfa-keycloak.md) |
| 0016 | Invitations : table `invitation` et acceptation explicite (H-28) | accepté | E1.5e | [0016-invitations-acceptation-explicite.md](0016-invitations-acceptation-explicite.md) |
| 0017 | Organisation par défaut d'un membre, calculée (H-29) | accepté | E1.5b | [0017-organisation-par-defaut.md](0017-organisation-par-defaut.md) |
| 0018 | Le groupe `mfa-required` n'est pas retiré automatiquement (H-30) | accepté | E1.5d | [0018-groupe-mfa-required-non-retire.md](0018-groupe-mfa-required-non-retire.md) |
| 0019 | Boîte de réception de développement (Mailpit, service `smtp-relay`) | accepté | E1.5e | [0019-boite-de-reception-de-developpement.md](0019-boite-de-reception-de-developpement.md) |
| 0020 | Copie des notifications par e-mail, choisie par type et par organisation (H-31) | accepté | E2.6b | [0020-notifications-par-e-mail-par-type.md](0020-notifications-par-e-mail-par-type.md) |
| 0021 | Clé de données d'organisation et suivi des téléversements (H-32) | accepté | E3.3 | [0021-cle-d-organisation-et-televersement.md](0021-cle-d-organisation-et-televersement.md) |
| 0022 | Liens de téléchargement signés, déchiffrés par l'API | accepté | E3.5 | [0022-liens-de-telechargement-signes-et-dechiffres.md](0022-liens-de-telechargement-signes-et-dechiffres.md) |
| 0023 | Brouillons des fonds institutionnels : chacun voit les siens (H-33) | accepté | E4.3 | [0023-brouillons-des-fonds-institutionnels.md](0023-brouillons-des-fonds-institutionnels.md) |
| 0024 | Visibilité des sources : les siennes et celles d'un bloc lisible (H-34) | accepté | E4.5a | [0024-visibilite-des-sources.md](0024-visibilite-des-sources.md) |
| 0025 | Contenu modifié ou source retirée : validation remise à « proposé » ; statut d'un contenu examiné réservé à l'archiviste (H-35) | accepté | E4.5b | [0025-examen-et-modification-d-un-contenu.md](0025-examen-et-modification-d-un-contenu.md) |
| 0026 | Les consentements d'un brouillon sont supprimés avec lui | accepté | E4.5c | [0026-consentements-d-un-brouillon.md](0026-consentements-d-un-brouillon.md) |
| 0027 | Un contributeur invité est un membre actif ; personne ne s'invite soi-même (H-36) | accepté | E4.6 | [0027-contributeurs-invites.md](0027-contributeurs-invites.md) |
| 0028 | Verrou par défaut de l'archive et purge des orphelins (remplace le point 4 de 0006) | accepté | E5 | [0028-verrou-par-defaut-de-l-archive-et-purge-des-orphelins.md](0028-verrou-par-defaut-de-l-archive-et-purge-des-orphelins.md) |
| 0029 | Représentation archivable PDF/A-3b, WeasyPrint et veraPDF dans l'image principale | accepté | E5.2 | [0029-representation-archivable-pdfa-et-outils.md](0029-representation-archivable-pdfa-et-outils.md) |
| 0030 | Un « fait documenté » d'origine IA ne perd jamais sa dernière page archivée | accepté | E5.5 | [0030-retrait-d-une-source-d-un-fait-documente.md](0030-retrait-d-une-source-d-un-fait-documente.md) |
| 0031 | Archivage synchrone : taille limitée, reprise après échec, précisions | accepté | E5.4 | [0031-archivage-synchrone-limites-et-reprise.md](0031-archivage-synchrone-limites-et-reprise.md) |
| 0032 | Contrôles avant archivage : consentements, fichiers, contenu (H-37) | proposé | E5.1 | [0032-controles-avant-archivage-droits-et-fichiers.md](0032-controles-avant-archivage-droits-et-fichiers.md) |
| 0033 | Aperçu d'archivage : jeton, lien, plafond de taille, orphelins | proposé | E5.3 | [0033-apercu-d-archivage-jeton-lien-et-plafond.md](0033-apercu-d-archivage-jeton-lien-et-plafond.md) |
| 0034 | Plafond de taille d'une page à archiver : 50 Mio (mesuré) | proposé | E5.3 | [0034-plafond-de-taille-d-une-page.md](0034-plafond-de-taille-d-une-page.md) |
| 0035 | Noyau du scellement : manifeste complété, clé de page, copies d'archive | proposé | E5.4b | [0035-noyau-du-scellement-manifeste-et-cle-de-page.md](0035-noyau-du-scellement-manifeste-et-cle-de-page.md) |
| 0036 | Archivage groupé : reprise, ordre et paramètre | proposé | E5.6 | [0036-archivage-groupe-reprise-ordre-parametre.md](0036-archivage-groupe-reprise-ordre-parametre.md) |
| 0037 | Garde-fous de la purge des orphelins : désactivée par défaut, limite par passage | proposé | E5.7a | [0037-garde-fous-de-la-purge-des-orphelins.md](0037-garde-fous-de-la-purge-des-orphelins.md) |
| 0038 | Purge des fichiers inutilisés de `working` : délais, `purged_at`, désactivation par défaut | proposé | E5.7b | [0038-purge-de-working.md](0038-purge-de-working.md) |
| 0039 | Vérification du sceau d'une page : lecture du résultat, écarts de texte, demandes en rafale | proposé | E5.8 | [0039-verification-du-sceau-d-une-page.md](0039-verification-du-sceau-d-une-page.md) |
| 0040 | Texte des PDF d'une page archivée et lecture de l'archive : pypdf en processus séparé, plafond du texte, objets altérés jamais indexés | proposé | E6.1b | [0040-texte-des-pdf-et-lecture-de-l-archive.md](0040-texte-des-pdf-et-lecture-de-l-archive.md) |
| 0041 | OCR Tesseract des images et des PDF scannés : Tesseract par apt, positions chiffrées avec la clé d'organisation, rendu pypdfium2, plafonds | proposé | E6.1c | [0041-ocr-tesseract-des-images-et-des-pdf-scannes.md](0041-ocr-tesseract-des-images-et-des-pdf-scannes.md) |
| 0042 | Transcription des enregistrements : faster-whisper `small` int8 en processus séparé, ffmpeg, une heure au plus, modèle embarqué | proposé | E6.1d | [0042-transcription-faster-whisper.md](0042-transcription-faster-whisper.md) |
| 0043 | Dérivés d'une page : miniatures et versions légères en WebP, table `block_derivative`, aucune métadonnée de l'original | proposé ; point 6 partiellement remplacé par 0091 | E6.3a | [0043-derives-miniatures-et-versions-legeres.md](0043-derives-miniatures-et-versions-legeres.md) |
| 0044 | Copie légère audio : Opus 48 kbps par ffmpeg, même table `block_derivative`, jamais plus lourde que l'original | proposé | E6.3b | [0044-copie-legere-audio-opus.md](0044-copie-legere-audio-opus.md) |
| 0045 | Relancer la reconnaissance du texte sur demande : commande `kimoko ingestion rerun`, événement `PageRecognitionRequested`, le plus récent gagne | proposé | E6.4 | [0045-relancer-la-reconnaissance-du-texte.md](0045-relancer-la-reconnaissance-du-texte.md) |
| 0046 | Lire le texte reconnu et les dérivés : `GET /pages/{id}/text`, liens à la demande, page retirée en 404 | proposé | E6.5 | [0046-lire-le-texte-reconnu-et-les-derives.md](0046-lire-le-texte-reconnu-et-les-derives.md) |
| 0047 | Import : l'état `accepting` (acceptation asynchrone) et un seul import actif par document (R13) | proposé | E7.1 | [0047-import-etats-et-un-import-actif-par-document.md](0047-import-etats-et-un-import-actif-par-document.md) |
| 0048 | Conversion des imports : LibreOffice seul dans `worker-ingest`, pages en `working`, échanges par événements, limites par défaut (H-38) | proposé | E7.2a, E7.2b |
| 0049 | Import : garde contre les macros avant LibreOffice, évènements de conversion, représentation de l'import | proposé | E7.2c | [0049-import-garde-macros-et-evenements-de-conversion.md](0049-import-garde-macros-et-evenements-de-conversion.md) | [0048-conversion-des-imports-libreoffice-seul.md](0048-conversion-des-imports-libreoffice-seul.md) |
| 0050 | Revue d'un import et rejet : créateur seul, `sacred` refusé, ETag sans migration, revue remise à zéro par une modification (H-39) | proposé | E7.3b | [0050-revue-d-un-import-et-rejet.md](0050-revue-d-un-import-et-rejet.md) | [0049-import-garde-macros-et-evenements-de-conversion.md](0049-import-garde-macros-et-evenements-de-conversion.md) |
| 0051 | Acceptation d'un import : une page par aperçu, droits du créateur relus, bloc `pdf`/`image`, consentement refusé à l'acceptation, import en échec final | proposé | E7.3c | [0051-acceptation-d-un-import.md](0051-acceptation-d-un-import.md) |
| 0052 | Sceller un document : ordre des contrôles, import en cours refusé, page retirée comptée, verrou `FOR SHARE` à l'insertion d'une page | proposé | E8.1 | [0052-sceller-un-document.md](0052-sceller-un-document.md) |
| 0053 | Lien « suite » entre documents : refus de cycle en 422 (service et trigger), verrou consultatif par organisation, `continues` et `followed_by` au détail | proposé | E8.4 | [0053-lien-suite-entre-documents.md](0053-lien-suite-entre-documents.md) |
| 0054 | Recherche privée : une requête unique, droits en sous-requêtes de `documents`, classement et estimation dans les droits | proposé | E9.1 | [0054-recherche-privee-requete-unique.md](0054-recherche-privee-requete-unique.md) |
| 0055 | `search` dépend de la façade `identity` (contexte d'accès de l'API) | proposé | E9.2 | [0055-search-depend-de-identity.md](0055-search-depend-de-identity.md) |
| 0056 | Jeu d'évaluation de la recherche : corpus fictif, 50 requêtes, score en top 5 | proposé | E9.4 | [0056-jeu-d-evaluation-de-la-recherche.md](0056-jeu-d-evaluation-de-la-recherche.md) |
| 0057 | Règles de contrôle globales : lignes sans organisation lisibles par toutes les organisations | proposé | E10.1 | [0057-regles-de-controle-globales-lisibles-par-toutes-les-organisations.md](0057-regles-de-controle-globales-lisibles-par-toutes-les-organisations.md) |
| 0058 | Périmètre d'une demande de publication : résolution, gel et demandeur | proposé | E10.2a | [0058-perimetre-d-une-demande-de-publication.md](0058-perimetre-d-une-demande-de-publication.md) |
| 0059 | `publication` dépend de la façade `identity` | proposé | E10.2b | [0059-publication-depend-de-la-facade-identity.md](0059-publication-depend-de-la-facade-identity.md) |
| 0060 | Règle de contrôle absente : `skipped` ; rejet définitif seulement sur `failed` | proposé | E10.3a | [0060-regles-de-controle-absentes-et-rejet.md](0060-regles-de-controle-absentes-et-rejet.md) |
| 0061 | Qui autorise une publication, et qui lit la demande | proposé | E10.3b | [0061-droit-d-autoriser-une-publication.md](0061-droit-d-autoriser-une-publication.md) |
| 0062 | Règles de contrôle exécutées sur le contenu archivé, avant la copie publique | proposé | E10.3c | [0062-regles-de-controle-sur-les-fichiers-archives.md](0062-regles-de-controle-sur-les-fichiers-archives.md) |
| 0063 | Contrôles sur les fichiers déchiffrés : empreintes, formats, métadonnées cachées | proposé | E10.3c2 | [0063-controles-sur-les-fichiers-dechiffres.md](0063-controles-sur-les-fichiers-dechiffres.md) |
| 0064 | Levée humaine d'un contrôle incertain | proposé | E10.4a | [0064-levee-humaine-d-un-controle-incertain.md](0064-levee-humaine-d-un-controle-incertain.md) |
| 0065 | Paramétrage des règles de contrôle par l'organisation | proposé | E10.4b | [0065-parametrage-des-regles-par-l-organisation.md](0065-parametrage-des-regles-par-l-organisation.md) |
| 0066 | Tables de la base publique | proposé | E11.1 | [0066-tables-de-la-base-publique.md](0066-tables-de-la-base-publique.md) |
| 0067 | Tables privées du publisher | proposé | E11.2a | [0067-tables-privees-du-publisher.md](0067-tables-privees-du-publisher.md) |
| 0068 | Contenu de la copie publique d'une page | proposé | E11.2b | [0068-contenu-de-la-copie-publique.md](0068-contenu-de-la-copie-publique.md) |
| 0069 | Fichiers de la copie publique | proposé | E11.2c1 | [0069-fichiers-de-la-copie-publique.md](0069-fichiers-de-la-copie-publique.md) |
| 0070 | Copie partielle et fichiers texte de la copie publique | proposé | E11.2c2 | [0070-copie-partielle-et-fichiers-texte.md](0070-copie-partielle-et-fichiers-texte.md) |
| 0071 | Zone publique du publisher : clés, écritures, purge du cache et démarrage | proposé | E11.3a | [0071-zone-publique-du-publisher.md](0071-zone-publique-du-publisher.md) |
| 0072 | Publication d'une demande prête : événement, raccordements, rejeu et transaction | proposé | E11.3b | [0072-publication-d-une-demande-prete.md](0072-publication-d-une-demande-prete.md) |
| 0073 | Reconstruction de la zone publique (`publisher rebuild`) | proposé | E11.3c | [0073-reconstruction-de-la-zone-publique.md](0073-reconstruction-de-la-zone-publique.md) |
| 0074 | Limitation de débit en mémoire et adresse du client | proposé | E11.4a | [0074-limitation-de-debit-en-memoire.md](0074-limitation-de-debit-en-memoire.md) |
| 0075 | Pages publiques : médias de bloc, redirections et positions | proposé | E11.4b | [0075-pages-publiques-medias-et-redirections.md](0075-pages-publiques-medias-et-redirections.md) |
| 0076 | Recherche publique : correspondance par le texte, estimation plafonnée, pas de surlignage | proposé | E11.4c | [0076-recherche-publique.md](0076-recherche-publique.md) |
| 0077 | OAI-PMH : statut lu avec la publication, Dublin Core sans donnée personnelle | proposé | E11.5 | [0077-oai-pmh.md](0077-oai-pmh.md) |
| 0078 | Portail sans cache et adresse du visiteur transmise à l'API publique | proposé | E11.6a | [0078-portail-sans-cache-et-adresse-du-visiteur.md](0078-portail-sans-cache-et-adresse-du-visiteur.md) |
| 0079 | Pages futures : campagne limitée à la page, demande laissée `published` | proposé | E11.7a | [0079-pages-futures-campagne-par-page.md](0079-pages-futures-campagne-par-page.md) |
| 0080 | Le publisher ajoute une page future à la publication en ligne | proposé | E11.7b | [0080-publisher-ajout-d-une-page-future.md](0080-publisher-ajout-d-une-page-future.md) |
| 0081 | Décision humaine sur une page future bloquée | proposé | E11.7c | [0081-decision-humaine-sur-une-page-future-bloquee.md](0081-decision-humaine-sur-une-page-future-bloquee.md) |
| 0082 | Organisation canari hors production et test anti-fuite en CI | proposé | E11.8 | [0082-organisation-canari-hors-production.md](0082-organisation-canari-hors-production.md) |
| 0083 | Retrait et expiration d'une publication | accepté | E12.1a | [0083-retrait-et-expiration-d-une-publication.md](0083-retrait-et-expiration-d-une-publication.md) |
| 0084 | Suspension et reprise d'une publication | accepté | E12.1b | [0084-suspension-et-reprise-d-une-publication.md](0084-suspension-et-reprise-d-une-publication.md) |
| 0085 | Lecture et modification d'une publication | proposé | E12.1c | [0085-lecture-et-modification-d-une-publication.md](0085-lecture-et-modification-d-une-publication.md) |
| 0086 | Signalement d'un contenu public : réception, relève et traitement | accepté | E12.2a1, E12.2a2, E12.2b | [0086-signalement-public.md](0086-signalement-public.md) |
| 0087 | Retrait d'une page après la révocation d'un consentement | accepté | E12.3 | [0087-retrait-d-une-page-apres-revocation-d-un-consentement.md](0087-retrait-d-une-page-apres-revocation-d-un-consentement.md) |
| 0088 | Demande de retrait d'une page archivée et double validation | accepté | E12.4a | [0088-demande-de-retrait-d-une-page-et-double-validation.md](0088-demande-de-retrait-d-une-page-et-double-validation.md) |
| 0089 | Exécution du retrait d'une page archivée | accepté | E12.4b | [0089-execution-du-retrait-d-une-page.md](0089-execution-du-retrait-d-une-page.md) |
| 0090 | Mention publique d'une page retirée et sources retirées | accepté | E12.4b2, E12.4b3 | [0090-mention-publique-d-une-page-retiree.md](0090-mention-publique-d-une-page-retiree.md) |
| 0091 | Effacement cryptographique d'une page retirée : clé de page, texte reconnu et dérivés supprimés, quarantaine fermée | accepté | E12.4c | [0091-effacement-cryptographique-d-une-page-retiree.md](0091-effacement-cryptographique-d-une-page-retiree.md) |
| 0092 | Contrôle d'intégrité quotidien de chaque copie et alerte | accepté | E13.2a | [0092-controle-d-integrite-de-chaque-copie.md](0092-controle-d-integrite-de-chaque-copie.md) |
| 0093 | Export autonome d'un document : paquet BagIt, pierres tombales, `verify_export.py`, lien signé (écart à API-06) | proposé | E13.4a, E13.4b | [0093-export-autonome-d-un-document.md](0093-export-autonome-d-un-document.md) |
| 0094 | Supervision de plateforme sans contenu : deux fonctions `SECURITY DEFINER` | proposé | E13.5b | [0094-supervision-de-plateforme-sans-contenu.md](0094-supervision-de-plateforme-sans-contenu.md) |
| 0095 | Modération par l'exploitant : localisation `SECURITY DEFINER`, écriture en portée de l'organisation | proposé | E13.5c | [0095-moderation-par-l-exploitant.md](0095-moderation-par-l-exploitant.md) |
| 0096 | Registre des traitements : remplacement complet par différence | accepté | E13.5a | [0096-registre-des-traitements.md](0096-registre-des-traitements.md) |
| 0097 | Collectes sans réseau : l'appareil retient la dernière personne connectée | proposé | E14.2a | [0097-collectes-sans-reseau-personne-memorisee.md](0097-collectes-sans-reseau-personne-memorisee.md) |
| 0099 | Lecture du journal de l'organisation par l'administrateur et l'archiviste | proposé | E13.1a | [0099-lecture-du-journal-de-l-organisation.md](0099-lecture-du-journal-de-l-organisation.md) |

Les ADR 0005 à 0008 sont prévus par `docs/ARCHITECTURE.md` §21 et rédigés au moment de l'epic indiqué. Les ADR suivants (0010 et au-delà) sont créés au fil de l'implémentation.

## Modèle

```markdown
# NNNN — Titre

- Statut : proposé | accepté | remplacé par NNNN
- Date : JJ/MM/AAAA
- Tâche : E5.4
- Règles concernées : INV-x, H-xx, Rxx

## Contexte
## Décision
## Options écartées
## Conséquences (code, données, migration, réversibilité)
```
