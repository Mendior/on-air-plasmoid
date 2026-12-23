# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""Search the shared station index with small directory snapshots."""

import importlib
import json
import os
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

UI = Path(__file__).resolve().parents[1] / "package/contents/ui"
sys.path.insert(0, str(UI))
directory = importlib.import_module("directorysearch")
sys.path.pop(0)


def station(name, url, rate=0):
    return {
        "id": "fi-test",
        "name": name,
        "country": "Finland",
        "language": ["Finnish"],
        "genres": ["Jazz"],
        "source": "streams/fi/fi.m3u",
        "streams": [{"url": url, "format": "MP3", "bitrate": rate}],
    }


def feed(source):
    if source == "iprd":
        return json.dumps(
            {
                "stations": [
                    station("Ääni", "https://radio.example.org/fm", 128),
                    station("Ääni Plus", "https://radio.example.org/plus", 320),
                    station("A % special", "https://radio.example.org/pct"),
                ]
            }
        ).encode()
    if source == "icecast":
        return (
            b"<directory><entry><server_name>Aani</server_name>"
            b"<server_type>audio/mpeg</server_type><bitrate>128</bitrate>"
            b"<listen_url>http://RADIO.example.org:80/fm/</listen_url>"
            b"</entry><entry><server_name>Midnight Trio</server_name>"
            b"<server_type>audio/mpeg</server_type><genre>Jazz</genre><bitrate>320</bitrate>"
            b"<listen_url>https://jazz.example.org/night</listen_url></entry></directory>"
        )
    if source == "laut":
        return b'["jazz-hideaway"]'
    raise OSError(source)


def options(*args):
    return directory.arguments(list(args))


def test_laut_station_mount_matches_its_own_stream_host():
    assert (
        directory.url_key("https://1slowradio.stream.laut.fm/1_slowradio")
        == "stream.laut.fm/1_slowradio"
    )
    assert (
        directory.url_key("https://001rock.stream.laut.fm/-001rock")
        == "stream.laut.fm/-001rock"
    )
    assert directory.url_key("https://80s.stream.laut.fm/80s/") == directory.url_key(
        "http://stream.laut.fm/80s"
    )
    assert directory.url_key("https://80s.stream.laut.fm/other") != directory.url_key(
        "https://stream.laut.fm/other"
    )
    assert directory.url_key("https://stream.laut.fm/80s?feed=2") != directory.url_key(
        "https://80s.stream.laut.fm/80s"
    )


def test_different_providers_one_address_two_pages(tmp_path):
    first = directory.lookup(tmp_path, options("--query", "aani", "--limit", "1"), feed)
    assert not first["error"]
    assert first["more"]
    assert first["rows"][0]["name"] == "Ääni"
    second = directory.lookup(
        tmp_path, options("--query", "aani", "--offset", "1"), feed
    )
    assert not second["more"]
    assert [row["name"] for row in second["rows"]] == ["Ääni Plus"]


@pytest.mark.parametrize(
    ("args", "names"),
    [
        (
            ["--query", "jazz", "--mode", "genre", "--min-rate", "129"],
            ["Midnight Trio"],
        ),
        (["--query", "", "--max-rate", "128"], ["Ääni"]),
        (
            ["--query", "", "--codec", "MP3", "--order", "bitrate"],
            ["Midnight Trio", "Ääni"],
        ),
        (
            ["--query", "jazz", "--mode", "genre", "--country", "FI"],
            ["A % special", "Ääni", "Ääni Plus"],
        ),
        (
            ["--query", "finland", "--mode", "country"],
            ["A % special", "Ääni", "Ääni Plus"],
        ),
        (["--query", "%"], ["A % special"]),
        (["--query", "", "--codec", "FLAC"], []),
    ],
)
def test_filters_are_applied_before_paging(tmp_path, args, names):
    page = directory.lookup(tmp_path, options(*args), feed)
    assert [row["name"] for row in page["rows"]] == names


def test_country_and_rate_from_different_feeds_describe_the_same_stream(tmp_path):
    opts = options(
        "--query", "Jazz", "--mode", "genre", "--country", "FI", "--min-rate", "128"
    )
    found = directory.lookup(tmp_path, opts, feed)["rows"]
    assert [(r["name"], r["countrycode"], r["bitrate"]) for r in found] == [
        ("Ääni", "FI", 128)
    ]


def test_cache_survives_bad_refresh_and_retries_later(tmp_path):
    calls = []

    def failed(source):
        calls.append(source)
        return b"broken"

    opts = options("--query", "aani")
    first = directory.lookup(tmp_path, opts, feed, now=10000)
    warm = directory.lookup(tmp_path, opts, failed, now=10001)
    assert warm == first and not calls
    stale = directory.lookup(tmp_path, opts, failed, now=200000)
    assert stale["partial"] and not stale["error"] and stale["rows"] == first["rows"]
    attempts = len(calls)
    assert attempts > 0
    assert directory.lookup(tmp_path, opts, failed, now=200001) == stale
    assert len(calls) == attempts
    assert directory.lookup(tmp_path, opts, feed, now=300000) == first


def test_partial_first_download_and_full_outage(tmp_path):
    def partial(source):
        if source == "iprd":
            return feed(source)
        raise OSError("unavailable")

    opts = options("--query", "aani")
    page = directory.lookup(tmp_path, opts, partial)
    assert page["partial"] and not page["error"] and len(page["rows"]) == 2
    failed = directory.lookup(tmp_path / "new", opts, lambda source: b"")
    assert failed["error"] and not failed["rows"] and not failed["more"]


def test_explicit_retry_recovers_failed_feeds_without_downloading_healthy_ones(
    tmp_path,
):
    opts = options("--query", "aani")

    def offline(source):
        if source == "iprd":
            raise OSError("offline")
        return feed(source)

    assert directory.lookup(tmp_path, opts, offline, now=10000)["partial"]
    calls = []

    def recovered(source):
        calls.append(source)
        return feed(source)

    assert directory.lookup(tmp_path, opts, recovered, now=10001)["partial"]
    assert not calls
    opts.retry_failed = True
    reply = directory.lookup(tmp_path, opts, recovered, now=10002)
    assert calls == ["iprd"] and not reply["partial"]
    assert "Ääni Plus" in [row["name"] for row in reply["rows"]]


def test_empty_valid_feed_keeps_existing_stations(tmp_path):
    opts = options("--query", "jazz-hideaway")
    original = directory.lookup(tmp_path, opts, feed, now=10000)
    assert [r["name"] for r in original["rows"]] == ["jazz-hideaway"]
    refreshed = directory.lookup(
        tmp_path, opts, lambda s: b"[]" if s == "laut" else feed(s), now=200000
    )
    assert refreshed["partial"] and refreshed["rows"] == original["rows"]


def test_user_text_is_literal(tmp_path):
    opts = options("--query", "' OR 1=1 --")
    assert not directory.lookup(tmp_path, opts, feed)["rows"]


def test_lossless_search_keeps_named_ogg_stream_and_rejects_mp3_video_rate(tmp_path):
    def snapshot(source):
        if source != "icecast":
            return feed(source)
        return (
            b"<directory><entry><server_name>Rondo Classic Klasu-flac</server_name>"
            b"<server_type>application/ogg</server_type><bitrate>6144</bitrate>"
            b"<listen_url>https://radio.example.org/klasu</listen_url></entry>"
            b"<entry><server_name>Bad encoder rate</server_name><server_type>audio/mpeg</server_type>"
            b"<bitrate>6144</bitrate><listen_url>https://radio.example.org/fault</listen_url>"
            b"</entry></directory>"
        )

    for args in (["--codec", "FLAC"], ["--min-rate", "6000"], ["--codec", "OGG"]):
        results = directory.lookup(tmp_path, options("--query", "", *args), snapshot)
        assert [r["name"] for r in results["rows"]] == ["Rondo Classic Klasu-flac"]


def test_installed_cli_reads_user_cache(tmp_path):
    cache = tmp_path / "onair" / "directories-v1"
    directory.lookup(cache, options("--query", "aani"), feed)
    result = subprocess.run(
        [sys.executable, str(UI / "directorysearch.py"), "--query", "Ääni Plus"],
        env={**os.environ, "XDG_CACHE_HOME": str(tmp_path)},
        check=True,
        capture_output=True,
        text=True,
        timeout=5,
    )
    assert [r["name"] for r in json.loads(result.stdout)["rows"]] == ["Ääni Plus"]


class Reply:
    """A directory answer that arrives a piece a second on a clock of its own."""

    headers: dict = {}

    def __init__(self, clock, pieces):
        self.clock, self.pieces = clock, list(pieces)

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def read1(self, size):
        self.clock[0] += 1.0
        return self.pieces.pop(0) if self.pieces else b""

    read = read1


def paced(monkeypatch, pieces):
    """Answer the next download with pieces, and report its silence limit."""
    clock, silence = [0.0], []
    monkeypatch.setattr(directory, "time", SimpleNamespace(monotonic=lambda: clock[0], time=time.time))

    def urlopen(request, timeout):
        silence.append(timeout)
        return Reply(clock, pieces)

    monkeypatch.setattr(directory.urllib.request, "urlopen", urlopen)
    return clock, silence


def test_a_slow_directory_is_read_to_its_end_within_a_minute(monkeypatch):
    # The Icecast list was 9.4 MB and took 6.1 s on a fast line.
    _, silence = paced(monkeypatch, [b"x"] * 50)
    assert directory.fetch_feed("icecast") == b"x" * 50
    assert silence == [8], "8 s with nothing is still the end of it"


def test_a_directory_still_coming_after_a_minute_is_given_up(monkeypatch):
    clock, _ = paced(monkeypatch, [b"x"] * 500)
    with pytest.raises(ValueError):
        directory.fetch_feed("icecast")
    assert clock[0] <= 61


def served(monkeypatch, pause, pieces):
    """A directory on 127.0.0.1 sending one byte, then one more every pause."""
    listener = socket.create_server(("127.0.0.1", 0))

    def answer():
        conn, _ = listener.accept()
        with conn:
            conn.recv(4096)
            conn.sendall(b"HTTP/1.0 200 OK\r\nContent-Length: 1000\r\n\r\nx")
            try:
                for _ in range(pieces):
                    time.sleep(pause)
                    conn.sendall(b"x")
                time.sleep(3)
            except OSError:
                pass

    threading.Thread(target=answer, daemon=True).start()
    monkeypatch.setitem(directory.FEEDS, "icecast", f"http://127.0.0.1:{listener.getsockname()[1]}/")
    for name in ("http_proxy", "HTTP_PROXY", "all_proxy", "ALL_PROXY"):
        monkeypatch.delenv(name, raising=False)
    return listener


def test_the_clock_is_checked_as_each_packet_arrives(monkeypatch):
    # read() waits for its whole fill, and a byte every 0.2 s never fills it.
    monkeypatch.setattr(directory, "TOTAL_SECONDS", 1, raising=False)
    with served(monkeypatch, 0.2, 30):
        began = time.monotonic()
        with pytest.raises(ValueError):
            directory.fetch_feed("icecast")
        assert time.monotonic() - began < 3


def test_a_silent_directory_is_cut(monkeypatch):
    monkeypatch.setattr(directory, "SILENCE_SECONDS", 0.5, raising=False)
    with served(monkeypatch, 0, 0):
        began = time.monotonic()
        with pytest.raises(OSError):
            directory.fetch_feed("icecast")
        assert time.monotonic() - began < 2.5
