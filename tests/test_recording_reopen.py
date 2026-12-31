# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""An instant recording while the recorded station is opened again at another address.

main.qml's own roads drive the real RecordingEngine: the bitrate cache, the
heal audition, the operator's front door, the audition retry, the listener's
Play and a wake-up, and the stops that must go on ending a recording. The
player only keeps its state and the shell is a list of commands, so what is
counted is what the engine asks the recorder to do.
"""

import os
import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
UI = ROOT / "package" / "contents" / "ui"

FUNCTIONS = (
    "startWithFade", "stopWithFade", "_playStation", "refreshServer", "playLast", "transport", "isOn",
    "_replayOrder", "_orderSubject", "_recoveryWanted", "_mayKnock", "_tryHealStation", "_healAdvance",
    "_healCommit", "_retrySavedDoor", "_retryLowerBitrate", "_streamDied", "_previewRetryByIdentity",
    "_autoSelectBitrate", "_bitrateCachePut", "_icyStreamTarget", "playLocalFile", "playPodcastEpisode",
    "targetVolume",
)
ONE_LINERS = ("upstreamSourceString", "_tsSessionOver", "_orderDated")


def _own(main: str) -> list[str]:
    parts = []
    for name in FUNCTIONS:
        body = re.search(rf"(?ms)^( +)function {name}\(.*?^\1}}", main)
        assert body, name
        parts.append(body[0])
    for name in ONE_LINERS:
        line = re.search(rf"(?m)^ +function {name}\(.*\}}$", main)
        assert line, name
        parts.append(line[0])
    for pattern in (r"(?ms)^    readonly property var _nowPlays: \(\{.*?\}\)$",
                    r"(?ms)^    readonly property var _keyFacts: \[.*?\]$",
                    r"(?m)^    readonly property bool _previewComing: .*",
                    r"(?ms)^( +)Timer \{\n +id: bitrateFallbackTimer\n.*?^\1}"):
        fact = re.search(pattern, main)
        assert fact, pattern
        parts.append(fact[0])
    return [p.replace("Plasmoid.configuration.", "cfg.").replace("Plasmoid.title", "widgetTitle") for p in parts]


SUITE = """
import QtQuick
import QtTest
import QtMultimedia
import "ui"
import "ui/CastLogic.js" as CastLogic
import "ui/DoorLogic.js" as DoorLogic
import "ui/FaviconLogic.js" as FaviconLogic
import "ui/HealLogic.js" as HealLogic
import "ui/PodcastLogic.js" as PodcastLogic
import "ui/RetryLogic.js" as RetryLogic
import "ui/SearchLogic.js" as SearchLogic
import "ui/StreamLogic.js" as StreamLogic
import "ui/TableLogic.js" as TableLogic
import "ui/TimeshiftLogic.js" as TimeshiftLogic
import "ui/TransportLogic.js" as TransportLogic

TestCase {
    id: root
    name: "RecordingReopen"

    readonly property string home: "http://radio.example.com/rock128.mp3"
    readonly property string better: "http://radio.example.com/rock320.mp3"
    readonly property string other: "http://jazz.example.org/live.mp3"
    readonly property string serve: "http://edge3.cdn.bitflip.ee:8888/NRJ"
    readonly property string door: "https://stream.skymedia.ee/live/NRJ"

    property var cfg: QtObject {
        property string servers: "[]"
        property string lastStation: ""
        property bool fadeEnabled: false
        property int fadeDuration: 0
        property int defaultVolume: 60
        property bool autoBitrate: true
        property bool autoHeal: true
        property bool autoRetry: true
        property string autoRetryKnocks: "20"
        property string recSchedules: "[]"
        property string recordFormat: "original"
        property int recordMaxMinutes: 120
        property int schedTzOffset: 0
    }
    property string widgetTitle: "On Air"
    property string title: ""
    property string metadata: ""
    property string currentStation: ""
    property string currentStationFavicon: ""
    property string trackArtUrl: ""
    property string _currentOrigUrl: ""
    property string _currentUnwrappedUrl: ""
    property string _currentResolvedUrl: ""
    property string _currentEpisodeFeed: ""
    property bool isError: false
    property string _friendlyError: ""
    property string _previewUrl: ""
    property string _previewSaveUrl: ""
    property string _previewCodec: ""
    property string _previewUuid: ""
    property string _previewRawUrl: ""
    property int _previewSeq: 0
    property int _previewAskedSeq: -1
    property bool _previewIdRetried: false
    property var _lastAudition: null
    property var _pausedFile: null
    property var _orphanOrder: null
    property bool _podStarting: false
    property string _podPlayingKey: ""
    property string _podPlayingUrl: ""
    property string _podPlayingRawUrl: ""
    property string _podPlayingArt: ""
    property int _artLocalSeq: 0
    property string _artLocalSource: ""
    property string _artLocalWant: ""
    property var castDevicesModel: ({count: 0})
    property string _podPlayingShow: ""
    property var _podSilCur: []
    property var _podChaptersCur: []
    property var _podDownloads: ({})
    property var _podUpNext: []
    property real podcastRate: 1
    property string podcastEpisodesFor: ""
    property string podcastEpisodesArt: ""
    property string podcastEpisodesTitle: ""
    property string _podPendingSeekUrl: ""
    property int _podPendingSeekSec: 0
    property var _castTargets: []
    property bool _casting: false
    property bool _castJoinLocal: false
    property bool _castLocalPlay: false
    property string _castCurrentUrl: ""
    property var _castRow: null
    property string _noIcySource: ""
    property int _icyEmptyCount: 0
    property int _icyUrlGen: 0
    property bool _icyInFlight: false
    property int _icyRouteFrom: -1
    property bool _qtMetaWorks: false
    property string _qtMetaFirstTitle: ""
    property int _stallAttempts: 0
    property bool _tsPaused: false
    property string _tsPendingSeekUrl: ""
    property bool _wantsPlaying: true
    property double _orderQuietSince: 0
    property double _orderHeardAt: 0
    property bool _alarmStandingOrder: false
    property string _alarmToneUrl: "file:///tone.ogg"
    property bool _alarmFiring: false
    property int _volumeOverridePct: -1
    property int _playingStationBitrate: 0
    property int _pendingUserVolumePct: -1
    property bool _pendingUserVolumeStep: false
    property double _volumeOverrideAtMs: 0
    property bool _ownMuted: false
    property bool _pickPending: false
    property int lastPlay: 0
    property int _resolveCallSeq: 0
    property string _lookingUp: ""
    property int _healSeq: 0
    property var _healRun: null
    property int _healRetryAttempts: 0
    property double _healRungAt: 0
    property var _healDeadSince: ({})
    property var _healKnocked: ({})
    property var _healTried: ({})
    property var _healLater: null
    property string _healPendingUrl: ""
    property string _healOrigUrl: ""
    property string _healBackupFor: ""
    property string _healPendingFavicon: ""
    property string _healPendingWho: ""
    property bool _healByUuid: false
    property bool _healPendingExact: false
    property bool _healProven: false
    property bool _reorderKeepPlaying: false
    property var _bitrateCache: ({})
    property var _bitrateCacheKeys: []
    property var standWatch: ({erred: false})
    property var sync: ({ringLevels: function() {}, ringOver: function() {}})
    property var healRetryTimerRef: healRetryTimer
    property var stationsModelRef: stationsModel
    property var netResumeTimerRef: netResumeTimer
    property string downloadDirPath: "/home/x/Music/OnAir"
    property string _mprisRunDir: "/run/user/1000"
    property string _mprisId: "42"
    property bool fadeStopInProgress: false
    property var execLog: []
    property int seqN: 0

    // main.qml hands these three through to the engine.
    property bool recording: engine.recording
    property bool _recScheduled: engine._recScheduled
    property var recordingEngine: engine
    function recStop() { engine.recStop() }

    function i18n(s) { return s }
    function exec(cmd) { execLog.push(String(cmd)) }
    function nextSeq() { return ++seqN }
    property var said: []
    function notify(t, x, i) { said.push(t) }
    function isPlaying() { return playMusic.playbackState === MediaPlayer.PlayingState }
    property var _unwrapPlaylist: function(address, reply) { reply(address, "") }
    function _orderLapsed() { return false }
    function _orderSpent() { _wantsPlaying = false }
    function _healArmRetry() {}
    function _healNameSearch(seq) {}
    function _healKin(run) {}
    function _healClearPending() {
        _healPendingUrl = ""; _healOrigUrl = ""; _healByUuid = false; _healPendingExact = false
        _healPendingFavicon = ""; _healPendingWho = ""; _healBackupFor = ""; _healProven = false; _healLater = null
        kinHunt.playingDoor = ""; healProofTimer.stop()
    }
    function _previewRetryByRescue() {}
    function _previewNameRescue(key, name, icon, seq) {}
    function _rbFetch(path, ms, reply) { reply(null) }
    function _hostOf(url) { return String(url).replace(/^https?:[/][/]/, "").split("/")[0] }
    function _baseDomain(host) { return String(host).split(".").slice(-2).join(".") }
    function cancelSleepTimer() {}
    function _abortSleepFade() {}
    function _stampPodPosition() {}
    function _flushPodPositions() {}
    function _podHandoff() { _podPlayingKey = ""; _podPlayingUrl = ""; _podPlayingRawUrl = "" }
    function _podFileOfUrl(url) { return "" }
    function _podSpeedFor(feed) { return 1 }
    function podcastPositionSec(key, feed) { return 0 }
    function podcastQueueHas(key, feed) { return false }
    function _liftOwnMute() {}
    function timeshiftPause() { return false }
    function timeshiftResume() {}
    function _castStopAll() {}
    function _castEnd() {}
    function _castSetVolume(level) {}
    function castMaster() { return 0 }

    QtObject { id: stationCare; function dismiss() {} function report() {} }
    QtObject { id: logoBook; function forgive(address) {} }
    QtObject { id: headerAsk; property bool unfit: false }
    // The cover probe of a local file is a shell of its own.
    QtObject { id: executable; function exec(command) {} }
    QtObject {
        id: timeshift
        property bool shifted: false
        property bool active: false
        property bool hlsRelay: false
        property string streamUrl: ""
        property string bufPath: ""
        function sleeveKept(now) { return false }
        function armRelay() { return false }
        function wantsHlsRelay(url) { return false }
        function armForStation(url, name, now) {}
        function noteLivePlayback(now) {}
        function disarm() {}
        function dropSilentTap() {}
    }
    property var streamKind: ({start: function() { return false }, proven: function() { return false },
                               holdDirectAudio: false})
    QtObject {
        id: playMusic
        property string source: ""
        property int playbackState: MediaPlayer.StoppedState
        property int mediaStatus: MediaPlayer.BufferedMedia
        property real position: 0
        property int loops: 1
        function play() { if (source !== "") playbackState = MediaPlayer.PlayingState }
        function pause() { playbackState = MediaPlayer.PausedState }
        function stop() { playbackState = MediaPlayer.StoppedState }
    }
    QtObject { id: playMusicOutput; property real volume: 0.6 }
    component Clock: QtObject {
        property int interval: 0
        property bool running: false
        function stop() { running = false }
        function start() { running = true }
        function restart() { running = true }
    }
    Clock { id: connectWatchdog }
    Clock { id: stallTimer }
    Clock { id: healTimer }
    Clock { id: healRetryTimer }
    Clock { id: healProofTimer }
    Clock { id: netResumeTimer }
    Clock { id: errorTimer }
    Clock { id: infoTimer }
    Clock { id: relayRescue }
    NumberAnimation { id: fadeInAnimation }
    NumberAnimation { id: fadeOutAnimation; property real toValue: 0 }
    StationsModel { id: stationsModel }
    KinHunt { id: kinHunt; app: root }
    RecordingEngine { id: engine; app: root; cfg: root.cfg }
    AlarmEngine { id: alarmEngine; app: root; cfg: root.cfg }
    PreviewGate { id: audition; app: root; player: playMusic; fade: fadeOutAnimation }

""" + "@OWN@" + """

    function count(word) { return execLog.filter(function(c) { return c.indexOf(word) === 0 }).length }
    function stops() { return count(": REC_STOP") }

    function init() {
        if (engine.recording) {
            engine.recStop()
            engine.handleExec(": REC_START;", "__REC_DONE__ rc=0 bytes=9999999 secs=60", "", 0)
        }
        bitrateFallbackTimer.stop(); bitrateFallbackTimer.fallbackUrl = ""
        alarmEngine.standDown()
        playMusic.stop(); playMusic.source = ""; playMusic.mediaStatus = MediaPlayer.BufferedMedia
        cfg.autoBitrate = true; cfg.servers = "[]"
        _currentOrigUrl = ""; _currentUnwrappedUrl = ""; _currentResolvedUrl = ""; _previewUrl = ""
        _previewRawUrl = ""; _previewUuid = ""; _previewAskedSeq = -1
        _lastAudition = null; _orphanOrder = null; _pausedFile = null
        _tsPaused = false; _wantsPlaying = true; _alarmStandingOrder = false; _healRetryAttempts = 0
        _healRun = null; _healDeadSince = ({}); _healKnocked = ({}); _healTried = ({}); _healClearPending()
        kinHunt._recent = []; _bitrateCache = ({}); _bitrateCacheKeys = []; lastPlay = 0; currentStation = ""
        _unwrapPlaylist = function(address, reply) { reply(address, "") }
        execLog = []; said = []
        list("Rock FM", home)
    }

    function list(name, address) {
        stationsModel.clear()
        stationsModel.append({name: name, hostname: address, favicon: "", active: true})
        cfg.servers = JSON.stringify([{name: name, hostname: address, uuid: "u", active: true}])
    }
    // REC, and the shell's answer to the address write, as the recorder sends it.
    function record() {
        engine.recStartCurrent()
        const write = execLog.filter(function(c) { return c.indexOf(": REC_URL ") === 0 })
        verify(engine.handleExec(write[write.length - 1], "__REC_URL_OK__", "", 0))
        verify(engine.recording)
    }
    // The first play of the session goes out on the saved address, and the
    // directory's answer only warms the cache for the next one.
    function playThenRecord() {
        refreshServer(0)
        verify(isPlaying()); record()
        _bitrateCachePut(home, better)
    }
    function stillRecording(said) {
        compare(stops(), 0, said)
        verify(engine.recording && !engine._recStopRequested, said)
    }

    // ── The roads that open the recorded station again ───────────────────
    function test_a_recovery_from_a_better_address_keeps_the_recording() {
        playThenRecord()
        _streamDied()
        _tryHealStation()
        compare(playMusic.source, better, "the recovery did not take the cached address")
        stillRecording("the recovery ended the recording")
    }

    function test_the_fallback_from_the_better_address_keeps_the_recording() {
        _bitrateCachePut(home, better)
        refreshServer(0)
        compare(playMusic.source, better); record()
        compare(engine._recUrl, better)
        verify(_retryLowerBitrate(better))
        tryCompare(playMusic, "source", home, 3000)
        stillRecording("the fallback ended the recording")
    }

    function test_the_front_door_failing_keeps_the_recording() {
        list("NRJ", serve)
        refreshServer(0)
        compare(playMusic.source, door, "the station was not played through its front door"); record()
        _streamDied()
        tryCompare(playMusic, "source", serve, 3000)
        stillRecording("the front door ended the recording")
    }

    function test_a_heal_audition_keeps_the_recording() {
        refreshServer(0); record()
        _streamDied()
        _healRun = {seq: ++_healSeq, orig: home, name: "Rock FM", favicon: "", kin: 1, nameSearched: true,
                    candidates: [{url: better, byUuid: true}]}
        _healAdvance()
        compare(playMusic.source, better, "no audition")
        stillRecording("the audition ended the recording")
    }

    function test_an_audition_retry_keeps_the_recording_of_the_audition() {
        _previewUrl = home; _wantsPlaying = false; _previewUuid = ""
        _previewRawUrl = "http://stream.radioparadise.com/mp3-128"
        _previewUrl = "http://stream.radioparadise.com/aac-320"; _currentOrigUrl = _previewUrl
        startWithFade({name: "Paradise", hostname: _previewUrl})
        record()
        _previewRetryByIdentity()
        compare(playMusic.source, "http://stream.radioparadise.com/mp3-128", "no retry")
        stillRecording("the retry ended the recording")
    }

    function test_play_on_the_recorded_station_keeps_the_recording() {
        playThenRecord()
        audition.trigger()
        verify(!isPlaying()); stillRecording("the audition ended the recording")
        transport("Play")
        compare(playMusic.source, better, "Play did not take the cached address")
        stillRecording("the listener's Play ended the recording")
    }

    function test_a_wake_up_on_the_recorded_station_keeps_the_recording() {
        _bitrateCachePut(home, better)
        refreshServer(0)
        compare(playMusic.source, better); record()
        alarmEngine._alarmFire({station: "Rock FM", url: home, favicon: "", volumePct: 40})
        stillRecording("the wake-up ended the recording")
        compare(playMusic.source, home)
    }

    // The address the station has moved to is written to the list, and the
    // recording's home moves with it.
    function test_a_recording_follows_a_station_that_moved_for_good() {
        const moved = "http://new.example.com/rock.mp3", later = "http://new.example.com/rock320.mp3"
        refreshServer(0); record()
        _healByUuid = true; _healOrigUrl = home; _healPendingUrl = moved
        _healDeadSince[home] = Date.now() - 3600000
        startWithFade({name: "Rock FM", hostname: moved})
        _currentOrigUrl = home
        _healCommit()
        compare(JSON.parse(cfg.servers)[0].hostname, moved, "the move was not written")
        compare(_currentOrigUrl, moved)
        compare(_healDeadSince[home], undefined, "the old address keeps its outage on the books")
        execLog = []
        engine.noteTrack(moved, "Meadows", "Willow")
        compare(count(": REC_TRACK"), 1, "the song list stopped at the move")
        // Opened again, from a better mount of the new address.
        _bitrateCachePut(moved, later)
        stationsModel.setProperty(0, "hostname", moved)
        _streamDied()
        _replayOrder()
        compare(playMusic.source, later)
        stillRecording("the station's next opening ended the recording")
        stationsModel.append({name: "Jazz", hostname: other, favicon: "", active: true})
        refreshServer(1)
        compare(stops(), 1, "another station no longer ends it")
    }

    // A station deleted from the list still rings, and its own copy moves.
    function test_a_recording_follows_the_copy_of_a_deleted_station() {
        const moved = "http://new.example.com/rock.mp3"
        refreshServer(0); record()
        cfg.servers = "[]"; stationsModel.clear(); lastPlay = -1
        _orphanOrder = {name: "Rock FM", hostname: home}
        _healByUuid = true; _healOrigUrl = home; _healPendingUrl = moved
        _healDeadSince[home] = Date.now() - 3600000
        _healCommit()
        compare(_currentOrigUrl, moved)
        startWithFade({name: "Rock FM", hostname: moved})
        stillRecording("the copy's move ended the recording")
    }

    // The recorded address is the better mount, and it is the home that moves.
    function test_a_move_takes_the_home_when_a_better_address_is_recorded() {
        const moved = "http://new.example.com/rock.mp3", later = "http://new.example.com/rock320.mp3"
        _bitrateCachePut(home, better)
        refreshServer(0)
        compare(playMusic.source, better); record()
        _healByUuid = true; _healOrigUrl = home; _healPendingUrl = moved
        _healDeadSince[home] = Date.now() - 3600000
        startWithFade({name: "Rock FM", hostname: moved})
        _currentOrigUrl = home
        _healCommit()
        compare(_currentOrigUrl, moved, "the move was not written")
        execLog = []
        engine.noteTrack(moved, "Meadows", "Willow")
        compare(count(": REC_TRACK"), 1, "the song list stopped at the move")
        _bitrateCachePut(moved, later)
        stationsModel.setProperty(0, "hostname", moved)
        _streamDied()
        _replayOrder()
        compare(playMusic.source, later)
        stillRecording("the station's next opening ended the recording")
        stationsModel.append({name: "Jazz", hostname: other, favicon: "", active: true})
        refreshServer(1)
        compare(stops(), 1, "another station no longer ends it")
    }

    // Neither a row nor a kept order holds the old address: nothing is
    // rewritten, so the recording still knows its station by the old home.
    function test_a_move_nothing_was_written_for_leaves_the_recording_at_its_home() {
        const moved = "http://new.example.com/rock.mp3"
        refreshServer(0); record()
        _healByUuid = true; _healOrigUrl = home; _healPendingUrl = moved
        _healDeadSince[home] = Date.now() - 3600000
        startWithFade({name: "Rock FM", hostname: moved})
        _currentOrigUrl = home
        cfg.servers = "[]"; stationsModel.clear(); lastPlay = -1; _orphanOrder = null
        _healCommit()
        compare(_currentOrigUrl, home)
        execLog = []
        engine.noteTrack(moved, "Meadows", "Willow")
        compare(count(": REC_TRACK"), 1, "the song list stopped")
        startWithFade({name: "Rock FM", hostname: better})
        stillRecording("the station's next opening ended the recording")
    }

    // The recorder's own end after the station was opened again elsewhere.
    function test_a_stream_that_dies_after_a_reopening_is_called_interrupted() {
        playThenRecord()
        _streamDied()
        _tryHealStation()
        compare(playMusic.source, better)
        stillRecording("the recovery ended the recording")
        said = []
        engine.handleExec(": REC_START;", "__REC_DONE__ rc=56 bytes=9999999 secs=60", "", 0)
        compare(said.length, 1)
        verify(said[0].indexOf("Recording interrupted") === 0, said[0])
    }

    // ── What still ends it ───────────────────────────────────────────────
    function test_what_ends_the_recording_still_does_data() {
        return [{tag: "another station"}, {tag: "Stop"}, {tag: "Pause"}, {tag: "PlayPause"},
                {tag: "wake chime"}, {tag: "a file from My Music"}, {tag: "a streamed episode"},
                {tag: "the next episode by itself"}, {tag: "a row edited during the outage"},
                {tag: "another station's wake-up"}]
    }
    function test_what_ends_the_recording_still_does(data) {
        playThenRecord()
        switch (data.tag) {
        case "another station":
            stationsModel.append({name: "Jazz", hostname: other, favicon: "", active: true})
            refreshServer(1); break
        case "Stop": case "Pause": case "PlayPause": transport(data.tag); break
        case "wake chime": startWithFade({name: "Wake", hostname: _alarmToneUrl, automated: true}); break
        case "a file from My Music": playLocalFile("file:///home/x/Music/song.mp3", "Song"); break
        case "a streamed episode": playPodcastEpisode("http://pod.example.net/1.mp3", "One", "k1", "Show", "", "f"); break
        case "the next episode by itself":
            playPodcastEpisode("http://pod.example.net/2.mp3", "Two", "k2", "Show", "", "f", true); break
        case "a row edited during the outage":
            _streamDied()
            list("Rock FM", other)
            _tryHealStation()
            compare(playMusic.source, other)
            break
        case "another station's wake-up": alarmEngine._alarmFire({station: "Jazz", url: other, favicon: "", volumePct: 40}); break
        }
        compare(stops(), 1, "the recording runs on")
        verify(engine._recStopRequested)
    }

    function test_a_start_still_reading_its_list_is_called_off() {
        refreshServer(0)
        // A finished recording of this station leaves its home behind, which
        // says nothing about the list being read now.
        record(); engine.recStop()
        engine.handleExec(": REC_START;", "__REC_DONE__ rc=0 bytes=9999999 secs=60", "", 0)
        compare(engine._recUrl, "")
        compare(engine._recAsked.home, home)
        execLog = []
        _unwrapPlaylist = function(address, reply) {}
        engine._recOpen("Rock FM", "http://radio.example.com/rock.pls", 3600, false, home)
        verify(engine.recording && engine._recOpening)
        startWithFade({name: "Jazz", hostname: other})
        verify(!engine.recording, "another station left the recording opening")
    }

    function test_a_scheduled_recording_runs_on_over_another_station() {
        engine._recStart("Rock FM", home, 3600, true)
        const write = execLog.filter(function(c) { return c.indexOf(": REC_URL ") === 0 })
        engine.handleExec(write[write.length - 1], "__REC_URL_OK__", "", 0)
        startWithFade({name: "Jazz", hostname: other})
        stillRecording("a scheduled recording was touched")
    }
}
"""


def test_recording_reopen(tmp_path: Path) -> None:
    runner = os.environ.get("QMLTESTRUNNER", "/usr/lib/qt6/bin/qmltestrunner")
    if not os.access(runner, os.X_OK):
        pytest.skip(f"no Qt 6 qmltestrunner at {runner}")
    (tmp_path / "ui").symlink_to(UI, target_is_directory=True)
    suite = tmp_path / "tst_reopen.qml"
    suite.write_text(SUITE.replace("@OWN@", "\n".join(_own((UI / "main.qml").read_text()))))
    run = subprocess.run([runner, "-input", str(suite)], env={**os.environ, "QT_QPA_PLATFORM": "offscreen"},
                         capture_output=True, text=True, errors="replace", timeout=120, check=False)
    assert run.returncode == 0, run.stdout + run.stderr
