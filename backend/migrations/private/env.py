"""Alembic environment of this tree; the logic is shared (kimoko.core.migrations)."""

from __future__ import annotations

from alembic import context

from kimoko.core.migrations import run_environment

run_environment(context)
