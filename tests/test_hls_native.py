# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""Distinguish the native decoder's opening audio from its preceding probe."""

import importlib
import io
import json
import os
import runpy
import signal
import subprocess
import sys
import time
import urllib.request
from pathlib import Path
from types import SimpleNamespace

import pytest

UI = Path(__file__).resolve().parents[1] / "package/contents/ui"
BASE = "https://aud-stream-hitmix.nm-elemental.nelonenmedia.fi/"
START = 1795752000.0
NAMES = [f"01891/seg256000-{i:08}.ts" for i in range(100, 107)]
OPEN = [NAMES[i] for i in (4, 5, 1, 2)]
MANIFEST = ("#EXTM3U\n#EXT-X-PROGRAM-DATE-TIME:2026-11-27T04:00:00Z\n"
            + "".join(f"#EXTINF:6,\n{n}\n" for n in NAMES)).encode()


@pytest.fixture
def native(monkeypatch, capsys):
    monkeypatch.syspath_prepend(str(UI))
    monkeypatch.setattr(signal, "signal", lambda *_: None)
    monkeypatch.setattr(signal, "setitimer", lambda *_: None)
    owner = os.getppid()
    if owner <= 1:
        # A container can start the tests as a direct child of init, and the
        # player check refuses pid 1 whatever its name reads.
        pytest.skip("the parent process is init here")
    original_link = os.readlink
    calls = []

    class Manifest(io.BytesIO):
        status = 200

    def fetch(_opener, req, **_kwargs):
        assert req.full_url == BASE + "playlist-256000.m3u8"
        return Manifest(MANIFEST)

    monkeypatch.setattr(urllib.request.OpenerDirector, "open", fetch)

    def run(names=OPEN, *, hosts=True, age=2.5, contexts=None, timeout=False, offsets=None):
        start = int((time.time() - age) * 1000)
        contexts = contexts or ["0x123ab"] * len(names)
        monkeypatch.setattr(os, "readlink", lambda path: "/usr/bin/plasmoidviewer"
                            if hosts and str(path) == f"/proc/{owner}/exe" else original_link(path))
        offsets = offsets or [70_000 + i * 11_000 for i in range(len(names))]
        rows = [{"__REALTIME_TIMESTAMP": str(start * 1000 + off),
                 "MESSAGE": f"[hls @ {ctx}] Opening '{BASE}{n}' for reading"}
                for n, ctx, off in zip(names, contexts, offsets, strict=True)]

        def journal(cmd, **kwargs):
            assert cmd[0] == "journalctl" and f"_PID={owner}" in cmd and "--user" in cmd and "-b" in cmd
            assert "--no-pager" in cmd and "--output-fields=MESSAGE" in cmd
            assert f"--since=@{start / 1000:.3f}" in cmd and f"--until=@{(start + 2000) / 1000:.3f}" in cmd
            pattern = next(s.removeprefix("--grep=") for s in cmd if s.startswith("--grep="))
            assert pattern.startswith("^") and pattern.endswith("$") and "--lines=9" in cmd
            assert 0 < kwargs["timeout"] <= 0.8
            calls.append(cmd)
            if timeout:
                raise subprocess.TimeoutExpired(cmd, kwargs["timeout"])
            output = "\n".join(json.dumps(row) for row in reversed(rows)).encode()
            return subprocess.CompletedProcess(cmd, 0, stdout=output)

        monkeypatch.setattr(subprocess, "run", journal)
        monkeypatch.setattr(sys, "argv", ["hlsanchor.py", "--native", str(start)])
        runpy.run_path(str(UI / "hlsanchor.py"), run_name="__main__")
        return tuple(map(float, capsys.readouterr().out.split()))

    return run, calls


def test_native_clock_begins_at_the_reopened_segment(native):
    run, calls = native
    assert run() == (START + 6, START + 6)
    assert len(calls) == 1


@pytest.mark.parametrize(("names", "contexts"), [
    (OPEN[:3], None), (OPEN * 2, None), (OPEN, ["0x123ab"] * 2 + ["0x456c"] * 2),
    (OPEN[:2] + [NAMES[0], NAMES[1]], None), ([*OPEN[:3], "01891/seg256000-00999999.ts"], None),
])
def test_ambiguous_native_audio_keeps_the_entire_window(native, names, contexts):
    run, _ = native
    assert run(names, contexts=contexts) == (START, START + 42, 6)


def test_unrelated_parent_stale_open_and_missing_journal_keep_the_window(native):
    run, calls = native
    window = (START, START + 42, 6)
    assert run(hosts=False) == window
    assert run(age=80) == window
    assert not calls
    assert run(timeout=True) == window


@pytest.mark.parametrize("offsets", [[-1, 1000, 2000, 3000], [1, 2, 3, 2_000_001], [1, 1, 2, 3]])
def test_only_unambiguous_times_in_the_own_opening_window_count(native, offsets):
    run, _ = native
    assert run(offsets=offsets) == (START, START + 42, 6)


def test_player_lookup_stops_at_a_foreign_parent_and_after_four_steps(monkeypatch):
    monkeypatch.syspath_prepend(str(UI))
    hlsanchor = importlib.import_module("hlsanchor")

    visited = []
    monkeypatch.setattr(os, "getppid", lambda: 100)
    monkeypatch.setattr(os, "readlink", lambda p: "/usr/bin/plasmashell" if int(p.parent.name) == 96 else "/bin/sh")
    monkeypatch.setattr(Path, "read_text", lambda p: f"{p.parent.name} (a (b)) S {int(p.parent.name) - 1}")
    def check(pid, foreign):
        visited.append(pid)
        return SimpleNamespace(st_uid=os.getuid() + (pid == foreign))
    monkeypatch.setattr(Path, "stat", lambda p: check(int(p.name), 99))
    assert hlsanchor._player_parent() is None
    assert visited == [100, 99]
    visited.clear()
    monkeypatch.setattr(Path, "stat", lambda p: check(int(p.name), -1))
    assert hlsanchor._player_parent() is None
    assert visited == [100, 99, 98, 97]
