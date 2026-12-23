# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""The combined output comes down without getting louder, run as a shell.

What reaches a speaker is the group's level times its own, on a cubic curve, so
from a group at 15 % a speaker at 35 % has to stand at 6 % before anything else
reaches it. The commands are the engine's own, printed by one test of
tst_syncengine.qml and run here under sh. pactl is a stand-in that keeps every
level in a file and writes each call down in order; the shells get a PATH of two
folders made here, so nothing in this file can reach a sound server.
"""

import json
import os
import shutil
import subprocess
import threading
import time
from pathlib import Path

import pytest

# The module starts qmltestrunner once and each case starts a shell.
pytestmark = pytest.mark.slow

REPO = Path(__file__).resolve().parent.parent
QMLTESTRUNNER = os.environ.get("QMLTESTRUNNER", "/usr/lib/qt6/bin/qmltestrunner")
PRINTER = "SyncEngine::test_the_level_commands_go_out_as_the_stand_ins_read_them"
# What the commands and the stand-in call by name.
TOOLS = ("sh", "cat", "grep", "tr", "sleep", "timeout", "awk", "cut", "paste", "head", "wc", "mv")

GROUP = "onair_combined_7"
WIRED = "alsa_output.pci-0000_00_1f.3.analog-stereo"
BT = "bluez_output.AA_BB_CC_DD_EE_FF.1"
HEADSET = "alsa_output.usb-headset.analog-stereo"
# The order gives every sink its number, as pactl's short list would.
LEVELS = {"usb_dac": "35% 35%", WIRED: "35% 35%", BT: "40% 40%", HEADSET: "60% 60%", GROUP: "15% 15%"}

PACTL = r"""#!/bin/sh
# Sinks, modules, streams and levels are files. Every call is written down.
R=$ONAIR_RIG
echo "$*" >> "$R/calls.log"
key() { printf %s "$1" | tr -c 'A-Za-z0-9' '_'; }
vol="$R/vol-$(key "$2")"
case "$1" in
get-default-sink) cat "$R/default" ;;
set-default-sink)
    cut -f2 "$R/sinks" | grep -Fxq "$2" || exit 1
    echo "$2" > "$R/default" ;;
get-sink-volume)
    [ -e "$R/hang-$(key "$2")" ] && sleep 10
    [ -f "$vol" ] || { echo 'Failure: No such entity' >&2; exit 1; }
    line=Volume:
    for v in $(cat "$vol"); do line="$line ch: 1 / $v / -1.00 dB,"; done
    printf '%s\n        balance 0.00\n' "$line" ;;
set-sink-volume)
    [ -e "$R/hang-$(key "$2")" ] && sleep 10
    [ -f "$vol" ] && [ ! -e "$R/refuse-$(key "$2")" ] || { echo Failure >&2; exit 1; }
    n=$(wc -w < "$vol"); shift 2
    while [ $# -lt "$n" ]; do set -- "$@" "$1"; done
    echo "$*" > "$vol" ;;
list)
    case "$2 $3" in
    'short sinks') cat "$R/sinks" ;;
    'short modules') cat "$R/modules" ;;
    'sink-inputs ') cat "$R/inputs" ;;
    'clients ') cat "$R/clients" ;;
    esac ;;
unload-module)
    gone=$(awk -F'\t' -v id="$2" '$1 == id && $2 == "module-null-sink" { sub(/^sink_name=/, "", $3); print $3 }' "$R/modules")
    awk -F'\t' -v id="$2" '$1 != id' "$R/modules" > "$R/modules.new"; mv "$R/modules.new" "$R/modules"
    if [ -n "$gone" ]; then
        awk -F'\t' -v s="$gone" '$2 != s' "$R/sinks" > "$R/sinks.new"; mv "$R/sinks.new" "$R/sinks"
        # A default that dies with its sink is moved by the sound server.
        [ "$(cat "$R/default")" = "$gone" ] && head -n 1 "$R/sinks" | cut -f2 > "$R/default"
    fi ;;
esac
exit 0
"""


def _commands() -> dict:
    done = subprocess.run(
        [QMLTESTRUNNER, "-input", str(REPO / "tests" / "qml" / "tst_syncengine.qml"), PRINTER],
        capture_output=True,
        text=True,
        timeout=120,
        env=dict(os.environ, QT_QPA_PLATFORM="offscreen"),
    )
    for line in (done.stdout + done.stderr).splitlines():
        at = line.find("ONAIR_LEVEL_DRYRUN ")
        if at >= 0:
            return json.loads(line[at + len("ONAIR_LEVEL_DRYRUN ") :])
    raise AssertionError("the engine printed no commands:\n" + done.stdout[-3000:])


@pytest.fixture(scope="module")
def commands() -> dict:
    if not os.path.exists(QMLTESTRUNNER):
        pytest.skip("Qt 6 qmltestrunner is not installed")
    return _commands()


class Desk:
    """The group up over four speakers, as the engine's commands find it."""

    def __init__(self, tmp: Path, default: str = GROUP, levels: dict | None = None) -> None:
        self.rig = tmp / "rig"
        self.run_dir = tmp / "run o'neil"
        stubs = tmp / "stubs"
        tools = tmp / "tools"
        for d in (self.rig, self.run_dir, stubs, tools):
            d.mkdir(parents=True)
        for name in TOOLS:
            found = shutil.which(name)
            assert found, name
            (tools / name).symlink_to(found)
        (stubs / "pactl").write_text(PACTL)
        (stubs / "pactl").chmod(0o755)
        self.env = {
            "PATH": "%s:%s" % (stubs, tools),
            "ONAIR_RIG": str(self.rig),
            "HOME": str(self.rig),
            "XDG_RUNTIME_DIR": str(self.run_dir),
        }
        names = list(LEVELS)
        self.put("default", default + "\n")
        self.put("sinks", "".join("%d\t%s\tPipeWire\n" % (i, s) for i, s in enumerate(names)))
        self.put(
            "modules",
            "77\tmodule-null-sink\tsink_name=%s\n" % GROUP
            + "101\tmodule-loopback\tsource=%s.monitor sink=%s\n" % (GROUP, WIRED)
            + "102\tmodule-loopback\tsource=%s.monitor sink=%s\n" % (GROUP, BT),
        )
        self.put("inputs", "")
        self.put("clients", "")
        for sink, level in (LEVELS | (levels or {})).items():
            self.set_level(sink, level)

    def put(self, name: str, text: str) -> None:
        (self.rig / name).write_text(text)

    def _vol(self, sink: str) -> Path:
        return self.rig / ("vol-" + "".join(c if c.isascii() and c.isalnum() else "_" for c in sink))

    def set_level(self, sink: str, level: str) -> None:
        self._vol(sink).write_text(level + "\n")

    def level(self, sink: str) -> str:
        return self._vol(sink).read_text().strip()

    def flag(self, kind: str, sink: str) -> None:
        self.put(kind + "-" + self._vol(sink).name[4:], "")

    def stream(self, number: int, sink: str, pid: int, client: str = "n/a") -> None:
        at = list(LEVELS).index(sink)
        prop = "" if client != "n/a" else '\t\tapplication.process.id = "%d"\n' % pid
        self.put(
            "inputs",
            "Sink Input #%d\n\tOwner Module: n/a\n\tClient: %s\n\tSink: %d\n\tProperties:\n%s\n"
            % (number, client, at, prop),
        )
        if client != "n/a":
            self.put(
                "clients",
                'Client #%s\n\tDriver: PipeWire\n\tProperties:\n\t\tapplication.process.id = "%d"\n' % (client, pid),
            )

    def run(self, cmd: str) -> str:
        done = subprocess.run(["sh", "-c", cmd], env=self.env, capture_output=True, text=True, timeout=30)
        assert done.returncode == 0, done.stderr
        return done.stdout

    def calls(self) -> list[str]:
        log = self.rig / "calls.log"
        return log.read_text().splitlines() if log.exists() else []

    def writes(self) -> list[str]:
        """Every level that was set, in order."""
        return [c for c in self.calls() if c.startswith("set-sink-volume ")]

    def first(self, start: str) -> int:
        for i, call in enumerate(self.calls()):
            if call.startswith(start):
                return i
        raise AssertionError("never called: %s\n%s" % (start, "\n".join(self.calls())))


def turned_down_first(desk: Desk, sink: str) -> None:
    """The level is in place before the default or any stream can get there."""
    at = desk.first("set-sink-volume %s " % sink)
    assert at < desk.first("unload-module"), "the streams moved before the level was set"
    switches = [i for i, c in enumerate(desk.calls()) if c.startswith("set-default-sink ")]
    assert switches and at < switches[0], "the default moved before the level was set"


@pytest.mark.parametrize("road", ["off", "park"])
def test_the_speaker_is_turned_down_before_anything_reaches_it(commands: dict, tmp_path: Path, road: str) -> None:
    desk = Desk(tmp_path)
    said = desk.run(commands[road])
    assert desk.level("usb_dac") == "6% 6%", "15 % of 35 %, rounded up"
    turned_down_first(desk, "usb_dac")
    assert "HELD\tusb_dac\t35 35\t6 6\n" in said
    assert "MASTER 15\n" in said
    assert desk.level(WIRED) == "35% 35%" and desk.level(BT) == "40% 40%"
    assert "unload-module 102" in desk.calls()


def test_the_widgets_own_output_is_turned_down_too(commands: dict, tmp_path: Path) -> None:
    desk = Desk(tmp_path)
    desk.run(commands["pinned"])
    assert desk.level("usb_dac") == "6% 6%" and desk.level(HEADSET) == "9% 9%"
    turned_down_first(desk, "usb_dac")
    turned_down_first(desk, HEADSET)


def test_each_channel_keeps_its_balance(commands: dict, tmp_path: Path) -> None:
    desk = Desk(tmp_path, levels={"usb_dac": "70% 40%"})
    desk.run(commands["off"])
    assert desk.level("usb_dac") == "11% 6%"


@pytest.mark.parametrize("master, own, after", [("1%", "35%", "1%"), ("15%", "1%", "1%"), ("99%", "35%", "35%")])
def test_the_new_level_stays_between_one_and_a_hundred(
    commands: dict, tmp_path: Path, master: str, own: str, after: str
) -> None:
    desk = Desk(tmp_path, levels={GROUP: master, "usb_dac": own})
    desk.run(commands["off"])
    assert desk.level("usb_dac") == after


def test_a_group_at_full_level_changes_nothing(commands: dict, tmp_path: Path) -> None:
    desk = Desk(tmp_path, levels={GROUP: "100% 100%"})
    said = desk.run(commands["off"])
    assert desk.writes() == [] and "HELD" not in said
    assert "unload-module 77" in desk.calls()


def test_a_default_nobody_can_name_turns_the_members_down(commands: dict, tmp_path: Path) -> None:
    desk = Desk(tmp_path)
    desk.put("sinks", "".join("%d\t%s\tPipeWire\n" % (i, s) for i, s in enumerate(LEVELS) if s != "usb_dac"))
    (desk.rig / "vol-usb_dac").unlink()
    desk.run(commands["off"])
    assert desk.level(WIRED) == "6% 6%" and desk.level(BT) == "6% 6%"
    assert desk.level(HEADSET) == "60% 60%"


def test_a_speaker_that_cannot_be_read_does_not_keep_the_group_up(commands: dict, tmp_path: Path) -> None:
    desk = Desk(tmp_path, levels={GROUP: "15% 15%"})
    (desk.rig / "vol-usb_dac").unlink()
    desk.flag("hang", WIRED)
    began = time.monotonic()
    desk.run(commands["off"])
    assert time.monotonic() - began < 6, "off waited for a speaker that does not answer"
    assert "unload-module 77" in desk.calls()
    assert desk.first("unload-module 77") > desk.first("get-sink-volume")


def test_a_level_that_cannot_be_set_does_not_keep_the_group_up(commands: dict, tmp_path: Path) -> None:
    desk = Desk(tmp_path)
    desk.flag("refuse", "usb_dac")
    desk.run(commands["off"])
    assert desk.level("usb_dac") == "35% 35%"
    assert "unload-module 77" in desk.calls()
    assert (desk.rig / "default").read_text() == "usb_dac\n"


def test_a_speaker_that_hangs_does_not_keep_the_group_up(commands: dict, tmp_path: Path) -> None:
    desk = Desk(tmp_path)
    desk.flag("hang", "usb_dac")
    began = time.monotonic()
    desk.run(commands["off"])
    assert time.monotonic() - began < 6
    assert "unload-module 77" in desk.calls()


def test_a_ramp_is_not_the_listeners_level(commands: dict, tmp_path: Path) -> None:
    desk = Desk(tmp_path, levels={GROUP: "35% 35%"})
    said = desk.run(commands["ramping"])
    assert desk.level("usb_dac") == "6% 6%", "the remembered 15 %, not the ramp's 35 %"
    assert "MASTER" not in said


def test_a_parked_speaker_is_read_after_its_level_is_back(commands: dict, tmp_path: Path) -> None:
    # The check holds every speaker at its park until its own shell puts the
    # levels back and removes the file that says so.
    desk = Desk(tmp_path, levels={GROUP: "100% 100%", "usb_dac": "55% 55%"})
    park = desk.run_dir / "onair_park_7.sh"
    park.write_text("pactl set-sink-volume 'usb_dac' 35% 35%\n")

    def restore() -> None:
        time.sleep(0.4)
        desk.set_level("usb_dac", "35% 35%")
        park.unlink()

    back = threading.Thread(target=restore)
    back.start()
    desk.run(commands["checking"])
    back.join()
    assert desk.level("usb_dac") == "6% 6%"


def test_a_second_switch_off_does_not_turn_down_twice(commands: dict, tmp_path: Path) -> None:
    desk = Desk(tmp_path, levels={"usb_dac": "6% 6%"})
    said = desk.run(commands["again"])
    assert desk.level("usb_dac") == "6% 6%" and desk.writes() == []
    assert "HELD" not in said


def test_the_logout_teardown_touches_no_level(commands: dict, tmp_path: Path) -> None:
    desk = Desk(tmp_path)
    desk.run(commands["logout"])
    assert desk.writes() == []
    assert "unload-module 77" in desk.calls()


# ── the panel restart ────────────────────────────────────────────────────


def test_a_restart_turns_the_old_outputs_down_before_the_sweep(commands: dict, tmp_path: Path) -> None:
    desk = Desk(tmp_path)
    said = desk.run(commands["restart"])
    assert desk.level("usb_dac") == "6% 6%" and desk.level(HEADSET) == "9% 9%"
    turned_down_first(desk, "usb_dac")
    turned_down_first(desk, HEADSET)
    assert "HELD\tusb_dac\t35 35\t6 6\n" in said
    assert "HELD\t%s\t60 60\t9 9\n" % HEADSET in said
    assert (desk.rig / "default").read_text() == "usb_dac\n"
    assert "unload-module 77" in desk.calls()


def test_a_second_restart_does_not_turn_down_twice(commands: dict, tmp_path: Path) -> None:
    desk = Desk(tmp_path, levels={"usb_dac": "6% 6%"})
    said = desk.run(commands["restartAgain"])
    assert desk.level("usb_dac") == "6% 6%" and desk.level(HEADSET) == "9% 9%"
    assert "usb_dac\t6 6\t" not in said


def test_a_group_level_never_read_keeps_the_old_restart(commands: dict, tmp_path: Path) -> None:
    desk = Desk(tmp_path)
    desk.run(commands["restartUnread"])
    assert desk.level("usb_dac") == "75% 75%"
    assert (desk.rig / "default").read_text() == "usb_dac\n"


def test_a_restart_over_somebody_elses_default_changes_nothing(commands: dict, tmp_path: Path) -> None:
    desk = Desk(tmp_path, default=WIRED)
    desk.run(commands["restart"])
    assert desk.writes() == []
    assert (desk.rig / "default").read_text() == WIRED + "\n"


# ── the alarm with no group ──────────────────────────────────────────────


@pytest.mark.parametrize("road", ["off", "park"])
def test_the_speaker_is_up_for_the_alarm_and_down_again_after_it(commands: dict, tmp_path: Path, road: str) -> None:
    desk = Desk(tmp_path)
    desk.run(commands[road])
    assert desk.level("usb_dac") == "6% 6%"
    desk.run(commands["ring"])
    assert desk.level("usb_dac") == "35% 35%"
    desk.run(commands["ring"])  # looked at again
    assert desk.level("usb_dac") == "35% 35%"
    desk.run(commands["hush"])
    assert desk.level("usb_dac") == "6% 6%"


@pytest.mark.parametrize("when", ["before", "during"])
def test_the_alarm_keeps_a_level_the_listener_set(commands: dict, tmp_path: Path, when: str) -> None:
    desk = Desk(tmp_path, levels={"usb_dac": "20% 20%" if when == "before" else "6% 6%"})
    desk.run(commands["ring"])
    desk.set_level("usb_dac", "20% 20%")
    desk.run(commands["hush"])
    assert desk.level("usb_dac") == "20% 20%"
    assert len(desk.writes()) == (when == "during")


def test_a_speaker_that_is_away_is_left_out_of_the_alarm(commands: dict, tmp_path: Path) -> None:
    desk = Desk(tmp_path)
    (desk.rig / "vol-usb_dac").unlink()
    desk.run(commands["ring"])
    desk.run(commands["hush"])
    assert desk.writes() == []


# ── the next switch on ───────────────────────────────────────────────────


def test_the_level_goes_back_where_it_was_left(commands: dict, tmp_path: Path) -> None:
    desk = Desk(tmp_path, levels={"usb_dac": "6% 6%"})
    said = desk.run(commands["give"])
    assert desk.level("usb_dac") == "35% 35%"
    assert said == "FREED\tusb_dac\n"


def test_a_level_the_listener_changed_stays(commands: dict, tmp_path: Path) -> None:
    desk = Desk(tmp_path, levels={"usb_dac": "20% 20%"})
    said = desk.run(commands["give"])
    assert desk.level("usb_dac") == "20% 20%" and desk.writes() == []
    assert said == "MOVED\tusb_dac\n"


def test_a_speaker_that_is_away_is_kept_for_later(commands: dict, tmp_path: Path) -> None:
    desk = Desk(tmp_path)
    (desk.rig / "vol-usb_dac").unlink()
    assert desk.run(commands["give"]) == "" and desk.writes() == []


def test_a_speaker_the_default_still_plays_into_is_kept_down(commands: dict, tmp_path: Path) -> None:
    desk = Desk(tmp_path, default="usb_dac", levels={"usb_dac": "6% 6%"})
    assert desk.run(commands["give"]) == "" and desk.writes() == []


@pytest.mark.parametrize("client", ["n/a", "30"])
def test_the_widgets_own_stream_joins_the_group_first(commands: dict, tmp_path: Path, client: str) -> None:
    # A paused player keeps its stream where it was; the level may only come
    # back once it is in the group.
    desk = Desk(tmp_path, levels={"usb_dac": "6% 6%"})
    desk.stream(5, "usb_dac", os.getpid(), client)
    said = desk.run(commands["give"])
    assert desk.first("move-sink-input 5 %s" % GROUP) < desk.first("set-sink-volume usb_dac")
    assert said == "FREED\tusb_dac\n"


def test_a_widget_playing_straight_into_the_speaker_keeps_it_down(commands: dict, tmp_path: Path) -> None:
    desk = Desk(tmp_path, levels={"usb_dac": "6% 6%"})
    desk.stream(5, "usb_dac", os.getpid())
    assert desk.run(commands["givePinned"]) == ""
    assert desk.writes() == [] and not [c for c in desk.calls() if c.startswith("move-sink-input")]


def test_another_programs_stream_does_not_hold_the_level_back(commands: dict, tmp_path: Path) -> None:
    desk = Desk(tmp_path, levels={"usb_dac": "6% 6%"})
    desk.stream(5, "usb_dac", os.getpid() + 1)
    assert desk.run(commands["give"]) == "FREED\tusb_dac\n"


def test_nothing_is_given_back_after_a_switch_off(commands: dict, tmp_path: Path) -> None:
    desk = Desk(tmp_path, levels={"usb_dac": "6% 6%"})
    (desk.run_dir / "onair_level_7.off").write_text("%d\n" % (time.time() * 1000 + 60000))
    assert desk.run(commands["give"]) == "" and desk.writes() == []


def test_nothing_is_given_back_while_the_speakers_are_parked(commands: dict, tmp_path: Path) -> None:
    desk = Desk(tmp_path, levels={"usb_dac": "6% 6%"})
    (desk.run_dir / "onair_park_7.sh").write_text("")
    assert desk.run(commands["give"]) == "" and desk.writes() == []
