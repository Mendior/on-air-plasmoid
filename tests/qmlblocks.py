# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""Lift one object out of the applet's QML and run it in a test window."""

import os
import subprocess
import time
from http.server import BaseHTTPRequestHandler
from pathlib import Path

import pytest

UI = Path(__file__).resolve().parents[1] / "package/contents/ui"


def block(source: str, marker: str) -> str:
    """The object that holds the first line with `marker`, or opens on it."""
    lines = source.split("\n")
    at = next(i for i, line in enumerate(lines) if marker in line)
    pad = len(lines[at]) - len(lines[at].lstrip())
    first = at
    while not (lines[first].rstrip().endswith("{")
               and (first == at or len(lines[first]) - len(lines[first].lstrip()) < pad)):
        first -= 1
    closing = " " * (len(lines[first]) - len(lines[first].lstrip())) + "}"
    last = next(i for i in range(first + 1, len(lines)) if lines[i] == closing)
    return "\n".join(lines[first : last + 1])


def never_ends(handler: BaseHTTPRequestHandler) -> None:
    """Answer with a picture's headers, then bytes for as long as anyone reads."""
    handler.send_response(200)
    handler.send_header("Content-Type", "image/png")
    handler.end_headers()
    try:
        while True:
            handler.wfile.write(bytes(4096))
            time.sleep(0.05)
    except OSError:
        pass


def run_qml(tmp_path: Path, qml: str, **env: str) -> str:
    """Run one TestCase document; `ui` next to it is the applet's own folder.
    Returns what the runner printed."""
    runner = os.environ.get("QMLTESTRUNNER", "/usr/lib/qt6/bin/qmltestrunner")
    if not os.access(runner, os.X_OK):
        pytest.skip(f"no Qt 6 qmltestrunner at {runner}")
    if not (tmp_path / "ui").exists():
        (tmp_path / "ui").symlink_to(UI, target_is_directory=True)
    suite = tmp_path / "tst_block.qml"
    suite.write_text(qml)
    result = subprocess.run(
        [runner, "-silent", "-input", str(suite)],
        env={**os.environ, "QT_QPA_PLATFORM": "offscreen", **env},
        capture_output=True, text=True, timeout=60, check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    return result.stdout
