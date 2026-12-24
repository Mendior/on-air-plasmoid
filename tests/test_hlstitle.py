# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""Song names of HLS stations, from their playlist and newest segment.

Each test runs reader.py as the widget does, with the address in a file, against
a station on the loopback that keeps every request it was sent.
"""
import os
import struct
import subprocess
import sys
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

UI = Path(__file__).resolve().parents[1] / "package/contents/ui"
READER = UI / "reader.py"


class Station:
    """Fixed answers by path on 127.0.0.1, and the requests that came for them."""

    def __init__(self) -> None:
        self.files: dict[str, bytes] = {}
        self.moved: dict[str, str] = {}
        self.icy: dict[str, int] = {}
        self.asked: list[tuple[str, str | None]] = []
        station = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                station.asked.append((self.path, self.headers.get("Range")))
                if self.path in station.moved:
                    self.send_response(302)
                    self.send_header("Location", station.moved[self.path])
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                body = station.files.get(self.path)
                if body is None:
                    self.send_error(404)
                    return
                # A Range is ignored, as some servers do: the whole file comes.
                self.send_response(200)
                if self.path in station.icy:
                    self.send_header("icy-metaint", str(station.icy[self.path]))
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                try:
                    self.wfile.write(body)
                except OSError:
                    pass

            def log_message(self, format: str, *args: object) -> None:
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def url(self, path: str) -> str:
        return f"http://127.0.0.1:{self.server.server_address[1]}{path}"

    def paths(self) -> list[str]:
        return [path for path, _ in self.asked]


@pytest.fixture
def station() -> Iterator[Station]:
    served = Station()
    yield served
    served.server.shutdown()
    served.server.server_close()


def read(address: str, tmp_path: Path) -> str:
    note = tmp_path / "url"
    note.write_text(address, encoding="utf-8")
    env = {key: value for key, value in os.environ.items() if not key.lower().endswith("_proxy")}
    run = subprocess.run([sys.executable, str(READER), str(note), ""], capture_output=True,
                         encoding="utf-8", timeout=30, env=env)
    assert run.returncode == 0, run.stderr
    return run.stdout.rstrip("\n")


def media(*entries: tuple[str, str], tags: str = "") -> bytes:
    head = "#EXTM3U\n#EXT-X-VERSION:6\n#EXT-X-TARGETDURATION:10\n#EXT-X-MEDIA-SEQUENCE:7\n"
    return (head + tags + "".join(f"#EXTINF:{info}\n{uri}\n" for info, uri in entries)).encode("utf-8")


def syncsafe(value: int) -> bytes:
    return bytes((value >> shift) & 0x7F for shift in (21, 14, 7, 0))


def frame(name: str, value: str | bytes, encoding: int = 3, version: int = 4) -> bytes:
    if isinstance(value, str):
        value = value.encode({0: "latin-1", 1: "utf-16", 2: "utf-16-be", 3: "utf-8"}[encoding])
    data = bytes((encoding,)) + value
    size = syncsafe(len(data)) if version == 4 else struct.pack(">I", len(data))
    return name.encode("ascii") + size + b"\0\0" + data


def id3(*frames: bytes, version: int = 4) -> bytes:
    body = b"".join(frames)
    return b"ID3" + bytes((version, 0, 0)) + syncsafe(len(body)) + body


def pes(payload: bytes) -> bytes:
    """A private-stream PES as the HLS timed metadata stream carries it."""
    return b"\0\0\x01\xbd" + struct.pack(">H", len(payload) + 8) + b"\x84\x80\x05\x21\0\x01\0\x01" + payload


def packets(pid: int, payload: bytes) -> list[bytes]:
    """The payload as 188-byte TS packets, the short last one stuffed as muxers do."""
    out: list[bytes] = []
    for number, start in enumerate(range(0, len(payload), 184)):
        chunk = payload[start:start + 184]
        head = bytes((0x47, (0x40 if number == 0 else 0) | (pid >> 8), pid & 0xFF))
        spare = 184 - len(chunk)
        if not spare:
            out.append(head + bytes((0x10 | (number & 15),)) + chunk)
            continue
        adaptation = b"\0" if spare == 1 else bytes((spare - 1, 0)) + b"\xff" * (spare - 2)
        out.append(head + bytes((0x30 | (number & 15),)) + adaptation + chunk)
    return out


def box(kind: bytes, body: bytes) -> bytes:
    return struct.pack(">I", 8 + len(body)) + kind + body


def fmp4(tag: bytes) -> bytes:
    """A CMAF segment whose timed ID3 rides in a version 1 emsg box."""
    event = (b"\x01\0\0\0" + struct.pack(">IQII", 90000, 0, 0, 1)
             + b"https://aomedia.org/emsg/ID3\0\0" + tag)
    return box(b"styp", b"msdhmsdh\0\0\0\0") + box(b"emsg", event) + box(b"moof", b"\0" * 100) + box(b"mdat", b"\x21" * 3000)


def test_names_in_the_playlist_need_no_segment(station: Station, tmp_path: Path) -> None:
    station.files["/live.m3u8"] = media(
        ('10,title="Older Song",artist="Somebody"', "a.aac"),
        ('10,title="Mr. Brightside",artist="The Killers",url="song_spot=\\"M\\" TAID=\\"1\\""', "b.aac"),
        ('10,title="Next Song",artist="Somebody"', "c.aac"),
        ('10,title="Next Song",artist="Somebody"', "d.aac"))
    assert read(station.url("/live.m3u8"), tmp_path) == "The Killers - Mr. Brightside\t"
    assert station.paths() == ["/live.m3u8"]


def test_quotes_and_commas_inside_a_name_stay(station: Station, tmp_path: Path) -> None:
    station.files["/live.m3u8"] = media(('10,title="Say \\"Yes\\", Then",artist="A, B"', "a.aac"))
    assert read(station.url("/live.m3u8"), tmp_path) == 'A, B - Say "Yes", Then\t'


@pytest.mark.parametrize("info", [
    'title="Spot Block End",artist="",url="song_spot=\\"T\\" length=\\"00:00:00\\""',
    'title="Spot Block",artist="Station",url="song_spot=\\"M\\""',
    'title="Traffic",artist="Station",url="song_spot=\\"T\\""',
    'title="Morning Talk",artist=""',
], ids=["iheart ad", "spot block title", "talk spot", "empty artist"])
def test_an_ad_block_is_not_a_song(info: str, station: Station, tmp_path: Path) -> None:
    song = '10,title="Song",artist="Band"'
    station.files["/live.m3u8"] = media((song, "a.aac"), ("10," + info, "b.aac"), (song, "c.aac"), (song, "d.aac"))
    assert read(station.url("/live.m3u8"), tmp_path) == "__ICY_CLEAR__"


def test_a_ts_segments_tag_split_across_packets_is_read_whole(station: Station, tmp_path: Path) -> None:
    title = "A Long Way Home " * 14
    tag = id3(frame("PRIV", "com.apple.streaming.transportStreamTimestamp", 0),
              frame("TIT2", title), frame("TPE1", "The Band"))
    named = packets(0x102, pes(tag))
    audio = packets(0x100, pes(b"\xff\xf1" + b"\x55" * 700))
    assert len(named) > 1
    mixed = b"".join(named[:1] + audio[:2] + named[1:] + audio[2:])
    station.files["/live.m3u8"] = media(("10,", "seg7.ts"))
    station.files["/seg7.ts"] = mixed
    assert read(station.url("/live.m3u8"), tmp_path) == f"The Band - {title.strip()}\t"


def test_the_name_is_the_heard_segments_not_the_newest_ones(station: Station, tmp_path: Path) -> None:
    """A player joins a live list three segments from its end and stays there: with
    ten-second segments the newest one names a song twenty seconds early."""
    station.files["/live.m3u8"] = media(("10,", "gone.m4s"), ("10,", "heard.m4s"), ("10,", "next.m4s"),
                                        ("10,", "new.m4s"), tags='#EXT-X-MAP:URI="init.mp4"\n')
    station.files["/heard.m4s"] = fmp4(id3(frame("TIT2", "Echoes", version=3), frame("TPE1", "Band", version=3),
                                           version=3))
    assert read(station.url("/live.m3u8"), tmp_path) == "Band - Echoes\t"
    assert station.paths() == ["/live.m3u8", "/heard.m4s"]
    assert station.asked[1][1] == "bytes=0-131071"


def test_a_master_list_is_followed_to_its_first_variant(station: Station, tmp_path: Path) -> None:
    station.files["/master.m3u8"] = (b"#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=128000\nhi/list.m3u8\n"
                                     b"#EXT-X-STREAM-INF:BANDWIDTH=48000\nlo/list.m3u8\n")
    station.files["/hi/list.m3u8"] = media(("10,", "one.aac"))
    station.files["/hi/one.aac"] = id3(frame("TIT2", "Packed Audio")) + b"\xff\xf1" * 500
    assert read(station.url("/master.m3u8"), tmp_path) == "Packed Audio\t"
    assert station.paths() == ["/master.m3u8", "/hi/list.m3u8", "/hi/one.aac"]


def test_a_byte_range_segment_is_asked_at_its_own_place(station: Station, tmp_path: Path) -> None:
    station.files["/live.m3u8"] = (b"#EXTM3U\n#EXT-X-VERSION:7\n#EXT-X-TARGETDURATION:6\n"
                                   b"#EXTINF:6,\n#EXT-X-BYTERANGE:2000@500\nall.m4s\n"
                                   b"#EXTINF:6,\n#EXT-X-BYTERANGE:3000\nall.m4s\n"
                                   b"#EXTINF:6,\n#EXT-X-BYTERANGE:100\nall.m4s\n"
                                   b"#EXTINF:6,\n#EXT-X-BYTERANGE:100\nall.m4s\n")
    station.files["/all.m4s"] = fmp4(id3(frame("TIT2", "Ranged")))
    read(station.url("/live.m3u8"), tmp_path)
    assert station.asked[-1][1] == "bytes=2500-5499"


@pytest.mark.parametrize("encoding, value, shown", [
    (1, "Köln – Zürich", "Köln – Zürich"),
    (2, "Ünder", "Ünder"),
    (3, "Tõnis Mägi", "Tõnis Mägi"),
    (0, "Old – School".encode("cp1252"), "Old – School"),
    (0, "Sinéad".encode("utf-8"), "Sinéad"),
], ids=["utf-16", "utf-16be", "utf-8", "latin-1 that is cp1252", "latin-1 that is utf-8"])
def test_every_id3_encoding_is_read(encoding: int, value: str | bytes, shown: str,
                                    station: Station, tmp_path: Path) -> None:
    station.files["/live.m3u8"] = media(("10,", "a.aac"))
    station.files["/a.aac"] = id3(frame("TIT2", value, encoding))
    assert read(station.url("/live.m3u8"), tmp_path) == shown + "\t"


def test_a_name_is_cleaned_like_any_foreign_text(station: Station, tmp_path: Path) -> None:
    station.files["/live.m3u8"] = media(("10,", "a.aac"))
    station.files["/a.aac"] = id3(frame("TIT2", "Song\nwith\ta\x07bell\u202e and\x1b[31m colour"),
                                  frame("TPE1", "  The\r\nBand \0Second Name"))
    assert read(station.url("/live.m3u8"), tmp_path) == "The Band - Song with a bell and [31m colour\t"


@pytest.mark.parametrize("frames", [
    [("TIT2", "x" * 600)],
    [("TIT2", "Song"), ("TPE1", "y" * 300)],
    [("TPE1", "Only the Band")],
    [("TXXX", "com.example\0value")],
], ids=["overlong title", "overlong artist", "artist alone", "no name"])
def test_an_unusable_name_prints_nothing(frames: list[tuple[str, str]], station: Station, tmp_path: Path) -> None:
    station.files["/live.m3u8"] = media(("10,", "a.aac"))
    station.files["/a.aac"] = id3(*(frame(name, value) for name, value in frames))
    assert read(station.url("/live.m3u8"), tmp_path) == ""


@pytest.mark.parametrize("filler", ["unknown", "Unknown", "-", "N/A"])
def test_a_placeholder_ends_the_song(filler: str, station: Station, tmp_path: Path) -> None:
    station.files["/live.m3u8"] = media(("10,", "a.aac"))
    station.files["/a.aac"] = id3(frame("TIT2", filler), frame("TPE1", "Band"))
    assert read(station.url("/live.m3u8"), tmp_path) == "__ICY_CLEAR__"


def test_a_tag_past_the_first_128_kib_is_not_read(station: Station, tmp_path: Path) -> None:
    station.files["/live.m3u8"] = media(("10,", "a.aac"))
    station.files["/a.aac"] = b"\0" * 131072 + id3(frame("TIT2", "Too Far"))
    assert read(station.url("/live.m3u8"), tmp_path) == ""


@pytest.mark.parametrize("kind", ["list over 64 KiB", "redirected segment"])
def test_a_list_that_is_not_read(kind: str, station: Station, tmp_path: Path) -> None:
    station.files["/a.aac"] = id3(frame("TIT2", "Somewhere Else"))
    station.files["/live.m3u8"] = media(("10,", "a.aac"))
    if kind == "list over 64 KiB":
        station.files["/live.m3u8"] += b"#" * 66000 + b"\n"
    else:
        station.files["/b.aac"] = station.files.pop("/a.aac")
        station.moved["/a.aac"] = "/b.aac"
    assert read(station.url("/live.m3u8"), tmp_path) == ""


@pytest.mark.parametrize("kind", ["redirected list", "plain list of a stream"])
def test_what_is_not_an_hls_list_goes_the_icy_road(kind: str, station: Station, tmp_path: Path) -> None:
    """These addresses keep the road they had: ICY finds no titles in a
    playlist, and follows a redirect to a stream that has them."""
    station.files["/moved.m3u8"] = media(("10,", "a.aac"))
    station.files["/a.aac"] = id3(frame("TIT2", "Somewhere Else"))
    if kind == "redirected list":
        station.moved["/live.m3u8"] = "/moved.m3u8"
    else:
        station.files["/live.m3u8"] = ("#EXTM3U\n#EXTINF:-1,Station\n" + station.url("/a.aac") + "\n").encode("ascii")
    assert read(station.url("/live.m3u8"), tmp_path) == "__NO_ICY__"
    assert "/a.aac" not in station.paths()


def test_an_icy_stream_at_an_m3u8_address_keeps_its_titles(station: Station, tmp_path: Path) -> None:
    block = b"StreamTitle='Artist - Song';"
    block += b"\0" * (-len(block) % 16)
    station.icy["/live.m3u8"] = 16
    station.files["/live.m3u8"] = (b"\xff" * 16 + bytes((len(block) // 16,)) + block) * 2
    assert read(station.url("/live.m3u8"), tmp_path) == "Artist - Song\t"


def test_a_list_cannot_name_a_file_on_this_machine(station: Station, tmp_path: Path) -> None:
    secret = tmp_path / "secret.aac"
    secret.write_bytes(id3(frame("TIT2", "From the Disk")))
    station.files["/live.m3u8"] = media(("10,", secret.as_uri()))
    assert read(station.url("/live.m3u8"), tmp_path) == ""


def test_a_broadcasters_playlist_stays_the_first_road(tmp_path: Path) -> None:
    note = tmp_path / "url"
    note.write_text("https://streaming.abc-cdn.net.au/audio/hls/triplejnsw.m3u8", encoding="utf-8")
    run = subprocess.run([sys.executable, "-c",
                          "import runpy, sys\n"
                          "sys.path.insert(0, sys.argv[1])\n"
                          "import stationplaylist\n"
                          "stationplaylist.current = lambda *a, **k: ''\n"
                          "sys.argv = ['reader.py', sys.argv[2], '']\n"
                          "runpy.run_path(sys.path[0] + '/reader.py', run_name='__main__')\n",
                          str(UI), str(note)], capture_output=True, encoding="utf-8", timeout=30)
    assert run.returncode == 0, run.stderr
    assert run.stdout == "__STATION_PLAYLIST__\n"
