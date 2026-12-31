# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""A widget taken off the panel and put back finds what it left, and takes nobody else's.

It gets a new number then, so its old hidden folders belong to a number no
panel has. Another On Air may be recording right now under a number of its
own, in this session or in another user's, and must never lose its file.
"""

import os
import subprocess
import sys
import time
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from test_recording_recovery import Session, _running_with, _until
from test_recovery_length import MKA_AAC, _claims, _path_of, _piped

pytestmark = pytest.mark.slow

HOUR = 3600
NAME = "REC Beta FM 2026-01-02 03.04.05.006-70"


@pytest.fixture
def session(tmp_path: Path) -> Iterator[Session]:
    made = Session(tmp_path, "http://127.0.0.1:9/live.mp3")
    try:
        yield made
    finally:
        made.close()


class Left:
    """Widget 70's folder of an interrupted recording, begun and last written hours ago."""

    def __init__(self, session: Session, begun: float = 25, written: float = 25, ext: str = "mp3",
                 audio: bytes = b"sound" * 1000, widget: str = "70") -> None:
        ms = session.born - int(begun * HOUR * 1000)
        self.folder = session.out / f".onair-{widget}-3.{ms}"
        self.folder.mkdir(parents=True)
        self.audio = self.folder / f"audio.{ext}"
        self.audio.write_bytes(audio)
        then = time.time() - written * HOUR
        os.utime(self.audio, (then, then))
        self.name_file = self.folder.with_name(self.folder.name + ".name")
        self.name_file.write_text(NAME + "\n")
        self.track_part = session.run / f"arp-rec-url-{widget}-tracks-3.{ms}"
        self.out = session.out / f"{NAME}.{ext}"
        self.ms = ms

    def untouched(self) -> bool:
        return self.folder.is_dir() and self.audio.exists() and self.name_file.exists()


def test_a_removed_widgets_recording_comes_back_after_a_day(session: Session) -> None:
    left = Left(session)
    left.track_part.write_text("[0:00] a - b\n")
    session.start()
    assert session.visible() == [NAME + ".mp3", NAME + ".tracks.txt"]
    assert (session.out / (NAME + ".tracks.txt")).read_text() == "[0:00] a - b\n"
    assert session.hidden() == []


@pytest.mark.parametrize(
    ("begun", "written"),
    [(1, 1), (25, 1), (1, 25), (23, 25), (23.5, 25), (25, 23)],
    ids=["an hour old", "written an hour ago", "begun an hour ago",
         "begun 23 hours ago", "begun 23 and a half hours ago", "written 23 hours ago"],
)
def test_another_widgets_folder_younger_than_a_day_is_left(session: Session, begun: float, written: float) -> None:
    left = Left(session, begun, written)
    session.start()
    assert session.visible() == []
    assert left.untouched()


def test_another_widgets_folder_with_a_live_writer_is_left_at_once(session: Session) -> None:
    left = Left(session)
    with subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)", str(left.audio)]) as writer:
        try:
            assert _until(lambda: writer.pid in _running_with(left.audio))
            waited = session.start()
        finally:
            writer.kill()
    assert waited < 4, waited
    assert session.visible() == []
    assert left.untouched()


def test_a_link_in_another_widgets_shape_is_not_followed(session: Session, tmp_path: Path) -> None:
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    (elsewhere / "audio.mp3").write_bytes(b"sound" * 1000)
    then = time.time() - 25 * HOUR
    os.utime(elsewhere / "audio.mp3", (then, then))
    session.out.mkdir()
    (session.out / f".onair-70-3.{session.born - 25 * HOUR * 1000}").symlink_to(elsewhere)
    session.start()
    assert session.visible() == []
    assert (elsewhere / "audio.mp3").exists()


def test_a_folder_of_another_users_files_is_left(session: Session, tmp_path: Path) -> None:
    # Nobody can give a file away without being root, so the answer to "who
    # am I" is what changes: every file here then belongs to somebody else.
    left = Left(session)
    session.env["PATH"] = _path_of(tmp_path, {"id": "echo 4242\n"})
    session.start()
    assert session.visible() == []
    assert left.untouched()


def test_a_folder_without_a_name_is_dated_and_numbered_by_its_own_widget(session: Session) -> None:
    left = Left(session)
    left.name_file.unlink()
    session.start()
    when = datetime.fromtimestamp(left.ms // 1000, ZoneInfo("Europe/Tallinn"))
    name = f"REC Radio {when:%Y-%m-%d %H.%M.%S}.{left.ms % 1000:03d}-70.mp3"
    assert session.visible() == [name]


@pytest.mark.parametrize("widget", ["7", "70"], ids=["its own", "another widget's"])
def test_two_panels_coming_up_together_save_a_folder_once(session: Session, tmp_path: Path, widget: str) -> None:
    data = _piped(*MKA_AAC)
    left = Left(session, ext="mka", audio=data[: len(data) - 700], widget=widget)
    asked = tmp_path / "asked"
    # The first start is held where no process names the folder, so nothing
    # but the lock can tell the second one that it is taken.
    held = 'echo x >> ' + str(asked) + '; sleep 1\nexec "$REAL" "$@"\n'
    session.env["PATH"] = _path_of(tmp_path, {"awk": held})
    session.say("start")
    first = session.shell("recover")
    assert _until(asked.exists)
    session.say("start")
    second = session.shell("recover")
    for proc in (second, first):
        out, err = proc.communicate(timeout=30)
        assert proc.returncode == 0 and err == "", (proc.returncode, out, err)
    assert asked.read_text() == "x\n", "the second panel rewrote the file as well"
    assert session.visible() == [NAME + ".mka"]
    assert _claims(left.out.with_suffix(".mka")) == pytest.approx(20, abs=0.5)
    assert session.hidden() == []


def test_the_owner_leaves_the_list_for_the_widget_that_has_the_lock(
    session: Session, tmp_path: Path
) -> None:
    left = Left(session, widget="7")
    left.track_part.write_text("[0:00] Before\n")
    address = session.run / f"arp-rec-url-7-3.{left.ms}"
    address.write_text("http://127.0.0.1:9/live.mp3")
    other = session._commands("http://127.0.0.1:9/live.mp3", "Other", "42")
    session.cmd["other"] = other["recover"]
    # Widget 42 holds the folder lock but has yet to check for a live writer.
    hold = ': > "$0.ready"\nwhile [ ! -e "$0.go" ]; do sleep 0.02; done\nexec "$REAL" "$@"\n'
    session.env["PATH"] = _path_of(tmp_path, {"grep": hold})
    first = session.shell("other")
    assert _until((tmp_path / "bin/grep.ready").exists)
    session.env["PATH"] = os.environ["PATH"]
    session.start()
    assert not address.exists()
    (tmp_path / "bin/grep.go").touch()
    _, err = first.communicate(timeout=10)
    assert first.returncode == 0 and not err, err
    assert left.out.exists()
    assert left.out.with_suffix(".tracks.txt").is_file(), "the owner swept the list before its turn"
    assert left.out.with_suffix(".tracks.txt").read_text() == "[0:00] Before\n"
    assert list(session.run.iterdir()) == []


def test_two_folders_of_one_name_both_come_back(session: Session) -> None:
    Left(session, widget="70", audio=b"first" * 1000)
    Left(session, widget="71", audio=b"second" * 1000, begun=26)
    first, second = session.shell("recover"), session.shell("recover")
    for proc in (first, second):
        # A folder the other one has just removed may be said on stderr.
        _out, err = proc.communicate(timeout=30)
        assert proc.returncode == 0, err
    assert session.visible() == [NAME + " (2).mp3", NAME + ".mp3"]
    assert sorted((session.out / name).read_bytes() for name in session.visible()) == [b"first" * 1000, b"second" * 1000]


def test_without_flock_only_a_widgets_own_folders_are_taken(session: Session, tmp_path: Path) -> None:
    other = Left(session)
    session.leftover()
    session.env["PATH"] = _path_of(tmp_path, {}, without=("flock",))
    session.start()
    assert session.visible() == [session.output.name]
    assert other.untouched()
