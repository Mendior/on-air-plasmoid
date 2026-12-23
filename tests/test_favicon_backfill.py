# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""Check where a saved station's delayed logo lands in the running widget."""

import os
import re
import subprocess
from pathlib import Path

import pytest


def test_backfilled_logo_follows_the_current_station(tmp_path: Path) -> None:
    runner = os.environ.get("QMLTESTRUNNER", "/usr/lib/qt6/bin/qmltestrunner")
    if not os.access(runner, os.X_OK):
        pytest.skip(f"no Qt 6 qmltestrunner at {runner}")
    ui = Path(__file__).resolve().parents[1] / "package/contents/ui"
    (tmp_path / "ui").symlink_to(ui, target_is_directory=True)
    src = (ui / "main.qml").read_text()
    methods = re.findall(
        r"(?ms)^    function (?:faviconSelfHeal|_faviconStore|_showStationLogo)\(.*?^    }",
        src,
    )
    cache = re.search(
        r'(?ms)^            if \(cmd\.indexOf\(": FAV_LIST;"\).*?^            }', src
    )
    assert methods and cache
    methods.append("function cacheReply(cmd, stdout) {\n" + cache[0] + "\n}")
    (tmp_path / "tst_backfill.qml").write_text(
        """
import QtQuick
import QtTest
import QtNetwork
import "ui"
import "ui/DoorLogic.js" as DoorLogic
import "ui/FaviconLogic.js" as FaviconLogic
TestCase {
    id: root
    name: "LogoArrival"
    property bool isConnected: true
    property var backfill: null
    property var _favHealTried: ({})
    property bool _reorderKeepPlaying: false
    property string _currentOrigUrl: ""
    property string currentStation: ""
    property string currentStationFavicon: ""
    property int lastPlay: -1
    property string _previewUrl: ""
    property var replies: []
    property var _favHashToUrl: ({})
    property var _favMap: ({})
    property var _favBroken: ({})
    property var _favQueue: [[], []]
    readonly property string host: "https://stream.example/kadi"
    readonly property string logo: "https://kadi.example/logo.jpg"
    readonly property string other: "https://other.example/logo.png"
    QtObject { id: cfg; property string servers: "" }
    Component { id: backfillComponent; LogoBackfill {} }
    QtObject { id: executable; function exec(cmd) {} }
    ListModel { id: stationsModel }
    QtObject {
        id: logoHunt
        function replacement(failed, fav, home, metered, done, name) { done(fav) }
    }
    function _rbFetch(path, ms, done) { replies.push({path, done}) }
    function _listWrite(rows, keep) { cfg.servers = JSON.stringify(rows); return keep }
    function syncFavicons() {}
    function _orderSubject() { return lastPlay < 0 ? null : stationsModel.get(lastPlay) }
    function row(name, uuid, icon) { return {name, uuid, hostname:host, favicon:icon || ""} }
    function start(rows) {
        cfg.servers = JSON.stringify(rows)
        stationsModel.clear()
        for (const r of rows) stationsModel.append(r)
        root._currentOrigUrl = host
        root.currentStation = rows[0].name
        root.currentStationFavicon = rows[0].favicon
        root.lastPlay = 0
    }
    function init() {
        _favHealTried = ({}); replies = []
        backfill = createTemporaryObject(backfillComponent, root,
            {app: root, cfg: cfg, hunt: logoHunt, connected: true})
        verify(backfill !== null)
    }
    function answer(uuid, fav) {
        verify(replies.length > 0, "The second channel needs a request of its own")
        const reply = replies.shift()
        reply.done({status:200, responseText:JSON.stringify([{stationuuid:uuid, favicon:fav}])})
        write()
        return reply.path
    }
    // The write waits a second for company.
    function write() {
        const gather = findChild(backfill, "logoGather")
        if (gather.running) { gather.stop(); gather.triggered() }
    }
"""
        + "\n".join(methods).replace("Plasmoid.configuration.servers", "cfg.servers")
        + """
    function test_late_logo_data() {
        return [{tag:"still listening"}, {tag:"same name on a different stream"},
                {tag:"different name on the same stream"}, {tag:"stopped"},
                {tag:"active logo already set"}, {tag:"saved logo already set"},
                {tag:"legacy missing value"}, {tag:"another active local image"}]
    }
    function test_late_logo(data) {
        const keepSaved = data.tag === "saved logo already set"
        const missing = data.tag === "legacy missing value" ? "null" : ""
        start([row("Kadi", "A", missing)])
        root.backfill._scan()
        if (keepSaved) cfg.servers = JSON.stringify([row("Kadi", "A", other)])
        if (data.tag === "same name on a different stream") root._currentOrigUrl = "https://other.example/live"
        if (data.tag === "different name on the same stream") root.currentStation = "Other"
        if (data.tag === "stopped") root.currentStation = ""
        if (data.tag === "active logo already set" || keepSaved) root.currentStationFavicon = other
        if (data.tag === "another active local image") root.currentStationFavicon = "file:///tmp/local-logo.png"
        const expected = data.tag === "still listening" || missing ? logo : root.currentStationFavicon
        answer("A", logo)
        compare(JSON.parse(cfg.servers)[0].favicon, keepSaved ? other : logo)
        compare(root.currentStationFavicon, expected, "The delayed logo must follow the station still on screen")
    }

    function test_shared_streams_get_their_own_logos() {
        start([row("Kadi", "A"), row("Other", "B")])
        root.backfill._scan()
        compare(answer("A", logo), "/json/stations/byuuid/A")
        compare(answer("B", other), "/json/stations/byuuid/B")
        compare(JSON.parse(cfg.servers).map(r => r.favicon), [logo, other])
        compare(currentStationFavicon, logo)
    }
    function test_the_row_changed_identity_during_lookup_data() {
        return [{tag:"new directory ID"}, {tag:"new channel name"}, {tag:"wrong directory answer"}]
    }
    function test_the_row_changed_identity_during_lookup(data) {
        start([row("Kadi", "A")])
        root.backfill._scan()
        const name = data.tag === "new channel name" ? "Other" : "Kadi"
        const uuid = data.tag === "new directory ID" ? "B" : "A"
        cfg.servers = JSON.stringify([row(name, uuid)])
        answer(data.tag === "wrong directory answer" ? "B" : "A", logo)
        compare(JSON.parse(cfg.servers)[0].favicon, "")
        compare(currentStationFavicon, "")
    }
    function test_repair_belongs_to_the_row_reporting_the_error() {
        start([row("Kadi", "A", logo), row("Other", "B", logo)])
        root.faviconSelfHeal(host, 1, "Other", logo)
        compare(answer("b", other), "/json/stations/byuuid/B")
        compare(JSON.parse(cfg.servers).map(r => r.favicon), [logo, other])
        compare(currentStationFavicon, logo)
    }
    function test_shared_name_and_stream_do_not_change_the_other_channels_player() {
        start([row("Radio", "A"), row("Radio", "B")])
        lastPlay = 1
        root.backfill._scan()
        answer("A", logo)
        answer("B", "")
        compare(JSON.parse(cfg.servers)[0].favicon, logo)
        compare(currentStationFavicon, "")
    }
    function test_station_added_while_lookup_busy_gets_its_turn() {
        start([row("Kadi", "A")])
        root.backfill._scan()
        cfg.servers = JSON.stringify([row("Kadi", "A"), row("Other", "B")])
        root.backfill._scan()
        answer("A", "")
        tryVerify(() => replies.length > 0, 1000)
        compare(answer("B", other), "/json/stations/byuuid/B")
        compare(JSON.parse(cfg.servers)[1].favicon, other)
    }
    function test_cached_channel_logo_data() {
        return [{tag:"playing this station"}, {tag:"playing another station"}, {tag:"custom artwork"}]
    }
    function test_cached_channel_logo(data) {
        const old = "https://elmar.pleier.ee/favicons/elmar/apple-touch-icon.png"
        const stream = "https://le11.euddn.net/" + "a".repeat(352) + "/elmarikuld.aac"
        const channel = {name:"Elmari Kuld", hostname:stream, uuid:"A", favicon:old}
        const peer = {name:"Other channel", hostname:stream, uuid:"B", favicon:old}
        start([channel, peer])
        _currentOrigUrl = stream
        if (data.tag === "playing another station") { lastPlay = 1; currentStation = peer.name }
        if (data.tag === "custom artwork") currentStationFavicon = other
        const before = currentStationFavicon
        const fresh = FaviconLogic.stationLogo(channel.name, stream, old)
        verify(fresh !== old)
        _favHashToUrl = ({cached: fresh})
        cacheReply(": FAV_LIST;", "DIR /cache\\nOK cached")
        compare(JSON.parse(cfg.servers).map(r => r.favicon), [fresh, old])
        compare(currentStationFavicon, data.tag === "playing this station" ? fresh : before)
    }
}
"""
    )
    result = subprocess.run(
        [runner, "-input", str(tmp_path)],
        capture_output=True,
        text=True,
        env={**os.environ, "QT_QPA_PLATFORM": "offscreen"},
        timeout=20,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
