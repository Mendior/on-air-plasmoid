// SPDX-FileCopyrightText: 2026 Egon Greenberg
// SPDX-License-Identifier: LGPL-2.0-or-later
import QtQuick
import QtTest
import "../../package/contents/ui" as Ui

TestCase {
    id: suite
    name: "PlaybackSleepControl"

    function i18n(s) { return s }

    Component { id: lease; QtObject {} }
    Component { id: control; Ui.PlaybackSleepControl { sourceComponent: lease } }
    Component { id: nativeControl; Ui.PlaybackSleepControl {} }

    function test_the_preference_follows_local_and_cast_playback() {
        const c = createTemporaryObject(control, suite)
        c.playing = true
        compare(c.item, null)
        c.preventSleep = true
        verify(c.item !== null)
        const first = c.item
        c.casting = true
        c.playing = false
        compare(c.item, first)
        c.preventSleep = false
        compare(c.item, null)
        c.preventSleep = true
        verify(c.item !== null)
        c.casting = false
        compare(c.item, null)
        c.playing = true
        verify(c.item !== null)
        c.playing = false
        compare(c.item, null)
    }

    function test_removing_one_instance_releases_only_its_request() {
        const a = control.createObject(suite, {preventSleep: true, playing: true})
        const b = createTemporaryObject(control, suite, {preventSleep: true, casting: true})
        const first = a.item
        const second = b.item
        verify(Qt.isQtObject(first) && Qt.isQtObject(second) && first !== second)
        a.destroy()
        tryVerify(function() { return !Qt.isQtObject(first) })
        compare(b.item, second)
    }

    function test_a_missing_backend_leaves_playback_alone() {
        const c = createTemporaryObject(control, suite, {sourceComponent: null, preventSleep: true, playing: true})
        compare(c.supported, false)
        compare(c.active, false)
        compare(c.item, null)
    }

    function test_the_installed_backend_requests_only_suspend() {
        const c = createTemporaryObject(nativeControl, suite)
        compare(c.item, null)
        const nativeType = Qt.createComponent("org.kde.guiaddons", "SystemInhibitor", Component.PreferSynchronous, c)
        compare(c.supported, nativeType.status === Component.Ready)
        // Older Frameworks can still load the control and the rest of the applet.
        if (!c.supported) {
            compare(c.sourceComponent.status, Component.Error)
            return
        }
        // Keep the native request off the session bus in the ordinary test run.
        const request = createTemporaryObject(c.sourceComponent, suite, {enabled: false})
        verify(request !== null)
        // In the desktop portal Suspend is 4. Adding Idle (8) would block locking.
        compare(request.types, 4)
        verify(request.reason.indexOf("On Air") !== -1)
    }
}
