"""Worker heartbeat and probe (E2.7, DEP-04)."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta

from typer.testing import CliRunner

from kimoko import cli
from kimoko.core import clock, heartbeat

START = datetime(2026, 12, 5, 8, 0, tzinfo=UTC)


def test_a_fresh_beat_is_alive_and_a_stale_one_is_not(tmp_path):
    path = tmp_path / "beat"
    frozen = clock.FrozenClock(START)
    with clock.use_clock(frozen):
        heartbeat.beat(path)
        assert heartbeat.is_alive(path)
        frozen.advance(timedelta(seconds=29))
        assert heartbeat.is_alive(path)
        frozen.advance(timedelta(seconds=2))
        assert not heartbeat.is_alive(path)


def test_missing_or_corrupt_file_is_not_alive(tmp_path):
    path = tmp_path / "beat"
    assert not heartbeat.is_alive(path)
    path.write_text("not a date", encoding="ascii")
    assert not heartbeat.is_alive(path)
    path.write_text("2026-12-05T08:00:00", encoding="ascii")  # no timezone
    with clock.use_clock(clock.FrozenClock(START)):
        assert not heartbeat.is_alive(path)


async def test_beating_writes_at_once_beats_again_and_cleans_up(tmp_path):
    path = tmp_path / "beat"
    frozen = clock.FrozenClock(START)
    with clock.use_clock(frozen):
        async with heartbeat.beating(path, interval=timedelta(milliseconds=10)):
            assert heartbeat.is_alive(path)
            frozen.advance(timedelta(seconds=20))
            await asyncio.sleep(0.1)
            assert path.read_text(encoding="ascii") == frozen.now().isoformat()
        assert not path.exists()


def test_the_probe_command_follows_the_heartbeat(tmp_path, monkeypatch):
    path = tmp_path / "beat"
    monkeypatch.setattr(heartbeat, "DEFAULT_PATH", path)
    runner = CliRunner()
    with clock.use_clock(clock.FrozenClock(START)):
        assert runner.invoke(cli.app, ["worker-healthcheck"]).exit_code == 1
        heartbeat.beat(path)
        assert runner.invoke(cli.app, ["worker-healthcheck"]).exit_code == 0
