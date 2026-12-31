// SPDX-FileCopyrightText: 2026 Egon Greenberg
// SPDX-License-Identifier: LGPL-2.0-or-later
import QtQuick
import "NameTrailLogic.js" as NameTrailLogic
import "RetryLogic.js" as RetryLogic

Item {
    id: trail
    required property var app
    required property var engine
    required property var clock
    required property var player

    property var rows: []
    property string preview: ""
    property bool endedName: false
    readonly property alias ticker: pollTimer
    readonly property bool buffered: !!(engine && engine.active && clock && !clock.tap)
    readonly property bool delayed: buffered && (app._tsPaused || engine.shifted)
    readonly property string target: buffered ? app._icyStreamTarget(engine.streamUrl) : ""
    property bool bare: true
    property double polledAt: 0
    property int polledStep: 0
    property double sleptMs: 0
    readonly property int pollMs: buffered ? NameTrailLogic.interval(app._stationPlaylist, app.thrifty, bare, target) : 10000
    // Plugging in starts a new interval. If we slept through the old one,
    // keep its clock until the first tick accounts for the missing time.
    onPollMsChanged: {
        const now = Date.now();
        if (pollTimer.running && !NameTrailLogic.skipped(polledAt, now, polledStep)) markPoll(now);
    }

    function markPoll(now) {
        polledAt = now;
        polledStep = pollMs;
    }

    // The writer's clock stands still over sleep. Once it stops for good,
    // the engine counts the seconds the broadcast has gone on without it.
    function remember(text, now) {
        // A live answer counts even before the writer started over by Live is up.
        if (!delayed && text !== null) heard(text);
        if (!buffered || !engine.writerUp) return false;
        const at = engine.slide ? engine._runNow(now) : now - engine.bufStartMs - sleptMs;
        if (text !== null) bare = text === "";
        return NameTrailLogic.remember(rows, at, text, engine.keepMs, now);
    }

    function poll() {
        if (pollTimer.running) app.getStreamInfo(engine.streamUrl, app.metadata, true, true);
    }

    function tick(now) {
        if (!engine.slide) sleptMs += NameTrailLogic.skipped(polledAt, now, polledStep);
        markPoll(now);
        poll();
    }

    // A recorder still hears the broadcast. Only a change there gets a line.
    function answer(cmd, url, text, now) {
        if (!engine.writerUp || url !== target) return null;
        // The first tick after sleep still has to bring the file clock up to date.
        if (!engine.slide && NameTrailLogic.skipped(polledAt, now, polledStep) > 0) return null;
        if (engine.titleAnswer(cmd.indexOf("--oggbuf") !== -1, text, url)) return null;
        if (text === "__NO_ICY__") {
            app._noIcySource = url;
            return null;
        }
        if (RetryLogic.stationPlaylistTitle(text) !== null || text === "__STATION_PLAYLIST_UNAVAILABLE__") app._stationPlaylist = true;
        const record = NameTrailLogic.title(text);
        const changed = remember(record, now);
        return changed && record && app.recording ? NameTrailLogic.recordingTrack(record, app.currentStation) : null;
    }

    Timer {
        id: pollTimer
        interval: trail.pollMs
        repeat: true
        running: trail.delayed && trail.engine.writerUp && trail.target !== "" && trail.app._noIcySource !== trail.target
        onRunningChanged: trail.markPoll(running ? Date.now() : 0)
        onTriggered: trail.tick(Date.now())
    }

    // A step changes the header at once. The first sound there can have
    // the very same name, so it won't raise another metadata change.
    function heard(text) {
        if (!preview) return;
        // A reply landing while a Stop fades out confirms nothing anybody will hear.
        if (text === preview && text === app.metadata && !app.fadeStopInProgress)
            app._pushHistory(app.trackArtist, app.trackTitle, app.currentStation);
        preview = "";
    }

    function show(text, stepping) {
        if (text === null) return;
        if (stepping) preview = text;
        else heard(text);
        if (text !== app.metadata) app.metadata = text;
    }

    function follow(now, stepMs) {
        if (!delayed || !rows.length) return;
        if (!(stepMs >= 0) && (app._tsPaused || !app.isPlaying() || app._tsPendingSeekUrl || engine._stage)) return;
        const edge = engine.slide ? engine.runMs + engine.goneMs : now - engine.bufStartMs;
        // A park's place is one in the buffer already; the single file takes it for the player's.
        const at = edge - engine.behindMs(stepMs >= 0 ? stepMs : engine.tapPosition(player.position), now, stepMs);
        let text = NameTrailLogic.atTime(rows, at);
        // Before the first answer the header stays as it is. If a published end has emptied it,
        // the first song goes back up: that is the best guess for what played just before.
        // Trimming can move the first row's start past its published end. From that end on the song
        // is over, though no row reaches back to the place.
        if (text !== null) endedName = NameTrailLogic.ended(rows, at);
        else if (at >= rows[0].end) { text = ""; endedName = true; }
        else if (endedName && app.metadata === "") text = rows[0].text;
        show(text, stepMs >= 0);
    }

    // A pause between Live and the station's answer would keep the old place's name; the trail knows better.
    // A header Live has emptied has no old name, and with no published end the trail can't tell that its last song is over.
    onDelayedChanged: if (delayed && app._tsPaused && engine.liveReturnAt > 0 && app.metadata !== "") follow(Date.now(), engine.shiftPosMs)

    Connections {
        target: trail.delayed && !trail.engine.slide ? trail.player : null
        function onPositionChanged() { if (trail.player.position > 0) trail.follow(Date.now()) }
    }

    Connections {
        target: trail.engine
        ignoreUnknownSignals: true
        function onActiveChanged() {
            // The preview stays: a buffer can go before the station has confirmed the song on screen.
            if (!trail.engine.active) { trail.rows = []; trail.bare = true; trail.sleptMs = 0; trail.endedName = false; }
        }
        function onPlaceMsChanged() {
            if (trail.engine.slide && trail.engine.placeMs >= 0) trail.follow(Date.now());
        }
        function on_WantMsChanged() {
            if (trail.engine._wantMs >= 0) trail.follow(Date.now(), trail.engine._wantMs);
        }
        function onShiftPosMsChanged() {
            if (trail.engine.slide && trail.app._tsPaused && trail.engine.shiftPosMs >= 0)
                trail.follow(Date.now(), trail.engine.shiftPosMs);
        }
        function onLiveReturnAtChanged() {
            // Up at once, but it may have ended already: history waits for the station's word.
            if (trail.buffered && trail.engine.liveReturnAt > 0)
                trail.show(NameTrailLogic.latest(trail.rows, trail.engine.liveReturnAt, pollTimer.interval), true);
        }
    }
}
