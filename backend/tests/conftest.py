"""Fixtures shared by every test level."""

from __future__ import annotations

pytest_plugins = ["tests.fixtures.postgres", "tests.fixtures.identity", "tests.fixtures.keycloak"]
