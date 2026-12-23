# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""Run the actual reader with broadcaster replies and a fixed listening time."""
import builtins
import importlib
import io
import json
import runpy
import signal
import sys
import time
import urllib.request
from datetime import datetime
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from threading import Thread
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlsplit

import pytest

requests = pytest.importorskip("requests")
READER = Path(__file__).resolve().parents[1] / "package/contents/ui/reader.py"
CLOCK = 1795664500
MARKER = "__STATION_PLAYLIST__\n"
STREAM = "https://aud-stream-hitmix.nm-elemental.nelonenmedia.fi/playlist-256000.m3u8"
LOOP = STREAM.replace("hitmix", "loop")
CHRISTMAS = "https://aud-stream-jouluradio01.nm-elemental.nelonenmedia.fi/master.m3u8"
RAYO = "https://streaming.radioplay.fi/fi_radionova_128.mp3"
FIP = "https://icecast.radiofrance.fr/fip-midfi.mp3"
ABC = "https://streaming.abc-cdn.net.au/audio/hls/abcjazz.m3u8"
RAYO_COVER = "https://media.bauerradio.com/image/upload/tracks/342.jpg"
FIP_COVER = "https://www.radiofrance.fr/s3/cruiser-production/2026/11/abc/400x400_rf_omm_012.jpg"
ABC_COVER = "https://www.abc.net.au/dig/covers/sym_somehow.jpg"


@pytest.fixture
def read(monkeypatch, capsys):
    monkeypatch.syspath_prepend(str(READER.parent))
    monkeypatch.setattr(time, "time", lambda: CLOCK)
    monkeypatch.setattr(signal, "alarm", lambda _seconds: None)

    def run(stream, body, status=200, *, args=(), supla=None):
        calls = []
        raw = body if isinstance(body, bytes) else json.dumps(body).encode()
        response_status = status

        class Answer(io.BytesIO):
            status_code = response_status
            headers = {}

            @property
            def status(self):
                return self.status_code

            def iter_content(self, chunk_size):
                yield self.read()

            def read(self, size: int | None = -1) -> bytes:
                if body == "signal the timeout":
                    signal.raise_signal(signal.SIGALRM)
                return super().read(size)

        def with_requests(_session, url, **kwargs):
            calls.append((url, kwargs.get("params", {})))
            return Answer(raw)

        def with_http_client(url, headers, context):
            calls.append((url, {}))
            return response_status, {}, iter([raw])

        def with_urllib(_opener, request, **opts):
            parts = urlsplit(request.full_url)
            calls.append((parts.netloc + parts.path, parse_qs(parts.query)))
            if supla is not None and parts.netloc == "supla-playlist.nm-services.nelonenmedia.fi":
                return Answer(json.dumps(supla).encode())
            return Answer(raw)

        monkeypatch.setattr(urllib.request.OpenerDirector, "open", with_urllib)
        monkeypatch.setattr(requests.Session, "get", with_requests)
        monkeypatch.setattr(importlib.import_module("icyhttp"), "get", with_http_client)
        monkeypatch.setattr(sys, "argv", [str(READER), stream, "", *args])
        runpy.run_path(str(READER), run_name="__main__")
        return capsys.readouterr().out, calls

    return run


def event(channel):
    return {"rpId": str(channel), "artistName": "A / B", "name": "Friday - Live",
            "song": True, "startTime": str(CLOCK - 345), "stopTime": str(CLOCK + 85),
            "image": "https://example.org/logo.jpg"}


@pytest.mark.parametrize(("slug", "channel"), [
    ("suomipop", 190), ("radiorock", 189), ("loop", 187),
    ("groove", 183), ("easyhits", 188), ("aitoiskelma", 149),
    ("classichits", 216), ("kantriradio", 186),
])
def test_sister_station_uses_its_bounded_song_even_after_five_minutes(read, slug, channel):
    out, calls = read(STREAM.replace("hitmix", slug), {"results": {"now": event(channel)}})
    assert out == MARKER + f"A / B\tFriday - Live\t{CLOCK + 85}\n"
    assert len(calls) == 1
    assert "core-search.radioplayer.cloud/246/qp/v4/events" in calls[0][0]
    assert calls[0][1]["rpId"] == [str(channel)]


@pytest.mark.parametrize("change", [
    {"stopTime": str(CLOCK)}, {"startTime": str(CLOCK + 1)}, {"rpId": "186"},
    {"song": False}, {"name": ""}, {"artistName": None}, None,
])
def test_a_break_never_reuses_a_past_hitmix_or_aito_song(read, change):
    fresh = event(187)
    for slug, channel in [("loop", 187), ("aitoiskelma", 149)]:
        now = event(channel) | change if change is not None else None
        body = {"results": {"now": now, "previous": [fresh]}, "items": [
            {"channel": 58, "artist": "A", "song": "Past", "timestamp": CLOCK - 21}]}
        out, _ = read(STREAM.replace("hitmix", slug), body)
        assert out == MARKER
    # HitMix's earlier airing is over even for a listener behind the live edge.
    past = event(185) | {"stopTime": str(CLOCK - 120)}
    listing = {"items": [{"channel": 55, "artist": "A / B", "song": "Friday - Live", "timestamp": CLOCK - 345}]}
    out, _ = read(STREAM, {"results": {"now": None, "previous": [past]}},
                  args=("--air-delay", "20", "23"), supla=listing)
    assert out == MARKER


@pytest.mark.parametrize("variant", ["master", "master-128000"])
def test_christmas_master_and_its_published_variant_share_a_bounded_song(read, variant):
    track = {"channel": 132, "artist": "A / B", "song": "Friday - Live", "timestamp": CLOCK - 10}
    out, calls = read(CHRISTMAS.replace("master", variant), {"items": [track]})
    assert out == MARKER + f"A / B\tFriday - Live\t{CLOCK + 290}\n"
    assert calls[0][1]["channel"] == ["132"]


@pytest.mark.parametrize("change", [
    {"channel": 52}, {"timestamp": CLOCK + 1}, {"timestamp": CLOCK - 300},
    {"artist": ""}, {"song": None}, {"timestamp": None},
])
def test_christmas_blank_or_stale_latest_entry_is_final(read, change):
    track = {"channel": 132, "artist": "A", "song": "Previous", "timestamp": CLOCK - 100}
    out, _ = read(CHRISTMAS, {"items": [track | change, track]})
    assert out == MARKER


@pytest.mark.parametrize("stream", [
    STREAM.replace("hitmix", "unknown"), STREAM.replace("playlist-256000", "catchup"),
    STREAM.replace("nelonenmedia.fi", "nelonenmedia.fi.example"), STREAM + "?start=1234",
    CHRISTMAS.replace("jouluradio01", "jouluradio03"), RAYO.replace("fi_radionova", "fi_other"),
    FIP.replace("fip-midfi", "fiprock-midfi"), ABC.replace("abcjazz", "triplejwa"),
])
def test_other_streams_keep_their_own_metadata(read, stream):
    out, calls = read(stream, {})
    assert out == "__NO_ICY__\n"
    # An .m3u8 is looked at as an HLS playlist first; no broadcaster is asked.
    own = urlsplit(stream).netloc + urlsplit(stream).path
    assert calls[-1][0] == stream and all(asked in (stream, own) for asked, _ in calls)


@pytest.mark.parametrize(("status", "payload"), [
    (302, {}), (429, {}), (503, {}), (200, b"bad json"), (200, bytes(100_000)),
])
def test_unavailable_feeds_keep_the_playlist_poll_interval(read, status, payload):
    for stream in (RAYO, FIP, ABC, LOOP):
        out, _ = read(stream, payload, status)
        assert out == "__STATION_PLAYLIST_UNAVAILABLE__\n"


@pytest.mark.parametrize(("stream", "gap", "bad"), [
    (LOOP, {"results": {"now": None}}, [{"results": []}, {"results": {}}, {"results": {"now": []}}]),
    (CHRISTMAS, {"items": []}, [{"items": None}, {"items": [False]}, {"items": [{"error": "offline"}]}]),
    (FIP, {"stationId": 7, "steps": {}}, [{"stationId": 7}, {"stationId": 7, "steps": []},
                                         {"stationId": 7, "steps": {"x": False}}]),
    (ABC, {"items": []}, [{"items": {}}, {"items": [None]}, {"items": [{"error": "offline"}]}]),
    (RAYO, [], [{"events": []}, [None], [{"error": "offline"}]]),
])
def test_a_service_error_sent_with_http_success_is_distinct_from_a_confirmed_gap(read, stream, gap, bad):
    assert read(stream, gap)[0] == MARKER
    for body in [{"error": "temporarily unavailable"}, *bad]:
        assert read(stream, body)[0] == "__STATION_PLAYLIST_UNAVAILABLE__\n"


def test_radioplayer_programme_information_omits_the_song_flag(read):
    entry = {"rpId": "187", "name": "Loop", "type": "PI", "programmeName": "Loop"}
    assert read(LOOP, {"results": {"now": entry}})[0] == MARKER


def test_size_and_total_deadline_keep_an_outage_distinct_from_a_gap(read):
    large = {"results": {"now": event(187)}, "padding": "x" * 65536}
    for body in [large, "signal the timeout"]:
        assert read(LOOP, body)[0] == "__STATION_PLAYLIST_UNAVAILABLE__\n"


def test_playlist_finds_music_when_python_requests_is_absent(read, monkeypatch):
    normal_import = builtins.__import__

    def missing_requests(name, *args, **kwargs):
        if name == "requests" or name.startswith("requests."):
            raise ImportError("python-requests is absent")
        return normal_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", missing_requests)
    assert read(LOOP, {"results": {"now": event(187)}})[0].startswith(MARKER + "A / B\tFriday - Live\t")


def test_hitmix_uses_the_queue_at_the_listener_through_the_real_reader(read, tmp_path):
    url = tmp_path / "stream"
    url.write_text(STREAM)
    entry = event(185) | {"startTime": str(CLOCK - 120), "stopTime": str(CLOCK - 5)}
    body = {"results": {"now": {"rpId": "185", "type": "PI"}, "previous": [entry]}}
    playlist = {"items": [{"channel": 55, "timestamp": CLOCK - 139, "artist": "A / B", "song": "Friday - Live"}]}
    out, calls = read(str(url), body, args=("--air-delay", "40", "45"), supla=playlist)
    assert out == MARKER + f"A / B\tFriday - Live\t{CLOCK + 16}\n"
    assert [query.get("channel") or query.get("rpId") for _, query in calls] == [["185"], ["55"]]


@pytest.mark.parametrize("args", [(), ("--air-delay", "10"), ("--air-delay", "x", "45"),
                                  ("--air-delay", "-1", "7"), ("--air-delay", "5", "nan")])
def test_an_unknown_hitmix_clock_needs_no_network_request(read, args):
    assert read(STREAM, {"results": {"now": event(185)}}, args=args) == (MARKER, [])


def test_a_redirect_opens_no_second_connection(monkeypatch):
    monkeypatch.syspath_prepend(str(READER.parent))
    stationplaylist = importlib.import_module("stationplaylist")

    paths = []

    class Source(BaseHTTPRequestHandler):
        def do_GET(self):
            paths.append(self.path)
            self.send_response(302 if self.path == "/playlist" else 200)
            self.send_header("Location", "/different")
            self.end_headers()
            self.wfile.write(b"{}")

    with HTTPServer(("127.0.0.1", 0), Source) as server:
        worker = Thread(target=server.serve_forever)
        worker.start()
        try:
            with pytest.raises(HTTPError) as failure:
                stationplaylist._fetch(f"http://127.0.0.1:{server.server_port}/playlist")
            assert failure.value.code == 302
            assert paths == ["/playlist"]
        finally:
            server.shutdown()
            worker.join()


def rayo():
    from zoneinfo import ZoneInfo
    start = datetime.fromtimestamp(CLOCK - 30, ZoneInfo("Europe/Helsinki"))
    return {"nowPlayingTime": start.strftime("%Y-%m-%d %H:%M:%S"),
            "nowPlayingDuration": 180, "nowPlayingTrackId": 342,
            "nowPlayingTrack": "Title", "nowPlayingArtist": "A", "nowPlayingImage": RAYO_COVER}


@pytest.mark.parametrize(("stream", "channel"), [(RAYO, "nfi"), (RAYO.replace("radionova", "iskelma"), "is1")])
def test_rayo_accepts_the_current_track_and_its_own_cover(read, stream, channel):
    out, calls = read(stream, [rayo()])
    assert out == MARKER + f"A\tTitle\t{CLOCK + 150}\t{RAYO_COVER}\n"
    assert f"listenapi.planetradio.co.uk/api9.2/events/{channel}/" in calls[0][0]


def fip():
    return {"stationId": 7, "embedType": "song", "highlightedArtists": ["A", "B"],
            "title": "Title", "start": CLOCK - 30, "end": CLOCK + 150, "visual": FIP_COVER,
            "coverUuid": "abc"}


def test_fip_selects_the_current_song_before_future_songs(read):
    track = fip()
    rows = {"old": track | {"end": CLOCK + 2, "start": CLOCK - 180, "title": "Old"},
            "now": track, "next": track | {"start": CLOCK + 140, "title": "Future"}}
    out, _ = read(FIP, {"stationId": 7, "steps": rows})
    assert out == MARKER + f"A, B\tTitle\t{CLOCK + 150}\t{FIP_COVER}\n"


def test_fip_official_legacy_mount_redirects_to_the_same_channel(read):
    stream = "https://direct.fipradio.fr/live/fip-midfi.mp3"
    out, _ = read(stream, {"stationId": 7, "steps": {"song": fip()}})
    assert out.endswith(f"Title\t{CLOCK + 150}\t{FIP_COVER}\n")


def abc(station):
    from datetime import UTC
    return {"service_id": station, "entity": "Play", "summary": {"artist": "A", "title": "Title"},
            "played_time": datetime.fromtimestamp(CLOCK - 30, UTC).isoformat(),
            "recording": {"duration": 180}, "release": {"artwork": [{"type": "cover", "url": ABC_COVER}]}}


@pytest.mark.parametrize(("mount", "channel"), [("abcjazz", "jazz"), ("triplejnsw", "triplej")])
def test_abc_lives_on_the_station_clock_and_prefers_the_release_artwork(read, mount, channel):
    out, calls = read(ABC.replace("abcjazz", mount), {"items": [abc(channel)]})
    assert out == MARKER + f"A\tTitle\t{CLOCK + 150}\t{ABC_COVER}\n"
    assert calls[0][1]["station"] == [channel]


def test_abc_can_identify_a_single_release_of_the_recording(read):
    track = abc("jazz")
    track["recording"]["releases"] = [track.pop("release")]
    out, _ = read(ABC, {"items": [track]})
    assert out.endswith(f"\t{ABC_COVER}\n")
    track["recording"]["releases"].append({"title": "A different release"})
    out, _ = read(ABC, {"items": [track]})
    assert out == MARKER + f"A\tTitle\t{CLOCK + 150}\n"


def test_expired_wrong_station_or_non_music_items_leave_no_title(read):
    for stream, response in [
        (RAYO, [rayo() | {"nowPlayingDuration": 30}]),
        (RAYO, [rayo() | {"nowPlayingTrackId": 0}]),
        (FIP, {"stationId": 7, "steps": {"s": fip() | {"stationId": 9}}}),
        (FIP, {"stationId": 7, "steps": {"s": fip() | {"embedType": "show"}}}),
        (ABC, {"items": [abc("triplej")]}), (ABC, {"items": [abc("jazz") | {"recording": {"duration": 30}}]}),
    ]:
        assert read(stream, response)[0] == MARKER


def test_wrong_release_logos_and_other_sites_are_never_published_as_cover(read):
    for stream, response in [
        (RAYO, [rayo() | {"nowPlayingImage": RAYO_COVER.replace("342", "343")}]),
        (FIP, {"stationId": 7, "steps": {"s": fip() | {"visual": "https://example.org/foo.jpg"}}}),
        (ABC, {"items": [abc("jazz") | {"release": {"artwork": [{"type": "cover",
         "url": "https://www.abc.net.au/dig/covers/doublej_100x100_logo.png"}]}}]}),
    ]:
        out, _ = read(stream, response)
        assert out.startswith(MARKER) and len(out.rstrip().split("\t")) == 3


def test_a_title_cut_inside_an_emoji_is_shown_without_the_broken_half(monkeypatch):
    """Half a surrogate pair cannot be written to the widget's pipe."""
    monkeypatch.syspath_prepend(str(READER.parent))
    stationplaylist = importlib.import_module("stationplaylist")
    assert stationplaylist._text("Song \ud83d") == "Song"
    assert stationplaylist._text("Song \U0001f600") == "Song \U0001f600"
    stationplaylist._text("Artist \udc00 Name").encode("utf-8")
