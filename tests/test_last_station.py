# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""The station that played last is still the last one after a restart.

The panel's middle click, Space, the big button and the desk's Play name no
station. They mean the row that played last, and that row used to be forgotten
with the session: the first press after a login put the first station on.
main.qml's own refreshServer, reloadStationsModel and playLast run here, and so
do the lines of its start that read the setting back. So do the roads that
change the list, because a list edited before the first Play moves the rows.
"""

import json
import os
import re
import subprocess
from pathlib import Path

import pytest

UI = Path(__file__).resolve().parents[1] / "package/contents/ui"
FUNCTIONS = ("reloadStationsModel", "refreshServer", "playLast", "_markLastStation", "_listWrite", "removeStation",
             "addStationToList", "onServersChanged")

HARNESS = """
import QtQuick
import QtMultimedia
import QtTest
import "ui" as Ui
import "ui/CastLogic.js" as CastLogic
import "ui/DoorLogic.js" as DoorLogic
import "ui/FaviconLogic.js" as FaviconLogic
import "ui/SearchLogic.js" as SearchLogic
import "ui/TableLogic.js" as TableLogic
import "ui/TransportLogic.js" as TransportLogic
TestCase {
    id: root
    name: "LastStation"
    property bool _reorderKeepPlaying: false
    property bool _popupWrite: false
    property string _lookingUp: ""
    property string _podPlayingKey: ""
    property string _podPlayingUrl: ""
    property string _alarmToneUrl: "file:///usr/share/onair/chime.ogg"
    property string currentStation: ""
    property var _castRow: null
    property int _previewSeq: 0
    property var favoriteNames: []
    property var _stationNameByHost: ({})
    property bool _serversJsonNagged: false
    property int lastPlay: 0
    property bool _casting: false
    property bool _tsPaused: false
    property bool _wantsPlaying: false
    property string currentStationFavicon: ""
    property string _currentOrigUrl: ""
    property string _currentResolvedUrl: ""
    property string _previewUrl: ""
    property string _previewCodec: ""
    property string _previewUuid: ""
    property var _lastAudition: null
    property var _pausedFile: null
    property var _orphanOrder: null
    property var _bitrateCache: ({})
    property var _healTried: ({})
    property int _healRetryAttempts: 0
    property var played: []
    QtObject { id: cfg; property string servers: "[]"; property string favorites: "[]"; property string lastStation: "" }
    SignalSpy { id: saved; target: cfg; signalName: "lastStationChanged" }
    QtObject { id: playMusic; property string source: ""; property int playbackState: MediaPlayer.StoppedState; function stop() {} }
    QtObject { id: timeshift; property bool shifted: false; property bool waitingForTap: false; property string bufPath: "" }
    QtObject { id: logoBackfill; property bool storing: false; function listChanged() {} }
    // A write reaches the applet's handler the way it does in the widget.
    Connections { target: cfg; function onServersChanged() { root.onServersChanged() } }
    QtObject { id: healRetryTimer; function stop() {} }
    QtObject { id: netResumeTimer; function stop() {} }
    QtObject { id: logoBook; function forgive(url) {} }
    Ui.StationsModel { id: stationsModel }
    function notify() {}
    function i18n(s) { return s }
    function isOn() { return false }
    function isPlaying() { return false }
    function syncFavicons() {}
    function _tsSessionOver() {}
    function _orderSpent() {}
    function _castStopAll() {}
    function _castEnd() {}
    function _isAuditionedStation() { return false }
    function _icyStreamTarget(url) { return url }
    function _orderDated() {}
    function stopWithFade() {}
    function timeshiftResume() {}
    function _replayAudition() { played.push("audition") }
    function _playStation(station) { played.push(station.name) }
@MAIN@
    // What a start does, word for word.
    function starts() {
        lastPlay = 0; _lastAudition = null; _currentOrigUrl = ""
@START@
    }
    function station(name, host, active) { return {name: name, hostname: "https://radio.example/" + host, active: active !== false} }
    function list(rows) { cfg.servers = JSON.stringify(rows) }
    function init() {
        cfg.lastStation = ""
        list([station("One", 1), station("Hidden", "h", false), station("Two", 2), station("Three", 3)])
        starts()
        played = []
        saved.clear()
    }
    function test_play_after_a_restart_is_the_station_played_last() {
        refreshServer(2, true)
        starts()
        playLast()
        compare(played, ["Three", "Three"])
    }
    function test_the_last_of_several_is_the_one_kept() {
        refreshServer(2, true); refreshServer(1, true)
        starts()
        compare(lastPlay, 1)
    }
    // The listener's own press lets a dead station's lookup be asked again at
    // once; the widget's own replay leaves that lock where it is.
    function test_a_press_releases_only_that_stations_lookup_lock() {
        const one = station("One", 1).hostname, two = station("Two", 2).hostname
        var stamps = {}
        stamps[one] = 11; stamps[two] = 22
        _healTried = stamps
        refreshServer(1, false)
        compare(_healTried[two], 22)
        refreshServer(1, true)
        compare(Object.keys(_healTried), [one])
        compare(_healTried[one], 11)
    }
    function test_it_is_found_again_in_a_list_that_changed_data() {
        return [
            {tag: "moved down the list", rows: [station("New", 9), station("One", 1), station("Two", 2), station("Three", 3)], row: 3},
            {tag: "renamed", rows: [station("One", 1), station("Drei", 3)], row: 1},
            {tag: "at a new address", rows: [station("One", 1), station("Three", 33)], row: 1},
            {tag: "its address under two names", rows: [station("Other", 3), station("Three", 3)], row: 1},
            {tag: "its name at two addresses", rows: [station("Three", 33), station("Three", 3)], row: 1},
            {tag: "address before name", rows: [station("Three", 33), station("Drei", 3)], row: 1},
            {tag: "hidden", rows: [station("One", 1), station("Three", 3, false), station("Two", 2)], row: 0},
            {tag: "deleted", rows: [station("One", 1), station("Two", 2)], row: 0},
            {tag: "nothing left", rows: [], row: 0},
        ]
    }
    function test_it_is_found_again_in_a_list_that_changed(data) {
        refreshServer(2, true)
        list(data.rows)
        starts()
        compare(lastPlay, data.row)
    }
    // The list is edited after the start and before the first Play: the row moves, the station Play means does not.
    function test_an_edit_before_the_first_play_data() {
        const a = station("A", "a"), b = station("B", "b"), c = station("C", "c"), d = station("D", "d")
        const hidden = station("A", "a", false)
        return [
            {tag: "one above it deleted in the settings", from: [a, b, c, d], to: [b, c, d]},
            {tag: "a new one in front", from: [a, b, c, d], to: [station("N", "n"), a, b, c, d]},
            {tag: "moved to the front", from: [a, b, c, d], to: [c, a, b, d]},
            {tag: "one above it hidden", from: [a, b, c, d], to: [hidden, b, c, d]},
            {tag: "the popup's trash on the first", from: [a, b, c, d], trash: 0},
            {tag: "the popup's trash on the last", from: [a, b, c, d], trash: 3},
            {tag: "a hidden one in front starred", from: [hidden, b, c, d], star: a},
        ]
    }
    function test_an_edit_before_the_first_play(data) {
        list(data.from)
        refreshServer(data.star ? 1 : 2, true)
        starts()
        played = []
        if (data.to) list(data.to)
        else if (data.star) addStationToList(data.star.name, data.star.hostname)
        else removeStation(data.trash, data.from[data.trash].name, data.from[data.trash].hostname)
        playLast()
        compare(played, ["C"])
        compare(JSON.parse(cfg.lastStation).name, "C")
    }
    // The kept station speaks for the time before the first Play only.
    function test_what_has_played_since_goes_before_the_kept_station() {
        const a = station("A", "a"), b = station("B", "b"), c = station("C", "c")
        list([a, b, c])
        refreshServer(0, true)
        starts()
        lastPlay = 1; _currentOrigUrl = b.hostname; currentStation = "B"
        list([a, b])
        compare(lastPlay, 1, "an edit elsewhere moved the mark off the station that is on")
        lastPlay = -1; _currentOrigUrl = ""       // a file of one's own, or an audition
        list([a, b, c])
        compare(lastPlay, -1, "an edit brought a station back over the file")
    }
    // One that moved to a new address keeps its old one in the setting, and its name may be on another row too.
    function test_the_one_on_the_air_is_not_mistaken_for_its_namesake() {
        const twin = station("Three", 33), one = station("One", 1)
        list([twin, one, station("Three", 3)])
        refreshServer(2, true)
        _currentOrigUrl = station("Three", 4).hostname; currentStation = "Three"
        list([twin, one, station("Three", 4)])
        compare(lastPlay, 2)
        removeStation(1, one.name, one.hostname)
        compare(lastPlay, 1, "the trash on another row moved the mark to the namesake")
    }
    function test_a_setting_that_says_nothing_means_the_first_row_data() {
        return [
            {tag: "never played", kept: ""}, {tag: "cut short", kept: '{"name":"Three","host'}, {tag: "null", kept: "null"},
            {tag: "a number", kept: "3"}, {tag: "a list", kept: '["Three"]'}, {tag: "no names in it", kept: "{}"},
            {tag: "empty names", kept: '{"name":"","hostname":""}'}, {tag: "names that are not text", kept: '{"name":3,"hostname":{}}'},
        ]
    }
    function test_a_setting_that_says_nothing_means_the_first_row(data) {
        // A row with nothing in it must not answer to a setting with nothing in it.
        list([station("One", 1), station("Two", 2), {name: "", hostname: "", active: true}])
        cfg.lastStation = data.kept
        starts()
        compare(lastPlay, 0)
        playLast()
        compare(played, ["One"])
    }
    function test_the_setting_is_written_when_the_station_changes_and_only_then() {
        refreshServer(1, true)
        compare(saved.count, 1)
        compare(JSON.parse(cfg.lastStation), {name: "Two", hostname: "https://radio.example/2"})
        refreshServer(1, true)
        refreshServer(1, false)          // a retry of the same station
        compare(saved.count, 1)
        refreshServer(7, true)           // no such row
        compare(saved.count, 1)
        refreshServer(2, true)
        compare(saved.count, 2)
    }
    function test_a_very_long_name_comes_back_whole() {
        const long = "Ö \\"quoted\\" \\\\ ".repeat(400)
        list([station("One", 1), station(long, 5)])
        starts()
        refreshServer(1, true)
        starts()
        compare(lastPlay, 1)
        compare(JSON.parse(cfg.lastStation).name, long)
    }
}
"""


def _main() -> str:
    return (UI / "main.qml").read_text(encoding="utf-8")


def _start(main: str) -> str:
    """The lines of the widget's start from the list's loading to the history's."""
    at = main.index("Component.onCompleted: {\n        // Load marker")
    lines = main[main.index("        reloadStationsModel();\n", at):main.index("        _loadHistory();\n", at)]
    assert 1 <= lines.count("\n") <= 6, lines
    return lines


def test_last_station(tmp_path: Path) -> None:
    runner = os.environ.get("QMLTESTRUNNER", "/usr/lib/qt6/bin/qmltestrunner")
    if not os.access(runner, os.X_OK):
        pytest.skip(f"no Qt 6 qmltestrunner at {runner}")
    (tmp_path / "ui").symlink_to(UI, target_is_directory=True)
    main, parts = _main(), []
    for name in FUNCTIONS:
        body = re.search(rf"(?ms)^( +)function {name}\(.*?^\1}}", main)
        assert body, name
        parts.append(body[0])
    suite = tmp_path / "tst_last.qml"
    suite.write_text(HARNESS.replace("@MAIN@", "\n".join(parts)).replace("@START@", _start(main))
                     .replace("Plasmoid.configuration.", "cfg."), encoding="utf-8")
    result = subprocess.run([runner, "-input", str(suite)], capture_output=True, encoding="utf-8",
                            env={**os.environ, "QT_QPA_PLATFORM": "offscreen"}, timeout=60, check=False)
    failures = [line for line in result.stdout.splitlines() if "QWARN" not in line]
    assert result.returncode == 0, "\n".join(failures)[-4000:] + result.stderr[-2000:]


def test_the_setting_exists_and_starts_empty() -> None:
    """Plasma answers undefined for a key main.xml does not name, and keeps nothing written to it."""
    xml = (UI.parent / "config/main.xml").read_text(encoding="utf-8")
    entry = re.search(r'(?s)<entry name="lastStation" type="String">.*?</entry>', xml)
    assert entry, "the last station has no place in the settings"
    assert "<default></default>" in entry[0], json.dumps(entry[0])
