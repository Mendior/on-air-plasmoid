# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""Drive the applet's recovery, quality and configuration handlers with Qt."""

import os
import re
import subprocess
from pathlib import Path

import pytest


def test_playback_routes(tmp_path: Path) -> None:
    runner = os.environ.get("QMLTESTRUNNER", "/usr/lib/qt6/bin/qmltestrunner")
    if not os.access(runner, os.X_OK):
        pytest.skip(f"no Qt 6 qmltestrunner at {runner}")
    ui = Path(__file__).resolve().parents[1] / "package/contents/ui"
    (tmp_path / "ui").symlink_to(ui, target_is_directory=True)
    main = (ui / "main.qml").read_text()
    methods = []
    for name in ("_autoSelectBitrate", "_bitrateCachePut", "_baseDomain", "_hostOf",
                 "_replayOrder", "_tryHealStation", "_icyStreamTarget", "onTimeshiftEnabledChanged",
                 "timeshiftPause", "timeshiftResume", "tsStationFull", "_healArmRetry", "_orderSpent",
                 "_mayKnock", "_previewRescueAudition", "refreshServer", "previewStation", "playLast",
                 "_replayAudition", "_isAuditionedStation", "addStationToList", "removeStation",
                 "_stationEntry", "_previewNameRescue", "_previewRetryByIdentity",
                 "reloadStationsModel", "_rbResolveUuid",
                 "voteCurrentStation", "_maybeSendClick", "_routeChange", "isOn", "_markLastStation",
                 "_streamDied", "_retrySavedDoor", "_retryLowerBitrate", "_orderLapsed"):
        method = re.search(rf"(?ms)^( +)function {name}\(.*?^\1}}", main)
        assert method, name
        methods.append(method[0].replace("Plasmoid.configuration.", "cfg.")
                       .replace("function _orderLapsed(", "function overdue("))
    source_change = re.search(r"(?ms)^( +)onSourceChanged: \{.*?^\1}", main)
    assert source_change
    looking = re.search(r"(?m)^    property int _resolveCallSeq: 0\n    property string _lookingUp: .*\n"
                        r"    on_ResolveCallSeqChanged: .*\n    readonly property bool _pickPending: .*$", main)
    assert looking
    methods.append(looking[0])
    # What the ladder and the network's return do when their time comes.
    for timer, road in (("healRetryTimer", "ladderKnocks"), ("netResumeTimer", "networkReturns")):
        due = re.search(rf"(?ms)^    Timer \{{\n +id: {timer}\n.*?^( +)onTriggered: (\{{.*?^\1\}})", main)
        assert due, timer
        methods.append(f"function {road}() " + due[2])
    tap = re.search(r"(?m)^    readonly property bool tsOnPausableTap: .*", main)
    assert tap
    methods.append(tap[0])
    lift = re.search(r"(?m)^ +function _liftOwnMute\(.*\}$", main)
    assert lift
    methods.append(lift[0])
    fading = re.search(r"(?m)^    readonly property bool fadeStopInProgress: .*", main)
    assert fading
    methods.append(fading[0])
    glyph = re.search(r"(?ms)id: hoverGlyph$.*?^( +)source: (\{.*?^\1\})", (ui / "MediaListItem.qml").read_text())
    assert glyph
    methods.append("function rowGlyph(listItem) " + glyph[2])
    vote = re.search(r"(?ms)^    readonly property string _voteKey: .*?^    }", main)
    assert vote
    methods.append(vote[0])
    face = (ui / "FullRepresentation.qml").read_text()
    star = face.split('readonly property bool previewing: root._previewUrl !== ""', 1)[1]
    enabled = re.search(r"(?m)^ +enabledState: (.*)$", star)
    click = re.search(r"(?ms)^( +)onClicked: (\{.*?^\1})", star)
    assert click and enabled
    methods.append("readonly property bool starEnabled: " + enabled[1].replace("fullRepresentation._localPlayback", "false"))
    methods.append("function starPlaying() " + click[2])
    start = re.search(r"(?ms)^    function _playStation\(.*?^    }", main)
    assert start
    methods.append(start[0].replace("function _playStation(", "function openAudition(").replace("Plasmoid.configuration.", "cfg."))
    preview_events = re.search(
        r"(?ms)^    Connections \{\n        target: root\n        function onCurrentStationChanged\(\).*?^    }",
        face,
    )
    mark = re.search(r"(?ms)^    function _webSetAlive\(.*?^    }", face)
    assert preview_events and mark
    methods.extend(re.findall(r"(?m)^    signal previewFailed\(string url\)$", main))
    methods.append(preview_events[0])
    suite = tmp_path / "tst_routes.qml"
    suite.write_text("""
import QtQuick
import QtTest
import QtMultimedia
import "ui"
import "ui/RetryLogic.js" as RetryLogic
import "ui/StreamLogic.js" as StreamLogic
import "ui/SearchLogic.js" as SearchLogic
import "ui/DoorLogic.js" as DoorLogic
import "ui/FaviconLogic.js" as FaviconLogic
import "ui/HealLogic.js" as HealLogic
import "ui/TableLogic.js" as TableLogic
import "ui/TransportLogic.js" as TransportLogic
import "ui/TitlePollLogic.js" as TitlePollLogic

TestCase {
    id: root
    name: "PlaybackRoutes"
    property var cfg: ({autoBitrate: true, timeshiftEnabled: true, autoRetryKnocks: 10})
    QtObject {
        id: stationCare
        property bool dismissed: false
        function dismiss() { dismissed = true }
    }
    property var _bitrateCache: ({})
    property var _bitrateCacheKeys: []
    property string response: ""
    property int requests: 0
    property var sent: []
    property var pendingVote: null
    function _rbFetch(path, ms, done, once) {
        requests++
        if (once) {
            sent.push(path)
            if (path.indexOf("/json/vote/") === 0) pendingVote = done
        } else done({status: 200, responseText: response})
    }
    function pick() {
        var url = ""
        _autoSelectBitrate({name:"Jazz", hostname:"https://radio.example/low.mp3"}, function(s) { url = s })
        return url
    }
    function test_bad_directory_data_is_retried_data() {
        return [{tag:"maintenance", body:"<html>Maintenance</html>"}, {tag:"null", body:"null"},
                {tag:"error object", body:'{"status":"unavailable"}'},
                {tag:"malformed rows", body:'[{"message":"unavailable"}]'}]
    }
    function test_bad_directory_data_is_retried(data) {
        requests=0; _bitrateCache=({}); _bitrateCacheKeys=[]
        response = data.body
        compare(pick(), "https://radio.example/low.mp3")
        response = JSON.stringify([{name:"Jazz",url:"https://radio.example/low.mp3",bitrate:128},
                                   {name:"Jazz",url:"https://radio.example/high.mp3",bitrate:320}])
        compare(pick(), "https://radio.example/high.mp3")
        compare(pick(), "https://radio.example/high.mp3")
        compare(requests, 2)
    }
    property double _orderQuietSince: 0
    property double _orderHeardAt: 0
    property bool _alarmStandingOrder: false
    property string _currentOrigUrl: "https://radio.example/live.mp3"
    property string _currentResolvedUrl: "https://radio.example/live.mp3"
    property string currentStation: "Night programme"
    property int lastPlay: 1
    property int refreshed: -1
    property bool _wantsPlaying: true
    property bool _ownMuted: false
    property var healSubject: null
    ListModel { id: stationsModel }
    Timer { id: healRetryTimer }
    QtObject { id: logoBook; function forgive(url) {} }
    property var _orphanOrder: null
    property int _healRetryAttempts: 0
    property double _healRungAt: 0
    function _orderSubject() { return healSubject }
    function _recoveryWanted() { return _wantsPlaying }
    property bool lapsed: false
    function _orderLapsed() { return lapsed || overdue() }
    property var _healTried: ({})
    property string _previewCodec: ""
    property string _previewUuid: ""
    property var _lastAudition: null
    property string currentStationFavicon: ""
    property string _currentUnwrappedUrl: ""
    property string _previewSaveUrl: ""
    property int _previewBitrate: 0
    property string _previewRawUrl: ""
    property bool _previewIdRetried: false
    property int _previewAskedSeq: -1
    property bool _previewRescueSpent: false
    property var _pausedFile: null
    readonly property bool previewing: _previewUrl !== ""
    property int listWrites: 0
    property bool keptSound: false
    property var favoriteNames: []
    property var _stationNameByHost: ({})
    property var _uuidResolved: ({})
    property var _uuidFailed: ({})
    property var _clickSent: ({})
    property var _voteLockMap: ({})
    property string _voteStatus: ""
    Timer { id: voteResetTimer }
    function _listWrite(rows, keep) {
        cfg.servers = JSON.stringify(rows); listWrites++
        keptSound = keep === true
        reloadStationsModel(true)
        return keptSound
    }
    function isFavorite(name) { return false }
    function toggleFavorite(name) {}
    function test_starring_a_preview_keeps_its_own_country_data() {
        return [{tag:"playing", replay:false}, {tag:"play after stop", replay:true}]
    }
    function test_starring_a_preview_keeps_its_own_country(data) {
        const url = "https://radio.example/hitmix"
        playing = false
        cfg.servers = "[]"
        try {
            previewStation("HitMix", url, "", "hitmix-id", "", "AAC", 128, "Finland")
            if (data.replay) { _previewUrl = ""; playLast() }
            starPlaying()
            compare(JSON.parse(cfg.servers)[0].country, "Finland")
            previewStation("Other", url + "/other", "", "", "", "AAC", 96)
            starPlaying()
            compare(JSON.parse(cfg.servers)[1].country, "")
        } finally {
            wait(0)
            _previewUrl = ""; _lastAudition = null; playing = true; _wantsPlaying = true
        }
    }
    function test_shared_mount_uses_the_playing_stations_own_record() {
        const url = "https://radio.example/live"
        const previous = currentStation
        cfg.servers = JSON.stringify([{name:"Tokyo", hostname:url, uuid:"id-JP", active:false},
                                      {name:"Lima", hostname:url, uuid:"id-PE", active:true},
                                      {name:"Bogota", hostname:url, uuid:"id-CO", active:true}])
        _currentOrigUrl = url; _previewUrl = ""; lastPlay = 1; currentStation = "Bogota"
        try {
            compare(_stationEntry().uuid, "id-CO")
        } finally { currentStation = previous }
    }
    function test_a_preview_does_not_recover_with_a_namesake_data() {
        return [{tag:"different country", cc:"ES"}, {tag:"same country", cc:"FI"}]
    }
    function test_a_preview_does_not_recover_with_a_namesake(data) {
        const url = "https://radio.example/unavailable"
        const previous = currentStation
        const other = "https://other.example/live"
        stationCare.dismissed = false
        previewStation("Morning", url, "", "id-FI", "", "AAC", 128, "Finland")
        response = JSON.stringify([{name:"Morning", url:other, countrycode:data.cc, lastcheckok:1}])
        try {
            verify(stationCare.dismissed)
            _previewNameRescue(url, "Morning", "", _previewSeq)
            compare(_previewSaveUrl, url)
            verify(isError)
        } finally {
            _previewUrl = ""; _lastAudition = null; _wantsPlaying = true
            currentStation = previous; isError = false; _friendlyError = ""
        }
    }
    function test_preview_identity_data() {
        return [
            {tag:"different station", id:"id-ES", url:"https://other.example/new", plays:false},
            {tag:"missing id", id:"", url:"https://other.example/new", plays:false},
            {tag:"same station moved", id:"ID-FI", url:"https://other.example/new", plays:true},
            {tag:"private destination", id:"id-FI", url:"http://localhost/live", plays:false}
        ]
    }
    function test_preview_identity(data) {
        const url = "https://radio.example/unavailable"
        const previous = currentStation
        previewStation("Morning", url, "", "id-FI", "", "AAC", 128, "Finland")
        response = JSON.stringify([{stationuuid:data.id, url_resolved:data.url}])
        try {
            startedUnasked = null
            _previewRetryByIdentity()
            compare(_previewSaveUrl, data.plays ? data.url : url)
            compare(isError, !data.plays)
            compare(startedUnasked, data.plays ? true : null, "a retry would lift a mute")
        } finally {
            _previewUrl = ""; _lastAudition = null; _wantsPlaying = true
            currentStation = previous; isError = false; _friendlyError = ""
        }
    }
    function test_list_edit_keeps_the_selected_row_data() {
        return [{tag:"add", index:2}, {tag:"remove", index:1}, {tag:"reactivate", index:3}]
    }
    function test_list_edit_keeps_the_selected_row(data) {
        const url = "https://radio.example/same"
        const other = url + "/c"
        cfg.servers = JSON.stringify([{name:"Hidden", active:false, hostname:url + "/hidden"},
                                      {name:"C", active:true, hostname:other},
                                      {name:"A", active:true, hostname:url},
                                      {name:"B", active:true, hostname:url}])
        const previous = currentStation
        const source = playMusic.source
        currentStation = "B"; lastPlay = 2; _wantsPlaying = true; playing = true
        _currentOrigUrl = url; _currentResolvedUrl = url; _previewUrl = ""; playMusic.source = url
        const starts = stationStarts
        try {
            if (data.tag === "remove") removeStation(0, "C", other)
            else if (data.tag === "add") addStationToList("New", url + "/new")
            else addStationToList("Hidden", url + "/hidden")
            wait(10)
            compare(lastPlay, data.index)
            compare(stationsModel.get(lastPlay).name, "B")
            verify(keptSound)
            compare(stationStarts, starts)
        } finally {
            currentStation = previous; playMusic.source = source; stationsModel.clear()
        }
    }
    function test_only_unique_addresses_carry_a_favorite_across_a_rename() {
        const url = "https://radio.example/shared"
        const a = {name:"A", hostname:url, active:true}
        const b = {name:"B", hostname:url, active:true}
        try {
            _stationNameByHost = ({}); favoriteNames = ["B"]
            cfg.servers = JSON.stringify([a, b]); reloadStationsModel(true)
            cfg.servers = JSON.stringify([a]); reloadStationsModel(true)
            compare(favoriteNames, [])
            favoriteNames = ["A"]
            cfg.servers = JSON.stringify([b]); reloadStationsModel(true)
            compare(favoriteNames, ["B"])
        } finally { favoriteNames = []; _stationNameByHost = ({}) }
    }
    function test_directory_lookups_keep_separate_answers_data() {
        return [{tag:"shared address"}, {tag:"no first match"}, {tag:"case-sensitive mount"}]
    }
    function test_directory_lookups_keep_separate_answers(data) {
        const url = "https://radio.example/Live"
        cfg.servers = JSON.stringify([{name:"Tokyo", hostname:url, active:true},
                                      {name:"Bogota", hostname:url, active:true}])
        const previous = currentStation
        _currentOrigUrl = url; _previewUrl = ""; _uuidFailed = ({}); _uuidResolved = ({})
        const ids = []
        try {
            for (const name of ["Tokyo","Bogota"]) {
                currentStation = name; lastPlay = name === "Tokyo" ? 0 : 1
                const hits = [{name:name, url:url, stationuuid:"id-" + name}]
                if (data.tag === "case-sensitive mount") hits.unshift({name:name, url:url.toLowerCase(), stationuuid:"wrong"})
                response = name === "Tokyo" && data.tag === "no first match" ? "[]" : JSON.stringify(hits)
                _rbResolveUuid(id => ids.push(id))
            }
            compare(ids, data.tag === "no first match" ? ["id-Bogota"] : ["id-Tokyo", "id-Bogota"])
        } finally { currentStation = previous }
    }
    function test_a_late_vote_does_not_mark_another_station_on_the_same_mount() {
        const url = "https://radio.example/shared"
        const previous = currentStation
        cfg.servers = JSON.stringify([{name:"Tokyo", hostname:url, active:true, uuid:"id-JP"},
                                      {name:"Bogota", hostname:url, active:true, uuid:"id-CO"}])
        _currentOrigUrl = url; _previewUrl = ""; _voteStatus = ""; sent = []; cfg.reportClicks = true
        try {
            currentStation = "Tokyo"; lastPlay = 0
            _maybeSendClick(); voteCurrentStation()
            const first = pendingVote
            currentStation = "Bogota"; lastPlay = 1
            _maybeSendClick()
            first({responseText:'{"ok":true}'})
            compare(_voteStatus, "")
            voteCurrentStation()
            pendingVote({responseText:'{"ok":true}'})
            compare(_voteStatus, "voted")
            compare(sent, ["/json/url/id-JP", "/json/vote/id-JP", "/json/url/id-CO", "/json/vote/id-CO"])
        } finally {
            currentStation = previous; _voteStatus = ""; cfg.reportClicks = false; voteResetTimer.stop()
        }
    }
    function test_preview_vote_follows_the_record_when_the_url_stays_the_same() {
        _previewUrl = "https://radio.example/vote"; _previewUuid = "first"; sent = []
        try {
            voteCurrentStation()
            compare(_voteStatus, "busy")
            _previewUuid = "second"
            pendingVote({responseText:'{"ok":true}'})
            compare(_voteStatus, "")
            _previewUuid = "first"
            compare(_voteStatus, "voted")
            voteCurrentStation()
            compare(sent, ["/json/vote/first"])
        } finally {
            _previewUuid = ""; _previewUrl = ""; _voteStatus = ""; voteResetTimer.stop()
        }
    }
    function test_starring_a_distinct_station_on_the_same_mount_data() {
        return [{tag:"local", cast:false}, {tag:"cast", cast:true}]
    }
    function test_starring_a_distinct_station_on_the_same_mount(data) {
        const url = "https://radio.example/shared"
        const saved = {name:"Tokyo", hostname:url, uuid:"id-JP", active:true, country:"Japan"}
        cfg.servers = JSON.stringify([saved])
        reloadStationsModel(true)
        _casting = data.cast; playing = !data.cast; refreshed = -1
        try {
            previewStation("Bogota", url, "", "id-CO", "", "AAC", 128, "Colombia")
            addStationToList("Bogota", url, "", false, "id-CO", "AAC", 128, "Colombia")
            wait(10)
            const rows = JSON.parse(cfg.servers)
            compare(rows.length, 2)
            compare(rows[0], saved)
            compare(rows[1].uuid, "id-CO")
            compare(refreshed, 1, "The handoff must pick the newly saved row")
        } finally {
            _casting = false; playing = true
            stationsModel.clear(); _previewUrl = ""; _lastAudition = null; _wantsPlaying = true
        }
    }
    function test_starring_a_known_station_only_fills_a_missing_country_data() {
        return [
            {tag:"same UUID at new address", id:"hitmix-id", path:"/old", active:true, country:"", want:"Finland", keep:true},
            {tag:"imported UUID in capitals", id:"960CF833-0601-11E8-AE97-52543BE04C81", pick:"960cf833-0601-11e8-ae97-52543be04c81",
             path:"/old", active:true, country:"", want:"Finland", keep:true},
            {tag:"different opaque IDs", id:"HITMIX-ID", path:"/live", active:true, country:"", want:""},
            {tag:"same stream", id:"", path:"/live", active:true, country:"", want:"Finland", keep:true},
            {tag:"same stream with upper-case host and default port", id:"", host:"https://RADIO.example:443", path:"/live", active:true, country:"", want:"Finland", keep:true},
            {tag:"reactivation", id:"hitmix-id", path:"/live", active:false, country:"", want:"Finland", keep:false},
            {tag:"country already set", id:"hitmix-id", path:"/live", active:true, country:"Estonia", want:"Estonia"},
            {tag:"different UUID on stream", id:"other-id", path:"/live", active:true, country:"", want:""},
            {tag:"several rows share the stream", id:"", path:"/live", active:true, country:"", want:"", twin:true},
            {tag:"shared stream with upper-case host", id:"", path:"/live", active:true, country:"", want:"", twin:"https://RADIO.example/live"},
            {tag:"case-sensitive mounts", id:"", path:"/live", active:true, country:"", want:"Finland", keep:true, twin:"https://radio.example/Live"},
            {tag:"case-sensitive query", id:"", path:"/live?channel=FI", play:"/live?channel=FI", active:true,
             country:"", want:"Finland", keep:true, twin:"https://radio.example/live?channel=fi"},
            {tag:"address belongs to former station", id:"", path:"/moved", prev:"/live", active:true, country:"", want:""},
            {tag:"same name only", id:"", path:"/other", active:true, country:"", want:"", extra:true}
        ]
    }
    function test_starring_a_known_station_only_fills_a_missing_country(data) {
        const base = "https://radio.example"
        const rows = [{name:"HitMix", hostname:(data.host || base) + data.path, uuid:data.id, active:data.active,
                       country:data.country, prev:data.prev ? base + data.prev : ""}]
        if (data.twin) rows.push({name:"Other", hostname:data.twin === true ? base + data.path : data.twin,
                                  uuid:"another-id", country:""})
        cfg.servers = JSON.stringify(rows)
        listWrites = 0; playing = false; _previewUrl = ""
        addStationToList("HitMix", base + (data.play || "/live"), "", true, data.pick || "hitmix-id", "AAC", 128, "Finland")
        const saved = JSON.parse(cfg.servers)
        compare(saved[0].country, data.want)
        compare(saved[0].active, true)
        compare(saved.length, rows.length + (data.extra ? 1 : 0))
        if (data.keep !== undefined) { compare(listWrites, 1); compare(keptSound, data.keep) }
        else if (!data.extra) compare(listWrites, 0)
        wait(0)
        playing = true
    }
    function _orderDated() { _orderQuietSince = 0; _orderHeardAt = Date.now() }
    property int stationStarts: 0
    property int _playingStationBitrate: 0
    property string metadata: ""
    property var streamKind: ({holdDirectAudio:false})
    property bool holdPlaylist: false
    property var playlistReply: null
    function _podHandoff() {}
    function _unwrapPlaylist(url, done) { if (holdPlaylist) playlistReply = done; else done(url) }
    property var startedUnasked: null
    property string startedAddress: ""
    function startWithFade(station) {
        currentStation = station.name; currentStationFavicon = station.favicon
        startedUnasked = station.automated === true; startedAddress = String(station.hostname)
    }
    // A saved station goes down _playStation's own road where a case asks for it.
    property bool wholeRoad: false
    function _playStation(station, noUpgrade, automated) {
        refreshed = lastPlay; stationStarts++
        if (wholeRoad || previewing && station.hostname === _previewUrl) openAudition(station, noUpgrade, automated)
    }
    property var kinHunt: ({playingDoor:"", firstDoor:function(){ return "" }})
    property var standWatch: ({erred:false})
    property string _healPendingUrl: ""
    property var _healDeadSince: ({})
    property var _healKnocked: ({})
    function test_a_station_that_fell_silent_is_opened_again_data() {
        return [{tag:"while it played", status:MediaPlayer.BufferingMedia, lookups:false},
                {tag:"while it opened", status:MediaPlayer.LoadingMedia, lookups:false},
                {tag:"with address lookups on", status:MediaPlayer.BufferingMedia, lookups:true}]
    }
    function test_a_station_that_fell_silent_is_opened_again(data) {
        const url = "https://radio.example/live.mp3"
        const player = playMusic, timer = healTimer, name = currentStation
        stationsModel.clear(); lastPlay = 1; currentStation = "Night programme"
        stationsModel.append({name:"Daytime", hostname:url + "?day", favicon:""})
        stationsModel.append({name:currentStation, hostname:url, favicon:""})
        healSubject = stationsModel.get(1); _healRetryAttempts = 0; _orderQuietSince = 0; _orderHeardAt = Date.now()
        _currentOrigUrl = _currentUnwrappedUrl = _currentResolvedUrl = url
        cfg.autoRetry = true; cfg.autoHeal = data.lookups
        playing = true; _wantsPlaying = true; wholeRoad = true; startedAddress = ""; startedUnasked = null
        healTimer = {due:false, restart:function(){ this.due = true }, stop:function(){ this.due = false }}
        playMusic = {source:url, mediaStatus:data.status, stopped:false,
                     stop:function(){ this.stopped = true; root.playing = false }}
        try {
            _streamDied()
            compare([playMusic.stopped, String(playMusic.source)], [true, ""], "the dead connection is still held")
            verify(healTimer.due)
            _tryHealStation()                                // the heal timer's turn
            if (!data.lookups) {
                verify(healRetryTimer.running, "nobody is going to knock again")
                healRetryTimer.stop(); _replayOrder()        // and the ladder's
            }
            compare(startedAddress, url)
            compare(startedUnasked, true)
        } finally {
            healRetryTimer.stop(); stationsModel.clear()
            playMusic = player; healTimer = timer; currentStation = name; healSubject = null
            cfg.autoHeal = false; wholeRoad = false; playing = true; isError = false; _healRetryAttempts = 0
        }
    }
    // The station fell silent and the listener did not wait for it: another one, or the same one again,
    // is still opening when the first connection is found dead. Nobody asks for that one any more.
    function test_the_station_before_does_not_come_back_over_the_one_being_opened_data() {
        return [{tag:"another station", row:1}, {tag:"the same station again", row:0}]
    }
    function test_the_station_before_does_not_come_back_over_the_one_being_opened(data) {
        const player = playMusic, timer = healTimer, name = currentStation
        stationsModel.clear(); lastPlay = 0; currentStation = "Fell silent"
        stationsModel.append({name:currentStation, hostname:"https://radio.example/a.pls", favicon:""})
        stationsModel.append({name:"Picked", hostname:"https://radio.example/b.pls", favicon:""})
        const picked = stationsModel.get(data.row).name, home = stationsModel.get(data.row).hostname
        _currentOrigUrl = "https://radio.example/a.pls"
        _currentUnwrappedUrl = _currentResolvedUrl = "https://radio.example/a.mp3"
        _healRetryAttempts = 0; _orderQuietSince = 0; _orderHeardAt = Date.now()
        cfg.autoRetry = true; cfg.autoHeal = false
        playing = false; _wantsPlaying = true; wholeRoad = true; holdPlaylist = true
        startedAddress = ""
        healTimer = {due:false, restart:function(){ this.due = true }, stop:function(){ this.due = false }}
        playMusic = {source:"https://radio.example/a.mp3", mediaStatus:MediaPlayer.LoadedMedia, stop:function(){}}
        try {
            refreshServer(data.row, true)
            healSubject = stationsModel.get(data.row)
            compare(_lookingUp, home)
            _streamDied()
            verify(healTimer.due)
            const starts = stationStarts
            _tryHealStation()                                // the heal timer's turn
            compare([lastPlay, stationStarts], [data.row, starts], "the silent station was put back over the listener's pick")
            verify(!healRetryTimer.running, "a knock is counted for a station that is being opened")
            playlistReply("https://radio.example/new.mp3")
            compare([currentStation, startedAddress], [picked, "https://radio.example/new.mp3"])
        } finally {
            healRetryTimer.stop(); stationsModel.clear(); holdPlaylist = false; playlistReply = null
            playMusic = player; healTimer = timer; currentStation = name; healSubject = null; _resolveCallSeq++
            wholeRoad = false; playing = true; isError = false; _healRetryAttempts = 0
        }
    }
    // The pick's playlist is still being asked for, and until it answers the order is about the station before.
    function test_nothing_automatic_runs_over_the_pick_being_opened_data() {
        return [{tag:"the network's return"}, {tag:"the ladder's knock"}, {tag:"the station before is full"}]
    }
    function test_nothing_automatic_runs_over_the_pick_being_opened(data) {
        const player = playMusic, name = currentStation
        stationsModel.clear(); lastPlay = 0; currentStation = "Before"
        stationsModel.append({name:currentStation, hostname:"https://radio.example/a.pls", favicon:""})
        stationsModel.append({name:"Picked", hostname:"https://radio.example/b.pls", favicon:""})
        _currentOrigUrl = "https://radio.example/a.pls"
        _healRetryAttempts = 0; _orderQuietSince = 0; _orderHeardAt = Date.now(); cfg.autoRetry = true; cfg.autoHeal = false
        playing = false; _wantsPlaying = true; wholeRoad = true; holdPlaylist = true; startedAddress = ""
        isError = false; _friendlyError = ""
        playMusic = {source:"", mediaStatus:MediaPlayer.NoMedia, stop:function(){}}
        try {
            refreshServer(1, true)
            healSubject = stationsModel.get(1)
            compare([_lookingUp, _currentOrigUrl], ["https://radio.example/b.pls", "https://radio.example/a.pls"])
            const starts = stationStarts
            if (data.tag === "the network's return") networkReturns()
            else if (data.tag === "the ladder's knock") ladderKnocks()
            else {
                playMusic.source = "http://127.0.0.1:5555/"   // its tap came up after the pick was made
                tsStationFull()
                compare(playMusic.source, "", "the dead tap of the full station is left to fail under the pick")
            }
            compare([lastPlay, stationStarts], [1, starts], "the station before was put over the listener's pick")
            compare([isError, _friendlyError], [false, ""], "the pick wears the word about the station before")
            verify(!healRetryTimer.running, "the station before knocks again three seconds from now")
            playlistReply("https://radio.example/b.mp3")
            compare([currentStation, startedAddress], ["Picked", "https://radio.example/b.mp3"])
        } finally {
            healRetryTimer.stop(); stationsModel.clear(); holdPlaylist = false; playlistReply = null
            playMusic = player; currentStation = name; healSubject = null; _resolveCallSeq++
            wholeRoad = false; playing = true; isError = false; _friendlyError = ""; _healRetryAttempts = 0
        }
    }
    // The ladder asks for the station's own playlist while the network is down. That question hangs, and the
    // network's return must not wait for it: what it falls back on is the list itself.
    function test_the_networks_return_asks_again_for_the_same_station() {
        const player = playMusic, name = currentStation
        stationsModel.clear(); lastPlay = 0; currentStation = "Listed"
        stationsModel.append({name:currentStation, hostname:"https://radio.example/a.pls", favicon:""})
        _currentOrigUrl = "https://radio.example/a.pls"
        _healRetryAttempts = 1; _orderQuietSince = 0; _orderHeardAt = Date.now(); cfg.autoRetry = true; cfg.autoHeal = false
        playing = false; _wantsPlaying = true; wholeRoad = true; holdPlaylist = true; startedAddress = ""
        playMusic = {source:"", mediaStatus:MediaPlayer.NoMedia, stop:function(){}}
        try {
            healSubject = stationsModel.get(0)
            ladderKnocks()
            const hanging = playlistReply
            compare(_lookingUp, _currentOrigUrl)
            networkReturns()
            verify(playlistReply !== hanging, "the network is back and the station waits for a question that hangs")
            hanging("https://radio.example/a.pls")
            compare(startedAddress, "", "the hanging question's answer was still believed")
            playlistReply("https://radio.example/a.mp3")
            compare(startedAddress, "https://radio.example/a.mp3")
        } finally {
            healRetryTimer.stop(); stationsModel.clear(); holdPlaylist = false; playlistReply = null
            playMusic = player; currentStation = name; healSubject = null; _resolveCallSeq++
            wholeRoad = false; playing = true; _healRetryAttempts = 0
        }
    }
    // The row takes over from the search result that plays. The listen began a quarter of an hour ago
    // and nothing has dated it since, for an audition is nobody's order; the star is one, given now.
    function test_a_star_after_a_long_listen_keeps_the_station_on_data() {
        return [{tag:"on this computer", cast:false}, {tag:"on a device", cast:true}]
    }
    function test_a_star_after_a_long_listen_keeps_the_station_on(data) {
        const url = "https://radio.example/found", name = currentStation, knocks = cfg.autoRetryKnocks
        cfg.servers = "[]"; cfg.autoRetryKnocks = 3
        playing = !data.cast; _casting = data.cast
        previewStation("Found", url, "", "found-id", "", "AAC", 128, "Finland")
        _orderQuietSince = 0; _orderHeardAt = Date.now() - 15 * 60000
        wholeRoad = true; startedAddress = ""; outcome = ""
        try {
            addStationToList("Found", url, "", true, "found-id", "AAC", 128, "Finland")
            wait(10)
            compare(startedAddress, url, "the star put the station off")
            compare(outcome, "")
            verify(_wantsPlaying)
        } finally {
            wholeRoad = false; _casting = false; playing = true; cfg.autoRetryKnocks = knocks; currentStation = name
            stationsModel.clear(); _previewUrl = ""; _lastAudition = null; _wantsPlaying = true; outcome = ""
        }
    }
    function test_a_star_over_silence_starts_nothing_data() {
        return [{tag:"stopped", stopped:true, parked:false}, {tag:"parked", stopped:false, parked:true},
                {tag:"gone quiet overnight", stopped:false, parked:false}]
    }
    function test_a_star_over_silence_starts_nothing(data) {
        const url = "https://radio.example/found", name = currentStation
        const heard = Date.now() - 9 * 3600000
        cfg.servers = "[]"; playing = true
        previewStation("Found", url, "", "found-id", "", "AAC", 128, "Finland")
        playing = false; _tsPaused = data.parked; _orderQuietSince = 0; _orderHeardAt = heard
        if (data.stopped) stopWithFade()
        wholeRoad = true; startedAddress = ""
        try {
            addStationToList("Found", url, "", true, "found-id", "AAC", 128, "Finland")
            wait(10)
            compare(JSON.parse(cfg.servers).length, 1)
            compare(startedAddress, "", "the star started a station nobody was hearing")
            verify(!_wantsPlaying)
            compare(_orderHeardAt, heard)
        } finally {
            wholeRoad = false; playing = true; _tsPaused = false; currentStation = name; _orderHeardAt = 0
            stationsModel.clear(); _previewUrl = ""; _lastAudition = null; _wantsPlaying = true; outcome = ""
        }
    }
    function test_starring_a_preview_while_its_playlist_opens_data() {
        return [{tag:"opens"}, {tag:"stopped"}, {tag:"another selection"}]
    }
    function test_starring_a_preview_while_its_playlist_opens(data) {
        const base = "https://radio.example/"
        cfg.servers = "[]"; playing = true
        try {
            previewStation("A", base+"a", base+"a.png", "id-A", "", "AAC", 96, "Estonia")
            holdPlaylist = true
            previewStation("B", base+"b.m3u", base+"b.png", "id-B", "", "MP3", 128, "Finland")
            compare(currentStation, "A")
            starPlaying()
            compare(JSON.parse(cfg.servers), [], "The old name and stream cannot acquire the pending station's UUID")
            verify(!starEnabled, "The Playing page is still showing A")
            const done = playlistReply
            holdPlaylist = false
            if (data.tag === "stopped") { _previewUrl = ""; _previewSeq++; _resolveCallSeq++ }
            if (data.tag === "another selection") previewStation("C", base+"c", base+"c.png", "id-C", "", "AAC", 64, "")
            done(base+"b.mp3")
            if (data.tag === "stopped") { compare(JSON.parse(cfg.servers), []); return }
            verify(starEnabled)
            starPlaying()
            const saved = JSON.parse(cfg.servers)
            compare(saved.length, 1)
            const b = data.tag === "opens"
            compare([saved[0].name, saved[0].hostname, saved[0].uuid, saved[0].country, saved[0].codec, saved[0].bitrate, saved[0].favicon],
                    b ? ["B",base+"b.mp3","id-B","Finland","mp3",128,base+"b.png"] : ["C",base+"c","id-C","","aac",64,base+"c.png"])
        } finally {
            wait(0); holdPlaylist = false; _previewUrl = ""; _lastAudition = null; _wantsPlaying = true
        }
    }
    function test_removing_the_station_while_its_playlist_opens() {
        const url = "https://radio.example/wait.m3u"
        const previous = currentStation
        cfg.servers = JSON.stringify([{name:"Waiting", active:true, uuid:"id-A", hostname:url}])
        playing = false; holdPlaylist = true; currentStation = ""
        try {
            previewStation("Waiting", url, "", "id-A", "", "AAC", 128, "Finland")
            const done = playlistReply
            removeStation(0, "Waiting", url)
            wait(10)
            done("https://radio.example/late")
            compare(JSON.parse(cfg.servers), [])
            compare(currentStation, "", "A removed playlist must not start when its answer arrives")
            compare(_previewUrl, "")
            compare(_lastAudition, null, "Play must not recall the removed station")
        } finally {
            holdPlaylist = false; playing = true; _wantsPlaying = true; currentStation = previous
            _previewUrl = ""; _lastAudition = null
        }
    }
    function test_list_changes_leave_a_buffering_preview_connected_data() {
        return [{tag:"add"}, {tag:"remove"}, {tag:"reactivate"}, {tag:"star while connecting"}]
    }
    function test_list_changes_leave_a_buffering_preview_connected(data) {
        const other = "https://radio.example/b"
        const url = "https://radio.example/live"
        cfg.servers = JSON.stringify([{name:"B", active:data.tag !== "reactivate", hostname:other}])
        playing = false; keptSound = false
        try {
            previewStation("A", url, "", "id-A", "", "FLAC", 0, "Finland")
            compare(_previewSaveUrl, url)
            const before = stationStarts
            if (data.tag === "remove") removeStation(0, "B", other)
            else if (data.tag === "reactivate") addStationToList("B", other, "", false, "")
            else if (data.tag === "add") addStationToList("C", other + "/c", "", false, "")
            else addStationToList("A", url, "", true, "id-A")
            wait(10)
            verify(keptSound, "A list reload must not close the relay before it delivers audio")
            compare(_previewUrl, url)
            compare(stationStarts, before)
            compare(lastPlay, -1)
        } finally {
            playing = true; _wantsPlaying = true; _previewUrl = ""; _lastAudition = null
        }
    }
    function test_changing_the_list_preserves_only_the_current_preview_data() {
        const cases = []
        for (const edit of ["add", "remove", "add another UUID on the same stream"])
            for (const next of ["continue", "stop", "new preview"])
                cases.push({tag:edit + ", " + next, edit:edit, next:next})
        return cases
    }
    function test_changing_the_list_preserves_only_the_current_preview(data) {
        const url = "https://radio.example/hitmix"
        const other = "https://radio.example/other"
        cfg.servers = JSON.stringify([{name:"Other", active:true, hostname:other}])
        currentStation = "HitMix"; playing = true; keptSound = false
        previewStation("HitMix", url, "", "hitmix-id", url + "/old.m3u", "AAC", 128, "Finland")
        _previewRawUrl = ""  // The direct audition already tried its submitted playlist.
        if (data.edit === "remove") removeStation(0, "Other", other)
        else if (data.edit !== "add") addStationToList("Another station", url, "", false, "another-id", "AAC", 96, "Estonia")
        else addStationToList("New", other + "/new", "", false, "", "MP3", 128, "Estonia")
        if (data.next === "stop") { _previewUrl = ""; _previewSeq++ }
        if (data.next === "new preview") previewStation("New preview", url, "", "other-id", "", "MP3", 128, "Estonia")
        const before = stationStarts
        wait(10)
        verify(keptSound, "An unrelated list change must leave the player connected")
        compare(stationStarts, before, "The same preview must not be opened a second time")
        compare(_previewRawUrl, "")
        if (data.next !== "stop") compare(_lastAudition.country, data.next === "continue" ? "Finland" : "Estonia")
        else compare(_previewUrl, "")
        _previewUrl = ""; _lastAudition = null; _wantsPlaying = true
    }
    function test_removing_a_row_on_the_audition_address_data() {
        return [{tag:"another UUID", name:"HitMix", uuid:"other-id", keep:true},
                {tag:"another name without UUID", name:"Other", uuid:"", keep:true},
                {tag:"renamed station with the same UUID", name:"Old name", uuid:"hitmix-id", keep:false},
                {tag:"same station without UUID", name:"HitMix", uuid:"", keep:false}]
    }
    function test_removing_a_row_on_the_audition_address(data) {
        const url = "https://radio.example/live"
        cfg.servers = JSON.stringify([{name:data.name, hostname:url, uuid:data.uuid, active:true}])
        playing = true; keptSound = false
        previewStation("HitMix", url, "", "hitmix-id", "", "AAC", 128, "Finland")
        const before = stationStarts
        removeStation(0, data.name, url)
        wait(10)
        compare(JSON.parse(cfg.servers), [])
        compare(keptSound || stationStarts === before + 1, data.keep, "Only removing the auditioned station should stop it")
        _previewUrl = ""; _lastAudition = null; _wantsPlaying = true
    }
    function test_selecting_a_saved_station_cancels_the_previous_deadline() {
        stationsModel.clear(); _wantsPlaying = true; _healRetryAttempts = 0
        stationsModel.append({name:"Full station", hostname:"https://radio.example/full"})
        stationsModel.append({name:"Slow to open", hostname:"https://radio.example/slow.m3u"})
        cfg.autoRetry = true; cfg.autoRetryKnocks = 10
        _healArmRetry()
        verify(healRetryTimer.running)
        refreshServer(1, true)
        const deadline = healRetryTimer.running
        healRetryTimer.stop()
        compare(refreshed, 1)
        verify(!deadline, "The full station's deadline survived the new selection")
        compare(_healRetryAttempts, 0)
        _healRetryAttempts = 2
        refreshServer(1, false)
        compare(_healRetryAttempts, 2, "An automatic retry rewound its own backoff")
        _healRetryAttempts = 0
    }
    function test_the_first_rungs_early_knocks_cost_no_budget() {
        // A budget of one rung: every knock inside that rung is armed, and
        // the order is spent only when the ladder asks for a second one.
        stationsModel.clear(); _wantsPlaying = true; _healRetryAttempts = 0; _healRungAt = 0
        cfg.autoRetry = true; cfg.autoRetryKnocks = 1
        _healArmRetry()
        verify(healRetryTimer.running); compare(healRetryTimer.interval, 3000)
        compare(_healRetryAttempts, 1); verify(_healRungAt > 0)
        // Four seconds into the rung the next knock is the one at eight.
        _healRungAt = Date.now() - 4000
        _healArmRetry()
        verify(healRetryTimer.running); verify(_wantsPlaying)
        compare(_healRetryAttempts, 1)
        verify(healRetryTimer.interval > 3000 && healRetryTimer.interval <= 4000, healRetryTimer.interval)
        // The rung is over, and a second is more than the budget holds.
        _healRungAt = Date.now() - 31000
        _healArmRetry()
        verify(!healRetryTimer.running); verify(!_wantsPlaying)
        compare(_healRetryAttempts, 0)
        _wantsPlaying = true; cfg.autoRetryKnocks = 10
    }
    function test_a_replay_nobody_pressed_is_never_a_stop_click() {
        // A station just clicked is still waiting for its tap when the
        // network's return replays the order: the same row, and the replay
        // was read as the listener's second click on it.
        stationsModel.clear(); lastPlay = 0; refreshed = -1; outcome = ""
        _orderQuietSince = 0; _wantsPlaying = true; playing = false
        stationsModel.append({name:currentStation, hostname:_currentOrigUrl})
        timeshift.waitingForTap = true
        _replayOrder()
        const replayed = refreshed, stopped = outcome
        outcome = ""
        refreshServer(0)                                  // the listener's own click on that row is a stop
        const clicked = outcome
        timeshift.waitingForTap = false; playing = true; outcome = ""
        compare(stopped, "", "the automatic replay stopped the station")
        compare(replayed, 0)
        compare(clicked, "stop")
    }
    function test_a_row_clicked_while_its_stop_fades_starts_it_again() {
        // The player sounds on through the fade, and the click was taken for a
        // second stop: the room stayed quiet with the last press on a station.
        stationsModel.clear(); lastPlay = 0; refreshed = -1; outcome = ""; playing = true
        stationsModel.append({name:currentStation, hostname:String(playMusic.source)})
        refreshServer(0)
        compare(outcome, "stop", "the row of what sounds no longer stops it")
        outcome = ""
        const hovered = {isCurrent: true, hovered: true}
        compare(rowGlyph(hovered), "media-playback-stop")
        fadeOutAnimation = ({running: true})
        try {
            compare(rowGlyph(hovered), "media-playback-start", "the row offers a Stop and its click starts")
            refreshServer(0)
            compare(outcome, "", "the fading station was stopped a second time")
            compare(refreshed, 0)
        } finally {
            fadeOutAnimation = infoTimer
        }
    }
    function test_shared_address_keeps_its_station_data() {
        return [{tag:"same position", ordered:1}, {tag:"new position", ordered:2}]
    }
    function test_shared_address_keeps_its_station(data) {
        stationsModel.clear(); lastPlay=1; refreshed=-1; _orderQuietSince=0
        stationsModel.append({hostname:_currentOrigUrl,name:"Daytime"})
        if (data.ordered === 2) stationsModel.append({hostname:"https://radio.example/other",name:"Other"})
        stationsModel.append({hostname:_currentOrigUrl,name:currentStation})
        _replayOrder()
        compare(refreshed, data.ordered)
    }
    function test_editing_the_selected_mount_during_recovery_data() {
        return [{tag:"the selected row was repaired", sameNames:false, oldMount:true, expected:1},
                {tag:"a repeated name cannot overrule the original address", sameNames:true, oldMount:true, expected:0},
                {tag:"a repeated name alone cannot choose a station", sameNames:true, oldMount:false, expected:-1}]
    }
    function test_editing_the_selected_mount_during_recovery(data) {
        stationsModel.clear(); lastPlay=1; refreshed=-1; _orderQuietSince=0; _wantsPlaying=true
        stationsModel.append({hostname:data.oldMount ? _currentOrigUrl : "https://radio.example/day",name:"Daytime"})
        stationsModel.append({hostname:"https://radio.example/repaired",name:currentStation})
        if (data.sameNames) stationsModel.append({hostname:"https://radio.example/other",name:currentStation})
        _replayOrder()
        compare(refreshed,data.expected)
    }
    function test_repair_before_the_first_retry_uses_the_repaired_row() {
        stationsModel.clear(); lastPlay=1; refreshed=-1; _orderQuietSince=0
        stationsModel.append({hostname:_currentOrigUrl,name:"Daytime"})
        stationsModel.append({hostname:"https://radio.example/repaired",name:currentStation})
        healSubject=stationsModel.get(1); playing=false; _wantsPlaying=false
        _tryHealStation()
        compare(refreshed,-1)
        _wantsPlaying=true
        _tryHealStation()
        healSubject=null; playing=true
        compare(refreshed,1)
    }
    property string _previewUrl: ""
    property string _localArtForSource: ""
    property string _castFailedName: ""
    property int _icyUrlGen: 0
    property int _icyRouteFrom: -1
    property bool _rerouting: false
    property bool _stationPlaylist: false
    property string _icyUrlFileFor: ""
    property bool _icyInFlight: false
    HitMixClock { id: hitMixClock; app: root }
    QtObject {
        id: sourcePlayer
        property url source
        """ + source_change[0] + """
    }
    QtObject {
        id: artworkEngine
        property string albumArtUrl: ""
        function artClear() { albumArtUrl = "" }
    }
    function test_the_sidecar_belongs_to_its_open_file_data() {
        return [{tag:"stopped", next:"", local:true},
                {tag:"station opens", next:"https://radio.example/live.ogg", local:true},
                {tag:"same file still open", next:"file:///downloads/song.opus", local:true},
                {tag:"radio cover has no local owner", next:"http://localhost/live", local:false}]
    }
    function test_the_sidecar_belongs_to_its_open_file(data) {
        var oldPlayer = playMusic
        var initial = data.local ? "file:///downloads/song.opus" : "https://radio.example/live"
        var cover = data.local ? "file:///downloads/.covers/song.jpg" : "https://radio.example/cover.jpg"
        playMusic = sourcePlayer; sourcePlayer.source = initial
        _localArtForSource = data.local ? initial : ""
        artworkEngine.albumArtUrl = cover
        sourcePlayer.source = data.next
        var picture = artworkEngine.albumArtUrl
        var owner = _localArtForSource
        playMusic = oldPlayer; _localArtForSource = ""
        compare(picture, data.local && initial !== data.next ? "" : cover)
        compare(owner, data.local && initial === data.next ? initial : "")
    }
    function test_changing_the_local_decoder_retires_its_pending_title() {
        const oldPlayer = playMusic
        const oldUrl = timeshift.relayUrl
        timeshift.relay = true
        playMusic = sourcePlayer
        sourcePlayer.source = oldUrl
        const generation = _icyUrlGen
        _icyInFlight = true
        _icyUrlFileFor = oldUrl
        timeshift.relayUrl = oldUrl + "?chain=1"
        sourcePlayer.source = timeshift.relayUrl
        const pending = _icyInFlight
        const target = _icyUrlFileFor
        playMusic = oldPlayer
        timeshift.relayUrl = oldUrl
        timeshift.relay = false
        compare(_icyUrlGen, generation + 1)
        compare(pending, false)
        compare(target, "")
    }
    property string _podPlayingKey: ""
    property var _castTargets: []
    property var playMusic: ({source:"http://127.0.0.1:9000/"})
    property var infoTimer: ({stop:function(){}, restart:function(){}})
    property var connectWatchdog: infoTimer
    property var stallTimer: infoTimer
    property var healTimer: infoTimer
    property var errorTimer: infoTimer
    property bool isError: false
    property string _friendlyError: ""
    ListModel { id: webResultsModel }
    QtObject {
        id: fullRepresentation
        property var _brokenArtUrls: ({})
        """ + mark[0] + """
    }
    property var _previewRescueCands: []
    function i18n(message) { return message }
    function test_refusal_retires_the_empty_player_data() {
        return [{tag:"saved station", preview:"", auto:true, attempts:0, queued:true},
                {tag:"automatic retry off", preview:"", auto:false, attempts:0, queued:false},
                {tag:"retry budget spent", preview:"", auto:true, attempts:10, queued:false},
                {tag:"search preview", preview:"https://radio.example/live", auto:true, attempts:0, queued:false}]
    }
    function test_refusal_retires_the_empty_player(data) {
        const original = playMusic
        playMusic = {source:timeshift.relayUrl, stopped:false, stop:function(){this.stopped = true}}
        const url = "https://radio.example/live"
        webResultsModel.clear(); webResultsModel.append({url:url, alive:1})
        healRetryTimer.stop(); cfg.autoRetry = data.auto; cfg.autoRetryKnocks = 10
        _wantsPlaying = data.preview === ""; _healRetryAttempts = data.attempts
        _previewUrl = data.preview; isError = false; _friendlyError = ""
        tsStationFull()
        const player = playMusic, message = _friendlyError, error = isError, preview = _previewUrl
        const queued = healRetryTimer.running, alive = webResultsModel.get(0).alive
        healRetryTimer.stop(); _wantsPlaying = true; _healRetryAttempts = 0
        playMusic = original; _previewUrl = ""; _friendlyError = ""; isError = false
        compare(player.source, ""); verify(player.stopped)
        verify(error); compare(queued, data.queued)
        compare(message, data.queued ? "The station is full. Waiting to retry." :
                                       "The station is full. Try again shortly.")
        compare(alive, 1, "The station answered and reported a listener limit")
        compare(preview, data.preview)
    }
    function test_a_preview_rescue_starts_as_nobody_asked() {
        const dead = "https://radio.example/dead"
        _friendlyError = ""; _previewUrl = dead; _previewSeq = 8
        _previewRescueCands = ["https://radio.example/twin"]; startedUnasked = null
        try {
            _previewRescueAudition(dead, "Station", "", 8)
            compare(startedUnasked, true, "a rescue would lift a mute")
        } finally {
            _previewUrl = ""; _previewRescueCands = []
        }
    }
    function test_exhausted_preview_marks_only_its_current_result() {
        const dead = "https://radio.example/dead"
        const other = "https://radio.example/working"
        webResultsModel.clear(); webResultsModel.append({url:dead, alive:1})
        webResultsModel.append({url:other, alive:1})
        _friendlyError = ""; _previewUrl = dead; _previewUuid = ""; _previewSeq = 8; _previewRescueCands = []
        _previewRescueAudition(dead, "Station", "", 7)
        compare(webResultsModel.get(0).alive, 1)
        _previewRescueAudition(dead, "Station", "", 8)
        compare(webResultsModel.get(0).url, other); compare(webResultsModel.get(0).alive, 1)
        compare(webResultsModel.get(1).url, dead); compare(webResultsModel.get(1).alive, 0)
        _previewUrl = ""; _friendlyError = ""; isError = false
    }
    function test_exhausted_preview_marks_its_own_directory_record() {
        const dead = "https://radio.example/dead"
        webResultsModel.clear()
        for (const n of ["A","B"])
            webResultsModel.append({url:dead, alive:1, name:n, rbUuid:"id-" + n})
        _previewUrl = dead; _previewSeq = 8; _previewRescueCands = []
        _previewUuid = "id-B"; _lastAudition = {name:"B", uuid:"id-B", url:dead}
        try {
            _previewRescueAudition(dead, "B", "", 8)
            compare([webResultsModel.get(1).name, webResultsModel.get(1).alive], ["B",0])
            compare([webResultsModel.get(0).name, webResultsModel.get(0).alive], ["A",1])
        } finally {
            _previewUrl = ""; _previewUuid = ""; _lastAudition = null; _friendlyError = ""; isError = false
        }
    }
    property var netResumeTimer: infoTimer
    property var relayRescue: infoTimer
    property var bitrateFallbackTimer: ({stop:function(){}, fallbackUrl:""})
    property var fadeOutAnimation: infoTimer
    property var alarmEngine: ({standDown:function(){}, stationFell:function(){}})
    property bool _casting: false
    property int _healSeq: 0
    property int _previewSeq: 0
    property int _volumeOverridePct: -1
    function _abortSleepFade() {}
    function _healClearPending() {}
    property bool playing: true
    property bool _tsPaused: false
    property string outcome: ""
    function tsPlayLive(url) { outcome = url }
    function stopWithFade() { outcome = "stop"; _previewUrl = ""; _previewSeq++; _resolveCallSeq++ }
    function _tsSessionOver() { outcome += " session ended" }
    function isPlaying() { return playing }
    QtObject {
        id: timeshift
        property bool relay: false
        property bool hlsRelay: false
        property bool forgets: false
        property string bufPath: ""
        property bool active: true
        property bool windowFull: false
        property bool chained: false
        function canResumeChain() { return chained }
        property bool serveUp: true
        property bool waitingForTap: false
        property string relayUrl: "http://127.0.0.1:9000/"
        property bool shifted: false
        property string streamUrl: "https://radio.example/finnish.m3u8"
        property int opened: 0
        function armForStation(url, name, now) { opened++ }
        function wantsHlsRelay(url) { return url === streamUrl }
        function armRelay(url, name, now, ogg, first) { outcome = "relay " + url }
        function pauseGesture(now, position) { return position }
        function resumeGesture(now) { outcome = "opened buffer"; return true }
    }
    function test_pause_keeps_the_local_reader_at_its_next_packet_data() {
        return [{tag:"HLS", hls:true, file:"buffer.mka"}, {tag:"Vorbis", hls:false, file:"buffer.ogg"}]
    }
    function test_pause_keeps_the_local_reader_at_its_next_packet(data) {
        timeshift.relay = true; timeshift.hlsRelay = data.hls; timeshift.bufPath = data.file
        timeshift.shifted = false; _tsPaused = false
        playMusic = {source:timeshift.relayUrl, position:7245, playbackState:MediaPlayer.PlayingState,
                     pause:function(){ this.playbackState = MediaPlayer.PausedState },
                     play:function(){ this.playbackState = MediaPlayer.PlayingState },
                     stop:function(){ this.playbackState = MediaPlayer.StoppedState }}
        verify(timeshiftPause()); verify(_tsPaused)
        compare(playMusic.source, timeshift.relayUrl)
        compare(playMusic.playbackState, MediaPlayer.PausedState)
        verify(timeshiftResume())
        compare(playMusic.playbackState, MediaPlayer.PlayingState)
        verify(!_tsPaused); verify(timeshift.shifted)
        timeshift.shifted = false; _tsPaused = true; timeshift.windowFull = true
        playMusic.pause(); outcome = ""; verify(timeshiftResume())
        compare(outcome, "opened buffer")
        if (!data.hls) {
            timeshift.active = false; timeshift.chained = true; _tsPaused = true
            playMusic.pause(); outcome = ""; verify(timeshiftResume())
            compare(playMusic.playbackState, MediaPlayer.PlayingState, "The queued first part is still playable")
            compare(outcome, "")
            timeshift.active = true; timeshift.chained = false; timeshift.shifted = false
        }
        _tsPaused = false; timeshift.windowFull = false
        playMusic = Object.assign({}, playMusic, {source:"https://another.example/station"})
        playMusic.play(); verify(timeshiftPause())
        compare(playMusic.source, "")
        compare(playMusic.playbackState, MediaPlayer.StoppedState)
        timeshift.windowFull = false; timeshift.hlsRelay = false; timeshift.relay = false; _tsPaused = false
        timeshift.bufPath = ""
    }
    function test_toggling_timeshift_keeps_a_required_hls_reader() {
        const old = timeshift.streamUrl
        timeshift.streamUrl = "https://aud-stream-groove.nm-elemental.nelonenmedia.fi/playlist-256000.m3u8"
        timeshift.relay = true; timeshift.hlsRelay = true
        cfg.timeshiftEnabled = false; outcome = ""
        onTimeshiftEnabledChanged()
        compare(outcome, "")
        timeshift.streamUrl = old; timeshift.relay = false; timeshift.hlsRelay = false
    }
    function test_hls_setting_keeps_the_active_station_and_honours_a_pause() {
        cfg.timeshiftEnabled = true; playing = true; lapsed = false; timeshift.relay = false
        playMusic = {source:timeshift.streamUrl}; outcome = ""
        onTimeshiftEnabledChanged()
        compare(outcome, "relay " + timeshift.streamUrl)
        outcome = ""; lapsed = true
        onTimeshiftEnabledChanged()
        compare(outcome, "")
        lapsed = false; cfg.timeshiftEnabled = false; timeshift.relay = true; timeshift.hlsRelay = true
        onTimeshiftEnabledChanged()
        compare(outcome, "")
        _tsPaused = true
        onTimeshiftEnabledChanged()
        compare(outcome, "stop session ended")
        _tsPaused = false; timeshift.hlsRelay = false; timeshift.relay = false; cfg.timeshiftEnabled = true
    }
    // Every HLS station plays through the relay, so the pause buffer's switch,
    // turned either way mid-listen, finds it there already. Re-arming it, or
    // starting it over, cuts the sound.
    function test_the_pause_buffer_switch_leaves_a_playing_hls_station_alone_data() {
        return [{tag: "switched on", on: true, behind: false}, {tag: "switched off", on: false, behind: false},
                {tag: "switched off behind live", on: false, behind: true}]
    }
    function test_the_pause_buffer_switch_leaves_a_playing_hls_station_alone(data) {
        cfg.timeshiftEnabled = data.on; playing = true; lapsed = false; _tsPaused = false
        timeshift.shifted = data.behind; timeshift.opened = 0; timeshift.relay = true; timeshift.hlsRelay = true
        playMusic = {source: timeshift.relayUrl}; outcome = ""
        onTimeshiftEnabledChanged()
        compare(outcome, "")
        compare(timeshift.opened, 0)
        timeshift.shifted = false; timeshift.relay = false; timeshift.hlsRelay = false; cfg.timeshiftEnabled = true
    }
    // With the buffer off the tap has taken off the disk what was heard, so a
    // listener who switches it on gets a new one, and the station with it.
    function test_the_switch_starts_a_station_without_a_way_back_over_data() {
        return [{tag: "playing", on: true, playing: true, lapsed: false, live: true},
                {tag: "stopped", on: true, playing: false, lapsed: false, live: false},
                {tag: "order lapsed", on: true, playing: true, lapsed: true, live: false},
                {tag: "still off", on: false, playing: true, lapsed: false, live: false}]
    }
    function test_the_switch_starts_a_station_without_a_way_back_over(data) {
        const station = timeshift.streamUrl
        cfg.timeshiftEnabled = data.on; playing = data.playing; lapsed = data.lapsed; _tsPaused = false
        timeshift.shifted = false; timeshift.opened = 0; timeshift.relay = true; timeshift.hlsRelay = true; timeshift.forgets = true
        playMusic = {source: timeshift.relayUrl}; outcome = ""
        onTimeshiftEnabledChanged()
        compare(outcome, data.live ? station : "")
        compare(timeshift.opened, 0)
        timeshift.forgets = false; timeshift.relay = false; timeshift.hlsRelay = false
        cfg.timeshiftEnabled = true; playing = true; lapsed = false
    }
    function test_switching_timeshift_on_keeps_the_live_tap() {
        cfg.timeshiftEnabled=true; lapsed=false; playing=true
        timeshift.opened=0; timeshift.relay=true; timeshift.hlsRelay=false
        playMusic={source:timeshift.relayUrl}
        onTimeshiftEnabledChanged()
        compare(timeshift.opened, 0)
        timeshift.relay=false; playMusic={source:"https://radio.example/news.mp3"}
        onTimeshiftEnabledChanged()
        compare(timeshift.opened, 1)
    }
    """ + "\n".join(methods) + "\n}\n")
    result = subprocess.run(
        [runner, "-input", str(suite)], env={**os.environ, "QT_QPA_PLATFORM": "offscreen"},
        capture_output=True, text=True, timeout=30, check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
