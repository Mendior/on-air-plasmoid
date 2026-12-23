# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""The station rows' buttons say their station and answer no Alt key of their own.

Plasma's desktop style picks an Alt key for every button out of the letters of
its text. With the station's name there for a screen reader, Alt+J removed
"Jazz FM" and Alt+L hid "Klassika" (measured with ten rows). Runs in that
style, the one the settings window has; the default one picks no keys.
"""

from qmlblocks import run_qml

QML = """
import QtQuick
import QtTest

TestCase {
    id: tc
    name: "StationRowKeys"
    when: windowShown
    width: 900
    height: 700
    visible: true

    property QtObject plasmoid: QtObject {
        property QtObject configuration: QtObject {
            property string servers: ""
            property real speedfactor: 1
            function writeConfig() {}
        }
    }
    function i18n(s) {
        var out = s
        for (var i = 1; i < arguments.length; i++) out = out.replace("%" + i, arguments[i])
        return out
    }
    function i18np(one, many, n) { return n === 1 ? one : many }

    // Nothing is asked of any server: some keys reach the logo buttons.
    function quiet() {
        return { open: function() {}, setRequestHeader: function() {}, send: function() {},
                 abort: function() {} }
    }

    readonly property var names: ["Jazz FM", "Klassika", "Vikerraadio", "Sky Plus", "Raadio 2",
                                  "R&B Hits", "Retro FM", "Star FM", "Kuku", "Elmar"]

    function buttons(item) {
        var found = [], todo = [item]
        while (todo.length) {
            var it = todo.shift()
            if (it.action && it.display !== undefined) found.push(it)
            var kids = it.children || []
            for (var i = 0; i < kids.length; i++) todo.push(kids[i])
        }
        return found
    }

    function test_no_alt_key_edits_hides_or_removes_a_station() {
        plasmoid.configuration.servers = JSON.stringify(names.map(function(name, i) {
            return { name: name, hostname: "http://s" + i + ".invalid/s", favicon: "x",
                     active: i !== 1 }
        }))
        var c = Qt.createComponent(Qt.resolvedUrl("ui/config/configGeneral.qml"))
        compare(c.status, Component.Ready, c.errorString())
        var page = createTemporaryObject(c, tc, { width: 900, height: 700, makeRequest: quiet })
        verify(page)
        var hunt = Array.from(page.contentData).find(o => o && o.readPage !== undefined)
        hunt.headers = null
        hunt.makeRequest = quiet
        var dialog = Array.from(page.contentData).find(o => o && o.updateOkEnabled !== undefined)
        tryVerify(() => page.view.itemAtIndex(2) !== null)
        wait(100)

        // What a screen reader is given: the verb and the station, nothing else.
        var said = buttons(page.view.itemAtIndex(0)).map(b => b.Accessible.name)
        compare(said.join(" | "), "Edit Jazz FM | Hide Jazz FM | Remove Jazz FM")
        compare(buttons(page.view.itemAtIndex(1))[1].Accessible.name, "Show Klassika")

        var hit = []
        var before = JSON.stringify(page.getServersArray())
        for (var code = Qt.Key_0; code <= Qt.Key_Z; code++) {
            if (code > Qt.Key_9 && code < Qt.Key_A) continue
            var key = "Alt+" + String.fromCharCode(code)
            keyClick(code, Qt.AltModifier)
            // The style presses its button a moment after the key.
            wait(150)
            var after = JSON.stringify(page.getServersArray())
            if (after !== before) hit.push(key + " changed the list")
            before = after
            if (!dialog.visible) continue
            // "Add…" under the list may have a key; a row's "Edit" may not.
            if (page.dialogMode !== -1) hit.push(key + " opened a station")
            dialog.close()
            tryVerify(() => !dialog.visible)
        }
        compare(hit.join(", "), "")
    }
}
"""


def test_no_station_row_button_takes_an_alt_key(tmp_path):
    run_qml(tmp_path, QML, QT_QUICK_CONTROLS_STYLE="org.kde.desktop")
