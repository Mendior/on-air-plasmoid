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

Item {
    id: proof

    // main.qml: _stationPlays(), _outageOver() and _podPlayingUrl.
    property var app
    // The timeshift engine: shifted.
    property var engine
    // The MediaPlayer: source, position, playbackState and mediaStatus.
    property var player
    property var nowMs: function() { return Date.now() }
    property var _run: PlayProofLogic.fresh()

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
            // main.qml counts a filled buffer itself.
            else if (proof.player.mediaStatus === MediaPlayer.BufferedMedia) proof._run.heard = true
        }
        function onPositionChanged() {
            // Behind live the clock runs on kept audio, which says nothing about the station.
            const src = proof.player.source.toString()
            if (proof.engine.shifted || src.indexOf("file://") === 0 || src === proof.app._podPlayingUrl) {
                PlayProofLogic.broke(proof._run)
                return
            }
            const crossed = PlayProofLogic.step(proof._run, proof.player.position, proof.nowMs())
            if (crossed.steady) proof.app._outageOver()
            if (crossed.heard) proof.app._stationPlays()
        }
    }
}
