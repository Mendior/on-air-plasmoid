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
        if not servers:
            handler = type("Station", (_Station,), {})
            srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
            threading.Thread(target=srv.serve_forever, daemon=True).start()
            servers.append(srv)
        srv = servers[0]
        srv.RequestHandlerClass.meta = meta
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


# Names written the way a web page writes them. A listener saw
# "Simon &amp; Garfunkel", and the history and the song search got the same.


# What is done with the name does not depend on the road it came by.
def one_road(test):
    road = pytest.mark.parametrize("reader_road", ["no-proxy"], indirect=True)
    return road(pytest.mark.usefixtures("reader_road")(test))


def _said(title: str) -> bytes:
    return f"StreamTitle='{title}';".encode()


@one_road
@pytest.mark.parametrize(("sent", "name"), [
    ("Simon &amp; Garfunkel", "Simon & Garfunkel"),
    ("&quot;Heroes&quot; &apos;77", "\"Heroes\" '77"),
    ("Beyonc&eacute; - Halo", "Beyoncé - Halo"),
    ("Guns N&#39; Roses", "Guns N' Roses"),
    ("Guns N&#x27; Roses", "Guns N' Roses"),
    ("Guns N&#X27; Roses", "Guns N' Roses"),
    ("Don&#146;t Stop", "Don’t Stop"),
    ("&lt;b&gt;x&lt;/b&gt;", "<b>x</b>"),
    ("&amp;", "&"),
    ("Part &frac12;", "Part ½"),
    ("AC&#x2f;DC", "AC/DC"),
    # one pass only
    ("Tom &amp;amp; Jerry", "Tom &amp; Jerry"),
    ("Tom &#38;amp; Jerry", "Tom &amp; Jerry"),
])
def test_a_name_written_for_a_web_page_is_plain_text(ask, sent, name):
    assert ask(_said(sent)) == name + "\t\n"


@one_road
@pytest.mark.parametrize("sent", [
    "Simon & Garfunkel",
    "AT&T - R&B Q&A",
    "Simon &amp Garfunkel",
    "&copy 2020",
    "Rock &not Roll",
    "&foo;",
    # a known name in front of an unknown one is still unknown
    "&notit;",
    "&#; &#x; & amp;",
])
def test_an_ampersand_that_is_no_whole_reference_stays(ask, sent):
    assert ask(_said(sent)) == sent + "\t\n"


@one_road
@pytest.mark.parametrize(("sent", "raw"), [
    ("&#9;", "\t"), ("&#10;", "\n"), ("&#13;", "\r"), ("&#x0A;", "\n"),
    ("&#32;", " "), ("&#0;", "\x00"), ("&#1;", "\x01"), ("&#x7F;", "\x7f"),
    ("&#28;", "\x1c"), ("&#31;", "\x1f"),
])
def test_a_character_written_as_a_reference_reads_as_the_character_itself(ask, sent, raw):
    for place in ("{}Song", "A{}B", "Song{}", "{}"):
        assert ask(_said(place.replace("{}", sent))) == ask(_said(place.replace("{}", raw))), place


@one_road
@pytest.mark.parametrize(("sent", "printed"), [
    ("A&#10;B", "A B\t\n"),
    ("A&#0;B", "A\x00B\t\n"),
    ("&#10;", "__ICY_CLEAR__\n"),
    ("&#32;&#9;", "__ICY_CLEAR__\n"),
    ("&nbsp;", ""),
    ("&#45;", "__ICY_CLEAR__\n"),
    ("A&nbsp;-&nbsp;B", "A\xa0-\xa0B\t\n"),
    # encoded twice as well as written for a web page
    ("N&Atilde;&para;ep", "Nöep\t\n"),
    ("N&Atilde;&para;ep&nbsp;", "Nöep\t\n"),
])
def test_what_a_reference_leaves_goes_through_the_usual_cleaning(ask, sent, printed):
    assert ask(_said(sent)) == printed


@one_road
def test_references_in_a_very_long_name(ask):
    assert ask(_said("&amp;" * 700)) == "&" * 700 + "\t\n"
    assert ask(_said("A &#" + "9" * 3000 + "; B")) == "A \ufffd B\t\n"


@one_road
def test_only_the_name_is_read_that_way(ask):
    sent = "StreamTitle='%s &amp; Co';StreamUrl='http://x.example/?a=1&amp;b=2';" % _twice("Nöep")
    assert ask(sent.encode("utf-8")) == "Nöep & Co\thttp://x.example/?a=1&amp;b=2\n"
    assert ask("StreamTitle='Nöep &amp; Ööbik';".encode("latin-1")) == "Nöep & Ööbik\t\n"


# A reference can stand for a mark such as a curly quote. Read first, it kept
# the bytes of the whole name from reading as UTF-8, and the artist stayed
# broken.
@one_road
@pytest.mark.parametrize(("sent", "name"), [
    (_twice("Beyoncé") + " - Don&rsquo;t", "Beyoncé - Don’t"),
    (_twice("Beyoncé") + " - Caf&eacute;", "Beyoncé - Café"),
    (_twice("Beyoncé") + " - Don&#8217;t", "Beyoncé - Don’t"),
    (_twice("Beyoncé") + " &ndash; Halo", "Beyoncé – Halo"),
    (_twice("Beyoncé", "latin-1") + " - Don&#x2019;t", "Beyoncé - Don’t"),
    # an unknown reference stays, the name around it is still put right
    (_twice("Beyoncé") + " - &foo;", "Beyoncé - &foo;"),
    (_twice("Beyoncé") + " &ndash; " * 300, "Beyoncé" + " – " * 300),
    # the artist put right still ends in a letter and a mark that read as UTF-8
    (_twice("BEYONCÉ’S") + " &ndash; HALO", "BEYONCÉ’S – HALO"),
    # and here it is the reference that brings such a mark
    (_twice("BEYONCÉ") + "&rsquo;S - HALO", "BEYONCÉ’S - HALO"),
    # a blank written as a reference is trimmed on this way too
    (_twice("Beyoncé") + " - Don&rsquo;t&nbsp;", "Beyoncé - Don’t"),
    # one half as bytes and the other as references
    (_twice("Beyoncé") + " - N&Atilde;&para;ep", "Beyoncé - Nöep"),
])
def test_a_name_encoded_twice_is_put_right_beside_a_reference(ask, sent, name):
    assert ask(_said(sent)) == name.strip() + "\t\n"


# Some capitals and the mark after them read as UTF-8 once more: "É’" would
# come out as "ɒ". A name put right is not read a second time.
@one_road
@pytest.mark.parametrize("name", [
    "BEYONCÉ’S - HALO",
    "YÖ… - Band",
    "JOSÉ®",
    # nothing but a wide blank, which still goes out as it is
    "\u2003",
])
def test_a_name_put_right_is_not_read_a_second_time(ask, name):
    assert ask(_said(_twice(name))) == name + "\t\n"
