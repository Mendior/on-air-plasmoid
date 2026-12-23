# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""flacfinish.py: a recorded FLAC chain becomes one stream with a length.

An Ogg FLAC station starts a new stream at every song and the recorder copies
each one as it is. Measured on a five-minute recording: three streams, no
length from ffprobe, and players that stopped after the first. The chains
here are short sine tones made by ffmpeg; nothing is played.
"""

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

UI = Path(__file__).resolve().parent.parent / "package" / "contents" / "ui"
HELPER = UI / "flacfinish.py"

pytestmark = pytest.mark.skipif(
    not (shutil.which("ffmpeg") and shutil.which("ffprobe")), reason="needs FFmpeg"
)


def _ffmpeg(*args: str) -> None:
    subprocess.run(["ffmpeg", "-v", "error", "-y", *args], check=True)


def _song(path: Path, seconds: float, tone: int, rate: int = 44100, extra: tuple[str, ...] = ()) -> bytes:
    _ffmpeg("-f", "lavfi", "-i", "sine=frequency=%d:sample_rate=%d:duration=%s" % (tone, rate, seconds),
            "-ac", "2", "-c:a", "flac", *extra, "-f", "ogg", str(path))
    return path.read_bytes()


def _recording(folder: Path, name: str, songs: list[bytes]) -> Path:
    """What the recorder leaves: ffmpeg's copy of the chain off the pipe."""
    out = folder / name
    subprocess.run(
        ["ffmpeg", "-v", "error", "-y", "-i", "pipe:0", "-c", "copy", str(out)],
        input=b"".join(songs),
        check=True,
    )
    return out


def _finish(path: Path, **kwargs) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run([sys.executable, str(HELPER), str(path)], capture_output=True, **kwargs)


def _pcm(path: Path, *before: str) -> bytes:
    return subprocess.check_output(
        ["ffmpeg", "-v", "error", *before, "-i", str(path), "-map", "0:a:0", "-f", "s32le", "-"]
    )


def _length(path: Path) -> str:
    return subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
        text=True,
    ).strip()


def _pages(path: Path):
    data, at = path.read_bytes(), 0
    while at < len(data):
        assert data[at:at + 4] == b"OggS"
        laces = data[at + 27:at + 27 + data[at + 26]]
        end = at + 27 + len(laces) + sum(laces)
        yield data[at:end]
        at = end


def _check_frames(path: Path) -> None:
    """Every frame's checksum, header's and whole, as a strict reader sees it."""
    done = subprocess.run(
        ["ffmpeg", "-v", "error", "-err_detect", "crccheck+explode", "-i", str(path), "-f", "null", "-"],
        capture_output=True,
        text=True,
    )
    assert done.returncode == 0 and "CRC" not in done.stderr, done.stderr
    if shutil.which("flac"):
        subprocess.run(["flac", "-s", "-t", str(path)], check=True, capture_output=True)


@pytest.fixture(scope="module")
def songs(tmp_path_factory: pytest.TempPathFactory) -> list[bytes]:
    folder = tmp_path_factory.mktemp("songs")
    return [_song(folder / ("%d.ogg" % tone), seconds, tone)
            for seconds, tone in ((4, 440), (1, 660), (1, 880))]


@pytest.mark.parametrize("name", ["REC Raadio õö 'x'.ogg", "REC Station.flac"])
def test_a_chain_becomes_one_stream_with_its_length(tmp_path: Path, songs: list[bytes], name: str) -> None:
    path = _recording(tmp_path, name, songs)
    before = os.stat(path)
    heard = _pcm(path)
    assert len(heard) == 6 * 44100 * 2 * 4
    # The control: as copied, a player cannot reach past the first song.
    assert _pcm(path, "-ss", "4.5") != heard[round(4.5 * 44100) * 8:]

    done = _finish(path, env={**os.environ, "LC_ALL": "C"})
    assert done.returncode == 0, done.stderr

    assert _length(path) == "6.000000"
    assert _pcm(path) == heard
    if path.suffix == ".ogg":
        assert len({page[14:18] for page in _pages(path)}) == 1
    _check_frames(path)
    # Seeking lands on the same samples on both sides of each joint.
    for seconds in (3.5, 4.5, 5.5):
        assert _pcm(path, "-ss", str(seconds)) == heard[round(seconds * 44100) * 8:], seconds
    after = os.stat(path)
    assert (after.st_mtime_ns, after.st_mode) == (before.st_mtime_ns, before.st_mode)
    assert list(tmp_path.iterdir()) == [path]


def test_large_frames_that_span_pages_come_through(tmp_path: Path) -> None:
    deep = ("-sample_fmt", "s32", "-bits_per_raw_sample", "24", "-frame_size", "32768")
    _ffmpeg("-f", "lavfi", "-i", "anoisesrc=r=96000:d=2:a=0.5:seed=1", "-ac", "2", "-c:a", "flac",
            *deep, "-f", "ogg", str(tmp_path / "a.ogg"))
    _ffmpeg("-f", "lavfi", "-i", "anoisesrc=r=96000:d=1.5:a=0.5:seed=2", "-ac", "2", "-c:a", "flac",
            *deep, "-f", "ogg", str(tmp_path / "b.ogg"))
    path = _recording(tmp_path, "deep.ogg", [(tmp_path / n).read_bytes() for n in ("a.ogg", "b.ogg")])
    heard = _pcm(path)
    done = _finish(path)
    assert done.returncode == 0, done.stderr
    assert _length(path) == "3.500000"
    assert _pcm(path) == heard
    assert any(page[5] & 1 for page in _pages(path)), "no frame crossed a page"
    _check_frames(path)


def test_a_format_change_leaves_the_file_as_it_was(tmp_path: Path, songs: list[bytes]) -> None:
    other = _song(tmp_path / "48.ogg", 1, 500, rate=48000)
    path = _recording(tmp_path, "mix.ogg", [songs[0], other])
    held = path.read_bytes()
    done = _finish(path)
    assert done.returncode == 1, done.stderr
    assert b"format" in done.stderr
    assert path.read_bytes() == held
    assert sorted(p.name for p in tmp_path.iterdir()) == ["48.ogg", "mix.ogg"]


def test_a_file_cut_short_is_left_as_it_was(tmp_path: Path, songs: list[bytes]) -> None:
    path = _recording(tmp_path, "cut.ogg", songs)
    os.truncate(path, path.stat().st_size - 100)
    held = path.read_bytes()
    done = _finish(path)
    assert done.returncode == 1, done.stderr
    assert path.read_bytes() == held


def _finish_patched(path: Path, patch: str) -> subprocess.CompletedProcess[bytes]:
    """The helper with one of its own parts swapped out first."""
    code = (
        "import shutil, sys, types; sys.path.insert(0, sys.argv[1]); import flacfinish; " + patch
        + "; sys.exit(flacfinish.main(['flacfinish.py', sys.argv[2]]))"
    )
    return subprocess.run([sys.executable, "-c", code, str(UI), str(path)], capture_output=True)


def test_a_full_disk_leaves_the_file_and_nothing_beside_it(tmp_path: Path, songs: list[bytes]) -> None:
    path = _recording(tmp_path, "full.ogg", songs)
    held = path.read_bytes()
    done = _finish_patched(
        path, "shutil.disk_usage = lambda _: types.SimpleNamespace(free=400 * 1024 * 1024)"
    )
    assert done.returncode == 1, done.stderr
    assert b"disk space" in done.stderr
    assert path.read_bytes() == held
    assert list(tmp_path.iterdir()) == [path]


def test_a_copy_that_sounds_different_is_thrown_away(tmp_path: Path, songs: list[bytes]) -> None:
    path = _recording(tmp_path, "odd.ogg", songs)
    held = path.read_bytes()
    # One frame of the second song goes missing on the way.
    done = _finish_patched(
        path,
        "real = flacfinish.renumbered; "
        "flacfinish.renumbered = lambda f, s: real(f, s) if s != 4 * 44100 else b''",
    )
    assert done.returncode == 1, done.stderr
    assert path.read_bytes() == held
    assert list(tmp_path.iterdir()) == [path]


def test_a_missing_ffmpeg_leaves_the_file_as_it_was(tmp_path: Path, songs: list[bytes]) -> None:
    path = _recording(tmp_path, "nothing.ogg", songs)
    held = path.read_bytes()
    done = _finish(path, env={**os.environ, "PATH": str(tmp_path)})
    assert done.returncode == 1, done.stderr
    assert path.read_bytes() == held


def test_what_needs_no_joining_is_not_rewritten(tmp_path: Path, songs: list[bytes]) -> None:
    single = _recording(tmp_path, "one.ogg", songs[:1])
    _ffmpeg("-f", "lavfi", "-i", "sine=duration=1", "-c:a", "libopus", "-f", "ogg", str(tmp_path / "o.ogg"))
    opus = _recording(tmp_path, "two.ogg", [(tmp_path / "o.ogg").read_bytes()] * 2)
    _ffmpeg("-f", "lavfi", "-i", "sine=duration=1", "-c:a", "flac", str(tmp_path / "whole.flac"))
    whole = tmp_path / "whole.flac"
    for path in (single, opus, whole):
        before = os.stat(path), path.read_bytes()
        done = _finish(path)
        assert done.returncode == 0, done.stderr
        assert (os.stat(path).st_ino, path.read_bytes()) == (before[0].st_ino, before[1]), path.name
