# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""Public directory data as it arrives from each provider."""
import json
import runpy
from pathlib import Path

import pytest

PARSE = runpy.run_path(str(Path(__file__).resolve().parents[1] /
                           "package/contents/ui/directorysources.py"))["parse"]


def iprd(*stations):
    return list(PARSE("iprd", json.dumps({"stations": stations}).encode()))


def test_iprd_uses_country_and_streams_without_inventing_technical_details():
    rows = iprd({"name": "Québec Jazz", "country": "Canada", "source": "streams/ca/ca.m3u",
                 "language": ["Catalan"], "genres": ["Jazz", "Blues"],
                 "website": "https://logos.example.org", "logo": "https://logos.example.org/a.png",
                 "streams": [{"url": "file:///tmp/other"},
                             {"url": "https://radio.example.org/live",
                              "bitrate": 128, "format": "MP3"}]})
    assert len(rows) == 1
    row = rows[0]
    assert (row["name"], row["url"], row["country"], row["countrycode"]) == (
        "Québec Jazz", "https://radio.example.org/live", "Canada", "CA")
    assert row["tags"] == "Jazz,Blues"
    assert row["favicon"] == "https://logos.example.org/a.png"
    assert (row["language"], row["codec"], row["bitrate"]) == ("", "", 0)
    assert not row.get("stationuuid") and not row.get("homepage")


def test_directory_rejects_unusable_or_private_stream_and_logo_addresses():
    bad = ["https://localhost./", "http://127.1/", "http://2130706433/",
           "http://[::1]/", "http://[::127.0.0.1]/", "http://10.1.2.3/", "http://user@radio.example.org/",
           "https://radio.example.org/bad\nrow", "ftp://radio.example.org/",
           "http://radio.example.org:99999/", "http://127%2e0%2e0%2e1/",
           "http://radio.example.org\\@10.0.0.1/"]
    def row(url):
        return {"name": "Reed FM", "logo": "http://10.0.0.1/a.png",
                "streams": [{"url": url}]}

    rows = iprd(None, *map(row, bad), row("https://radio.example.org/live.flac"))
    assert [(r["url"], r["codec"], r.get("favicon", "")) for r in rows] == [
        ("https://radio.example.org/live.flac", "FLAC", "")]


def test_icecast_keeps_audio_bitrate_but_discards_video_and_default_mount_names():
    def entry(name, kind, bitrate):
        return (f"<entry><server_name>{name}</server_name><server_type>{kind}</server_type>"
                f"<bitrate>{bitrate}</bitrate><genre>Jazz</genre>"
                "<listen_url>https://radio.example.org/live</listen_url></entry>")

    feed = ("<directory>" + entry("Radio Club 80", "audio/aac; charset=UTF-8", 96)
            + entry("Studio Camera", "video/webm", 2048)
            + entry("Studio Camera", "application/ogg; codecs=theora", 512)
            + entry("Unspecified name", "audio/aac", 128)
            + entry("Radio Patapoe", "application/ogg", 96000)
            + entry("Clear FM", "audio/flac", 6144)
            + entry("Quiet FM", "audio/ogg; codecs=opus", 0) + "</directory>")
    rows = list(PARSE("icecast", feed.encode()))
    assert [(row["name"], row["bitrate"], row["codec"]) for row in rows] == [
        ("Radio Club 80", 96, "AAC"), ("Radio Patapoe", 96, "OGG"),
        ("Clear FM", 6144, "FLAC"), ("Quiet FM", 0, "OPUS")]
    assert (rows[0]["countrycode"], rows[0]["language"], rows[0]["tags"]) == ("", "", "Jazz")


def test_laut_station_ids_remain_on_the_broadcasters_stream_host():
    rows = list(PARSE("laut", json.dumps(["1_slowradio", "../play", "x/y", "---", None, ""]).encode()))
    assert len(rows) == 1
    assert (rows[0]["name"], rows[0]["url"], rows[0]["bitrate"], rows[0]["countrycode"]) == (
        "1_slowradio", "https://stream.laut.fm/1_slowradio", 0, "")


@pytest.mark.parametrize(("source", "feed"), [
    ("iprd", b"{}"), ("icecast", b"<html/>"), ("laut", b"{}"),
    ("icecast", b'<!DOCTYPE directory [<!ENTITY n "forged">]><directory/>'),
])
def test_wrong_or_unsupported_documents_do_not_replace_good_catalogues(source, feed):
    with pytest.raises(ValueError):
        list(PARSE(source, feed))
