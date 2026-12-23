// SPDX-FileCopyrightText: 2026 Egon Greenberg
// SPDX-License-Identifier: LGPL-2.0-or-later
// The settings pages in a language longer than English, in the window they
// open in and in the narrowest one Plasma lets them have: 810 and 540 px,
// less the sidebar. A check box, a note and a row of buttons are as wide as
// their text by themselves: one long line put everything on the page past
// the window's edge, and Export could not be reached at all.
import QtQuick
import QtTest

TestCase {
    id: tc
    name: "SettingsWidth"
    when: windowShown
    width: 683
    height: 500
    visible: true

    property QtObject plasmoid: QtObject {
        property int formFactor: 0
        property QtObject configuration: QtObject {
            property real defaultVolume: 0.5
            property bool syncAutoCare: true
            property var syncManualOnly: true
        }
    }
    function i18n(s) {
        var out = s
        for (var i = 1; i < arguments.length; i++) out = out.replace("%" + i, arguments[i])
        return s.length < 12 ? out + "ungen" : out + ", " + out
    }
    function i18nc(c, s) { return i18n(s) }
    function i18np(one, many, n) { return i18n(n === 1 ? one : many, n) }

    // Every control and text on the page, at any depth
    function parts(item, out) {
        for (var kid of item.children || []) {
            if (!kid.visible || kid.width <= 0) continue
            if (kid.hasOwnProperty("text") || kid.hasOwnProperty("value") || kid.hasOwnProperty("currentIndex")) out.push(kid)
            else parts(kid, out)
        }
        return out
    }

    function test_nothing_reaches_past_the_window_data() {
        var rows = []
        for (var width of [413, 683]) {
            rows.push({ tag: "Appearance " + width, file: "configAppearance.qml", least: 40, given: { width: width,
                        cfg_icon: "/home/listener/Pictures/Icons/a-long-name-for-the-logo-of-a-radio-station-512x512.png" } })
            rows.push({ tag: "Automation " + width, file: "configAutomation.qml", least: 15, given: { width: width } })
            rows.push({ tag: "Recording " + width, file: "configRecording.qml", least: 5, given: { width: width } })
            rows.push({ tag: "Stations " + width, file: "configGeneral.qml", least: 5, given: { width: width,
                        cfg_servers: JSON.stringify([{ name: "Radio", hostname: "https://example.invalid/1", active: true, icon: "" }]) } })
        }
        return rows
    }
    function test_nothing_reaches_past_the_window(data) {
        var c = Qt.createComponent(Qt.resolvedUrl("../../package/contents/ui/config/" + data.file))
        compare(c.status, Component.Ready, c.errorString())
        data.given.height = tc.height
        var page = createTemporaryObject(c, tc, data.given)
        verify(page !== null)
        waitForRendering(page, 1000)
        wait(100)
        var found = parts(page, [])
        verify(found.length >= data.least, "only " + found.length + " controls on the page")
        var beyond = found.filter(it => it.mapToItem(page, it.width, 0).x > page.width + 1)
                          .map(it => (it.text || String(it)) + " by " + Math.round(it.mapToItem(page, it.width, 0).x - page.width))
        compare(beyond.slice(0, 5).join("\n"), "")
    }
}
