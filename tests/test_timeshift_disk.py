# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""The time shift's writer commands against a disk that is nearly full.

The commands are the widget's own, built by TimeshiftLogic.js and
SlideLogic.js and run under sh. df is a stand-in that answers what the test
wants; curl and ffmpeg are stand-ins that pour bytes into the buffer. No
station and no sound.
"""

import json
import os
import re
import shutil
import signal
import subprocess
import sys
from pathlib import Path

import pytest

UI = Path(__file__).resolve().parent.parent / "package" / "contents" / "ui"
QMLTESTRUNNER = os.environ.get("QMLTESTRUNNER", "/usr/lib/qt6/bin/qmltestrunner")

pytestmark = pytest.mark.skipif(
    not Path(QMLTESTRUNNER).exists() and not shutil.which(QMLTESTRUNNER), reason="needs Qt"
)

_DRIVER = """
import QtQuick
import QtTest
import "%(ui)s/TimeshiftLogic.js" as TS
import "%(ui)s/SlideLogic.js" as SL

TestCase {
    name: "TimeshiftDisk"
    function test_print_the_writers() {
        var o = %(options)s;
        console.log("ONAIR_TS " + JSON.stringify({ single: TS.buildBufferCommands(o).run,
                                                   slide: SL.buildWriter(o) }));
    }
}
"""


def _commands(tmp: Path, **extra) -> dict[str, str]:
    d = tmp / "buffer"
    d.mkdir(exist_ok=True)
    options = {
        "url": "http://127.0.0.1:1/live.mp3", "dirPath": str(d), "cfgPath": str(d / "url-2.cfg"),
        "outPath": str(d / "buffer-2.mp3"), "pidPath": str(d / "writer-2.pid"),
        "headPath": str(d / "head-2.bin"), "kindPath": str(d / "kind-2.txt"),
        "slidePath": str(d / "buffer-2.hls"), "probePath": str(UI / "streamkind.py"),
        "guardPath": str(UI / "tsguard.sh"), "windowSec": 60, "windowMin": 1, "seq": 2, **extra,
    }
    driver = tmp / "tst_disk.qml"
    driver.write_text(_DRIVER % {"ui": UI.as_uri(), "options": json.dumps(options)})
    done = subprocess.run(
        [QMLTESTRUNNER, "-input", str(driver)], capture_output=True, text=True, timeout=120,
        env={**os.environ, "QT_QPA_PLATFORM": "offscreen"},
    )
    line = re.search(r"ONAIR_TS (.*)$", done.stdout + done.stderr, re.MULTILINE)
    assert line, done.stdout
    return json.loads(line[1])


def _tools(tmp: Path) -> dict[str, str]:
    """df reads its answer from a file; sleep is short, so that the guard's
    ticks pass in milliseconds; curl pours and ffmpeg files what it gets."""
    folder = tmp / "bin"
    folder.mkdir()
    (tmp / "avail").write_text("10000000")
    scripts = {
        "df": "#!/bin/sh\necho 'Filesystem 1024-blocks Used Available Capacity Mounted on'\n"
              "echo \"fake 1 0 $(cat '%s') 0%% /\"\n" % (tmp / "avail"),
        "sleep": "#!/bin/sh\nexec %s 0.05\n" % shutil.which("sleep"),
        "curl": "#!/bin/sh\nwhile :; do printf '%%1024s' x; %s 0.02; done\n" % shutil.which("sleep"),
        "ffmpeg": "#!%s\nimport signal, sys\nsignal.signal(signal.SIGINT, lambda *_: sys.exit(0))\n"
                  "with open(sys.argv[-1], 'wb') as out:\n"
                  "    while chunk := sys.stdin.buffer.read1(4096):\n"
                  "        out.write(chunk)\n        out.flush()\n" % sys.executable,
    }
    for name, body in scripts.items():
        (folder / name).write_text(body)
        (folder / name).chmod(0o755)
    return {**os.environ, "PATH": "%s:%s" % (folder, os.environ["PATH"])}


def _run(command: str, env: dict[str, str], limit: float = 20.0) -> str:
    """The command as the widget's shell runs it; a writer that outlives the
    limit takes its whole process group with it."""
    shell = subprocess.Popen(
        ["sh", "-c", command], env=env, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        text=True, start_new_session=True,
    )
    try:
        return shell.communicate(timeout=limit)[0]
    except subprocess.TimeoutExpired:
        os.killpg(shell.pid, signal.SIGKILL)
        shell.communicate()
        pytest.fail("the writer was still filling the disk after %.0f s" % limit)


@pytest.mark.parametrize("writer", ["single", "slide"])
def test_what_the_outgoing_buffer_holds_counts_as_free(tmp_path: Path, writer: str) -> None:
    old = tmp_path / "old buffer.ogg"
    old.write_bytes(bytes(2 * 1024 * 1024))
    env = _tools(tmp_path)
    (tmp_path / "avail").write_text("1000")
    # No address file: a writer that passes the check leaves without a word.
    passes = _commands(tmp_path, needKiB=2500, retiring=[str(old)])[writer]
    assert "__TS_NOSPACE__" not in _run(passes, env)
    short = _commands(tmp_path, needKiB=4000, retiring=[str(old), str(tmp_path / "gone")])[writer]
    assert "__TS_NOSPACE__" in _run(short, env)
    assert old.exists(), "the check took the buffer away before the new one was there"


@pytest.mark.parametrize(("avail", "held", "measured", "room"), [
    (9000, 0, False, True), (7000, 0, False, False), (7000, 2, False, True), (7000, 0, True, True),
], ids=["enough", "too little", "enough once the old buffer goes", "measured before"])
def test_the_writer_is_told_when_there_is_no_room_for_flac(
    tmp_path: Path, avail: int, held: int, measured: bool, room: bool,
) -> None:
    """An Ogg station is let in at the compressed rate, and its first page may
    then say FLAC. A minute of that is 8 MiB. One measured before was asked for
    by what it wrote."""
    old = tmp_path / "old buffer.ogg"
    old.write_bytes(bytes(held * 1024 * 1024))
    env = _tools(tmp_path)
    (tmp_path / "avail").write_text(str(avail))
    writer = tmp_path / "bin" / "python3"
    writer.write_text('#!/bin/sh\necho "flac=${ONAIR_NO_FLAC_ROOM:-fits}"\n')
    writer.chmod(0o755)
    command = _commands(tmp_path, url="http://127.0.0.1:1/live", outPath=str(tmp_path / "buffer" / "buffer-2.ogg"),
                        needKiB=1000, retiring=[str(old)], measured=measured)["single"]
    (tmp_path / "buffer" / "url-2.cfg").write_text('url = "http://127.0.0.1:1/"\n')
    said = _run(command, env)
    assert "flac=" in said, said
    assert ("flac=fits" in said) is room


@pytest.mark.parametrize("writer", ["single", "slide"])
def test_a_writer_is_ended_before_the_disk_goes_under_its_floor(tmp_path: Path, writer: str) -> None:
    commands = _commands(tmp_path, needKiB=1000, floorKiB=512000)
    env = _tools(tmp_path)
    buffer = tmp_path / "buffer"
    (buffer / "url-2.cfg").write_text('url = "http://127.0.0.1:1/"\n')
    out = buffer / "buffer-2.mp3"
    # The disk fills once the writer has written something.
    filler = subprocess.Popen(
        ["sh", "-c", 'while [ ! -s "$1" ]; do %s 0.05; done; echo 400000 > "$2"'
         % shutil.which("sleep"), "-", str(out), str(tmp_path / "avail")],
    )
    try:
        said = _run(commands[writer], env)
    finally:
        filler.kill()
        filler.wait()
    assert "__TS_LOW_DISK__" in said, said
    assert re.search(r"__TS_EXIT__ rc=\d+ bytes=[1-9]", said), said
    assert not list(buffer.glob("*.low")), "the guard's note was left behind"
    assert not (buffer / "writer-2.pid").exists()
