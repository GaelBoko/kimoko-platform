"""The switch of `storage.orphan_sweep` (E5.7a, ADR 0037)."""

from __future__ import annotations

from types import SimpleNamespace

from kimoko.core import jobs
from kimoko.modules.admin.tasks import orphan_sweep


async def test_the_sweep_does_nothing_unless_it_is_enabled():
    # No session factory, no credential: touching any of them would fail.
    resources = jobs.JobResources(
        None,  # type: ignore[arg-type]
        settings=SimpleNamespace(orphan_sweep_enabled=False),  # type: ignore[arg-type]
    )
    context = SimpleNamespace(additional_context=jobs.additional_context(resources))
    await orphan_sweep.func(context, 0)
