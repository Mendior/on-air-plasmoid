# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""A table main.qml keeps for the life of the widget loses the right key.

Before Qt 6.11.2 a key deleted from such a table and added back later is a step
towards a crash of the shell (QTBUG-147153), so a key is taken out by building
the table anew (TableLogic.without). main.qml's own functions run here: the one
entry goes and the rest stay as they were.
"""

from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

import pytest

UI = Path(__file__).resolve().parents[1] / "package/contents/ui"
FUNCTIONS = ("_bitrateCachePut", "setPodcastRate", "_btCapNewArrivals")

HARNESS = """
import QtQuick
import QtTest
import "ui/PodcastLogic.js" as PodcastLogic
import "ui/TableLogic.js" as TableLogic
TestCase {
    id: root
    name: "TableRemovals"
    property var _bitrateCache: ({})
    property var _bitrateCacheKeys: []
    property real podcastRate: 1.0
    property string _currentEpisodeFeed: ""
    QtObject { id: podcastEngine; property var _podSpeeds: ({}) }
    readonly property var _podSpeeds: podcastEngine._podSpeeds
    QtObject { id: cfg; property string podcastSpeeds: "{}" }
    function _applyPlaybackRate() {}
    function _mprisQueueWrite() {}
    property var _btSinksSeen: null
    property var _btSinksGone: ({})
    property var mediaDevices: ({audioOutputs: []})
    property var sync: ({_combineWantActive: false, _combineActive: false})
    function _btGentleVolume(mac) {}
@MAIN@
    function init() {
        _bitrateCache = ({}); _bitrateCacheKeys = []
        podcastEngine._podSpeeds = ({}); cfg.podcastSpeeds = "{}"; podcastRate = 1.0
        _btSinksSeen = null; _btSinksGone = ({})
    }
    function address(n) { return "https://s.example/" + n }

    function test_a_full_address_cache_drops_only_the_oldest() {
        for (var i = 0; i < 300; i++) _bitrateCachePut(address(i), "up " + i)
        _bitrateCachePut(address(0), "newer")       // a known address pushes nothing out
        compare(Object.keys(_bitrateCache).length, 300)
        _bitrateCachePut(address(300), "up 300")
        compare(Object.keys(_bitrateCache).length, 300)
        compare(_bitrateCache[address(0)], undefined)
        compare(_bitrateCache[address(1)], "up 1")
        compare(_bitrateCache[address(300)], "up 300")
        _bitrateCachePut(address(0), "back")        // the address that left comes again
        compare(_bitrateCache[address(0)], "back")
        compare(_bitrateCache[address(1)], undefined)
        compare(Object.keys(_bitrateCache).length, 300)
    }

    function test_a_chosen_speed_moves_its_show_to_the_newest_place() {
        var held = {}
        held[address("a")] = 1.25; held[address("b")] = 1.5; held[""] = 1.25
        podcastEngine._podSpeeds = held
        _currentEpisodeFeed = address("a")
        setPodcastRate(2.0)
        compare(Object.keys(podcastEngine._podSpeeds), [address("b"), "", address("a")])
        compare(podcastEngine._podSpeeds[address("a")], 2.0)
        compare(podcastEngine._podSpeeds[address("b")], 1.5)
        compare(podcastEngine._podSpeeds[""], 2.0)
        compare(cfg.podcastSpeeds, JSON.stringify(podcastEngine._podSpeeds))
    }

    // Past the cap the oldest shows go. The one just set must count as the
    // newest, or the chosen speed is dropped before it is ever saved.
    function test_the_speed_just_set_survives_the_cap() {
        var held = {"": 1.0}
        for (var i = 0; i < 300; i++) held[address(i)] = 1.25
        podcastEngine._podSpeeds = held
        _currentEpisodeFeed = address(0)
        setPodcastRate(2.0)
        compare(podcastEngine._podSpeeds[address(0)], 2.0)
        compare(podcastEngine._podSpeeds[address(1)], undefined)
        compare(Object.keys(podcastEngine._podSpeeds).length, 300)
        compare(JSON.parse(cfg.podcastSpeeds)[address(0)], 2.0)
    }

    function test_old_departures_are_forgotten_and_the_rest_are_kept() {
        var now = Date.now()
        _btSinksSeen = {"bluez_output.left": true}
        _btSinksGone = {"bluez_output.old": now - 61000, "bluez_output.older": now - 120000,
                        "bluez_output.young": now - 30000}
        _btCapNewArrivals()
        compare(Object.keys(_btSinksGone).sort(), ["bluez_output.left", "bluez_output.young"])
        compare(_btSinksGone["bluez_output.young"], now - 30000)
        verify(_btSinksGone["bluez_output.left"] >= now)
    }
}
"""


def test_a_table_loses_only_the_key_it_should(tmp_path: Path) -> None:
    runner = os.environ.get("QMLTESTRUNNER", "/usr/lib/qt6/bin/qmltestrunner")
    if not os.access(runner, os.X_OK):
        pytest.skip(f"no Qt 6 qmltestrunner at {runner}")
    (tmp_path / "ui").symlink_to(UI, target_is_directory=True)
    main, parts = (UI / "main.qml").read_text(encoding="utf-8"), []
    for name in FUNCTIONS:
        body = re.search(rf"(?ms)^( +)function {name}\(.*?^\1}}", main)
        assert body, name
        parts.append(body[0])
    suite = tmp_path / "tst_tables.qml"
    suite.write_text(HARNESS.replace("@MAIN@", "\n".join(parts)).replace("Plasmoid.configuration.", "cfg."),
                     encoding="utf-8")
    result = subprocess.run([runner, "-input", str(suite)], capture_output=True, encoding="utf-8",
                            env={**os.environ, "QT_QPA_PLATFORM": "offscreen"}, timeout=60, check=False)
    failures = [line for line in result.stdout.splitlines() if "QWARN" not in line]
    assert result.returncode == 0, "\n".join(failures)[-4000:] + result.stderr[-2000:]
