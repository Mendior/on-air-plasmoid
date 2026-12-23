# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""Install exactly the archive a listener downloads into a fresh Plasma profile."""

import json
import os
import shutil
import subprocess
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def test_download_installs_the_widget_helpers_and_translations(tmp_path: Path) -> None:
    """Build without local catalogs and verify every file after installation."""
    for tool in ("bash", "7z", "msgfmt", "dbus-run-session", "kpackagetool6"):
        if not shutil.which(tool):
            pytest.skip(f"the Plasma package test needs {tool}")

    package = tmp_path / "package"
    shutil.copytree(
        ROOT / "package",
        package,
        ignore=shutil.ignore_patterns("locale", "__pycache__", "*.pyc"),
    )
    shutil.copytree(ROOT / "po", tmp_path / "po")
    (tmp_path / "scripts").mkdir()
    shutil.copy2(ROOT / "scripts/dev.sh", tmp_path / "scripts")
    shutil.copy2(ROOT / "LICENSE", tmp_path)
    plugin = json.loads((package / "metadata.json").read_text())["KPlugin"]
    assert plugin["Id"] == "io.github.mendior.onair"
    expected = {
        p.relative_to(package): p.read_bytes()
        for p in package.rglob("*")
        if p.is_file()
    }
    expected[Path("LICENSE")] = (ROOT / "LICENSE").read_bytes()
    for po in (ROOT / "po").glob("*.po"):
        folder = Path("contents/locale") / po.stem / "LC_MESSAGES"
        catalog = folder / f"plasma_applet_{plugin['Id']}.mo"
        expected[catalog] = subprocess.check_output(
            ["msgfmt", "-o", "-", po], timeout=30
        )

    env = {"PATH": os.environ["PATH"], "QT_QPA_PLATFORM": "offscreen"}
    for key in (
        "HOME",
        "XDG_DATA_HOME",
        "XDG_CONFIG_HOME",
        "XDG_CACHE_HOME",
        "XDG_STATE_HOME",
        "XDG_RUNTIME_DIR",
    ):
        (tmp_path / key).mkdir(mode=0o700)
        env[key] = str(tmp_path / key)

    build = ["bash", "scripts/dev.sh", "build"]
    subprocess.run(build, cwd=tmp_path, env=env, check=True, timeout=60)
    archive = tmp_path / f"on-air-{plugin['Version']}.plasmoid"
    with zipfile.ZipFile(archive) as z:
        shipped = {Path(f.filename) for f in z.infolist() if not f.is_dir()}
        assert shipped == set(expected)
    install = ["kpackagetool6", "-t", "Plasma/Applet", "-i", archive]
    subprocess.run(
        ["dbus-run-session", "--", *install],
        cwd=tmp_path,
        env=env,
        check=True,
        timeout=30,
    )
    installed = Path(env["XDG_DATA_HOME"]) / "plasma/plasmoids" / plugin["Id"]
    for path, contents in expected.items():
        assert (installed / path).read_bytes() == contents, path
