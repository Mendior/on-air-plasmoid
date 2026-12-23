# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""`doctor` tells a panel that runs the installed QML from one that does not.

It compared the newest install with the wall-clock stamp of the journal line
"[ARP] widget loaded". On 2026-12-14 the work machine booted with local time
in the RTC, two hours fast, and timesyncd set the clock right 35 s later,
after the widget had loaded. The journal says 21:44:39 for a load at
19:44:39, and an install written at 21:19 without any restart was reported
as running. The shell's age from ps is counted on the boot clock, which
neither that step nor a suspend bends.

systemctl, journalctl, ps and date are stand-ins on PATH. They answer only
what doctor asks about the panel and hand everything else to the real tool,
so the rest of doctor runs as it does on any machine.
"""

import os
import shlex
import shutil
import subprocess
import time
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
DEV = REPO / "scripts" / "dev.sh"
PID = "4242"

pytestmark = pytest.mark.skipif(shutil.which("bash") is None, reason="dev.sh is a bash script")

# Answers come from files in $FAKE_DIR. A missing file is a tool that failed,
# which is what ps does for a pid that has gone and journalctl for a boot it
# has no record of. journalctl takes -b in any of its spellings as "this boot
# only". date answers +%s from a file only when a test pins the clock.
STANDINS = {
    "systemctl": 'case " $* " in *" ExecMainPID "*) exec cat "$FAKE_DIR/pid" ;; esac\n',
    "ps": 'case " $* " in *" etimes= "*) exec cat "$FAKE_DIR/age" ;; esac\n',
    "journalctl": (
        'case " $* " in *" _PID="*)\n'
        '  case " $* " in *" -b "*|*" -b0 "*|*" --boot "*|*" --boot=0 "*) exec cat "$FAKE_DIR/this-boot" ;; esac\n'
        '  exec cat "$FAKE_DIR/older-boots" "$FAKE_DIR/this-boot" ;;\n'
        "esac\n"
    ),
    "date": 'case " $* " in *" +%s "*) [ -e "$FAKE_DIR/now" ] && exec cat "$FAKE_DIR/now" ;; esac\n',
}


def _loaded(at: float) -> str:
    return f"{at:.6f} host plasmashell[{PID}]: [ARP] widget loaded\n"


def _clock(second: int) -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(second))


def _panel(
    tmp_path: Path,
    *,
    age: str | None,
    this_boot: str | None = "",
    older_boots: str = "",
    clock: int | None = None,
) -> tuple[str, int]:
    """Write an install tree now and run doctor on it.

    Returns the panel line and the second the tree was written in. With
    clock, doctor's "now" is that many seconds after that second.
    """
    inst = tmp_path / "io.github.mendior.onair"
    qml = inst / "contents" / "ui" / "main.qml"
    qml.parent.mkdir(parents=True)
    qml.write_text("import QtQuick\nItem {}\n", encoding="utf-8")
    written = int(qml.stat().st_ctime)
    fake = tmp_path / "fake"
    fake.mkdir()
    answers = {"pid": PID + "\n", "older-boots": older_boots}
    if age is not None:
        answers["age"] = age + "\n"
    if this_boot is not None:
        answers["this-boot"] = this_boot
    if clock is not None:
        answers["now"] = f"{written + clock}\n"
    for name, text in answers.items():
        (fake / name).write_text(text, encoding="utf-8")
    bindir = tmp_path / "bin"
    bindir.mkdir()
    for name, script in STANDINS.items():
        real = shutil.which(name)
        rest = f'exec {shlex.quote(real)} "$@"\n' if real else "exit 1\n"
        (bindir / name).write_text("#!/usr/bin/env bash\n" + script + rest, encoding="utf-8")
        (bindir / name).chmod(0o755)
    env = {**os.environ, "INSTALL_DIR": str(inst), "FAKE_DIR": str(fake), "PATH": f"{bindir}:{os.environ['PATH']}"}
    run = subprocess.run(["bash", str(DEV), "doctor"], capture_output=True, text=True, timeout=180, check=False, env=env)
    lines = [line for line in run.stdout.splitlines() if line.startswith("panel   :")]
    assert len(lines) == 1, run.stdout + run.stderr
    return lines[0], written


@pytest.mark.parametrize("age", ["3600", "9999999999", "0999"])
def test_a_shell_older_than_the_install_is_stale_whatever_the_journal_clock_says(tmp_path, age):
    # The journal stamped the load two hours from now, as it did on
    # 2026-12-14. Ten nines is the longest age doctor still believes. ps does
    # not pad with zeros, but a leading one must not turn the number octal.
    said, _ = _panel(tmp_path, age=age, this_boot=_loaded(time.time() + 7200))
    assert said.startswith("panel   : STALE — installed at "), said


def test_a_shell_started_after_the_install_runs_it(tmp_path):
    # ps pads its number on the left.
    said, _ = _panel(tmp_path, age="      0", this_boot=_loaded(time.time()))
    assert said.startswith("panel   : running the installed QML (shell started "), said


def test_a_restart_in_the_same_second_as_the_install_is_not_a_false_alarm(tmp_path):
    # `install && restart` can land in one second. Both clocks count whole
    # seconds, so the same second has to read as running.
    said, written = _panel(tmp_path, age="5", clock=5, this_boot=_loaded(time.time()))
    assert said == f"panel   : running the installed QML (shell started {_clock(written)}, newest install {_clock(written)})"


def test_a_shell_started_a_second_before_the_install_is_stale(tmp_path):
    said, written = _panel(tmp_path, age="6", clock=5, this_boot=_loaded(time.time()))
    assert said == (
        f"panel   : STALE — installed at {_clock(written)} but the panel's shell started at "
        f"{_clock(written - 1)}; run: scripts/dev.sh restart"
    )


@pytest.mark.parametrize("this_boot", ["", None])
def test_without_a_load_in_this_boot_doctor_cannot_tell(tmp_path, this_boot):
    # Early in boot plasmashell gets much the same pid every time, so an older
    # boot's line proves nothing. None is a journalctl that fails outright,
    # which -b 0 does for a boot the journal has no record of.
    said, _ = _panel(tmp_path, age="0", this_boot=this_boot, older_boots=_loaded(time.time()))
    assert said.startswith(f"panel   : no '[ARP] widget loaded' from pid {PID} in this boot"), said


@pytest.mark.parametrize("age", [None, "", "abc", "12:30", "18446744073709551615"])
def test_a_shell_whose_age_ps_cannot_give_is_cannot_tell(tmp_path, age):
    # 12:30 is what etime (no s) prints. 2^64-1 wraps round to -1 in bash
    # arithmetic, which would make the shell start a second from now.
    said, _ = _panel(tmp_path, age=age, this_boot=_loaded(time.time()))
    assert said == f"panel   : cannot tell when pid {PID} started — ps gave no usable age", said
