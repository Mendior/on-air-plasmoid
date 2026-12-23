# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""Every button on the Playing page is in view at the popup's default size.

A My Music file left the record button half under the footer, and larger
fonts pushed whole rows off the page. The cover gives way to the buttons; a
popup made smaller than its default can still scroll.
"""

from pathlib import Path

import pytest
from popupface import run_face

TESTS = """
    function art() { return find(face, v => v._reservedBelow !== undefined) }
    function page() { return art().parent }
    function flick() { return page().parent.parent }

    function setState(s) {
        tc.playing = true
        root.currentStation = s.station || "Radio Paradise Mellow Mix"
        root.title = root.currentStation
        root.trackTitle = s.track !== undefined ? s.track
                        : "A song title long enough to take both of the heading's lines"
        root.trackArtist = s.artist !== undefined ? s.artist : "The Orchestra of Somewhere"
        playMusic.source = s.source || "http://127.0.0.1/stream"
        playMusic.duration = s.duration || 0
        playMusic.playbackState = 1                                   // playing
        playMusic.mediaStatus = s.status !== undefined ? s.status : 5   // buffered
        root._playingStationBitrate = 128
        root._podPlayingUrl = s.podcast ? String(playMusic.source) : ""
        root._podPlayingKey = s.podcast ? "key" : ""
        root._podPlayingShow = s.podcast ? "A Show With A Long Name About Things" : ""
        root._currentEpisodeFeed = s.podcast ? "http://127.0.0.1/feed" : ""
        root._podChaptersCur = s.chapters ? [[0, "Start"], [60, "The middle"]] : []
        root._podSilCur = s.chapters ? [[10, 12]] : []
        root._previewUrl = s.preview ? String(playMusic.source) : ""
        root._previewSaveUrl = root._previewUrl
        root.bigFace = s.face || "stop"
        root._wantsPlaying = true
        tc.isError = !!s.error
        root._friendlyError = s.error || ""
    }

    readonly property var states: [
        { "tag": "station" },
        { "tag": "paused station", "face": "play" },
        { "tag": "preview", "preview": true },
        { "tag": "episode", "podcast": true, "source": "file:///x/ep.mp3", "duration": 1800000, "artist": "",
          "face": "pause" },
        { "tag": "episode with chapters", "podcast": true, "chapters": true, "source": "file:///x/ep.mp3",
          "duration": 1800000, "artist": "", "face": "pause" },
        { "tag": "own file", "source": "file:///x/My%20Song.mp3", "duration": 240000, "station": "My Song",
          "face": "pause" },
        { "tag": "alarm tone", "source": String(root._alarmToneUrl), "duration": 32000,
          "station": "Wake-up alarm", "track": "", "artist": "", "least": 1 },   // the Stop
        { "tag": "error on two lines", "status": 7,
          "error": "The station refused the connection: it answered 403 Forbidden, "
                   + "which usually means the address has moved" },
    ]

    // Every control a listener presses, wherever it sits on the page.
    function controls(item) {
        return findAll(item, v => v.visible && (v.iconName !== undefined && v.enabledState !== undefined
                                                || v.pressedChanged !== undefined && v.from !== undefined
                                                || v.displayText !== undefined && v.popup !== undefined
                                                || v.down !== undefined && v.text !== undefined
                                                   && v.contentItem !== undefined))
    }
    // The page's height reaches the flickable a polish after the rows change.
    function settled() {
        var f = flick()
        waitForPolish(f)
        wait(50)
        return f
    }
    function inView(what, least) {
        var f = settled()
        // The empty gap under the last row may fall outside: no button does
        verify(f.contentHeight <= f.height + page().spacing + 0.5,
               what + ": the page is " + Math.round(f.contentHeight - f.height) + " px too tall")
        var found = controls(f.contentItem)
        verify(found.length >= (least || 3), what + ": " + found.length + " controls found")
        for (var c of found) {
            var at = c.mapToItem(f, 0, 0)
            var name = c.iconName || c.displayText || c.text || "the seek bar"
            verify(at.y > -0.5 && at.y + c.height <= f.height + 0.5,
                   what + ": " + name + " ends at " + Math.round(at.y + c.height) + " of " + Math.round(f.height))
        }
    }

    function open(width, height) {
        stations(3)
        openPopup()
        popup.width = width || face.Layout.preferredWidth
        popup.height = height || face.Layout.preferredHeight
        root.view = 1
        tryVerify(() => swipe().currentItem.mapToItem(swipe(), 0, 0).x === 0)
    }

    function test_every_button_is_in_view_data() { return states }
    function test_every_button_is_in_view(state) {
        if (Qt.application.font.pointSize !== FONT)
            skip("the KDE platform theme did not set the font")
        open()
        setState(state)
        inView(state.tag, state.least)
    }

    // At 288 px, the narrowest window, the episode's row was wider than the
    // page: its outer buttons were cut at both edges.
    function test_the_episode_row_fits_the_narrowest_window() {
        open(288)
        compare(face.width, 288)
        setState(states[4])    // chapters and the silence switch
        var f = settled()
        var row = find(f.contentItem, v => v.tooltipText === "Skip back 15 seconds").parent
        var shown = controls(row)
        compare(shown.length, 5)
        for (var c of shown) {
            // The page reaches past the window's sides, so the window decides
            var at = c.mapToItem(popup, 0, 0)
            var name = c.iconName || c.displayText || c.text
            verify(at.x >= -0.5 && at.x + c.width <= popup.width + 0.5,
                   name + " reaches from " + Math.round(at.x) + " to " + Math.round(at.x + c.width))
        }
        for (var button of shown) {
            var before = tc.asked.length
            mouseClick(button)
            if (button.popup) tryVerify(() => button.popup.visible, 2000, "the chapter list did not open")
            else if (button.checkable) verify(button.checked)
            else compare(tc.asked.length, before + 1, "nothing for " + button.text + button.iconName)
            if (button.popup) { button.popup.close(); tryVerify(() => !button.popup.visible) }
        }
        compare(tc.asked, ["skip:-15", "rate", "skip:30"])
    }

    // Smaller than the default, the page may scroll: the last row is reachable.
    function test_a_smaller_popup_scrolls() {
        open(312, 360)
        setState(states[5])    // a file has the most rows
        var f = settled()
        verify(f.contentHeight > f.height && f.interactive, "nothing to scroll, but something is off the page")
        f.contentY = f.contentHeight - f.height
        var last = controls(f.contentItem).reduce((low, c) => Math.max(low, c.mapToItem(f, 0, c.height).y), 0)
        verify(last <= f.height + 0.5, "the last row stays under the footer: " + last)
    }
"""


# Noto Sans is Plasma's font; DejaVu Sans is wider and taller and came out 2 px
# short with the cover still in place.
@pytest.mark.parametrize("family, percent", [("Noto Sans", 100), ("Noto Sans", 125), ("Noto Sans", 150),
                                             ("Noto Sans", 200), ("DejaVu Sans", 200)])
def test_the_playing_page_fits_the_default_popup(tmp_path: Path, family: str, percent: int) -> None:
    # The fonts a listener sets; Kirigami keeps its grid unit whatever they are,
    # so the popup stays 21 by 32 units.
    font = 10 * percent / 100
    (tmp_path / "kdeglobals").write_text(
        f"[General]\nfont={family},{font:g},-1,5,400,0,0,0,0,0\n"
        f"smallestReadableFont={family},{0.8 * font:g},-1,5,400,0,0,0,0,0\n")
    run_face(tmp_path, TESTS.replace("FONT", f"{font:g}"),
             XDG_CONFIG_HOME=str(tmp_path), QT_QPA_PLATFORMTHEME="kde",
             QT_QUICK_CONTROLS_STYLE="org.kde.desktop")
