# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""Titles a station encoded as UTF-8 twice.

FinEst Radio sends "InglihÃ¤Ã¤l" for "Inglihääl" (curl gets the same), and
the cover search finds nothing under that. The reader puts such a title
right before the widget shows it or searches for it, and leaves every other
title as it was sent.
"""
import http.server
import struct
import subprocess
import sys
import threading
from pathlib import Path

import pytest

READER = Path(__file__).resolve().parent.parent / "package" / "contents" / "ui" / "reader.py"
METAINT = 16


def _twice(name: str, table: str = "cp1252") -> str:
    """`name` as a server sends it when it read its own UTF-8 as `table`."""
    raw = name.encode("utf-8")
    # Windows-1252 as servers read it: its five empty places stand for the
    # control characters of the same number.
    return "".join(chr(b) if b in (0x81, 0x8d, 0x8f, 0x90, 0x9d) else bytes([b]).decode(table) for b in raw)


def _field(kv: bytes) -> bytes:
    return struct.pack("<I", len(kv)) + kv


def _buffered(tmp_path, title: str) -> str:
    """The name the reader takes from a relay buffer holding one comment."""
    buf = tmp_path / "relay.buf"
    buf.write_bytes(b"OggS" + b"\x00" * 20 + _field(b"TITLE=" + title.encode("utf-8")) + b"\xf1audio" * 40)
    out = subprocess.run([sys.executable, str(READER), "--oggbuf", str(buf)],
                         capture_output=True, text=True, encoding="utf-8", timeout=20, check=True)
    return out.stdout.removesuffix("\t\n")


@pytest.mark.parametrize(("sent", "name"), [
    (_twice("Inglihääl"), "Inglihääl"),
    (_twice("Sigur Rós - Hoppípolla"), "Sigur Rós - Hoppípolla"),
    (_twice("Сплин - Спасибо"), "Сплин - Спасибо"),
    (_twice("Кино - Группа крови", "latin-1"), "Кино - Группа крови"),
    (_twice("Don’t Look Back"), "Don’t Look Back"),
])
def test_a_name_encoded_twice_is_put_right(tmp_path, sent, name):
    assert sent != name
    assert _buffered(tmp_path, sent) == name


@pytest.mark.parametrize("sent", [
    "MÃE",
    "São Paulo",
    "Ça ira",
    "Ça plane pour moi",
    "Jóhann Jóhannsson - Flight from the City",
    "Motörhead - Ace of Spades",
    "Кино - Группа крови",
    "Дельфин – Надя",
    "Live 🎵 Töö",
    # Half of it is as it should be: the whole line has to turn back.
    "Ööbik - " + _twice("Inglihääl"),
    "AC/DC - T.N.T.",
])
def test_any_other_name_stays_as_sent(tmp_path, sent):
    assert _buffered(tmp_path, sent) == sent


class _Station(http.server.BaseHTTPRequestHandler):
    meta = b""

    def do_GET(self):
        block = self.meta + b"\x00" * (-len(self.meta) % 16)
        self.send_response(200)
        self.send_header("icy-metaint", str(METAINT))
        self.send_header("Content-Type", "audio/mpeg")
        self.end_headers()
        self.wfile.write((b"\xff" * METAINT + bytes([len(block) // 16]) + block) * 3)

    def log_message(self, format, *args):
        pass


@pytest.fixture
def ask():
    """ask(meta) is what the reader prints for a station sending `meta`."""
    servers = []

    def run(meta: bytes) -> str:
        handler = type("Station", (_Station,), {"meta": meta})
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        servers.append(srv)
        out = subprocess.run([sys.executable, str(READER), "http://127.0.0.1:%d/live" % srv.server_address[1], ""],
                             capture_output=True, text=True, encoding="utf-8", timeout=30)
        return out.stdout

    yield run
    for srv in servers:
        srv.shutdown()
        srv.server_close()


@pytest.mark.usefixtures("reader_road")
def test_the_station_title_is_put_right_and_its_link_left(ask):
    sent = "StreamTitle='%s';StreamUrl='http://x.example/Ã¤';" % _twice("Nöep - Rooftop")
    assert ask(sent.encode("utf-8")) == "Nöep - Rooftop\thttp://x.example/Ã¤\n"


@pytest.mark.usefixtures("reader_road")
def test_a_title_in_latin_1_is_not_taken_for_one_encoded_twice(ask):
    assert ask("StreamTitle='Nöep - Ööbik';".encode("latin-1")) == "Nöep - Ööbik\t\n"
