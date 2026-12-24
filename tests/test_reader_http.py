# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""What the title reader says to a station and what it makes of the answer.

Each test runs the real script as the widget does, with the address in a file,
against a station on the loopback that keeps every request it was sent. Each
runs twice, with a proxy named in the environment and without one: with one
the reader always asks through requests, without one only where its own short
road does not reach, and the two must come to the same titles.
"""

import base64
import gzip
import socket
import subprocess
import sys
import threading
import time
import zlib
from pathlib import Path

import pytest

READER = Path(__file__).resolve().parent.parent / "package" / "contents" / "ui" / "reader.py"
METAINT = 16

# Behind a proxy the reader needs requests; without it there is no road to compare with.
requests = pytest.importorskip("requests")
urllib3 = pytest.importorskip("urllib3")


def _host_with_a_space_is_refused() -> bool:
    try:
        urllib3.util.parse_url("http://a b/")
    except urllib3.exceptions.LocationParseError:
        return True
    return False


# Distributions ship libraries of different ages. An older one spells a few
# addresses its own way, and the reader leaves those to it.
two_slashes_kept = pytest.mark.skipif(
    requests.adapters.HTTPAdapter().request_url(requests.Request("GET", "http://a//b").prepare(), {}) != "//b",
    reason="requests before 2.34 folds two slashes at the start of a path")
space_refused = pytest.mark.skipif(
    not _host_with_a_space_is_refused(), reason="an older urllib3 looks a host with a space up like any other")
x_gzip_known = pytest.mark.skipif(
    "x-gzip" not in urllib3.response.HTTPResponse.CONTENT_DECODERS, reason="an older urllib3 leaves x-gzip packed")


def response(status="200 OK", headers=(), body=b"", version="1.1") -> bytes:
    head = "HTTP/%s %s\r\n" % (version, status) + "".join(line + "\r\n" for line in headers) + "\r\n"
    return head.encode("utf-8") + body


def blocks(title=b"Artist - Song", url=b"", count=2) -> bytes:
    meta = b"StreamTitle='" + title + b"';" + (b"StreamUrl='" + url + b"';" if url else b"")
    meta += b"\x00" * (-len(meta) % 16)
    return (b"\xff" * METAINT + bytes([len(meta) // 16]) + meta) * count


def titled(title=b"Artist - Song", url=b"", headers=()) -> bytes:
    return response(headers=["icy-metaint: %d" % METAINT, *headers], body=blocks(title, url))


def moved(location: str, code="302 Found", headers=(), close=True) -> bytes:
    return response(code, ["Location: " + location, "Content-Length: 0", *headers,
                           *(["Connection: close"] if close else [])])


class Station:
    """Answers on 127.0.0.1 by request target ("*" for any other) and keeps
    every request. An answer that does not say "Connection: close" and has a
    Content-Length of 0 leaves the connection open for the next request."""

    def __init__(self, answers=None, wait=0.0, login=None):
        self.answers = answers or {}
        self.wait = wait
        self.login = login
        self.asked: list[tuple[int, list[str]]] = []
        self._server = socket.create_server(("127.0.0.1", 0))
        self.port = self._server.getsockname()[1]
        self._connections = 0
        self._open: list[socket.socket] = []
        threading.Thread(target=self._accept, daemon=True).start()

    def url(self, path="/live", host="127.0.0.1", scheme="http") -> str:
        return "%s://%s:%d%s" % (scheme, host, self.port, path)

    def targets(self) -> list[str]:
        return [head[0].split(" ")[1] for _, head in self.asked]

    def header(self, name: str, request=0) -> str | None:
        for line in self.asked[request][1][1:]:
            key, _, value = line.partition(": ")
            if key.lower() == name.lower():
                return value
        return None

    def close(self):
        self._server.close()
        for conn in self._open:
            conn.close()

    def _accept(self):
        while True:
            try:
                conn, _ = self._server.accept()
            except OSError:
                return
            self._connections += 1
            self._open.append(conn)
            threading.Thread(target=self._serve, args=(conn, self._connections), daemon=True).start()

    def _serve(self, conn, number):
        try:
            conn.settimeout(30)
            seen = b""
            while True:
                while b"\r\n\r\n" not in seen:
                    part = conn.recv(4096)
                    if not part:
                        return
                    seen += part
                head, _, seen = seen.partition(b"\r\n\r\n")
                lines = head.decode("latin-1").split("\r\n")
                self.asked.append((number, lines))
                time.sleep(self.wait)
                target = lines[0].split(" ")[1]
                answer = self.answers.get(target, self.answers.get("*", b""))
                if self.login and "Authorization: " + self.login not in lines:
                    answer = response("401 Unauthorized")
                conn.sendall(answer)
                if b"Content-Length: 0" not in answer or b"Connection: close" in answer:
                    return
        except OSError:
            pass  # The reader hung up first.
        finally:
            conn.close()


@pytest.fixture
def station():
    made = []

    def start(answers=None, **options) -> Station:
        made.append(Station(answers, **options))
        return made[-1]

    yield start
    for one in made:
        one.close()


@pytest.fixture
def read(reader_road, tmp_path):
    """read(address) runs the reader as the widget does: the address in a file."""

    def run(address: str, previous="", timeout=60) -> subprocess.CompletedProcess[str]:
        where = tmp_path / "address"
        where.write_text(address, encoding="utf-8")
        return subprocess.run([sys.executable, str(READER), str(where), previous], capture_output=True,
                              text=True, encoding="utf-8", timeout=timeout)

    return run


@pytest.mark.parametrize("path", [
    "/live", "", "/a/live-128.mp3;stream.nsv?ua=On+Air&x=(1)", "/away", "/around", "/chunked"])
def test_a_poll_loads_neither_requests_nor_urllib3(station, read, monkeypatch, tmp_path, reader_road, path):
    # Importing them was most of what a poll cost, every five seconds.
    if reader_road != "no-proxy":
        pytest.skip("behind a proxy the reader needs requests")
    for name in ("requests", "urllib3"):
        (tmp_path / "trap" / name).mkdir(parents=True)
        (tmp_path / "trap" / name / "__init__.py").write_text("raise RuntimeError('%s was loaded')\n" % name)
    monkeypatch.setenv("PYTHONPATH", str(tmp_path / "trap"))
    live = station({"*": titled()})
    live.answers["/away"] = moved(live.url("/live", host="localhost"))
    live.answers["/around"] = moved("/live?again=1")
    live.answers["/chunked"] = response(headers=["icy-metaint: 16", "Transfer-Encoding: chunked"],
                                        body=_chunk(blocks()[:20]) + _chunk(blocks()[20:]) + b"0\r\n\r\n")
    got = read(live.url(path))
    assert got.stdout == "Artist - Song\t\n", got.stderr


# ---- what goes over the wire ---------------------------------------------

def test_the_station_is_asked_for_titles_in_the_same_words(station, read):
    live = station({"*": titled()})
    assert read(live.url()).stdout == "Artist - Song\t\n"
    head = live.asked[0][1]
    # requests offers br and zstd where it can read them; gzip and deflate always.
    assert [line.replace(", br", "").replace(", zstd", "") for line in head] == [
        "GET /live HTTP/1.1",
        "Host: 127.0.0.1:%d" % live.port,
        "User-Agent: VLC/3.0.20 LibVLC/3.0.20",
        "Accept-Encoding: gzip, deflate",
        "Accept: */*",
        "Connection: keep-alive",
        "Icy-MetaData: 1",
    ]


@pytest.mark.parametrize(("path", "target"), [
    ("/a b/./c/../%7Ed?q=ü&z=%zz#frag", "/a%20b/~d?q=%C3%BC&z=%25zz"),
    ("/x%2e%2e/%7e?", "/x../~"),
    ("/list;id=1?k=[2]&u=%2f+%2F", "/list;id=1?k=%5B2%5D&u=%2F+%2F"),
    ("/café/%c3%a9{|}", "/caf%C3%A9/%C3%A9%7B%7C%7D"),
    pytest.param("//double//slash", "//double//slash", marks=two_slashes_kept),
    ("/a/../live?x=1", "/live?x=1"),
    ("/./live", "/live"),
    ("/.hidden/live", "/.hidden/live"),
    ("", "/"),
    ("?only=query", "/?only=query"),
    ("/\"quoted\"<x>^`", "/%22quoted%22%3Cx%3E%5E%60"),
])
def test_an_address_is_sent_spelled_the_same_way(station, read, path, target):
    live = station({"*": titled()})
    assert read(live.url(path)).stdout == "Artist - Song\t\n"
    assert live.targets() == [target]


@pytest.mark.parametrize(("address", "host"), [
    ("HTTP://127.0.0.1:%d/live", "127.0.0.1:%d"),
    ("http://LocalHost:%d/live", "localhost:%d"),
    ("  http://127.0.0.1:0%d/live", "127.0.0.1:%d"),
])
def test_the_host_is_named_the_same_way(station, read, address, host):
    live = station({"*": titled()})
    assert read(address % live.port).stdout == "Artist - Song\t\n"
    assert live.header("Host") == host % live.port


# ---- redirects ------------------------------------------------------------

@pytest.mark.parametrize("code", ["301 Moved Permanently", "302 Found", "303 See Other",
                                  "307 Temporary Redirect", "308 Permanent Redirect"])
def test_every_kind_of_redirect_is_followed(station, read, code):
    live = station({"/live": titled()})
    live.answers["/door"] = moved(live.url(), code)
    got = read(live.url("/door"))
    assert got.stdout == "Artist - Song\t\n", got.stderr
    assert live.targets() == ["/door", "/live"]


@pytest.mark.parametrize(("location", "target"), [
    ("live", "/dir/live"),
    ("../live?a=%41#part", "/live?a=A"),
    ("/two words/é", "/two%20words/%C3%A9"),
    ("//127.0.0.1:{port}/away", "/away"),
    ("http://127.0.0.1:{port}/a/./b/../[c]", "/a/./b/../%5Bc%5D"),
    ("?page=2", "/dir/door?page=2"),
    # A "%" before two letters that are no number: every "%" is taken literally.
    ("/p%éé?k=%41", "/p%25%C3%A9%C3%A9?k=%2541"),
])
def test_a_location_is_resolved_the_same_way(station, read, location, target):
    live = station()
    live.answers["/dir/door"] = moved(location.format(port=live.port))
    live.answers["*"] = titled()
    got = read(live.url("/dir/door"))
    assert got.stdout == "Artist - Song\t\n", got.stderr
    assert live.targets()[-2:] == ["/dir/door", target]


def _chain(live: Station, hops: int) -> str:
    for hop in range(hops):
        live.answers["/r%d" % hop] = moved("/r%d" % (hop + 1))
    live.answers["/r%d" % hops] = titled()
    return live.url("/r0")


def test_thirty_redirects_are_followed(station, read):
    live = station()
    got = read(_chain(live, 30))
    assert got.stdout == "Artist - Song\t\n", got.stderr


def test_the_thirty_first_redirect_is_final(station, read):
    live = station()
    got = read(_chain(live, 31))
    assert got.stdout == "__NO_ICY__\n"
    assert got.stderr == "reader.py: TooManyRedirects for 127.0.0.1\n"


@pytest.mark.parametrize(("location", "name"), [
    ("mms://127.0.0.1/live", "InvalidSchema"),
    ("http://:1/live", "InvalidURL"),
    ("http://127.0.0.1:99999/live", "InvalidURL"),
])
def test_a_location_that_leads_nowhere_is_final(station, read, location, name):
    live = station({"*": moved(location)})
    got = read(live.url())
    assert got.stdout == "__NO_ICY__\n", got.stderr
    assert got.stderr == "reader.py: %s for 127.0.0.1\n" % name


@pytest.mark.parametrize("answer", [
    response("302 Found", ["Content-Length: 0"]),
    response("300 Multiple Choices", ["Location: /live", "Content-Length: 0"]),
    moved(""),
])
def test_a_redirect_nobody_can_follow_is_left_for_the_next_poll(station, read, answer):
    live = station({"*": answer})
    got = read(live.url())
    assert got.stdout == "", got.stderr
    assert got.stderr.startswith("reader.py: HTTP 30")
    assert len(live.asked) == 1


def test_a_redirect_that_leaves_its_connection_open_is_followed(station, read):
    live = station({"/door": moved("/live", close=False), "/live": titled()})
    assert read(live.url("/door")).stdout == "Artist - Song\t\n"
    assert live.targets() == ["/door", "/live"]


def test_a_redirect_whose_own_body_is_cut_is_still_followed(station, read):
    live = station({"/live": titled()})
    live.answers["/door"] = response("302 Found", ["Location: /live", "Content-Length: 100"], b"moved")
    got = read(live.url("/door"))
    assert got.stdout == "Artist - Song\t\n", got.stderr


@pytest.mark.parametrize("location", ["live", "/dir/live"])
def test_a_cookie_set_on_the_way_is_sent_along(station, read, location):
    live = station({
        "/dir/door": moved(location, headers=["Set-Cookie: ticket=7", "Set-Cookie: other=1; Path=/elsewhere"]),
        "/dir/live": titled(),
    })
    assert read(live.url("/dir/door")).stdout == "Artist - Song\t\n"
    assert live.header("Cookie", -1) == "ticket=7"


# ---- what the station answers -----------------------------------------------

@pytest.mark.parametrize(("status", "said"), [
    ("400 Bad Request", "__NO_ICY__\n"), ("401 Unauthorized", "__NO_ICY__\n"), ("404 Not Found", "__NO_ICY__\n"),
    ("403 Forbidden", ""), ("408 Request Timeout", ""), ("429 Too Many Requests", ""),
    ("500 Internal Server Error", ""), ("502 Bad Gateway", ""), ("503 Service Unavailable", ""),
    ("201 Created", ""), ("206 Partial Content", ""),
])
def test_an_answer_other_than_200_is_judged_the_same(station, read, status, said):
    live = station({"*": response(status, ["icy-metaint: 16"], blocks())})
    got = read(live.url())
    assert got.stdout == said, got.stderr
    assert got.stderr == "reader.py: HTTP %s for 127.0.0.1\n" % status.split()[0]


@pytest.mark.parametrize("headers", [[], ["icy-metaint: 0"], ["icy-metaint: 2000000"], ["icy-metaint: -5"]])
def test_a_station_without_usable_metadata_says_so(station, read, headers):
    live = station({"*": response(headers=headers, body=blocks())})
    got = read(live.url())
    assert got.stdout == "__NO_ICY__\n" and got.stderr == ""


def test_an_interval_that_is_no_number_is_final(station, read):
    live = station({"*": response(headers=["icy-metaint: many"], body=blocks())})
    got = read(live.url())
    assert got.stdout == "__NO_ICY__\n", got.stderr
    assert got.stderr.startswith("reader.py: unexpected ValueError: invalid literal")


@pytest.mark.parametrize(("sent", "shown"), [
    ("Björk - Jóga".encode(), "Björk - Jóga"),
    (b"Artist \x96 Song", "Artist – Song"),
    (b"Caf\x81 Song", "Caf\x81 Song"),
    (b"Tab\there - and\rthere", "Tab here - and there"),
])
def test_a_title_is_read_in_the_same_encodings(station, read, sent, shown):
    live = station({"*": titled(sent)})
    assert read(live.url()).stdout == shown + "\t\n"


def test_the_cover_address_comes_along_and_an_unchanged_line_is_not_repeated(station, read):
    live = station({"*": titled(url=b"http://covers.example/1.jpg")})
    got = read(live.url())
    assert got.stdout == "Artist - Song\thttp://covers.example/1.jpg\n"
    assert read(live.url(), previous="Artist - Song\thttp://covers.example/1.jpg").stdout == ""


@pytest.mark.parametrize("filler", [b"Unknown", b"UNKNOWN", b"Unknown - Unknown", b"-", b" -- ", b"n/a", b"None", b"null"])
def test_a_placeholder_ends_the_song_as_an_empty_title_does(station, read, filler):
    """Boom Radio UK says "Unknown" between two songs (2026-12-24). It was
    passed over in silence, so the song before stayed on the header, and the
    download button fetched that one."""
    live = station({"*": titled(filler)})
    got = read(live.url())
    assert got.stdout == "__ICY_CLEAR__\n" and got.stderr == ""


@pytest.mark.parametrize("song", [b"Unknown Pleasures", b"Joy Division - Unknown", b"Unknown - Beam Complete", b"None of Your Business"])
def test_a_song_with_a_placeholders_word_in_it_is_a_song(station, read, song):
    live = station({"*": titled(song)})
    assert read(live.url()).stdout == song.decode() + "\t\n"


def _raw_deflate(data: bytes) -> bytes:
    packer = zlib.compressobj(9, zlib.DEFLATED, -zlib.MAX_WBITS)
    return packer.compress(data) + packer.flush()


@pytest.mark.parametrize(("encoding", "pack"), [
    ("gzip", gzip.compress),
    pytest.param("x-gzip", gzip.compress, marks=x_gzip_known),
    ("deflate", zlib.compress),
    ("deflate", _raw_deflate),
    ("gzip", lambda data: gzip.compress(data[:20]) + gzip.compress(data[20:])),
    ("identity", bytes),
])
def test_a_packed_body_is_unpacked(station, read, encoding, pack):
    live = station({"*": response(headers=["icy-metaint: 16", "Content-Encoding: " + encoding],
                                  body=pack(blocks()))})
    got = read(live.url())
    assert got.stdout == "Artist - Song\t\n", got.stderr


def test_a_chunked_body_is_put_together(station, read):
    body = blocks()
    chunked = b"".join(b"%x\r\n%s\r\n" % (len(part), part) for part in (body[:7], body[7:30], body[30:]))
    live = station({"*": response(headers=["icy-metaint: 16", "Transfer-Encoding: chunked"],
                                  body=chunked + b"0\r\n\r\n")})
    assert read(live.url()).stdout == "Artist - Song\t\n"


def _chunk(data: bytes, declared: int | None = None) -> bytes:
    return b"%x\r\n%s\r\n" % (len(data) if declared is None else declared, data)


@pytest.mark.parametrize(("headers", "body", "early"), [
    # requests hands a body on 4096 bytes at a time, so a cut before that loses
    # what had arrived. The short road reads the title as it comes in.
    (["Content-Length: 100000"], blocks(), True),
    (["Content-Length: 100000"], blocks(count=200), False),
    (["Transfer-Encoding: chunked"], _chunk(blocks()), False),
    (["Transfer-Encoding: chunked"], _chunk(blocks(), 4000)[:-2], True),
])
def test_a_title_that_came_whole_survives_the_cut_after_it(station, read, reader_road, headers, body, early):
    live = station({"*": response(headers=["icy-metaint: 16", *headers], body=body)})
    got = read(live.url())
    assert got.stdout == ("" if early and reader_road != "no-proxy" else "Artist - Song\t\n"), got.stderr


@pytest.mark.parametrize("cut", [10, METAINT, METAINT + 1, METAINT + 20])
def test_a_title_that_is_cut_itself_is_not_shown(station, read, cut):
    live = station({"*": response(headers=["icy-metaint: 16", "Content-Length: 100000"], body=blocks()[:cut])})
    assert read(live.url()).stdout == ""
    assert len(live.asked) == 1


# ---- what goes wrong ------------------------------------------------------

def test_an_old_shoutcast_answer_gives_its_title(station, read):
    # SHOUTcast 1 opens with a status line of its own before ordinary headers;
    # http.client refuses it, and such a station played with no titles.
    head = b"ICY 200 OK\r\nicy-name: Old station\r\nicy-metaint: 16\r\n\r\n"
    live = station({"*": head + blocks()})
    got = read(live.url())
    assert got.stdout == "Artist - Song\t\n", got.stderr
    assert len(live.asked) == 1


@pytest.mark.parametrize("answer", [b"", b"ICY 404 Not Found\r\n\r\n", b"SSH-2.0-OpenSSH\r\n"])
def test_an_answer_that_is_no_http_is_left_for_the_next_poll(station, read, answer):
    live = station({"*": answer})
    got = read(live.url())
    assert got.stdout == "", got.stderr
    assert got.stderr.startswith("reader.py: transient ") and got.stderr.endswith(" for 127.0.0.1\n")
    # Icecast counts connections: a second one in the same breath may be one too many.
    assert len(live.asked) == 1


def test_a_body_that_does_not_unpack_is_called_that(station, read):
    live = station({"*": response(headers=["icy-metaint: 16", "Content-Encoding: gzip", "Content-Length: 100000"],
                                  body=blocks())})
    got = read(live.url())
    assert got.stdout == ""
    assert got.stderr == "reader.py: transient ContentDecodingError for 127.0.0.1\n"


def test_nobody_listening_is_left_for_the_next_poll(station, read):
    live = station()
    live.close()
    got = read(live.url())
    assert got.stdout == ""
    assert got.stderr.startswith("reader.py: transient ") and got.stderr.endswith(" for 127.0.0.1\n")


@pytest.mark.parametrize("name", ["station.invalid", "stäation.invalid"])
def test_a_name_nobody_has_is_left_for_the_next_poll(read, reader_road, name):
    if reader_road != "no-proxy":
        pytest.skip("behind a proxy the name is the proxy's to look up")
    got = read("http://%s/live" % name)
    assert got.stdout == "", got.stderr
    assert got.stderr.startswith("reader.py: transient ") and got.stderr.endswith(" for %s\n" % name)


def test_a_station_that_never_answers_is_given_ten_seconds(station, read):
    live = station(wait=25)
    started = time.monotonic()
    got = read(live.url())
    spent = time.monotonic() - started
    assert got.stdout == ""
    assert got.stderr.startswith("reader.py: transient ")
    assert 9 < spent < 18, spent


@pytest.mark.parametrize(("address", "name"), [
    ("mms://127.0.0.1/live", "InvalidSchema"),
    ("127.0.0.1:80/live", "InvalidSchema"),
    ("localhost:80", "InvalidSchema"),
    ("httpx://127.0.0.1/live", "InvalidSchema"),
    ("x.y", "MissingSchema"),
    pytest.param("not an address", "InvalidURL", marks=space_refused),
    ("http://", "InvalidURL"),
    ("http:/live", "InvalidURL"),
    ("http://127.0.0.1:99999/live", "InvalidURL"),
    ("http://127.0.0.1:port/live", "InvalidURL"),
    ("http://.example/live", "InvalidURL"),
    ("http://*.example/live", "InvalidURL"),
    ("http://[::1/live", "InvalidURL"),
    pytest.param("http://a b/live", "InvalidURL", marks=space_refused),
])
def test_an_address_that_is_none_is_final_without_asking(read, address, name):
    got = read(address)
    assert got.stdout == "__NO_ICY__\n", got.stderr
    assert got.stderr.startswith("reader.py: %s for " % name), got.stderr


@pytest.mark.parametrize("answer", [response("404 Not Found"), b"", moved("/live?key=SECRET")])
def test_a_token_in_the_address_stays_out_of_the_log(station, read, answer):
    live = station({"*": answer})
    got = read(live.url("/live?key=SECRET"))
    assert got.stderr and "SECRET" not in got.stderr + got.stdout


# ---- logins, proxies ------------------------------------------------------

def _basic(user: str, password: str) -> str:
    return "Basic " + base64.b64encode(("%s:%s" % (user, password)).encode("latin-1")).decode()


@pytest.mark.parametrize(("login", "sent"), [
    ("user:p%40ss@", _basic("user", "p@ss")), ("user:@", _basic("user", "")), ("user@", None),
])
def test_a_login_in_the_address_is_offered(station, read, login, sent):
    live = station({"*": titled()})
    assert read("http://%s127.0.0.1:%d/live" % (login, live.port)).stdout == "Artist - Song\t\n"
    assert live.header("Authorization") == sent


def test_a_password_kept_in_netrc_is_offered(station, read, tmp_path, monkeypatch):
    netrc = tmp_path / "netrc"
    netrc.write_text("machine 127.0.0.1 login keeper password of-netrc\n")
    monkeypatch.setenv("NETRC", str(netrc))
    live = station({"*": titled()})
    assert read("http://user:other@127.0.0.1:%d/live" % live.port).stdout == "Artist - Song\t\n"
    assert live.header("Authorization") == _basic("keeper", "of-netrc")


def test_a_station_that_asks_for_a_login_gets_the_one_in_netrc(station, read, tmp_path, monkeypatch):
    netrc = tmp_path / "netrc"
    netrc.write_text("machine 127.0.0.1 login keeper password of-netrc\n")
    monkeypatch.setenv("NETRC", str(netrc))
    live = station({"*": titled()}, login=_basic("keeper", "of-netrc"))
    got = read(live.url())
    assert got.stdout == "Artist - Song\t\n", got.stderr


@pytest.mark.parametrize(("host", "kept"), [("127.0.0.1", True), ("localhost", False)])
def test_a_login_does_not_follow_a_redirect_to_another_host(station, read, host, kept):
    live = station({"/live": titled()})
    live.answers["/door"] = moved(live.url(host=host))
    assert read("http://user:pw@127.0.0.1:%d/door" % live.port).stdout == "Artist - Song\t\n"
    assert (live.header("Authorization", 1) is not None) == kept


@pytest.mark.parametrize("name", ["http_proxy", "ALL_PROXY"])
def test_a_proxy_named_in_the_environment_is_asked(station, read, monkeypatch, reader_road, name):
    if reader_road != "no-proxy":
        pytest.skip("this one brings its own proxy")
    proxy = station({"*": titled()})
    monkeypatch.setenv(name, "http://127.0.0.1:%d" % proxy.port)
    assert read("http://station.invalid:1234/live").stdout == "Artist - Song\t\n"
    assert proxy.targets() == ["http://station.invalid:1234/live"]
