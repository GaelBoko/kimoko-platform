# 0008 — Observabilité et filtrage des journaux

- Statut : accepté (par Gael le 01/12/2026)
- Date : 01/12/2026
- Tâche : E0.3
- Règles concernées : ARCH-03, SEC-06, DEP-10, §10.5 de `CLAUDE.md`

## Contexte

Les journaux techniques ne doivent contenir ni contenu documentaire ni donnée personnelle
(`SECURITY_MODEL.md` §11, `DEPLOYMENT.md` §18). Une seule ligne fautive suffit à faire sortir
un extrait privé vers Loki, où il est conservé 30 jours et lu par l'exploitant technique, qui n'a
aucun droit sur les contenus. Le pack prévoit un filtre dans `core.observability` qui « supprime
les champs interdits et refuse en test tout événement qui en contiendrait ». En revanche, il ne
dit ni comment repérer un champ interdit, ni quoi faire des journaux émis par les bibliothèques
(uvicorn, httpx, SQLAlchemy), ni quoi faire des traces d'exception.

## Décision

1. **Un seul pipeline** `structlog` pour les journaux Kimoko et ceux de la bibliothèque standard
   (`ProcessorFormatter`). Le filtre s'applique donc aussi aux journaux des dépendances. La sortie
   est du JSON sur stdout, avec horodatage par `core.clock`, service, `request_id` et niveau.
2. **Champs interdits** : une liste de clés exactes (`text`, `content`, `title`, `subject_label`,
   `email`, `authorization`, `token`, `password`, `secret`, `body`, `query`, `q`, `search`,
   noms de personnes…) et une liste de suffixes (`_token`, `_password`, `_email`, `_content`,
   `_text`, `_title`…). La recherche descend dans les dictionnaires et les listes imbriqués.
3. **Deux modes** : en `strict` (tests), l'événement est refusé (`ForbiddenLogField`) et l'appel
   fautif doit être corrigé. Hors `strict`, les champs sont supprimés et leurs **noms** sont
   listés dans `redacted_fields`, ce qui permet de détecter l'anomalie sans la propager.
4. **Exceptions** : seul le type est journalisé (`exception_type`), jamais le message ni la trace.
   Ceux-ci peuvent citer des paramètres SQL ou du contenu. Les moteurs SQLAlchemy sont créés
   avec `hide_parameters=True`.
5. **URL** : le journal d'accès d'uvicorn est désactivé, car il écrit la chaîne de requête,
   donc les termes de recherche (DEP-10). `CorrelationMiddleware` journalise méthode, gabarit
   de route (`/api/v1/pages/{page_id}`), statut et durée. Les clients `httpx`/`httpcore` sont
   limités au niveau WARNING, puisqu'ils écrivent l'URL complète au niveau INFO.
6. **Corrélation** : `X-Request-Id` est accepté s'il est bien formé (8 à 128 caractères parmi
   `[A-Za-z0-9._:-]`), sinon il est généré (`req_<uuid7>`). Il est renvoyé dans chaque réponse
   et inclus dans les erreurs `problem+json`.
7. **OpenTelemetry** : un fournisseur de traces nommé par service, qui n'exporte que si
   `OTEL_EXPORTER_OTLP_ENDPOINT` est renseigné (vide en développement, activé en E13).

## Options écartées

- **Liste blanche de champs** : plus sûre en théorie, mais elle bloquerait chaque nouveau
  champ technique légitime (identifiants, durées, compteurs), et le contournement deviendrait
  la règle. La liste noire en mode `strict` dans les tests donne un retour immédiat.
- **Masquer les valeurs** (`***`) au lieu de supprimer les champs : cela ne laisse pas de valeur
  partielle et ne change rien à la détection.
- **Garder le journal d'accès d'uvicorn en retirant la chaîne de requête par expression
  régulière** : c'est fragile, car le format du message n'est pas un contrat d'uvicorn.

## Conséquences

- Les tests (`tests/unit/core/test_observability.py`) vérifient le filtre, le mode strict, les
  journaux de la bibliothèque standard, les exceptions et l'absence de chaîne de requête, avec une
  chaîne canari.
- Les processus (E0.7) appellent `configure_logging(service, strict=<environnement test>)` et
  montent `CorrelationMiddleware`.
- Une clé légitime qui tombe sous un suffixe interdit doit être renommée. Ce renommage est
  préférable à une exception dans le filtre.
- Réversible : la liste des clés est une constante du module ; l'étendre ne demande pas d'ADR.
