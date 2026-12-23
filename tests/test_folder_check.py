# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""The settings' folder check answers what saving there would do, and makes nothing."""

import json
import os
import subprocess
from pathlib import Path

import pytest

UI = Path(__file__).resolve().parents[1] / "package/contents/ui"


def _commands(tmp_path: Path, paths: list[str]) -> list[str]:
    """The command the widget asks each path with."""
    runner = os.environ.get("QMLTESTRUNNER", "/usr/lib/qt6/bin/qmltestrunner")
    if not os.access(runner, os.X_OK):
        pytest.skip(f"no Qt 6 qmltestrunner at {runner}")
    (tmp_path / "ui").symlink_to(UI, target_is_directory=True)
    (tmp_path / "tst_ask.qml").write_text(
        """
import QtQuick
import QtTest
import "ui/PathLogic.js" as PathLogic
import "ui/PodcastLogic.js" as PodcastLogic
TestCase {
    name: "Ask"
    function test_ask() {
        for (const path of """
        + json.dumps(paths)
        + """)
            console.log("SHELL " + PathLogic.folderCheckCommand(path, PodcastLogic.shQuote, 1))
    }
}
""",
        encoding="utf-8",
    )
    result = subprocess.run(
        [runner, "-input", str(tmp_path / "tst_ask.qml")],
        capture_output=True,
        encoding="utf-8",
        env={**os.environ, "QT_QPA_PLATFORM": "offscreen"},
        timeout=60,
        check=False,
    )
    assert result.returncode == 0, result.stdout[-2000:] + result.stderr[-2000:]
    return [line.split("SHELL ", 1)[1] for line in result.stdout.splitlines() if "SHELL " in line]


def _listing(root: Path) -> list[str]:
    return sorted(str(Path(at) / name) for at, dirs, files in os.walk(root) for name in dirs + files)


def test_each_folder_is_answered_and_nothing_is_made(tmp_path: Path) -> None:
    tree = tmp_path / "tree"
    (tree / "open").mkdir(parents=True)
    (tree / "file").write_text("x")
    (tree / "shut").mkdir(mode=0o500)
    (tree / "dangling").symlink_to(tree / "nowhere")
    (tree / "link").symlink_to(tree / "open")
    # 0: it can be saved there, 1: it cannot.
    cases = [
        (tree / "open", 0),
        (tree / "open" / "not yet" / "deeper", 0),
        (tree / "link" / "new", 0),
        (tree / "open" / 'Sam\'s "mix" $(touch a) `touch b`', 0),
        (tree / "file", 1),
        (tree / "file" / "under", 1),
        (Path("/dev/null/x"), 1),
        (tree / "dangling", 1),
        (tree / "dangling" / "under", 1),
    ]
    # Root writes wherever it likes.
    if os.getuid() != 0:
        cases += [(tree / "shut", 1), (tree / "shut" / "new", 1)]
    before = _listing(tree)
    commands = _commands(tmp_path, [str(path) for path, _ in cases])
    assert len(commands) == len(cases)
    for (path, expected), command in zip(cases, commands, strict=True):
        run = subprocess.run(["/bin/sh", "-c", command], capture_output=True, cwd=tree,
                             timeout=30, check=False)
        assert run.returncode == expected, f"{path}: {run.returncode} {run.stderr!r}"
    assert _listing(tree) == before
