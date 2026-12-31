# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""A recovered recording says how long it is, and is never worse than what was found.

A recording cut off by a power cut keeps the header it was begun with: three
hours, or no length at all. A file written into a pipe is left the same way
(measured on FFmpeg 9.1 against killed recordings), so the tests write one
and cut it inside its last packet. The commands are the engine's own, run by
test_recording_recovery's stand-in for the next panel.
"""

import os
import shutil
import signal
import struct
import subprocess
import time
from collections.abc import Iterator
from pathlib import Path

import pytest
from test_recording_recovery import Session, _listing, _numbered, _until

pytestmark = pytest.mark.slow

SOURCE = "anoisesrc=d=6:c=pink:r=44100:a=0.4[a];anullsrc=r=44100:d=14[b];[b][a]concat=v=0:a=1[out]"


def _ffmpeg(*args: str, **kwargs: object) -> bytes:
    return subprocess.run(["ffmpeg", "-nostdin", "-v", "error", *args], check=True, capture_output=True,
                          timeout=60).stdout


def _piped(*codec: str, seconds: int = 0) -> bytes:
    """Twenty seconds in one container, or fewer, as a recording that never got finished holds them."""
    cut = ("-t", str(seconds)) if seconds else ()
    tags = ("-metadata", "title=REC Alpha FM", "-metadata", "artist=Alpha FM")
    return _ffmpeg("-f", "lavfi", "-i", SOURCE, "-ac", "2", *cut, *codec[:-2], *tags, *codec[-2:], "pipe:1")


def _claims(path: Path) -> float | None:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                          str(path)], capture_output=True, text=True, timeout=30).stdout.strip()
    return None if out in ("", "N/A") else float(out)


def _named(path: Path) -> list[str]:
    """The title and artist in the file, wherever its container keeps them."""
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format_tags=title,artist:stream_tags=title,artist",
                          "-of", "default=nw=1:nk=1", str(path)], capture_output=True, text=True, timeout=30).stdout
    return sorted(out.split("\n"))


def _heard(path: Path) -> bytes:
    """The audio a player gets out of the file."""
    return subprocess.run(["ffmpeg", "-nostdin", "-v", "quiet", "-i", str(path), "-f", "s16le", "-ar", "44100",
                           "-ac", "2", "-"], capture_output=True, timeout=60).stdout


def _seconds(pcm: bytes) -> float:
    return len(pcm) / (44100 * 4)


def _complaints(path: Path) -> str:
    """What a player finds wrong while it plays the file to its end."""
    return subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-i", str(path), "-f", "null", "-"],
                          capture_output=True, text=True, timeout=60).stderr


MKA_AAC = ("-c:a", "aac", "-t", "10800", "-f", "matroska")
CUT_OFF = {
    "mka aac claiming three hours": ("mka", MKA_AAC),
    "mka flac claiming three hours": ("mka", ("-c:a", "flac", "-t", "10800", "-f", "matroska")),
    "mka opus without a length": ("mka", ("-c:a", "libopus", "-f", "matroska")),
    "flac without a length": ("flac", ("-c:a", "flac", "-f", "flac")),
    "ogg flac without a length": ("ogg", ("-c:a", "flac", "-f", "ogg")),
    "mp3 the recorder encoded": ("mp3", ("-c:a", "libmp3lame", "-q:a", "0", "-f", "mp3")),
}


@pytest.fixture
def session(tmp_path: Path) -> Iterator[Session]:
    made = Session(tmp_path, "http://127.0.0.1:9/live.mp3")
    try:
        yield made
    finally:
        made.close()


def _left(session: Session, ext: str, data: bytes) -> tuple[Path, Path]:
    """The recording a dead panel left in this container: where it is and where it goes."""
    session.folder.mkdir(parents=True)
    audio = session.folder / f"audio.{ext}"
    audio.write_bytes(data)
    session.name_file.write_text(session.output.stem + "\n")
    session.track_part.write_text("[0:00] a - b\n")
    return audio, session.output.with_suffix("." + ext)


def _came_back(session: Session, out: Path) -> None:
    assert session.visible() == sorted([out.name, session.output.stem + ".tracks.txt"])
    assert session.hidden() == []


def _check_cut_file_came_back_right(session: Session, out: Path, before: bytes, length: float) -> None:
    _came_back(session, out)
    after = _heard(out)
    # A finished MP3 says where its audio starts, and FFmpeg skips the 529
    # samples the decoder warms up with, as in any MP3 the recorder finished.
    kept = (before, before[529 * 4:]) if out.suffix == ".mp3" else (before,)
    assert after in kept, f"{_seconds(after)} s of the {_seconds(before)} s left"
    claim = _claims(out)
    assert claim is not None and claim == pytest.approx(length, abs=0.5), claim


@pytest.mark.parametrize("name", CUT_OFF)
def test_a_recovered_recording_says_how_long_it_is(session: Session, name: str) -> None:
    ext, codec = CUT_OFF[name]
    data = _piped(*codec)
    audio, out = _left(session, ext, data[: len(data) - 700])
    before = _heard(audio)
    assert _seconds(before) > 15, "the cut was to leave most of it"
    named = _named(audio)
    assert "REC Alpha FM" in named and "Alpha FM" in named
    session.start()
    _check_cut_file_came_back_right(session, out, before, _seconds(before))
    assert _named(out) == named
    if ext in ("flac", "ogg"):
        assert _complaints(out) == "", "the torn frame at the end stayed"


def test_a_wav_cut_off_gets_the_sizes_in_its_header(session: Session) -> None:
    data = _piped("-c:a", "pcm_s16le", "-f", "wav")
    audio, out = _left(session, "wav", data[: len(data) - 701])
    before = _heard(audio)
    assert data[4:8] == b"\xff\xff\xff\xff", "the sizes were to be left unset"
    session.start()
    _came_back(session, out)
    assert _heard(out) == before
    written = out.read_bytes()
    assert struct.unpack("<I", written[4:8])[0] == len(written) - 8
    data_at = written.index(b"data")
    # A chunk of an odd size is padded by one byte that is not counted.
    assert len(written) - data_at - 8 - struct.unpack("<I", written[data_at + 4 : data_at + 8])[0] in (0, 1)


def test_a_flac_that_kept_the_stations_total_is_counted_again(session: Session, tmp_path: Path) -> None:
    whole = tmp_path / "whole.flac"
    _ffmpeg("-f", "lavfi", "-i", SOURCE, "-ac", "2", "-c:a", "flac", str(whole))
    data = whole.read_bytes()
    audio, out = _left(session, "flac", data[: len(data) * 3 // 4])
    before = _heard(audio)
    assert _claims(audio) == pytest.approx(20, abs=0.1) and _seconds(before) < 19
    session.start()
    _check_cut_file_came_back_right(session, out, before, _seconds(before))
    assert _complaints(out) == "", "the torn frame at the end stayed"


def test_an_ogg_flac_whose_last_page_ends_in_zeros_gets_its_length(session: Session) -> None:
    # The file kept its length, and the blocks that never reached the disk read as zeros.
    data = _piped("-c:a", "flac", "-f", "ogg")
    audio, out = _left(session, "ogg", data[: len(data) - 700] + bytes(8192))
    before = _heard(audio)
    assert _seconds(before) > 15
    session.start()
    _check_cut_file_came_back_right(session, out, before, _seconds(before))
    assert _complaints(out) == "", "the damaged page at the end stayed"


def test_a_nonzero_byte_after_a_damaged_ogg_page_rules_out_an_empty_tail(session: Session) -> None:
    # Even a single byte past a block of zeros can belong to a later page.
    data = _piped("-c:a", "flac", "-f", "ogg")[:-700] + bytes(8192) + b"X"
    _, out = _left(session, "ogg", data)
    session.start()
    assert out.read_bytes() == data


def test_an_ogg_flac_chain_cut_in_its_second_song_comes_back_as_one(session: Session) -> None:
    first = _piped("-c:a", "flac", "-f", "ogg", seconds=8)
    second = _piped("-c:a", "flac", "-f", "ogg", seconds=8)
    audio, out = _left(session, "ogg", first + second[: len(second) * 3 // 4])
    before = _heard(audio)
    assert 12 < _seconds(before) < 16
    session.start()
    _check_cut_file_came_back_right(session, out, before, _seconds(before))


WHOLE = {
    "a finished mka": ("mka", ("-c:a", "aac")),
    "an mp3 at one rate": ("mp3", ("-c:a", "libmp3lame", "-b:a", "128k", "-f", "mp3")),
    "ogg vorbis": ("ogg", ("-c:a", "libvorbis", "-f", "ogg")),
    "opus": ("opus", ("-c:a", "libopus", "-f", "opus")),
    "aac": ("aac", ("-c:a", "aac", "-f", "adts")),
}


@pytest.mark.parametrize("name", WHOLE)
def test_a_file_whose_header_is_right_is_left_as_it_is(session: Session, tmp_path: Path, name: str) -> None:
    ext, codec = WHOLE[name]
    if ext == "mka":
        whole = tmp_path / "whole.mka"
        _ffmpeg("-f", "lavfi", "-i", SOURCE, "-ac", "2", *codec, str(whole))
        data = whole.read_bytes()
    else:
        data = _piped(*codec)
    _left(session, ext, data)
    out = session.output.with_suffix("." + ext)
    session.start()
    _came_back(session, out)
    assert out.read_bytes() == data


def _path_of(tmp_path: Path, stubs: dict[str, str], without: tuple[str, ...] = ()) -> str:
    """A PATH of the tools the start needs, some of them replaced or missing."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    tools = ("sh", "cat", "grep", "awk", "date", "mv", "rm", "rmdir", "sleep", "id", "find", "flock", "nice",
             "timeout", "sync", "touch", "truncate", "python3", "ffmpeg", "ffprobe")
    for tool in tools:
        found = shutil.which(tool)
        assert found, tool
        if tool not in without and tool not in stubs:
            (bin_dir / tool).symlink_to(found)
    for name, body in stubs.items():
        stub = bin_dir / name
        stub.write_text("#!/bin/sh\nREAL=" + str(shutil.which(name)) + "\n" + body)
        stub.chmod(0o755)
    return str(bin_dir)


# The stand-ins act when the recorder asks for the copy, the file named fixed.
_COPYING = 'for last; do :; done\ncase $last in */fixed.*) : > "$0.used";; *) exec "$REAL" "$@";; esac\n'
BROKEN = {
    "ffmpeg is not installed": ({}, ("ffmpeg", "ffprobe")),
    "ffmpeg ends with an error": ({"ffmpeg": _COPYING + '"$REAL" "$@"; exit 1\n'}, ()),
    "the disk fills up": (
        {"ffmpeg": _COPYING + 'printf "half a file" > "$last"; echo "No space left on device" >&2; exit 228\n'},
        (),
    ),
    "the copy comes out short": ({"ffmpeg": _COPYING + '"$REAL" "$@"; truncate -s -40000 "$last"; exit 0\n'}, ()),
    "it takes too long": (
        {"ffmpeg": _COPYING + "exec sleep 30\n", "timeout": 'shift; exec "$REAL" 1 "$@"\n'},
        (),
    ),
}


@pytest.mark.parametrize("name", BROKEN)
def test_the_file_found_is_what_is_saved_when_no_better_one_can_be_made(
    session: Session, tmp_path: Path, name: str
) -> None:
    stubs, without = BROKEN[name]
    data = _piped(*MKA_AAC)
    _audio, out = _left(session, "mka", data[: len(data) - 700])
    session.env["PATH"] = _path_of(tmp_path, stubs, without)
    session.start()
    _came_back(session, out)
    assert out.read_bytes() == data[: len(data) - 700]
    assert "ffmpeg" not in stubs or (tmp_path / "bin" / "ffmpeg.used").exists(), "the copy was never asked for"


@pytest.mark.parametrize("widget", ["42", "7"], ids=["removed widget", "same widget"])
def test_a_recording_started_during_recovery_leaves_each_list_with_its_audio(
    session: Session, tmp_path: Path, widget: str
) -> None:
    session.leftover(tracks="[0:00] Alpha - First song\n[3:41] Alpha - Second song\n")
    # Both recordings were the first of their session. The older one sorts first.
    token = f"1.{session.born - 26 * 3600000}"
    folder = session.planted(f".onair-{widget}-{token}", "audio.mka")
    audio = folder / "audio.mka"
    audio.write_bytes(_piped(*MKA_AAC)[:-700])
    then = time.time() - 26 * 3600
    os.utime(audio, (then, then))
    folder.with_name(folder.name + ".name").write_text("REC Before\n")
    (session.run / f"arp-rec-url-{widget}-tracks-{token}").write_text("[0:00] Before\n")
    # Hold the first rewrite until the new address is on disk.
    hold = 'while [ ! -e "$0.go" ]; do sleep 0.02; done\nexec "$REAL" "$@"\n'
    session.env["PATH"] = _path_of(tmp_path, {"ffmpeg": _COPYING + hold})
    session.say("start")
    recovery = session.shell("recover")
    assert _until((tmp_path / "bin/ffmpeg.used").exists)
    assert "__REC_URL_OK__" in session.say("resume")
    (tmp_path / "bin/ffmpeg.go").touch()
    _, err = recovery.communicate(timeout=15)
    assert recovery.returncode == 0 and not err, err
    assert (session.out / "REC Before.mka").is_file()
    assert (session.out / "REC Before.tracks.txt").read_text() == "[0:00] Before\n"
    assert session.output.read_bytes() == b"sound" * 1000
    assert session.tracks.is_file(), "the recording came back without its track list"
    assert session.tracks.read_text() == "[0:00] Alpha - First song\n[3:41] Alpha - Second song\n"
    assert list(session.run.iterdir()) == [Path(session.cmd["address"])]


def test_the_schedule_can_resume_before_a_slow_rewrite(session: Session, tmp_path: Path) -> None:
    _left(session, "mka", _piped(*MKA_AAC)[:-700])
    session.env["PATH"] = _path_of(tmp_path, {"ffmpeg": _COPYING + 'sleep 2\nexec "$REAL" "$@"\n'})
    began = time.monotonic()
    session.say("start")
    assert time.monotonic() - began < 1, "the schedule waited for the old recording"
    assert session.track_part.exists()
    assert "__REC_URL_OK__" in session.say("resume")
    session.say("recover")
    assert (tmp_path / "bin/ffmpeg.used").exists()
    assert session.tracks.read_text() == "[0:00] a - b\n"
    assert list(session.run.iterdir()) == [Path(session.cmd["address"])]


def test_a_resumed_programme_keeps_the_earlier_part_under_a_free_name(session: Session) -> None:
    session.leftover(audio=b"earlier", tracks="[0:00] Before\n")
    session.say("start")
    assert "__REC_URL_OK__" in session.say("resume")
    # The resumed part finished first and took the name on the old folder.
    resumed = Path(session.cmd["resumed"])
    resumed.write_bytes(b"later")
    session.name_file.write_text(resumed.stem + "\n")
    session.say("recover")
    earlier = _numbered(resumed, 2)
    assert resumed.read_bytes() == b"later"
    assert not _listing(resumed).exists()
    assert earlier.read_bytes() == b"earlier"
    assert _listing(earlier).read_text() == "[0:00] Before\n"
    assert session.hidden() == []


def test_a_restart_during_recovery_keeps_the_original_and_its_list(session: Session, tmp_path: Path) -> None:
    data = _piped(*MKA_AAC)[:-700]
    original, out = _left(session, "mka", data)
    session.say("start")
    session.env["PATH"] = _path_of(tmp_path, {"ffmpeg": _COPYING + 'echo part > "$last"\nexec sleep 1\n'})
    recovery = session.shell("recover")
    assert _until((session.folder / "fixed.mka").exists)
    os.killpg(recovery.pid, signal.SIGKILL)
    recovery.wait(timeout=10)
    assert original.read_bytes() == data
    # timeout gives the writer a process group of its own. It can outlive
    # the shell and holds the folder lock until it too has gone.
    subprocess.run(["flock", "-w", "5", str(session.folder), "true"], check=True, timeout=10)
    session.env["PATH"] = os.environ["PATH"]
    session.start()
    assert _claims(out) == pytest.approx(20, abs=0.5)
    assert session.tracks.read_text() == "[0:00] a - b\n"
    assert session.hidden() == []


def test_the_track_list_outlives_a_recording_begun_during_the_rewrite(session: Session, tmp_path: Path) -> None:
    data = _piped(*MKA_AAC)
    _audio, out = _left(session, "mka", data[: len(data) - 700])
    # The run folder can disappear on a reboot while a long file is being copied.
    sweep = ('for last; do :; done\ncase $last in */fixed.*) rm -f "' + str(session.run)
             + '"/arp-rec-url-*-tracks-*;; esac\nexec "$REAL" "$@"\n')
    session.env["PATH"] = _path_of(tmp_path, {"ffmpeg": sweep})
    session.start()
    _came_back(session, out)
    assert out.with_suffix(".tracks.txt").read_text() == "[0:00] a - b\n"


def test_a_track_list_with_no_recording_does_not_keep_an_empty_folder(session: Session) -> None:
    # A title can be noted before the first audio is on disk.
    session.folder.mkdir(parents=True)
    session.name_file.write_text(session.output.stem + "\n")
    session.track_part.write_text("[0:00] a - b\n")
    session.start()
    assert session.visible() == []
    assert session.hidden() == []


def test_the_leftovers_of_a_rewrite_a_crash_cut_short_go(session: Session) -> None:
    data = _piped(*MKA_AAC)
    _audio, out = _left(session, "mka", data[: len(data) - 700])
    (session.folder / "fixed.mka").write_bytes(data[:2000])
    (session.folder / ".onair-flac-abc123.part").write_bytes(b"half")
    session.start()
    _came_back(session, out)
    assert _claims(out) == pytest.approx(20, abs=0.5)


def test_an_empty_mka_is_not_touched(session: Session) -> None:
    _left(session, "mka", b"")
    session.start()
    assert session.visible() == []
    assert (session.folder / "audio.mka").read_bytes() == b""


def test_a_music_folder_of_any_spelling_is_rewritten_in(tmp_path: Path) -> None:
    made = Session(tmp_path, "http://127.0.0.1:9/live.mp3", station="It's $(touch pwned) `touch pwned` FM",
                   folder="Music 'x' $(touch pwned)\nline two `touch pwned`")
    try:
        data = _piped(*MKA_AAC)
        _audio, out = _left(made, "mka", data[: len(data) - 700])
        before = _heard(_audio)
        made.start()
        _check_cut_file_came_back_right(made, out, before, _seconds(before))
        assert not list(tmp_path.rglob("pwned"))
    finally:
        made.close()


def test_the_time_the_recording_was_written_stays(session: Session) -> None:
    data = _piped(*MKA_AAC)
    audio, out = _left(session, "mka", data[: len(data) - 700])
    os.utime(audio, (1_700_000_000, 1_700_000_000))
    session.start()
    assert out.stat().st_mtime == 1_700_000_000
    assert _claims(out) == pytest.approx(20, abs=0.5)
