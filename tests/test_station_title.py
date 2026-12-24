# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""A station's stray spaces, through the applet's own title handlers."""

from pathlib import Path

from qmlblocks import UI, run_qml

MAIN = (UI / "main.qml").read_text(encoding="utf-8")


def _between(start: str, end: str) -> str:
    at = MAIN.index(start)
    return MAIN[at : MAIN.index(end, at) + len(end)]


def test_a_title_is_shown_and_parsed_without_stray_spaces(tmp_path: Path) -> None:
    handler = _between("            var parts = metadata.indexOf", "root._lookupTitle = parsed.title;")
    liked = _between("    function _likedIndexOf(", "\n    }")
    qt = _between("        onMetaDataChanged: {", "RetryLogic.qtTitleRecord(root.metadata, root.title, cleaned)")
    cleaned = next(line for line in qt.split("\n") if line.strip().startswith("var cleaned = "))
    keep = qt.split("\n")[-1]
    run_qml(tmp_path, """
import QtQuick
import QtTest
import "ui/FaviconLogic.js" as FaviconLogic
import "ui/RetryLogic.js" as RetryLogic
import "ui/TrackLogic.js" as TrackLogic

TestCase {
    id: root
    name: "StationTitle"
    property string metadata: ""
    property string title: ""
    property string trackArtist: ""
    property string trackTitle: ""
    property string _lookupTitle: ""
    property string currentStation: "Test FM"
    property string _streamImage: ""
    property string _playlistCover: ""
    property bool _tsPaused: false
    ListModel { id: likedModel }
    QtObject { id: timeshift; property bool shifted: false }
    QtObject { id: hitMixClock; property bool tap: false; property int earliest: 0 }
    QtObject { id: playlistEnd; function stop() {} }
    function _preCleanTrack(s) { return TrackLogic.preCleanTrack(s, currentStation) }
    function parseTrackString(s) { return TrackLogic.parseTrackString(s) }
LIKED
    function read() {
HANDLER
    }
    function qtRepeats(t) {
CLEANED
KEEP
    }
    function test_spaces() {
        metadata = "  Daft Punk  -  One  More   Time \\thttps://example.invalid/sleeve.jpg"
        read()
        compare(title, "Daft Punk - One More Time")
        compare(trackArtist, "Daft Punk")
        compare(trackTitle, "One More Time")

        // Qt repeats a title without the StreamUrl; the record keeps the URL
        const record = metadata
        qtRepeats("  Daft Punk  -  One  More   Time ")
        compare(metadata, record, "the repeated title dropped the sleeve's address")

        // A song liked with the station's spaces in it is still the liked one
        likedModel.append({"artist": "Daft  Punk", "trackName": "One  More   Time"})
        compare(_likedIndexOf(trackArtist, trackTitle), 0)
    }
}
""".replace("LIKED", liked).replace("HANDLER", handler).replace("CLEANED", cleaned).replace("KEEP", keep))


def test_a_placeholder_ends_the_song_on_the_players_own_road(tmp_path: Path) -> None:
    """A player that brings the titles itself passed "Unknown" over, and the song
    before it stayed on the header for as long as the station talked."""
    handler = _between("        onMetaDataChanged: {", "        onPositionChanged: {")
    handler = handler[handler.index("{") + 1 : handler.rindex("        }")]
    run_qml(tmp_path, """
import QtQuick
import QtTest
import QtMultimedia
import "ui/RetryLogic.js" as RetryLogic
import "ui/TimeshiftLogic.js" as TimeshiftLogic
import "ui/TrackLogic.js" as TrackLogic

TestCase {
    id: root
    name: "PlaceholderTitle"
    property string metadata: ""
    property string title: ""
    property string _podPlayingKey: ""
    property bool _qtMetaWorks: false
    property string _qtMetaFirstTitle: ""
    property bool _stationPlaylist: false
    property bool _tsPaused: false
    property string said: ""
    QtObject { id: timeshift; property bool shifted: false; function liveTitleSeen() {} }
    QtObject { id: metaData; function value(key) { return root.said } }
    Timer { id: infoTimer }
    Timer { id: fastRetryTimer }
    function isPlaying() { return true }
    function upstreamSourceString() { return "https://radio.example/live" }
    function say(line) { said = line; heard() }
    function heard() {
HANDLER
    }
    function init() {
        metadata = ""; _qtMetaWorks = false; _qtMetaFirstTitle = ""; timeshift.shifted = false; _tsPaused = false
        say("Eartha Kitt - Santa Baby"); say("Mud - Lonely This Christmas")
        compare(metadata, "Mud - Lonely This Christmas\\t")
        verify(_qtMetaWorks)
    }
    function test_ends_the_song_data() {
        return ["Unknown", "UNKNOWN", "Unknown - Unknown", " - ", "n/a", "None", ""].map(line => ({tag: line || "empty", line: line}))
    }
    function test_ends_the_song(data) {
        say(data.line)
        compare(metadata, "", "the song before is still shown")
        say("Slade - Merry Xmas Everybody")
        compare(metadata, "Slade - Merry Xmas Everybody\\t")
    }
    function test_leaves_a_delayed_listener_alone_data() { return [{tag: "behind live"}, {tag: "paused"}] }
    function test_leaves_a_delayed_listener_alone(data) {
        if (data.tag === "paused") _tsPaused = true; else timeshift.shifted = true
        say("Unknown")
        compare(metadata, "Mud - Lonely This Christmas\\t", "live ended a song still being heard")
    }
    function test_first_word_of_a_backend_with_one_tag() {
        metadata = "Mud - Lonely This Christmas\\t"; _qtMetaWorks = false; _qtMetaFirstTitle = ""
        say("Unknown")
        compare(metadata, "Mud - Lonely This Christmas\\t", "the poll's title was wiped by a tag that never changes")
        compare(_qtMetaFirstTitle, "", "a placeholder counts as the first title")
    }
}
""".replace("HANDLER", handler))


def test_the_heart_lets_go_of_every_spelling_of_the_song(tmp_path: Path) -> None:
    """Liked once with the station's double spaces and once without, both rows
    are the song on air, so one press has to put the heart out."""
    liked = "\n".join(
        _between(f"    function {name}(", "\n    }")
        for name in ("_saveLiked", "_likedIndexOf", "isCurrentTrackLiked", "toggleLikeCurrent")
    ).replace("Plasmoid.configuration", "store")
    run_qml(tmp_path, """
import QtQuick
import QtTest
import "ui/TrackLogic.js" as TrackLogic

TestCase {
    id: root
    name: "LikedSpellings"
    property string trackArtist: "Daft Punk"
    property string trackTitle: "One More Time"
    property string currentStation: "Test FM"
    property int _likedRev: 0
    QtObject { id: store; property string likedSongs: "[]" }
    ListModel { id: likedModel }
LIKED
    function like(artist, trackName) {
        likedModel.append({"artist": artist, "trackName": trackName, "station": "S", "when": "10:00"})
    }
    function kept() { return JSON.parse(store.likedSongs).map(l => l.trackName) }
    function test_one_press() {
        like("Daft Punk", "Around the World")
        like("Daft Punk", "One More Time")
        like("Daft  Punk", "One  More   Time")
        like("Justice", "D.A.N.C.E.")
        verify(isCurrentTrackLiked())
        toggleLikeCurrent()
        verify(!isCurrentTrackLiked(), "the heart stayed lit after one press")
        compare(kept(), ["Around the World", "D.A.N.C.E."])
        toggleLikeCurrent()
        verify(isCurrentTrackLiked())
        compare(kept(), ["One More Time", "Around the World", "D.A.N.C.E."])
    }
}
""".replace("LIKED", liked))
