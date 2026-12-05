"""Fixtures shared by every test level."""

from __future__ import annotations

import asyncio
import selectors
import sys
from collections.abc import Callable, Mapping

import pytest

pytest_plugins = [
    "tests.fixtures.postgres",
    "tests.fixtures.identity",
    "tests.fixtures.keycloak",
    "tests.fixtures.minio",
    "tests.fixtures.openbao",
]

if sys.platform == "win32":
    # Async psycopg (Procrastinate) refuses Windows' default Proactor loop; asyncpg works on
    # both. Linux (CI, containers) keeps the default loop.
    def pytest_asyncio_loop_factories(
        config: pytest.Config, item: pytest.Item
    ) -> Mapping[str, Callable[[], asyncio.AbstractEventLoop]]:
        return {"selector": lambda: asyncio.SelectorEventLoop(selectors.SelectSelector())}
