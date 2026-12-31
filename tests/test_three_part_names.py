# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""A name in three parts, through the applet's own title handler.

"A - B - C" showed artist A and title B, and C was gone from the song line.
The line now keeps it, while the cover is still looked up and filed under the
words it was before.
"""

from qmlblocks import UI, block, run_qml

MAIN = (UI / "main.qml").read_text(encoding="utf-8")


def _between(start: str, end: str) -> str:
    at = MAIN.index(start)
    return MAIN[at : MAIN.index(end, at) + len(end)]


def test_the_song_line_keeps_every_part_and_the_cover_is_asked_as_before(tmp_path):
    handler = _between("            var parts = metadata.indexOf", ": 0);\n")
    assert "recordingEngine.noteTrack(" in handler
    key = block(MAIN, "function trackArtistTitleKey()")
    query = block(MAIN, "function _currentTrackQuery()")
    run_qml(tmp_path, """
import QtQuick
import QtTest
import "ui/FaviconLogic.js" as FaviconLogic
import "ui/RetryLogic.js" as RetryLogic
import "ui/TrackLogic.js" as TrackLogic

TestCase {
    id: root
    name: "ThreeParts"
    property string metadata: ""
    property string title: ""
    property string trackArtist: ""
    property string trackTitle: ""
    property string _lookupTitle: ""
    property string currentStation: "Raadio Elmar"
    property string _streamImage: ""
    property string _playlistCover: ""
    property bool _tsPaused: false
    property var heard: []
    property var noted: []
    property string plasmoidTitle: "On Air"
    QtObject { id: timeshift; property bool shifted: false }
    QtObject { id: hitMixClock; property bool tap: false; property int earliest: 0 }
    QtObject { id: playlistEnd; property string record: ""; property int interval: 0; function start() {} function stop() {} }
    QtObject { id: playMusic; property string source: "http://station.example/live"; property int position: 0 }
    QtObject { id: recordingEngine; function noteTrack(url, artist, title) { root.noted = [artist, title] } }
    function _icyStreamTarget(s) { return String(s) }
    function _pushHistory(artist, title, station) { heard = [artist, title] }
    function _preCleanTrack(s) { return TrackLogic.preCleanTrack(s, currentStation) }
    function parseTrackString(s) { return TrackLogic.parseTrackString(s) }
KEY
QUERY
    function read(record) {
        metadata = record
HANDLER
    }
    // What the cover lookup asks under (ArtworkEngine.lookupAlbumArt).
    function lookupKey(record) {
        var p = RetryLogic.stationPlaylistTrack(record)
                || TrackLogic.parseTrackString(TrackLogic.preCleanTrack(record, currentStation))
        return TrackLogic.normalizeQuery((p.artist + " " + p.title).trim() || record, true)
    }

    function init() { failOnWarning(/.?/) }

    function test_three_parts() {
        read("Artist - Title - Album\\t")
        compare(trackArtist, "Artist")
        compare(trackTitle, "Title - Album")
        compare(heard, ["Artist", "Title - Album"])
        compare(trackArtistTitleKey(), lookupKey("Artist - Title - Album"))
        compare(trackArtistTitleKey(), "Artist Title")
        compare(_currentTrackQuery(), "Artist - Title")
        compare(noted, ["Artist", "Title"])
    }

    function test_the_stations_own_name_stays_off_the_line() {
        read("Terminaator - Juulikuu lumi - Elmar\\t")
        compare(trackArtist, "Terminaator")
        compare(trackTitle, "Juulikuu lumi")
    }

    function test_a_listed_title_with_a_dash_is_looked_up_whole() {
        read("__STATION_PLAYLIST__\\nArtist\\tSong - Part Two")
        compare(trackTitle, "Song - Part Two")
        compare(trackArtistTitleKey(), lookupKey(metadata))
        compare(_currentTrackQuery(), "Artist - Song - Part Two")
    }
}
""".replace("KEY", key).replace("QUERY", query.replace("Plasmoid.title", "plasmoidTitle")).replace("HANDLER", handler))
