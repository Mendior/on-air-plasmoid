# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""Exercise the song deadline against the decoder that can pause in place."""

import os
import subprocess
from pathlib import Path

import pytest


def test_shifted_song_expires_when_its_audio_ends(tmp_path: Path) -> None:
    runner = os.environ.get("QMLTESTRUNNER", "/usr/lib/qt6/bin/qmltestrunner")
    if not os.access(runner, os.X_OK):
        pytest.skip(f"no Qt 6 qmltestrunner at {runner}")
    ui = Path(__file__).resolve().parents[1] / "package/contents/ui"
    (tmp_path / "ui").symlink_to(ui, target_is_directory=True)
    source = (ui / "main.qml").read_text()
    listed = source[
        source.index(
            "            var listedTitle = RetryLogic.stationPlaylistTitle"
        ) : source.index("            if (timeshift.titleAnswer(cmd.indexOf")
    ]
    timer = source[
        source.index("    Timer {\n        id: playlistEnd") : source.index(
            "    onMetadataChanged: function()"
        )
    ]
    meta = source[
        source.index(
            "        playlistEnd.stop();",
            source.index("    onMetadataChanged: function()"),
        ) : source.index("            var raw = published")
    ]
    position = source[
        source.index(
            "        onPositionChanged: {",
            source.index(
                "        onPlayingChanged: {\n            root._castFailedName"
            ),
        ) : source.index(
            "        onMediaStatusChanged: {",
            source.index(
                "        onPlayingChanged: {\n            root._castFailedName"
            ),
        )
    ]
    (tmp_path / "tst_shift.qml").write_text(
        """
import QtQuick
import QtTest
import "ui"
import "ui/RetryLogic.js" as RetryLogic
import "ui/FaviconLogic.js" as FaviconLogic
TestCase {
    id: root
    name: "ShiftedSong"
    property string metadata: ""
    property bool _tsPaused: false
    property bool _stationPlaylist: true
    property string _healPendingUrl: ""
    property bool isError: false
    property bool fadeStopInProgress: false
    property bool _qtMetaWorks: false
    property int requests: 0
    function isPlaying() { return !_tsPaused }
    function nextSeq() { return 1 }
    function exec(cmd) {}
    function getStreamInfo(src, record, tick) { requests++ }
    Timer { id: infoTimer }
    Timer { id: fastRetryTimer }
    QtObject { id: timeshift; property bool shifted: false }
    QtObject { id: podcastEngine; function upNextHeard(source) {} }
    QtObject { id: playMusic; property double position: 0; property string source: "relay"
"""
        + position
        + """
    }
    HitMixClock { id: hitMixClock; app: root }
"""
        + timer
        + """
    onMetadataChanged: {
"""
        + meta
        + """
        }
    }
    function answer(cmd, formattedText) {
"""
        + listed
        + """
        root.metadata = formattedText
    }
    function test_expired_airing_stays_closed_when_a_poll_rounds_up() {
        const now = Date.now()
        const end = Math.ceil(now / 1000) + 1
        const prefix = "__STATION_PLAYLIST__\\nArtist\\tSong A\\t"
        const command = function(d) { return "reader.py --air-delay " + d + " 34.000 # ICYGEN 3 9" }
        hitMixClock.open("https://aud-stream-hitmix.nm-elemental.nelonenmedia.fi/playlist-256000.m3u8",
                         "/tmp/buffer-2.mka", now)
        const head = now / 1000 - 37
        hitMixClock.accept(hitMixClock.probe + hitMixClock.pending, head + " " + head, now)
        timeshift.shifted = true; _tsPaused = false
        playMusic.position = 5000
        answer(command("32.125"), prefix + end)
        compare(metadata, prefix + end)
        playMusic.position = 7500
        compare(metadata, "")
        answer(command("32.875"), prefix + (end + 1))
        compare(metadata, "", "A neighbouring rounded second cannot show the expired cover again")
        answer(command("32.875"), prefix + (end + 181))
        compare(metadata, prefix + (end + 181), "A later airing of the same recording can show its sleeve")
        metadata = ""
    }
    function test_audio_end_data() {
        return [{tag:"continued HitMix", station:"https://aud-stream-hitmix.nm-elemental.nelonenmedia.fi/playlist-256000.m3u8"},
                {tag:"other shifted station", station:"https://station.example/live"}]
    }
    function test_audio_end(data) {
        const now = Date.now()
        const end = Math.ceil(now / 1000) + 1
        const title = "__STATION_PLAYLIST__\\nArtist\\tSong A\\t" + end
        verify(RetryLogic.stationPlaylistTrack(title).until === end * 1000)
        hitMixClock.open(data.station, "/tmp/buffer-2.mka", now)
        if (hitMixClock.probe) {
            const head = now / 1000 - 20
            hitMixClock.accept(hitMixClock.probe + hitMixClock.pending, head + " " + head, now)
        }
        timeshift.shifted = false; _tsPaused = false
        playMusic.position = 5000
        metadata = title
        _tsPaused = true
        wait(end * 1000 - now + 150)
        compare(metadata, title, "Parking on the song holds its sleeve across the wall-clock deadline")
        timeshift.shifted = true; _tsPaused = false
        playMusic.position = 5050
        compare(metadata, title, "The decoder still has the end of the song to play")
        playMusic.position = 7500
        compare(metadata, data.tag === "continued HitMix" ? "" : title, "The old sleeve ends with this decoder's song")
        metadata = ""
    }
}
"""
    )
    run = subprocess.run(
        [runner, "-input", str(tmp_path)],
        capture_output=True,
        text=True,
        timeout=15,
        env={**os.environ, "QT_QPA_PLATFORM": "offscreen"},
        check=False,
    )
    assert run.returncode == 0, run.stdout + run.stderr
