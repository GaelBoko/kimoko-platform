"""The migration of E12.1c2 (`e12_1c2_private_pub_options`, ADR 0085) goes down and up again.

At head, `app_rw` may update `expires_at` and `download_terms` of `app.publication` and the
history takes `UPDATED`. Down one step, both go back to E11.2a; the narrower constraint comes back
`NOT VALID`, so `UPDATED` entries already written stay (the history is never rewritten, R17).
"""

from __future__ import annotations

import asyncio

import asyncpg
import pytest

from tests.fixtures.postgres import KimokoPostgres, alembic

pytestmark = pytest.mark.docker

_PRIVILEGE = (
    "SELECT has_column_privilege('app_rw', 'app.publication', 'expires_at', 'UPDATE'),"
    " has_column_privilege('app_rw', 'app.publication', 'download_terms', 'UPDATE'),"
    " has_column_privilege('app_rw', 'app.publication', 'public_slug', 'UPDATE')"
)
_CONSTRAINT = (
    "SELECT convalidated, pg_get_constraintdef(oid) LIKE '%UPDATED%' FROM pg_constraint"
    " WHERE conname = 'ck_publication_history_event'"
)


async def test_the_migration_goes_down_and_up_again(kimoko_postgres_at_head: KimokoPostgres):
    pg = kimoko_postgres_at_head
    owner = await asyncpg.connect(pg.dsn("app_owner", "kimoko_private"))
    try:
        assert tuple(await owner.fetchrow(_PRIVILEGE)) == (True, True, False)
        assert tuple(await owner.fetchrow(_CONSTRAINT)) == (True, True)

        await asyncio.to_thread(alembic, pg, "private", "downgrade", "e11_3a_private_repr_block")
        assert tuple(await owner.fetchrow(_PRIVILEGE)) == (False, False, False)
        assert tuple(await owner.fetchrow(_CONSTRAINT)) == (False, False)  # NOT VALID

        await asyncio.to_thread(alembic, pg, "private", "upgrade", "head")
        assert tuple(await owner.fetchrow(_PRIVILEGE)) == (True, True, False)
        assert tuple(await owner.fetchrow(_CONSTRAINT)) == (True, True)
    finally:
        await owner.close()
