# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""A broadcaster's live playlist, selected by the audio mount the listener plays."""
import json
import math
import re
import time
import urllib.parse
from datetime import datetime
from http.client import HTTPException
from urllib.request import HTTPRedirectHandler, Request, build_opener
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

RADIOPLAYER = {
    "hitmix": "185", "suomipop": "190", "radiorock": "189", "loop": "187",
    "groove": "183", "easyhits": "188", "aitoiskelma": "149",
    "classichits": "216", "kantriradio": "186",
}


def source(address: str) -> tuple[str, str] | None:
    """Identify only the broadcaster's live mount for this exact programme."""
    try:
        parts = urllib.parse.urlsplit(address)
    except ValueError:
        return None
    if parts.scheme not in {"https", "http"} or parts.fragment:
        return None
    host, path = parts.netloc.lower(), parts.path
    if host in {"streaming.radioplay.fi", "live-bauerfi.sharp-stream.com"}:
        mount = re.fullmatch(r"/fi_(radionova|iskelma)_(?:128\.mp3|64\.aac)", path)
        if mount and all(key in {"playerid", "direct"} for key, _ in
                         urllib.parse.parse_qsl(parts.query, keep_blank_values=True)):
            return "rayo", {"radionova": "nfi", "iskelma": "is1"}[mount[1]]
    if parts.query:
        return None
    if host == "aud-stream-jouluradio01.nm-elemental.nelonenmedia.fi" and path in {
        "/master.m3u8", "/master-128000.m3u8",
    }:
        return "supla", "132"
    if path in {"/playlist.m3u8", "/playlist-256000.m3u8"}:
        mount = re.fullmatch(r"aud-stream-([a-z]+)\.nm-elemental\.nelonenmedia\.fi", host)
        if mount and mount[1] in RADIOPLAYER:
            return "radioplayer", RADIOPLAYER[mount[1]]
    if host == "icecast.radiofrance.fr" and path in {
        "/fip-midfi.mp3", "/fip-hifi.aac", "/fip-lofi.mp3",
    }:
        return "fip", "7"
    if host == "direct.fipradio.fr" and path == "/live/fip-midfi.mp3":
        return "fip", "7"
    if host == "streaming.abc-cdn.net.au":
        station = {"/audio/hls/abcjazz.m3u8": "jazz", "/audio/hls/triplejnsw.m3u8": "triplej"}.get(path)
        if station:
            return "abc", station
    return None


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _fetch(address: str) -> dict | list:
    """Use normal system TLS and proxy settings, and never follow a redirect."""
    request = Request(address, headers={"Accept": "application/json"})
    with build_opener(_NoRedirect).open(request, timeout=5) as reply:
        if reply.status != 200:
            raise OSError("playlist unavailable")
        raw = reply.read(65537)
    if len(raw) > 65536:
        raise ValueError("playlist too large")
    body = json.loads(raw)
    if not isinstance(body, (dict, list)):
        raise ValueError("invalid playlist")
    return body


def _text(value: object) -> str:
    if not isinstance(value, str):
        return ""
    # A title cut in the middle of an emoji leaves half a surrogate pair,
    # which cannot be printed for the widget to read.
    return " ".join(value.encode("utf-8", "ignore").decode("utf-8").split())


def _seconds(value: object) -> int:
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    if isinstance(value, str) and re.fullmatch(r"[1-9][0-9]{9}", value):
        return int(value)
    return 0


def _live(artist: object, title: object, start: int, end: int, cover: str = "") -> str:
    artist, title = _text(artist), _text(title)
    if not (0 < len(artist) <= 256 and 0 < len(title) <= 512 and start > 0
            and start <= time.time() < end and end - start <= 86400):
        return ""
    result = f"{artist}\t{title}\t{end}"
    return f"{result}\t{cover}" if cover else result


def _first(rows: object, field: str) -> dict:
    if not isinstance(rows, list):
        raise ValueError("missing playlist entries")
    if not rows:
        return {}
    row = rows[0]
    if not isinstance(row, dict) or field not in row:
        raise ValueError("invalid playlist entry")
    return row


def _event(body: dict, channel: str) -> str:
    results = body.get("results")
    if not isinstance(results, dict) or "now" not in results:
        raise ValueError("missing Radioplayer event")
    row = results["now"]
    if row is None:
        return ""
    if not isinstance(row, dict) or "rpId" not in row:
        raise ValueError("invalid Radioplayer event")
    if "song" not in row and row.get("type") == "PI":
        return ""
    if not isinstance(row.get("song"), bool):
        raise ValueError("missing Radioplayer song flag")
    if row["rpId"] != channel or row["song"] is not True:
        return ""
    # Radioplayer's image may be the station logo or a publicity photograph.
    return _live(row.get("artistName"), row.get("name"), _seconds(row.get("startTime")),
                 _seconds(row.get("stopTime")))


def _christmas(body: dict) -> str:
    row = _first(body.get("items"), "channel")
    if row.get("channel") != 132:
        return ""
    # Supla publishes starts only. A blank newest entry always ends the old song.
    start = _seconds(row.get("timestamp"))
    return _live(row.get("artist"), row.get("song"), start, start + 300)


def _supla_start(start: int, iso_date: object) -> tuple[float, float]:
    """Keep Supla's fractions only when the UTC instant agrees with its Unix second."""
    if isinstance(iso_date, str):
        try:
            stamp = datetime.fromisoformat(iso_date)
            if stamp.tzinfo is not None:
                precise = stamp.timestamp()
                if start <= precise < start + 1:
                    return precise, precise
        except (ValueError, OverflowError, OSError):
            pass
    return start, start + 1


def _hitmix(body: dict, playlist: dict, delay: tuple[float, float]) -> str:
    results, items = body.get("results"), playlist.get("items")
    if not isinstance(results, dict) or "now" not in results or not isinstance(items, list):
        raise ValueError("missing HitMix playlist")
    previous = results.get("previous", [])
    if not isinstance(previous, list):
        raise ValueError("invalid HitMix event history")
    all_events = [results["now"], *previous]
    if any(not isinstance(row, dict) or "rpId" not in row for row in all_events if row is not None):
        raise ValueError("invalid HitMix event")
    if any(not isinstance(row, dict) or "channel" not in row for row in items):
        raise ValueError("invalid Supla entry")
    rows = [(_seconds(row.get("timestamp")), row) for row in items
            if isinstance(row, dict) and row.get("channel") == 55]
    clock = time.time()
    shortest, longest = delay
    start = max((t for t, _ in rows if 0 < t <= clock - shortest), default=0)
    active = [row for t, row in rows if t == start and t > 0]
    if len(active) != 1:
        return ""
    artist, song = _text(active[0].get("artist")), _text(active[0].get("song"))
    if not artist or not song:
        return ""
    # Supla times the audio. Radioplayer supplies a duration, with its own
    # publication delay. Repeated titles need to identify the same airing.
    events = {(_seconds(row.get("startTime")), _seconds(row.get("stopTime")))
              for row in all_events if isinstance(row, dict)
              and row.get("rpId") == "185" and row.get("song") is True
              and _text(row.get("artistName")) == artist and _text(row.get("name")) == song
              and abs(_seconds(row.get("startTime")) - start) <= 60}
    if len(events) != 1:
        return ""
    rp_start, rp_stop = events.pop()
    if not 0 < rp_stop - rp_start <= 86400:
        return ""
    if sum(1 for t, row in rows if abs(rp_start - t) <= 60 and _text(row.get("artist")) == artist
           and _text(row.get("song")) == song) != 1:
        return ""
    early, late = _supla_start(start, active[0].get("date"))
    end = min([early + rp_stop - rp_start, *(t for t, _ in rows if t > start)])
    # Show the song once even the slowest plausible sample is inside it.
    return _live(artist, song, math.ceil(late + longest), math.floor(end + shortest))


def _rayo(rows: list, helsinki: ZoneInfo) -> str:
    row = _first(rows, "nowPlayingTrackId")
    track_id = _seconds(row.get("nowPlayingTrackId"))
    if track_id <= 0:
        return ""
    wall = datetime.strptime(_text(row.get("nowPlayingTime")), "%Y-%m-%d %H:%M:%S")
    # On the autumn clock change the second 03:xx starts an hour after the first.
    # Pick the newest occurrence that has actually begun.
    clock = time.time()
    starts = [int(wall.replace(tzinfo=helsinki, fold=fold).timestamp()) for fold in (0, 1)]
    start = max((stamp for stamp in starts if stamp <= clock
                 and datetime.fromtimestamp(stamp, helsinki).replace(tzinfo=None) == wall), default=0)
    stop = start + _seconds(row.get("nowPlayingDuration"))
    cover = f"https://media.bauerradio.com/image/upload/tracks/{track_id}.jpg"
    image = row.get("nowPlayingImage")
    if not isinstance(image, str) or not re.fullmatch(re.escape(cover) + r"(?:\?ver=\d+)?", image):
        cover = ""
    return _live(row.get("nowPlayingArtist"), row.get("nowPlayingTrack"), start, stop, cover)


def _fip(body: dict) -> str:
    steps = body.get("steps")
    if body.get("stationId") != 7 or not isinstance(steps, dict):
        raise ValueError("missing FIP playlist")
    if steps and not any(isinstance(row, dict) and "stationId" in row and "start" in row and "end" in row
                         for row in steps.values()):
        raise ValueError("invalid FIP playlist entries")
    clock = time.time()
    playing = [row for row in steps.values() if isinstance(row, dict)
               and row.get("stationId") == 7 and _seconds(row.get("start")) <= clock < _seconds(row.get("end"))]
    if not playing:
        return ""
    row = max(playing, key=lambda item: (_seconds(item.get("start")), _seconds(item.get("depth"))))
    artists = row.get("highlightedArtists")
    if row.get("embedType") != "song" or not isinstance(artists, list):
        return ""
    cover = row.get("visual")
    cover_id = row.get("coverUuid")
    if not (isinstance(cover_id, str) and re.fullmatch(r"[\da-fA-F-]+", cover_id)
            and isinstance(cover, str) and re.fullmatch(
                r"https://www\.radiofrance\.fr/s3/(?:cruiser-production(?:-eu3)?|rf-cruiser-embed-production)"
                r"/\d{4}/\d{2}/" + re.escape(cover_id) + r"/\d+x\d+_[a-zA-Z0-9._-]+\.jpg", cover)):
        cover = ""
    return _live(", ".join(_text(a) for a in artists if _text(a)), row.get("title"),
                 _seconds(row.get("start")), _seconds(row.get("end")), cover)


def _abc_cover(release: object) -> str:
    artworks = release.get("artwork") if isinstance(release, dict) else None
    if not isinstance(artworks, list):
        return ""
    for art in artworks:
        if not isinstance(art, dict) or art.get("type") != "cover":
            continue
        url = art.get("url")
        if not isinstance(url, str) or re.search("logo|default|placeholder", url, re.IGNORECASE):
            continue
        if re.fullmatch(
            r"https://(?:www\.abc\.net\.au/(?:dig/covers/(?:original/)?|triplej/albums/)"
            r"|images\.abcradio\.net\.au/(?:abc-music-api-triplej-production/)?release/[a-zA-Z0-9]+/)"
            r"[a-zA-Z0-9_-]+(?:\.[a-zA-Z0-9_-]+)*\.(?:jpg|jpeg|png)", url, re.IGNORECASE,
        ):
            return url
    return ""


def _abc(body: dict, channel: str) -> str:
    row = _first(body.get("items"), "service_id")
    summary, rec = row.get("summary"), row.get("recording")
    if not (row.get("service_id") == channel and row.get("entity") == "Play"
            and isinstance(summary, dict) and isinstance(rec, dict)):
        return ""
    stamp = datetime.fromisoformat(_text(row.get("played_time")))
    if stamp.tzinfo is None:
        return ""
    start = int(stamp.timestamp())
    release = row.get("release")
    releases = rec.get("releases")
    if not isinstance(release, dict) and isinstance(releases, list) and len(releases) == 1:
        release = releases[0]
    return _live(summary.get("artist"), summary.get("title"), start,
                 start + _seconds(rec.get("duration")), _abc_cover(release))


def current(provider: str, channel: str, *, air_delay: tuple[float, float] | None = None) -> str | None:
    """Return a bounded song, an empty confirmed gap, or None for a failed fetch."""
    try:
        if provider == "rayo":
            helsinki = ZoneInfo("Europe/Helsinki")
            stamp = datetime.fromtimestamp(time.time(), helsinki).strftime("%Y-%m-%d %H:%M:%S")
            address = f"https://listenapi.planetradio.co.uk/api9.2/events/{channel}/{urllib.parse.quote(stamp)}/1"
            body = _fetch(address)
            return _rayo(body, helsinki) if isinstance(body, list) else None
        if provider == "radioplayer":
            if channel == "185" and (air_delay is None or not 0 <= air_delay[0] <= air_delay[1]
                                     or not math.isfinite(air_delay[1])):
                return ""
            body = _fetch(f"https://core-search.radioplayer.cloud/246/qp/v4/events?rpId={channel}")
            if channel == "185" and air_delay is not None:
                listing = _fetch("https://supla-playlist.nm-services.nelonenmedia.fi/playlist?channel=55&limit=8")
                return _hitmix(body, listing, air_delay) if isinstance(body, dict) and isinstance(listing, dict) else None
            return _event(body, channel) if isinstance(body, dict) else None
        if provider == "supla":
            body = _fetch("https://supla-playlist.nm-services.nelonenmedia.fi/playlist?channel=132&limit=3")
            return _christmas(body) if isinstance(body, dict) else None
        if provider == "fip":
            body = _fetch("https://api.radiofrance.fr/livemeta/pull/7")
            return _fip(body) if isinstance(body, dict) else None
        if provider == "abc":
            body = _fetch(f"https://music.abcradio.net.au/api/v1/plays/search.json?station={channel}&limit=1")
            return _abc(body, channel) if isinstance(body, dict) else None
    except (HTTPException, OSError, ValueError, OverflowError, RecursionError, ZoneInfoNotFoundError):
        return None
    return None
