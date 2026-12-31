# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""A station that always redirects to another port is opened there directly the next time."""

import importlib
import json
import queue
import shutil
import socket
import subprocess
import threading
import time
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

UI = Path(__file__).resolve().parents[1] / "package/contents/ui"
pytestmark = pytest.mark.skipif(
    not all(shutil.which(tool) for tool in ("curl", "ffmpeg")),
    reason="the station under test is served to curl and its audio is made with FFmpeg",
)
CURL = ["curl", "-sS", "-L", "--http0.9", "-K", "CONFIG", "-A", "VLC/3.0.20 LibVLC/3.0.20",
        "--retry", "20", "--retry-delay", "2", "--speed-limit", "1", "--speed-time", "30", "--fail"]


@pytest.fixture(scope="module")
def broadcast(tmp_path_factory) -> bytes:
    path = tmp_path_factory.mktemp("flac") / "radio.ogg"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=duration=2", "-c:a", "flac",
                    "-f", "ogg", str(path)], check=True)
    return path.read_bytes()


@pytest.fixture
def buffer(monkeypatch, tmp_path):
    monkeypatch.syspath_prepend(str(UI))
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    return importlib.import_module("flacbuffer")


@contextmanager
def station(reply):
    """A local server whose every GET is answered by reply(handler); yields its base URL and the paths asked."""
    asked = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            asked.append(self.path)
            reply(self)

        def log_message(self, format, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}", asked
    finally:
        server.shutdown()
        server.server_close()
        thread.join(5)


@contextmanager
def silent_port(patience: float):
    """A port that takes connections and says nothing; yields its base URL and how each one ended.

    It hangs up by itself after patience seconds, so a listener without a
    limit of its own fails a test instead of holding it up.
    """
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen(4)
    ended: queue.Queue[str] = queue.Queue()

    def hold(conn: socket.socket) -> None:
        deadline = time.monotonic() + patience
        with conn:
            try:
                while (left := deadline - time.monotonic()) > 0:
                    conn.settimeout(left)
                    if not conn.recv(4096):
                        ended.put("the listener left")
                        return
            except TimeoutError:
                pass
            except OSError:
                ended.put("the listener left")
                return
            ended.put("the port hung up")

    def accept() -> None:
        while True:
            try:
                conn, _ = listener.accept()
            except OSError:
                return
            threading.Thread(target=hold, args=(conn,), daemon=True).start()

    thread = threading.Thread(target=accept, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{listener.getsockname()[1]}", ended
    finally:
        listener.shutdown(socket.SHUT_RDWR)
        listener.close()
        thread.join(5)


def audio(body: bytes):
    def reply(handler):
        handler.send_response(200)
        handler.send_header("Content-Type", "application/ogg")
        handler.end_headers()
        handler.wfile.write(body)
    return reply


def moved(target: str, status: int = 302):
    def reply(handler):
        handler.send_response(status)
        handler.send_header("Location", target)
        handler.send_header("Content-Length", "0")
        handler.end_headers()
    return reply


def gone(handler):
    handler.send_error(404)


def listen(buffer, tmp_path, url: str) -> tuple[int, Path]:
    config = tmp_path / "station.cfg"
    config.write_text('url = "%s"' % url.replace("\\", "\\\\").replace('"', '\\"'), encoding="utf-8")
    output = tmp_path / "buffer.ogg"
    output.unlink(missing_ok=True)
    command = [str(config) if arg == "CONFIG" else arg for arg in CURL]
    return buffer._write(["60", str(output), *command]), output


def remembered(tmp_path) -> dict:
    path = tmp_path / "cache/onair/stream-shortcuts.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def direct(tmp_path, saved: str) -> str | None:
    return remembered(tmp_path).get(saved, [None])[0]


def test_the_second_start_goes_straight_to_the_port_the_first_was_sent_to(buffer, tmp_path, broadcast):
    with station(audio(broadcast)) as (studio, studio_asked), \
            station(moved(studio + "/radio.ogg")) as (door, door_asked):
        saved = door + "/radio.ogg"
        rc, output = listen(buffer, tmp_path, saved)
        assert rc == 0 and output.stat().st_size > 1000
        assert (len(door_asked), len(studio_asked)) == (1, 1)
        assert direct(tmp_path, saved) == studio + "/radio.ogg"

        rc, output = listen(buffer, tmp_path, saved)
        assert rc == 0 and output.stat().st_size > 1000
        assert (len(door_asked), len(studio_asked)) == (1, 2), "the redirect was asked for again"


def test_a_split_flac_header_keeps_the_fast_connection(
    buffer, tmp_path: Path, broadcast: bytes
) -> None:
    def fragmented(handler) -> None:
        audio(broadcast[:15])(handler)
        time.sleep(0.1)
        handler.wfile.write(broadcast[15:])

    with station(fragmented) as (studio, requests), station(gone) as (door, fallback):
        saved = door + "/radio.ogg"
        buffer._remember(saved, studio + "/radio.ogg")
        rc, output = listen(buffer, tmp_path, saved)
        assert not fallback, "a split header cost another connection"
        assert rc == 0 and output.read_bytes() == broadcast
        assert requests == ["/radio.ogg"]


def test_silence_after_a_partial_header_uses_only_the_remaining_time(
    buffer, monkeypatch
) -> None:
    monkeypatch.setattr(buffer, "SHORTCUT_WAIT", 1.5)
    reader, writer = socket.socketpair()
    with reader, writer:
        writer.sendall(b"O")
        tail = threading.Timer(0.9, writer.sendall, args=(b"ggS",))
        tail.start()
        # A read without a limit of its own ends here and fails the test.
        hangup = threading.Timer(8, writer.shutdown, args=(socket.SHUT_WR,))
        hangup.start()
        try:
            began = time.monotonic()
            with pytest.raises(TimeoutError):
                buffer._shortcut_head(reader)
            assert 1.3 < time.monotonic() - began < 2.0
        finally:
            tail.cancel()
            hangup.cancel()
            tail.join()
            hangup.join()


def test_one_byte_at_a_time_cannot_extend_the_shortcut_deadline(
    buffer, tmp_path: Path, broadcast: bytes, monkeypatch
) -> None:
    monkeypatch.setattr(buffer, "SHORTCUT_WAIT", 0.4)

    def trickle(handler) -> None:
        audio(broadcast[:1])(handler)
        try:
            for byte in broadcast[1:79]:
                time.sleep(0.06)
                handler.wfile.write(bytes([byte]))
        except (BrokenPipeError, ConnectionResetError):
            return

    with (
        station(trickle) as (old, requests),
        station(audio(broadcast)) as (door, fallback),
    ):
        saved = door + "/radio.ogg"
        buffer._remember(saved, old + "/radio.ogg")
        began = time.monotonic()
        rc, output = listen(buffer, tmp_path, saved)
        assert time.monotonic() - began < 2
        assert rc == 0 and output.read_bytes() == broadcast
        assert requests == fallback == ["/radio.ogg"]


def test_a_remembered_port_that_is_gone_falls_back_to_the_saved_address(buffer, tmp_path, broadcast):
    with station(audio(broadcast)) as (studio, _), station(gone) as (old, old_asked), \
            station(moved(studio + "/radio.ogg")) as (door, door_asked):
        saved = door + "/radio.ogg"
        buffer._remember(saved, old + "/radio.ogg")
        rc, output = listen(buffer, tmp_path, saved)
        assert rc == 0 and output.stat().st_size > 1000
        assert (len(old_asked), len(door_asked)) == (1, 1)
        assert direct(tmp_path, saved) == studio + "/radio.ogg"


def test_a_remembered_port_that_never_answers_costs_a_bounded_wait(buffer, tmp_path, broadcast, monkeypatch):
    # Long enough for a slow start of curl: it has to reach the silent port.
    monkeypatch.setattr(buffer, "SHORTCUT_WAIT", 2.0)
    with silent_port(patience=8) as (silent, ended), \
            station(audio(broadcast)) as (studio, _), \
            station(moved(studio + "/radio.ogg")) as (door, door_asked):
        saved = door + "/radio.ogg"
        buffer._remember(saved, silent + "/radio.ogg")
        began = time.monotonic()
        rc, output = listen(buffer, tmp_path, saved)
        assert time.monotonic() - began < 5
        assert ended.get(timeout=10) == "the listener left"
        assert rc == 0 and output.stat().st_size > 1000 and len(door_asked) == 1
        # A port that may only be slow is not learned again: every other
        # start would wait for it.
        assert direct(tmp_path, saved) == ""
        began = time.monotonic()
        rc, output = listen(buffer, tmp_path, saved)
        assert rc == 0 and output.stat().st_size > 1000 and len(door_asked) == 2
        assert time.monotonic() - began < 0.5 + buffer.SHORTCUT_WAIT / 2
        assert direct(tmp_path, saved) == ""


def test_only_the_same_host_and_path_without_a_query_is_remembered(buffer, tmp_path, broadcast):
    with station(audio(broadcast)) as (studio, _):
        elsewhere = studio.replace("127.0.0.1", "localhost") + "/radio.ogg"
        with station(moved(elsewhere)) as (door, _asked):
            rc, _output = listen(buffer, tmp_path, door + "/radio.ogg")
            assert rc == 0 and remembered(tmp_path) == {}
        with station(moved(studio + "/radio.ogg?listener=7")) as (door, _asked):
            rc, _output = listen(buffer, tmp_path, door + "/radio.ogg")
            assert rc == 0 and remembered(tmp_path) == {}
        with station(moved(studio + "/radio.ogg")) as (door, _asked):
            rc, _output = listen(buffer, tmp_path, door + "/radio.ogg?token=secret")
            assert rc == 0 and remembered(tmp_path) == {}


@pytest.mark.parametrize(("saved", "target", "twin"), [
    ("https://radio.example:8052/hi.flac", "http://radio.example:8050/hi.flac", True),
    ("http://radio.example/hi.flac", "https://radio.example/hi.flac", True),
    ("https://Radio.Example:8052/hi.flac", "http://radio.example:8050/hi.flac", True),
    ("https://radio.example:8052/hi.flac", "https://radio.example:8052/hi.flac", False),
    ("https://radio.example:8052/hi.flac", "http://cdn.example:8050/hi.flac", False),
    ("https://radio.example:8052/hi.flac", "http://radio.example:8050/low.flac", False),
    ("https://radio.example:8052/hi.flac", "http://radio.example:8050/hi.flac?session=1", False),
    ("https://radio.example:8052/hi.flac?key=1", "http://radio.example:8050/hi.flac?key=1", False),
    ("https://user:pw@radio.example:8052/hi.flac", "http://radio.example:8050/hi.flac", False),
    ("https://radio.example:8052/hi.flac", "ftp://radio.example/hi.flac", False),
    ("https://radio.example:8052/hi.flac", "http://radio.example:port/hi.flac", False),
    ("https://radio.example:8052/hi.flac", "", False),
])
def test_which_redirects_count_as_the_same_station_on_another_port(buffer, saved, target, twin):
    assert buffer.plain_twin(saved, target) is twin


def test_the_direct_address_is_handed_to_curl_on_its_input_not_its_command_line(buffer):
    command = buffer._direct_command([*CURL])
    assert "CONFIG" not in command and command[command.index("-K") + 1] == "-"
    assert command[command.index("--connect-timeout") + 1] == "3"
    # The last --retry is the one curl obeys.
    assert [command[i + 1] for i, arg in enumerate(command) if arg == "--retry"][-1] == "0"
    assert not any("://" in arg for arg in command)


def test_an_old_or_damaged_note_is_not_used(buffer, tmp_path, broadcast):
    with station(audio(broadcast)) as (studio, _), \
            station(moved(studio + "/radio.ogg")) as (door, door_asked):
        saved = door + "/radio.ogg"
        path = tmp_path / "cache/onair/stream-shortcuts.json"
        path.parent.mkdir(parents=True)
        month = 31 * 86400
        path.write_text(json.dumps({saved: [studio + "/radio.ogg", int(time.time()) - month]}), encoding="utf-8")
        assert listen(buffer, tmp_path, saved)[0] == 0 and len(door_asked) == 1
        path.write_text("{not json", encoding="utf-8")
        assert listen(buffer, tmp_path, saved)[0] == 0 and len(door_asked) == 2
        assert path.stat().st_mode & 0o777 == 0o600
