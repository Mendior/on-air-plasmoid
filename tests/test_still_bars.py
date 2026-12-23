# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""With animations switched off in System Settings, the bars stand still.

They kept bouncing while every other animation on the desktop had stopped.
Standing, they keep the shape of a level meter, so what plays is still marked
and does not read as the pause sign.
"""

from pathlib import Path

from qmlblocks import run_qml

QML = """
import QtQuick
import QtTest
import org.kde.kirigami as Kirigami
import "ui"

TestCase {
    name: "StillBars"
    width: 100; height: 100
    visible: true
    when: windowShown

    EqBars { id: bars; bars: 3; barWidth: 3; minHeight: 4; maxHeight: 20; animating: true }

    function heights() {
        var out = []
        for (var i = 0; i < bars.children.length; i++) {
            var slot = bars.children[i]
            if (slot.width === bars.barWidth) out.push(slot.children[0].height)
        }
        return out
    }

    function test_the_bars_stand_still_and_stay_marked() {
        // Kirigami answers 1 ms, not 0, when animations are off.
        if (Kirigami.Units.longDuration > 1)
            skip("the KDE platform theme did not switch animations off")
        var still = heights()
        wait(500)
        compare(heights(), still)
        compare(still.length, 3)
        verify(still.some(h => h > 8) && still.some(h => h !== still[0]), "no meter shape: " + still)
        bars.paused = true
        compare(heights(), [14, 14, 0])
    }
}
"""


def test_the_bars_stand_still_without_animations(tmp_path: Path) -> None:
    (tmp_path / "kdeglobals").write_text("[KDE]\nAnimationDurationFactor=0\n")
    run_qml(tmp_path, QML, XDG_CONFIG_HOME=str(tmp_path), QT_QPA_PLATFORMTHEME="kde")
