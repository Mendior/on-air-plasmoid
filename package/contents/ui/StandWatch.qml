/*
 *  SPDX-FileCopyrightText: 2026 Egon Greenberg
 *
 *  SPDX-License-Identifier: LGPL-2.0-or-later
 */
// Looks at a live stream's position every few seconds, and hands a stream
// whose position stands to the road every other death takes.
//
// StandLogic.js says what is watched, when standing is a verdict and how
// often to look: every five seconds, and four times a second while an error
// the player reported is fresh. Here
// are the timer, which runs while a live stream plays, the one look at a
// player that stopped by itself, what is remembered between two looks, and
// the question asked before the
// stream is handed over: a station whose order went unheard through a night
// is taken down at that door and not opened again.
import QtQuick
import QtMultimedia

import "StandLogic.js" as StandLogic

Item {
    id: watch

    // main.qml: isPlaying(), _tsPaused, _casting, _podPlayingKey,
    // _previewUrl, _alarmRings(), _orderLapsed() and _streamDied().
    property var app
    // The timeshift engine: relay, relayUrl, standIn, shifted and disarm().
    property var engine
    // The MediaPlayer: source, position, mediaStatus, playbackState, errorOccurred, pause() and stop().
    property var player
    property var kind

    readonly property bool watchPreview: !!app && app._previewUrl !== "" && !!kind && kind.blockedPreview
    // A relay that only stands in for the direct player is watched as that
    // player was: its tap is the station's own stream.
    readonly property bool standIn: !!engine && engine.standIn === true
    readonly property bool watchDirect: !!app && !!engine && !!player && StandLogic.watched({
        playing: app.isPlaying(), source: String(player.source), relayUrl: standIn ? "" : engine.relayUrl,
        relay: !standIn && engine.relay,
        shifted: engine.shifted, parked: app._tsPaused, casting: app._casting,
        episode: app._podPlayingKey !== "", audition: app._previewUrl !== "" && !watchPreview })
    // A live Ogg relay can run out of frames without an error or EndOfMedia.
    // Keep watching the current tap even after its writer has exited.
    readonly property bool watchRelay: !!app && !!engine && !!player && engine.relay
        && app.tsOnPausableTap === true && !engine.hlsRelay && !engine.shifted && !app._tsPaused
        && app._wantsPlaying && app.isPlaying() && !app.fadeStopInProgress
        && !app._casting && app._podPlayingKey === "" && app._previewUrl === ""
    readonly property bool watching: watchDirect || watchRelay
    property var _relayMem: null
    property int _outputCheck: -1
    onWatchRelayChanged: _relayMem = null

    // The timer's own word on whether it runs, for the tests and the bench.
    readonly property alias ticking: beat.running
    property var _mem: null
    // Has the player reported an error that the position has not outlived?
    // main.qml's _streamDied asks before it stops the player.
    readonly property bool erred: !!_mem && _mem.erredAt > 0
    // How often the timer looks: StandLogic.beatMs, asked after every look and every error.
    property int _beat: StandLogic.TICK_MS
    // Verdicts since the last ten minutes of unbroken sound.
    property int _strikes: 0
    property int _sourceGeneration: 0
    property int _startedGeneration: -1

    // These Supla playlists open buffered at zero, but Qt waits three
    // six-second segments before sending their first samples.
    // Setting zero once after buffering releases them at their original position.
    function _startBufferedHls(generation) {
        if (generation !== _sourceGeneration || generation === _startedGeneration || !app.isPlaying()
                || app._tsPaused || app._casting || app._podPlayingKey !== ""
                || (!app._wantsPlaying && app._previewUrl !== String(player.source))
                || player.mediaStatus !== MediaPlayer.BufferedMedia || !player.seekable
                || player.position !== 0 || player.duration !== 0) return;
        _startedGeneration = generation;
        player.setPosition(0);
    }

    // A watch is of one run of sound: what the player did before it began
    // vouches for nothing, and what it does after is another watch's.
    onWatchDirectChanged: { _begin(); _left = !watchDirect; }
    onWatchPreviewChanged: _begin()
    function _begin() {
        _mem = watchDirect ? StandLogic.begin(player.position, Date.now()) : null;
        _beat = StandLogic.TICK_MS;
    }

    function _full() {
        return player.mediaStatus === MediaPlayer.BufferedMedia || player.mediaStatus === MediaPlayer.BufferingMedia;
    }

    // One look at the position.
    // Contract: true when the stream was handed over as dead.
    function _look(nowMs) {
        if (watchRelay) {
            // Some connections deliver just a few frames. Waiting for the
            // usual startup distance would leave these playing silence.
            _relayMem = StandLogic.relayLook(_relayMem, player.position, nowMs);
            if (!_relayMem || !_relayMem.slow) return false;
            // Use the first slow interval for the check. Only its own
            // timeout may delay a retry, never a previous station's.
            if (!_relayMem.stalled || (_outputCheck >= 0 && engine.outputTimeout === _outputCheck)) {
                _outputCheck = engine.probeOutput();
                return false;
            }
            if (app._orderLapsed()) return false;
            _relayMem = null;
            console.log("[ARP] live Ogg relay stalled at " + player.position + " ms");
            const tap = engine.relayUrl;
            if (engine.relayPlaybackFell(nowMs, player.position, true)) return true;
            return _handOver(tap);
        }
        if (!watching) return false;
        var full = _full();
        // An alarm that rings: no verdict lengthens the wait for its next,
        // and none is counted against the listening that comes after it.
        var waking = app._alarmRings(nowMs) === true;
        var seen = StandLogic.look(_mem, player.position, nowMs, full, _strikes, waking);
        _mem = seen.mem;
        _beat = StandLogic.beatMs(_mem, nowMs);
        if (seen.forgiven) _strikes = 0;
        if (seen.stoodMs <= 0 || app._orderLapsed()) return false;
        if (app._previewUrl !== "") return kind.retryStalledPreview(nowMs);
        if (!waking) _strikes++;
        console.log("[ARP] position stood still for " + Math.round(seen.stoodMs / 1000)
                    + " s with a full buffer — the stream is taken for dead");
        // The buffer's writer drinks from the same station, and goes first:
        // the start that follows then arms a new one. Left up, it ended on
        // its own while that start was still waiting for the station, the
        // engine found nobody playing and the station came back with no
        // buffer at all (bench, a stall of forty seconds).
        return _directDied();
    }

    // A stand-in's station is named by its tap until the writer is gone.
    function _directDied() {
        if (standIn) return _handOver(engine.relayUrl);
        engine.disarm();
        return _handOver("");
    }

    // The failed address decides which replacement to try. Keep the tap's
    // mapping through that decision, then retire only the original tap.
    function _handOver(tap) {
        app._streamDied();
        if (tap && engine.relayUrl === tap) engine.disarm();
        return true;
    }

    // GStreamer can end a station without a word. The player stops, reports
    // no error and no end, and keeps its status: Buffering, thirteen seconds
    // after the station fell silent, or Buffered, when the connection was
    // reset (bench, 2026-12-24, Qt 6.12). Nothing above looks at a player
    // that is stopped, and the room stayed silent until somebody pressed Play.
    // A stop of the widget's own leaves the status at Loaded, or no source.
    // The watch of a live station has ended, and its address still stands.
    property bool _left: false

    // The look at what is left, once.
    // Contract: true when the station was handed over as dead.
    function _lookStopped() {
        if (!_left) return false;
        _left = false;
        // A watch also ends when the buffer's writer takes the station over, and then the player plays on.
        if (player.playbackState !== MediaPlayer.StoppedState || !_full() || !app._wantsPlaying || app._orderLapsed()) return false;
        console.log("[ARP] the player stopped without a word at " + player.position + " ms — the stream is taken for dead");
        // Qt's stop() passes over a player that already says it is stopped, and whatever was
        // opened on this one next stood at zero without a sound. After a pause the stop counts.
        player.pause();
        player.stop();
        return _directDied();
    }

    // The player reported an error at nowMs.
    function _erred(nowMs) {
        _mem = StandLogic.erred(_mem, nowMs);
        _beat = StandLogic.beatMs(_mem, nowMs);
    }

    Timer {
        id: beat
        interval: watch._beat
        repeat: true
        running: watch.watching
        onTriggered: watch._look(Date.now())
    }

    Timer {
        interval: 2000
        running: watch._left
        onTriggered: watch._lookStopped()
    }

    Connections {
        target: watch.player
        ignoreUnknownSignals: true
        function onSourceChanged() {
            watch._sourceGeneration++;
            watch._relayMem = null;
            watch._left = false;
        }
        function onMediaStatusChanged() {
            if (watch.player.mediaStatus === MediaPlayer.BufferedMedia
                    && /^https:\/\/aud-stream-(?:hitmix|loop|suomipop)\.nm-elemental\.nelonenmedia\.fi\/playlist-256000\.m3u8$/.test(String(watch.player.source)))
                Qt.callLater(watch._startBufferedHls, watch._sourceGeneration);
        }
        function onErrorOccurred() { watch._erred(Date.now()); }
    }
}
