# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""Exercise the two title-cleanup paths at the applet's downloader boundary."""

import os
import re
import subprocess
from pathlib import Path

import pytest


def test_download_button_keeps_the_requested_recording(tmp_path: Path) -> None:
    runner = os.environ.get("QMLTESTRUNNER", "/usr/lib/qt6/bin/qmltestrunner")
    if not os.access(runner, os.X_OK):
        pytest.skip(f"no Qt 6 qmltestrunner at {runner}")
    ui = Path(__file__).resolve().parents[1] / "package/contents/ui"
    (tmp_path / "ui").symlink_to(ui, target_is_directory=True)
    main = (ui / "main.qml").read_text()
    start = re.search(r"(?ms)^    function downloadTrack\(raw\).*?^    }", main)
    receive = re.search(
        r'(?ms)^            if \(cmd.indexOf\(": AI_CLEAN;"\) === 0\) \{.*?^            }',
        main,
    )
    assert start and receive
    suite = tmp_path / "tst_download.qml"
    suite.write_text(
        """
import QtQuick
import QtTest
import "ui/PodcastLogic.js" as PodcastLogic
import "ui/TrackLogic.js" as TrackLogic

TestCase {
    id: root
    name: "Download"
    property bool downloading: false
    property bool enabledHelper: false
    property string _dlPendingRaw: ""
    property string query: ""
    property string command: ""
    Timer { id: dlGuardTimer }
    function _startDownload(value) { query = value }
    function _cleanQueryLocal(value) { return TrackLogic.cleanQueryLocal(value) }
    QtObject { id: executable; function exec(value) { root.command = value } }
    function test_edition_data() {
        const raw = "Moloko - Sing It Back (Boris Musical Mix) [128 kbps]"
        const want = "Moloko - Sing It Back (Boris Musical Mix)"
        return [
            {tag:"local", raw:raw, reply:null, want:want},
            {tag:"helper omits the mix", raw:raw, reply:"Moloko - Sing It Back", want:want},
            {tag:"helper substitutes another mix", raw:raw, reply:"Moloko - Sing It Back (Original Mix)", want:want},
            {tag:"different song with the same credit", raw:raw, reply:"Moloko - Familiar Feeling (Boris Musical Mix)", want:want},
            {tag:"different artist with the same credit", raw:raw, reply:"Someone Else - Sing It Back (Boris Musical Mix)", want:want},
            {tag:"broadcast gives the mix after a dash", raw:"Moloko - Sing It Back - Boris Musical Mix", reply:"Moloko - Sing It Back", want:want},
            {tag:"empty helper", raw:raw, reply:"", want:want},
            {tag:"helper keeps the mix", raw:raw, reply:want, want:want},
            {tag:"station text", raw:"NOW PLAYING: Queen - Radio Ga Ga (station ident: 128 kbps)",
             reply:null, want:"Queen - Radio Ga Ga"},
            {tag:"live stream label", raw:"Queen - Radio Ga Ga [LIVE STREAM: 128 kbps]", reply:null, want:"Queen - Radio Ga Ga"},
            {tag:"artist and song are not versions", raw:"Live - The Mix [256 kbps]", reply:null, want:"Live - The Mix"},
            {tag:"helper fixes artist spelling", raw:"Qveen - Radio Ga Ga [128 kbps]",
             reply:"Queen - Radio Ga Ga", want:"Queen - Radio Ga Ga"}
        ]
    }
    function test_edition(data) {
        downloading = false; command = ""; query = ""
        enabledHelper = data.reply !== null
        downloadTrack(data.raw)
        if (enabledHelper) {
            verify(command.startsWith(": AI_CLEAN;"))
            receive(command, data.reply)
        }
        compare(query, data.want)
    }
"""
        + start[0].replace("Plasmoid.configuration.aiHelperEnabled", "enabledHelper")
        + "\nfunction receive(cmd, stdout) {\n"
        + receive[0]
        + "\n}\n}\n"
    )
    result = subprocess.run(
        [runner, "-input", str(suite)],
        capture_output=True,
        text=True,
        env={**os.environ, "QT_QPA_PLATFORM": "offscreen"},
        timeout=30,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_a_failed_download_says_why(tmp_path: Path) -> None:
    """Half an hour without an end, or a folder that cannot be written, was an "Unknown error"."""
    runner = os.environ.get("QMLTESTRUNNER", "/usr/lib/qt6/bin/qmltestrunner")
    if not os.access(runner, os.X_OK):
        pytest.skip(f"no Qt 6 qmltestrunner at {runner}")
    main = (
        Path(__file__).resolve().parents[1] / "package/contents/ui/main.qml"
    ).read_text()
    receive = re.search(
        r'(?ms)^            if \(cmd.indexOf\(": DL_YTDLP;"\) === 0\) \{.*?^            }',
        main,
    )
    assert receive
    suite = tmp_path / "tst_failed.qml"
    suite.write_text(
        """
import QtQuick
import QtTest

TestCase {
    id: root
    name: "Failed"
    property bool downloading: true
    property string _dlCurrentQuery: "Artist - Song"
    property var said: []
    Timer { id: dlGuardTimer }
    function i18n(text, ...values) { return values.reduce((t, v, i) => t.replace("%" + (i + 1), v), text) }
    function notify(title, text, icon, path) { said = [title, text, icon, path] }
    function test_reason_data() {
        const blocked = "ERROR: [youtube] abc: Video unavailable"
        const folder = "mkdir: cannot create directory '/mnt/music': Permission denied"
        return [
            {tag: "the engine's own words", code: 1, err: "WARNING: old\\n" + blocked + "\\n", want: blocked},
            {tag: "out of time", code: 124, err: "", want: "YouTube did not answer in time. Try again."},
            {tag: "out of time, and killed", code: 137, err: "", want: "YouTube did not answer in time. Try again."},
            {tag: "out of time after a warning", code: 124, err: "WARNING: slow\\n",
             want: "YouTube did not answer in time. Try again."},
            {tag: "no folder", code: 1, err: folder + "\\n", want: folder},
            {tag: "nothing said", code: 1, err: "\\n", want: "Unknown error"},
        ]
    }
    function test_reason(data) {
        downloading = true
        receive(": DL_YTDLP; x", "", data.err, data.code)
        compare(said, ["Download failed", data.want, "dialog-error", ""])
        verify(!downloading)
    }
    function receive(cmd, stdout, stderr, exitCode) {
"""
        + receive[0]
        + "\n}\n}\n"
    )
    result = subprocess.run(
        [runner, "-input", str(suite)],
        capture_output=True,
        text=True,
        env={**os.environ, "QT_QPA_PLATFORM": "offscreen"},
        timeout=30,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_the_search_answer_is_read_for_what_can_be_downloaded(tmp_path: Path) -> None:
    """A stream that is on now has no end: it was fetched for half an hour and then given up."""
    runner = os.environ.get("QMLTESTRUNNER", "/usr/lib/qt6/bin/qmltestrunner")
    if not os.access(runner, os.X_OK):
        pytest.skip(f"no Qt 6 qmltestrunner at {runner}")
    ui = Path(__file__).resolve().parents[1] / "package/contents/ui"
    (tmp_path / "ui").symlink_to(ui, target_is_directory=True)
    main = (ui / "main.qml").read_text()
    receive = re.search(
        r'(?ms)^            if \(cmd.indexOf\(": DL_PICK;"\) === 0\) \{.*?^            }',
        main,
    )
    nothing = re.search(r"(?ms)^    function _nothingToDownload\(.*?^    }", main)
    assert receive and nothing
    suite = tmp_path / "tst_search.qml"
    suite.write_text(
        """
import QtQuick
import QtTest
import "ui/SearchLogic.js" as SearchLogic

TestCase {
    id: root
    name: "Search"
    property bool downloading: true
    property string _dlCurrentQuery: ""
    property string fetched: ""
    property string said: ""
    Timer { id: dlGuardTimer }
    function i18n(text, ...values) { return values.reduce((t, v, i) => t.replace("%" + (i + 1), v), text) }
    function notify(title, text, icon) { said = title }
    function _dlFetch(id) { fetched = id }
    function test_answer_data() {
        const live = "livelive001\tis_live\tQueen Official\tQueen - Radio Ga Ga\n"
        const soon = "livelive002\tis_upcoming\tQueen Official\tQueen - Radio Ga Ga\n"
        const song = "songsong001\tNA\tQueen Official\tQueen - Radio Ga Ga (Official Video)\n"
        const gig = "songsong002\twas_live\tQueen Official\tQueen - Radio Ga Ga (Live Aid)\n"
        const other = "songsong005\tNA\tA Fan\tRadio Ga Ga on the ukulele\n"
        const none = "Nothing found to download"
        const wrong = "No matching recording found"
        return [
            {tag: "a song", out: song + gig, code: 0, id: "songsong001", said: ""},
            {tag: "a stream first", out: live + soon + song, code: 0, id: "songsong001", said: ""},
            {tag: "a stream that has ended", out: live + gig, code: 0, id: "songsong002", said: ""},
            {tag: "nothing but streams", out: live + soon, code: 0, id: "", said: none},
            {tag: "nothing at all", out: "", code: 0, id: "", said: none},
            {tag: "the act as the channel", out: other + "songsong006\tNA\tQueen - Topic\tRadio Ga Ga\n",
             code: 0, id: "songsong006", said: ""},
            {tag: "a stranger's video", out: other, code: 0, id: "", said: wrong},
            {tag: "a channel nobody knows", out: "songsong007\tNA\tNA\tRadio Ga Ga\n", code: 0, id: "", said: wrong},
            {tag: "a tab in the title", out: "songsong003\tNA\tA Fan\tQueen\tRadio Ga Ga\n", code: 0, id: "songsong003", said: ""},
            {tag: "half a line", out: "songsong004\n", code: 0, id: "", said: none},
            {tag: "a line without its title", out: "songsong004\tNA\tQueen\n", code: 0, id: "", said: none},
            {tag: "out of time", out: "", code: 124, id: "", said: "Download search timed out"},
            {tag: "out of time, and killed", out: "", code: 137, id: "", said: "Download search timed out"},
        ]
    }
    function test_answer(data) {
        downloading = true; fetched = ""; said = ""; _dlCurrentQuery = "Queen - Radio Ga Ga"
        receive(": DL_PICK; x", data.out, "", data.code)
        compare(fetched, data.id)
        compare(said, data.said)
        compare(downloading, data.id !== "")
    }
    function test_late_answer_data() {
        return [{tag: "a song", out: "songsong001	NA	Queen Official	Queen - Radio Ga Ga\n"}, {tag: "nothing", out: ""}]
    }
    function test_late_answer(data) {
        // The guard has given up by then, and has said so.
        downloading = false; fetched = ""; said = ""; _dlCurrentQuery = ""
        receive(": DL_PICK; x", data.out, "", 0)
        compare(fetched, "")
        compare(said, "")
        verify(!downloading)
    }
    function receive(cmd, stdout, stderr, exitCode) {
"""
        + receive[0]
        + "\n}\n"
        + nothing[0]
        + "\n}\n"
    )
    result = subprocess.run(
        [runner, "-input", str(suite)],
        capture_output=True,
        text=True,
        env={**os.environ, "QT_QPA_PLATFORM": "offscreen"},
        timeout=30,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_a_title_with_nothing_to_look_for_gets_an_answer(tmp_path: Path) -> None:
    """On "[Advertisement]" the button did nothing at all, and looked broken."""
    runner = os.environ.get("QMLTESTRUNNER", "/usr/lib/qt6/bin/qmltestrunner")
    if not os.access(runner, os.X_OK):
        pytest.skip(f"no Qt 6 qmltestrunner at {runner}")
    ui = Path(__file__).resolve().parents[1] / "package/contents/ui"
    (tmp_path / "ui").symlink_to(ui, target_is_directory=True)
    main = (ui / "main.qml").read_text()
    blocks = [
        re.search(rf"(?ms)^    function {name}\(.*?^    }}", main)
        for name in ("downloadTrack", "_startDownload", "_nothingToDownload")
    ]
    receive = re.search(
        r'(?ms)^            if \(cmd.indexOf\(": AI_CLEAN;"\) === 0\) \{.*?^            }',
        main,
    )
    assert all(blocks) and receive
    suite = tmp_path / "tst_empty.qml"
    suite.write_text(
        """
import QtQuick
import QtTest
import "ui/PodcastLogic.js" as PodcastLogic
import "ui/TrackLogic.js" as TrackLogic

TestCase {
    id: root
    name: "Empty"
    property bool downloading: false
    property bool enabledHelper: false
    property string _dlPendingRaw: ""
    property string _dlCurrentQuery: ""
    property string command: ""
    property var said: []
    Timer { id: dlGuardTimer }
    function i18n(text, ...values) { return values.reduce((t, v, i) => t.replace("%" + (i + 1), v), text) }
    function notify(title, text, icon) { said = [title, text.split(" \u2014 ")[0], icon] }
    QtObject { id: executable; function exec(value) { root.command = value } }
    function test_nothing_data() { return [{tag: "by itself", helper: false}, {tag: "through the helper", helper: true}] }
    function test_nothing(data) {
        enabledHelper = data.helper; said = []; command = ""
        downloadTrack("[Advertisement]")
        if (data.helper) receive(command, "Sorry, there is no song in this")
        compare(said, ["Nothing found to download", 'No track matched "[Advertisement]"', "dialog-warning"])
        verify(!downloading)
        verify(!dlGuardTimer.running)
        verify(!command.startsWith(": DL_PICK;"))
    }
    function test_late_answer_data() {
        return [{tag: "a song", reply: "Queen - Radio Ga Ga"}, {tag: "chat", reply: "Sorry, there is no song in this"}]
    }
    function test_late_answer(data) {
        // The guard has given up by then, and has said so.
        enabledHelper = true; said = []; command = ""
        downloadTrack("Queen - Radio Ga Ga")
        downloading = false; _dlPendingRaw = ""; dlGuardTimer.stop()
        receive(command, data.reply)
        compare(said, [])
        verify(!downloading)
        verify(!dlGuardTimer.running)
        verify(!command.startsWith(": DL_PICK;"))
    }
"""
        + "\n".join(b[0] for b in blocks if b).replace(
            "Plasmoid.configuration.aiHelperEnabled", "enabledHelper"
        )
        + "\nfunction receive(cmd, stdout) {\n"
        + receive[0]
        + "\n}\n}\n"
    )
    result = subprocess.run(
        [runner, "-input", str(suite)],
        capture_output=True,
        text=True,
        env={**os.environ, "QT_QPA_PLATFORM": "offscreen"},
        timeout=30,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_the_button_does_not_look_for_a_station_slogan(tmp_path: Path) -> None:
    """ "Radio Caroline - www.radiocaroline.co.uk" is no song, and YouTube has a video for it all the same."""
    runner = os.environ.get("QMLTESTRUNNER", "/usr/lib/qt6/bin/qmltestrunner")
    if not os.access(runner, os.X_OK):
        pytest.skip(f"no Qt 6 qmltestrunner at {runner}")
    ui = Path(__file__).resolve().parents[1] / "package/contents/ui"
    (tmp_path / "ui").symlink_to(ui, target_is_directory=True)
    main = (ui / "main.qml").read_text()
    blocks = [
        re.search(rf"(?ms)^    function {name}\(.*?^    }}", main)
        for name in ("downloadCurrentTrack", "_currentTrackQuery")
    ]
    assert all(blocks)
    suite = tmp_path / "tst_slogan.qml"
    suite.write_text(
        """
import QtQuick
import QtTest
import "ui/TrackLogic.js" as TrackLogic

TestCase {
    id: root
    name: "Slogan"
    property string trackArtist: ""
    property string _lookupTitle: ""
    property string title: "On Air"
    property string currentStation: ""
    property string widgetTitle: "On Air"
    property var asked: []
    function downloadTrack(raw) { asked = ["search", raw] }
    function _nothingToDownload(raw) { asked = ["nothing", raw] }
    function test_slogan_data() {
        return [
            {tag: "a song", station: "Radio Caroline", artist: "Queen", song: "Radio Ga Ga", want: ["search", "Queen - Radio Ga Ga"]},
            {tag: "a song without an artist", station: "Radio Caroline", artist: "", song: "Hey Paula", want: ["search", "Hey Paula"]},
            {tag: "the station's address", station: "Radio Caroline", artist: "Radio Caroline", song: "www.radiocaroline.co.uk",
             want: ["nothing", "Radio Caroline - www.radiocaroline.co.uk"]},
            {tag: "the station's name", station: "RADIO BOB! Classic Rock", artist: "RADIO BOB", song: "Classic Rock",
             want: ["nothing", "RADIO BOB - Classic Rock"]},
            {tag: "a sweeper", station: "Radio Club 80", artist: "", song: "04 BG SWEEPERS", want: ["nothing", "04 BG SWEEPERS"]},
            {tag: "an address behind the song", station: "Radio Caroline", artist: "Queen", song: "Radio Ga Ga (www.radiocaroline.co.uk)",
             want: ["search", "Queen - Radio Ga Ga (www.radiocaroline.co.uk)"]},
            {tag: "nothing on", station: "Radio Caroline", artist: "", song: "", want: ["search", ""]},
        ]
    }
    function test_slogan(data) {
        currentStation = data.station; trackArtist = data.artist; _lookupTitle = data.song; asked = []
        downloadCurrentTrack()
        compare(asked, data.want)
    }
"""
        + "\n".join(b[0] for b in blocks if b).replace(
            "Plasmoid.title", "root.widgetTitle"
        )
        + "\n}\n"
    )
    result = subprocess.run(
        [runner, "-input", str(suite)],
        capture_output=True,
        text=True,
        env={**os.environ, "QT_QPA_PLATFORM": "offscreen"},
        timeout=30,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_a_song_in_the_lists_is_looked_up_like_the_one_on_air(tmp_path: Path) -> None:
    """The history keeps a line as it was shown, composer or year and all. Nobody calls a video that."""
    runner = os.environ.get("QMLTESTRUNNER", "/usr/lib/qt6/bin/qmltestrunner")
    if not os.access(runner, os.X_OK):
        pytest.skip(f"no Qt 6 qmltestrunner at {runner}")
    ui = Path(__file__).resolve().parents[1] / "package/contents/ui"
    (tmp_path / "ui").symlink_to(ui, target_is_directory=True)
    button = re.search(
        r"(?ms)^ +id: histGet$.*?^ +onClicked: (.*?)^ +}$",
        (ui / "FullRepresentation.qml").read_text(),
    )
    assert button
    suite = tmp_path / "tst_lists.qml"
    suite.write_text(
        """
import QtQuick
import QtTest
import "ui/TrackLogic.js" as TrackLogic

TestCase {
    id: root
    name: "Lists"
    property var histItem: ({})
    property string asked: ""
    function downloadTrack(raw) { asked = raw }
    function test_row_data() {
        return [
            {tag: "the composer", artist: "Ella Fitzgerald", song: "Smooth Sailing - Arnett Cobb", want: "Ella Fitzgerald - Smooth Sailing"},
            {tag: "the year", artist: "Chic", song: "Stage Fright - 1981", want: "Chic - Stage Fright"},
            {tag: "a mix", artist: "Moloko", song: "Sing It Back (Boris Musical Mix)", want: "Moloko - Sing It Back (Boris Musical Mix)"},
            {tag: "nobody", artist: "", song: "Hey Paula", want: "Hey Paula"},
            {tag: "the station first", artist: "Kaaosradio 24h", song: "Fuji Kureta - Rope", want: "Fuji Kureta - Rope"},
            {tag: "two acts", artist: "Queen / David Bowie", song: "Under Pressure (Rah Mix)",
             want: "Queen / David Bowie - Under Pressure (Rah Mix)"},
        ]
    }
    function test_row(data) {
        histItem = {model: {artist: data.artist, trackName: data.song, station: "Kaaosradio - 24h Chill"}}
        press()
        compare(asked, data.want)
    }
    function press() { BUTTON }
}
""".replace("BUTTON", button[1])
    )
    result = subprocess.run(
        [runner, "-input", str(suite)],
        capture_output=True,
        text=True,
        env={**os.environ, "QT_QPA_PLATFORM": "offscreen"},
        timeout=30,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_the_button_knows_the_mix_of_a_line_with_two_acts(tmp_path: Path) -> None:
    """Two acts before the song are shown as one artist. The video names them its own way, and the mix still counts."""
    runner = os.environ.get("QMLTESTRUNNER", "/usr/lib/qt6/bin/qmltestrunner")
    if not os.access(runner, os.X_OK):
        pytest.skip(f"no Qt 6 qmltestrunner at {runner}")
    ui = Path(__file__).resolve().parents[1] / "package/contents/ui"
    (tmp_path / "ui").symlink_to(ui, target_is_directory=True)
    main = (ui / "main.qml").read_text()
    names = ("downloadCurrentTrack", "_currentTrackQuery", "downloadTrack")
    blocks = [
        re.search(rf"(?ms)^    function {name}\(.*?^    }}", main) for name in names
    ]
    assert all(blocks)
    suite = tmp_path / "tst_button.qml"
    suite.write_text(
        """
import QtQuick
import QtTest
import "ui/SearchLogic.js" as SearchLogic
import "ui/TrackLogic.js" as TrackLogic

TestCase {
    id: root
    name: "Button"
    property string trackArtist: ""
    property string _lookupTitle: ""
    property string title: "On Air"
    property string currentStation: ""
    property string widgetTitle: "On Air"
    property bool downloading: false
    property bool enabledHelper: false
    property string query: ""
    function _startDownload(value) { query = value }
    function _nothingToDownload(raw) { query = "" }
    function test_line_data() {
        const mix = "Queen / David Bowie - Under Pressure (Rah Mix)"
        const bare = "Calvin Harris / Dua Lipa - One Kiss Radio Edit"
        return [
            {tag: "the video joins them with &", line: mix, pick: 0,
             found: [["Queen & David Bowie - Under Pressure (Rah Mix)", "Queen Official"]]},
            {tag: "the video joins them with feat.", line: mix, pick: 0,
             found: [["Queen feat. David Bowie - Under Pressure (Rah Mix)", "Queen Official"]]},
            {tag: "a concert in brackets", line: "Elton John / Kiki Dee - Don't Go Breaking My Heart (Live Aid 1985)", pick: 0,
             found: [["Elton John & Kiki Dee - Don't Go Breaking My Heart (Live Aid 1985)", "Live Aid"]]},
            {tag: "only the plain recording", line: mix, pick: -1,
             found: [["Queen & David Bowie - Under Pressure (Official Video)", "Queen Official"]]},
            {tag: "a mix without brackets", line: bare, pick: 0,
             found: [["Calvin Harris, Dua Lipa - One Kiss (Radio Edit)", "CalvinHarrisVEVO"]]},
            {tag: "a mix without brackets, another song of the two", line: bare, pick: -1,
             found: [["Calvin Harris & Dua Lipa - Potion (Radio Edit)", "CalvinHarrisVEVO"]]},
            {tag: "a mix without brackets, only the plain recording", line: "Queen / David Bowie - Under Pressure Rah Mix", pick: -1,
             found: [["Queen & David Bowie - Under Pressure (Official Video)", "Queen Official"]]},
            {tag: "a concert behind the dash, only the studio take", line: "Michael Jackson / Billie Jean - Live", pick: -1,
             found: [["Michael Jackson - Billie Jean (Official Video)", "Michael Jackson"]]},
            {tag: "no mix, another song of the two comes first", line: "Calvin Harris / Dua Lipa - Potion", pick: 1,
             found: [["Calvin Harris, Dua Lipa - One Kiss (Official Video)", "CalvinHarrisVEVO"], ["Potion", "Calvin Harris"]]},
            {tag: "no mix, a video named for the song alone", line: "ЖЕНЯ ТРОФИМОВ / КОМНАТА КУЛЬТУРЫ - ПОЕЗДА", pick: 0,
             found: [["Поезда", "Женя Трофимов - Topic"]]},
            {tag: "nobody beside the act", line: "Various Artists / Adele - Hello", pick: 1,
             found: [["Adele - Someone Like You", "AdeleVEVO"], ["Adele - Hello", "AdeleVEVO"]]},
            {tag: "nobody, a concert behind the dash, no such concert", line: "Various Artists / Billie Jean - Live", pick: -1,
             found: [["Michael Jackson - Billie Jean (Official Video)", "Michael Jackson"], ["Billie Eilish - Live", "Billie Eilish"]]},
        ]
    }
    function test_line(data) {
        // The header's reading of the line is what the button goes by.
        const shown = TrackLogic.parseTrackString(TrackLogic.preCleanTrack(TrackLogic.tidyTitle(data.line), currentStation))
        trackArtist = shown.artist; _lookupTitle = shown.title; downloading = false; query = ""
        downloadCurrentTrack()
        compare(SearchLogic.downloadPick(query, data.found.map(f => f[0]), data.found.map(f => f[1])), data.pick)
    }
"""
        + "\n".join(b[0] for b in blocks if b)
        .replace("Plasmoid.title", "root.widgetTitle")
        .replace("Plasmoid.configuration.aiHelperEnabled", "enabledHelper")
        + "\n}\n"
    )
    result = subprocess.run(
        [runner, "-input", str(suite)],
        capture_output=True,
        text=True,
        env={**os.environ, "QT_QPA_PLATFORM": "offscreen"},
        timeout=30,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
