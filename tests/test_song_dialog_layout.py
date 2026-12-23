# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""Lay the song search dialog out in Plasma's desktop style, the one the popup is drawn in.

The QML suite draws it in Qt's own style, where a check box cuts a long label
short. In the desktop style the label wraps, and that is what a listener
with a narrow popup has to read.
"""

import os
import subprocess
from pathlib import Path

import pytest


def test_the_song_dialog_fits_a_narrow_popup_in_the_desktop_style(tmp_path: Path) -> None:
    runner = os.environ.get("QMLTESTRUNNER", "/usr/lib/qt6/bin/qmltestrunner")
    if not os.access(runner, os.X_OK):
        pytest.skip(f"no Qt 6 qmltestrunner at {runner}")
    ui = Path(__file__).resolve().parents[1] / "package/contents/ui"
    (tmp_path / "ui").symlink_to(ui, target_is_directory=True)
    case = tmp_path / "tst_songdialog.qml"
    case.write_text("""
import QtQuick
import QtTest
import "ui" as ARP

TestCase {
    id: test
    name: "SongDialogDesktopStyle"
    width: 288
    height: 480
    visible: true
    when: windowShown
    property bool longer: false
    function i18n(value, arg) {
        const text = longer ? value + " " + value : value
        return arg === undefined ? text : text.replace("%1", String(arg))
    }
    ARP.LiveSongSearch { id: dialog; parent: test }
    function test_fit_data() {
        return [{tag: "English", longer: false}, {tag: "a longer language", longer: true}]
    }
    function test_fit(data) {
        longer = data.longer
        dialog.open()
        tryCompare(dialog, "opened", true)
        dialog.matches = [{artist: "Queen", title: "One Vision", expires: Date.now() + 60000,
            station: {name: "FM Club", url: "https://radio.example.org/1", countrycode: "FI", bitrate: 192,
                      codec: "MP3", stationuuid: "c2464ff0-5841-43be-9a1d-000000000001",
                      recordability: "recordable", directMp3: true}}]
        const content = dialog.contentItem, list = findChild(content, "liveSongList")
        tryVerify(() => list.itemAtIndex(0) !== null)
        waitForRendering(content)
        compare(dialog.width, 288)
        verify(dialog.x >= 0 && dialog.x + dialog.width <= test.width + 0.5,
               "song dialog ends at " + (dialog.x + dialog.width) + " of " + test.width)
        verify(dialog.y >= 0 && dialog.y + dialog.height <= test.height + 0.5,
               "song dialog bottom at " + (dialog.y + dialog.height) + " of " + test.height)
        for (let i = 0; i < content.children.length; ++i) {
            const child = content.children[i]
            verify(!child.visible || child.x + child.width <= content.width + 0.5,
                   child + " ends at " + (child.x + child.width) + " of " + content.width)
        }
        const words = findChild(content, "trimSpeech").contentItem
        verify(words.lineCount > 1, "the check box keeps its words on one line")
        verify(!words.truncated, "the check box cuts its words short")
        const row = list.itemAtIndex(0), title = findChild(row, "liveSongTitle")
        verify(findChild(row, "recordNextMatch").visible)
        verify(title.width >= row.width * 0.6,
               "the title has " + Math.round(title.width) + " px of a " + Math.round(row.width) + " px row")
        dialog.close()
        tryCompare(dialog, "visible", false)
    }
}
""")
    result = subprocess.run(
        [runner, "-input", str(case)],
        env={**os.environ, "QT_QPA_PLATFORM": "offscreen", "QT_QUICK_CONTROLS_STYLE": "org.kde.desktop"},
        capture_output=True, text=True, timeout=60, check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
