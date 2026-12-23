# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""The settings pages themselves, under the desktop style the dialog uses."""

from pathlib import Path

from qmlblocks import run_qml

# The Appearance page reads these; the rest of a plasmoid it does not need.
APPEARANCE = """
import QtQuick
import QtTest

TestCase {
    id: tc
    name: "Sliders"
    when: windowShown
    width: 800
    height: 900
    visible: true

    property QtObject plasmoid: QtObject {
        property int formFactor: 0
        property QtObject configuration: QtObject { property real defaultVolume: 0.5 }
    }
    function i18n(s) { return s }
    function i18nc(c, s) { return s }
    function i18np(one, many, n) { return n === 1 ? one : many }

    function sliders(item, found) {
        if (item.from !== undefined && item.position !== undefined && item.snapMode !== undefined)
            found.push(item)
        for (const child of item.children || []) sliders(child, found)
        return found
    }

    // Plasma's desktop style draws a tick every step: 101 under the volume.
    function test_a_long_slider_has_a_bare_groove() {
        const comp = Qt.createComponent(Qt.resolvedUrl("ui/config/configAppearance.qml"))
        compare(comp.status, Component.Ready, comp.errorString())
        const page = createTemporaryObject(comp, tc, { width: 800, height: 850 })
        verify(page !== null)
        const all = sliders(page, [])
        const long = all.filter(it => (it.to - it.from) / it.stepSize + 1 > 10)
        compare(long.map(it => it.Accessible.name), ["Default volume", "Scrolling text speed"])
        for (const slider of long) {
            verify(slider.background && "activeControl" in slider.background,
                   "the desktop style did not load")
            compare(slider.background.activeControl, "", slider.Accessible.name)
        }
    }
}
"""


def test_no_settings_slider_is_underlined_with_ticks(tmp_path: Path) -> None:
    run_qml(tmp_path, APPEARANCE, QT_QUICK_CONTROLS_STYLE="org.kde.desktop")


# The Stations page reads its list from the plasmoid; nothing is fetched here.
STATIONS = """
import QtQuick
import QtTest

TestCase {
    id: tc
    name: "StationButtons"
    when: windowShown
    width: 1400
    height: 700
    visible: true

    property QtObject plasmoid: QtObject {
        property QtObject configuration: QtObject {
            property string servers: '[{"name": "Alpha", "hostname": "http://a.example/s", "active": true}]'
            property real speedfactor: 1
            function writeConfig() {}
        }
    }
    // A translation half as long again as the English.
    property bool longer: false
    function i18n(s) {
        var out = s
        for (var i = 1; i < arguments.length; i++) out = out.replace("%" + i, arguments[i])
        return longer ? out + "m".repeat(Math.ceil(out.length / 2)) : out
    }
    function i18np(one, many, n) { return n === 1 ? one : many }

    function open(width) {
        const comp = Qt.createComponent(Qt.resolvedUrl("ui/config/configGeneral.qml"))
        compare(comp.status, Component.Ready, comp.errorString())
        const page = createTemporaryObject(comp, tc, { width: width, height: 600 })
        verify(page !== null)
        wait(50)
        return page
    }
    function byIcon(item, name) {
        if (item.icon !== undefined && item.icon.name === name && item.pressed !== undefined) return item
        for (const child of item.children) {
            const hit = byIcon(child, name)
            if (hit) return hit
        }
        return null
    }
    function buttons(page) {
        return ["list-add", "download", "view-refresh", "document-import", "document-export"]
            .map(name => byIcon(page.footer, name))
    }
    function linkIn(item) {
        if (item.url !== undefined && item.text !== undefined) return item
        for (const child of item.children) {
            const hit = linkIn(child)
            if (hit) return hit
        }
        return null
    }
    function box(page, item) {
        const at = item.mapToItem(page, 0, 0)
        return { left: at.x, top: at.y, right: at.x + item.width, bottom: at.y + item.height }
    }
    // Whole, inside the page, clear of each other and answering a press.
    function verifyInReach(page) {
        const all = buttons(page)
        const boxes = all.map(button => box(page, button))
        const links = box(page, linkIn(page.footer))
        verify(boxes.every(b => b.bottom <= links.top), "the links lie on the buttons")
        for (let i = 0; i < all.length; i++) {
            const at = boxes[i], text = all[i].text
            verify(all[i].visible, text + " is hidden")
            verify(all[i].width >= all[i].implicitWidth, text + " is squeezed")
            verify(at.left >= 0 && at.right <= page.width, text + " ends at " + at.right + " of " + page.width)
            verify(at.top >= 0 && at.bottom <= page.height, text + " is below the page")
            for (let j = 0; j < i; j++) {
                const other = boxes[j]
                verify(at.left >= other.right || other.left >= at.right
                       || at.top >= other.bottom || other.top >= at.bottom, text + " lies on " + all[j].text)
            }
            if (!all[i].enabled) continue
            let clicked = 0
            const count = () => clicked++
            all[i].clicked.connect(count)
            mousePress(all[i])
            verify(all[i].pressed, text + " cannot be pressed")
            // Let go somewhere else: the button's own work stays undone.
            mouseMove(all[i], -20, -20)
            mouseRelease(all[i], -20, -20)
            all[i].clicked.disconnect(count)
            compare(clicked, 0)
        }
    }
    // As it has always been: one line, the logo buttons after Add, Import and
    // Export against the right edge with the same margin.
    function verifyOneLine(page) {
        const [add, fetch, again, load, save] = buttons(page).map(button => box(page, button))
        compare([fetch.top, again.top, load.top, save.top], [add.top, add.top, add.top, add.top])
        const gap = fetch.left - add.right
        verify(gap > 0 && gap < 20, "gap " + gap)
        fuzzyCompare(again.left - fetch.right, gap, 0.5)
        fuzzyCompare(load.right, save.left - gap, 1.5)
        fuzzyCompare(page.width - save.right, add.left, 1.5)
        verify(load.left - again.right > gap, "Import moved off the right edge")
    }

    // Widths that chase each other only warn, so the warning fails the case.
    function init() { failOnWarning(/[Bb]inding loop|recursive rearrange|polish.* loop/) }
    function cleanup() { longer = false }

    function test_a_narrow_window_keeps_every_button_in_reach_data() {
        return [{tag: "320", width: 320}, {tag: "420", width: 420}, {tag: "600", width: 600}]
    }
    function test_a_narrow_window_keeps_every_button_in_reach(data) {
        longer = true
        const page = open(data.width)
        verifyInReach(page)
        // While the logos come in, the first of them says how far it is.
        page._logoFetching = true
        wait(50)
        verifyInReach(page)
    }
    function test_a_wide_window_keeps_one_line_data() {
        return [{tag: "english", width: 800, longer: false}, {tag: "longer texts", width: 1100, longer: true},
                {tag: "a fraction of a pixel", width: 912.7, longer: false}]
    }
    function test_a_wide_window_keeps_one_line(data) {
        longer = data.longer
        const page = open(data.width)
        verifyOneLine(page)
        verifyInReach(page)
    }
    function test_the_line_comes_back_when_the_window_grows() {
        longer = true
        const page = open(320)
        verifyInReach(page)
        page.width = 1100
        wait(50)
        verifyOneLine(page)
        page.width = 320
        wait(50)
        verifyInReach(page)
    }
}
"""


def test_the_station_buttons_stay_in_a_narrow_window(tmp_path: Path) -> None:
    run_qml(tmp_path, STATIONS, QT_QUICK_CONTROLS_STYLE="org.kde.desktop")
