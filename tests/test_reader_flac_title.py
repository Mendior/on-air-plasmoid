# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""The name of a FLAC song that outgrows the reader's window.

An Ogg stream says a song's name once, where the song starts, and the reader
looks at the last 4 MiB of the buffer. A 192 kHz station fills that in seconds,
so for the rest of the song there was no name and the window kept the last
one, the previous song's. These capture a chained broadcast with the widget's
own writer and ask the widget's own reader.
"""

import importlib
import os
import random
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest
from test_flac_shortcut import CURL, audio, station

UI = Path(__file__).resolve().parents[1] / "package/contents/ui"
pytestmark = pytest.mark.skipif(
    not all(shutil.which(tool) for tool in ("curl", "ffmpeg")),
    reason="the station under test is served to curl and its audio is made with FFmpeg",
)


def _song(path: Path, rate: int, seconds: float, serial: int, *tags: str) -> bytes:
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                    "anoisesrc=duration=%s:sample_rate=%d:seed=%d" % (seconds, rate, serial),
                    "-ac", "2", "-c:a", "flac", *(word for tag in tags for word in ("-metadata", tag)),
                    "-fflags", "+bitexact", "-serial_offset", str(serial), "-f", "ogg", "-y", str(path)],
                   check=True, timeout=60)
    return path.read_bytes()


@pytest.fixture(scope="module")
def songs(tmp_path_factory) -> tuple[bytes, bytes]:
    folder = tmp_path_factory.mktemp("songs")
    return (_song(folder / "one.ogg", 192000, 2, 1, "artist=First Band", "title=Old Song"),
            _song(folder / "two.ogg", 192000, 12, 2, "artist=Second Band", "title=New Song"))


@pytest.fixture
def capture(monkeypatch, tmp_path):
    """capture(broadcast) records it with the relay's writer and returns the buffer."""
    monkeypatch.syspath_prepend(str(UI))
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    writer = importlib.import_module("flacbuffer")

    def run(broadcast: bytes) -> Path:
        output = tmp_path / "buffer.ogg"
        with station(audio(broadcast)) as (studio, _):
            config = tmp_path / "station.cfg"
            config.write_text('url = "%s/radio.ogg"' % studio)
            command = [str(config) if word == "CONFIG" else word for word in CURL]
            assert writer._write(["600", str(output), *command]) == 0
        return output

    return run


def _name(buffer: Path) -> str:
    done = subprocess.run([sys.executable, str(UI / "reader.py"), "--oggbuf", str(buffer)],
                          capture_output=True, text=True, timeout=20, check=True)
    return done.stdout


NEW = "Second Band - New Song\t\n"


def test_a_long_song_is_named_long_after_its_start_left_the_window(songs, capture):
    buffer = capture(songs[0] + songs[1])
    assert buffer.stat().st_size - len(songs[0]) > 6 * 1024 * 1024, "the second song fits the window"
    assert _name(buffer) == NEW


def test_the_name_is_there_all_through_the_song(songs, capture, tmp_path):
    buffer = capture(songs[0] + songs[1])
    whole = buffer.read_bytes()
    for megabytes in (5, 7):
        buffer.write_bytes(whole[:len(songs[0]) + megabytes * 1024 * 1024])
        assert _name(buffer) == NEW, megabytes


def test_a_comment_over_several_pages_is_put_together(songs, capture, tmp_path):
    # A cover picture travels in the comment and takes several pages.
    long = _song(tmp_path / "long.ogg", 192000, 8, 3, "comment=" + "c" * 100_000,
                 "artist=Third Band", "title=Long Block")
    assert _name(capture(songs[0] + long)) == "Third Band - Long Block\t\n"


@pytest.mark.parametrize("tags", [
    ("artist=Second Band", "subtitle=Live", "title=New Song"),
    ("artist=Second Band", "albumtitle=Live", "METADATA_BLOCK_PICTURE=" + "A" * 3000, "title=New Song"),
    ("title=New Song", "subtitle=Live", "artist=Second Band"),
    ("subtitle=Live", "artist=Second Band", "title=New Song"),
    ("artist=Second Band", "title=New Song", "subtitle=Live"),
], ids=["subtitle between", "album title and picture between", "title first", "subtitle first", "subtitle last"])
def test_artist_and_title_are_read_whatever_stands_between_them(songs, capture, tmp_path, tags):
    long = _song(tmp_path / "long.ogg", 192000, 12, 6, *tags)
    buffer = capture(songs[0] + long)
    buffer.write_bytes(buffer.read_bytes()[:len(songs[0]) + 5 * 1024 * 1024])
    assert _name(buffer) == NEW


def test_a_window_that_begins_inside_the_comment_gives_no_half_name(songs, capture, tmp_path):
    long = _song(tmp_path / "long.ogg", 192000, 12, 6, "artist=Second Band",
                 "METADATA_BLOCK_PICTURE=" + "A" * 100_000, "title=New Song")
    buffer = capture(songs[0] + long)
    whole = buffer.read_bytes()
    # The window starts in the cover: the artist is behind it, the title is not.
    cover = whole.index(b"METADATA_BLOCK_PICTURE=", len(songs[0]))
    buffer.write_bytes(whole[:cover + 10_000 + 4 * 1024 * 1024])
    assert _name(buffer) == NEW


def _page(flacrate, flags: int, sequence: int, laces: list[int], body: bytes) -> bytes:
    page = (b"OggS\x00" + bytes([flags]) + bytes(8) + b"\x09\x00\x00\x00" + sequence.to_bytes(4, "little")
            + bytes(4) + bytes([len(laces)]) + bytes(laces) + body)
    return page[:22] + flacrate._ogg_checksum(page) + page[26:]


def _flac_headers(flacrate, *packets: bytes) -> bytes:
    """An Ogg FLAC identification page and the header packets after it, laced as a muxer laces them."""
    streaminfo = bytes(10) + (192000 << 4).to_bytes(3, "big") + bytes(21)
    ident = b"\x7fFLAC\x01\x00\x00\x01fLaC\x00\x00\x00\x22" + streaminfo
    pages = [_page(flacrate, 2, 0, [len(ident)], ident)]
    for packet in packets:
        laces = [255] * (len(packet) // 255) + [len(packet) % 255]
        for first in range(0, len(laces), 255):
            part = laces[first:first + 255]
            pages.append(_page(flacrate, 1 if first else 0, len(pages), part,
                               packet[first * 255:first * 255 + sum(part)]))
    return b"".join(pages)


def test_a_big_picture_is_put_together_in_step_with_its_size(monkeypatch, tmp_path):
    monkeypatch.syspath_prepend(str(UI))
    flacrate = importlib.import_module("flacrate")
    padding = b"\x01" + bytes(5000)

    def seconds(size: int) -> float:
        comment = b"\x84" + size.to_bytes(3, "big") + random.Random(size).randbytes(size)
        path = tmp_path / "headers.ogg"
        path.write_bytes(_flac_headers(flacrate, padding, comment))
        fd = os.open(path, os.O_RDONLY)
        try:
            spent = []
            for _ in range(3):
                began = time.process_time()
                packet = flacrate.comment_packet(fd, 0)
                spent.append(time.process_time() - began)
                assert type(packet) is bytes and packet == comment
        finally:
            os.close(fd)
        return min(spent)

    # Seven times the picture. Copying the packet afresh for every segment took
    # about fifty times as long.
    small, large = seconds(500_000), seconds(3_500_000)
    assert large < 20 * small, (small, large)


def test_a_comment_that_stops_halfway_gives_no_half_name(songs, capture, tmp_path):
    long = _song(tmp_path / "long.ogg", 192000, 8, 7, "title=New Song",
                 "METADATA_BLOCK_PICTURE=" + "A" * 100_000, "artist=Second Band")
    buffer = capture(songs[0] + long)
    whole = bytearray(buffer.read_bytes())
    # The artist is on the comment's last page, so damaging it leaves the title alone.
    whole[whole.index(b"Second Band", len(songs[0]))] ^= 1
    buffer.write_bytes(whole)
    assert _name(buffer) == ""


def test_a_buffer_that_lost_its_start_gives_no_name(songs, capture):
    buffer = capture(songs[0] + songs[1])
    buffer.write_bytes(buffer.read_bytes()[100_000:])
    assert _name(buffer) == "", "a name was read from a place that moved"


@pytest.mark.parametrize("note", ["", "-3", "99999999999", "79", "seven"])
def test_a_note_that_points_nowhere_gives_no_name(songs, capture, note):
    buffer = capture(songs[0] + songs[1])
    Path(str(buffer) + ".head").write_text(note)
    assert _name(buffer) == ""


def test_a_damaged_comment_page_gives_no_name(songs, capture):
    buffer = capture(songs[0] + songs[1])
    whole = bytearray(buffer.read_bytes())
    at = whole.index(b"New Song", len(songs[0]))
    whole[at] ^= 1
    buffer.write_bytes(whole)
    assert _name(buffer) == ""


def test_without_a_note_nothing_is_guessed(songs, tmp_path):
    buffer = tmp_path / "buffer.ogg"
    buffer.write_bytes(songs[0] + songs[1])
    assert _name(buffer) == ""


def test_a_name_in_the_window_is_newer_than_any_note(songs, capture):
    buffer = capture(songs[1] + songs[0])
    Path(str(buffer) + ".head").write_text("0")
    assert _name(buffer) == "First Band - Old Song\t\n"


def test_a_note_that_cannot_be_written_takes_the_old_one_with_it(songs, capture, tmp_path):
    (tmp_path / "buffer.ogg.head").write_text("0")
    (tmp_path / "buffer.ogg.head.tmp").mkdir()
    buffer = capture(songs[0] + songs[1])
    assert not Path(str(buffer) + ".head").exists(), "an old place would name an old song"


def test_a_44_kHz_song_is_named_from_the_window_as_before(capture, tmp_path):
    first = _song(tmp_path / "a.ogg", 44100, 2, 4, "title=Before")
    second = _song(tmp_path / "b.ogg", 44100, 2, 5, "title=After")
    assert _name(capture(first + second)) == "After\t\n"
