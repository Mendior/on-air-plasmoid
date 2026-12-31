# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""The Up next queue and the roads that play on by themselves.

main.qml's episode start, its player handlers and the real PodcastEngine and
AlarmEngine around a player that only keeps its state. The cases make episodes sound, end
and die in the order a listener's evening does.
"""

import os
import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
UI = ROOT / "package" / "contents" / "ui"

FUNCTIONS = ("_podPlayUpNextHead", "playPodcastEpisode", "playLocalFile", "_podHandoff",
             "_stampPodPosition", "_flushPodPositions", "_outageOver", "_stationPlays", "isOn")
ONE_LINERS = ("markEpisodePlayed", "_savePodUpNext", "_podFileUrl", "_podFileOfUrl",
              "podcastQueueHas", "podcastPositionSec", "_podSpeedFor", "podcastQueueToggle")
HANDLERS = ("onErrorOccurred", "onPositionChanged", "onMediaStatusChanged")


def _own(main: str) -> tuple[str, str]:
    """main.qml's text for the root and for the player, with the config behind `cfg`."""
    root, player = [], []
    for name in FUNCTIONS:
        body = re.search(rf"(?ms)^( +)function {name}\(.*?^\1}}", main)
        assert body, name
        root.append(body[0])
    for name in ONE_LINERS:
        line = re.search(rf"(?m)^ +function {name}\(.*\}}$", main)
        assert line, name
        root.append(line[0])
    root += re.findall(r"(?m)^    (?:property alias|readonly property var|readonly property int) "
                       r"_\w+: podcastEngine\.\w+$", main)
    for name in HANDLERS:
        block = re.search(rf"(?ms)^( +){name}: \{{.*?^\1}}", main)
        assert block, name
        player.append(block[0])
    def swap(parts: list[str]) -> str:
        return "\n".join(parts).replace("Plasmoid.configuration.", "cfg.").replace("Plasmoid.title", "widgetTitle")

    return swap(root), swap(player)


def test_up_next(tmp_path: Path) -> None:
    runner = os.environ.get("QMLTESTRUNNER", "/usr/lib/qt6/bin/qmltestrunner")
    if not os.access(runner, os.X_OK):
        pytest.skip(f"no Qt 6 qmltestrunner at {runner}")
    (tmp_path / "ui").symlink_to(UI, target_is_directory=True)
    root_text, player_text = _own((UI / "main.qml").read_text())
    suite = tmp_path / "tst_upnext.qml"
    suite.write_text("""
import QtQuick
import QtTest
import QtMultimedia
import "ui"
import "ui/EpisodeState.js" as EpisodeState
import "ui/PodcastLogic.js" as PodcastLogic
import "ui/TableLogic.js" as TableLogic
import "ui/TransportLogic.js" as TransportLogic

TestCase {
    id: root
    name: "UpNext"
    readonly property string feed: "http://cast.example/rss"
    property var cfg: ({podcastUpNext: "[]", podcastContinuous: true, podcastPositions: "{}", podcastPlayed: "{}",
                        podcastSpeeds: "{}", stationFailures: []})
    property string widgetTitle: "On Air"
    property string downloadDirPath: "/home/x/Music/On Air"
    property var starts: []
    property bool isError: false
    property string currentStation: ""
    property string currentStationFavicon: ""
    property string metadata: ""
    property string title: ""
    property var _pausedFile: null
    readonly property bool _alarmFiring: alarmEngine._alarmFiring
    property int _volumeOverridePct: -1
    property int _artLocalSeq: 0
    property string _artLocalWant: ""
    property string _previewUrl: ""
    property string _previewCodec: ""
    property string _previewUuid: ""
    property int lastPlay: 0
    property string _currentOrigUrl: ""
    property string _currentUnwrappedUrl: ""
    property string _currentResolvedUrl: ""
    property bool _wantsPlaying: false
    property var _orphanOrder: null
    property int _healSeq: 0
    property int _resolveCallSeq: 0
    property bool _checkStationProgress: false
    property string _healPendingUrl: ""
    property string _healBackupFor: ""
    property var _healDeadSince: ({})
    property int _healRetryAttempts: 0
    property double _orderQuietSince: 0
    property double _orderHeardAt: 0
    property bool _favSyncedOnPlay: true
    property int _stallAttempts: 0
    property bool _qtMetaWorks: false
    property string _noIcySource: ""
    property bool _casting: false
    property string _alarmToneUrl: "file:///tone.ogg"
    property var podcastEpisodesFor: ""
    property string podcastEpisodesArt: ""
    property string podcastEpisodesTitle: ""
    property real podcastRate: 1
    property string _podPendingSeekUrl: ""
    property int _podPendingSeekSec: 0
    readonly property var playMusicRef: playMusic
    function i18n(s) { return s }
    function exec(cmd) {}
    function nextSeq() { return 1 }
    function notify(t, x, i) {}
    function _sanitizeDeviceName(s) { return s }
    function isPlaying() { return playMusic.playbackState === MediaPlayer.PlayingState }
    property var toggled: []
    function transport(cmd) { toggled.push(cmd) }
    function _healClearPending() {}
    function _healCommit() {}
    function _maybeSendClick() {}
    function _mprisQueueWrite() {}
    function syncFavicons() {}
    function getStreamInfo() {}
    function _icyStreamTarget(u) { return String(u) }
    function _retrySavedDoor() { return false }
    function _retryLowerBitrate(u) { return false }
    property var ladders: []
    function _previewRetryByIdentity() { ladders.push(currentStation) }
    function startWithFade(station) {
        starts.push({url: String(station.hostname), unasked: station.automated === true})
        playMusic.stop()
        playMusic.source = station.hostname
        playMusic.play()
    }
    component Clock: QtObject {
        property bool running: false
        function stop() { running = false }
        function start() { running = true }
        function restart() { running = true }
    }
    Clock { id: connectWatchdog }
    Clock { id: stallTimer }
    Clock { id: healTimer }
    Clock { id: healRetryTimer }
    Clock { id: errorTimer }
    Clock { id: infoTimer }
    Clock { id: podPositionsPersist }
    property var executable: ({exec: function(c) {}})
    property var stationCare: ({problem: null, heard: function() {}, dismiss: function() {}})
    property var sync: ({ringLevels: function() {}, ringOver: function() {}})
    AlarmEngine { id: alarmEngine; app: root; cfg: root.cfg }
    function cancelSleepTimer() {}
    function targetVolume() { return 0.4 }
    property string _castCurrentUrl: ""
    property double _volumeOverrideAtMs: 0
    function _savePodPositions() {}
    Clock { id: netResumeTimer }
    readonly property var healRetryTimerRef: healRetryTimer
    readonly property var netResumeTimerRef: netResumeTimer
    property var hitMixClock: ({songEnd: -1, tap: false})
    property var fadeOutAnimation: ({running: false})
    QtObject {
        id: timeshift
        property bool relay: false
        property string relayUrl: ""
        property bool shifted: false
        property string bufPath: ""
        function listPlaybackFell(nowMs) { return false }
    }
    QtObject {
        id: playMusic
        property string source: ""
        property int playbackState: MediaPlayer.StoppedState
        property int mediaStatus: MediaPlayer.NoMedia
        property real position: 0
        property real duration: 600000
        signal errorOccurred(int error, string errorString)
        function play() {
            position = 0; mediaStatus = MediaPlayer.LoadingMedia
            playbackState = MediaPlayer.PlayingState
        }
        function stop() { playbackState = MediaPlayer.StoppedState; position = 0 }
""" + player_text + """
    }
    PodcastEngine { id: podcastEngine; app: root; cfg: root.cfg }
""" + root_text + """

    function init() {
        // Something sounds between two cases, so no run of failures is carried into the next.
        playMusic.source = "file:///quiet.mp3"; podcastEngine._podPlayingUrl = playMusic.source
        playMusic.position = 1
        podcastEngine.clearPlaying(); playMusic.stop(); playMusic.source = ""; playMusic.mediaStatus = MediaPlayer.NoMedia
        podcastEngine._podUpNext = []
        podcastEngine.downloads = ({}); podcastEngine._podPlayed = ({}); podcastEngine._broken = ({})
        cfg.podcastUpNext = "[]"
        starts = []; isError = false; toggled = []; fadeOutAnimation = ({running: false})
        ladders = []; _previewUrl = ""; currentStation = ""; _wantsPlaying = _casting = healTimer.running = false
        podPositionsPersist.running = false; _pausedFile = null; alarmEngine.standDown()
    }

    function url(key) { return "http://media.example/" + key + ".mp3" }
    function queue(keys) {
        for (const k of keys) podcastQueueToggle({key: k, title: k.toUpperCase(), show: "Show", art: "",
                                                  feed: feed, url: url(k)})
    }
    function keys(list) { return list.map(e => e.key) }
    function saved() { return keys(JSON.parse(cfg.podcastUpNext)) }
    function started() { return starts.map(s => s.url) }
    // An episode picked from its show's page.
    function listen(key) { playPodcastEpisode(url(key), key.toUpperCase(), key, "Show", "", feed); wait(0) }
    function sounds() { playMusic.mediaStatus = MediaPlayer.BufferedMedia; playMusic.position = 1500 }
    function dies() { playMusic.errorOccurred(1, "gone"); wait(0) }
    function ends() {
        playMusic.position = playMusic.duration
        playMusic.playbackState = MediaPlayer.StoppedState
        playMusic.mediaStatus = MediaPlayer.EndOfMedia
        wait(0)
    }

    // ── An outage fails every pick at once ───────────────────────────────
    // A streamed episode dies when the net goes, the next pick dies the
    // same way, and so on down the list inside a second. The whole queue was
    // taken off and saved empty, and nothing brought it back.
    function test_an_outage_leaves_the_queue_as_it_was() {
        queue(["b", "c", "d"])
        listen("a"); sounds()
        for (let i = 0; i < 4; i++) dies()                  // a, then b, c and d
        compare(started(), ["a", "b", "c", "d"].map(url))
        compare(keys(_podUpNext), ["b", "c", "d"])
        compare(saved(), ["b", "c", "d"], "the queue is saved empty")
        verify(isError)
    }

    function test_one_dead_pick_is_skipped_and_the_rest_play() {
        queue(["b", "c", "d"])
        listen("a"); sounds(); ends()                       // a is heard out, b is next
        dies()                                              // b is gone for good
        sounds()                                            // c plays
        compare(started(), ["a", "b", "c"].map(url))
        compare(saved(), ["d"])
        ends(); sounds()
        compare(saved(), [])
    }

    function test_an_outage_puts_back_only_what_never_sounded() {
        queue(["b", "c", "d"])
        listen("a"); sounds(); ends(); sounds()             // b is on
        for (let i = 0; i < 3; i++) dies()                  // b, then c and d
        compare(saved(), ["c", "d"])
    }

    function test_the_last_pick_left_is_kept_too() {
        queue(["b"])
        listen("a"); sounds(); dies(); dies()
        compare(saved(), ["b"])
    }

    // The queue comes back, and a broken file tried after that must not set it
    // going again: the two would take turns for as long as the net was down.
    function test_a_broken_download_does_not_send_the_queue_round_again() {
        queue(["b"])
        podcastEngine.downloads = {"x.mp3": {key: "x", title: "X", feed: feed, at: 1}}
        const file = String(_podFileUrl("x.mp3"))
        playPodcastEpisode(file, "X", "x", "Show", "", feed); wait(0)
        dies()                                              // the file is broken: b is next
        dies()                                              // the net is down: b stays
        compare(started(), [file, url("b")], "the file that failed started again by itself")
        playPodcastEpisode(file, "X", "x", "Show", "", feed); wait(0)      // the listener tries it
        dies()                                              // it is as broken as before
        compare(started(), [file, url("b"), file])
        compare(saved(), ["b"])
    }

    // Two downloads of one show are both broken, and continuous listening
    // started them in turns for as long as it was let.
    function test_two_broken_downloads_do_not_take_turns() {
        podcastEngine.downloads = {"x.mp3": {key: "x", title: "X", feed: feed, at: 1},
                                   "y.mp3": {key: "y", title: "Y", feed: feed, at: 2}}
        const x = String(_podFileUrl("x.mp3")), y = String(_podFileUrl("y.mp3"))
        playPodcastEpisode(x, "X", "x", "Show", "", feed); wait(0)
        dies()                                              // x: y is next
        dies()                                              // y: x failed a moment ago
        compare(started(), [x, y])
        verify(isError)
        playPodcastEpisode(x, "X", "x", "Show", "", feed); wait(0)
        compare(started(), [x, y, x], "a tap no longer tries it")
    }

    function test_an_end_does_not_go_back_to_a_broken_file() {
        podcastEngine.downloads = {"x.mp3": {key: "x", title: "X", feed: feed, at: 1},
                                   "y.mp3": {key: "y", title: "Y", feed: feed, at: 2}}
        const x = String(_podFileUrl("x.mp3")), y = String(_podFileUrl("y.mp3"))
        playPodcastEpisode(x, "X", "x", "Show", "", feed); wait(0)
        dies(); sounds(); ends()                            // y is heard out
        compare(started(), [x, y])
    }

    function test_a_download_that_sounds_after_all_plays_on_again() {
        podcastEngine.downloads = {"x.mp3": {key: "x", title: "X", feed: feed, at: 1},
                                   "y.mp3": {key: "y", title: "Y", feed: feed, at: 2},
                                   "z.mp3": {key: "z", title: "Z", feed: feed, at: 3}}
        const x = String(_podFileUrl("x.mp3")), y = String(_podFileUrl("y.mp3")), z = String(_podFileUrl("z.mp3"))
        playPodcastEpisode(x, "X", "x", "Show", "", feed); wait(0)
        dies()                                              // y is next
        sounds()
        playPodcastEpisode(x, "X", "x", "Show", "", feed); wait(0)
        sounds()                                            // the tap found it whole
        playPodcastEpisode(z, "Z", "z", "Show", "", feed); wait(0)
        sounds(); ends()
        compare(started(), [x, y, x, z, x])
    }

    function test_the_up_next_button_tries_the_queue_again() {
        queue(["b", "c"])
        listen("a"); sounds(); dies(); dies(); dies()
        compare(saved(), ["b", "c"])
        verify(_podPlayUpNextHead()); wait(0)               // what the button does
        compare(starts[starts.length - 1], {url: url("b"), unasked: false})
        sounds()
        compare(saved(), ["c"])
    }

    // startWithFade keeps a mute through a start marked as nobody's asking
    // (test_relay_roads walks that). What plays on by itself is one.
    function test_what_plays_on_by_itself_is_nobody_asking_data() {
        return [{tag: "after an end", step: "ends"}, {tag: "after a death", step: "dies"}]
    }
    function test_what_plays_on_by_itself_is_nobody_asking(data) {
        podcastEngine.downloads = {"x.mp3": {key: "x", title: "X", feed: feed, at: 1}}
        queue(["b"])
        listen("a"); sounds()
        root[data.step]()                                   // the queue's pick
        root[data.step]()                                   // the show's download
        compare(starts.map(s => s.unasked), [false, true, true])
    }

    // A tap on the row of what sounds is its pause. While a Stop is still
    // fading that out, it is a start: the player plays on for the fade only.
    function test_a_row_tapped_while_its_stop_fades_starts_it_again_data() {
        return [{tag: "an episode", row: url("a")}, {tag: "a file", row: "file:///home/x/Music/On%20Air/a.mp3"}]
    }
    function test_a_row_tapped_while_its_stop_fades_starts_it_again(data) {
        const tap = () => data.tag === "a file" ? playLocalFile(data.row, "A")
                                                 : playPodcastEpisode(data.row, "A", "a", "Show", "", feed)
        tap(); wait(0); sounds()
        tap(); wait(0)
        compare(toggled, ["PlayPause"], "the row of what sounds no longer toggles it")
        fadeOutAnimation = ({running: true})
        starts = []; toggled = []
        tap(); wait(0)
        compare(toggled, [])
        compare(started(), [data.row])
    }

    // ── A stream that ends ───────────────────────────────────────────────
    // A search result being tried out has no standing order, so no heal comes
    // for it. Its server closed the connection and the sound went out with the
    // station's name, no word of why and a big button that still said Stop.
    function test_a_stream_that_ends_has_a_road_back_data() {
        return [{tag: "a search result being tried out", audition: true, ladders: ["Radio"], heals: false, error: true},
                {tag: "a station of the list", order: true, ladders: [], heals: true, error: true},
                {tag: "a search result on a device", audition: true, cast: true, ladders: [], heals: false, error: false},
                {tag: "nobody's", ladders: [], heals: false, error: false}]
    }
    function test_a_stream_that_ends_has_a_road_back(data) {
        playMusic.source = "https://radio.example/live"; playMusic.play(); sounds()
        currentStation = "Radio"
        _previewUrl = data.audition === true ? playMusic.source : ""
        _wantsPlaying = data.order === true
        _casting = data.cast === true
        ends()
        compare(ladders, data.ladders, "the ladder looks the station up by its name")
        compare(healTimer.running, data.heals)
        compare(isError, data.error)
        compare(playMusic.source, "")
    }

    // ── The wake-up over the episode it wants ────────────────────────────
    // Fallen asleep to the very episode the alarm picks. Raising its level
    // was all the alarm did, so over a fading Stop the room stayed silent
    // until the tone, 25 seconds on.
    function test_the_alarm_starts_its_episode_whatever_it_finds_data() {
        return [{tag: "on the air"}, {tag: "under a Stop's fade"}, {tag: "paused"}]
    }
    function test_the_alarm_starts_its_episode_whatever_it_finds(data) {
        podcastEngine.downloads = {"x.mp3": {key: "x", title: "X", show: "Show", feed: feed, at: 1}}
        const file = String(_podFileUrl("x.mp3"))
        playPodcastEpisode(file, "X", "x", "Show", "", feed); wait(0); sounds()
        playMusic.position = 120000
        if (data.tag === "under a Stop's fade") fadeOutAnimation = ({running: true})
        if (data.tag === "paused") {
            _pausedFile = {url: file, sec: 120, episode: true}
            _stampPodPosition(); playMusic.playbackState = MediaPlayer.PausedState
        }
        starts = []; toggled = []
        alarmEngine._alarmFire({station: "Show", url: "podcast:" + feed, volumePct: 40}); wait(0)
        compare(toggled, [], "the wake-up paused the episode it came to play")
        compare(started(), [file])
        compare(_podPendingSeekSec, 117, "the episode starts over instead of going on")
        alarmEngine.standDown()
    }
}
""")
    run = subprocess.run([runner, "-input", str(suite)], env={**os.environ, "QT_QPA_PLATFORM": "offscreen"},
                         capture_output=True, text=True, errors="replace", timeout=120, check=False)
    assert run.returncode == 0, run.stdout + run.stderr
