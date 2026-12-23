# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""Exercise reader completions against a current song in the applet's Qt handler."""

import os
import subprocess
from pathlib import Path

import pytest


def test_reader_completions(tmp_path: Path) -> None:
    runner = os.environ.get("QMLTESTRUNNER", "/usr/lib/qt6/bin/qmltestrunner")
    if not os.access(runner, os.X_OK):
        pytest.skip(f"no Qt 6 qmltestrunner at {runner}")
    ui = Path(__file__).resolve().parents[1] / "package/contents/ui"
    (tmp_path / "ui").symlink_to(ui, target_is_directory=True)
    source = (ui / "main.qml").read_text()
    begin = source.index('            if (cmd.indexOf("reader.py") < 0) return;')
    end = source.index("\n        }\n        target: executable", begin)
    request = source.index("    function getStreamInfo(")
    request_end = source.index("\n    }", request) + len("\n    }")
    (tmp_path / "tst_reply.qml").write_text("""
import QtQuick
import QtTest
import "ui"
import "ui/RetryLogic.js" as RetryLogic
import "ui/CoverLogic.js" as CoverLogic
import "ui/TitlePollLogic.js" as TitlePollLogic

TestCase {
    id: root
    name: "ReaderReply"
    property string title: "Current song"
    property string metadata: "Artist - Current song"
    property string _icyAtTitle: ""
    property bool _icyInFlight: true
    property int _icyUrlGen: 3
    property int _icyRouteFrom: -1
    property bool _stationPlaylist: false
    property int _icyEmptyCount: 0
    property bool _tsPaused: false
    property bool _qtMetaWorks: false
    property bool fadeStopInProgress: false
    property bool isError: false
    property string trackTitle: "Current song"
    property string currentStation: "Radio"
    property string _podPlayingUrl: ""
    property string _noIcySource: ""
    property string _icyQueryUrl: ""
    property string _icyUrlFile: "/unused-in-the-test"
    property string _icyUrlFileFor: playMusic.source
    property string _icyTitled: ""
    property var _titleTurn: ({})
    property bool thrifty: false
    property int calls: 0
    property string command: ""
    property alias bufferRate: meter
    BufferBitrate { id: meter; path: timeshift.bufPath }
    QtObject { id: executable; function exec(cmd) { root.command = cmd; root.calls++ } }
    HitMixClock { id: hitMixClock; app: root }
    QtObject { id: playMusic; property string source: "https://radio.example/live"; property double position: 0 }
    QtObject {
        id: timeshift
        property bool shifted: false
        property string bufPath: ""
        function titleAnswer(ogg, result, url) { return false }
        function liveTitleSeen() {}
        function titlesInBuffer(url) { return bufPath !== "" }
    }
    // The applet's own name poll: an empty answer is its to count.
    NamePoll { id: namePoll; app: root; engine: timeshift; clock: hitMixClock; player: playMusic }
    property alias infoTimer: namePoll.ticker
    property alias fastRetryTimer: namePoll.retry
    property alias noIcyRecheck: namePoll.recheck
    function _icyStreamTarget(url) { return url }
    function isPlaying() { return true }
    function nextSeq() { return calls + 1 }
""" + source[request:request_end] + """
    function reply(cmd, stdout) {
""" + source[begin:end] + """
    }
    function test_shifted_input_requires_this_taps_proved_clock() {
        const station = "https://aud-stream-hitmix.nm-elemental.nelonenmedia.fi/playlist-256000.m3u8"
        const now = Date.now()
        hitMixClock.open(station, "/tmp/buffer-2.mka", now)
        const head = now / 1000 - 20
        hitMixClock.accept(hitMixClock.probe + hitMixClock.pending, head + " " + head, now)
        timeshift.shifted = true
        let old = metadata
        let next = "__STATION_PLAYLIST__\\nNew Artist\\tNew Song\\t" + (Math.floor(now/1000)+50)
        reply("reader.py # ICYGEN 3", next)
        compare(metadata, old, "A response without an audio-time estimate cannot label the buffer")
        playMusic.position = 5000
        let cmd = "reader.py" + hitMixClock.options(playMusic.position, now) + " # ICYGEN 3"
        _tsPaused = true
        reply(cmd, next)
        compare(metadata, old, "A late answer cannot change a parked cover")
        _tsPaused = false
        reply(cmd, next)
        compare(metadata, next, "A song confirmed at the decoder's position can replace the parked cover")
        reply(cmd, "__STATION_PLAYLIST__")
        compare(metadata, "", "A confirmed break must clear that song again")
        hitMixClock.open("https://other.example/live", "", now)
        metadata = old
        reply(cmd, next)
        compare(metadata, old, "Another time-shifted source gets no HitMix cover")
        timeshift.shifted = false
    }
    function exec(cmd) {}
    function init() {
        timeshift.bufPath = ""; _icyUrlGen = 3
        playMusic.source = "https://radio.example/live"; _titleTurn = ({})
        timeshift.shifted = false; hitMixClock.open("", "", Date.now())
        metadata = "Artist - Current song"; _icyAtTitle = title; _icyInFlight = true
        _tsPaused = false; _stationPlaylist = false; _icyEmptyCount = 0
        // The song on screen came from this station: it has shown a title.
        _icyTitled = playMusic.source; _noIcySource = ""; trackTitle = "Current song"
        pastTheGrace()
    }
    // An empty answer in a source's first seconds counts against no station.
    function pastTheGrace() { namePoll._source = TitlePollLogic.fresh(0) }
    function test_buffer_title_and_rate_belong_to_the_current_request() {
        timeshift.bufPath = "/tmp/first station.ogg"
        _icyInFlight = false
        getStreamInfo(playMusic.source, "", true)
        const first = command
        verify(first.indexOf(" --oggbuf-info ") > 0)
        reply(first, JSON.stringify({title: "Artist - First", kbps: 974}))
        compare(metadata, "Artist - First\\t")
        compare(meter.kbps, 974)
        timeshift.bufPath = "/tmp/second station.ogg"
        ++_icyUrlGen
        getStreamInfo(playMusic.source, "", true)
        const second = command
        reply(first, JSON.stringify({title: "Old song", kbps: 1234}))
        verify(_icyInFlight)
        compare(meter.kbps, 0)
        reply(second, JSON.stringify({title: "", kbps: 4216}))
        verify(!_icyInFlight)
        compare(meter.kbps, 4216)
        compare(metadata, "Artist - First\\t", "A rate without a song is never title text")
    }
    function test_unavailable_station_keeps_the_song_until_its_deadline() {
        reply("reader.py # ICYGEN 3", "__STATION_PLAYLIST_UNAVAILABLE__")
        compare(metadata, "Artist - Current song")
        verify(_stationPlaylist)
    }
    function test_confirmed_programme_ends_the_song() {
        reply("reader.py # ICYGEN 3", "__STATION_PLAYLIST__")
        compare(metadata, "")
    }
    function test_same_station_accepts_the_next_poll_after_a_reader_outage() {
        _icyInFlight = false; calls = 0
        getStreamInfo(playMusic.source, "", true)
        compare(calls, 1)
        getStreamInfo(playMusic.source, "", true)
        compare(calls, 1)
        reply(command, "__STATION_PLAYLIST_UNAVAILABLE__")
        getStreamInfo(playMusic.source, "", true)
        compare(calls, 2)
        reply(command, "__STATION_PLAYLIST__")
        compare(metadata, "")
    }
    function test_empty_icy_field_only_clears_its_own_live_title() {
        reply("reader.py # ICYGEN 2", "__ICY_CLEAR__")
        compare(metadata, "Artist - Current song")
        _tsPaused = true
        reply("reader.py # ICYGEN 3", "__ICY_CLEAR__")
        compare(metadata, "Artist - Current song")
        _tsPaused = false; _icyAtTitle = "Earlier song"
        reply("reader.py # ICYGEN 3", "__ICY_CLEAR__")
        compare(metadata, "Artist - Current song")
        _icyAtTitle = title
        reply("reader.py # ICYGEN 3", "__ICY_CLEAR__")
        compare(metadata, "")
    }
    function test_a_station_that_never_shows_a_title_gets_its_six_polls_and_no_more() {
        // StreamTitle='' for the whole listen. Each answer was read as a
        // song's end, which starts the count of empty polls over, so the
        // sixth never came and a reader went out every five seconds.
        metadata = ""; trackTitle = ""; _icyTitled = ""
        for (let i = 0; i < 5; i++) reply("reader.py # ICYGEN 3", "__ICY_CLEAR__")
        compare(_icyEmptyCount, 5, "an empty title from a station that has shown none is not counted")
        compare(_noIcySource, "")
        reply("reader.py # ICYGEN 3", "__ICY_CLEAR__")
        compare(_noIcySource, playMusic.source, "the station is polled for ever")
        compare(metadata, "")
    }
    function test_a_station_with_titles_is_not_written_off_over_a_break() {
        metadata = ""; trackTitle = ""; _icyTitled = ""
        reply("reader.py # ICYGEN 3", "Artist - Song\\t")
        compare(metadata, "Artist - Song\\t")
        // Its song ends and a long break follows, empty title after empty title.
        _icyAtTitle = title
        for (let i = 0; i < 8; i++) reply("reader.py # ICYGEN 3", "__ICY_CLEAR__")
        compare(metadata, "")
        compare(_icyEmptyCount, 0)
        compare(_noIcySource, "", "a break is taken for a station without titles")
    }
    function test_an_hls_name_is_asked_for_once_in_ten_seconds() {
        playMusic.source = "https://radio.example/live.m3u8"
        _icyInFlight = false; calls = 0
        getStreamInfo(playMusic.source, "", true)
        compare(calls, 1)
        reply(command, "Artist - Song\\t")
        getStreamInfo(playMusic.source, "", true)
        compare(calls, 1, "the playlist and a segment are downloaded on every poll")
        ++_icyUrlGen
        getStreamInfo(playMusic.source, "", true)
        compare(calls, 2, "a new source waits for the old one's turn")
    }
    function test_a_nameless_hls_station_is_left_after_three_blank_asks() {
        playMusic.source = "https://radio.example/live.m3u8"
        metadata = ""; trackTitle = ""; _icyTitled = ""
        for (let i = 0; i < 4; i++) reply("reader.py # ICYGEN 3", "")
        compare(_noIcySource, "", "an answer from the station's first seconds counts against it")
        pastTheGrace()
        for (let i = 0; i < 2; i++) reply("reader.py # ICYGEN 3", "")
        compare(_noIcySource, "")
        reply("reader.py # ICYGEN 3", "")
        compare(_noIcySource, playMusic.source, "a station without names is asked past its three")
    }
    function test_the_poll_of_an_hls_station_waits_longer() {
        compare(infoTimer.interval, 5000)
        playMusic.source = "https://radio.example/live.m3u8"
        compare(infoTimer.interval, 12000)
    }
    function test_a_title_from_the_live_edge_is_not_a_delayed_listeners() {
        // Behind live on the tap the reader still answers for the broadcast.
        timeshift.shifted = true
        reply("reader.py # ICYGEN 3", "Live Artist - Live Song\\t")
        compare(metadata, "Artist - Current song", "the header shows a song the listener will hear minutes from now")
        timeshift.shifted = false
        reply("reader.py # ICYGEN 3", "Live Artist - Live Song\\t")
        compare(metadata, "Live Artist - Live Song\\t")
    }
}
""")
    run = subprocess.run([runner, "-input", str(tmp_path), "-silent"], env={**os.environ, "QT_QPA_PLATFORM": "offscreen"},
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace", timeout=30)
    assert run.returncode == 0, run.stdout
