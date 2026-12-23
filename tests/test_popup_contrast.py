# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""The Playing page's small text over a blurred cover, read from the pixels.

The software renderer draws everything but MultiEffect. A cover of one colour
stays one colour under the blur, so a flat layer with the effect's own colour
steps and opacity stands in for it; the aurora, the pills and the text are real.
"""

import struct
import zlib
from pathlib import Path

import pytest
from qmlblocks import UI, block, run_qml

FACE = (UI / "FullRepresentation.qml").read_text(encoding="utf-8")
SMALL = "font.pointSize: Kirigami.Theme.smallFont.pointSize"


def _cover(path: Path, rgb: tuple[int, int, int]) -> None:
    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))

    rows = (b"\x00" + bytes(rgb) * 16) * 16
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 16, 16, 8, 2, 0, 0, 0))
                     + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))


def _scene(background: str, text: str) -> str:
    # Large letters, so that stems are wide enough to carry their full colour
    pill = block(FACE, "implicitHeight: brLabel.implicitHeight").replace(SMALL, "font.pointSize: 24")
    labels = block(FACE, "id: labelsCol").replace(SMALL, "font.pointSize: 24")
    labels = labels.replace("level: 2\n", "level: 2\nfont.pointSize: 24\n")
    labels = labels.replace("id: artistLabel\n", "id: artistLabel\nfont.pointSize: 24\n")
    return """
import QtQuick
import QtQuick.Layouts
import QtTest
import org.kde.kirigami as Kirigami
import org.kde.plasma.components as PlasmaComponents3
import org.kde.plasma.plasmoid
import "ui"
import "ui/ColorLogic.js" as ColorLogic

Item {
    id: root
    width: 378
    height: 391
    Kirigami.Theme.inherit: false
    Kirigami.Theme.backgroundColor: "BACKGROUND"
    Kirigami.Theme.textColor: "TEXT"
    property color accent: "#6FCF97"
    property color accentText: ColorLogic.readable(accent, Kirigami.Theme.backgroundColor, accent)
    property string currentStation: "Deep House Lounge"
    property string trackTitle: "Midnight City"
    property string trackArtist: "Harbour Strings"
    property string _podPlayingShow: ""
    function i18n(s, n) { return n === undefined ? s : s.replace("%1", n) }
    function isPlaying() { return true }
    Item {
        id: fullRepresentation
        property bool _podcastPlaying: false
        property int _nowBitrate: 128
        property string _bitrateSourceText: ""
    }
    Rectangle { anchors.fill: parent; color: Kirigami.Theme.backgroundColor }
    PlayerBackdrop {
        id: backdrop
        anchors.fill: parent
        plain: false
        motionAllowed: false
        streamActive: true
        playingPage: true
        accent: root.accent
        accentTeal: "#2BB3A3"
        artwork: Qt.resolvedUrl("cover.png")
    }
    Rectangle { id: coverLayer; anchors.fill: parent }
    ColumnLayout {
        y: 150
        width: root.width
PILL
LABELS
    }

    TestCase {
        name: "Contrast"
        when: windowShown

        // MultiEffect's colour steps: contrast, brightness, then saturation
        function shaded(cover, effect) {
            const k = 1 + effect.contrast
            let c = [cover.r, cover.g, cover.b].map(v => (v - 0.5) * k + 0.5 + effect.brightness)
            const gray = 0.299 * c[0] + 0.587 * c[1] + 0.114 * c[2]
            c = c.map(v => Math.max(0, Math.min(1, gray + (1 + effect.saturation) * (v - gray))))
            return Qt.rgba(c[0], c[1], c[2], 1)
        }

        // The contrast of the letters' own pixels against what is under each
        function measure(item, lettered, bare) {
            const at = item.mapToItem(root, 0, 0)
            const found = []
            for (let y = Math.floor(at.y); y < at.y + item.height; y++)
                for (let x = Math.floor(at.x); x < at.x + item.width; x++) {
                    const ratio = ColorLogic.contrast(lettered.pixel(x, y), bare.pixel(x, y))
                    if (ratio > 1.05)
                        found.push(ratio)
                }
            found.sort((a, b) => a - b)
            verify(found.length > 50, "no letters found to measure")
            return found[Math.floor(found.length * 0.9)]
        }

        function test_reads() {
            let effect = null
            for (const child of backdrop.children)
                if (child.brightness !== undefined)
                    effect = child
            tryVerify(() => effect.opacity > 0.54, 5000, "the cover never faded in")
            effect.visible = false
            coverLayer.color = shaded(Qt.color("COVER"), effect)
            coverLayer.opacity = effect.opacity
            tryCompare(titleHeading, "opacity", 1)
            tryVerify(() => Math.abs(artistLabel.opacity - 0.8) < 0.001)
            const station = labelsCol.children[0]
            compare(station.text, "Deep House Lounge")
            waitForRendering(root, 200)
            const lettered = grabImage(root)
            brLabel.opacity = 0
            labelsCol.opacity = 0
            waitForRendering(root, 200)
            const bare = grabImage(root)
            brLabel.opacity = 1
            labelsCol.opacity = 1
            CHECKS
        }
    }
}
""".replace("BACKGROUND", background).replace("TEXT", text).replace("PILL", pill).replace("LABELS", labels)


COVERS = [("dark", (0, 0, 0)), ("red", (255, 0, 0)), ("blue", (0, 0, 255))]


@pytest.mark.parametrize(("name", "rgb"), COVERS, ids=[name for name, _ in COVERS])
def test_the_light_theme_reads_over_the_cover(tmp_path: Path, name: str, rgb: tuple[int, int, int]) -> None:
    _cover(tmp_path / "cover.png", rgb)
    checks = """
            const read = {
                "bitrate": measure(brLabel, lettered, bare), "station": measure(station, lettered, bare),
                "title": measure(titleHeading, lettered, bare), "artist": measure(artistLabel, lettered, bare)
            }
            console.log("measured", JSON.stringify(read))
            verify(read.bitrate >= 4.5 && read.station >= 4.5 && read.artist >= 4.5 && read.title >= 3,
                   "unreadable over the COVERNAME cover: " + JSON.stringify(read))
"""
    qml = _scene("#eff0f1", "#232629").replace("CHECKS", checks.strip())
    run_qml(tmp_path, qml.replace("COVERNAME", name).replace("COVER", "#%02x%02x%02x" % rgb))


def test_the_dark_theme_is_left_as_it_was(tmp_path: Path) -> None:
    _cover(tmp_path / "cover.png", (0, 0, 0))
    checks = """
            compare(effect.brightness, -0.25)
            compare(station.opacity, 0.6)
            compare(brLabel.parent.color, Qt.alpha(root.accent, 0.12))
"""
    qml = _scene("#2a2e32", "#fcfcfc").replace("CHECKS", checks.strip())
    run_qml(tmp_path, qml.replace("COVER", "#000000"))
