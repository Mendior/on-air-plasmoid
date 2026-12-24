# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""What the applet's scripts leave in the system log by being loaded."""

import os
import subprocess
from pathlib import Path

import pytest
from qmlblocks import UI


def test_no_script_uses_a_name_above_its_declaration(tmp_path: Path) -> None:
    """Qt 6.12 logs a line about each one whenever it compiles the applet."""
    runner = os.environ.get("QMLTESTRUNNER", "/usr/lib/qt6/bin/qmltestrunner")
    if not os.access(runner, os.X_OK):
        pytest.skip(f"no Qt 6 qmltestrunner at {runner}")
    (tmp_path / "ui").symlink_to(UI, target_is_directory=True)
    scripts = sorted(path.name for path in UI.glob("*.js"))
    suite = tmp_path / "tst_loaded.qml"
    suite.write_text("import QtTest\n" + "".join(f'import "ui/{name}" as M{i}\n' for i, name in enumerate(scripts))
                     + 'TestCase { name: "Loaded"; function test_loaded() {} }\n')
    run = subprocess.run(
        [runner, "-silent", "-input", str(suite)],
        env={**os.environ, "QT_QPA_PLATFORM": "offscreen", "QT_FORCE_STDERR_LOGGING": "1",
             "QML_DISABLE_DISK_CACHE": "1", "QT_LOGGING_RULES": "qt.qml.*.warning=true"},
        capture_output=True, text=True, timeout=60, check=False,
    )
    assert run.returncode == 0, run.stdout + run.stderr
    assert "before its declaration" not in run.stderr, run.stderr
