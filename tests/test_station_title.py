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
