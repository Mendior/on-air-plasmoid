# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""Match a HitMix song against the part of the broadcast reaching the player."""
import importlib
from pathlib import Path

import pytest


def catalog(artist, title, start, stop):
    return {"rpId": "185", "artistName": artist, "name": title, "song": True,
            "startTime": str(start), "stopTime": str(stop)}


def playlist(artist, title, start):
    return {"channel": 55, "artist": artist, "song": title, "timestamp": start}


TAYLOR = catalog("Taylor Swift", "Is It Over Now?", 1795750480, 1795750698)
EMINEM = catalog("Eminem", "Houdini", 1795750861, 1795751081)
SHOW = {"rpId": "185", "type": "PI", "name": "HitMix"}
SONGS = [playlist("Eminem", "Houdini", 1795750841),
         playlist("Taylor Swift", "Is It Over Now?", 1795750460)]


@pytest.fixture
def read(monkeypatch):
    ui = Path(__file__).resolve().parents[1] / "package/contents/ui"
    monkeypatch.syspath_prepend(str(ui))
    mod = importlib.import_module("stationplaylist")

    def run(wall, delay, events, previous, songs=SONGS):
        def fetch(address):
            if "rpId=185" in address:
                return {"results": {"now": events, "previous": previous}}
            assert "supla-playlist.nm-services.nelonenmedia.fi/playlist?channel=55&" in address
            return {"items": songs}
        monkeypatch.setattr(mod.time, "time", lambda: wall)
        monkeypatch.setattr(mod, "_fetch", fetch)
        bounds = (delay, delay) if isinstance(delay, float) else delay
        return mod.current("radioplayer", "185", air_delay=bounds)
    return run


@pytest.mark.parametrize(("wall", "event", "previous", "artist"), [
    (1795750660, TAYLOR, [], "Taylor Swift"),
    (1795750710, SHOW, [TAYLOR], "Taylor Swift"),
    (1795750735, SHOW, [TAYLOR], ""),
    (1795750870, EMINEM, [TAYLOR], ""),
    (1795750950, EMINEM, [TAYLOR], "Eminem"),
    (1795751096, SHOW, [TAYLOR, EMINEM], "Eminem"),
    (1795751125, SHOW, [TAYLOR, EMINEM], ""),
])
def test_artist_matches_the_audible_song_or_break(read, wall, event, previous, artist):
    answer = read(wall, 43.5, event, previous)
    assert answer is not None and answer.split("\t")[0] == artist


def test_shorter_live_delay_expires_at_the_speakers(read):
    answer = read(1795751000, 9.5, EMINEM, [TAYLOR])
    assert answer is not None and abs(float(answer.split("\t")[2]) - 1795751070.5) <= 1
    assert read(1795751075, 9.5, EMINEM, [TAYLOR]) == ""


def test_verified_subsecond_start_keeps_the_song_until_the_audible_end(read):
    row = SONGS[0] | {"date": "2026-11-27T03:40:41.665Z"}
    assert read(1795751081.817, (20.979, 22.052), SHOW, [EMINEM], [row]) == "Eminem\tHoudini\t1795751082"


@pytest.mark.parametrize("date", ["invalid", "2026-11-27T03:40:41.665", "2026-11-27T03:41:41.665Z"])
def test_a_missing_or_inconsistent_date_cannot_extend_the_integer_timestamp(read, date):
    assert read(1795751081.817, (20.979, 22.052), SHOW, [EMINEM], [SONGS[0] | {"date": date}]) == ""


def test_a_delay_range_only_shows_music_common_to_both_ends(read):
    assert read(1795750870, (18, 45), EMINEM, [TAYLOR]) == ""
    assert read(1795750950, (18, 45), EMINEM, [TAYLOR]).startswith("Eminem\t")
    assert read(1795751080, (18, 45), EMINEM, [TAYLOR]) == ""


@pytest.mark.parametrize("different", [
    {"channel": 51}, {"artist": "Other"}, {"song": "Houdini (Radio Mix)"},
    {"timestamp": 1795743641},
])
def test_a_different_song_airing_or_station_cannot_supply_the_start(read, different):
    assert read(1795750900, 43.5, EMINEM, [TAYLOR], [SONGS[0] | different]) == ""


def test_an_ambiguous_repeat_cannot_supply_the_duration(read):
    repeat = EMINEM | {"startTime": "1795750868", "stopTime": "1795750918"}
    assert read(1795750900, 43.5, EMINEM, [repeat]) == ""


def test_another_station_cannot_supply_the_duration(read):
    assert read(1795750900, 43.5, EMINEM | {"rpId": "190"}, []) == ""


@pytest.mark.parametrize("delay", [None, (8, 2), (-1, 8), (0, float("inf"))])
def test_missing_or_invalid_audio_clock_keeps_the_station_logo(read, delay):
    assert read(1795750900, delay, EMINEM, []) == ""


def test_an_unidentified_new_item_ends_the_previous_song(read):
    more = [playlist("", "", 1795750932), *SONGS]
    assert read(1795750960, 43.5, EMINEM, [], more).endswith("\t1795750975")
    assert read(1795750980, 43.5, EMINEM, [], more) == ""


@pytest.mark.parametrize(("now", "prior", "songs"), [
    ([], [], SONGS), (EMINEM, {}, SONGS), (EMINEM, [], [{"error": "offline"}]),
    (EMINEM, [], "unavailable"), (EMINEM, [{"error": "offline"}], SONGS),
])
def test_a_feed_failure_is_distinct_from_a_known_break(read, now, prior, songs):
    assert read(1795750900, 43.5, now, prior, songs) is None
