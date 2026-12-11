"""The twins of the SQL invariant tests that go through the API (E5.4c): the private application
with the archiving endpoint, a real MinIO and members."""

from __future__ import annotations

from tests.fixtures.archive_api import archive_env, client, people  # noqa: F401 - fixtures
