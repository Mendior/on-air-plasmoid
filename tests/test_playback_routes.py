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
                 "_mayKnock", "_previewRescueAudition", "refreshServer"):
        method = re.search(rf"(?ms)^( +)function {name}\(.*?^\1}}", main)
        assert method, name
        methods.append(method[0].replace("Plasmoid.configuration.", "cfg."))
    source_change = re.search(r"(?ms)^( +)onSourceChanged: \{.*?^\1}", main)
    assert source_change
    tap = re.search(r"(?m)^    readonly property bool tsOnPausableTap: .*", main)
    assert tap
    methods.append(tap[0])
    face = (ui / "FullRepresentation.qml").read_text()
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

TestCase {
    id: root
    name: "PlaybackRoutes"
    property var cfg: ({autoBitrate: true, timeshiftEnabled: true, autoRetryKnocks: 10})
    property var _bitrateCache: ({})
    property var _bitrateCacheKeys: []
    property string response: ""
    property int requests: 0
    function _rbFetch(path, ms, done) { requests++; done({status: 200, responseText: response}) }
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
    property var healSubject: null
    ListModel { id: stationsModel }
    Timer { id: healRetryTimer }
    property var _orphanOrder: null
    property int _healRetryAttempts: 0
    function _orderSubject() { return healSubject }
    function _recoveryWanted() { return _wantsPlaying }
    property bool lapsed: false
    function _orderLapsed() { return lapsed }
    property var _healTried: ({})
    property string _previewCodec: ""
    property string _previewUuid: ""
    property var _lastAudition: null
    property string currentStationFavicon: ""
    function _orderDated() { _orderQuietSince = 0; _orderHeardAt = Date.now() }
    function _playStation(station, noUpgrade, automated) { refreshed = lastPlay }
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
    function test_exhausted_preview_marks_only_its_current_result() {
        const dead = "https://radio.example/dead"
        const other = "https://radio.example/working"
        webResultsModel.clear(); webResultsModel.append({url:dead, alive:1})
        webResultsModel.append({url:other, alive:1})
        _friendlyError = ""; _previewUrl = dead; _previewSeq = 8; _previewRescueCands = []
        _previewRescueAudition(dead, "Station", "", 7)
        compare(webResultsModel.get(0).alive, 1)
        _previewRescueAudition(dead, "Station", "", 8)
        compare(webResultsModel.get(0).url, other); compare(webResultsModel.get(0).alive, 1)
        compare(webResultsModel.get(1).url, dead); compare(webResultsModel.get(1).alive, 0)
        _previewUrl = ""; _friendlyError = ""; isError = false
    }
    property var netResumeTimer: infoTimer
    property var relayRescue: infoTimer
    property var bitrateFallbackTimer: ({stop:function(){}, fallbackUrl:""})
    property var fadeOutAnimation: infoTimer
    property var alarmEngine: ({standDown:function(){}})
    property bool _casting: false
    property int _healSeq: 0
    property int _previewSeq: 0
    property int _resolveCallSeq: 0
    property int _volumeOverridePct: -1
    function _abortSleepFade() {}
    function _healClearPending() {}
    property bool playing: true
    property bool _tsPaused: false
    property string outcome: ""
    function tsPlayLive(url) { outcome = url }
    function stopWithFade() { outcome = "stop" }
    function _tsSessionOver() { outcome += " session ended" }
    function isPlaying() { return playing }
    QtObject {
        id: timeshift
        property bool relay: false
        property bool hlsRelay: false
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
        compare(outcome, timeshift.streamUrl + " session ended")
        _tsPaused = true
        onTimeshiftEnabledChanged()
        compare(outcome, "stop session ended")
        _tsPaused = false; timeshift.hlsRelay = false; timeshift.relay = false; cfg.timeshiftEnabled = true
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
