# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""Apply on the settings page leaves the station on the air alone."""

import os
import re
import subprocess
from pathlib import Path

import pytest

UI = Path(__file__).resolve().parents[1] / "package/contents/ui"


def test_apply_keeps_the_station_on_the_air(tmp_path: Path) -> None:
    runner = os.environ.get("QMLTESTRUNNER", "/usr/lib/qt6/bin/qmltestrunner")
    if not os.access(runner, os.X_OK):
        pytest.skip(f"no Qt 6 qmltestrunner at {runner}")
    (tmp_path / "ui").symlink_to(UI, target_is_directory=True)
    src = (UI / "main.qml").read_text(encoding="utf-8")
    reload = re.search(r"(?ms)^    function reloadStationsModel\(.*?^    }", src)
    written = re.search(r"(?ms)^        function onServersChanged\(.*?^        }", src)
    popup = re.search(r"(?ms)^    function _listWrite\(.*?^    }", src)
    mark = re.search(r"(?ms)^    function _markLastStation\(.*?^    }", src)
    assert reload and written and popup and mark
    (tmp_path / "tst_apply.qml").write_text(
        """
import QtQuick
import QtTest
import QtMultimedia
import "ui" as Ui
import "ui/CastLogic.js" as CastLogic
import "ui/DoorLogic.js" as DoorLogic
import "ui/TransportLogic.js" as TransportLogic
TestCase {
    id: root
    name: "SettingsApply"
    property var favoriteNames: []
    property var _stationNameByHost: ({})
    property bool _serversJsonNagged: false
    property bool _reorderKeepPlaying: false
    property bool _popupWrite: false
    property bool _wantsPlaying: false
    property string _podPlayingKey: ""
    property string _podPlayingUrl: ""
    property var _pausedFile: null
    property string _currentOrigUrl: ""
    property string _previewUrl: ""
    property string _lookingUp: ""
    property string currentStation: ""
    property string currentStationFavicon: ""
    property string _alarmToneUrl: "file:///usr/share/onair/chime.ogg"
    property int lastPlay: -1
    property int sessionsEnded: 0
    property bool _casting: false
    property var _castRow: null
    property int castStops: 0
    readonly property string a: "http://a.example/live"
    readonly property string b: "http://b.example/live"
    readonly property string c: "http://c.example/live"
    QtObject { id: cfg; property string servers: ""; property string favorites: "[]"; property string lastStation: "" }
    QtObject {
        id: playMusic
        property bool playing: false
        property bool paused: false
        readonly property int playbackState: playing ? MediaPlayer.PlayingState
                                             : paused ? MediaPlayer.PausedState : MediaPlayer.StoppedState
        property string source: ""
        property int stops: 0
        function stop() { stops++; playing = false; paused = false }
    }
    QtObject {
        id: logoBackfill
        property bool storing: false
        property int looked: 0
        function listChanged() { looked++ }
    }
    property int syncs: 0
    QtObject { id: timeshift; property string bufPath: ""; property bool shifted: false }
    // The write the popup makes reaches the handler the way it does in the widget.
    Connections { id: popupWrites; target: cfg; enabled: false; function onServersChanged() { root.onServersChanged() } }
    Ui.StationsModel { id: stationsModel }
    function isPlaying() { return playMusic.playing }
    function syncFavicons() { syncs++ }
    function _tsSessionOver() { sessionsEnded++ }
    function notify() {}
    function i18n(s) { return s }
    function _castStopAll() { castStops++ }
    function _castEnd() { _casting = false }
    function _orderSpent() { _wantsPlaying = false }
"""
        + reload[0].replace("Plasmoid.configuration.", "cfg.")
        + "\n"
        + written[0].replace("Plasmoid.configuration.", "cfg.")
        + "\n"
        + popup[0].replace("Plasmoid.configuration.", "cfg.")
        + "\n"
        + mark[0].replace("Plasmoid.configuration.", "cfg.")
        + """
    function row(name, url, hidden) { return {name: name, hostname: url, active: hidden !== true} }
    function apply(rows) { cfg.servers = JSON.stringify(rows); onServersChanged() }

    // C is clicked and its playlist is still opening: B is what the player holds.
    function test_a_station_picked_a_moment_ago_is_the_one_on() {
        on()
        lastPlay = 2
        _lookingUp = c
        apply([row("C", c), row("A", a), row("B", b)])
        stayed(0, "C")
    }

    // The player shows what the saved row says, as it would after a restart.
    function test_the_row_brings_its_new_logo() {
        on()
        const rows = [row("A", a), row("B", b), row("C", c)]
        rows[1].favicon = "https://logo.example/b.png"
        apply(rows)
        compare(currentStationFavicon, "https://logo.example/b.png")
    }

    // The logo lookups write while they are still asking. A sync for each
    // write would start every missing download again, so they ask for one
    // themselves when they are through.
    function test_a_write_by_the_logo_lookups_starts_no_sync() {
        on()
        const rows = [row("A", a), row("B", b), row("C", c)]
        syncs = 0
        logoBackfill.looked = 0
        logoBackfill.storing = true
        apply(rows)
        compare(syncs, 0)
        compare(logoBackfill.looked, 1)
        logoBackfill.storing = false
        apply(rows)
        compare(syncs, 1)
    }

    // Three saved stations, the second one on the air.
    function on(rows) {
        cfg.servers = JSON.stringify(rows || [row("A", a), row("B", b), row("C", c)])
        _stationNameByHost = ({})
        reloadStationsModel(true)
        playMusic.playing = true
        playMusic.paused = false
        playMusic.source = b
        playMusic.stops = 0
        _currentOrigUrl = b
        currentStation = "B"
        lastPlay = 1
        _wantsPlaying = true
        _previewUrl = ""
        _lookingUp = ""
        sessionsEnded = 0
    }
    function stayed(at, name) {
        compare(playMusic.stops, 0, "the player was stopped")
        compare(sessionsEnded, 0, "the buffer was thrown away")
        compare(_wantsPlaying, true, "the standing order was dropped")
        compare(lastPlay, at)
        compare(currentStation, name)
    }
    function stopped() {
        verify(playMusic.stops > 0, "the player was left running")
        compare(_wantsPlaying, false)
        compare(sessionsEnded, 1)
    }

    function test_apply_keeps_it_data() {
        return [
            {tag: "nothing moved", rows: [row("A", a), row("B", b), row("C", c)], at: 1, name: "B"},
            {tag: "moved down the list", rows: [row("A", a), row("C", c), row("B", b)], at: 2, name: "B"},
            {tag: "another station deleted", rows: [row("B", b), row("C", c)], at: 0, name: "B"},
            {tag: "another station hidden", rows: [row("A", a, true), row("B", b), row("C", c)], at: 0, name: "B"},
            {tag: "another station added", rows: [row("New", "http://n.example/"), row("A", a), row("B", b)], at: 2, name: "B"},
            {tag: "renamed", rows: [row("A", a), row("B again", b), row("C", c)], at: 1, name: "B again"}
        ]
    }
    function test_apply_keeps_it(data) {
        on()
        apply(data.rows)
        stayed(data.at, data.name)
        compare(stationsModel.count, data.rows.filter(r => r.active).length)
    }

    function test_apply_stops_it_data() {
        return [
            {tag: "deleted", rows: [row("A", a), row("C", c)]},
            {tag: "hidden", rows: [row("A", a), row("B", b, true), row("C", c)]},
            {tag: "new address", rows: [row("A", a), row("B", b + "?new"), row("C", c)]}
        ]
    }
    function test_apply_stops_it(data) {
        on()
        apply(data.rows)
        stopped()
    }

    // The connection of a station that has gone silent holds a player that was only
    // stopped, and Plasma with it: the address goes in the same step.
    function test_a_stopped_station_is_let_go_data() {
        return [
            {tag: "playing here", rows: [row("A", a), row("C", c)]},
            {tag: "paused on the local tap", paused: true, source: "http://127.0.0.1:34567/", rows: [row("A", a), row("C", c)]},
            {tag: "a search result starred", source: "http://found.example/live", preview: true}
        ]
    }
    function test_a_stopped_station_is_let_go(data) {
        on()
        if (data.source) playMusic.source = data.source
        if (data.paused) { playMusic.playing = false; playMusic.paused = true }
        if (data.preview) {
            _previewUrl = data.source
            popupWrites.enabled = true
            _listWrite([row("A", a), row("B", b), row("C", c), row("Found", data.source)])
            popupWrites.enabled = false
        } else apply(data.rows)
        verify(playMusic.stops > 0)
        compare(playMusic.playbackState, MediaPlayer.StoppedState)
        compare(playMusic.source, "", "the player was stopped and still holds its connection")
    }

    // The page names a file or an episode by the address in the player, and an address
    // still being opened is let go by whoever takes the player over.
    function test_what_the_stop_leaves_in_the_player_data() {
        return [
            {tag: "a file", source: "file:///home/u/Music/song.mp3"},
            {tag: "an episode that streams", source: "https://show.example/episode.mp3", episode: true},
            {tag: "a pause inside the buffer", source: "file:///run/user/1000/onair/buffer-1.ts", paused: true},
            {tag: "a station that is opening", source: b, opening: true}
        ]
    }
    function test_what_the_stop_leaves_in_the_player(data) {
        on()
        playMusic.source = data.source
        if (data.paused || data.opening) { playMusic.playing = false; playMusic.paused = data.paused === true }
        if (data.episode) { _podPlayingKey = "e1"; _podPlayingUrl = data.source }
        apply([row("A", a)])
        _podPlayingKey = _podPlayingUrl = ""
        verify(playMusic.stops > 0)
        compare(playMusic.source, data.source)
    }

    // Two programmes on one address: the deleted one is not the other.
    function test_a_shared_address_is_not_an_identity() {
        on([row("A", a), row("B", b), row("Other", b)])
        apply([row("A", a), row("Other", b)])
        stopped()
        on([row("A", a), row("B", b), row("Other", b)])
        apply([row("Other", b), row("A", a), row("B", b)])
        stayed(2, "B")
    }

    function test_parked_in_the_buffer() {
        on()
        playMusic.playing = false
        playMusic.source = ""
        apply([row("B", b), row("A", a)])
        stayed(0, "B")
    }

    function test_rewound_into_the_buffer() {
        on()
        playMusic.source = "file:///run/user/1000/onair/buffer-1.ts"
        apply([row("B", b), row("A", a)])
        stayed(0, "B")
    }

    function test_on_a_cast_device() {
        on()
        playMusic.playing = false
        playMusic.source = ""
        apply([row("C", c), row("B", b)])
        stayed(1, "B")
    }

    function test_an_audition_is_no_row_of_the_list() {
        on()
        playMusic.source = "http://found.example/live"
        _previewUrl = playMusic.source
        _currentOrigUrl = playMusic.source
        currentStation = "Found"
        lastPlay = -1
        _wantsPlaying = false
        apply([row("C", c)])
        compare(playMusic.stops, 0)
        compare(sessionsEnded, 0)
        compare(lastPlay, -1)
        compare(currentStation, "Found")
        compare(stationsModel.count, 1)
    }

    // Stopped, the mark follows the station so that Play starts the same one.
    function test_a_stopped_radio_keeps_its_place() {
        on()
        playMusic.playing = false
        currentStation = ""
        _wantsPlaying = false
        apply([row("A", a), row("C", c), row("B", b)])
        compare(lastPlay, 2)
        compare(currentStation, "")
        compare(sessionsEnded, 0)
    }

    function test_the_listeners_own_file_stops_as_before() {
        on()
        playMusic.source = "file:///home/u/Music/song.mp3"
        _currentOrigUrl = ""
        currentStation = "song"
        lastPlay = -1
        _wantsPlaying = false
        apply([row("A", a)])
        verify(playMusic.stops > 0)
    }

    // The popup's star and trash decide for themselves what plays on.
    function test_the_popups_own_write_keeps_its_own_rule() {
        on()
        popupWrites.enabled = true
        _listWrite([row("New", "http://n.example/"), row("A", a), row("B", b), row("C", c)])
        popupWrites.enabled = false
        stopped()
        on()
        apply([row("A", a), row("C", c), row("B", b)])
        stayed(2, "B")
    }

    function test_the_wake_up_tone_stops_as_before() {
        on()
        playMusic.source = _alarmToneUrl
        apply([row("A", a), row("B", b), row("C", c)])
        stopped()
    }

    // B plays on a Chromecast, and on this computer too only when asked.
    function cast(rows, along) {
        on(rows)
        if (along !== true) { playMusic.playing = false; playMusic.source = "" }
        _casting = true
        _castRow = { "address": b, "name": "B" }
        castStops = 0
    }
    function deviceStopped() {
        compare(castStops, 1, "the device plays on")
        compare(_casting, false)
        compare(_wantsPlaying, false, "the order was left standing")
    }
    function devicePlaysOn() {
        compare(castStops, 0, "the device was stopped")
        compare(_casting, true)
    }

    function test_a_deleted_station_stops_on_the_device() {
        cast()
        apply([row("A", a), row("C", c)])
        deviceStopped()
    }

    function test_the_popups_trash_stops_it_too() {
        cast()
        popupWrites.enabled = true
        _listWrite([row("A", a), row("C", c)])
        popupWrites.enabled = false
        deviceStopped()
    }

    function test_beside_this_computer_both_stop() {
        cast(null, true)
        apply([row("A", a), row("C", c)])
        deviceStopped()
        stopped()
    }

    function test_hidden_or_edited_plays_on_the_device_data() {
        return [
            {tag: "nothing moved", rows: [row("A", a), row("B", b), row("C", c)], name: "B", at: b},
            {tag: "another station deleted", rows: [row("B", b), row("C", c)], name: "B", at: b},
            {tag: "hidden", rows: [row("A", a), row("B", b, true), row("C", c)], name: "B", at: b},
            {tag: "renamed", rows: [row("A", a), row("B again", b), row("C", c)], name: "B again", at: b},
            {tag: "new address", rows: [row("A", a), row("B", b + "?new"), row("C", c)], name: "B", at: b + "?new"}
        ]
    }
    function test_hidden_or_edited_plays_on_the_device(data) {
        cast()
        apply(data.rows)
        devicePlaysOn()
        compare(_castRow.name, data.name)
        compare(_castRow.address, data.at)
        // and it is still the same station when it is deleted afterwards
        apply([row("A", a), row("C", c)])
        compare(castStops, 1, "an edit lost track of the station")
    }

    function test_of_two_stations_on_one_address_only_the_cast_one_stops_it() {
        const three = [row("A", a), row("B", b), row("Other", b)]
        cast(three)
        apply([row("A", a), row("B", b)])
        devicePlaysOn()
        cast(three)
        apply([row("A", a), row("Other", b)])
        deviceStopped()
    }

    // A file of one's own plays here while the devices carry the station.
    function test_a_file_here_does_not_keep_the_devices_station() {
        cast()
        playMusic.playing = true
        playMusic.source = "file:///home/u/Music/song.mp3"
        _currentOrigUrl = ""
        currentStation = "song"
        _wantsPlaying = false
        apply([row("A", a)])
        compare(castStops, 1, "the device plays on")
        compare(_casting, false)
    }

    // C was clicked a moment ago: its order is not the deleted station's to end.
    function test_a_station_still_opening_keeps_its_order() {
        cast()
        _lookingUp = c
        apply([row("A", a), row("C", c)])
        compare(castStops, 1, "the device plays on")
        compare(_wantsPlaying, true, "the station still opening lost its order")
    }

    function test_an_audition_on_the_device_is_left_alone() {
        cast()
        _previewUrl = "http://found.example/live"
        _castRow = { "address": _previewUrl, "name": "Found" }
        apply([row("C", c)])
        devicePlaysOn()
    }

    function test_nothing_on_a_device_nothing_to_stop() {
        on()
        castStops = 0
        apply([row("A", a), row("C", c)])
        compare(castStops, 0)
    }
}
""",
        encoding="utf-8",
    )
    result = subprocess.run(
        [runner, "-input", str(tmp_path / "tst_apply.qml")],
        capture_output=True,
        encoding="utf-8",
        env={**os.environ, "QT_QPA_PLATFORM": "offscreen"},
        timeout=60,
        check=False,
    )
    failures = [line for line in result.stdout.splitlines() if "QWARN" not in line]
    assert result.returncode == 0, "\n".join(failures)[-4000:] + result.stderr[-2000:]
