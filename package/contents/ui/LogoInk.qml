/*
 *  SPDX-FileCopyrightText: 2026 Egon Greenberg
 *
 *  SPDX-License-Identifier: LGPL-2.0-or-later
 */
// What a logo needs behind it to be read. A see-through logo the colour of the
// desktop vanishes into it: a white one on a light tray stood at 1.68 to 1, a
// black one on a dark tray at 2.32. plate is "" while nothing is needed.
//
// The picture is grabbed small from a copy of the item that draws it. The copy
// comes from memory, so nothing is asked of the network for it.

import QtQuick
import org.kde.kirigami as Kirigami

import "ColorLogic.js" as ColorLogic
import "CoverLogic.js" as CoverLogic

Item {
    id: reader

    property Image picture: null
    // What the logo sits on while nothing is done about it.
    property color surface: ColorLogic.washed(Kirigami.Theme.backgroundColor, Kirigami.Theme.textColor, 0.1)
    // A list's tray stays as it is under a logo with colours of its own.
    property bool neutralOnly: true
    property var ink: null
    readonly property string plate: CoverLogic.plateFor(ink, surface, [
        ColorLogic.washed(Kirigami.Theme.backgroundColor, Kirigami.Theme.textColor, 0.45), "#ffffff", "#1f1f1f"
    ], neutralOnly)

    // The picture to read, "" while there is none or it cannot be see-through.
    readonly property string _address: picture && picture.status === Image.Ready && picture.width > 0
        && CoverLogic.mayBeSeeThrough(picture.source) ? picture.source.toString() : ""
    property int _asked: 0
    // The grab keeps its picture's address alive for as long as it is held.
    property var _grab: null
    property string _grabbed: ""
    // Only a window on screen can be grabbed from, and a logo can well arrive
    // while the popup is shut: it is read when the popup opens.
    readonly property bool _onScreen: Window.visibility !== Window.Hidden
    on_OnScreenChanged: if (_onScreen && !ink) look()
    on_AddressChanged: Qt.callLater(look)
    Component.onCompleted: look()

    function look() {
        ink = CoverLogic.keptInk(_address)
        if (_grab) sample.unloadImage(_grabbed)
        _grab = null
        var asked = ++_asked
        if (!_address || ink || !_onScreen) return
        // Qt deletes a grab with the item it is taken from, also while the
        // render thread is still writing it, and all of plasmashell goes down.
        // A row can go at any moment: the search did it on every letter. The
        // window keeps this copy until it is read. Its picture is in memory.
        var copy = copies.createObject(reader.Window.contentItem, {
            asker: reader, source: picture.source, sourceSize: picture.sourceSize,
            fillMode: picture.fillMode, width: picture.width, height: picture.height
        })
        var grabbing = copy.grabToImage(function(grab) {
            var asker = copy.asker
            copy.destroy()
            // A row scrolled away leaves the window first and is deleted later.
            if (!asker || !asker.Window.window || asked !== asker._asked) return
            asker.take(grab)
        }, Qt.size(48, 48))
        if (!grabbing) copy.destroy()
    }

    function take(grab) {
        _grab = grab
        // Canvas takes the address as text; as a url it answers nothing.
        _grabbed = grab.url.toString()
        sample.loadImage(_grabbed)
        read()
    }

    Component {
        id: copies
        Image {
            property Item asker: null
            visible: false
        }
    }

    function read() {
        if (!_grab || !sample.available || !sample.isImageLoaded(_grabbed)) return
        var url = _grabbed
        var pixels = sample.getContext("2d").createImageData(url)
        // Only where the picture is painted: a fitted logo leaves bands in
        // the tray, and they are not its see-through parts.
        var left = Math.max(0, picture.width - picture.paintedWidth) / 2 / picture.width
        var top = Math.max(0, picture.height - picture.paintedHeight) / 2 / picture.height
        var x = Math.floor(left * pixels.width) + 1, y = Math.floor(top * pixels.height) + 1
        var found = CoverLogic.inkOf(pixels.data, pixels.width, [x, y, pixels.width - x, pixels.height - y])
        sample.unloadImage(url)
        _grab = null
        CoverLogic.keepInk(_address, found)
        ink = found
    }

    Canvas {
        id: sample
        width: 1
        height: 1
        visible: false
        contextType: "2d"
        onImageLoaded: reader.read()
        onAvailableChanged: reader.read()
    }
}
