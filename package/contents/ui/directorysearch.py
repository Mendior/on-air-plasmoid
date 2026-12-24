# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""Search the cached station lists published for internet radio players."""

import argparse
import fcntl
import gzip
import http.client
import io
import json
import os
import re
import sqlite3
import sys
import time
import unicodedata
import urllib.request
import zlib
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from itertools import groupby
from pathlib import Path
from urllib.parse import urlsplit
from xml.etree.ElementTree import ParseError

from directorysources import FEEDS, parse

DAY = 24 * 3600
RETRY = 15 * 60
MAX_BYTES = 32 * 1024 * 1024
# The Icecast list is 9.4 MB and takes 6 s on a fast line. Silence ends a
# download; one that is still arriving gets a minute.
SILENCE_SECONDS = 8
TOTAL_SECONDS = 60
FIELDS = {
    "all": "words",
    "name": "aliases",
    "country": "place",
    "genre": "genre",
    "language": "language",
}


def fetch_feed(source: str) -> bytes:
    """Fetch one known directory, bounding silence, time and uncompressed body."""
    request = urllib.request.Request(
        FEEDS[source],
        headers={
            "User-Agent": "OnAir/2026.47",
            "Accept-Encoding": "gzip",
        },
    )
    deadline = time.monotonic() + TOTAL_SECONDS
    with urllib.request.urlopen(request, timeout=SILENCE_SECONDS) as response:
        body = bytearray()
        # read() waits for a full block before the clock is looked at again;
        # read1 hands over each packet as it comes.
        while len(body) <= MAX_BYTES and time.monotonic() < deadline:
            chunk = response.read1(128 * 1024)
            if not chunk:
                break
            body.extend(chunk)
        else:
            raise ValueError("directory download exceeded its limit")
        if response.headers.get("Content-Encoding", "").lower() == "gzip":
            with gzip.GzipFile(fileobj=io.BytesIO(body)) as zipped:
                data = zipped.read(MAX_BYTES + 1)
            if len(data) > MAX_BYTES:
                raise ValueError("directory expanded past its limit")
            return data
        return bytes(body)


def fold(text: str) -> str:
    """Fold case and accents for station names in the search index."""
    return "".join(
        c
        for c in unicodedata.normalize("NFKD", text.casefold())
        if not unicodedata.combining(c)
    )


def url_key(url: str) -> str:
    """Use the popup's SearchLogic.urlKey spelling for HTTP stream identity."""
    parts = urlsplit(url)
    host = parts.netloc.lower().removesuffix(
        ":443" if parts.scheme == "https" else ":80"
    )
    suffix = url[len(parts.scheme) + 3 + len(parts.netloc) + len(parts.path) :]
    path = parts.path.rstrip("/")
    if (
        host.endswith(".stream.laut.fm")
        and re.fullmatch("/[a-z0-9_-]+", path)
        and host == path[1:].replace("_", "").strip("-") + ".stream.laut.fm"
    ):
        host = "stream.laut.fm"
    return host + path + suffix


def compact(row: dict) -> str:
    return json.dumps(row, ensure_ascii=False, separators=(",", ":"))


def index_rows(db: sqlite3.Connection) -> Iterator[tuple]:
    """Combine names and complementary metadata only for the same audio address."""
    saved = db.execute(
        "SELECT stream,row FROM inventory ORDER BY stream,(source='iprd') DESC,source"
    )
    for stream, group in groupby(saved, key=lambda pair: pair[0]):
        rows = [json.loads(payload) for _, payload in group]
        row = rows[0]
        aliases = " ".join(dict.fromkeys(fold(r["name"]) for r in rows))
        for other in rows[1:]:
            for field in (
                "country",
                "countrycode",
                "language",
                "tags",
                "codec",
                "bitrate",
                "homepage",
                "favicon",
            ):
                if not row.get(field) and other.get(field):
                    row[field] = other[field]
        cc = row.get("countrycode", "")
        place = f"{fold(row.get('country', ''))} {cc.lower()}"
        genre = " ".join(dict.fromkeys(fold(r.get("tags", "")) for r in rows))
        language = fold(row.get("language", ""))
        codec = row.get("codec", "")
        formats = f" {codec} "
        # FLAC can be carried in Ogg. Identify the stream the same way the
        # popup does when a directory leaves the codec blank or names its container.
        if codec in ("", "OGG", "UNKNOWN") and (
            re.search(r"\bFLAC\b", row["name"], re.IGNORECASE | re.ASCII)
            or urlsplit(row["url"]).path.lower().endswith(".flac")
        ):
            formats += "FLAC "
        rate = row.get("bitrate", 0)
        if rate > 2000 and " FLAC " not in formats and codec != "OGG":
            rate = 0
        yield (
            stream,
            fold(row["name"]),
            aliases,
            place,
            cc,
            genre,
            language,
            f"{aliases} {place} {genre} {language}",
            formats,
            rate,
            compact(row),
        )


def refresh(
    db: sqlite3.Connection, fetch: Callable[[str], bytes], now: int, retry_failed: bool
) -> tuple[bool, bool]:
    """Keep the last usable snapshot if its replacement is empty or interrupted."""
    db.execute("""CREATE TABLE IF NOT EXISTS feeds
               (source TEXT PRIMARY KEY, updated INTEGER, attempted INTEGER NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS inventory
               (source TEXT, stream TEXT, row TEXT, PRIMARY KEY(source,stream))""")
    db.execute("""CREATE TABLE IF NOT EXISTS catalog (
               stream TEXT PRIMARY KEY, name TEXT, aliases TEXT, place TEXT, cc TEXT, genre TEXT,
               language TEXT, words TEXT, codec TEXT, rate INTEGER, row TEXT)""")
    stamps = {s: (u, a) for s, u, a in db.execute("SELECT * FROM feeds")}
    due = [
        s
        for s in FEEDS
        if s not in stamps
        or (retry_failed and stamps[s][0] != stamps[s][1])
        or now - stamps[s][1] >= (DAY if stamps[s][0] == stamps[s][1] else RETRY)
        or stamps[s][1] > now
    ]
    if due:
        with ThreadPoolExecutor(max_workers=min(4, len(due))) as pool, db:
            downloads = {s: pool.submit(fetch, s) for s in due}
            changed = False
            for s in due:
                try:
                    rows = [
                        (s, url_key(row["url"]), compact(row))
                        for row in parse(s, downloads.pop(s).result())
                    ]
                    if not rows:
                        raise ValueError("empty directory")
                except (
                    OSError,
                    ValueError,
                    EOFError,
                    zlib.error,
                    ParseError,
                    http.client.HTTPException,
                ):
                    db.execute(
                        """INSERT INTO feeds VALUES (?,NULL,?)
                               ON CONFLICT(source) DO UPDATE SET attempted=excluded.attempted""",
                        (s, now),
                    )
                    continue
                db.execute("DELETE FROM inventory WHERE source=?", (s,))
                db.executemany("INSERT OR IGNORE INTO inventory VALUES (?,?,?)", rows)
                db.execute("INSERT OR REPLACE INTO feeds VALUES (?,?,?)", (s, now, now))
                changed = True
            if changed:
                db.execute("DELETE FROM catalog")
                db.executemany(
                    "INSERT INTO catalog VALUES (?,?,?,?,?,?,?,?,?,?,?)", index_rows(db)
                )
    status = list(db.execute("SELECT updated,attempted FROM feeds"))
    return not any(u is not None for u, _ in status), any(u != a for u, a in status)


def page(db: sqlite3.Connection, opts: argparse.Namespace) -> tuple[list, bool]:
    """Filter before grouping and paging, so duplicates cannot consume a result."""
    field = FIELDS[opts.mode]
    conditions = []
    values: list[str | int] = []
    typed = fold(opts.query.strip())[:300]
    for word in typed.split()[:40]:
        conditions.append(f"instr({field}, ?) > 0")
        values.append(word)
    if opts.country:
        conditions.append("cc = ?")
        values.append(opts.country.upper())
    if opts.codec:
        conditions.append("instr(codec, ?) > 0")
        values.append(f" {opts.codec.upper()} ")
    if opts.min_rate or opts.max_rate:
        conditions.append("rate >= ?")
        values.append(max(1, opts.min_rate))
    if opts.max_rate:
        conditions.append("rate <= ?")
        values.append(opts.max_rate)
    where = " AND ".join(conditions) or "1"
    order = "rate DESC, " if opts.order == "bitrate" else ""
    limit = min(100, max(1, opts.limit))
    # Values stay bound, including the search text. Only the fixed column names
    # in FIELDS and the two ordering expressions become part of the statement.
    sql = f"""SELECT row,CASE WHEN name=? THEN 0 WHEN instr(name,?)=1 THEN 1 ELSE 2 END AS relevance
            FROM catalog WHERE {where}
            ORDER BY {order}relevance,name,stream LIMIT ? OFFSET ?"""  # noqa: S608 - only fixed column names and ordering expressions
    rows = db.execute(
        sql, [typed, typed, *values, limit + 1, max(0, opts.offset)]
    ).fetchall()
    return [json.loads(row) for row, _ in rows[:limit]], len(rows) > limit


def lookup(
    cache: Path,
    opts: argparse.Namespace,
    fetch: Callable[[str], bytes] = fetch_feed,
    now: int | None = None,
) -> dict:
    """Refresh on demand and answer one search without retaining any listener query."""
    cache.mkdir(mode=0o700, parents=True, exist_ok=True)
    with closing(sqlite3.connect(cache / "stations.sqlite", timeout=30)) as db:
        with (cache / "refresh.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            error, partial = refresh(
                db, fetch, int(time.time()) if now is None else now, opts.retry_failed
            )
        rows, more = page(db, opts)
    return {"rows": rows, "more": more, "error": error, "partial": partial}


def arguments(argv: list[str]) -> argparse.Namespace:
    """Parse the search controls shared by the popup and settings."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--query", required=True)
    parser.add_argument("--retry-failed", action="store_true")
    parser.add_argument("--mode", choices=FIELDS, default="all")
    parser.add_argument(
        "--order", choices=("relevance", "bitrate"), default="relevance"
    )
    parser.add_argument("--country", default="")
    parser.add_argument("--codec", default="")
    for name, default in (
        ("min-rate", 0),
        ("max-rate", 0),
        ("offset", 0),
        ("limit", 30),
    ):
        parser.add_argument(f"--{name}", type=int, default=default)
    return parser.parse_args(argv)


if __name__ == "__main__":
    opts = arguments(sys.argv[1:])
    base = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache")
    try:
        result = lookup(base / "onair" / "directories-v1", opts)
    except (OSError, sqlite3.Error):
        result = {"rows": [], "more": False, "error": True, "partial": False}
    print(json.dumps(result, ensure_ascii=True, separators=(",", ":")))
