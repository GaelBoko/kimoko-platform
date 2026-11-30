# Back-end de Kimoko

Paquet Python `kimoko` : API privée (`main_api.py`), API publique (`main_public_api.py`), workers (`worker.py`) et commande `kimoko` (`cli.py`). Règles : `../CLAUDE.md` ; architecture : `../docs/ARCHITECTURE.md`.

```bash
uv sync                 # dépendances
uv run pytest -q        # tests
uv run kimoko --help    # commandes
```
