# 0065 — Paramétrage des règles de contrôle par l'organisation

- Statut : proposé
- Date : 23/12/2026
- Tâche : E10.4b
- Règles concernées : API-12, INV-11, DB-16, DB-27 ; ADR 0060, 0064

## Contexte

Les 14 règles de contrôle sont globales (`organization_id IS NULL`, version 1). L'API-12 dit qu'une organisation peut les **paramétrer**, jamais les **affaiblir** : un paramètre ne doit pas contourner un invariant (INV-11). `publication_policy` a déjà `organization_id`, `parameters`, `is_active`, un index unique par organisation et les politiques RLS ; `app_rw` n'a que `SELECT` et `INSERT` (une règle ne se met pas à jour, elle prend une nouvelle version). Il manquait le cas d'usage, la lecture des règles effectives par les campagnes, et une garde en base.

## Décision

1. **Une version par `PUT`.** `PUT /admin/publication-policies/{code}` (`{ parameters, is_active? }`) insère la version suivante de la règle de l'organisation (1 la première fois), avec sa propre numérotation. Les anciennes versions restent. `parameters` remplace les précédents. `GET /admin/publication-policies` rend chaque règle globale fusionnée avec la dernière version de l'organisation (`source` : `global` ou `organization`).
2. **Fusion à la lecture** (`domain/policy_settings.effective`) : gravité la plus forte des deux ; rejet définitif si l'une des deux le demande ; active si la règle globale l'est **et** (si elle est bloquante, quoi que dise l'organisation, sinon si l'organisation l'est) ; paramètres de l'organisation. Une règle globale durcie après coup l'emporte donc, même sur une ligne d'organisation plus ancienne. `read_active_policies(session, organization_id)` applique cette fusion : les campagnes, `GET` et la levée (ADR 0064) lisent les règles effectives.
3. **Garde à l'écriture** : trigger `trg_publication_policy_guard` (lignes d'organisation, `INSERT` et `UPDATE`, tout rôle). Il compare à la dernière version globale du même code et refuse (`P0001`) : `policy_unknown_rule`, `policy_family_changed`, `policy_severity_weakened`, `policy_rejection_weakened`, `policy_blocking_disabled` (règle bloquante active désactivée), `policy_inactive_enabled` (règle globale inactive activée). Les deux derniers sont traduits en `409 POLICY_NOT_WEAKENABLE` ; les autres sont des défauts de code.
4. **Entrée de l'API volontairement étroite.** Pas de `severity` en entrée : l'organisation ne durcit pas une gravité par l'API (le trigger et la fusion le permettraient, par SQL). Seuls paramètres acceptés : `privacy.pii.high_confidence` et `quality.legibility.min_quality_score`, nombres de 0 à 1 ; tout autre code ou clé donne `422` (`UNKNOWN_PARAMETER`, `OUT_OF_RANGE`).
5. **Désactivation** : seulement pour une règle non bloquante (`privacy.signatures`, `quality.legibility`, `sources.unsourced`). Une règle globale inactive (`consent.living_person_sheet`, phase 2, DB-27) ne s'active pas.
6. **Droits et emplacement.** Permission `policy.manage` (administrateur, second facteur), sans ressource. Les routes sont dans le module `publication` (URL `/admin/…`), qui est le seul à connaître la table ; `admin` est au-dessus et n'a pas à la connaître. Pas de `If-Match` : chaque `PUT` ajoute une version, rien n'est écrasé. `Idempotency-Key` acceptée.
7. **Concurrence.** Deux versions écrites en même temps heurtent `uq_publication_policy_org` : traduit en `412 VERSION_CONFLICT` (`_DB_CONSTRAINT_CODES`). Pas de verrou consultatif.
8. **Journal** : `POLICY_UPDATED`, `object_type = publication_policy`, détails : `code`, `version`, `scope = organization`, `is_active`, **noms** des paramètres ; jamais leurs valeurs (DB-17).

## Limite connue

Le résultat d'une campagne référence la ligne qui s'applique (donc la version d'organisation, s'il y en a une), et la vue `v_publication_run_ready` lit `rejects_definitively` de cette ligne. Si une règle globale durcit son rejet **après** une version d'organisation, la fusion applicative l'emporte (le moteur rejette), mais la vue lit encore la ligne d'organisation. À traiter lorsque le service de plateforme publiera une nouvelle version globale : il crée aussi une nouvelle version pour les organisations qui ont paramétré la règle. Sans effet tant qu'aucune règle globale n'est durcie (E10 ne le fait pas).

## Options écartées

- Laisser une organisation désactiver une règle : viole l'API-12 et INV-11.
- `severity` libre en entrée : l'organisation pourrait croire affaiblir ; le trigger refuserait, mais l'API n'a pas à l'offrir.
- Paramètres libres (JSON quelconque) : une clé inconnue serait ignorée sans bruit ; on refuse ce que la règle ne lit pas.
- Verrou consultatif par organisation et code : l'index unique suffit.

## Conséquences (code, données, migration, réversibilité)

Migration `e10_4_private_policy_guard` (fonction et trigger, réversible), `domain/policy_settings.py`, `repositories/policies.py` (qui remplace `read_active_policies` de `checks.py`), `PolicyService`, deux routes, code d'erreur `POLICY_NOT_WEAKENABLE` (409). Aucune donnée existante n'est modifiée : les campagnes passées gardent leurs résultats. Réversible : supprimer le trigger ne change aucune ligne.
