# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""The saved station list is filled in one step, however long it is."""

import os
import re
import subprocess
from pathlib import Path

import pytest

UI = Path(__file__).resolve().parents[1] / "package/contents/ui"


def test_a_reload_fills_the_list_in_one_step(tmp_path: Path) -> None:
    runner = os.environ.get("QMLTESTRUNNER", "/usr/lib/qt6/bin/qmltestrunner")
    if not os.access(runner, os.X_OK):
        pytest.skip(f"no Qt 6 qmltestrunner at {runner}")
    (tmp_path / "ui").symlink_to(UI, target_is_directory=True)
    src = (UI / "main.qml").read_text(encoding="utf-8")
    reload = re.search(r"(?ms)^    function reloadStationsModel\(.*?^    }", src)
    assert reload
    (tmp_path / "tst_reload.qml").write_text(
        """
import QtQuick
import QtTest
import "ui" as Ui
import "ui/DoorLogic.js" as DoorLogic
TestCase {
    id: root
    name: "StationReload"
    property var favoriteNames: []
    property var _stationNameByHost: ({})
    property bool _serversJsonNagged: false
    property int notices: 0
    QtObject { id: cfg; property string servers: ""; property string favorites: "[]" }
    QtObject { id: playMusic; function stop() {} }
    Ui.StationsModel { id: stationsModel }
    Ui.StationPicker { id: picker; model: stationsModel }
    SignalSpy { id: inserted; target: stationsModel; signalName: "rowsInserted" }
    SignalSpy { id: pickerRecounted; target: picker; signalName: "countChanged" }
    function notify() { notices++ }
    function i18n(s) { return s }
"""
        + reload[0].replace("Plasmoid.configuration.", "cfg.")
        + """
    function station(i) { return {name: "Station " + i, hostname: "https://radio.example/" + i, active: true} }
    function test_a_long_list() {
        const rows = []
        for (let i = 0; i < 1000; i++) rows.push(station(i))
        // The first row predates saved codecs; the next one must still have its own.
        rows[1].codec = "MP3"
        rows[1].bitrate = 128
        rows[2].active = false
        cfg.servers = JSON.stringify(rows)
        reloadStationsModel(true)
        picker.currentIndex = 500
        picker.activated(500)
        inserted.clear()
        pickerRecounted.clear()
        reloadStationsModel(true)
        compare(stationsModel.count, 999)
        compare(inserted.count, 1, "the list was filled a row at a time")
        verify(pickerRecounted.count <= 2, "the picker recounted " + pickerRecounted.count + " times")
        compare(picker.currentText, "Station 501")
        compare(stationsModel.get(0).codec, "")
        compare(stationsModel.get(1).codec, "MP3")
        compare(stationsModel.get(1).bitrate, 128)
    }
    function test_rows_read_before_a_bad_one_still_show() {
        cfg.servers = JSON.stringify([station(1), null, station(3)])
        reloadStationsModel(true)
        compare(stationsModel.count, 1)
        compare(stationsModel.get(0).name, "Station 1")
    }
    function test_a_list_with_nothing_to_show_is_empty_data() {
        return [{tag: "no stations", rows: []},
                {tag: "all hidden", rows: [{name: "Hidden", hostname: "https://radio.example/h", active: false}]}]
    }
    function test_a_list_with_nothing_to_show_is_empty(data) {
        cfg.servers = JSON.stringify([station(1)])
        reloadStationsModel(true)
        cfg.servers = JSON.stringify(data.rows)
        notices = 0
        _serversJsonNagged = false
        failOnWarning(/./)
        reloadStationsModel(true)
        compare(stationsModel.count, 0)
        compare(notices, 0)
    }
    function test_a_broken_list_shows_nothing_and_says_so_once() {
        cfg.servers = "[{"
        notices = 0
        _serversJsonNagged = false
        reloadStationsModel(true)
        reloadStationsModel(true)
        compare(stationsModel.count, 0)
        compare(notices, 1)
    }
}
""",
        encoding="utf-8",
    )
    result = subprocess.run(
        [runner, "-input", str(tmp_path / "tst_reload.qml")],
        capture_output=True,
        encoding="utf-8",
        env={**os.environ, "QT_QPA_PLATFORM": "offscreen"},
        timeout=60,
        check=False,
    )
    failures = [line for line in result.stdout.splitlines() if "QWARN" not in line]
    assert result.returncode == 0, "\n".join(failures)[-3000:] + result.stderr[-2000:]
