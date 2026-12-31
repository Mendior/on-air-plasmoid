# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""A recording requires two title changes in one uninterrupted radio connection."""

import errno
import http.client
import importlib
import io
import json
import os
import socket
import struct
import sys
from contextlib import contextmanager
from pathlib import Path

import pytest

UI = Path(__file__).resolve().parents[1] / "package/contents/ui"
sys.path.insert(0, str(UI))
songcapture = importlib.import_module("songcapture")

FRAME_SIZE = 417


def block(byte: int, title: str | None) -> bytes:
    audio = (bytes.fromhex("fffb9000") + bytes([byte]) * (FRAME_SIZE - 4)) * 4
    field = b"" if title is None else f"StreamTitle='{title}';".encode()
    size = (len(field) + 15) // 16
    return audio + struct.pack("B", size) + field.ljust(size * 16, b"\x00")


def programme() -> bytes:
    return b"".join([block(1, "Queen - First (already playing)"), block(2, None),
                     block(3, "Queens of Rock - Tribute"), block(4, "Queen - Radio Ga Ga"),
                     block(5, None), block(6, "Queen - Radio Ga Ga"), block(7, ""),
                     block(8, "Other - Afterwards")])


def test_saves_only_the_next_song_with_both_boundaries(tmp_path):
    result = songcapture.capture(io.BytesIO(programme()), FRAME_SIZE * 4, "queen", tmp_path)
    assert result["result"] == "saved"
    path = tmp_path / result["name"]
    assert path.parent == tmp_path and path.suffix == ".mp3" and "Radio Ga Ga" in path.name
    assert path.read_bytes() == b"".join(block(i, None)[:-1] for i in (5, 6, 7))
    other = songcapture.capture(io.BytesIO(programme()), FRAME_SIZE * 4, "radio ga ga", tmp_path)
    assert other["result"] == "saved" and other["name"] != path.name
    assert path.read_bytes() == (tmp_path / other["name"]).read_bytes()


@pytest.mark.parametrize(("mask", "mode"), [(0o022, 0o644), (0o077, 0o600)])
def test_a_saved_song_gets_the_permissions_the_session_gives_new_files(tmp_path, mask, mode):
    """A recording made with FFmpeg follows the umask; a captured song sits in the same folder."""
    previous = os.umask(mask)
    try:
        reply = songcapture.capture(io.BytesIO(programme()), FRAME_SIZE * 4, "queen", tmp_path)
    finally:
        os.umask(previous)
    assert reply["result"] == "saved"
    assert (tmp_path / reply["name"]).stat().st_mode & 0o777 == mode


@pytest.mark.parametrize("cut", [300, 7400, - (FRAME_SIZE * 4 + 50)])
def test_disconnect_or_partial_metadata_creates_no_song(tmp_path, cut):
    reply = songcapture.capture(io.BytesIO(programme()[:cut]), FRAME_SIZE * 4, "queen", tmp_path)
    assert reply["result"] != "saved"
    assert list(tmp_path.iterdir()) == []


def test_catalogue_codec_alone_and_artist_substrings_do_not_save(tmp_path):
    chair = programme().replace(bytes.fromhex("fffb9000"), b"NOPE")
    assert songcapture.capture(io.BytesIO(chair), FRAME_SIZE * 4, "queen", tmp_path)["result"] == "unsupported"
    assert songcapture.capture(io.BytesIO(programme()), FRAME_SIZE * 4, "que", tmp_path)["result"] != "saved"
    assert not list(tmp_path.iterdir())


def test_an_artist_search_does_not_capture_someone_elses_song_title(tmp_path):
    songs = ["Other - Opening", "ABBA - Dancing Queen", "Queen - The Show Must Go On", "Other - Next"]
    feed = b"".join(block(i, name) for i, name in enumerate(songs))
    reply = songcapture.capture(io.BytesIO(feed), FRAME_SIZE * 4, "Queen", tmp_path, "Queen", "Innuendo")
    assert reply["result"] == "saved" and "The Show Must Go On" in reply["name"]
    reply = songcapture.capture(io.BytesIO(feed), FRAME_SIZE * 4, "innuendo", tmp_path, "Queen", "Innuendo")
    assert reply["result"] != "saved"


def test_a_song_found_with_an_apostrophe_can_air_without_it(tmp_path: Path) -> None:
    title = "You’re My Heart"
    broadcast = title.replace("’", "")
    feed = (
        block(1, "Other - Opening")
        + block(2, f"Modern Talking - {broadcast}")
        + block(3, "Modern Talking - Brother Louie")
    )
    reply = songcapture.capture(
        io.BytesIO(feed),
        FRAME_SIZE * 4,
        broadcast,
        tmp_path,
        "Modern Talking",
        title,
    )
    assert reply["result"] == "saved"
    assert (tmp_path / reply["name"]).read_bytes() == block(3, None)[:-1]


@pytest.mark.parametrize("mark", list("'‘’´ʼ＇`"))
def test_changing_an_apostrophe_does_not_split_a_song(
    tmp_path: Path, mark: str
) -> None:
    title = f"You{mark}re My Heart"
    feed = (
        block(1, "Other - Opening")
        + block(2, f"Modern Talking - {title}")
        + block(3, "Modern Talking - " + title.replace(mark, ""))
        + block(4, "Modern Talking - Brother Louie")
        + block(5, "Other - Next")
    )
    reply = songcapture.capture(
        io.BytesIO(feed),
        FRAME_SIZE * 4,
        "Modern Talking",
        tmp_path,
        "Modern Talking",
        "You're My Heart",
    )
    assert reply["result"] == "saved"
    saved = (tmp_path / reply["name"]).read_bytes()
    assert saved == block(3, None)[:-1] + block(4, None)[:-1]


@pytest.mark.parametrize("following", [b"StreamTitle='Other - Following'", b"StreamTitle=Other - Following;"])
def test_last_icy_field_can_end_without_a_semicolon(tmp_path, following):
    size = (len(following) + 15) // 16
    ending = block(3, None)[:-1] + bytes([size]) + following.ljust(size * 16, b"\0")
    feed = block(1, "Intro") + block(2, "Queen - One Vision") + ending + block(4, "Other - Tail")
    reply = songcapture.capture(io.BytesIO(feed), FRAME_SIZE * 4, "Queen", tmp_path)
    assert reply["result"] == "saved"
    assert (tmp_path / reply["name"]).read_bytes() == block(3, None)[:-1]


def test_split_edge_frames_and_damaged_audio(tmp_path):
    audio = block(1, None)[:-1]
    data = io.BytesIO(audio[20:] + audio[:100])
    data.seek(0, 2)
    reply = songcapture._publish(data, tmp_path, "../Queen/ - 🎵" * 50)
    path = tmp_path / reply["name"]
    assert path.parent == tmp_path and path.read_bytes() == audio[FRAME_SIZE:]
    broken = io.BytesIO(audio * 4 + b"broken frame" + audio * 4)
    broken.seek(0, 2)
    assert songcapture._publish(broken, tmp_path, "broken")["result"] == "unsupported"


def test_recording_folder_without_hard_links_keeps_existing_copy(tmp_path, monkeypatch):
    def no_links(*args, **kwargs):
        raise OSError(errno.EOPNOTSUPP, "Hard links unavailable")

    monkeypatch.setattr(songcapture.os, "link", no_links)
    old = tmp_path / "Queen - Radio Ga Ga.mp3"
    old.write_bytes(b"my previous recording")
    reply = songcapture.capture(io.BytesIO(programme()), FRAME_SIZE * 4, "queen", tmp_path)
    assert reply["result"] == "saved" and reply["name"] != old.name
    assert old.read_bytes() == b"my previous recording" and len(list(tmp_path.iterdir())) == 2


@pytest.mark.parametrize("status", [b"ICY 200 OK", b"HTTP/1.0 200 OK", b"HTTP/1.1 200 OK"])
def test_shoutcast_audio_response_has_the_same_metadata_and_bytes(status):
    client, server = socket.socketpair()
    response_type = getattr(songcapture, "_RadioResponse", http.client.HTTPResponse)
    with client, server, response_type(client) as response:
        server.sendall(status + b"\r\nicy-metaint: 16000\r\nContent-Length: 5\r\n\r\naudio")
        response.begin()
        assert (response.status, response.getheader("icy-metaint"), response.read()) == (200, "16000", b"audio")


@pytest.mark.parametrize("change", [{"id": "different"}, {"recordability": "no_record"},
                                   {"codec": "AAC"}, {"is_hls": True}])
def test_ineligible_station_never_opens_audio(tmp_path, monkeypatch, change):
    station = "00000000-1111-2222-3333-123456789abc"
    times = []

    @contextmanager
    def respond(address, headers):
        times.append(address)
        row = {"id": station, "codec": "MP3", "is_hls": False, "recordability": "recordable", **change}
        yield io.BytesIO(json.dumps({"station": row}).encode())

    monkeypatch.setattr(songcapture, "_open", respond)
    assert songcapture.record(station, "Queen", tmp_path, "Queen", "One Vision")["result"] == "unsupported"
    assert times == [f"https://api.tuneping.com/v1/stations/{station}/now-playing"]


# The artist and the song come from the song directory and the query from the
# listener, never from the title reader. Both sides are compared as they arrive.
@pytest.mark.parametrize(("artist", "song", "query"), [
    ("Simon &amp; Garfunkel", "Mrs. Robinson", "garfunkel"),
    ("Beyonc&eacute;", "Halo", "halo"),
])
def test_a_directory_name_in_the_station_s_own_spelling_is_still_found(
    tmp_path: Path, artist: str, song: str, query: str
) -> None:
    feed = block(1, "Other - Opening") + block(2, f"{artist} - {song}") + block(3, "Other - Next")
    reply = songcapture.capture(io.BytesIO(feed), FRAME_SIZE * 4, query, tmp_path, artist, song)
    assert reply["result"] == "saved"
