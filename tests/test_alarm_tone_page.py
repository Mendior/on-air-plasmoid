# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""While the wake-up tone rings, the Playing page is its name and a big Stop.

It looked like a podcast episode: a seek bar running 0:28/0:32, a "1x" speed
button, Vote and Download, around the one button a sleeper is looking for.
An episode and an own file keep every control they had.
"""

from pathlib import Path

from popupface import run_face

TESTS = """
    function play(source, name) {
        playMusic.source = source
        playMusic.duration = 32000
        playMusic.position = 28000
        playMusic.mediaStatus = 5        // buffered
        playMusic.playbackState = 1      // playing
        playMusic.metaData = ({ "value": key => 128000 })
        tc.playing = true
        root.currentStation = name
        root.bigFace = "stop"
        wait(150)
    }
    function opened() {
        reload(["Radio One", "Classic FM"])
        root.view = 1
        openPopup()
        playMusic.duration = 0
    }
    function page() { return need(face, v => v._side !== undefined, "the cover").parent }
    // Everything a listener presses or drags on the Playing page.
    function controls() {
        return findAll(page(), v => onScreen(v)
                       && (v.iconName !== undefined && v.enabledState !== undefined
                           || v.pressedChanged !== undefined && v.from !== undefined
                           || v.down !== undefined && v.contentItem !== undefined && v.text !== undefined))
    }
    function offered() { return controls().map(v => v.tooltipText || v.text || "a slider") }
    function says(text) { return !!find(page(), v => v.text === text && onScreen(v)) }

    function test_the_tone_is_its_name_and_a_big_stop() {
        opened()
        play(root._alarmToneUrl, "Wake-up alarm")
        verify(says("Wake-up alarm"), "no name")
        compare(offered(), ["Stop"])
        verify(!says("0:28") && !says("128 kb/s"), "the tone is not a recording to seek in")
        var stop = controls()[0]
        compare(stop.implicitWidth, Kirigami.Units.gridUnit * 4.5)
        mouseClick(stop)
        compare(tc.asked, ["transport:PlayPause"])
    }

    function test_an_own_file_keeps_its_controls() {
        opened()
        play(root._alarmToneUrl, "Wake-up alarm")
        play("file:///x/My%20Song.mp3", "My Song")
        var all = offered()
        for (var what of ["a slider", "Skip back 15 seconds", "1x", "Vote for this station in the worldwide catalog",
                          "Find and download this track (for offline listening)", "Previous station", "Next station"])
            verify(all.indexOf(what) >= 0, what + " is gone: " + all)
        verify(says("0:28") && says("128 kb/s"))
    }

    function test_an_episode_keeps_its_controls() {
        opened()
        root._podPlayingUrl = "file:///x/ep.mp3"
        root._podPlayingKey = "key"
        play("file:///x/ep.mp3", "An Episode")
        var all = offered()
        for (var what of ["a slider", "1x", "Mark as played"])
            verify(all.indexOf(what) >= 0, what + " is gone: " + all)
    }
"""


def test_the_wake_up_tone_is_an_alarm_not_an_episode(tmp_path: Path) -> None:
    run_face(tmp_path, TESTS)
