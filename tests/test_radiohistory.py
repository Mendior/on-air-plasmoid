# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""The radio's own file still plays a station. A recording takes its names live."""

from pathlib import Path

from qmlblocks import UI, block, run_qml
from test_name_roads import HARNESS, _lifted


def _radio(ui: Path = UI) -> str:
    """Keep the applet's history, reader and player handlers together."""
    main = (ui / "main.qml").read_text(encoding="utf-8")
    qml = HARNESS[: HARNESS.index("    function init()")]
    for key, text in _lifted(main).items():
        qml = qml.replace(f"@{key.upper()}@", text)
    engine = block(qml, "id: timeshift")
    qml = qml.replace(
        engine, "    TimeshiftEngine { id: timeshift; app: root; cfg: root.cfg }"
    )
    qml = qml.replace(
        "function artClear() {}",
        """
        function artClear() { root.sleeve = "" }
        function artClearUnless(key) { root.sleeve = key }
        function debounceStop() {}
        function debounceRestart(first) {}
        """,
    )
    switch = main.index(
        "        // Clear NO_ICY guard", main.index("    function startWithFade(")
    )
    return (
        'import "ui/TrackLogic.js" as TrackLogic\nimport "ui/FaviconLogic.js" as FaviconLogic\n'
        + qml
        + """
    property string trackArtist: ""
    property string _lookupTitle: ""
    property string _streamImage: ""
    property string _playlistCover: ""
    property string sleeve: ""
    property string _artPendingKey: ""
    property string _artLookupPendingRaw: ""
    property string _podPlayingKey: ""
    property bool tsOnPausableTap: false
    property bool recording: true
    property string _qtMetaFirstTitle: ""
    property string tagText: ""
    QtObject { id: metaData; function value(key) { return root.tagText } }
    function upstreamSourceString() { return station }
    property var written: []
    property var lags: []
    ListModel { id: historyModel }
    Timer { id: historyPersistTimer }
    QtObject {
        id: recordingEngine
        function noteTrack(url, artist, song, lag) {
            if (url !== root.station) return
            root.written.push(song)
            root.lags.push(lag === undefined ? 0 : lag)
        }
    }
    function exec(cmd) {}
    function _liftOwnMute() {}
    function tsPlayLive(url, asked) { _tsPaused = false }
    function init() {
        failOnWarning(/.?/)
        timeshift.reset(false)
        noIcyRecheck.stop()
        thrifty = false; _currentResolvedUrl = station; _tsPendingSeekUrl = ""
        _wantsPlaying = true; _previewUrl = ""
        timeshift.bufPath = ""; timeshift.relayOggFamily = false
        timeshift.liveTitleSeen()
        _tsPaused = false; _qtMetaWorks = false; _qtMetaFirstTitle = ""
        hitMixClock.tap = false; _stationPlaylist = false
        metadata = ""; historyModel.clear(); written = []; lags = []; sent = []
        _icyInFlight = false; _icyRouteFrom = -1; _noIcySource = ""; _icyTitled = ""
        start(station)
        infoTimer.stop()
    }
"""
        + block(main, "id: playlistEnd")
        + "\n"
        + "\n".join(
            block(main, "function " + name + "(")
            for name in (
                "_pushHistory",
                "_preCleanTrack",
                "parseTrackString",
                "trackArtistTitleKey",
            )
        )
        + "\n"
        + block(main, "onMetadataChanged: function()")
        .replace("Plasmoid.configuration.", "cfg.")
        .replace("Plasmoid.title", "widgetTitle")
        + "\n    function playerTag()\n"
        + block(main, "onMetaDataChanged: {").split(":", 1)[1]
        + "\n    function switchStation(station) {\n"
        + main[
            switch : main.index("        // A mute stands through a start", switch)
        ].replace("Plasmoid.title", "widgetTitle")
        + "        if (!station.relay) { playMusic.source = station.hostname; playMusic.play() }\n    }\n"
    )


def test_radio_history(tmp_path: Path) -> None:
    """A list and a single file both keep the songs in the order heard."""
    run_qml(
        tmp_path,
        _radio()
        + """
    function test_radio_history_data() {
        return [
            {tag: "live", address: station, rows: 3},
            {tag: "single file", address: "file:///tmp/buffer.mka", behind: true, rows: 3},
            {tag: "sliding buffer", address: "file:///tmp/play-1.m3u8", behind: true, rows: 3},
            {tag: "relay", address: tap, behind: true, rows: 3},
            {tag: "own file", address: "file:///tmp/album.mp3", rows: 0},
            {tag: "recording", address: "file:///tmp/saved.mka", behind: true, other: true, rows: 0},
            {tag: "episode", address: "file:///tmp/episode.mp3", rows: 0}
        ]
    }
    function test_radio_history(data) {
        timeshift.active = !!data.behind
        timeshift.shifted = !!data.behind
        timeshift.bufPath = data.other ? "/tmp/other" : data.address.slice(7)
        playMusic.source = data.address
        const songs = ["Willow", "Birch", "Rowan"]
        for (const song of songs) {
            metadata = "Meadows - " + song + "\\t"
            compare(trackTitle, song)
        }
        metadata = "Meadows - Willow\\t"
        compare(historyModel.count, data.rows)
        for (let i = 0; i < data.rows; i++)
            compare(historyModel.get(i).trackName, songs[2-i])
    }
    function test_an_instant_recording_never_logs_the_song_replayed_on_the_tap() {
        timeshift.active = true; timeshift.relay = true; timeshift.relayPort = 34567
        timeshift.streamUrl = station; playMusic.source = timeshift.relayUrl
        metadata = "Meadows - Rowan\\t"
        timeshift.shifted = true
        metadata = "Meadows - Willow\\t"
        compare(written, ["Rowan"])
    }
}
""",
    )


def test_buffered_names(tmp_path: Path) -> None:
    """Only the live reader knows about a song before its audio reaches the player."""
    main = (UI / "main.qml").read_text(encoding="utf-8")
    run_qml(
        tmp_path,
        _radio().replace(
            "function finishSong() {}",
            "function finishSong() {}\n        function allowSong(song, cmd) { return true }",
        )
        + block(main, "function timeshiftBackToLive(")
        + """
    readonly property var trail: namePoll.trail
    property var _titleTurn: ({})
    function _orderGiven() {}
    function tsBufferDir() { return "/tmp/radio" }
    function tsServeScriptPath() { return "/tmp/relayserve.py" }
    function tsPlayBuffer(url, pos) {
        _tsPaused = false; playMusic.stop(); playMusic.source = url
        _tsPendingSeekUrl = url
    }
    function openBuffer(first) {
        timeshift.streamUrl = station; timeshift.active = true
        timeshift.bufStartMs = Date.now() - 60000
        timeshift.keepMs = 3600000; timeshift.slide = true; timeshift.writerUp = true
        timeshift.slideDir = "/tmp/radio"; timeshift.listLast = 999
        timeshift.runMs = 10000
        getStreamInfo(station, "")
        answer(commands("reader.py")[0], first || "Meadows - Willow\\t")
        compare(trackTitle, "Willow")
    }
    function park() {
        timeshift.shiftPosMs = timeshift.runMs
        _tsPaused = true; playMusic.source = ""; playMusic.stop()
    }
    function resume(at) {
        timeshift.placeMs = at; timeshift.bufPath = "/tmp/play.m3u8"
        timeshift.shifted = true; _tsPaused = false
        playMusic.source = "file://" + timeshift.bufPath; playMusic.play()
    }
    function received(at, text) {
        timeshift.runMs = at
        const n = asked()
        namePoll.trail.ticker.triggered()
        compare(asked(), n + 1, "the writer is still on the station")
        compare(_icyQueryUrl, station)
        answer(commands("reader.py")[n], text)
    }
    function liveAnswer(text) {
        start(station)
        const n = asked()
        getStreamInfo(station, "", true)
        answer(commands("reader.py")[n], text)
    }
    function pauseTap(recheck) {
        timeshift.slide = false; timeshift.relay = true; timeshift.relayPort = 34567
        playMusic.source = timeshift.relayUrl; playMusic.play()
        _noIcySource = station
        if (recheck) noIcyRecheck.restart()
        timeshift.shiftPosMs = 10000; _tsPaused = true
        playMusic.playbackState = MediaPlayer.PausedState
        verify(!noIcyRecheck.running)
    }
    function test_a_blank_start_still_gets_another_chance_after_two_pauses() {
        openBuffer(); pauseTap(true)
        _tsPaused = false; playMusic.play()
        verify(noIcyRecheck.running)
        pauseTap(false)
        timeshift.shifted = true; _tsPaused = false; playMusic.play()
        verify(!noIcyRecheck.running)
        timeshiftBackToLive()
        verify(noIcyRecheck.running)
        timeshift.relayPort = 34568; tsPlayRelay(timeshift.relayUrl)
        const n = asked()
        noIcyRecheck.triggered()
        compare(_noIcySource, "")
        compare(asked(), n + 1)
    }
    function test_a_pause_does_not_invent_a_recheck() {
        openBuffer(); pauseTap(false)
        _tsPaused = false; playMusic.play()
        verify(!noIcyRecheck.running)
    }
    function test_live_can_replace_a_preview_tap_without_losing_its_recheck() {
        openBuffer(); _previewUrl = station; _wantsPlaying = false
        pauseTap(true)
        timeshift.shifted = true; _tsPaused = false; playMusic.play()
        timeshiftBackToLive()
        verify(noIcyRecheck.running)
    }
    function test_stop_cancels_the_parked_recheck() {
        openBuffer(); pauseTap(true)
        _wantsPlaying = false; timeshift.disarm(); _tsPaused = false
        verify(!noIcyRecheck.running)
        _wantsPlaying = true
        verify(timeshift.armRelay(station, "Radio", Date.now()))
        verify(!noIcyRecheck.running)
    }
    function test_another_station_cannot_inherit_the_recheck() {
        openBuffer(); pauseTap(true)
        _currentResolvedUrl = other
        switchStation({name: "other", hostname: other})
        timeshift.disarm()
        verify(!noIcyRecheck.running)
        verify(timeshift.armRelay(other, "other", Date.now()))
        verify(!noIcyRecheck.running)
    }
    function test_live_takes_down_the_last_cover_during_talk() {
        openBuffer(); park(); verify(sleeve !== "")
        received(20000, "__ICY_CLEAR__")
        timeshiftBackToLive()
        compare(trackTitle, "")
        compare(sleeve, "")
        liveAnswer("__ICY_CLEAR__")
        compare(sleeve, "")
    }
    function test_a_local_cover_stays_through_pause_and_empty_tags() {
        playMusic.source = "file:///tmp/album.mp3"
        _localArtForSource = playMusic.source; sleeve = "album"
        metadata = "Meadows - Willow\\t"
        playMusic.playbackState = MediaPlayer.PausedState
        metadata = ""
        compare(sleeve, "album")
        playMusic.play()
        compare(sleeve, "album")
    }
    function threeMoreSongs() {
        openBuffer(); park()
        received(40000, "Meadows - Birch\\t")
        received(70000, "Meadows - Rowan\\t")
        received(100000, "Meadows - Cedar\\t")
    }
    function test_parked_steps_show_each_name_but_only_play_writes_history() {
        threeMoreSongs()
        for (const song of ["Birch", "Rowan", "Cedar"]) {
            verify(timeshift.stepGesture(30000, Date.now()))
            compare(trackTitle, song)
        }
        compare(historyModel.count, 1)
        resume(100000); timeshift.placeMs += 1000
        compare(historyModel.count, 2)
        compare(historyModel.get(0).trackName, "Cedar")
        verify(timeshift.parkInPlace()); _tsPaused = true; playMusic.stop()
        resume(101000); timeshift.placeMs += 1000
        compare(historyModel.count, 2)
    }
    function test_live_confirms_a_parked_step_after_the_last_answer_went_stale_data() {
        return [{tag: "reader"}, {tag: "player"}]
    }
    function test_live_confirms_a_parked_step_after_the_last_answer_went_stale(data) {
        threeMoreSongs()
        verify(timeshift.stepGesture(90000, Date.now()))
        compare(trackTitle, "Cedar")
        compare(historyModel.count, 1)
        _tsPaused = false; timeshift.backToLive(Date.now() + 20000, true)
        if (data.tag === "reader") liveAnswer("Meadows - Cedar\\t")
        else { start(station); tagText = "Meadows - Cedar"; playerTag() }
        compare(historyModel.count, 2)
        compare(historyModel.get(0).trackName, "Cedar")
    }
    function openList() {
        timeshift.handleExec(": TS_HAVE; #" + timeshift._haveSeq, "__TS_HAVE__ first=0 last=49", Date.now())
        timeshift.handleExec(": TS_LIST; #" + timeshift._listSeq, "__TS_LIST__ last=49", Date.now())
    }
    function test_play_can_reach_live_when_the_list_is_too_short() {
        threeMoreSongs()
        verify(timeshift.resumeGesture(Date.now()))
        timeshift.handleExec(": TS_HAVE; #" + timeshift._haveSeq, "__TS_HAVE__ first=0 last=0", Date.now())
        liveAnswer("Meadows - Cedar\\t")
        compare(trackTitle, "Cedar")
        compare(historyModel.count, 2)
        compare(historyModel.get(0).trackName, "Cedar")
    }
    function test_one_step_waits_for_the_new_list_to_play() {
        threeMoreSongs(); resume(10000)
        verify(timeshift.stepGesture(30000, Date.now()))
        openList()
        compare(historyModel.count, 1)
        _tsPendingSeekUrl = ""; playMusic.play(); timeshift.placeMs += 1000
        compare(historyModel.count, 2)
        compare(historyModel.get(0).trackName, "Birch")
    }
    function test_quick_steps_while_playing_leave_out_the_song_in_between() {
        threeMoreSongs(); resume(10000)
        verify(timeshift.stepGesture(30000, Date.now()))
        compare(trackTitle, "Birch")
        compare(historyModel.count, 1)
        verify(timeshift.stepGesture(30000, Date.now()))
        compare(trackTitle, "Rowan")
        compare(historyModel.count, 1)
        openList()
        compare(timeshift.placeMs, 70000)
        compare(historyModel.count, 1)
        playMusic.play(); timeshift.placeMs += 1000
        compare(historyModel.count, 1, "The player still owes a seek")
        _tsPendingSeekUrl = ""; timeshift.placeMs += 1000
        compare(historyModel.count, 2)
        compare(historyModel.get(0).trackName, "Rowan")
        timeshift.placeMs = 100000
        compare(historyModel.count, 3)
        compare(historyModel.get(0).trackName, "Cedar")
        historyModel.clear(); timeshift.placeMs += 1000
        compare(historyModel.count, 0)
    }
    function test_live_uses_the_published_end_even_if_the_reader_repeats_the_name() {
        const end = Math.floor(Date.now() / 1000) + 50
        const song = "__STATION_PLAYLIST__\\nMeadows\\tBirch\\t" + end
        openBuffer(); park(); received(20000, song); resume(10000)
        timeshiftBackToLive(); liveAnswer(song)
        compare(trackTitle, "Birch")
        verify(playlistEnd.running)
        playlistEnd.triggered()
        compare(trackTitle, "")
    }
    function test_a_live_deadline_waits_while_the_listener_is_behind() {
        const song = "__STATION_PLAYLIST__\\nMeadows\\tWillow\\t" + (Math.floor(Date.now() / 1000) + 50)
        openBuffer(song); verify(playlistEnd.running)
        park(); verify(!playlistEnd.running)
        received(20000, song); resume(10000); timeshift.placeMs = 20000
        verify(!playlistEnd.running)
        timeshiftBackToLive()
        verify(playlistEnd.running, "The same song is still on air")
    }
    function test_a_listener_behind_live_loses_the_name_at_the_songs_end() {
        const song = "__STATION_PLAYLIST__\\nMeadows\\tWillow\\t" + (Math.floor(Date.now() / 1000) + 50)
        openBuffer(song); park(); resume(10000)
        timeshift.runMs = 90000   // the writer has gone on; the listener has not
        timeshift.placeMs = 40000
        compare(trackTitle, "Willow")
        timeshift.placeMs = 70000
        compare(trackTitle, "")
        timeshift.placeMs = 40000
        compare(trackTitle, "Willow")
    }
    function test_a_step_to_before_the_first_answer_brings_back_the_song_the_trail_took_down_data() {
        return [{tag: "parked"}, {tag: "playing"}, {tag: "single file"}]
    }
    function test_a_step_to_before_the_first_answer_brings_back_the_song_the_trail_took_down(data) {
        openBuffer(playlist("Willow", 15)); park()
        received(60000, playlist("Birch", 300))
        timeshift.runMs = 90000
        if (data.tag === "single file") {
            // No step gesture here: the player's own position is the place.
            timeshift.slide = false; resume(10000)
            playMusic.position = 30000
            compare(trackTitle, "")
            playMusic.position = 2000
        } else {
            if (data.tag === "playing") { resume(10000); timeshift.placeMs = 30000 }
            else timeshift.shiftPosMs = 40000
            compare(trackTitle, "")
            verify(timeshift.stepGesture(data.tag === "playing" ? -30000 : -40000, Date.now()))
        }
        compare(trackTitle, "Willow")
        if (data.tag === "playing") {
            openList(); _tsPendingSeekUrl = ""; playMusic.play()
            timeshift.placeMs = 2000
            compare(trackTitle, "Willow")
            timeshift.placeMs = 12000
            compare(trackTitle, "Willow")
            timeshift.placeMs = 40000
            compare(trackTitle, "")
        }
        compare(historyModel.count, 1)
    }
    function test_a_name_from_another_road_is_left_alone_before_the_first_answer() {
        openBuffer(playlist("Willow", 15)); park()
        timeshift.runMs = 90000; timeshift.shiftPosMs = 40000
        compare(trackTitle, "")
        metadata = "Meadows - Rowan"
        timeshift.shiftPosMs = 0
        compare(trackTitle, "Rowan")
    }
    function test_a_step_to_before_a_song_that_followed_a_break_stays_empty() {
        openBuffer()
        trail.rows = []; metadata = ""
        park()
        received(40000, playlist("Birch", 300))
        timeshift.shiftPosMs = 30000
        compare(trackTitle, "")
        timeshift.shiftPosMs = 0
        compare(trackTitle, "")
    }
    function test_a_talk_break_seen_after_an_ended_song_stays_empty_further_back() {
        openBuffer(playlist("Willow", 15)); park()
        received(40000, "__ICY_CLEAR__")
        timeshift.shiftPosMs = 30000
        compare(trackTitle, "")
        timeshift.shiftPosMs = 45000
        compare(trackTitle, "")
        timeshift.shiftPosMs = 0
        compare(trackTitle, "")
    }
    function test_a_new_buffer_forgets_that_the_last_one_took_a_song_down() {
        openBuffer(playlist("Willow", 15)); park()
        timeshift.runMs = 90000; timeshift.shiftPosMs = 40000
        compare(trackTitle, "")
        timeshift.active = false
        timeshift.active = true
        received(95000, playlist("Birch", 300))
        metadata = ""
        timeshift.shiftPosMs = 30000
        compare(trackTitle, "")
    }
    // Trimming has moved the first row's start past its song's end, so there is a
    // stretch behind the window where that song is already over.
    function trimmedPastTheEnd() {
        openBuffer(playlist("Willow", 90)); timeshift.keepMs = 300000; park()
        received(250000, playlist("Birch", 300)); received(420000, playlist("Birch", 130))
        compare(trail.rows[0].at, 120000)
    }
    function test_a_step_past_the_windows_start_does_not_bring_back_a_song_that_had_ended() {
        trimmedPastTheEnd()
        timeshift.shiftPosMs = 130000
        compare(trackTitle, "")
        verify(timeshift.stepGesture(-30000, Date.now()))
        compare(trackTitle, "", "over by then")
        verify(timeshift.stepGesture(-30000, Date.now()))
        compare(trackTitle, "Willow")
        verify(timeshift.stepGesture(30000, Date.now()))
        compare(trackTitle, "", "over again")
        compare(historyModel.count, 1)
    }
    // A long park ends the capture by itself. That is the state the listener is
    // most often in by the time the window has trimmed past a song's end.
    function test_a_song_that_had_ended_stays_away_after_a_long_pause_stopped_the_capture() {
        trimmedPastTheEnd()
        timeshift.shiftPosMs = 130000
        compare(trackTitle, "")
        const now = Date.now()
        timeshift._beat(now); timeshift._beat(now + 1000)
        verify(!timeshift.writerUp); verify(timeshift.slideFrozen); verify(timeshift.active)
        compare(timeshift.goneMs, 1000)
        verify(timeshift.stepGesture(-30000, Date.now()))
        compare(trackTitle, "", "over by then")
        verify(timeshift.stepGesture(-30000, Date.now()))
        compare(trackTitle, "Willow")
        verify(timeshift.stepGesture(30000, Date.now()))
        compare(trackTitle, "", "over again")
        compare(historyModel.count, 1)
    }
    function test_behind_the_windows_start_the_name_goes_at_the_end_itself() {
        trimmedPastTheEnd()
        trail.rows[0].end = 100000   // the list gives whole seconds, so pin it
        timeshift.shiftPosMs = 130000
        timeshift.shiftPosMs = 99999
        compare(trackTitle, "Willow")
        timeshift.shiftPosMs = 100000
        compare(trackTitle, "")
    }
    function test_a_jump_to_between_the_end_and_the_windows_start_can_step_back_to_the_song() {
        trimmedPastTheEnd()
        timeshift.shiftPosMs = 70000
        compare(trackTitle, "Willow")
        compare(trail.endedName, false)
        timeshift.shiftPosMs = 110000
        compare(trackTitle, "")
        timeshift.shiftPosMs = 70000
        compare(trackTitle, "Willow")
    }
    function test_the_name_stays_down_behind_the_windows_start_while_audio_plays_data() {
        return [{tag: "playing"}, {tag: "single file"}]
    }
    function test_the_name_stays_down_behind_the_windows_start_while_audio_plays(data) {
        trimmedPastTheEnd()
        if (data.tag === "playing") {
            resume(130000); timeshift.placeMs = 130001
            compare(trackTitle, "")
            verify(timeshift.stepGesture(-30000, Date.now()))
            compare(trackTitle, "", "over by then")
            verify(timeshift.stepGesture(-30000, Date.now()))
            compare(trackTitle, "Willow")
            // a second press while that list is still on its way
            verify(timeshift.stepGesture(30000, Date.now()))
            compare(trackTitle, "", "over before the list is up")
            verify(timeshift.stepGesture(-30000, Date.now()))
            compare(trackTitle, "Willow")
            // the new list is playing: now it is the place itself that moves
            openList(); _tsPendingSeekUrl = ""; playMusic.play()
            timeshift.placeMs = 105000
            compare(trackTitle, "", "over again")
        } else {
            // the file's clock runs from its start, and the player's position is the place
            timeshift.slide = false; timeshift.bufStartMs = Date.now() - 430000
            resume(130000)
            playMusic.position = 130000
            compare(trackTitle, "")
            playMusic.position = 105000
            compare(trackTitle, "", "over by then")
            playMusic.position = 70000
            compare(trackTitle, "Willow")
            playMusic.position = 105000
            compare(trackTitle, "", "over again")
        }
        compare(historyModel.count, 1)
    }
    function test_an_answer_that_slept_in_transit_cannot_erase_the_file() {
        openBuffer(); timeshift.slide = false; park()
        received(20000, "Meadows - Birch\\t")
        trail.poll()
        trail.polledAt -= 28800000; timeshift.bufStartMs -= 28800000
        answer(commands("reader.py")[2], "Meadows - Birch\\t")
        compare(trail.rows.length, 2)
        received(30000, "Meadows - Rowan\\t")
        compare(trail.rows.length, 3)
        compare(trail.rows[0].text, "Meadows - Willow\\t")
    }
    function test_plugging_in_the_charger_is_not_sleep() {
        openBuffer(); timeshift.slide = false; thrifty = true
        timeshift.streamUrl = "http://radio.example/master.m3u8"; park()
        compare(trail.ticker.interval, 22000)
        trail.polledAt = Date.now() - 21000; thrifty = false
        compare(trail.ticker.interval, 12000)
        trail.tick(Date.now() + 12000)
        compare(trail.sleptMs, 0)
    }
    function test_unplugging_just_before_a_poll_gives_it_a_full_battery_interval() {
        openBuffer(); timeshift.slide = false
        timeshift.streamUrl = "http://radio.example/master.m3u8"; park()
        compare(trail.ticker.interval, 12000)
        trail.polledAt = Date.now() - 11000; thrifty = true
        compare(trail.ticker.interval, 22000)
        trail.tick(Date.now() + 22000)
        compare(trail.sleptMs, 0)
    }
    function test_waking_on_mains_power_still_leaves_the_old_names_in_the_file() {
        openBuffer(); timeshift.slide = false; thrifty = true
        timeshift.streamUrl = "http://radio.example/master.m3u8"; park()
        trail.remember("Meadows - Birch\\t", Date.now())
        const url = trail.target
        trail.polledAt -= 28800000; timeshift.bufStartMs -= 28800000
        thrifty = false
        trail.answer("reader.py", url, "Meadows - Birch\\t", Date.now())
        compare(trail.rows.length, 2)
    }
    function test_the_next_pause_does_not_count_live_listening_as_sleep() {
        openBuffer(); timeshift.slide = false; park()
        trail.polledAt = Date.now() - 90000
        timeshiftBackToLive()
        park(); trail.tick(Date.now() + 10000)
        compare(trail.sleptMs, 0)
    }
    function test_a_single_file_keeps_the_stations_names_data() {
        return [{tag: "HLS", path: "live.m3u8"}, {tag: "FLAC", path: "live.flac"},
                {tag: "unknown codec", path: "live"}]
    }
    function test_a_single_file_keeps_the_stations_names(data) {
        const now = Date.now()
        verify(timeshift.armRelay("http://radio.example/" + data.path, "Radio", now))
        timeshift.writerUp = true; timeshift.bufStartMs = now - 60000
        verify(trail.remember("Meadows - Willow\\t", now))
        park(); resume(10000); playMusic.position = 61000
        compare(trackTitle, "Willow")
    }
    function test_three_songs_play_in_order_then_the_listener_parks_again() {
        openBuffer(); timeshift.runMs = 15000; park()
        received(20000, "Meadows - Birch\\t")
        received(40000, "Meadows - Rowan\\t")
        received(60000, "Meadows - Cedar\\t")
        compare(trackTitle, "Willow")
        compare(historyModel.count, 1)
        compare(written, ["Willow", "Birch", "Rowan", "Cedar"])
        resume(15000)
        timeshift.placeMs = 19999
        compare(trackTitle, "Willow")
        timeshift.placeMs = 20000
        compare(trackTitle, "Birch")
        verify(timeshift.parkInPlace())
        _tsPaused = true; playMusic.stop()
        received(80000, "Meadows - Alder\\t")
        compare(trackTitle, "Birch")
        resume(20000)
        timeshift.placeMs = 40000
        compare(trackTitle, "Rowan")
        timeshift.placeMs = 60000
        compare(trackTitle, "Cedar")
        compare(historyModel.count, 4)
        for (let i = 0; i < 4; ++i)
            compare(historyModel.get(i).trackName, ["Cedar", "Rowan", "Birch", "Willow"][i])
        verify(timeshift.stepGesture(-50000, Date.now()))
        compare(trackTitle, "Willow")
        compare(historyModel.count, 4)
        compare(written.length, 5)
    }
    function test_a_parked_step_can_reach_a_song_from_before_the_pause() {
        openBuffer()
        timeshift.runMs = 40000
        getStreamInfo(station, "", true)
        answer(commands("reader.py")[1], "Meadows - Birch\\t")
        park()
        verify(timeshift.stepGesture(-20000, Date.now()))
        compare(trackTitle, "Willow")
    }
    function test_a_sleep_and_a_dead_writer_leave_the_captured_names_in_place() {
        openBuffer(); park()
        received(20000, "Meadows - Birch\\t")
        received(30000, "__ICY_CLEAR__")
        received(330000, "")
        timeshift._runAt = 1000
        timeshift._beat(3601000)
        timeshift.writerUp = false; timeshift.slideFrozen = true
        verify(!namePoll.trail.ticker.running)
        timeshift.goneMs = 60000
        resume(10000)
        timeshift.placeMs = 20000
        compare(trackTitle, "Birch")
        timeshift.placeMs = 30000
        compare(metadata, "")
        timeshift.placeMs = 330000
        compare(metadata, "")
        timeshift.placeMs = 20000
        timeshift.placeMs = 0
        compare(trackTitle, "Birch", "no earlier information")
    }
    function test_live_uses_the_last_confirmation_even_when_it_repeats_a_song() {
        openBuffer(); park()
        received(20000, "Meadows - Birch\\t")
        received(60000, "Meadows - Birch\\t")
        timeshift.backToLive(Date.now(), true)
        compare(trackTitle, "Birch")
        verify(!namePoll.trail.ticker.running)
    }
    function test_an_old_title_leaves_the_sleeve_until_live_answers() {
        openBuffer(); park()
        received(20000, "Meadows - Birch\\t")
        timeshift.backToLive(Date.now() + 20000, true)
        compare(trackTitle, "Willow")
    }
    function test_the_station_owns_the_poll_until_the_writer_ends() {
        openBuffer()
        verify(!namePoll.trail.ticker.running)
        park()
        verify(namePoll.trail.ticker.running)
        compare(namePoll.trail.ticker.interval, 10000)
        _noIcySource = station
        verify(!namePoll.trail.ticker.running)
        _noIcySource = ""; hitMixClock.tap = true
        verify(!namePoll.trail.ticker.running)
        hitMixClock.tap = false
        resume(10000)
        verify(namePoll.trail.ticker.running)
        getStreamInfo(playMusic.source, metadata)
        compare(asked(), 1, "opening the page must not poll the local file")
        timeshift.writerUp = false
        verify(!namePoll.trail.ticker.running)
        getStreamInfo(playMusic.source, metadata, true)
        compare(asked(), 1)
    }
    function test_a_second_widget_and_a_new_buffer_start_empty() {
        openBuffer()
        compare(namePoll.trail.rows.length, 1)
        compare(second.rows.length, 0)
        timeshift.reset(false)
        compare(namePoll.trail.rows.length, 0)
    }
    NameTrail { id: second; app: root; engine: timeshift; clock: hitMixClock; player: playMusic }
    function test_a_reply_can_cross_a_park_but_not_a_station_change() {
        openBuffer()
        getStreamInfo(station, "", true)
        const same = commands("reader.py")[1]
        park()
        timeshift.runMs = 20000
        answer(same, "Meadows - Birch\\t")
        compare(namePoll.trail.rows.length, 2)
        namePoll.trail.ticker.triggered()
        const late = commands("reader.py")[2]
        timeshift.reset(false); _tsPaused = false
        start(other); infoTimer.stop()
        timeshift.streamUrl = other; timeshift.active = timeshift.writerUp = true
        timeshift.keepMs = 3600000; timeshift.bufStartMs = Date.now()
        park()
        answer(late, "Meadows - Rowan\\t")
        compare(namePoll.trail.rows.length, 0)
    }
    function test_a_players_tags_date_the_live_song_but_a_file_tag_cannot_replace_it() {
        openBuffer()
        timeshift.runMs = 20000
        tagText = "Meadows - Birch"; playerTag()
        compare(trackTitle, "Birch")
        park(); resume(10000)
        timeshift.placeMs = 11000
        tagText = "Meadows - Cover"; playerTag()
        compare(trackTitle, "Willow")
        timeshift.placeMs = 20000
        compare(trackTitle, "Birch")
    }
    function test_the_previous_reader_cannot_answer_a_new_stations_question() {
        openBuffer(); park(); resume(10000)
        namePoll.trail.poll()
        const late = commands("reader.py")[1]
        verify(_icyInFlight)
        _currentResolvedUrl = other
        switchStation({name: "other", hostname: other})
        timeshift.reset(false)
        timeshift.streamUrl = other; timeshift.active = timeshift.writerUp = true
        timeshift.keepMs = 3600000; timeshift.bufStartMs = Date.now()
        getStreamInfo(other, "", true)
        compare(asked(), 3)
        answer(late, "Meadows - Old\\t")
        verify(_icyInFlight, "the current reader is still out")
        compare(namePoll.trail.rows.length, 0)
    }
    function test_the_new_tap_and_the_old_park_share_an_empty_source() {
        openBuffer(); park()
        namePoll.trail.poll()
        const late = commands("reader.py")[1]
        verify(_icyInFlight)
        _currentResolvedUrl = other
        switchStation({name: "other", hostname: other, relay: true})
        timeshift.reset(false)
        timeshift.streamUrl = other; timeshift.active = timeshift.writerUp = true
        timeshift.keepMs = 3600000; timeshift.bufStartMs = Date.now()
        timeshift.relay = true; timeshift.relayPort = 34568
        tsPlayRelay(timeshift.relayUrl)
        getStreamInfo(playMusic.source, "", true)
        compare(asked(), 3)
        answer(late, "Meadows - Old\\t")
        verify(_icyInFlight, "the current reader is still out")
        compare(namePoll.trail.rows.length, 0)
    }
    function test_talk_before_the_first_song_is_still_talk_on_rewind() {
        openBuffer()
        timeshift.reset(false)
        timeshift.streamUrl = station; timeshift.active = timeshift.writerUp = timeshift.slide = true
        timeshift.keepMs = 3600000; _icyTitled = ""; metadata = ""
        timeshift.runMs = 5000
        getStreamInfo(station, "", true)
        answer(commands("reader.py")[1], "__ICY_CLEAR__")
        timeshift.runMs = 20000
        getStreamInfo(station, "", true)
        answer(commands("reader.py")[2], "Meadows - Birch\\t")
        compare(trackTitle, "Birch")
        park()
        verify(timeshift.stepGesture(-10000, Date.now()))
        compare(metadata, "")
    }
    BufferBitrate { id: meter; path: timeshift.bufPath }
    function test_an_empty_ogg_read_has_no_song_in_its_bitrate() {
        openBuffer()
        timeshift.relay = true; timeshift.relayOggFamily = true
        timeshift.bufPath = "/tmp/live.ogg"; bufferRate = meter
        park()
        received(20000, JSON.stringify({title: "", kbps: 640}))
        compare(timeshift._bufTitleMisses, 1)
        compare(namePoll.trail.rows.length, 1)
        received(30000, JSON.stringify({title: "Meadows - Birch", kbps: 640}))
        resume(10000)
        timeshift.placeMs = 30000
        compare(trackTitle, "Birch")
    }
    function test_the_single_file_follows_the_player_even_when_the_writer_is_gone() {
        openBuffer()
        timeshift.slide = false; timeshift.bufStartMs = Date.now() - 30000
        park()
        received(30000, "Meadows - Birch\\t")
        timeshift.writerUp = false
        resume(10000)
        playMusic.position = 12000
        compare(trackTitle, "Willow")
        playMusic.playbackState = MediaPlayer.PausedState
        playMusic.position = 31000
        compare(trackTitle, "Willow")
        playMusic.play()
        playMusic.position = 32000
        compare(trackTitle, "Birch")
    }
    function test_only_the_writers_poll_survives_a_park() {
        openBuffer()
        fastRetryTimer.start(); noIcyRecheck.start(); infoTimer.start()
        park()
        verify(!infoTimer.running && !fastRetryTimer.running && !noIcyRecheck.running)
        _icyUrlFileFor = ""
        received(20000, "__NO_ICY__")
        compare(_noIcySource, station)
        verify(!namePoll.trail.ticker.running)
    }
    function test_live_on_a_parked_tap_does_not_log_the_song_twice() {
        openBuffer()
        timeshift.relay = true; timeshift.relayPort = 34567; playMusic.source = timeshift.relayUrl
        timeshift.shiftPosMs = 10000; _tsPaused = true
        playMusic.playbackState = MediaPlayer.PausedState
        received(20000, "Meadows - Birch\\t")
        _tsPaused = false
        timeshift.liveReturnAt = Date.now()
        compare(trackTitle, "Birch")
        compare(written, ["Willow", "Birch"])
    }
    function test_a_step_into_talk_takes_down_the_cover_too() {
        openBuffer(); park()
        received(20000, "__ICY_CLEAR__")
        verify(sleeve !== "")
        verify(timeshift.stepGesture(10000, Date.now()))
        compare(trackTitle, "")
        compare(sleeve, "")
    }
    function test_the_single_file_has_no_hour_of_silence_after_sleep() {
        openBuffer()
        const now = Date.now()
        timeshift.slide = false; timeshift.bufStartMs = now - 30000
        park()
        const wake = now + 3610000
        namePoll.trail.tick(wake)
        namePoll.trail.answer(commands("reader.py")[1], station, "Meadows - Birch\\t", wake)
        resume(10000)
        playMusic.position = 15000
        namePoll.trail.follow(wake + 5000)
        compare(trackTitle, "Willow")
        playMusic.position = 41000
        namePoll.trail.follow(wake + 31000)
        compare(trackTitle, "Birch")
    }
    function test_a_playlist_keeps_its_own_pace_and_an_outage_ends_no_song() {
        openBuffer(); park()
        received(20000, "__STATION_PLAYLIST_UNAVAILABLE__")
        compare(namePoll.trail.ticker.interval, 30000)
        received(50000, "__STATION_PLAYLIST__\\nMeadows\\tBirch")
        compare(namePoll.trail.ticker.interval, 30000)
        received(80000, "__STATION_PLAYLIST_UNAVAILABLE__")
        received(110000, "__STATION_PLAYLIST__")
        resume(10000)
        timeshift.placeMs = 80000
        compare(trackTitle, "Birch")
        timeshift.placeMs = 110000
        compare(trackTitle, "")
    }
    function _orderLapsed() { return false }
    function behindOnTap() {   // behind live on a FLAC or HLS tap
        openBuffer(); timeshift.slide = false; timeshift.relay = timeshift.serveUp = true
        timeshift.relayPort = 34567; playMusic.source = timeshift.relayUrl
        timeshift.shifted = true; playMusic.play()
    }
    function waitOutTheSleeve() {
        for (let i = 0; i < timeshift.resources.length; i++) {
            const t = timeshift.resources[i]
            if (t.interval === TimeshiftLogic.SLEEVE_KEEP_MS && t.running) t.triggered()
        }
    }
    function test_a_second_pause_leaves_an_ended_song_down() {
        openBuffer(); park()
        received(20000, playlist("Birch", -5))
        timeshiftBackToLive(); compare(trackTitle, "")
        start(station); timeshift.shiftPosMs = timeshift.runMs
        _tsPaused = true; playMusic.source = ""; playMusic.stop()
        compare(trackTitle, "", "ended songs stay down")
    }
    function test_a_plain_pause_keeps_the_name_on_the_header() {
        openBuffer()
        timeshift.runMs = 30000
        liveAnswer("Meadows - Birch\\t")
        // The player is a second behind the place where the station changed songs.
        timeshift.shiftPosMs = 29000; _tsPaused = true; playMusic.source = ""; playMusic.stop()
        compare(trackTitle, "Birch", "a pause alone takes nothing back")
    }
    function test_a_drained_tap_keeps_the_name_while_the_station_is_slow() {
        behindOnTap(); compare(trackTitle, "Willow"); timeshift._relayRestarts = 0
        verify(timeshift.relayPlaybackFell(Date.now(), 60000)); waitOutTheSleeve()
        compare(trackTitle, "Willow", "the same song is still on")
    }
    function test_a_drained_file_keeps_the_name_while_the_station_is_slow() {
        behindOnTap(); timeshift.writerUp = false
        verify(timeshift.playerEndOfMedia(60000, Date.now())); waitOutTheSleeve()
        compare(trackTitle, "Willow", "the same song is still on")
    }
    function test_a_drain_is_not_blanked_by_an_earlier_live_still_unanswered_data() {
        return [{tag: "the tap fell", fell: true}, {tag: "end of the file", fell: false}]
    }
    function test_a_drain_is_not_blanked_by_an_earlier_live_still_unanswered(data) {
        behindOnTap(); timeshiftBackToLive()
        // Behind again before the station has said anything, and that buffer runs out too.
        timeshift.writerUp = timeshift.relay = timeshift.serveUp = true; timeshift.relayPort = 34568
        timeshift.bufStartMs = Date.now() - 60000
        timeshift.shifted = true; playMusic.source = timeshift.relayUrl; playMusic.play()
        timeshift._relayRestarts = 0
        if (data.fell) verify(timeshift.relayPlaybackFell(Date.now(), 60000))
        else { timeshift.writerUp = false; verify(timeshift.playerEndOfMedia(60000, Date.now())) }
        verify(!timeshift.shifted, "the buffer was started over")
        waitOutTheSleeve()
        compare(trackTitle, "Willow", "the same song is still on")
    }
    function test_live_from_behind_lists_the_song_that_just_changed() {
        behindOnTap(); const n = asked()
        trail.ticker.triggered(); compare(asked(), n + 1)
        timeshiftBackToLive(); answer(commands("reader.py")[n], "Meadows - Birch\\t")
        compare(trackTitle, "Birch"); compare(written, ["Willow", "Birch"])
    }
    function test_a_stop_behind_live_logs_nothing_from_the_live_edge() {
        behindOnTap(); const n = asked(); trail.poll(); compare(asked(), n + 1)
        fadeStopInProgress = true; _wantsPlaying = false; timeshift.disarm()
        answer(commands("reader.py")[n], "Meadows - Birch\\t")
        compare(historyModel.count, 1)
    }
    // The header is back at the widget's own name after a new start, and the
    // station repeats the song it was already playing.
    function sameSongAfterANewStart() {
        switchStation({name: "Radio", hostname: station}); infoTimer.stop()
        const n = asked(); getStreamInfo(station, "", true)
        answer(commands("reader.py")[n], "Meadows - Willow\\t")
        compare(trackTitle, "Willow"); compare(title, "Meadows - Willow")
    }
    function test_a_silent_folder_leaves_the_song_in_the_header() {
        openBuffer(); park(); verify(timeshift.resumeGesture(Date.now())); timeshift._wishLate()
        sameSongAfterANewStart()
    }
    function test_a_second_play_before_the_first_sound_leaves_the_song_in_the_header() {
        openBuffer(); timeshift.slide = false; timeshift.relay = timeshift.serveUp = true
        timeshift.relayPort = 34567; playMusic.source = timeshift.relayUrl
        timeshift.shiftPosMs = 10000; _tsPaused = true; playMusic.playbackState = MediaPlayer.PausedState
        const n = asked(); trail.ticker.triggered(); compare(asked(), n + 1)
        timeshiftBackToLive(); verify(timeshift.waitingForTap)
        // The station answers while the new tap has not made a sound.
        answer(commands("reader.py")[n], "Meadows - Willow\\t")
        sameSongAfterANewStart()
    }
    function cleanup() { fadeStopInProgress = false; namePoll.trail.preview = "" }
    function writerExits() {
        timeshift._armSeq = 77
        timeshift.handleExec(": TS_RUN; #77", "__TS_EXIT__ rc=1 bytes=0", Date.now())
        verify(!timeshift.writerUp)
    }
    function answersGoStale() { for (const row of trail.rows) row.seen -= 20000 }
    function playlist(song, endsInSeconds) {
        return "__STATION_PLAYLIST__\\nMeadows\\t" + song + "\\t" + (Math.floor(Date.now() / 1000) + endsInSeconds)
    }
    function test_the_song_heard_on_live_is_logged_whatever_became_of_the_writer_data() {
        return [{tag: "writer running"}, {tag: "writer stopped", ended: true}]
    }
    function test_the_song_heard_on_live_is_logged_whatever_became_of_the_writer(data) {
        threeMoreSongs()
        if (data.ended) writerExits()
        answersGoStale()
        verify(timeshift.stepGesture(90000, Date.now()))
        compare(trackTitle, "Cedar")
        timeshiftBackToLive(); liveAnswer("Meadows - Cedar\\t")
        compare(trackTitle, "Cedar")
        compare(historyModel.count, 2)
        compare(historyModel.get(0).trackName, "Cedar")
    }
    function test_a_folder_that_never_answers_still_leaves_the_song_in_history() {
        threeMoreSongs()
        verify(timeshift.stepGesture(90000, Date.now()))
        verify(timeshift.resumeGesture(Date.now()))
        timeshift._wishLate()
        verify(!timeshift.active)
        liveAnswer("Meadows - Cedar\\t")
        compare(historyModel.count, 2)
        compare(historyModel.get(0).trackName, "Cedar")
    }
    function test_stop_after_a_step_logs_nothing() {
        threeMoreSongs()
        verify(timeshift.stepGesture(90000, Date.now()))
        compare(trackTitle, "Cedar")
        metadata = ""; _wantsPlaying = false; timeshift.disarm(); _tsPaused = false
        compare(historyModel.count, 1)
    }
    function test_a_reply_during_the_stops_fade_logs_nothing_the_listener_missed() {
        threeMoreSongs(); resume(10000)
        const n = asked()
        trail.poll()
        compare(asked(), n + 1)
        verify(timeshift.stepGesture(90000, Date.now()))
        compare(trackTitle, "Cedar")
        fadeStopInProgress = true; _wantsPlaying = false; timeshift.disarm(); _tsPaused = false
        answer(commands("reader.py")[n], "Meadows - Cedar\\t")
        compare(historyModel.count, 1)
    }
    function test_the_next_station_takes_nothing_from_a_step_on_the_last_data() {
        return [{tag: "another song", text: "Oak"}, {tag: "the same song", text: "Cedar"}]
    }
    function test_the_next_station_takes_nothing_from_a_step_on_the_last(data) {
        currentStation = "Radio"   // init keeps the name an earlier case chose
        threeMoreSongs()
        verify(timeshift.stepGesture(90000, Date.now()))
        metadata = ""   // what _playStation does before another station
        _currentResolvedUrl = other
        switchStation({name: "other", hostname: other})
        timeshift.reset(false)
        getStreamInfo(other, "", true)
        answer(commands("reader.py")[asked() - 1], "Meadows - " + data.text + "\\t")
        compare(historyModel.count, 2)
        compare(historyModel.get(0).trackName, data.text)
        compare(historyModel.get(0).station, "other")
        compare(historyModel.get(1).station, "Radio")
    }
    function test_an_own_file_tagged_like_the_step_stays_out_of_history() {
        threeMoreSongs()
        verify(timeshift.stepGesture(90000, Date.now()))
        metadata = ""   // what playLocalFile does
        timeshift.disarm(); _tsPaused = false
        start("file:///tmp/Cedar.mp3")
        tagText = "Meadows - Cedar"; playerTag()
        compare(historyModel.count, 1)
    }
    function test_live_waits_for_the_station_before_logging_the_song_data() {
        return [{tag: "behind live, confirmed", answer: "Birch"}, {tag: "behind live, moved on", answer: "Rowan"},
                {tag: "parked, confirmed", parked: true, answer: "Birch"}, {tag: "parked, moved on", parked: true, answer: "Rowan"}]
    }
    function test_live_waits_for_the_station_before_logging_the_song(data) {
        openBuffer(); park()
        received(20000, "Meadows - Birch\\t")
        if (!data.parked) { resume(10000); timeshift.placeMs = 11000 }
        compare(trackTitle, "Willow")
        timeshiftBackToLive()
        compare(trackTitle, "Birch", "the name is up at once")
        compare(historyModel.count, 1, "nobody has heard it yet")
        liveAnswer("Meadows - " + data.answer + "\\t")
        compare(historyModel.count, 2)
        compare(historyModel.get(0).trackName, data.answer)
        compare(historyModel.get(1).trackName, "Willow")
    }
    function test_live_does_not_log_a_song_heard_before_the_step_again() {
        openBuffer(); park()
        timeshiftBackToLive()
        liveAnswer("Meadows - Willow\\t")
        compare(historyModel.count, 1)
    }
    function test_a_buffer_that_runs_dry_keeps_the_second_chance_data() {
        return [{tag: "end of the file", recheck: true}, {tag: "the tap fell", fell: true, recheck: true},
                {tag: "nothing was waiting", recheck: false}, {tag: "nothing was waiting, tap fell", fell: true, recheck: false}]
    }
    function test_a_buffer_that_runs_dry_keeps_the_second_chance(data) {
        openBuffer(); pauseTap(data.recheck)
        timeshift.shifted = true; _tsPaused = false; playMusic.play()
        if (data.fell) {
            timeshift._relayRestarts = 0
            verify(timeshift.relayPlaybackFell(Date.now(), 60000))
        } else {
            timeshift.writerUp = false
            verify(timeshift.playerEndOfMedia(60000, Date.now()))
        }
        verify(!timeshift.shifted, "the buffer was started over")
        compare(_noIcySource, station)
        compare(noIcyRecheck.running, data.recheck)
    }
    function test_live_does_not_bring_back_a_song_that_has_ended() {
        openBuffer(); park()
        received(20000, playlist("Birch", -5))
        resume(10000)
        timeshiftBackToLive()
        compare(trackTitle, "")
        compare(sleeve, "")
        compare(historyModel.count, 1, "an ended song earns no row")
        liveAnswer(playlist("Rowan", 50))
        compare(trackTitle, "Rowan")
        compare(historyModel.count, 2)
        compare(historyModel.get(0).trackName, "Rowan")
    }
    function test_a_second_pause_before_the_answer_names_the_song_data() {
        return [{tag: "sliding buffer"}, {tag: "single file", single: true}]
    }
    function test_a_second_pause_before_the_answer_names_the_song(data) {
        openBuffer()
        if (data.single) {
            trail.rows = []
            timeshift.slide = false
            trail.remember("Meadows - Willow\\t", Date.now())
        }
        park()
        if (data.single) timeshift.bufStartMs -= 20000
        received(20000, "Meadows - Birch\\t")
        if (data.single) timeshift.bufStartMs -= 20000
        answersGoStale()
        timeshiftBackToLive()
        compare(trackTitle, "Willow", "an old answer leaves the header alone")
        start(station)
        if (data.single) timeshift.shiftPosMs = Date.now() - timeshift.bufStartMs - timeshift.edgeGuardMs
        else timeshift.shiftPosMs = timeshift.runMs
        _tsPaused = true; playMusic.source = ""; playMusic.stop()
        compare(trackTitle, "Birch")
        compare(historyModel.count, 1)
    }
    function test_a_live_pause_leaves_an_ended_song_down() {
        openBuffer(playlist("Willow", 50))
        playlistEnd.triggered()
        compare(trackTitle, "")
        park()
        compare(trackTitle, "")
    }
    function test_a_song_that_changes_as_the_tap_comes_up_is_still_listed_in_the_recording() {
        openBuffer(); timeshift.slide = false; timeshift.relay = timeshift.serveUp = true
        timeshift.relayPort = 34567; playMusic.source = timeshift.relayUrl
        timeshift.shiftPosMs = 10000; _tsPaused = true; playMusic.playbackState = MediaPlayer.PausedState
        const n = asked()
        trail.ticker.triggered()
        compare(asked(), n + 1)
        timeshiftBackToLive()
        verify(timeshift.waitingForTap)
        answer(commands("reader.py")[n], "Meadows - Birch\\t")
        compare(trackTitle, "Birch")
        compare(written, ["Willow", "Birch"])
    }
    function test_an_answer_during_the_pause_does_not_log_the_previewed_song() {
        threeMoreSongs()
        verify(timeshift.stepGesture(90000, Date.now()))
        compare(trackTitle, "Cedar")
        received(130000, "Meadows - Cedar\\t")
        compare(historyModel.count, 1)
    }
    function test_live_sets_no_deadline_for_a_song_that_has_already_ended() {
        openBuffer(); park()
        metadata = playlist("Willow", -5)
        answersGoStale()
        timeshiftBackToLive()
        compare(trackTitle, "Willow")
        verify(!playlistEnd.running)
    }
    function test_hitmix_keeps_its_own_clock_after_a_pause() {
        hitMixClock.tap = true
        metadata = playlist("Willow", 50)
        verify(playlistEnd.running)
        _tsPaused = true
        verify(!playlistEnd.running)
        _tsPaused = false
        verify(!playlistEnd.running, "the air clock times HitMix, not the wall clock")
    }
    function hitMixOnTheTap() {
        hitMixClock.tap = true
        timeshift.active = true; timeshift.relay = true; timeshift.relayPort = 34567
        timeshift.streamUrl = station; playMusic.source = timeshift.relayUrl
        playMusic.position = 90000
    }
    function test_hitmix_behind_live_lists_each_song_heard_with_the_delay() {
        hitMixOnTheTap()
        // Three seconds of start-up slack on live is not a delay.
        timeshift.bufStartMs = Date.now() - 93000
        metadata = playlist("Rowan", 50)
        _tsPaused = true
        _tsPaused = false
        timeshift.shifted = true
        timeshift.bufStartMs = Date.now() - 100000
        metadata = playlist("Willow", 200)
        compare(written, ["Rowan", "Willow"])
        compare(lags, [0, 10])
    }
    function test_hitmix_paused_adds_no_row() {
        hitMixOnTheTap()
        timeshift.bufStartMs = Date.now() - 100000
        _tsPaused = true
        metadata = playlist("Rowan", 50)
        timeshift.shifted = true
        metadata = playlist("Willow", 200)
        compare(written, [])
    }
    function test_a_clock_set_back_keeps_the_stations_last_word() {
        openBuffer(); timeshift.slide = false; timeshift.bufStartMs = Date.now() - 600000
        park()
        received(20000, "Meadows - Birch\\t")
        const n = asked()
        trail.poll()
        trail.polledAt += 60000; timeshift.bufStartMs += 60000
        for (const row of trail.rows) row.seen += 60000
        answer(commands("reader.py")[n], "Meadows - Birch\\t")
        timeshiftBackToLive()
        compare(trackTitle, "Birch")
    }
    function test_the_sliding_buffer_takes_the_first_answer_after_sleep() {
        openBuffer(); park()
        const n = asked()
        trail.poll()
        trail.polledAt -= 28800000
        answer(commands("reader.py")[n], "Meadows - Birch\\t")
        compare(trail.rows.length, 2)
    }
    function test_sleep_is_measured_by_the_step_that_was_in_force() {
        openBuffer(); timeshift.slide = false; thrifty = true
        timeshift.streamUrl = "http://radio.example/master.m3u8"; park()
        compare(trail.ticker.interval, 22000)
        const now = Date.now()
        trail.polledAt = now - 3600000
        thrifty = false   // woke up on mains power
        trail.tick(now)
        compare(trail.sleptMs, 3600000 - 22000)
    }
}
""",
    )


def test_recording_after_a_late_return_to_live(tmp_path: Path) -> None:
    """A repeat from the live reader must not append a second line."""
    radio = _radio()
    radio = radio.replace(
        block(radio, "id: recordingEngine"),
        """
    property string _mprisRunDir: "/tmp"
    property string _mprisId: "42"
    property string downloadDirPath: "/tmp"
    RecordingEngine { id: recordingEngine; app: root; cfg: root.cfg }
""",
    ).replace("function exec(cmd) {}", "function exec(cmd) { sent.push(cmd) }")
    run_qml(
        tmp_path,
        radio
        + """
    function test_the_recorder_already_heard_the_song_at_the_live_edge() {
        recordingEngine._recStart("Radio", station, 3600, false)
        timeshift.streamUrl = station; timeshift.active = timeshift.slide = true
        timeshift.writerUp = true; timeshift.keepMs = 3600000; timeshift.runMs = 60000
        getStreamInfo(station, ""); answer(commands("reader.py")[0], "Meadows - Willow\\t")
        timeshift.shiftPosMs = 60000; _tsPaused = true; playMusic.source = ""; playMusic.stop()
        timeshift.runMs += 30000; namePoll.trail.poll()
        compare(asked(), 2)
        answer(commands("reader.py")[1], "Meadows - Birch\\t")
        _tsPaused = false; timeshift.backToLive(Date.now() + 20000, true)
        start(station); getStreamInfo(station, "", true)
        answer(commands("reader.py")[2], "Meadows - Birch\\t")
        compare(trackTitle, "Birch")
        const lines = commands(": REC_TRACK;")
        compare(lines.length, 2)
        verify(lines[0].includes("Meadows - Willow"))
        verify(lines[1].includes("Meadows - Birch"))
    }
}
""",
    )
