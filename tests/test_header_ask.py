# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""A question about a station ends at the answer's headers and leaves nothing open.

Qt's XMLHttpRequest cannot let go of an answer that has no end: abort() and
destruction leave the reply downloading until the server hangs up (measured on
Qt 6.12.1), and six of those fill every connection Qt opens to one server. So
the search checks, the recovery, the logo hunt and the playlist unwrap run here
as the sources wire them, against local servers that count their own
connections. Nothing outside 127.0.0.0/8 is asked.
"""

import gzip
import json
import os
import re
import secrets
import select
import shutil
import socket
import struct
import subprocess
import threading
import time
import zlib
from pathlib import Path

import pytest

pytestmark = pytest.mark.slow

ROOT = Path(__file__).resolve().parents[1]
UI = ROOT / "package" / "contents" / "ui"
RUNNER = os.environ.get("QMLTESTRUNNER", "/usr/lib/qt6/bin/qmltestrunner")


# ── The local servers ───────────────────────────────────────────────────────

class Server:
    """One local server that counts the connections whose answer never ends."""

    def __init__(self, group, pages=None, default=None, host="127.0.0.1"):
        self.group, self.pages, self.default = group, pages or {}, default
        self.open, self.connections, self.asked, self.sent = 0, 0, [], 0
        self._lock = threading.Lock()
        self._socket = socket.socket()
        self._socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._socket.bind((host, 0))
        self._socket.listen(128)
        self.host, self.port = self._socket.getsockname()
        threading.Thread(target=self._accept, daemon=True).start()

    def url(self, path="/"):
        return f"http://{self.host}:{self.port}{path}"

    def close(self):
        for act in (lambda: self._socket.shutdown(socket.SHUT_RDWR), self._socket.close):
            try:
                act()
            except OSError:
                pass

    def _accept(self):
        while True:
            try:
                conn, _ = self._socket.accept()
            except OSError:
                return
            with self._lock:
                self.connections += 1
            threading.Thread(target=self._serve, args=(conn,), daemon=True).start()

    def _serve(self, conn):
        buffer = b""
        try:
            conn.settimeout(60)
            while True:
                while b"\r\n\r\n" not in buffer:
                    data = conn.recv(65536)
                    if not data:
                        return
                    buffer += data
                head, buffer = buffer.split(b"\r\n\r\n", 1)
                lines = head.decode("latin-1").split("\r\n")
                path = lines[0].split(" ")[1]
                self.asked.append(path)
                page = self.pages.get(path, self.default) or answer(b"gone", status="404 Not Found")
                if not page(self, conn, lines[1:]):
                    return
        except OSError:
            pass
        finally:
            conn.close()

    def hold(self, conn, chunk=b"", pause=0.05):
        """Keep the connection until the client closes it, sending chunk."""
        with self._lock:
            self.open += 1
        try:
            while True:
                if select.select([conn], [], [], pause)[0] and not conn.recv(4096):
                    return
                if chunk:
                    conn.sendall(chunk)
                    with self._lock:
                        self.sent += len(chunk)
        except OSError:
            pass
        finally:
            with self._lock:
                self.open -= 1


def answer(body=b"", ctype="text/html", status="200 OK", headers=(), chunked=False):
    """A whole answer, after which the connection stays for the next question."""
    def page(server, conn, request):
        head = [f"HTTP/1.1 {status}", f"Content-Type: {ctype}", *headers]
        if chunked:
            head.append("Transfer-Encoding: chunked")
            payload = b"%x\r\n%s\r\n0\r\n\r\n" % (len(body), body)
        else:
            head.append(f"Content-Length: {len(body)}")
            payload = body
        conn.sendall(("\r\n".join(head) + "\r\n\r\n").encode() + payload)
        return True
    return page


def redirect(location, status="302 Found", headers=()):
    return answer(status=status, headers=(f"Location: {location}", *headers))


def stream(ctype="audio/mpeg", size=4096, pause=0.05):
    """A station: headers, then sound for as long as anyone reads."""
    def page(server, conn, request):
        conn.sendall(f"HTTP/1.0 200 OK\r\nContent-Type: {ctype}\r\n\r\n".encode())
        server.hold(conn, b"\0" * size, pause)
        return False
    return page


def flood(ctype):
    """A stream fast enough to pass every read cap within a second."""
    return stream(ctype, size=65536, pause=0.01)


def silent(server, conn, request):
    server.hold(conn)
    return False


def hangup(server, conn, request):
    """Closes without a word."""
    return False


class Net:
    """The servers of one test, and the desk the QML side asks about them."""

    def __init__(self):
        self.servers = []
        self.desk = Server("desk", default=self._report)

    def server(self, group, pages=None, default=None, host="127.0.0.1"):
        made = Server(group, pages, default, host)
        self.servers.append(made)
        return made

    def _report(self, desk, conn, request):
        held, asked, sent = {}, {}, {}
        for server in self.servers:
            held[server.group] = held.get(server.group, 0) + server.open
            asked[server.group] = asked.get(server.group, 0) + len(server.asked)
            sent[server.group] = sent.get(server.group, 0) + server.sent
        report = {"open": {k: v for k, v in sorted(held.items()) if v}, "asked": asked, "sent": sent}
        return answer(json.dumps(report).encode(), ctype="application/json")(desk, conn, request)

    def close(self):
        for server in [*self.servers, self.desk]:
            server.close()


@pytest.fixture
def net():
    made = Net()
    yield made
    made.close()


@pytest.fixture(scope="module", autouse=True)
def _runner():
    if not os.access(RUNNER, os.X_OK):
        pytest.skip(f"no Qt 6 qmltestrunner at {RUNNER}")


@pytest.fixture
def curl():
    """The questions go through curl 8.4 or newer; an older one is not asked."""
    path = shutil.which("curl")
    said = subprocess.run([path, "-q", "-V"], capture_output=True, text=True).stdout if path else ""
    version = re.match(r"curl (\d+)\.(\d+)", said)
    if not version or (int(version[1]), int(version[2])) < (8, 4):
        pytest.skip("no curl 8.4 or newer")
    return path


# ── The shipped wiring ──────────────────────────────────────────────────────

def source(name):
    return (UI / name).read_text(encoding="utf-8")


def one(pattern, text):
    found = re.findall(pattern, text, re.M)
    assert len(found) == 1, pattern
    return found[0]


def function(name):
    return one(rf"(?ms)^    function {name}\(.*?^    \}}", source("main.qml"))


def header_lines(name):
    """The file's own HeaderAsk and what hands its requests on, where it has them."""
    return "\n".join(re.findall(r"(?m)^    (?:ARP\.)?HeaderAsk \{.*\}$|^    readonly property var headerRequest:.*$",
                                source(name)))


def view(name, component):
    """A results view's StationAvailability as that view declares it, in a page of its own."""
    text = source(name)
    block = one(r"(?ms)^    (?:ARP\.)?StationAvailability \{\n.*?^    \}", text)

    def field(key):
        return one(rf"^        {key}: (.*)$", block)

    make = field("makeRequest")
    # A page with request factories of its own keeps them in the harness too.
    own = "\n".join(re.findall(r"(?m)^    property var make\w*: .*$", text))
    if own:
        make = make.replace("root.", "page.")
    return f"""
    Component {{
        id: {component}
        Item {{
            id: page
            property alias rows: rows
            property alias checks: checks
{header_lines(name)}
{own}
            ListModel {{ id: rows }}
            StationAvailability {{
                id: checks
                model: rows
                timerOwner: root
                makeRequest: {make}
                addressRole: {field("addressRole")}
                fallbackRole: {field("fallbackRole")}
            }}
        }}
    }}"""


POPUP = ("FullRepresentation.qml", "popupView")
SETTINGS = ("config/configSearch.qml", "settingsView")


def settings_logo():
    block = one(r"(?ms)^    ARP\.LogoHunt \{\n.*?^    \}", source("config/configGeneral.qml"))
    return f"""
    Component {{
        id: settingsLogo
        Item {{
            property alias hunt: logoHunt
{header_lines("config/configGeneral.qml")}
{block}
        }}
    }}"""


def wiring():
    main = source("main.qml")
    guard = one(r"(?ms)^    Component \{\n        id: xhrTimeoutGuard\n.*?^    \}", main)
    return "\n".join([
        guard, function("_armXhrTimeout"), function("_clearXhrTimeout"),
        header_lines("main.qml"),
        one(r"^    KinHunt \{ id: kinHunt.*$", main),
        one(r"^    LogoHunt \{ id: logoHunt.*$", main),
        function("_unwrapPlaylist"),
        view(*POPUP), view(*SETTINGS), settings_logo(),
    ])


QML = """
import QtQuick
import QtTest
import org.kde.plasma.plasma5support as P5Support
import "ui"
import "ui" as ARP
import "ui/FaviconLogic.js" as FaviconLogic
import "ui/HealLogic.js" as HealLogic
import "ui/HostGuard.js" as HostGuard
import "ui/PlaylistLogic.js" as PlaylistLogic
import "ui/TableLogic.js" as TableLogic

TestCase {
    id: root
    name: "HeaderAsk"

    function held() {
        let reply = null
        const xhr = new XMLHttpRequest()
        xhr.onreadystatechange = function() { if (xhr.readyState === xhr.DONE) reply = JSON.parse(xhr.responseText) }
        xhr.open("GET", "DESK")
        xhr.send()
        tryVerify(function() { return reply !== null }, 5000)
        return reply
    }
    // Two seconds after an action no endless answer of its own is still open.
    function noneHeld() {
        wait(2000)
        compare(JSON.stringify(held().open), "{}", "endless answers still open 2 s after the action")
    }
    // A stream asked about by its headers is never read: the bounded read
    // would let it go as well, but only after half a megabyte.
    function unread(group) {
        const sent = held().sent[group]
        verify(sent < 131072, group + " was downloaded: " + sent + " bytes")
    }
    function add(page, address) {
        const row = {alive: -1}
        row[page.checks.addressRole] = address
        row[page.checks.fallbackRole] = ""
        page.rows.append(row)
    }
    function marked(page) {
        let n = 0
        for (let i = 0; i < page.rows.count; ++i) if (page.rows.get(i).alive === 1) n++
        return n
    }
    function judged(page, addresses) {
        return addresses.every(address => page.checks.verdicts[address] !== undefined)
    }
    function probed(address) {
        let got = null
        kinHunt.probe(address, function(status, type, landed) { got = [status, type, landed] })
        tryVerify(function() { return got !== null }, 10000)
        return got
    }
    function looked(move) {
        let got = ""
        kinHunt.proof(move, function(verdict) { got = verdict })
        tryVerify(function() { return got !== "" }, 10000)
        return got
    }
    function unwrapped(address) {
        let got = null
        _unwrapPlaylist(address, function(url) { got = url })
        tryVerify(function() { return got !== null }, 10000)
        return got
    }
    function hunted(hunt, call, homepage) {
        let got = null
        if (call === "readPage") hunt.readPage(homepage, function(images) { got = images })
        else hunt.huntHomepage(homepage, function(url) { got = url }, "Test FM")
        tryVerify(function() { return got !== null }, 60000)
        return got
    }
WIRING
CASES
}
"""


def run(tmp_path, net, cases, path=None, extra=None):
    """The cases over the shipped pieces, with 127.0.0.1 standing in for the open net."""
    ui = tmp_path / "ui"
    shutil.copytree(UI, ui, ignore=shutil.ignore_patterns("__pycache__"))
    guard = ui / "HostGuard.js"
    text = guard.read_text(encoding="utf-8")
    gate = "function isPrivateHost(host) {\n"
    assert text.count(gate) == 1
    guard.write_text(text.replace(gate, gate + '    if (host === "127.0.0.1") return false;\n'), encoding="utf-8")
    qml = QML.replace("DESK", net.desk.url("/report")).replace("WIRING", wiring()).replace("CASES", cases)
    (tmp_path / "tst_headerask.qml").write_text(qml, encoding="utf-8")
    env = {k: v for k, v in os.environ.items() if "proxy" not in k.lower()}
    env.update(QT_QPA_PLATFORM="offscreen", QT_FORCE_STDERR_LOGGING="1", **(extra or {}))
    if path is not None:
        env["PATH"] = str(path)
    result = subprocess.run([RUNNER, "-input", str(tmp_path / "tst_headerask.qml")], env=env, cwd=tmp_path,
                            capture_output=True, text=True, errors="replace", timeout=120)
    said = result.stdout + result.stderr
    assert result.returncode == 0, said
    # A callback that throws fails no compare; it has to fail the test.
    assert not re.search(r"\b(TypeError|ReferenceError):", said), said


def js(value):
    return json.dumps(value)


# ── Nothing is left downloading ─────────────────────────────────────────────

@pytest.mark.parametrize("name", [POPUP[1], SETTINGS[1]])
def test_a_search_leaves_no_station_downloading(tmp_path, net, curl, name):
    urls = [net.server(f"station {i}", default=stream()).url(f"/{i}") for i in range(6)]
    run(tmp_path, net, """
    function test_case() {
        const page = createTemporaryObject(%s, root)
        for (const url of %s) add(page, url)
        page.checks.check()
        tryVerify(function() { return marked(page) === 6 }, 15000)
        noneHeld()
    }""" % (name, js(urls)))


def test_recovery_questions_leave_nothing_open(tmp_path, net, curl):
    live = net.server("station", default=stream()).url("/live")
    quiet = net.server("silent", default=silent).url("/quiet")
    run(tmp_path, net, """
    function test_case() {
        compare(probed(%s)[0], 200)
        compare(probed(%s)[0], 0)
        noneHeld()
    }""" % (js(live), js(quiet)))


@pytest.mark.parametrize("hunt", ["popup", "settings"])
def test_a_homepage_that_is_the_stream_is_let_go(tmp_path, net, curl, hunt):
    home = net.server("station", default=stream()).url("/")
    run(tmp_path, net, """
    function test_case() {
        const hunt = %s
        compare(hunted(hunt, "huntHomepage", %s), "")
        compare(hunted(hunt, "readPage", %s).length, 0)
        noneHeld()
        unread("station")
    }""" % ("logoHunt" if hunt == "popup" else "createTemporaryObject(settingsLogo, root).hunt",
            js(home), js(home)))


def test_logo_candidates_that_are_streams_are_not_downloaded(tmp_path, net, curl):
    site = net.server("site", pages={"/home": answer(b"<html><head></head></html>")}, default=stream())
    run(tmp_path, net, """
    function test_case() {
        compare(hunted(logoHunt, "huntHomepage", %s), "")
        noneHeld()
        unread("site")
    }""" % js(site.url("/home")))


def test_a_playlist_address_that_is_the_stream_is_handed_to_the_player(tmp_path, net, curl):
    live = net.server("station", default=stream()).url("/voice.m3u")
    run(tmp_path, net, """
    function test_case() {
        compare(unwrapped(%s), %s)
        noneHeld()
        unread("station")
    }""" % (js(live), js(live)))


# A page, a picture or a list by its headers, and no end after them. The
# headers cannot tell these from real ones, so only the read's own limit of
# bytes and time lets go of them.
def test_an_endless_page_picture_or_list_is_let_go(tmp_path, net, curl):
    page = net.server("page", default=flood("text/html")).url("/")
    pictures = net.server("picture", pages={
        "/home": answer(b'<html><head><link rel="icon" href="/icon.png"></head></html>'),
    }, default=flood("image/png")).url("/home")
    fast = net.server("fast", default=flood("audio/x-mpegurl")).url("/fast.m3u")
    trickle = net.server("trickle", default=stream("audio/x-scpls", size=8, pause=0.2)).url("/trickle.pls")
    run(tmp_path, net, """
    function test_case() {
        compare(hunted(logoHunt, "readPage", %s).length, 0)
        compare(hunted(logoHunt, "huntHomepage", %s), "")
        compare(unwrapped(%s), %s)
        compare(unwrapped(%s), %s)
        noneHeld()
    }""" % (js(page), js(pictures), js(fast), js(fast), js(trickle), js(trickle)))


# The Playing page reads an address without a picture's ending itself
# (CoverBytes). A station's stream given as its icon is such an address.
@pytest.mark.parametrize("road", [flood("image/png"), flood("audio/mpeg"), stream("audio/mpeg", pause=0.25)],
                         ids=["an endless picture", "a fast stream", "a slow stream"])
def test_a_playing_page_picture_that_never_ends_is_let_go(tmp_path, net, curl, road):
    url = net.server("icon", default=road).url("/listen")
    run(tmp_path, net, """
    Component { id: picture; CoverImage { width: 100; height: 100 } }
    function test_case() {
        const cover = createTemporaryObject(picture, root, {source: %s})
        tryVerify(function() { return cover.status === Image.Error }, 20000, "still reading")
        noneHeld()
    }""" % js(url))


def test_playlists_are_read_as_before(tmp_path, net, curl):
    pls = b"[playlist]\nFile1=http://radio.example/live\n"
    public = net.server("public", pages={
        "/radio.pls": answer(pls, ctype="audio/x-scpls"),
        "/as-sound.pls": answer(pls, ctype="audio/mpeg"),
        "/chunked.m3u": answer(b"http://radio.example/live\n", ctype="text/plain", chunked=True),
        "/moved.pls": redirect("/radio.pls"),
    })
    # A home server: 127.0.0.2 is private to the guard, and asked by name.
    home = net.server("home", host="127.0.0.2", pages={
        "/list.m3u": answer(b"http://radio.example/live\n", ctype="audio/x-mpegurl"),
        "/moved.m3u": redirect("/stream"),
        "/stream": stream(),
    })
    lists = [public.url(p) for p in ("/radio.pls", "/as-sound.pls", "/chunked.m3u", "/moved.pls")]
    run(tmp_path, net, """
    function test_case() {
        for (const list of %s) compare(unwrapped(list), "http://radio.example/live", list)
        compare(unwrapped(%s), "http://radio.example/live")
        compare(unwrapped(%s), %s)
        noneHeld()
    }""" % (js(lists), js(home.url("/list.m3u")), js(home.url("/moved.m3u")), js(home.url("/moved.m3u"))))


def png(side):
    """The first bytes of a square PNG, which is all the picture check reads."""
    return (b"\x89PNG\r\n\x1a\n\0\0\0\x0dIHDR" + struct.pack(">II", side, side)
            + bytes([8, 6, 0, 0, 0, 0, 0, 0, 0]))


def drawn_png(side=32):
    """A square PNG Qt can decode."""
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", side, side, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress((b"\0" + b"\x3b\xee\x96" * side) * side)) + chunk(b"IEND", b""))


def blind_curl(tmp_path):
    """A curl that passes the version check and then reaches nothing, as one
    without the desktop's proxy would."""
    bin_dir = tmp_path / "blind"
    bin_dir.mkdir()
    (bin_dir / "curl").write_text(
        "#!/bin/sh\n"
        'for a in "$@"; do [ "$a" = -V ] && { echo "curl 8.24.0 (test)"; exit 0; }; done\n'
        # The six fields a body read asks for, the code first, as curl prints
        # them for a server it never reached.
        "printf '000\\n\\n\\n\\n\\n\\n'\n"
        "exit 7\n")
    (bin_dir / "curl").chmod(0o755)
    return f"{bin_dir}:{os.environ['PATH']}"


@pytest.mark.parametrize("road", ["curl", "no curl", "a curl that reaches nothing"])
def test_pages_pictures_and_lists_read_the_same_by_either_road(tmp_path, net, request, road):
    path = None
    if road == "curl":
        request.getfixturevalue("curl")
    elif road == "no curl":
        path = tmp_path / "bin"
        path.mkdir()
    else:
        path = blind_curl(tmp_path)

    def gated(server, conn, lines):
        if any("gate=open" in line for line in lines if line.lower().startswith("cookie:")):
            return answer(b"[playlist]\nFile1=http://radio.example/live\n", ctype="audio/x-scpls")(server, conn, lines)
        return answer(status="403 Forbidden")(server, conn, lines)

    home = (b'<html><head><link rel="icon" sizes="1024x1024" href="/huge.png">'
            b'<link rel="apple-touch-icon" href="/moved.png"></head></html>')
    big = b'<html><head><link rel="apple-touch-icon" href="/icon.png"></head><body>' + b"x" * 600000
    site = net.server("site", pages={
        "/": answer(gzip.compress(home), headers=("Content-Encoding: gzip",)),
        "/huge.png": answer(png(1024) + bytes(600000), ctype="image/png"),
        "/moved.png": redirect("/icon.png"),
        "/icon.png": answer(png(180), ctype="image/png"),
    })
    landlord = net.server("big", pages={"/": answer(big), "/icon.png": answer(png(180), ctype="image/png")})
    lists = net.server("list", pages={
        "/gate.pls": redirect("/landing", headers=("Set-Cookie: gate=open; Path=/",)), "/landing": gated})
    covers = net.server("covers", pages={
        "/cover": answer(drawn_png(), ctype="image/png"),
        "/chunked": answer(drawn_png(), ctype="image/png", chunked=True),
        # Past the limit: the address goes to Image, which reads it to the end.
        "/large": answer(drawn_png() + bytes(2097152), ctype="image/png"),
    })
    run(tmp_path, net, """
    Component { id: picture; CoverImage { width: 100; height: 100 } }
    function test_case() {
        compare(hunted(logoHunt, "huntHomepage", %s), %s)
        compare(hunted(logoHunt, "huntHomepage", %s), %s)
        compare(unwrapped(%s), "http://radio.example/live")
        for (const address of %s) {
            const cover = createTemporaryObject(picture, root, {source: address})
            tryCompare(cover, "status", Image.Ready, 20000)
            compare(cover.natural, Qt.size(32, 32))
        }
        noneHeld()
    }""" % (js(site.url("/")), js(site.url("/moved.png")), js(landlord.url("/")), js(landlord.url("/icon.png")),
            js(lists.url("/gate.pls")), js([covers.url(p) for p in ("/cover", "/chunked", "/large")])), path=path)


def test_a_bounded_read_stays_out_of_private_space(tmp_path, net, curl):
    private = net.server("private", host="127.0.0.2", default=answer(b"secret"))
    hop = net.server("public", pages={"/hop": redirect(private.url("/inside"))}).url("/hop")
    run(tmp_path, net, """
    function test_case() {
        const read = headerAsk.bounded(1000, false, 4000)
        let over = null
        read.onreadystatechange = function() {
            if (read.readyState === read.DONE) over = [read.status, read.responseURL]
        }
        read.open("GET", %s)
        read.send()
        tryVerify(function() { return over !== null }, 10000)
        compare(over, [302, %s])
        compare(held().asked.private, 0, "the read followed into private space")
    }""" % (js(hop), js(private.url("/inside"))))


def test_the_recorder_is_told_what_a_list_held(tmp_path, net, curl):
    """An .m3u that holds HLS media is played as HLS, and the recorder reads it
    as HLS only if it hears so."""
    hls = b"#EXTM3U\n#EXT-X-TARGETDURATION:6\n#EXTINF:6,\nseg0.ts\n"
    public = net.server("public", pages={
        "/live.m3u": answer(hls, ctype="audio/x-mpegurl"),
        "/radio.pls": answer(b"[playlist]\nFile1=http://radio.example/live\n", ctype="audio/x-scpls"),
    })
    live, pls = public.url("/live.m3u"), public.url("/radio.pls")
    run(tmp_path, net, """
    function told(address) {
        let got = null
        _unwrapPlaylist(address, function(url, kind) { got = [url, kind] })
        tryVerify(function() { return got !== null }, 10000)
        return got
    }
    function test_case() {
        compare(told(%s), [%s, "hls"])
        compare(told(%s), ["http://radio.example/live", "entry"])
        noneHeld()
    }""" % (js(live), js(live), js(pls)))


# ── One server's eight stations, and the second look ────────────────────────

def test_eight_stations_on_one_server_all_get_their_mark(tmp_path, net, curl):
    server = net.server("station", default=stream())
    urls = [server.url(f"/{i}") for i in range(8)]
    run(tmp_path, net, """
    function test_case() {
        const page = createTemporaryObject(popupView, root)
        for (const url of %s) add(page, url)
        page.checks.check()
        tryVerify(function() { return marked(page) === 8 }, 9000, "not every station got its mark")
        noneHeld()
    }""" % js(urls))


def test_a_live_address_is_not_given_up_after_six_checks(tmp_path, net, curl):
    cdn = net.server("cdn", default=stream())
    guesses = [cdn.url(f"/guess{i}") for i in range(6)]
    run(tmp_path, net, """
    function test_case() {
        for (const url of %s) probed(url)
        const move = {oldUrl: %s, newUrl: %s}
        let verdict = "again"
        for (let i = 0; i < 6 && verdict === "again"; ++i) verdict = looked(move)
        compare(verdict, "keep", "a station that is playing was given up")
        noneHeld()
    }""" % (js(guesses), js(cdn.url("/saved")), js(cdn.url("/new"))))


# ── Gone, silent, and nothing to ask with ───────────────────────────────────

def test_a_gone_station_goes_and_a_silent_one_stays_unmarked(tmp_path, net, curl):
    gone = net.server("gone").url("/gone")
    quiet = net.server("silent", default=silent).url("/quiet")
    run(tmp_path, net, """
    function test_case() {
        const page = createTemporaryObject(popupView, root)
        const urls = %s
        for (const url of urls) add(page, url)
        page.checks.check()
        tryVerify(function() { return judged(page, urls) }, 15000)
        tryCompare(page.rows, "count", 1)
        compare(page.rows.get(0).url, urls[1])
        compare(page.rows.get(0).alive, -1)
        noneHeld()
    }""" % js([gone, quiet]))


@pytest.fixture(params=["missing", "old"])
def unfit(request, tmp_path):
    """A PATH with no curl, or with one too old to be trusted that would answer."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    if request.param == "old":
        real = shutil.which("curl")
        if not real:
            pytest.skip("no curl to stand behind the old one")
        (bin_dir / "curl").write_text(
            "#!/bin/sh\n"
            'for a in "$@"; do [ "$a" = -V ] && { echo "curl 8.3.0 (test)"; exit 0; }; done\n'
            f'exec {real} "$@"\n')
        (bin_dir / "curl").chmod(0o755)
    return bin_dir


def test_without_a_usable_curl_no_station_is_condemned(tmp_path, net, unfit):
    server = net.server("station", pages={
        "/live": stream(),
        "/list.pls": answer(b"[playlist]\nFile1=http://radio.example/live\n", ctype="audio/x-scpls"),
    })
    urls = [server.url("/gone"), server.url("/live")]
    run(tmp_path, net, """
    function test_case() {
        const page = createTemporaryObject(popupView, root)
        const urls = %s
        for (const url of urls) add(page, url)
        page.checks.check()
        tryVerify(function() { return judged(page, urls) }, 15000)
        wait(200)
        compare(page.rows.count, 2, "a station was removed")
        compare(page.rows.get(0).alive, -1)
        compare(page.rows.get(1).alive, -1)
        const move = {oldUrl: urls[0], newUrl: urls[1]}
        for (let i = 0; i < 4; ++i) compare(looked(move), "again", "a station was given up")
        compare(unwrapped(%s), "http://radio.example/live")
    }""" % (js(urls), js(server.url("/list.pls"))), path=unfit)


HEAL = """
    function i18n(text) { return text }
    property bool isError: false
    Timer { id: errorTimer }
    property string _healPendingUrl: ""
    property string _healOrigUrl: ""
    property bool _healByUuid: true
    property bool _healPendingExact: true
    property string _healPendingFavicon: ""
    property string _healPendingWho: ""
    property bool _healProven: false
    function _healClearPending() { }
    property var _healRun: null
    property int _healRetryAttempts: 0
    Timer { id: healRetryTimer }
    Timer { id: healProofTimer }
    function _hostOf(url) { return HostGuard.hostOf(url) }
    function _baseDomain(host) { return host }
    property string _healBackupFor: ""
    function notify() { }
    property var _healDeadSince: ({})
    property var _healLater: null
    property var alarmEngine: ({retargetStation: function() { }})
    property var recordingEngine: ({retargetStation: function() { }, moveHome: function() { }})
    property var cfg: ({servers: ""})
    property bool _reorderKeepPlaying: false
    ListModel { id: stationsModel }
    property string currentStation: "Test FM"
    property string _currentOrigUrl: ""
    property string _currentUnwrappedUrl: ""
    property string _currentResolvedUrl: ""
    property string currentStationFavicon: ""
    property int lastPlay: -1
    property var _orphanOrder: null
COMMIT
    function test_case() {
        wait(1500)
        const gone = "http://old.radio.example/live", moved = "http://new.radio.example/live"
        cfg.servers = JSON.stringify([{name: "Test FM", hostname: gone, uuid: "u"}])
        _healOrigUrl = gone
        _healPendingUrl = moved
        // An hour of silence: the one road that writes without a second look.
        _healDeadSince[gone] = Date.now() - 3600000
        _healCommit()
        compare(JSON.parse(cfg.servers)[0].hostname, EXPECTED === "moved" ? moved : gone)
    }
"""


def heal(tmp_path, net, expected, path=None):
    commit = function("_healCommit").replace("Plasmoid.configuration.", "cfg.")
    run(tmp_path, net, HEAL.replace("COMMIT", commit).replace("EXPECTED", js(expected)), path=path)


def test_recovery_writes_the_new_address(tmp_path, net, curl):
    heal(tmp_path, net, "moved")


def test_recovery_writes_no_address_without_a_usable_curl(tmp_path, net, unfit):
    heal(tmp_path, net, "kept", path=unfit)


# ── Whether anybody answered ────────────────────────────────────────────────

def test_a_look_tells_whether_anybody_answered(tmp_path, net, curl):
    quiet = net.server("silent", default=silent).url("/quiet")
    cut = net.server("hangup", default=hangup).url("/cut")
    gone = net.server("gone").url("/gone")
    live = net.server("station", default=stream()).url("/live")
    run(tmp_path, net, """
    function looks(url, ms) {
        let got = null
        headerAsk.look(url, "OnAir/test", ms, function(worth, silent) { got = [worth, silent] })
        tryVerify(function() { return got !== null }, 10000, url)
        return JSON.stringify(got)
    }
    function test_case() {
        compare(looks(%s, 1000), "[false,true]", "a server that says nothing")
        compare(looks(%s, 5000), "[true,true]", "a server that hangs up")
        compare(looks(%s, 5000), "[true,false]", "a page that is not there")
        compare(looks(%s, 5000), "[false,false]", "a station")
        noneHeld()
    }""" % (js(quiet), js(cut), js(gone), js(live)))


@pytest.mark.parametrize("hunt", ["popup", "settings"])
def test_a_homepage_nobody_answers_is_not_asked_for_icons(tmp_path, net, curl, hunt):
    site = net.server("site", default=hangup)
    run(tmp_path, net, """
    function test_case() {
        const hunt = %s
        compare(hunted(hunt, "huntHomepage", %s), "")
        noneHeld()
    }""" % ("logoHunt" if hunt == "popup" else "createTemporaryObject(settingsLogo, root).hunt",
            js(site.url("/home"))))
    assert set(site.asked) == {"/home"}, site.asked


# ── What reaches the command line ───────────────────────────────────────────

@pytest.mark.parametrize("ask", ["page.checks.makeRequest()", "headerAsk.bounded(1000, true, 8000)"],
                         ids=["asked", "read"])
def test_the_address_is_on_no_command_line_while_the_station_thinks(tmp_path, net, curl, ask):
    """A listener's key often rides in the address, and any account on the
    computer can read a command line for as long as its process lives."""
    key, agent = "key-" + secrets.token_hex(8), "OnAir/" + secrets.token_hex(8)
    lines = []

    def slow(server, conn, request):
        time.sleep(1.2)
        for pid in filter(str.isdigit, os.listdir("/proc")):
            try:
                lines.append(Path(f"/proc/{pid}/cmdline").read_bytes())
            except OSError:
                pass
        return answer(b"[playlist]\n", "audio/x-scpls")(server, conn, request)

    url = net.server("station", default=slow).url(f"/live?auth={key}")
    run(tmp_path, net, """
    function test_case() {
        const page = createTemporaryObject(popupView, root)
        const ask = %s
        let status = -2
        ask.onreadystatechange = function() { if (ask.readyState === ask.DONE) status = ask.status }
        ask.open("GET", %s)
        ask.setRequestHeader("User-Agent", %s)
        ask.send()
        tryVerify(function() { return status !== -2 }, 10000)
        compare(status, 200)
    }""" % (ask, js(url), js(agent)))
    assert any(agent.encode() in line for line in lines), "the waiting question was not among the lines read"
    assert not [line for line in lines if key.encode() in line]


def test_the_address_reaches_curl_whole_and_runs_nothing(tmp_path, net):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    (bin_dir / "curl").write_text(
        "#!/bin/sh\n"
        'for a in "$@"; do [ "$a" = -V ] && { echo "curl 8.24.0 (test)"; exit 0; }; done\n'
        'for a in "$@"; do printf "%s\\0" "$a"; done >> "$ARGV_LOG"\n'
        'printf "\\036" >> "$ARGV_LOG"\n'
        'cat /dev/fd/4 >> "$CONFIG_LOG"\n'
        'printf "\\036" >> "$CONFIG_LOG"\n'
        'printf "200\\nhttp://radio.example/\\n\\n\\naudio/mpeg\\n"\n')
    (bin_dir / "curl").chmod(0o755)
    canary = tmp_path / "canary"
    log, configs = tmp_path / "argv", tmp_path / "configs"
    asked = {
        "http://radio.example/it's": "http://radio.example/it's",
        "http://radio.example/a b": "http://radio.example/a%20b",
        f"http://radio.example/$(touch$IFS{canary})": f"http://radio.example/$(touch$IFS{canary})",
        f"http://radio.example/';touch$IFS{canary};'": f"http://radio.example/';touch$IFS{canary};'",
    }
    never = [f"-o{canary}", f"--output={canary}", "ftp://radio.example/x", "file:///etc/hostname",
             "http://radio.example/a\nb",
             # A second line would be a second order to curl, or one to the shell.
             f'http://radio.example\noutput = "{canary}"', f"http://radio.example\nONAIR_URL\ntouch {canary}\n"]
    run(tmp_path, net, """
    function test_case() {
        const page = createTemporaryObject(popupView, root)
        for (const address of %s) {
            const ask = page.checks.makeRequest()
            let over = false
            ask.onreadystatechange = function() { if (ask.readyState === ask.DONE) over = true }
            ask.open("GET", address)
            ask.setRequestHeader("User-Agent", "OnAir/test")
            ask.send()
            tryVerify(function() { return over }, 10000, address)
        }
    }""" % js([*asked, *never]), path=f"{bin_dir}:{os.environ['PATH']}",
        extra={"ARGV_LOG": str(log), "CONFIG_LOG": str(configs)})
    assert not canary.exists(), "a word of the address ran as a command"
    calls = [record.split(b"\0")[:-1] for record in log.read_bytes().split(b"\x1e")[:-1]]
    assert [call[-2:] for call in calls] == [[b"-K", b"/dev/fd/4"]] * len(asked)
    assert configs.read_bytes().split(b"\x1e")[:-1] == [f'url = "{wire}"\n'.encode() for wire in asked.values()]


def test_nothing_but_http_is_followed(tmp_path, net, curl):
    trap = net.server("trap", default=silent)
    server = net.server("station", pages={
        "/to-ftp": redirect(f"ftp://127.0.0.1:{trap.port}/x"),
        "/to-file": redirect("file:///etc/hostname"),
    })
    urls = [server.url("/to-ftp"), server.url("/to-file")]
    run(tmp_path, net, """
    function test_case() {
        const page = createTemporaryObject(popupView, root)
        const urls = %s
        for (const url of urls) add(page, url)
        page.checks.check()
        tryVerify(function() { return judged(page, urls) }, 15000)
        compare(page.rows.count, 2)
        compare(marked(page), 0)
        wait(500)
    }""" % js(urls))
    assert trap.connections == 0, "a redirect took the question off http"


def test_a_cookie_gate_is_passed_as_xmlhttprequest_passes_it(tmp_path, net, curl):
    def landing(server, conn, request):
        if any("gate=open" in line for line in request if line.lower().startswith("cookie:")):
            return stream()(server, conn, request)
        return answer(status="403 Forbidden")(server, conn, request)

    server = net.server("station", pages={
        "/gate": redirect("/landing", headers=("Set-Cookie: gate=open; Path=/",)), "/landing": landing})
    run(tmp_path, net, """
    function test_case() {
        const page = createTemporaryObject(popupView, root)
        add(page, %s)
        page.checks.check()
        tryCompare(page.rows.get(0), "alive", 1, 10000)
        compare(looked({oldUrl: %s, newUrl: "http://radio.example/new"}), "keep")
        noneHeld()
    }""" % (js(server.url("/gate")), js(server.url("/gate"))))


# ── Abort and destruction ───────────────────────────────────────────────────

def test_abort_ends_the_question_once_and_closes_the_connection(tmp_path, net, curl):
    quiet = net.server("silent", default=silent).url("/quiet")
    run(tmp_path, net, """
    function test_case() {
        const page = createTemporaryObject(popupView, root)
        const ask = page.checks.makeRequest()
        let done = 0, status = -2
        ask.onreadystatechange = function() { if (ask.readyState === ask.DONE) { done++; status = ask.status } }
        ask.open("GET", %s)
        ask.send()
        tryVerify(function() { return held().open.silent === 1 }, 5000)
        ask.abort()
        ask.abort()
        noneHeld()
        compare(done, 1)
        compare(status, 0)
        // Recovery holds back while curl is unfit; a question cut short is not that.
        compare(headerAsk.unfit, false)
    }""" % js(quiet))


@pytest.mark.parametrize("name", [POPUP[1], SETTINGS[1]])
def test_nothing_runs_on_after_the_search_is_destroyed(tmp_path, net, curl, name):
    urls = [net.server("silent", default=silent).url(f"/{i}") for i in range(2)]
    run(tmp_path, net, """
    function test_case() {
        const page = %s.createObject(root)
        for (const url of %s) add(page, url)
        page.checks.check()
        tryVerify(function() { return held().open.silent === 2 }, 5000)
        page.destroy()
        noneHeld()
    }""" % (name, js(urls)))


# ── Private space ───────────────────────────────────────────────────────────

def test_a_header_question_reaches_no_private_address(tmp_path, net, curl):
    private = net.server("private", host="127.0.0.2", default=answer(b"<html></html>"))
    public = net.server("public", pages={
        "/302": redirect(private.url("/inside")),
        "/300": redirect(private.url("/inside"), status="300 Multiple Choices"),
        "/icons": answer(b'<html><head><link rel="icon" href="/hop-icon"></head></html>'),
        "/hop-icon": redirect(private.url("/inside-icon")),
    })
    homepages = [private.url("/direct"), f"http://127.0.0.1@127.0.0.2:{private.port}/userinfo",
                 f"http://2130706434:{private.port}/decimal", public.url("/302"), public.url("/300"),
                 public.url("/icons")]
    run(tmp_path, net, """
    function test_case() {
        for (const home of %s) { hunted(logoHunt, "readPage", home); hunted(logoHunt, "huntHomepage", home) }
        compare(held().asked.private, 0, "a header question reached into private space")
        // The same pages read without a header question first do reach it,
        // so the cases above are real ones.
        logoHunt.headers = null
        for (const home of %s) { hunted(logoHunt, "readPage", home); hunted(logoHunt, "huntHomepage", home) }
        verify(held().asked.private > 0)
    }""" % (js(homepages), js(homepages)))
