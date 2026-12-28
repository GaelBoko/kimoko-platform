# Runbooks d'exploitation de Kimoko

> Procédures d'exploitation, en français. Liste de référence : `docs/DEPLOYMENT.md` §20. Chaque runbook est rédigé **pendant l'epic qui crée la fonctionnalité concernée**, quand la procédure peut être testée, et mis à jour dans la même PR que le changement qui la modifie (skill `/preparer-release`).

## Format d'un runbook

```markdown
# Titre de la situation

- Dernière vérification : JJ/MM/AAAA (exercice ou incident réel)
- Rôles concernés : platform_operator, org_admin…

## Symptômes
## Impact
## Diagnostic
## Actions
## Vérification
## Communication
```

Règles : aucun secret, aucun mot de passe, aucun contenu documentaire, aucune donnée personnelle dans un runbook (`CLAUDE.md` §10, §14). Les commandes citées passent par `make` ou `kimoko` quand une commande existe.

## Index

| Runbook | Situation | Statut |
|---|---|---|
| `restauration-complete.md` | Reprise après sinistre sur machine vierge | à rédiger |
| `restauration-pitr.md` | Retour à un instant précis de la base | à rédiger |
| `incident-integrite.md` | Rupture de chaîne d'audit ou échec de fixité | à rédiger |
| `fuite-publique.md` | Canari détecté ou signalement de fuite : suspension, `publisher rebuild`, analyse | à rédiger |
| `descellement-openbao.md` | Redémarrage de l'hôte, perte d'un porteur | à rédiger |
| `rotation-cles.md` | Rotation annuelle des KEK | à rédiger |
| `rotation-secrets.md` | Mots de passe, clés MinIO, HMAC | à rédiger |
| `effacement-cryptographique.md` | Exécution technique d'un retrait H-02 avec destruction de clé | rédigé (28/12/2026, jamais exercé) |
| `compte-compromis.md` | Désactivation, révocation des sessions, revue du journal | à rédiger |
| `appareil-perdu.md` | Révocation des sessions d'un membre de terrain | à rédiger |
| `ajout-idp.md` | Fédération d'un établissement | à rédiger |
| `ajout-organisation.md` | Création d'une organisation et de son premier administrateur | à rédiger |
| `mise-a-jour.md` | Procédure de `DEPLOYMENT.md` §15.2 | à rédiger |
| `saturation-ingest.md` | File OCR / conversion saturée | à rédiger |
| `outbox-bloquee.md` | Événements non distribués ou en échec | à rédiger |
| `registre-installation.md` | Registre des opérations d'installation de l'instance | à rédiger |

Quand un runbook est rédigé, son statut passe à « rédigé » avec la date du dernier exercice.
