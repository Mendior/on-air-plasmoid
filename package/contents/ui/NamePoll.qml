/*
 *  SPDX-FileCopyrightText: 2026 Egon Greenberg
 *
 *  SPDX-License-Identifier: LGPL-2.0-or-later
 */
// The song name's early question and its timers: the poll, the quick retry
// after an empty answer and the five-minute recheck of a station written off.
// TitlePollLogic.js decides; main.qml's getStreamInfo asks.
import QtQuick
import QtMultimedia

import "RetryLogic.js" as RetryLogic
import "TitlePollLogic.js" as TitlePollLogic

Item {
    id: names

    // main.qml: isPlaying(), isError, getStreamInfo(), _icyStreamTarget(), metadata, trackTitle,
    // currentStation, thrifty, _stationPlaylist, _qtMetaWorks, _noIcySource, _icyEmptyCount and
    // _podPlayingUrl.
    property var app
    // The timeshift engine: shifted and _bufTitleMisses.
    property var engine
    // The HitMix clock: tap.
    property var clock
    // The MediaPlayer: source, position and mediaStatus.
    property var player

    readonly property alias ticker: infoTimer
    readonly property alias retry: fastRetryTimer
    readonly property alias recheck: noIcyRecheck
    readonly property alias trail: nameTrail
    property var _source: TitlePollLogic.fresh(0)
    property string recheckFor: ""
    readonly property string liveTarget: nameTrail.buffered && !nameTrail.delayed ? nameTrail.target : ""

    // Live can replace the tap. Wait for the station to own a buffer again.
    onLiveTargetChanged: {
        if (!liveTarget || !recheckFor) return;
        if (liveTarget === recheckFor && app._noIcySource === recheckFor) noIcyRecheck.restart();
        recheckFor = "";
    }

    NameTrail {
        id: nameTrail
        app: names.app
        engine: names.engine
        clock: names.clock
        player: names.player
        onDelayedChanged: {
            if (!buffered && !names.engine.liveReturnAt) names.recheckFor = "";
            if (!delayed) return;
            names.recheckFor = noIcyRecheck.running ? names.app._noIcySource : "";
            infoTimer.stop();
            fastRetryTimer.stop();
            noIcyRecheck.stop();
        }
    }

    Connections {
        target: names.player
        ignoreUnknownSignals: true
        function onSourceChanged() { names._source = TitlePollLogic.fresh(Date.now()) }
        // A stall retry stops and plays the same address: a new connection all the same.
        function onPlaybackStateChanged() { if (names.player.playbackState === MediaPlayer.StoppedState) names._source = TitlePollLogic.fresh(Date.now()) }
        function onPositionChanged() { if (names.player.position > 0) names._moved(false) }
        function onMediaStatusChanged() { if (names.player.mediaStatus === MediaPlayer.BufferedMedia) names._moved(true) }
    }

    // No name is asked for where the player brings its own, behind live (the reader answers for the
    // broadcast; HitMix alone knows the air time of what is decoded), for a file or an episode.
    function _moved(filled) {
        if (!app.isPlaying() || app.isError || app._qtMetaWorks || (engine.shifted && !clock.tap)) return;
        const src = player.source.toString();
        if (src === "" || src.indexOf("file://") === 0 || src === app._podPlayingUrl) return;
        const step = TitlePollLogic.step(_source, filled);
        if (step === "") return;
        // Compare the address, not truthiness: the bitrate fallback swaps the source without a new
        // start, and the old pin must not silence the new stream.
        const pinned = app._noIcySource === app._icyStreamTarget(player.source);
        // The early question starts the poll's step afresh: the next tick comes a whole step later.
        if (!pinned && step === "first") infoTimer.restart();
        else if (!pinned && !infoTimer.running) infoTimer.start();
        if (step !== "filled") app.getStreamInfo(player.source, app.metadata);
    }

    // An answer for the station at url with no name in it; fromBuffer says the buffer file was read.
    function blank(url, fromBuffer) {
        const verdict = TitlePollLogic.blank({ bare: app.currentStation !== "" && app.trackTitle === "",
                                               ageMs: Date.now() - _source.at, empties: app._icyEmptyCount,
                                               fromBuffer: fromBuffer, misses: engine._bufTitleMisses,
                                               limit: RetryLogic.blankTitleLimit(url) });
        app._icyEmptyCount = verdict.empties;
        if (verdict.pin) {
            // The server gives no usable title (UA filter, placeholder), so it is not polled for ever.
            app._noIcySource = url;
            infoTimer.stop();
            fastRetryTimer.stop();
            noIcyRecheck.restart();
        } else if (verdict.retryMs > 0) {
            fastRetryTimer.interval = verdict.retryMs;
            fastRetryTimer.restart();
        }
    }

    Timer {
        id: infoTimer
        interval: names.app ? RetryLogic.titlePollInterval(names.app._stationPlaylist, names.app.thrifty,
                                                           names.app.trackTitle === "",
                                                           names.app._icyStreamTarget(names.player.source)) : 5000
        repeat: true
        triggeredOnStart: false
        onTriggered: {
            if (!names.app.isPlaying() || names.app.isError) return;
            if (names.app._qtMetaWorks
                || (names.app._noIcySource && names.app._noIcySource === names.app._icyStreamTarget(names.player.source))) {
                infoTimer.stop();
                return;
            }
            names.app.getStreamInfo(names.player.source, names.app.metadata, true);
        }
    }

    // A blank start (an ad) is no verdict for the evening (issue #10), so the pin is lifted after five minutes.
    Timer {
        id: noIcyRecheck
        interval: 5 * 60 * 1000
        repeat: false
        onTriggered: {
            if (!names.app.isPlaying() || names.app.isError || names.app._qtMetaWorks) return;
            if (names.app._noIcySource !== names.app._icyStreamTarget(names.player.source)) return;
            names.app._noIcySource = "";
            names.app._icyEmptyCount = 3;
            infoTimer.start();
            names.app.getStreamInfo(names.player.source, names.app.metadata);
        }
    }

    Timer {
        id: fastRetryTimer
        interval: 2000
        repeat: false
        running: false
        onTriggered: {
            if (names.app.isPlaying() && !names.app.isError)
                names.app.getStreamInfo(names.player.source, names.app.metadata);
        }
    }
}
