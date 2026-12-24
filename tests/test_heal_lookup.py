# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""Run the station lookup with controlled replies from the directory."""

import os
import re
import subprocess
from pathlib import Path

import pytest


def test_station_lookup(tmp_path: Path) -> None:
    """Only conclusive failures may suppress another lookup on a later retry."""
    runner = os.environ.get("QMLTESTRUNNER", "/usr/lib/qt6/bin/qmltestrunner")
    if not os.access(runner, os.X_OK):
        pytest.skip(f"no Qt 6 qmltestrunner at {runner}")
    ui = Path(__file__).resolve().parents[1] / "package/contents/ui"
    (tmp_path / "ui").symlink_to(ui, target_is_directory=True)
    src = (ui / "main.qml").read_text()
    methods = []
    for name in ("_tryHealStation", "_healNameSearch", "_healAdvance", "_healKin"):
        method = re.search(rf"(?ms)^    function {name}\(.*?^    }}", src)
        assert method
        methods.append(method[0].replace("Plasmoid.configuration", "cfg"))
    qml = """
import QtQuick
import QtTest
import "ui/HealLogic.js" as HealLogic
import "ui/SearchLogic.js" as SearchLogic
import "ui/FaviconLogic.js" as FaviconLogic

TestCase {
    id: root
    name: "StationLookup"
    property var cfg: ({autoHeal:true, autoRetryKnocks:3, servers:"[]"})
    property var alarmEngine: ({stationFell:function(t){}})
    property var kinHunt: ({search:function(query, done){
        if (root.twin) done(root.twin)
        else query.ask("wide", function(rows) { done("") })
    }})
    property string twin: ""
    property string _previewUrl: ""
    property string _lookingUp: ""
    property bool _alarmStandingOrder: false
    property int _healSeq: 0
    property var _healRun: null
    property var _healTried: ({})
    property var _healDeadSince: ({})
    property var _healKnocked: ({})
    property int _healRetryAttempts: 0
    property string _currentOrigUrl: "https://radio.example/live"
    property string uuid: ""
    property var byId: null
    property var byName: null
    property int requests: 0
    property int retries: 0
    property int notices: 0
    property string reason: ""
    property string audition: ""
    property bool delayed: false
    property var pending: []
    property var playlist: null
    property string started: ""
    property bool startedUnasked: false
    property string _healOrigUrl: ""
    property string _healBackupFor: ""
    property string _healPendingUrl: ""
    property bool _healByUuid: false
    property bool _healPendingExact: false
    property string _healPendingFavicon: ""
    property string _healPendingWho: ""
    property string _currentUnwrappedUrl: ""
    property string _currentResolvedUrl: ""
    function _recoveryWanted() { return true }
    function isPlaying() { return false }
    function _orderLapsed() { return false }
    function _mayKnock(attempt) { return true }
    function _orderSubject() {
        return {name:"Lounge", hostname:_currentOrigUrl, uuid:uuid, country:"US"}
    }
    function _rbFetch(path, timeout, done) {
        requests++
        if (delayed) { pending.push(done); return }
        done(path === "wide" ? null : path.indexOf("byuuid") >= 0 ? byId : byName)
    }
    function stationFailure(run, why, say) { reason = why; if (say) notices++ }
    function _healArmRetry() { retries++ }
    function _hostOf(url) { return "test" }
    function _unwrapPlaylist(url, done) { audition = url; playlist = done }
    function startWithFade(station) { started = station.hostname; startedUnasked = station.automated === true }
    METHODS

    function reply(rows) { return {status:200, responseText:JSON.stringify(rows)} }
    function entry(url) { return {name:"Lounge", countrycode:"US", lastcheckok:1, url:url, stationuuid:"u"} }
    function init() {
        twin = ""; _currentOrigUrl = "https://radio.example/live"
        _healKnocked[_currentOrigUrl] = Date.now()
        _healTried = ({}); _healDeadSince = ({}); _healRetryAttempts = 0
        _alarmStandingOrder = false; _healRun = null
        uuid = ""; byId = null; byName = null; reason = ""; audition = ""
        requests = 0; retries = 0; notices = 0
        delayed = false; pending = []; playlist = null; started = ""; _healPendingUrl = ""
    }
    // Each new selection releases that URL's lock before its first lookup.
    function selectAndLookUp(url) {
        _currentOrigUrl = url
        delete _healTried[url]
        _healKnocked[url] = Date.now()
        _tryHealStation()
    }
    function test_late_answer_data() {
        var cases = []
        for (const stage of ["name", "id", "playlist"]) {
            cases.push({tag:stage + " A to B", stage:stage, back:false})
            cases.push({tag:stage + " A to B to A", stage:stage, back:true})
        }
        return cases
    }
    function test_late_answer(data) {
        const first = _currentOrigUrl, other = "https://radio.example/b"
        const stale = "https://radio.example/yesterday"
        const fresh = "https://radio.example/today"
        uuid = data.stage === "id" ? "u" : ""
        delayed = true
        selectAndLookUp(first)
        const old = pending.shift()
        if (data.stage === "playlist") {
            old(reply([entry(stale)]))
            compare(audition, stale)
            audition = ""
        }
        selectAndLookUp(other)
        if (data.back) selectAndLookUp(first)
        const chosen = data.back ? first : other
        const latest = pending.pop()
        const count = requests
        const locks = JSON.stringify(_healTried)
        if (data.stage === "playlist") playlist(stale)
        else old(reply([entry(stale)]))
        if (data.back) pending.shift()(reply([]))
        compare(_currentOrigUrl, chosen)
        compare(requests, count)
        compare(JSON.stringify(_healTried), locks)
        compare([notices, retries, reason, audition, started, _healPendingUrl], [0, 0, "", "", "", ""])
        verify(_healRun !== null)
        compare(_healRun.candidates.length, 0)
        latest(reply([entry(fresh)]))
        compare(audition, fresh)
        playlist(fresh)
        compare(started, fresh)
    }
    function test_outcome_data() {
        var empty = reply([])
        var portal = {status:200, responseText:"<html>"}
        return [
            {tag:"name only", id:"", first:null, second:empty, why:"missing"},
            {tag:"no connection", id:"", first:null, second:null, why:"directory"},
            {tag:"both empty", id:"u", first:empty, second:empty, why:"missing"},
            {tag:"both timed out", id:"u", first:null, second:null, why:"directory"},
            {tag:"name timeout", id:"u", first:empty, second:null, why:"directory"},
            {tag:"broken response", id:"u", first:empty, second:portal, why:"directory"},
            {tag:"id timeout", id:"u", first:null, second:empty, why:"directory"}
        ]
    }
    function test_outcome(d) {
        uuid = d.id; byId = d.first; byName = d.second
        _tryHealStation()
        var count = requests
        _healRetryAttempts = 1
        _tryHealStation()
        compare(requests - count, d.why === "directory" ? count : 0)
        compare(reason, d.why)
        compare(retries, 2)
        compare(notices, 1)
    }
    function test_another_broadcaster_in_the_same_country() {
        byName = reply([entry("https://elsewhere.example/live")])
        _tryHealStation()
        compare(audition, "")
        compare(reason, "unverified")
        _alarmStandingOrder = true
        _healTried = ({})
        _tryHealStation()
        compare(audition, "https://elsewhere.example/live")
    }
    function test_unrelated_id_in_answer() {
        uuid = "other"
        byId = reply([entry("https://elsewhere.example/live")])
        byName = reply([])
        _tryHealStation()
        compare(audition, "")
        compare(reason, "directory")
    }
    function test_wide_lookup_timeout_allows_the_next_twin_check() {
        _currentOrigUrl = "https://one1.radio.example/lounge"
        _healKnocked[_currentOrigUrl] = Date.now()
        byName = reply([])
        _tryHealStation()
        compare(requests, 2)
        compare(reason, "directory")
        _healRetryAttempts = 1
        twin = "https://one2.radio.example/lounge"
        _tryHealStation()
        compare(audition, twin)
    }
    // Nobody pressed anything for an audition, so a mute has to stand through it.
    function test_a_backup_address_starts_as_nobody_asked() {
        uuid = "u"
        byId = reply([entry("https://new.example/live")])
        started = ""; startedUnasked = false
        _tryHealStation()
        playlist(audition)
        compare(started, "https://new.example/live")
        verify(startedUnasked, "trying a backup address would lift a mute")
    }
    function test_uuid_candidate_fails_before_name_timeout() {
        uuid = "u"
        byId = reply([entry("https://new.example/live")])
        _tryHealStation()
        compare(audition, "https://new.example/live")
        _healAdvance()
        compare(reason, "directory")
        _healRetryAttempts = 1
        byId = reply([entry("https://new.example/live2")])
        _tryHealStation()
        compare(audition, "https://new.example/live2")
        compare(notices, 1)
    }
    function test_match_by_name_and_own_domain_after_id_timeout() {
        uuid = "u"
        byName = reply([entry("https://radio.example/new")])
        _tryHealStation()
        compare(audition, "https://radio.example/new")
        _healAdvance()
        compare(reason, "directory")
        _healRetryAttempts = 1
        byId = reply([entry("https://new.example/live")])
        _tryHealStation()
        compare(audition, "https://new.example/live")
        byName = reply([])
        _healAdvance()
        compare(reason, "failed")
    }
}
"""
    (tmp_path / "tst_lookup.qml").write_text(qml.replace("METHODS", "\n".join(methods)))
    result = subprocess.run(
        [runner, "-input", str(tmp_path)],
        env={**os.environ, "QT_QPA_PLATFORM": "offscreen"},
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert result.returncode == 0, result.stdout + result.stderr
