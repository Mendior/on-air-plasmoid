/*
 *  SPDX-FileCopyrightText: 2026 Egon Greenberg
 *
 *  SPDX-License-Identifier: LGPL-2.0-or-later
 */
// The station plays and the outage is over, both read off the player's clock:
// BufferedMedia may come minutes late or never. PlayProofLogic.js counts,
// main.qml acts.
import QtQuick
import QtMultimedia

import "PlayProofLogic.js" as PlayProofLogic
import "PlaylistLogic.js" as PlaylistLogic

Item {
    id: proof

    // main.qml: _stationPlays(), _outageOver(), _streamDied() and _podPlayingUrl.
    property var app
    // The timeshift engine: shifted and disarm().
    property var engine
    // The MediaPlayer: source, position, hasAudio, playbackState and mediaStatus.
    property var player
    property var nowMs: function() { return Date.now() }
    property var _run: PlayProofLogic.fresh()

    // The player was given a playlist's address and plays the list's own text: the clock runs, nothing
    // sounds, and no watch minds. The heal road opens the station again and reads the list first.
    function _listOpened(src) {
        if (proof.player.source.toString() !== src || proof.player.hasAudio !== false
            || proof.player.playbackState !== MediaPlayer.PlayingState) return
        console.log("[ARP] the playlist itself was opened and there is no sound in it")
        proof.engine.disarm()   // what it keeps is the list
        proof.app._streamDied()
    }

    Connections {
        target: proof.player
        ignoreUnknownSignals: true
        function onSourceChanged() { proof._run = PlayProofLogic.fresh() }
        function onPlaybackStateChanged() {
            if (proof.player.playbackState === MediaPlayer.StoppedState) proof._run = PlayProofLogic.fresh()
            else if (proof.player.playbackState === MediaPlayer.PausedState) PlayProofLogic.broke(proof._run)
        }
        function onMediaStatusChanged() {
            if (proof.player.mediaStatus === MediaPlayer.StalledMedia) PlayProofLogic.broke(proof._run)
            // main.qml counts a filled buffer itself, on a player that plays.
            else if (proof.player.mediaStatus === MediaPlayer.BufferedMedia && proof.player.playbackState === MediaPlayer.PlayingState) proof._run.heard = true
        }
        function onPositionChanged() {
            // Behind live the clock runs on kept audio, which says nothing about the station.
            const src = proof.player.source.toString()
            if (proof.engine.shifted || src.indexOf("file://") === 0 || src === proof.app._podPlayingUrl) {
                PlayProofLogic.broke(proof._run)
                return
            }
            // Both backends know the sound before the clock starts. Later on a track may come and go.
            if (proof.player.hasAudio === false && proof.player.position > 0 && proof._run.total === 0
                && PlaylistLogic.isWrapper(src)) {
                Qt.callLater(proof._listOpened, src)
                return
            }
            const crossed = PlayProofLogic.step(proof._run, proof.player.position, proof.nowMs())
            if (crossed.steady) proof.app._outageOver()
            if (crossed.heard) proof.app._stationPlays()
        }
    }
}
