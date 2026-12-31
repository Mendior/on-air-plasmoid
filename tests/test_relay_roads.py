# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""The applet's own start, stop, pause and live roads around the real timeshift engine.

tst_timeshiftengine holds the engine behind a mock of the applet. This is the
other half of the seam: main.qml's functions as they are written, the engine
as it is, and a player that only keeps its state. A station that plays
through the loopback tap is walked through what a listener does to it. The
fades are main.qml's own animations, and the settings tell of their changes
as the applet's do.
"""

import json
import os
import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
UI = ROOT / "package" / "contents" / "ui"

FUNCTIONS = (
    "tsStationFull", "startWithFade", "stopWithFade", "tsPlayRelay", "tsPlayDirect", "tsPlayLive",
    "timeshiftPause", "timeshiftResume", "timeshiftBackToLive", "_icyStreamTarget", "_orderGiven",
    "setUserVolume", "targetVolume", "_abortSleepFade", "tsPlayBuffer", "_playStation", "wheelStep", "transport",
    "isOn", "_routeChange", "reloadStationsModel", "onServersChanged", "refreshServer", "playLast", "_streamDied",
    "_markLastStation", "playLocalFile", "startSleepTimer", "cancelSleepTimer", "castToggleDevice", "castToggleLocal",
    "castTargetIndex", "_castStreamUrl", "previewStation", "_previewRetryByIdentity", "_previewNameRescue",
    "_previewRescueAudition", "_castResumeLocally",
)
ONE_LINERS = ("_orderDated", "_tsSessionOver", "_liftOwnMute", "tsReleaseDirect")


def _own(main: str) -> list[str]:
    """main.qml's text for everything the cases drive, with the config behind `cfg`."""
    parts = []
    for name in FUNCTIONS:
        body = re.search(rf"(?ms)^( +)function {name}\(.*?^\1}}", main)
        assert body, name
        parts.append(body[0])
    for name in ONE_LINERS:
        line = re.search(rf"(?m)^ +function {name}\(.*\}}$", main)
        assert line, name
        parts.append(line[0])
    for pattern in (r"(?m)^    readonly property bool tsOnPausableTap: .*",
                    r"(?ms)^    readonly property var _nowPlays: \(\{.*?\}\)$",
                    r"(?ms)^    readonly property var _keyFacts: \[.*?\]$",
                    r"(?m)^    readonly property bool _previewComing: .*",
                    r"(?m)^    readonly property bool tsPauseAvailable: .*(\n +&& .*)*",
                    r"(?m)^    readonly property string bigFace: .*"):
        fact = re.search(pattern, main)
        assert fact, pattern
        parts.append(fact[0])
    for timer in ("volumePersistTimer", "relayRescue", "sleepTimer", "netResumeTimer", "bitrateFallbackTimer"):
        block = re.search(rf"(?ms)^( +)Timer \{{\n +id: {timer}\n.*?^\1}}", main)
        assert block, timer
        parts.append(block[0])
    return [p.replace("Plasmoid.configuration.", "cfg.").replace("Plasmoid.title", "widgetTitle") for p in parts]


def test_relay_roads(tmp_path: Path) -> None:
    runner = os.environ.get("QMLTESTRUNNER", "/usr/lib/qt6/bin/qmltestrunner")
    if not os.access(runner, os.X_OK):
        pytest.skip(f"no Qt 6 qmltestrunner at {runner}")
    (tmp_path / "ui").symlink_to(UI, target_is_directory=True)
    main = (UI / "main.qml").read_text()
    # The player's error and its end of media hand a fallen tap to the engine alike.
    fell = re.findall(r"(?m)^ +(if \(timeshift\.relayPlaybackFell\(Date\.now\(\).*\) return;)$", main)
    assert len(fell) == 2 and fell[0] == fell[1], fell
    edge = re.search(r"(?ms)^( +)onPlayingChanged: \{.*?^\1}", main)
    assert edge
    edge_text = edge[0].replace("Plasmoid.configuration.", "cfg.")
    saved = re.search(r"(?ms)^( +)function onDefaultVolumeChanged\(\) \{.*?^\1}", main)
    assert saved
    status = re.search(r"(?ms)^( +)onMediaStatusChanged: \{.*?^\1}", main)
    assert status
    status_text = status[0].replace("Plasmoid.configuration.", "cfg.").replace("Plasmoid.title", "widgetTitle")
    fades = []
    for name in ("fadeInAnimation", "fadeOutAnimation", "sleepFadeAnimation"):
        fade = re.search(rf"(?ms)^( +)NumberAnimation \{{\n +id: {name}\n.*?^\1}}", main)
        assert fade, name
        fades.append(fade[0].replace("Plasmoid.title", "widgetTitle"))
    lift = re.search(r"(?m)^ +onVolumeChanged: \{ _mprisQueueWrite\(\); root\._ownMuted = .*\}$", main)
    assert lift
    # What ends a lookup that something newer has overtaken. Missing, the cases about it say so themselves.
    overtaken = re.search(r"(?m)^    on_ResolveCallSeqChanged: .*$", main)
    # The tap names its next part in a file beside its port file; the engine's own tests keep one.
    named = json.dumps(str(ROOT / "tests" / "qml" / "relay-test-port"))
    empty = json.dumps(str(ROOT / "tests" / "qml" / "relay-test-empty"))
    suite = tmp_path / "tst_roads.qml"
    suite.write_text("""
import QtQuick
import QtTest
import QtMultimedia
import "ui"
import "ui/TimeshiftLogic.js" as TimeshiftLogic
import "ui/CastLogic.js" as CastLogic
import "ui/StandLogic.js" as StandLogic
import "ui/StreamLogic.js" as StreamLogic
import "ui/TableLogic.js" as TableLogic
import "ui/TransportLogic.js" as TransportLogic
import "ui/DoorLogic.js" as DoorLogic
import "ui/RecLogic.js" as RecLogic
import "ui/HealLogic.js" as HealLogic
import "ui/SearchLogic.js" as SearchLogic

TestCase {
    id: root
    QtObject { id: stationCare; function dismiss() {} }
    name: "RelayRoads"
    property var cfg: QtObject {
        property string servers: "[]"
        property string lastStation: ""
        property bool fadeEnabled: false
        property int fadeDuration: 0
        property bool timeshiftEnabled: true
        property int timeshiftWindowMin: 60
        property int defaultVolume: 60
        property bool autoSwitchToPlaying: true
        property bool podcastContinuous: true
    }
    Connections {
        target: root.cfg
""" + saved[0] + """
    }
    readonly property string flac: "http://s1.radio.ee/gold.flac"
    readonly property string named: """ + named + """
    readonly property string emptied: """ + empty + """
    property string widgetTitle: "On Air"
    property bool isError: false
    property string _friendlyError: ""
    property string _previewUrl: ""
    property string _previewCodec: ""
    property string _previewUuid: ""
    property string _previewRawUrl: ""
    property var _lastAudition: null
    property var _pausedFile: null
    property var _orphanOrder: null
    property bool recording: false
    property bool _recScheduled: false
    // Stands in for the recording engine: the address it captures, asked the engine's own way.
    function recorder(address) {
        return {_recUrl: address, recordsStation: function(url, home) { return RecLogic.sameStation(address, "", url, home) }}
    }
    property var recordingEngine: recorder("")
    // The gate the settings pages trigger before an audition of their own.
    PreviewGate { id: audition; app: root; player: playMusic; fade: fadeOutAnimation }
    property bool _podStarting: false
    property string _podPlayingKey: ""
    property string _podPlayingUrl: ""
    property string _podPlayingRawUrl: ""
    property string _podPlayingArt: ""
    property string _podPlayingShow: ""
    property var _castTargets: []
    property bool _casting: false
    property bool _castJoinLocal: false
    property bool _castLocalPlay: false
    property string _castCurrentUrl: ""
    property var _castRow: null
    property string _castFailedName: ""
    property string _noIcySource: ""
    property int _icyEmptyCount: 0
    property int _icyUrlGen: 0
    property bool _icyInFlight: false
    property int _icyRouteFrom: -1
    property bool _rerouting: false
    property bool _qtMetaWorks: false
    property string _qtMetaFirstTitle: ""
    property int _stallAttempts: 0
    property bool _tsPaused: false
    property string _tsPendingSeekUrl: ""
    property real _tsPendingSeekMs: 0
    property string title: ""
    property string currentStation: "Gold"
    property string currentStationFavicon: ""
    property string metadata: ""
    property string _alarmToneUrl: "file:///tone.ogg"
    property string _currentResolvedUrl: flac
    property string _currentOrigUrl: ""
    property string _currentUnwrappedUrl: ""
    property string _currentEpisodeFeed: ""
    property string _podPendingSeekUrl: ""
    property int _podPendingSeekSec: 0
    property int _playingStationBitrate: 0
    property var playlistReply: null
    property int rescues: 0
    property bool _wantsPlaying: true
    property double _orderQuietSince: 0
    property double _orderHeardAt: 0
    property int _healRetryAttempts: 0
    property int _volumeOverridePct: -1
    property int _pendingUserVolumePct: -1
    property bool _pendingUserVolumeStep: false
    property real _volumeBeforeSleepFade: -1
    property bool _ownMuted: false
    property int _healSeq: 0
    property int _previewSeq: 0
    property int _resolveCallSeq: 0
    property string _lookingUp: ""
    readonly property bool _pickPending: false
    property int lastPlay: 0
    // The saved list, what Apply on the settings page reads and writes around it.
    StationsModel { id: stationsModel }
    QtObject { id: logoBackfill; property bool storing: false; function listChanged() {} function settle() {} }
    property bool _reorderKeepPlaying: false
    property bool _popupWrite: false
    property var _stationNameByHost: ({})
    property var favoriteNames: []
    property bool _serversJsonNagged: false
    function syncFavicons() {}
    property var sync: ({ringLevels: function() {}, ringOver: function() {}})
    // The wake-up as its own engine starts it: straight into startWithFade.
    AlarmEngine { id: bell; app: root; cfg: root.cfg }
    property var healRetryTimerRef: healRetryTimer
    property var netResumeTimerRef: netResumeTimer
    property var stationsModelRef: stationsModel
    property double _volumeOverrideAtMs: 0
    property int view: 0
    property bool fadeStopInProgress: false
    property double _sleepDeadlineMs: 0
    property int sleepRemainingSec: 0
    property int sleepTotalSec: 0
    property bool ogg: true
    property var execLog: []
    property int seqN: 0
    function i18n(s) { return s }
    function exec(cmd) { execLog.push(String(cmd)) }
    function nextSeq() { return ++seqN }
    function notify(t, x, i) {}
    function tsBufferDir() { return "/home/x/.cache/onair/timeshift" }
    function tsServeScriptPath() { return "/opt/onair/relayserve.py" }
    property string heard: ""
    function tsKnownKind(u) { return heard }
    function _orderLapsed() { return false }
    function _healClearPending() {}
    function _podHandoff() {}
    function _unwrapPlaylist(address, reply) { playlistReply = reply }
    function _healArmRetry() {}
    property var retried: []
    function _retryLowerBitrate(src) { retried.push(src); return false }
    function _retrySavedDoor() { return false }
    property string _previewSaveUrl: ""
    property int _previewBitrate: 0
    property bool _previewIdRetried: false
    property int _previewAskedSeq: -1
    property bool _previewRescueSpent: false
    property var _previewRescueCands: []
    signal previewFailed(string url)
    // The station directory keeps its answer until a case gives it.
    property var directory: null
    function _rbFetch(path, ms, done) { directory = done }
    function _healAdvance() {}
    function _hostOf(address) { return address }
    function _tryHealStation() {}
    property string _healPendingUrl: ""
    property var standWatch: ({erred: false})
    function _stampPodPosition() {}
    function _flushPodPositions() {}
    function _castStopAll() {}
    function _castEnd() { _casting = false; _castCurrentUrl = "" }
    function _castPlay(url, name, art) { _casting = true; _castCurrentUrl = url }
    function _castPlayOn(dev, url, name, art) {}
    function _castStopDevice(dev) {}
    function _castArt() { return "" }
    function _castFlush() {}
    function masterRoadOf(dragRoad) { return "" }
    property var _castSession: CastLogic.fresh()
    property int _sinkMasterPct: -1
    property var executable: ({exec: function(cmd) {}})
    property int _artLocalSeq: 0
    property string _artLocalWant: ""
    property bool _alarmFiring: false
    // The podcast roads of a player that came to its end: the next episode of the
    // show opens like any file, on a player that has not made its first sound.
    property string nextEpisode: ""
    property var _podDownloads: ({})
    property var podcastEngine: ({clearPlaying: function() {}, rememberPosition: function() {},
                                  continueFile: function() { return root.nextEpisode }})
    property var podPositionsPersist: ({restart: function() {}})
    function _podFileUrl(file) { return "file://" + file }
    function markEpisodePlayed(key, feed) {}
    function _podPlayUpNextHead(unasked) { return false }
    function playPodcastEpisode(url, title, key, show, art, feed, unasked) {
        playMusic.slow = true
        playLocalFile(url, title, unasked)
    }
    function _outageOver() {}
    function _stationPlays() {}
    function castMaster() { return 0 }
    function _castSetVolume(v) {}
    function _mprisQueueWrite() {}
    function recStop() { recording = false }
    property var _healTried: ({})
    property var _bitrateCache: ({})
    property int replays: 0
    QtObject { id: logoBook; function forgive(address) {} }
    function _autoSelectBitrate(s, done) {}
    function _orderSubject() { return {} }
    function _replayOrder() { replays++ }
    function isPlaying() { return playMusic.playbackState === MediaPlayer.PlayingState }
    QtObject {
        id: playMusic
        property string source: ""
        property int playbackState: MediaPlayer.StoppedState
        property int mediaStatus: MediaPlayer.BufferedMedia
        readonly property bool playing: playbackState === MediaPlayer.PlayingState
        property real position: 0
        property int loops: 1
        property real duration: 0
        // A slow source: Play leaves the player stopped and loading until opened().
        property bool slow: false
        property bool opening: false
        function play() {
            if (source === "") return
            if (slow) { opening = true; mediaStatus = MediaPlayer.LoadingMedia }
            else playbackState = MediaPlayer.PlayingState
        }
        function opened() {
            if (!opening || source === "") return
            opening = false; mediaStatus = MediaPlayer.BufferedMedia; playbackState = MediaPlayer.PlayingState
        }
        function pause() { playbackState = MediaPlayer.PausedState }
        function stop() { opening = false; playbackState = MediaPlayer.StoppedState }
""" + edge_text + "\n" + status_text + """
    }
    QtObject {
        id: playMusicOutput
        property real volume: 0.6
""" + lift[0] + """
    }
""" + "\n".join(fades) + """
    component Clock: QtObject {
        property int interval: 0
        property bool running: false
        property int restarts: 0
        property string fallbackUrl: ""
        function stop() { running = false }
        function start() { running = true }
        function restart() { running = true; restarts++ }
    }
    Clock { id: connectWatchdog }
    Clock { id: stallTimer }
    Clock { id: healTimer }
    Clock { id: healRetryTimer }
    Clock { id: errorTimer }
    Clock { id: infoTimer }
    Clock { id: autoPlayingTimer }
    property var hitMixClock: ({tap: false, options: function() { return "" }})
    property var alarmEngine: ({standDown: function() {}})
    property var streamKind: ({start: function() { return root.ogg }, proven: function() { return false },
                               rescued: function() { root.rescues++ }})
    TimeshiftEngine { id: timeshift; app: root; cfg: root.cfg; slideOff: true }
""" + "\n".join(_own(main)) + "\n" + (overtaken[0] if overtaken else "") + """
    function answer(word, out) {
        var hit = execLog.filter(function(c) { return c.indexOf(word) === 0 })
        timeshift.handleExec(hit[hit.length - 1], out, Date.now(), 0)
    }
    // A FLAC station from its row to sound: the start arms the relay, the
    // address is written, the tap answers and the player is sent to it.
    function listen(port) {
        startWithFade({name: "Gold", hostname: flac})
        answer(": TS_URL;", "__TS_URL_OK__"); answer(": TS_SRV;", "__TS_SRV_UP__ port=" + (port || 34567))
        verify(isPlaying()); verify(tsOnPausableTap)
    }
    readonly property string hls: "https://radio.example/live.m3u8"
    function listenHls() {
        ogg = false
        startWithFade({name: "Live", hostname: hls})
        answer(": TS_URL;", "__TS_URL_OK__"); answer(": TS_SRV;", "__TS_SRV_UP__ port=34567")
        verify(isPlaying()); verify(tsOnPausableTap); verify(timeshift.hlsRelay)
    }
    // The tap ends a part's body: the player is no longer playing, and says
    // EndOfMedia in the same breath, which main.qml hands to the engine.
    function songBoundary(position) {
        timeshift.srvPortPath = named
        playMusic.stop()
        return timeshift.relayPlaybackFell(Date.now(), position || 0)
    }
    function init() {
        _castTargets = []; _casting = false; _castCurrentUrl = ""; _castRow = null; _castLocalPlay = false
        sleepTimer.stop(); _sleepDeadlineMs = 0; _volumeOverridePct = -1
        playMusic.slow = false; playMusic.duration = 0; nextEpisode = ""
        _podPlayingKey = ""; _podPlayingUrl = ""; _currentEpisodeFeed = ""
        _tsSessionOver(); playMusic.stop(); playMusic.source = ""
        sleepFadeAnimation.stop(); fadeInAnimation.stop(); fadeOutAnimation.stop(); volumePersistTimer.stop()
        cfg.fadeEnabled = false; cfg.fadeDuration = 0; _ownMuted = false; _pausedFile = null; _tsPaused = false
        timeshift.liveTitleSeen()                           // the header's keep over a return to live outlasts a disarm
        timeshift._relayBirthDeathUrl = ""; timeshift._relayRestarts = 0; timeshift._relayCarried = ({})
        timeshift._silentTapUrl = ""
        execLog = []; isError = false; _friendlyError = ""; _previewUrl = ""; _wantsPlaying = true
        cfg.timeshiftEnabled = true; recording = false; recordingEngine = recorder("")
        ogg = true; metadata = ""; view = 0; playMusicOutput.volume = 0.6; retried = []
        _pendingUserVolumePct = -1; _volumeBeforeSleepFade = -1; currentStation = "Gold"; cfg.defaultVolume = 60
        relayRescue.stop(); rescues = 0; playMusic.position = 0; playMusic.mediaStatus = MediaPlayer.BufferedMedia
        bell.standDown(); lastPlay = 0; _lookingUp = ""; _stationNameByHost = ({})
        stationsModel.clear(); stationsModel.append({name: "Gold", hostname: flac, active: true})
        for (const clock of [connectWatchdog, stallTimer, healTimer, healRetryTimer,
                             errorTimer, infoTimer, autoPlayingTimer]) {
            clock.running = false; clock.restarts = 0
        }
        netResumeTimer.stop(); netResumeTimer.interval = 3000
        bitrateFallbackTimer.stop(); bitrateFallbackTimer.fallbackUrl = ""
        _currentOrigUrl = ""; replays = 0; playlistReply = null; heard = ""
        _previewAskedSeq = -1; _castLocalPlay = false
        directory = null; _previewSaveUrl = ""; _previewRawUrl = ""; _previewUuid = ""; _lastAudition = null
    }

    // ── The listener's presses ───────────────────────────────────────────
    // A row click, the big button (PlayPause) or the desk's Play. A start
    // goes through the address lookup, answered here at once.
    function press(how) {
        playlistReply = null
        if (how === "row") refreshServer(0)
        else transport(how)
        if (playlistReply) playlistReply(stationsModel.get(0).hostname)
    }
    // The newest arm's answers. A press that stopped the radio asked for no tap.
    function tapUp(port) {
        answer(": TS_URL;", "__TS_URL_OK__")
        if (execLog.some(function(c) { return c.indexOf(": TS_SRV;") === 0 }))
            answer(": TS_SRV;", "__TS_SRV_UP__ port=" + port)
    }

    // A station on the relay with a minute of it in the buffer, the pause
    // buffer on or off, and the kind of stream it has been heard to send.
    function onRelay(url, kind, buffer) {
        cfg.timeshiftEnabled = buffer; heard = kind; stationsModel.setProperty(0, "hostname", url)
        press("row"); tapUp(34567); verify(isPlaying()); verify(tsOnPausableTap)
        timeshift.bufStartMs = Date.now() - 60000; playMusic.position = 30000; timeshift.parkable = true
    }
    // With the pause buffer off a Vorbis or Opus station is on the relay only
    // so that it does not fall silent at each song. Its button stays the Stop
    // it was, and the next Play is the broadcast.
    function test_a_station_relayed_for_its_songs_keeps_its_stop_data() {
        return [{tag: "the big button", how: "PlayPause"}, {tag: "the desk's Pause", how: "Pause"}]
    }
    function test_a_station_relayed_for_its_songs_keeps_its_stop(data) {
        onRelay("http://s1.radio.ee:8000/rock", "ogg", false)
        compare(bigFace, "stop", "the button offers a pause nobody asked a buffer for")
        transport(data.how)
        verify(!isPlaying() && !_tsPaused, "the station was set down for later")
        execLog = []
        press("Play"); tapUp(40000)
        verify(isPlaying(), "Play does not bring the station back")
        compare(playMusic.source, timeshift.relayUrl, "and it is not the broadcast")
        compare(timeshift.relayUrl, "http://127.0.0.1:40000/")
    }

    // Everything else on the relay had its pause before and keeps it.
    function test_a_relay_that_had_a_pause_keeps_it_data() {
        return [{tag: "Ogg FLAC", url: flac, kind: "ogg-flac", buffer: false},
                {tag: "the buffer on", url: "http://s1.radio.ee:8000/rock", kind: "ogg", buffer: true},
                {tag: "an .ogg address", url: "http://s1.radio.ee:8000/rock.ogg", kind: "ogg", buffer: false}]
    }
    function test_a_relay_that_had_a_pause_keeps_it(data) {
        onRelay(data.url, data.kind, data.buffer)
        compare(bigFace, "pause")
        transport("PlayPause")
        verify(_tsPaused, "the pause was taken away")
    }

    // onErrorOccurred on the tap, as main.qml writes it.
    function tapFell() { """ + fell[0] + """ }

    // A listener behind live pauses where they stand, and then the tap dies.
    // The new tap came up playing over the pause.
    function test_a_pause_behind_live_holds_when_the_tap_dies_data() {
        return [{tag: "the writer lives", dead: false}, {tag: "the writer went first", dead: true}]
    }
    function test_a_pause_behind_live_holds_when_the_tap_dies(data) {
        behindLive()
        transport("PlayPause")
        compare(playMusic.playbackState, MediaPlayer.PausedState)
        if (data.dead) answer(": TS_RUN;", "__TS_EXIT__ rc=0 bytes=900000")
        execLog = []
        tapFell()
        if (execLog.some(function(c) { return c.indexOf(": TS_URL;") === 0 })) tapUp(40000)
        verify(!isPlaying(), "the radio came back over the listener's pause")
        transport("Play")
        verify(isPlaying(), "Play does not bring the station back")
        compare(playMusic.source, "file://" + timeshift.bufPath, "and it is not where the listener stopped")
    }

    // An audition on the relay, its tap falls, and the sleep timer ends in
    // the third of a second before the new one answers.
    function test_an_audition_in_the_gap_is_silenced_by_the_sleep_timer_data() {
        return [{tag: "the first tap", first: true}, {tag: "a tap after a fall", first: false}]
    }
    function test_an_audition_in_the_gap_is_silenced_by_the_sleep_timer(data) {
        _previewUrl = flac; _wantsPlaying = false
        startWithFade({name: "Heard", hostname: flac})
        if (!data.first) {
            tapUp(34567); verify(isPlaying())
            execLog = []; playMusic.stop()
            tapFell()
        }
        const asked = execLog.filter(function(c) { return c.indexOf(": TS_URL;") === 0 })
        _sleepDeadlineMs = Date.now() - 1
        sleepTimer.triggered()
        // The answers of the arm under way still come.
        const seq = asked[asked.length - 1].match(/# (\\d+)$/)[1]
        timeshift.handleExec(": TS_URL; true # " + seq, "__TS_URL_OK__", Date.now(), 0)
        timeshift.handleExec(": TS_SRV; true # " + seq, "__TS_SRV_UP__ port=40000", Date.now(), 0)
        verify(!isPlaying(), "the audition sounds after the sleep timer's end")
    }

    // The relay breaks and the engine starts it over: on the broadcast when
    // the tap's body ends or the disk is full, behind live when the buffer
    // file has been played out. In the third of a second until the new tap
    // answers, a press is a Play. It was read as the row's own Stop, and
    // nothing came back.
    function test_a_press_while_the_relay_starts_over_is_a_play_data() {
        const rows = []
        for (const how of ["row", "PlayPause", "Play"])
            for (const fall of ["tap", "buffer file", "full disk"]) rows.push({tag: how + ", " + fall, how: how, fall: fall})
        return rows
    }
    function test_a_press_while_the_relay_starts_over_is_a_play(data) {
        press("row"); tapUp(34567); verify(isPlaying())
        if (data.fall === "tap") {
            playMusic.stop()
            verify(timeshift.relayPlaybackFell(Date.now(), 5000))
        } else if (data.fall === "full disk") {
            answer(": TS_RUN;", "__TS_LOW_DISK__\\n__TS_EXIT__ rc=255 bytes=90000000")
            playMusic.stop()
        } else {
            timeshift.bufStartMs = Date.now() - 600000; playMusic.position = 300000
            verify(timeshiftPause()); verify(timeshiftResume()); horizon()
            answer(": TS_RUN;", "__TS_EXIT__ rc=0 bytes=900000")
            playMusic.stop()
            verify(timeshift.playerEndOfMedia(timeshift._captured(Date.now()), Date.now()))
            verify(!timeshift.shifted)
        }
        compare(bigFace, "play")
        press(data.how)
        tapUp(40000)
        verify(_wantsPlaying, "the press dropped the order")
        verify(isPlaying(), "the station did not come back")
        compare(playMusic.source, "http://127.0.0.1:40000/")
    }

    // Two presses before the first sound, a key repeating or a double click
    // on the big button. Only the row's click is a Stop.
    function test_a_second_press_before_the_first_sound_leaves_the_station_coming_data() {
        return [{tag: "big button", how: "PlayPause"}, {tag: "Play key", how: "Play"}, {tag: "row", how: "row"}]
    }
    function test_a_second_press_before_the_first_sound_leaves_the_station_coming(data) {
        press(data.how)
        compare(timeshift.waitingForTap, true)
        press(data.how)
        tapUp(34567)
        const on = data.how !== "row"
        compare(_wantsPlaying, on, "two quick presses on the button or the key turn the radio off")
        compare(isPlaying(), on)
    }

    // A station that gives no byte: the tap ends the body with nothing in it,
    // and the station is played off its own address, with its 15 s guard.
    function test_an_empty_tap_hands_the_station_to_the_direct_road() {
        press("row"); tapUp(34567)
        timeshift.srvPortPath = emptied
        connectWatchdog.restarts = 0
        playMusic.stop()
        verify(timeshift.relayPlaybackFell(Date.now(), 0))
        compare(playMusic.source, flac)
        verify(isPlaying()); verify(!timeshift.relay)
        compare(connectWatchdog.restarts, 1, "nothing guards the direct connection")
    }

    // The network came back less than three seconds ago and its own restart
    // is still waiting. The listener's Play must not be overtaken by it: the
    // restart started the station as muted as the listener had left it.
    function test_the_listeners_play_is_not_overtaken_by_the_networks_restart() {
        netResumeTimer.interval = 40; netResumeTimer.restart()
        refreshServer(0)                                  // the playlist is still being unwrapped
        verify(!netResumeTimer.running, "the restart still waits, and the playlist may answer before it is due")
        wait(200)
        compare(replays, 0, "the network's restart ran over the listener's Play")
    }

    function initTestCase() {
        compare(relayRescue.interval, 6000)
        relayRescue.interval = 400
    }

    function directStart() {
        ogg = false
        startWithFade({name: "A", hostname: "http://radio.example/a.mp3"})
        verify(relayRescue.running)
    }

    function test_a_slow_start_is_not_a_frozen_player() {
        directStart()
        // The first frames arrive near the original deadline. The player
        // keeps advancing but has played less than 1.5 s at that deadline.
        wait(240)
        for (let ms = 100; ms <= 900; ms += 100) {
            playMusic.position = ms
            wait(50)
        }
        compare(rescues, 0)
        verify(!timeshift.relay)
        playMusic.position = 1500
        verify(!relayRescue.running)
    }

    function test_dismissing_a_failed_station_leaves_the_recording_alone() {
        recording = true
        stopWithFade(true)
        verify(recording)
        stopWithFade()
        verify(!recording)
    }

    // A station with no buffer behind it, so its Pause is a stop, with an instant recording running.
    function recordLive(address) {
        cfg.timeshiftEnabled = false
        ogg = false
        startWithFade({name: "A", hostname: address})
        verify(isPlaying())
        recording = true
        recordingEngine = recorder(address)
    }

    function test_an_audition_leaves_the_instant_recording_running() {
        recordLive("http://radio.example/a.mp3")
        audition.trigger()
        verify(!isPlaying(), "the station plays on under the audition")
        verify(recording, "the audition ended the recording")
    }

    function test_the_same_station_coming_back_keeps_the_recording() {
        recordLive("http://radio.example/a.mp3")
        audition.trigger()
        startWithFade({name: "A", hostname: "http://radio.example/a.mp3"})
        verify(isPlaying())
        verify(recording, "the station coming back ended the recording")
        startWithFade({name: "B", hostname: "http://radio.example/b.mp3"})
        verify(!recording, "another station ends it")
    }

    function test_the_listeners_own_words_still_end_the_recording_data() {
        return [{tag: "Pause", word: "Pause"}, {tag: "Stop", word: "Stop"}, {tag: "PlayPause", word: "PlayPause"}]
    }
    function test_the_listeners_own_words_still_end_the_recording(data) {
        recordLive("http://radio.example/a.mp3")
        transport(data.word)
        verify(!isPlaying())
        verify(!recording)
    }

    function test_an_audition_parks_a_buffered_station_and_the_recording_runs_on() {
        listen()
        timeshift.bufStartMs = Date.now() - 30000; playMusic.position = 29000
        recording = true
        audition.trigger()
        verify(_tsPaused, "the buffered station was not parked")
        verify(recording)
    }

    function test_a_frozen_start_is_rescued_data() {
        return [{tag: "no frames", position: 0}, {tag: "first frames only", position: 278}]
    }

    function test_a_frozen_start_is_rescued(data) {
        directStart()
        playMusic.position = data.position
        tryCompare(root, "rescues", 1, 1500)
        verify(timeshift.relay)
        verify(!relayRescue.running)
    }

    function test_the_connection_can_outlast_the_rescue_interval() {
        directStart()
        playMusic.stop(); playMusic.mediaStatus = MediaPlayer.LoadingMedia
        wait(640)
        compare(rescues, 0)
        playMusic.mediaStatus = MediaPlayer.BufferedMedia; playMusic.play()
        wait(240)
        compare(rescues, 0)
        tryCompare(root, "rescues", 1, 1500)
    }

    function test_the_rescue_does_not_extend_a_connection_timeout() {
        directStart()
        wait(240)
        playMusic.stop(); playMusic.mediaStatus = MediaPlayer.LoadingMedia
        connectWatchdog.stop()
        wait(240)
        verify(!relayRescue.running)
        playMusic.play(); playMusic.position = 278
        verify(!relayRescue.running)
        compare(rescues, 0)
    }

    function test_the_previous_stream_is_not_rescued_while_a_playlist_opens() {
        directStart()
        playMusic.position = 278
        connectWatchdog.stop()
        _playStation({name: "B", hostname: "http://radio.example/b.pls"}, true)
        verify(playlistReply !== null)
        wait(500)
        compare(rescues, 0)
        verify(!timeshift.relay)
        playlistReply("http://radio.example/b.mp3")
        compare(playMusic.source, "http://radio.example/b.mp3")
        verify(relayRescue.running)
    }

    function test_the_address_being_looked_up_is_known_until_it_answers() {
        directStart()
        _playStation({name: "B", hostname: "http://radio.example/b.pls"}, true)
        compare(_lookingUp, "http://radio.example/b.pls")
        compare(_currentOrigUrl !== _lookingUp, true, "the previous station is still the one held")
        playlistReply("http://radio.example/b.mp3")
        compare(_currentOrigUrl, "http://radio.example/b.pls")
        compare(_lookingUp, "")
    }

    function row(name, address) { return {name: name, hostname: address, active: true} }
    // Apply on the settings page, as its write reaches the applet.
    function apply(rows) { cfg.servers = JSON.stringify(rows); onServersChanged() }

    // Play on a playlist station, then something newer while it is still opening.
    // What was being looked up must not come back, as sound or as the station Apply keeps.
    function test_an_overtaken_lookup_names_nobody_data() {
        return [
            {tag: "stopped, then the alarm", stop: true, kept: true},
            {tag: "stopped, then the alarm, its row deleted", stop: true, kept: false},
            {tag: "the alarm over it", stop: false, kept: true},
            {tag: "the alarm over it, its row deleted", stop: false, kept: false}
        ]
    }
    function test_an_overtaken_lookup_names_nobody(data) {
        ogg = false; cfg.timeshiftEnabled = false
        const slow = "http://radio.example/a.pls", wake = "http://radio.example/b.mp3"
        cfg.servers = JSON.stringify([row("A", slow), row("B", wake)])
        reloadStationsModel(true)
        _playStation(stationsModel.get(0), true)
        const opened = playlistReply
        if (data.stop) stopWithFade()
        bell._alarmFire({station: "B", url: wake, favicon: "", volumePct: 40})
        tryCompare(root, "lastPlay", 1)   // the alarm marks its row a turn later
        opened("http://radio.example/a.mp3")
        compare(playMusic.source, wake, "the station looked up earlier took the alarm's place")
        apply(data.kept ? [row("A", slow), row("B", wake)] : [row("B", wake)])
        verify(isPlaying(), "Apply silenced the wake-up")
        compare(currentStation, "B")
        compare(stationsModel.get(lastPlay).name, "B")
    }

    // The popup's star rewrites the list under a station that is parked on its tap. The stop
    // takes the player off the tap, and Play brings the listener back to where they stopped.
    function test_a_parked_station_comes_back_after_the_list_is_rewritten_data() {
        return [{tag: "FLAC", hls: false}, {tag: "HLS", hls: true}]
    }
    function test_a_parked_station_comes_back_after_the_list_is_rewritten(data) {
        const address = data.hls ? hls : flac
        cfg.servers = JSON.stringify([row("Gold", address)])
        reloadStationsModel(true)
        if (data.hls) listenHls(); else listen()
        _currentOrigUrl = address; lastPlay = 0
        timeshift.bufStartMs = Date.now() - 60000; playMusic.position = 30000; timeshift.parkable = true
        transport("Pause")
        verify(_tsPaused); compare(playMusic.playbackState, MediaPlayer.PausedState)
        _popupWrite = true
        apply([row("Gold", address), row("New", "http://n.example/live")])
        _popupWrite = false
        compare(playMusic.playbackState, MediaPlayer.StoppedState)
        compare(playMusic.source, "", "the player was stopped and still holds the tap")
        verify(_tsPaused); verify(timeshift.active)
        transport("Play")
        verify(isPlaying(), "the parked station is gone")
        compare(playMusic.source, "file://" + timeshift.bufPath)
        compare(_tsPendingSeekMs, 30000)
    }

    // A silent address is left after fifteen seconds, for there are other doors to try. A retry
    // comes when those have been tried, and a server that is slow to answer has a chance there.
    // A silent tap is left as early as before: the start after it is the direct player's.
    function test_how_long_an_address_is_waited_for_data() {
        const saved = "http://radio.example/slow.mp3"
        return [
            {tag: "the first try", tries: 0, least: 12, most: 15},
            {tag: "a retry of the saved address", tries: 1, least: 25, most: 30},
            {tag: "every later one", tries: 5, least: 25, most: 30},
            {tag: "a retry over an HLS tap", tries: 1, address: hls, least: 12, most: 15},
            {tag: "the direct start after a silent tap", tries: 1, address: hls, silent: true, least: 25, most: 30},
            {tag: "a replacement on trial", tries: 1, trial: saved, least: 12, most: 15},
            {tag: "a search result", tries: 0, preview: saved, least: 6, most: 8},
            {tag: "a search result after an outage", tries: 2, preview: saved, least: 6, most: 8}
        ]
    }
    function test_how_long_an_address_is_waited_for(data) {
        ogg = false
        _healRetryAttempts = data.tries
        _healPendingUrl = data.trial || ""; _previewUrl = data.preview || ""
        if (data.silent) timeshift._silentTapUrl = data.address
        startWithFade({name: "Slow", hostname: data.address || "http://radio.example/slow.mp3"})
        compare(timeshift.waitingForTap, data.address !== undefined && !data.silent)
        _healRetryAttempts = 0; _healPendingUrl = ""; _previewUrl = ""
        verify(connectWatchdog.running, "nothing ends a connection that never answers")
        const waits = "the address is given up after " + connectWatchdog.interval + " ms"
        verify(connectWatchdog.interval >= data.least * 1000, waits)
        verify(connectWatchdog.interval <= data.most * 1000, waits)
    }

    function test_a_player_already_past_startup_when_armed_is_left_alone() {
        playMusic.position = 1500
        directStart()
        tryCompare(relayRescue, "running", false, 1000)
        compare(rescues, 0)
    }

    function test_a_listener_who_ran_out_of_buffer_has_the_order_back() {
        listen()
        timeshift.bufStartMs = Date.now() - 600000; playMusic.position = 300000
        verify(timeshiftPause()); verify(!_wantsPlaying)
        verify(timeshiftResume()); verify(timeshift.shifted); verify(!_wantsPlaying)
        // The writer's window is full and the tap has nothing left to send.
        answer(": TS_RUN;", "__TS_EXIT__ rc=0 bytes=8441039")
        timeshift.srvPortPath = "/nonexistent/none"
        playMusic.stop()
        verify(timeshift.relayPlaybackFell(Date.now(), 5000))
        verify(_wantsPlaying, "back on the broadcast with nobody's order")
        answer(": TS_URL;", "__TS_URL_OK__"); answer(": TS_SRV;", "__TS_SRV_UP__ port=40000")
        verify(isPlaying()); compare(playMusic.source, "http://127.0.0.1:40000/")
        verify(songBoundary(), "the next song ends the station")
        compare(playMusic.source, "http://127.0.0.1:40000/?chain=1"); verify(isPlaying())
    }

    function test_a_start_or_a_stop_ends_a_full_stations_refusal() {
        ogg = false
        startWithFade({name: "A", hostname: "http://radio.example/a.mp3"})
        tsStationFull()
        verify(isError); verify(!errorTimer.running)        // the refusal is shown until something else is asked for
        startWithFade({name: "B", hostname: "http://radio.example/b.mp3"})
        verify(isPlaying())
        compare(isError, false, "a healthy start still counts as an error")
        tsStationFull()
        verify(isError)
        stopWithFade()
        compare(isError, false, "a stop leaves the refusal standing")
        verify(!errorTimer.running)
    }

    function test_a_mute_holds_across_a_song_boundary() {
        listen()
        setUserVolume(0)
        volumePersistTimer.triggered()                      // a second on: zero is never the saved level
        volumePersistTimer.stop()
        compare(playMusicOutput.volume, 0)
        verify(songBoundary())
        verify(isPlaying()); compare(playMusic.source, "http://127.0.0.1:34567/?chain=1")
        compare(playMusicOutput.volume, 0, "the next song brings the sound back")
    }

    function test_a_sleep_fade_runs_on_across_a_song_boundary() {
        listen()
        _volumeBeforeSleepFade = 0.6
        sleepFadeAnimation.from = 0.6; sleepFadeAnimation.restart()
        verify(songBoundary())
        verify(sleepFadeAnimation.running, "the next song stops the fade and puts the level back")
        compare(_volumeBeforeSleepFade, 0.6)
    }

    function test_the_end_of_a_part_is_not_a_stop_and_a_start() {
        listen()
        compare(autoPlayingTimer.restarts, 1)               // a station that starts arms the jump to Playing
        metadata = "Artist - Song\\t"
        timeshift.srvPortPath = named
        playMusic.stop()                                    // the part's body has ended
        compare(metadata, "Artist - Song\\t", "the end of a part wipes title and cover")
        verify(timeshift.relayPlaybackFell(Date.now(), 0))
        verify(isPlaying())
        wait(20)
        compare(metadata, "Artist - Song\\t")
        compare(autoPlayingTimer.restarts, 1, "the next part arms the jump to the Playing page again")
        // A stop is still a stop, and the start after it a start.
        stopWithFade()
        compare(metadata, "")
        listen()
        compare(autoPlayingTimer.restarts, 2)
    }

    function test_a_stop_in_a_parts_last_seconds_still_clears_the_header() {
        // The tap has named the next part and the player still has seconds
        // of the old one to play: a station switch in there stops it too.
        listen()
        metadata = "Artist - Song\\t"
        timeshift.srvPortPath = named
        ogg = false
        startWithFade({name: "B", hostname: "http://radio.example/b.mp3"})
        tryCompare(root, "metadata", "")
    }

    function test_live_from_a_park_is_a_return_to_the_broadcast_data() {
        return [{tag: "saved station", preview: "", order: true}, {tag: "audition", preview: flac, order: false}]
    }

    function test_live_from_a_park_is_a_return_to_the_broadcast(data) {
        listen()
        _previewUrl = data.preview
        timeshift.bufStartMs = Date.now() - 30000; playMusic.position = 29000
        verify(timeshiftPause()); verify(_tsPaused)
        compare(playMusic.playbackState, MediaPlayer.PausedState)
        timeshiftBackToLive()                               // the pill: "Paused · 0:01 behind live"
        verify(!_tsPaused, "the park outlives the listener's Live")
        compare(_wantsPlaying, data.order)
        answer(": TS_URL;", "__TS_URL_OK__"); answer(": TS_SRV;", "__TS_SRV_UP__ port=40000")
        verify(isPlaying(), "the fresh tap answered and nothing plays")
        compare(playMusic.source, "http://127.0.0.1:40000/")
    }

    function test_live_pressed_with_nothing_parked_changes_nothing() {
        listen()
        _wantsPlaying = false; _tsPaused = true             // a park the engine holds no place for
        timeshift.shiftPosMs = -1
        var commands = execLog.length
        timeshiftBackToLive()
        verify(_tsPaused); verify(!_wantsPlaying)
        compare(execLog.length, commands)
    }

    // Behind live on a single buffer file the player comes to the end it
    // knew of when it opened the file, and the engine opens the file again
    // further on. Nobody pressed anything there.
    function behindLive() {
        listen()
        timeshift.bufStartMs = Date.now() - 600000; playMusic.position = 300000
        verify(timeshiftPause()); verify(timeshiftResume()); verify(timeshift.shifted); verify(isPlaying())
    }
    function horizon() {
        playMusic.stop()
        verify(timeshift.playerEndOfMedia(310000, Date.now()), "the buffer was not opened again")
        verify(isPlaying()); verify(timeshift.shifted)
        compare(playMusic.source.indexOf("file:///home/x/.cache/onair/timeshift/"), 0)
    }

    function test_a_mute_holds_where_the_buffer_is_opened_again() {
        behindLive()
        setUserVolume(0)
        volumePersistTimer.triggered()                      // a second on: zero is never the saved level
        volumePersistTimer.stop()
        compare(playMusicOutput.volume, 0)
        horizon()
        compare(playMusicOutput.volume, 0, "opening the buffer again brings the sound back")
    }

    function test_a_sleep_fade_runs_on_where_the_buffer_is_opened_again() {
        behindLive()
        _volumeBeforeSleepFade = 0.6
        sleepFadeAnimation.from = 0.6; sleepFadeAnimation.restart()
        horizon()
        verify(sleepFadeAnimation.running, "opening the buffer again stops the fade and puts the level back")
        compare(_volumeBeforeSleepFade, 0.6)
    }

    function test_a_listener_behind_live_is_not_polled_at_a_song_boundary() {
        listen()
        timeshift.bufStartMs = Date.now() - 600000; playMusic.position = 300000
        verify(timeshiftPause()); verify(timeshiftResume())
        verify(timeshift.shifted); verify(isPlaying()); verify(!infoTimer.running)
        verify(songBoundary(180000))
        verify(isPlaying())
        verify(!infoTimer.running, "the title poll, which reads the live edge, runs for a listener behind live")
        // On the broadcast the same boundary brings the poll back.
        init(); listen()
        verify(songBoundary()); verify(!timeshift.shifted)
        verify(infoTimer.running)
    }

    // ── An arm that fails after the tap has ended ────────────────────────
    // The player is at its end and the engine arms a new writer and tap.
    // Nothing else knocks on the station from here, so whatever that arm
    // fails with, the listener is owed the direct stream. Measured with a
    // FLAC station away for a minute and a half: one request to it after the
    // fall, and silence until the listener pressed Play again.
    function fallenTap() {
        listen(); execLog = []
        playMusic.stop()
        verify(timeshift.relayPlaybackFell(Date.now(), 5000))
    }
    function goneDirect() {
        compare(playMusic.source, flac, "the station is left alone with nobody to try it again")
        verify(isPlaying())
    }

    function test_an_arm_that_fails_on_a_fallen_tap_goes_direct_data() {
        return [
            {tag: "writer gone before the tap answers",
             answers: [[": TS_URL;", "__TS_URL_OK__"], [": TS_RUN;", "__TS_EXIT__ rc=22 bytes=0"]]},
            {tag: "address not written", answers: [[": TS_URL;", "__TS_URL_FAIL__"]]},
            {tag: "tap down twice",
             answers: [[": TS_URL;", "__TS_URL_OK__"], [": TS_SRV;", "__TS_SRV_DOWN__"], [": TS_SRV;", "__TS_SRV_DOWN__"]]}
        ]
    }
    function test_an_arm_that_fails_on_a_fallen_tap_goes_direct(data) {
        fallenTap()
        for (const [word, out] of data.answers) answer(word, out)
        goneDirect()
    }

    function test_a_full_station_after_a_fallen_tap_is_said_and_retried() {
        fallenTap()
        answer(": TS_URL;", "__TS_URL_OK__")
        answer(": TS_RUN;", "__TS_EXIT__ rc=8 bytes=0\n__TS_STATION_BUSY__")
        verify(isError, "a full station is left as plain silence")
        verify(_friendlyError.indexOf("full") >= 0)
    }

    // A FLAC station playing its stream gives way to the tap: the relay is armed for a start,
    // the stream let go (StreamKind's road), and the station's name is already on the header.
    function switchToTap() {
        ogg = false; _currentResolvedUrl = flac
        startWithFade({name: "Gold", hostname: flac})
        metadata = "Artist - Song\t"
        verify(timeshift.armRelay(flac, "Gold", Date.now(), true, true))
        tsReleaseDirect()
    }

    function test_the_name_stays_while_the_tap_takes_over_from_the_stream() {
        switchToTap()
        compare(metadata, "Artist - Song\t", "letting go of the stream took the name down")
        answer(": TS_URL;", "__TS_URL_OK__"); answer(": TS_SRV;", "__TS_SRV_UP__ port=34567")
        verify(isPlaying()); verify(tsOnPausableTap)
        compare(metadata, "Artist - Song\t")
    }

    function test_a_stop_while_the_tap_comes_up_takes_the_name_down() {
        switchToTap()
        stopWithFade()
        compare(metadata, "", "a stopped radio still shows a song")
    }

    function test_a_full_station_takes_the_kept_name_down() {
        switchToTap()
        answer(": TS_URL;", "__TS_URL_OK__")
        answer(": TS_RUN;", "__TS_EXIT__ rc=8 bytes=0\n__TS_STATION_BUSY__")
        verify(_friendlyError.indexOf("full") >= 0)
        compare(metadata, "")
    }

    function test_the_name_stays_as_a_dead_tap_gives_way_to_the_stream() {
        listen()
        metadata = "Artist - Song\t"
        // QMediaPlayer stops before it takes a new source.
        var follow = function() { playMusic.stop() }
        playMusic.sourceChanged.connect(follow)
        tsPlayDirect(flac)
        playMusic.sourceChanged.disconnect(follow)
        compare(metadata, "Artist - Song\t", "going back to the stream took the name down")
        compare(playMusic.source, flac)
    }

    function test_an_error_that_beats_the_players_stop_is_owed_the_same() {
        listen(); execLog = []
        verify(timeshift.relayPlaybackFell(Date.now(), 5000))   // onErrorOccurred: the player still says playing
        playMusic.stop()
        answer(": TS_URL;", "__TS_URL_OK__"); answer(": TS_RUN;", "__TS_EXIT__ rc=22 bytes=0")
        goneDirect()
    }

    function test_a_station_gone_while_a_listener_is_behind_live_is_tried_directly() {
        behindLive()                                            // paused and resumed: on the tap, behind the broadcast
        answer(": TS_RUN;", "__TS_EXIT__ rc=0 bytes=900000")     // the station closes, the buffer plays on
        execLog = []
        playMusic.stop()
        verify(timeshift.relayPlaybackFell(Date.now(), 15000))
        answer(": TS_URL;", "__TS_URL_OK__"); answer(": TS_RUN;", "__TS_EXIT__ rc=22 bytes=0")
        goneDirect()
    }

    function test_a_station_gone_as_the_buffer_file_ran_out_is_tried_directly() {
        behindLive()
        horizon()                                               // the player reads the buffer file now
        answer(": TS_RUN;", "__TS_EXIT__ rc=0 bytes=900000")
        execLog = []
        playMusic.stop()
        verify(timeshift.playerEndOfMedia(timeshift._captured(Date.now()), Date.now()))
        verify(!timeshift.shifted)
        answer(": TS_URL;", "__TS_URL_OK__"); answer(": TS_RUN;", "__TS_EXIT__ rc=22 bytes=0")
        goneDirect()
    }

    function test_a_stop_between_the_fall_and_the_failure_stays_quiet() {
        fallenTap()
        answer(": TS_URL;", "__TS_URL_OK__")
        stopWithFade()
        answer(": TS_RUN;", "__TS_EXIT__ rc=22 bytes=0")
        verify(!isPlaying(), "the radio starts over a Stop")
        compare(playMusic.source, "")
    }

    // ── A mute stands through a start nobody asked for ───────────────────
    // A muted radio that came back by itself came back at full level, at
    // night or in a meeting. Only the listener's own Play, or an alarm,
    // ends a mute.
    function mute() {
        setUserVolume(0)
        volumePersistTimer.triggered()                      // a second on: zero is never the saved level
        volumePersistTimer.stop()
        compare(playMusicOutput.volume, 0)
    }
    function stillMuted() {
        verify(isPlaying())
        compare(playMusicOutput.volume, 0, "the radio comes back at full level by itself")
        verify(_ownMuted)
    }
    function unmuted() {
        verify(isPlaying())
        compare(playMusicOutput.volume, 0.6, "a Play of the listener's own leaves the radio silent")
        verify(!_ownMuted)
    }
    readonly property var mp3: ({name: "A", hostname: "http://radio.example/a.mp3"})
    function mutedOnAir() { ogg = false; startWithFade(mp3); mute(); playMusic.stop() }

    function test_a_mute_holds_through_a_knock_data() {
        return [{tag: "no fade", fade: false}, {tag: "with a fade-in", fade: true}]
    }
    function test_a_mute_holds_through_a_knock(data) {
        mutedOnAir()                                        // the station closes
        cfg.fadeEnabled = data.fade
        fadeInAnimation.to = -1
        _playStation(mp3, true, true)                       // what _replayOrder does
        playlistReply(mp3.hostname)
        stillMuted()
        if (data.fade) compare(fadeInAnimation.to, 0, "the fade-in brings the sound back")
    }

    function test_a_mute_holds_when_a_dead_writer_sends_the_player_direct() {
        listen()
        mute()
        answer(": TS_RUN;", "__TS_EXIT__ rc=234 bytes=0")   // the engine takes the player back to the station
        compare(playMusic.source, flac)
        stillMuted()
    }

    function test_a_mute_holds_when_the_engine_goes_back_to_the_broadcast() {
        ogg = false; startWithFade(mp3)
        mute()
        tsPlayLive(mp3.hostname)                            // as the engine calls it, with nothing asked
        stillMuted()
    }

    // ── The sleep timer's last half minute ───────────────────────────────
    // A pause in the fade must put the level back: the timer's end forgets
    // where the fade began, and Play on a kept reader sets no level.
    function test_a_pause_in_the_sleep_fade_leaves_play_audible_data() {
        return [{tag: "on the broadcast", behind: false}, {tag: "behind live", behind: true}]
    }
    function test_a_pause_in_the_sleep_fade_leaves_play_audible(data) {
        if (data.behind) behindLive()
        else { listen(); timeshift.bufStartMs = Date.now() - 600000; playMusic.position = 300000 }
        _sleepDeadlineMs = Date.now() + 2000
        sleepTimer.triggered()                               // the fade begins
        tryVerify(function() { return playMusicOutput.volume < 0.5 })
        verify(timeshiftPause())
        compare(playMusicOutput.volume, 0.6, "the pause left the faded level")   // the last tick would put it back too
        _sleepDeadlineMs = Date.now() - 1
        sleepTimer.triggered()                               // the timer's last tick
        if (_tsPaused) verify(timeshiftResume()); else playMusic.play()
        verify(isPlaying())
        compare(playMusicOutput.volume, 0.6, "Play after the pause is silent")
    }

    function test_the_listeners_own_start_ends_a_mute_data() {
        return [{tag: "a station row"}, {tag: "Live"}, {tag: "Play on a park with no buffer left"}, {tag: "an alarm"}]
    }
    function test_the_listeners_own_start_ends_a_mute(data) {
        mutedOnAir()
        if (data.tag === "a station row") {
            _playStation(mp3, true); playlistReply(mp3.hostname)
        } else if (data.tag === "Live") {
            timeshift.shiftPosMs = 5000
            timeshiftBackToLive()
        } else if (data.tag === "Play on a park with no buffer left") {
            _tsPaused = true; timeshift.shiftPosMs = -1
            verify(!timeshiftResume())
        } else {
            startWithFade({name: "Wake-up", hostname: mp3.hostname, favicon: "", active: true})
        }
        unmuted()
    }
    // Two rows on one address: the devices are not sent the stream again, yet it is the second row they play.
    function test_the_devices_station_is_the_row_picked_last() {
        _castTargets = [{uuid: "speaker"}]; _casting = true
        _currentOrigUrl = mp3.hostname; _castCurrentUrl = mp3.hostname
        _castRow = {address: mp3.hostname, name: "A"}
        startWithFade({name: "B", hostname: mp3.hostname})
        compare(_castRow, {address: mp3.hostname, name: "B"})
    }

    // ── The listener's last gesture stands ───────────────────────────────
    // A step to zero while the step before it still waits to be saved puts
    // that level on file as the default, and the widget's own answer to the
    // write set the output back to it, mute and all.
    function test_a_step_to_zero_stays_data() {
        return [{tag: "stopped, at once", on: false, saved: false}, {tag: "stopped, after the save", on: false, saved: true},
                {tag: "on the air, at once", on: true, saved: false}]
    }
    function test_a_step_to_zero_stays(data) {
        if (data.on) { ogg = false; startWithFade(mp3) }
        cfg.defaultVolume = 10; playMusicOutput.volume = 0.1
        wheelStep(-0.05)
        if (data.saved) { volumePersistTimer.triggered(); volumePersistTimer.stop() }
        wheelStep(-0.05)
        verify(playMusicOutput.volume === 0, "the step to zero jumped back to " + playMusicOutput.volume)
        verify(_ownMuted, "the mute is gone")
    }

    function test_a_slider_taken_to_zero_stays_and_keeps_the_level_for_the_unmute() {
        setUserVolume(0.4); setUserVolume(0)
        verify(playMusicOutput.volume === 0); verify(_ownMuted)
        setUserVolume(targetVolume())
        compare(playMusicOutput.volume, 0.4)
    }

    function test_the_wheel_reaches_a_real_zero() {
        for (let notch = 0; notch < 12; notch++) wheelStep(-0.05)
        verify(playMusicOutput.volume === 0, "twelve notches from 60 % leave " + playMusicOutput.volume)
        verify(_ownMuted)
    }

    // ── A gesture during a fade ──────────────────────────────────────────
    function midFade() {
        tryVerify(function() { return playMusicOutput.volume > 0.05 && playMusicOutput.volume < 0.5 })
    }
    function fadingIn() {
        ogg = false; cfg.fadeEnabled = true; cfg.fadeDuration = 600
        startWithFade(mp3)
        midFade()
    }
    function fadingOut() {
        ogg = false; startWithFade(mp3)
        cfg.fadeEnabled = true; cfg.fadeDuration = 600
        stopWithFade()
        midFade()
    }
    function sleepFading() {
        ogg = false; startWithFade(mp3)
        _sleepDeadlineMs = Date.now() + 20000
        sleepTimer.triggered()
        tryVerify(function() { return playMusicOutput.volume < 0.599 })
    }
    function gestures() {
        return [{tag: "mute", level: 0}, {tag: "lower", level: 0.3}, {tag: "higher", level: 0.9}]
    }

    function test_a_level_named_during_the_fade_in_stands_data() { return gestures() }
    function test_a_level_named_during_the_fade_in_stands(data) {
        fadingIn()
        setUserVolume(data.level)
        wait(700)
        compare(playMusicOutput.volume, data.level, "the fade-in wrote over it")
        compare(_ownMuted, data.level === 0)
    }

    function test_a_notch_during_the_fade_in_counts_from_where_it_was_going() {
        fadingIn()
        wheelStep(0.05)
        wait(700)
        compare(_pendingUserVolumePct, 65, "the notch was counted from the faded level")
        compare(playMusicOutput.volume, 0.65)
    }

    function test_a_level_named_during_the_stop_fade_stands_data() { return gestures() }
    function test_a_level_named_during_the_stop_fade_stands(data) {
        fadingOut()
        setUserVolume(data.level)
        wait(100)
        compare(playMusicOutput.volume, data.level, "the stop's fade wrote over it")
        wait(700)
        compare(playMusicOutput.volume, data.level)
        compare(_ownMuted, data.level === 0)
        verify(!isPlaying(), "the stop was lost"); compare(playMusic.source, "")
    }

    function test_a_notch_during_the_stop_fade_counts_from_the_listeners_level() {
        fadingOut()
        wheelStep(0.05)
        compare(_pendingUserVolumePct, 65, "the notch was counted from the faded level")
    }

    function test_a_level_named_during_the_sleep_fade_stands_data() { return gestures() }
    function test_a_level_named_during_the_sleep_fade_stands(data) {
        sleepFading()
        setUserVolume(data.level)
        wait(200)
        compare(playMusicOutput.volume, data.level, "the sleep fade wrote over it")
        compare(_ownMuted, data.level === 0)
        sleepTimer.triggered()                              // the sleep timer's next second
        wait(300)
        if (data.level === 0) {
            verify(playMusicOutput.volume === 0); verify(_ownMuted)
        } else {
            verify(playMusicOutput.volume < data.level, "the sleep fade gave up")
            verify(playMusicOutput.volume > data.level * 0.9, "the sleep fade went back to the old level")
        }
        _sleepDeadlineMs = Date.now() - 1
        sleepTimer.triggered()                              // the last second still stops the radio
        verify(!isPlaying())
    }

    function test_an_unmute_during_the_sleep_fade_is_heard() {
        sleepFading()
        setUserVolume(0)
        sleepTimer.triggered()                              // a second on, with the radio muted
        wheelStep(0.05)
        wait(200)
        compare(playMusicOutput.volume, 0.05, "a fade from silence wrote over the unmute")
    }

    // ── The listener's own Play ends a mute on every road ────────────────
    function test_the_listeners_play_ends_a_mute_on_a_kept_player_data() {
        return [{tag: "parked at the live edge"}, {tag: "parked on an HLS relay"}, {tag: "paused behind live"},
                {tag: "a My Music file"}]
    }
    function test_the_listeners_play_ends_a_mute_on_a_kept_player(data) {
        if (data.tag === "parked at the live edge") {
            listen(); timeshift.bufStartMs = Date.now() - 600000; playMusic.position = 300000
        } else if (data.tag === "parked on an HLS relay") {
            listenHls(); timeshift.bufStartMs = Date.now() - 600000; playMusic.position = 300000
        } else if (data.tag === "paused behind live") {
            behindLive()
        } else {
            ogg = false; startWithFade({name: "Song", hostname: "file:///home/x/Music/a.mp3"})
        }
        mute()
        transport("PlayPause")
        verify(!isPlaying())
        transport("PlayPause")
        unmuted()
    }

    // With the pause buffer off an HLS station plays through the relay all the
    // same, and what the listener is offered stays what the direct stream offered.
    function test_an_hls_station_keeps_its_stop_without_the_buffer_data() {
        return [{tag: "the big button", word: "PlayPause", buffer: false},
                {tag: "the media key Pause", word: "Pause", buffer: false},
                {tag: "buffer on", word: "PlayPause", buffer: true}]
    }
    function test_an_hls_station_keeps_its_stop_without_the_buffer(data) {
        cfg.timeshiftEnabled = data.buffer
        listenHls()
        timeshift.bufStartMs = Date.now() - 600000; playMusic.position = 300000; timeshift.parkable = true
        compare(TransportLogic.face(_keyFacts, tsPauseAvailable), data.buffer ? "pause" : "stop")
        transport(data.word)
        verify(!isPlaying())
        compare(_tsPaused, data.buffer)
        compare(timeshift.relay, data.buffer)
        if (!data.buffer) compare(playMusic.source, "")
    }

    // The tap may never get a byte: a playlist that lists segments which are not
    // there, or a server that says nothing. The direct player gave up on that
    // after fifteen seconds, and so does the relay.
    function test_an_hls_tap_keeps_the_connect_deadline_data() {
        return [{tag: "buffer off", buffer: false}, {tag: "buffer on", buffer: true}]
    }
    function test_an_hls_tap_keeps_the_connect_deadline(data) {
        cfg.timeshiftEnabled = data.buffer
        listenHls()
        verify(connectWatchdog.running, "the tap has no deadline")
        connectWatchdog.stop()                       // the sound came
        verify(timeshift.relayPlaybackFell(Date.now(), 5000))
        answer(": TS_URL;", "__TS_URL_OK__"); answer(": TS_SRV;", "__TS_SRV_UP__ port=34600")
        verify(connectWatchdog.running, "the fresh tap has no deadline")
    }
    function test_a_flac_tap_has_no_connect_deadline() {
        listen()
        verify(!connectWatchdog.running)
    }
    // Nothing came, so the station goes down the road a dead one takes, named by
    // its own address, and the writer goes with it. Left up, it would fail later
    // and start the station again over whatever the heal road had chosen.
    function test_a_silent_hls_tap_takes_the_station_down_data() {
        return [{tag: "buffer off", buffer: false}, {tag: "buffer on", buffer: true}]
    }
    function test_a_silent_hls_tap_takes_the_station_down(data) {
        cfg.timeshiftEnabled = data.buffer
        listenHls()
        playMusic.mediaStatus = MediaPlayer.LoadingMedia
        playMusic.playbackState = MediaPlayer.StoppedState
        execLog = []
        _streamDied()
        compare(retried, [hls])
        compare(playMusic.source, "")
        verify(!timeshift.relay, "the writer was left running")
        verify(execLog.some(function(c) { return c.indexOf(": TS_STOP;") === 0 }))
        verify(healTimer.running)
    }

    // A writer that neither ends nor brings a byte may be the only one that
    // cannot read the station: the start after it is the direct player's.
    function test_the_start_after_a_silent_hls_tap_is_direct() {
        cfg.timeshiftEnabled = false
        listenHls()
        playMusic.mediaStatus = MediaPlayer.LoadingMedia
        playMusic.playbackState = MediaPlayer.StoppedState
        _streamDied()
        playMusic.mediaStatus = MediaPlayer.BufferedMedia
        startWithFade({name: "Live", hostname: hls})
        compare(playMusic.source, hls, "the relay is given the station again")
        verify(isPlaying()); verify(!timeshift.relay)
        startWithFade({name: "Live", hostname: hls})
        verify(timeshift.hlsRelay, "one silence kept the station off the relay")
    }

    function test_the_listeners_live_from_a_park_ends_a_mute() {
        listen(); mute()
        timeshift.bufStartMs = Date.now() - 30000; playMusic.position = 29000
        transport("PlayPause"); verify(_tsPaused)
        timeshiftBackToLive()
        answer(": TS_URL;", "__TS_URL_OK__"); answer(": TS_SRV;", "__TS_SRV_UP__ port=40000")
        unmuted()
    }

    // ── What ends before the sleep timer does ────────────────────────────
    // A My Music file, an episode or a stream handed to a device can stop
    // sounding inside the last thirty seconds. No Stop is left to put the
    // faded level back, and the next notch of the wheel saved what was left.
    function playFile() {
        ogg = false
        playLocalFile("file:///home/x/Music/a.mp3", "Song")
        verify(isPlaying()); verify(!_wantsPlaying)
    }
    function playEpisode() {
        playFile()
        _podPlayingKey = "ep1"; _podPlayingUrl = playMusic.source; _currentEpisodeFeed = "feed"
    }
    function dozeOff() {
        const level = playMusicOutput.volume
        startSleepTimer(20); sleepTimer.triggered()
        verify(sleepFadeAnimation.running)
        tryVerify(function() { return playMusicOutput.volume < level - 0.005 })
    }
    function lastTick(late) {
        _sleepDeadlineMs = Date.now() - 1 - (late || 0)
        sleepTimer.triggered()
        verify(!sleepTimer.running)
    }
    function playerEnds() { playMusic.stop(); playMusic.mediaStatus = MediaPlayer.EndOfMedia }
    // None of the reasons the timer's end has for a Stop.
    function nothingToStop() {
        verify(!isPlaying() && !_casting && !_wantsPlaying && !timeshift.waitingForTap && !timeshift.directOwed
               && !(_tsPaused && timeshift.slide))
    }
    function levelIs(level, why) { fuzzyCompare(playMusicOutput.volume, level, 0.001, why) }

    function test_what_ends_inside_the_sleep_fade_leaves_the_level_data() {
        return [{tag: "inside the fade"}, {tag: "inside the fade, fades on", fades: true},
                {tag: "the fade has run out", out: true}, {tag: "an hour late, after a suspend", late: 3600000},
                {tag: "an episode the server cut", cut: true}]
    }
    function test_what_ends_inside_the_sleep_fade_leaves_the_level(data) {
        if (data.fades) { cfg.fadeEnabled = true; cfg.fadeDuration = 400 }
        if (data.cut) {
            ogg = false; cfg.timeshiftEnabled = false
            startWithFade({name: "Episode", hostname: "http://radio.example/e.mp3"})
            _wantsPlaying = false; playMusic.duration = 600000; playMusic.position = 30000
            _podPlayingKey = "ep1"; _podPlayingUrl = playMusic.source; _currentEpisodeFeed = "feed"
        } else {
            playFile()
        }
        tryVerify(function() { return playMusicOutput.volume > 0.599 })
        dozeOff()
        if (data.out) sleepFadeAnimation.complete()
        playerEnds()
        compare(playMusic.source, "", "the player's end was not handled")
        nothingToStop()
        lastTick(data.late)
        levelIs(0.6, "the widget is left where the fade had it")
        compare(_volumeBeforeSleepFade, -1)
        wheelStep(0.05)
        compare(_pendingUserVolumePct, 65, "the notch after it counts from what the fade left")
    }

    function test_a_notch_in_the_sleep_fade_is_the_level_that_comes_back() {
        playFile(); dozeOff()
        wheelStep(0.05)
        compare(_pendingUserVolumePct, 65)
        tryVerify(function() { return playMusicOutput.volume < 0.595 })
        playerEnds(); nothingToStop()
        lastTick()
        levelIs(0.65, "the listener's last notch is not what came back")
    }

    function test_a_stream_handed_to_a_device_in_the_sleep_fade_leaves_the_level_data() {
        return [{tag: "the device takes over", here: false}, {tag: "this computer is unticked", here: true}]
    }
    function test_a_stream_handed_to_a_device_in_the_sleep_fade_leaves_the_level(data) {
        listen()
        if (data.here) {
            _castTargets = [{uuid: "tv"}]; _casting = true; _castLocalPlay = true
        }
        dozeOff()
        if (data.here) castToggleLocal()
        else castToggleDevice({uuid: "tv"})
        verify(_casting); verify(!isPlaying())
        lastTick()
        levelIs(0.6, "the widget is left where the fade had it")
    }

    function test_a_mute_at_the_sleep_timers_end_stays_over_silence_data() {
        return [{tag: "in the fade", out: false}, {tag: "after the fade has run out", out: true}]
    }
    function test_a_mute_at_the_sleep_timers_end_stays_over_silence(data) {
        playFile(); dozeOff()
        if (data.out) sleepFadeAnimation.complete()
        setUserVolume(0)
        playerEnds(); nothingToStop()
        lastTick()
        levelIs(0, "the timer's end lifted the listener's mute")
        verify(_ownMuted)
    }

    function test_the_sleep_timers_end_still_stops_a_muted_station_and_lifts_the_mute() {
        listen(); dozeOff()
        setUserVolume(0)
        lastTick()
        verify(!isPlaying())
        levelIs(0.6, "a Stop takes the mute off, the timer's like any other")
    }

    function test_cancelling_the_timer_brings_the_level_back_data() {
        return [{tag: "in the fade", out: false}, {tag: "after the fade has run out", out: true}]
    }
    function test_cancelling_the_timer_brings_the_level_back(data) {
        playFile(); dozeOff()
        if (data.out) sleepFadeAnimation.complete()
        cancelSleepTimer()
        verify(!sleepFadeAnimation.running)
        levelIs(0.6, "the cancelled timer leaves the widget silent")
        compare(_volumeBeforeSleepFade, -1)
    }

    function test_pause_and_play_in_the_sleep_fade_keep_the_level() {
        playFile(); dozeOff()
        transport("PlayPause")
        verify(!isPlaying())
        levelIs(0.6, "the pause left the faded level")
        transport("PlayPause")
        verify(isPlaying())
        levelIs(0.6, "Play came back faded")
    }

    function test_the_sleep_timers_end_raises_nothing_that_still_plays() {
        cfg.fadeEnabled = true; cfg.fadeDuration = 400
        listen()
        tryVerify(function() { return playMusicOutput.volume > 0.599 })
        dozeOff()
        const faded = playMusicOutput.volume
        let loudest = 0
        const hear = function() { if (isPlaying()) loudest = Math.max(loudest, playMusicOutput.volume) }
        playMusicOutput.volumeChanged.connect(hear)
        lastTick()
        tryVerify(function() { return !isPlaying() })
        playMusicOutput.volumeChanged.disconnect(hear)
        verify(loudest <= faded, "the level rose from " + faded + " to " + loudest)
        levelIs(0.6, "the stop left the faded level")
    }

    function test_the_sleep_timers_end_over_silence_changes_nothing() {
        playFile(); playerEnds()
        startSleepTimer(20); sleepTimer.triggered()
        playMusicOutput.volume = 0.4                        // any level the timer has no business with
        nothingToStop()
        lastTick()
        levelIs(0.4, "a timer that faded nothing set the level")
        compare(_volumeBeforeSleepFade, -1)
    }

    // ── Still opening at the last tick ───────────────────────────────────
    // A player that is loading is neither playing nor ordered to, and it sounds
    // a moment later at the listener's full level.
    function test_what_is_still_opening_at_the_timers_end_does_not_sound_data() {
        return [{tag: "a buffer file opened again"}, {tag: "an audition's new tap"},
                {tag: "a buffer file opened again, fades on", fades: true}]
    }
    function test_what_is_still_opening_at_the_timers_end_does_not_sound(data) {
        if (data.tag === "an audition's new tap") {
            _previewUrl = flac; _wantsPlaying = false
            listen()
            dozeOff()
            playMusic.stop()
            playMusic.slow = true
            tapFell()
            tapUp(40000)
        } else {
            behindLive()
            if (data.fades) {
                cfg.fadeEnabled = true; cfg.fadeDuration = 400
            }
            dozeOff()
            playMusic.stop()
            playMusic.slow = true
            verify(timeshift.playerEndOfMedia(310000, Date.now()))
        }
        verify(playMusic.opening, "nothing is opening")
        verify(sleepFadeAnimation.running)
        nothingToStop()
        lastTick()
        tryVerify(function() { return playMusic.source === "" }, 5000, "the timer's end left it opening")
        playMusic.opened()
        verify(!isPlaying(), "it sounds after the sleep timer's end")
        levelIs(0.6, "the widget is left where the fade had it")
    }

    function test_the_next_episode_still_opening_at_the_timers_end_does_not_sound() {
        nextEpisode = "/home/x/Podcasts/b.mp3"
        _podDownloads = ({"/home/x/Podcasts/b.mp3": {title: "B", key: "ep2", feed: "feed"}})
        playEpisode(); dozeOff()
        playerEnds()
        tryVerify(function() { return playMusic.opening })
        nothingToStop()
        compare(_volumeBeforeSleepFade, -1)
        lastTick()
        compare(playMusic.source, "")
        playMusic.opened()
        verify(!isPlaying(), "the next episode plays on after the sleep timer's end")
        levelIs(0.6)
    }

    function test_a_station_started_again_in_the_sleep_fade_fades_again() {
        listen(); dozeOff()
        startWithFade({name: "Gold", hostname: flac})
        tapUp(34567)
        verify(isPlaying())
        levelIs(0.6, "the station comes back faded")
        sleepTimer.triggered()
        verify(sleepFadeAnimation.running)
        compare(_volumeBeforeSleepFade, 0.6)
    }

    function test_the_next_episode_starts_at_its_own_level_and_fades_again() {
        nextEpisode = "/home/x/Podcasts/b.mp3"
        _podDownloads = ({"/home/x/Podcasts/b.mp3": {title: "B", key: "ep2", feed: "feed"}})
        playEpisode(); dozeOff()
        playerEnds()
        tryVerify(function() { return playMusic.opening })
        playMusic.opened()
        levelIs(0.6, "the next episode starts faded")
        sleepTimer.triggered()
        verify(sleepFadeAnimation.running)
        compare(_volumeBeforeSleepFade, 0.6)
    }

    // ── A device and this computer together ──────────────────────────────
    // The Stop for the devices used to return at once when this computer was
    // not playing, and a stream still opening here sounded a moment later.
    function test_a_stop_reaches_what_is_still_opening_beside_a_device_data() {
        return [{tag: "a stalled stream opened again", sleep: true},
                {tag: "a stalled stream opened again, fades on", sleep: true, fades: true},
                {tag: "a lower bitrate about to be tried", sleep: true, retry: true},
                {tag: "the listener's Stop on a stalled stream", sleep: false},
                {tag: "the listener's Stop before a lower bitrate", sleep: false, retry: true},
                {tag: "the listener's Stop while both sound", sleep: false, sounding: true}]
    }
    function test_a_stop_reaches_what_is_still_opening_beside_a_device(data) {
        if (data.fades) { cfg.fadeEnabled = true; cfg.fadeDuration = 400 }
        listen()
        _castTargets = [{uuid: "tv"}]; _casting = true; _castLocalPlay = true
        tryVerify(function() { return playMusicOutput.volume > 0.599 })
        if (data.sleep) dozeOff()
        const source = playMusic.source
        if (!data.sounding) playMusic.stop()
        if (data.sounding) verify(isPlaying())
        else if (data.retry) {
            playMusic.mediaStatus = MediaPlayer.InvalidMedia
            bitrateFallbackTimer.fallbackUrl = flac; bitrateFallbackTimer.restart()
        } else {
            playMusic.slow = true
            playMusic.source = ""; playMusic.source = source; playMusic.play()
            verify(playMusic.opening, "nothing is opening")
        }
        if (data.sleep) lastTick()
        else stopWithFade()
        verify(!_casting)
        tryVerify(function() { return playMusic.source === "" }, 5000, "the computer is left opening the stream")
        verify(!bitrateFallbackTimer.running, "the retry still starts the stream")
        compare(bitrateFallbackTimer.fallbackUrl, "")
        playMusic.opened()
        verify(!isPlaying(), "it sounds after the Stop")
        levelIs(0.6, "the widget is left where the fade had it")
    }
    // ── Still to be started at the last tick ─────────────────────────────
    // Nobody orders these and nothing is loading yet, but each of them starts
    // the player after the timer has run out, at the listener's full level.
    function silentFor(ms) {
        tryVerify(function() { return !fadeOutAnimation.running })      // a Stop with fades on takes its time
        wait(ms || 0)
        playMusic.opened()
        verify(!isPlaying(), "it sounds after the sleep timer's end")
        compare(playMusic.source, "")
        levelIs(0.6, "the widget is left where the fade had it")
    }
    // The last tick, with none of the timer's older reasons for a Stop.
    function lastTickOverSilence() {
        nothingToStop()
        verify(playMusic.mediaStatus !== MediaPlayer.LoadingMedia)
        lastTick()
    }
    function test_a_lower_bitrate_about_to_be_tried_at_the_timers_end_is_not_tried_data() {
        return [{tag: "no fade"}, {tag: "fades on", fades: true}, {tag: "an audition", audition: true}]
    }
    function test_a_lower_bitrate_about_to_be_tried_at_the_timers_end_is_not_tried(data) {
        if (data.fades) { cfg.fadeEnabled = true; cfg.fadeDuration = 400 }
        ogg = false; cfg.timeshiftEnabled = false
        startWithFade(mp3)
        relayRescue.stop()                                  // the rig's needle stands still
        _wantsPlaying = false                               // as a Pause and a Play leave it
        if (data.audition) _previewUrl = mp3.hostname
        tryVerify(function() { return playMusicOutput.volume > 0.599 })
        dozeOff()
        playMusic.stop(); playMusic.mediaStatus = MediaPlayer.InvalidMedia
        bitrateFallbackTimer.fallbackUrl = flac; bitrateFallbackTimer.restart()
        verify(!timeshift.active)
        lastTickOverSilence()
        tryVerify(function() { return playMusic.source === "" }, 5000, "the source is left for the retry")
        silentFor(bitrateFallbackTimer.interval + 100)
    }
    // A result from the search, straight to the player and nobody's order.
    function heardNow(uuid) {
        ogg = false; cfg.timeshiftEnabled = false
        previewStation("Heard", mp3.hostname, "", uuid)
        playlistReply(mp3.hostname)
        verify(isPlaying()); verify(!_wantsPlaying)
        relayRescue.stop()                                  // the rig's needle stands still
        tryVerify(function() { return playMusicOutput.volume > 0.599 })
    }
    // It dies, and its ladder goes to ask the directory.
    function auditionDies() {
        playMusic.stop(); playMusic.source = ""
        _previewRetryByIdentity()
        verify(directory, "nothing was asked")
    }
    readonly property string moved: "http://new.example/heard.mp3"
    function directoryAnswers() {
        playlistReply = null
        directory({status: 200, responseText: JSON.stringify([{stationuuid: "u1", url: moved, url_resolved: moved}])})
    }

    readonly property string namesake: "http://radio.example/heard.mp3"
    // No uuid, or a directory with nothing by it: the name is searched next.
    function candidateComes() {
        playlistReply = null
        directory({status: 200, responseText: JSON.stringify([
            {stationuuid: "u2", name: "Heard", url: namesake, url_resolved: namesake, lastcheckok: 1}])})
    }
    // A device takes the stream and then will not play it.
    function deviceRefuses() {
        castToggleDevice({uuid: "tv"}); verify(_casting)
        verify(!isPlaying())
        _castEnd()
    }
    // An audition on the relay is paused, and the player's error for it arrives after that.
    function parkedThenLateError(uuid) {
        previewStation("Heard", flac, "", uuid); playlistReply(flac); tapUp(34567)
        timeshift.bufStartMs = Date.now() - 60000; playMusic.position = 30000
        verify(timeshiftPause()); verify(_tsPaused)
        directory = null
        _previewRetryByIdentity()
    }
    // Play goes on out of the buffer, and the button pauses it where it stands.
    function playThenPause() {
        transport("Play"); verify(isPlaying()); verify(timeshift.shifted)
        transport("PlayPause")
        compare(playMusic.playbackState, MediaPlayer.PausedState)
        verify(timeshift.shifted && !_tsPaused)
    }

    function test_an_audition_asked_about_at_the_timers_end_stays_silent_data() {
        return [{tag: "the directory has not answered"}, {tag: "the directory has not answered, fades on", fades: true},
                {tag: "the new address is being looked up", answered: true},
                {tag: "a device refused it while the directory was asked", refused: true},
                {tag: "the name is being searched", byName: true},
                {tag: "the name's candidate is being looked up", byName: true, found: true},
                {tag: "behind live, its buffer file failed", behind: true}]
    }
    function test_an_audition_asked_about_at_the_timers_end_stays_silent(data) {
        if (data.fades) { cfg.fadeEnabled = true; cfg.fadeDuration = 400 }
        heardNow(data.byName ? "" : "u1")
        if (data.refused) { _castLocalPlay = true; castToggleDevice({uuid: "tv"}); verify(_casting) }
        dozeOff()
        if (data.behind) {
            // Reading back from the buffer when the file gives an error.
            timeshift.shifted = true
            playMusic.source = "file:///tmp/buffer-1.ogg"
        }
        auditionDies()
        if (data.answered) { directoryAnswers(); verify(playlistReply) }
        if (data.found) { candidateComes(); verify(playlistReply, "the search gave no candidate") }
        if (data.refused) _castEnd()
        lastTickOverSilence()
        if (data.byName && !data.found) candidateComes()
        else if (!data.answered && !data.byName) directoryAnswers()
        if (playlistReply) playlistReply(data.byName ? namesake : moved)
        silentFor()
        compare(_previewUrl, "")
    }

    function test_an_audition_still_looked_up_at_the_timers_end_stays_silent_data() {
        return [{tag: "over silence"}, {tag: "a file ended in the fade", file: true},
                {tag: "over a parked station", parked: true}]
    }
    function test_an_audition_still_looked_up_at_the_timers_end_stays_silent(data) {
        if (data.parked) {
            listen()
            timeshift.bufStartMs = Date.now() - 60000; playMusic.position = 30000
            verify(timeshiftPause())
        }
        if (data.file) { playFile(); dozeOff(); playerEnds() }
        else startSleepTimer(20)
        ogg = false; cfg.timeshiftEnabled = false
        playlistReply = null
        previewStation("Heard", mp3.hostname, "", "u1")
        const lookup = playlistReply
        verify(lookup, "no lookup is under way")
        if (data.parked) verify(_tsPaused, "nothing is parked under the new result")
        lastTickOverSilence()
        lookup(mp3.hostname)
        silentFor()
    }

    function test_a_station_coming_home_at_the_timers_end_stays_silent() {
        ogg = false; cfg.timeshiftEnabled = false
        stationsModel.setProperty(0, "hostname", mp3.hostname)
        press("row"); verify(isPlaying())
        _wantsPlaying = false                               // as a Pause and a Play leave it
        castToggleDevice({uuid: "tv"}); verify(_casting)
        startSleepTimer(20)
        playlistReply = null
        castToggleDevice({uuid: "tv"}); verify(!_casting)
        const lookup = playlistReply
        verify(lookup, "no lookup is under way")
        compare(_previewUrl, "")
        lastTickOverSilence()
        lookup(mp3.hostname)
        silentFor()
    }

    // The writer reaches its cap or the station's end, and the engine starts a
    // new tap with no flag up while the player runs out of what it holds.
    function test_a_relay_started_over_at_the_timers_end_stays_silent() {
        listen()
        _wantsPlaying = false
        dozeOff()
        timeshift.bufStartMs = Date.now() - 61000
        answer(": TS_RUN;", "__TS_EXIT__ rc=0 bytes=900000")
        playerEnds()
        verify(timeshift.relay && timeshift.active)
        lastTickOverSilence()
        tapUp(40000)
        silentFor()
    }

    // The writer's end with nothing caught sends a listener on the tap to the
    // broadcast and gives the order back, though the player has given the tap up.
    function test_a_writer_ending_after_the_timers_end_stays_silent() {
        listen()
        _wantsPlaying = false
        dozeOff()
        playMusic.stop(); playMusic.mediaStatus = MediaPlayer.InvalidMedia
        lastTickOverSilence()
        answer(": TS_RUN;", "__TS_EXIT__ rc=22 bytes=0")
        silentFor()
        verify(!_wantsPlaying, "the order is back")
    }

    // Held or given up, none of these starts by itself: the timer's end has
    // nothing to stop and leaves the widget as it stands.
    function test_the_sleep_timers_end_leaves_what_will_not_start_data() {
        return [{tag: "an audition given up"}, {tag: "a parked audition"}, {tag: "a buffer beside a silent player"},
                {tag: "a relay past its writer"}, {tag: "a park with a lower bitrate on its timer"},
                {tag: "an audition a device refused"}, {tag: "an audition ended beside a device since gone"},
                {tag: "refused after the directory's address played"}, {tag: "refused after a namesake played"},
                {tag: "refused, an older attempt still asked about"}, {tag: "a file since, the audition still asked about"},
                {tag: "a park with a late error's question out"},
                {tag: "an audition a device refused, muted and recording", quiet: true},
                {tag: "a park's late error answered, played and paused since", late: {uuid: "u1"}},
                {tag: "a park's late error with no uuid, played and paused since", late: {uuid: ""}},
                {tag: "another late error after the answer, played and paused since", late: {uuid: "u1", again: true}},
                {tag: "answered, played and paused since, muted and recording", late: {uuid: "u1"}, quiet: true}]
    }
    function test_the_sleep_timers_end_leaves_what_will_not_start(data) {
        if (data.tag.indexOf("an audition a device refused") === 0) {
            heardNow(""); deviceRefuses()
        } else if (data.tag === "an audition ended beside a device since gone") {
            heardNow("")
            _castLocalPlay = true
            castToggleDevice({uuid: "tv"}); verify(_casting); verify(isPlaying())
            playerEnds()
            castToggleDevice({uuid: "tv"}); verify(!_casting)
        } else if (data.tag === "refused after the directory's address played") {
            heardNow("u1"); auditionDies(); directoryAnswers(); playlistReply(moved)
            verify(isPlaying()); deviceRefuses()
        } else if (data.tag === "refused after a namesake played") {
            heardNow(""); auditionDies(); candidateComes(); playlistReply(namesake)
            verify(isPlaying()); deviceRefuses()
        } else if (data.tag === "refused, an older attempt still asked about") {
            heardNow("u1"); auditionDies()
            heardNow("u1"); deviceRefuses()
        } else if (data.tag === "a file since, the audition still asked about") {
            heardNow("u1"); auditionDies(); playFile(); playerEnds()
        } else if (data.tag === "a park with a late error's question out") {
            parkedThenLateError("u1")
            verify(directory, "nothing was asked")
        } else if (data.late) {
            parkedThenLateError(data.late.uuid)
            if (data.late.uuid) {
                directoryAnswers()                              // while it is still paused
                if (playlistReply) playlistReply(moved)
            } else verify(!directory, "something was asked")
            if (data.late.again) _previewRetryByIdentity()
            playThenPause()
        } else if (data.tag === "an audition given up") {
            heardNow(""); auditionDies()
            directory({status: 0})
            verify(_friendlyError !== "", "the ladder has not spoken")
        } else if (data.tag === "a parked audition") {
            previewStation("Heard", flac, "", "u1"); playlistReply(flac); tapUp(34567)
            timeshift.bufStartMs = Date.now() - 60000; playMusic.position = 30000
            verify(timeshiftPause()); verify(_tsPaused)
        } else if (data.tag === "a buffer beside a silent player") {
            ogg = false
            startWithFade(mp3); answer(": TS_URL;", "__TS_URL_OK__")
            _wantsPlaying = false
            playMusic.stop()
            verify(timeshift.active && !timeshift.relay)
        } else if (data.tag === "a relay past its writer") {
            listen()
            _wantsPlaying = false
            playMusic.stop()
            answer(": TS_RUN;", "__TS_EXIT__ rc=0 bytes=900000")
            verify(timeshift.relay && !timeshift.active)
        } else {
            // An error delivered after a park arms the retry, which then holds back.
            listen()
            timeshift.bufStartMs = Date.now() - 60000; playMusic.position = 30000
            verify(timeshiftPause()); verify(_tsPaused)
            bitrateFallbackTimer.fallbackUrl = flac; bitrateFallbackTimer.restart()
        }
        startSleepTimer(20)
        title = "kept"; playMusicOutput.volume = 0.4
        if (data.quiet) { mute(); recording = true }
        const level = playMusicOutput.volume
        const station = currentStation, address = _previewUrl, source = playMusic.source
        if (data.tag !== "a file since, the audition still asked about"
            && data.tag !== "an audition ended beside a device since gone") verify(station !== "")
        lastTickOverSilence()
        compare(title, "kept")
        compare(currentStation, station)
        compare(_previewUrl, address)
        compare(playMusic.source, source)
        levelIs(level)
        if (data.quiet) {
            verify(_ownMuted && level === 0, "the mute is gone")
            verify(recording, "the recording was ended")
        }
        if (data.late) {
            compare(playMusic.playbackState, MediaPlayer.PausedState)
            verify(timeshift.shifted, "the place in the buffer is gone")
            transport("Play")
            verify(isPlaying(), "Play does not go on")
            compare(playMusic.source, source)
        }
    }
    // The same late question, not answered yet when Play and another pause have passed.
    // Its answer would start the station after the timer's end.
    function test_a_late_errors_question_still_out_at_the_timers_end_stays_silent_data() {
        return [{tag: "one late error"}, {tag: "another while the first is being asked about", again: true},
                {tag: "an older result's answer arrives during the pause", older: true}]
    }
    function test_a_late_errors_question_still_out_at_the_timers_end_stays_silent(data) {
        var olderReply = null
        if (data.older) {
            heardNow("u0"); auditionDies()
            olderReply = directory
            ogg = true; cfg.timeshiftEnabled = true             // the next result goes over the relay
        }
        parkedThenLateError("u1")
        verify(directory, "nothing was asked")
        if (data.older) olderReply({status: 200, responseText: "[]"})
        if (data.again) _previewRetryByIdentity()
        playThenPause()
        startSleepTimer(20)
        lastTickOverSilence()
        execLog = []
        directoryAnswers()
        if (playlistReply) playlistReply(moved)
        if (execLog.some(function(c) { return c.indexOf(": TS_URL;") === 0 })) tapUp(40000)
        silentFor()
    }
    // A fast source can fill the whole file before the tap has told its port.
    // The arm is no longer writing, and the start is still owed to the tap.
    function test_a_tap_still_owed_at_the_timers_end_is_stopped_like_any_other() {
        _wantsPlaying = false
        startWithFade({name: "Gold", hostname: flac})
        answer(": TS_URL;", "__TS_URL_OK__")
        answer(": TS_RUN;", "__TS_EXIT__ rc=0 bytes=900000")
        verify(timeshift.waitingForTap && !timeshift.active)
        startSleepTimer(20)
        lastTick()
        verify(!timeshift.waitingForTap, "the tap is still owed")
        compare(currentStation, "")
    }
}
""")
    run = subprocess.run([runner, "-input", str(suite)], env={**os.environ, "QT_QPA_PLATFORM": "offscreen"},
                         capture_output=True, text=True, errors="replace", timeout=120, check=False)
    assert run.returncode == 0, run.stdout + run.stderr
