"""Shared Alembic environment: each tree targets its own database (DATABASE_DESIGN.md §20.1)."""

from __future__ import annotations

from pathlib import Path

import pytest

from kimoko.core.config import ConfigurationError, MigrateSettings
from kimoko.core.migrations import touch_updated_at_trigger, tree_url


@pytest.fixture
def settings(tmp_path: Path) -> MigrateSettings:
    secret = tmp_path / "pw"
    secret.write_text("owner-secret\n", encoding="utf-8")
    return MigrateSettings(
        kimoko_environment="test",
        migration_database_url="postgresql://app_owner@postgres:5432/kimoko_private",
        migration_database_password_file=str(secret),
    )


@pytest.mark.parametrize(
    ("tree", "database"), [("private", "kimoko_private"), ("public", "kimoko_public")]
)
def test_tree_chooses_database(settings: MigrateSettings, tree: str, database: str):
    url = tree_url(settings, tree)
    assert (url.drivername, url.username, url.host, url.database) == (
        "postgresql+asyncpg",
        "app_owner",
        "postgres",
        database,
    )
    assert url.password == "owner-secret"
    assert "owner-secret" not in str(url)  # rendered URLs hide the password


def test_unknown_tree_is_refused(settings: MigrateSettings):
    with pytest.raises(ConfigurationError, match="unknown migration tree"):
        tree_url(settings, "keycloak")


def test_touch_trigger_is_named_to_fire_last():
    sql = touch_updated_at_trigger("document")
    assert sql == (
        "CREATE TRIGGER trg_z_touch_updated_at BEFORE UPDATE ON app.document"
        " FOR EACH ROW EXECUTE FUNCTION app.touch_updated_at()"
    )
