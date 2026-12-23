# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""The logos of a long station list reach the disk cache."""

import hashlib
import json
import os
import re
import subprocess
from pathlib import Path

import pytest

UI = Path(__file__).resolve().parents[1] / "package/contents/ui"

# Cyrillic paths are two bytes a letter, so counting characters would not do.
URLS = [f"https://logos.example/эмблема-радиостанции/{i}-o'.png" for i in range(2000)]


def _run(tmp_path: Path, failed: str) -> list[str]:
    """Run the widget's own sync over 2000 stations and answer every command
    it sends, the given one with nothing. Returns the commands."""
    runner = os.environ.get("QMLTESTRUNNER", "/usr/lib/qt6/bin/qmltestrunner")
    if not os.access(runner, os.X_OK):
        pytest.skip(f"no Qt 6 qmltestrunner at {runner}")
    (tmp_path / "ui").symlink_to(UI, target_is_directory=True)
    src = (UI / "main.qml").read_text(encoding="utf-8")
    methods = re.findall(r"(?ms)^    function (?:_favUrls|syncFavicons)\(.*?^    }", src)
    reply = re.search(r'(?ms)^            if \(cmd\.indexOf\(": FAV_LIST;"\).*?^            }', src)
    assert len(methods) == 2 and reply
    methods.append("function cacheReply(cmd, stdout) {\n" + reply[0] + "\n}")
    rows = [{"name": f"Station {i}", "hostname": f"https://stream.example/{i}", "favicon": url}
            for i, url in enumerate(URLS)]
    (tmp_path / "tst_sync.qml").write_text(
        """
import QtQuick
import QtTest
import "ui/FaviconLogic.js" as FaviconLogic
TestCase {
    id: root
    name: "LongLogoList"
    property var _favHashToUrl: ({})
    property var _favMap: ({})
    property var _favBroken: ({})
    property var _favQueue: [[], []]
    property var sent: []
    QtObject { id: cfg; property string servers: """
        + json.dumps(json.dumps(rows, ensure_ascii=False), ensure_ascii=False)
        + """ }
    QtObject {
        id: executable
        function exec(cmd) { if (cmd) root.sent.push(cmd) }
    }
    function _showStationLogo() {}
    function _listWrite(servers, keep) { return keep }
"""
        + "\n".join(methods).replace("Plasmoid.configuration.servers", "cfg.servers")
        + """
    function named(cmd) { return cmd.match(/[0-9a-f]{32}(?=[ ;])/g) || [] }
    function waiting(from, kind) {
        return sent.slice(from).filter(c => c.startsWith(kind)).length
    }
    function test_sync() {
        const failed = """
        + json.dumps(failed)
        + """
        syncFavicons()
        const lost = []
        for (let next = 0; next < sent.length; next++) {
            verify(waiting(next, ": FAV_LIST;") <= 1, "two mapping commands at once")
            verify(waiting(next, ": FAV_SYNC;") <= 1, "two downloads at once")
            const cmd = sent[next]
            if (failed && cmd.startsWith(failed) && lost.length === 0) {
                lost.push(...named(cmd))
                cacheReply(cmd, "")
            } else {
                cacheReply(cmd, "DIR /cache\\n" + named(cmd).map(h => "OK " + h).join("\\n"))
            }
        }
        for (const cmd of sent) console.log("SHELL " + cmd)
        if (!failed) compare(Object.keys(_favMap).length, """
        + str(len(URLS))
        + """)
        else {
            const syncs = sent.filter(c => c.startsWith(": FAV_SYNC;"))
            verify(syncs.length > 1, "every download went out in one command")
            const asked = new Set()
            for (const cmd of syncs) for (const h of named(cmd)) asked.add(h)
            compare(asked.size, """
        + str(len(URLS))
        + """, "a failed command stopped the ones after it")
            verify(lost.length > 0)
        }
    }
}
""",
        encoding="utf-8",
    )
    result = subprocess.run(
        [runner, "-input", str(tmp_path / "tst_sync.qml")],
        capture_output=True,
        encoding="utf-8",
        env={**os.environ, "QT_QPA_PLATFORM": "offscreen"},
        timeout=60,
        check=False,
    )
    commands = [line.split("SHELL ", 1)[1] for line in result.stdout.splitlines() if "SHELL " in line]
    failures = [line for line in result.stdout.splitlines() if not ("SHELL " in line or "QWARN" in line)]
    assert result.returncode == 0, "\n".join(failures)[-3000:] + result.stderr[-2000:]
    return commands


def test_every_logo_of_a_long_list_is_saved(tmp_path: Path) -> None:
    commands = _run(tmp_path, failed="")
    cache = tmp_path / "cache" / "onair-favicons"
    cache.mkdir(parents=True)
    for i, url in enumerate(URLS):
        # Most are on disk already; a few in every stretch still want fetching.
        if i % 97:
            (cache / hashlib.md5(url.encode()).hexdigest()).write_bytes(b"x")
    tools = tmp_path / "bin"
    tools.mkdir()
    (tools / "curl").write_text(
        '#!/bin/sh\nwhile [ $# -gt 0 ]; do [ "$1" = -o ] && out=$2; shift; done\nprintf x > "$out"\n')
    (tools / "file").write_text("#!/bin/sh\necho image/png\n")
    for tool in tools.iterdir():
        tool.chmod(0o700)
    env = {"PATH": f"{tools}{os.pathsep}{os.environ['PATH']}", "HOME": str(tmp_path),
           "XDG_CACHE_HOME": str(tmp_path / "cache")}
    for cmd in commands:
        # One argument to sh, the way the widget's shell gets it.
        run = subprocess.run(["/bin/sh", "-c", cmd], capture_output=True, env=env,
                             timeout=60, check=False)
        assert run.returncode == 0, run.stderr
        assert len(cmd.encode()) < 100_000, f"a command of {len(cmd.encode())} bytes"
    missing = [u for u in URLS if not (cache / hashlib.md5(u.encode()).hexdigest()).is_file()]
    assert not missing, f"{len(missing)} of {len(URLS)} logos were never fetched"


def test_a_failed_command_does_not_stop_the_rest(tmp_path: Path) -> None:
    _run(tmp_path, failed=": FAV_SYNC;")
