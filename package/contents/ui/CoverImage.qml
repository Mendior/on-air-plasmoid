/*
 *  SPDX-FileCopyrightText: 2026 Egon Greenberg
 *
 *  SPDX-License-Identifier: LGPL-2.0-or-later
 */
// The picture on the Playing page: the cover in its frame, and the same
// picture again in the larger view. Both are this component with the same
// address, and so ask for the picture the same way and share one decoded
// copy.
//
// A raster is read as it is, with no fitting mode. Asked to crop or fit, Qt
// enlarges a small picture to the source size while it reads it, and a
// 32-pixel logo then says it has 600; read as it is, it says its own size
// (natural), and the larger view can stop at twice that.
//
// A drawing has no pixels of its own. Read like a raster, an SVG named so
// came back 600 by 600 whatever its shape and was drawn squeezed, and one
// kept without its extension, as the logo cache keeps them, came back at
// the few pixels it declares and was drawn blurred. So a drawing is asked
// for its shape first and then rendered into a box of that shape inside
// the source size (CoverLogic.box). A local file is asked itself, whatever
// it is called (KSvg reads its size without painting anything). One on the
// network is known by its name only, and its shape is read off a copy of
// 16 pixels, which is a second request for that one file. A drawing on the
// network without a format in its name is decoded from one bounded response.
//
// Nothing here is read larger than the source size. The copy of 16 pixels
// is the one place a shape decides the size, and there Qt refuses a side
// over 65535 pixels (measured in Qt 6.12: 65520 by 16 is read, 65600 by 16
// is not): 4 MB at the very most. Cropped to the whole source size, the
// way covers used to be read, a drawing of 109 to 1 was read at 65400 by
// 600, which is 157 MB.

import QtQuick
import org.kde.kirigami as Kirigami
import org.kde.ksvg as KSvg

import "CoverLogic.js" as CoverLogic

Item {
    id: cover

    // The picture covers this item in its own shape and is cut by it. An
    // item given the picture's shape, as the larger view's is, shows it whole.
    property url source
    // A station's logo is not a cover: it is shown whole in its own shape, at
    // most twice its own pixels, with LogoFrame around it.
    property bool logo: false
    property color accent: Kirigami.Theme.highlightColor
    // How many of the screen's pixels one unit here is. The tests give their own.
    property real ratio: Screen.devicePixelRatio
    // For a picture drawn far below the pixels it was read at.
    property bool mipmap: false
    // The logo leaves part of this item empty.
    readonly property bool framed: logo && img.status === Image.Ready
        && CoverLogic.framed(img.implicitWidth, img.implicitHeight, width, height, ratio)
    // A station's own picture is read once and kept.
    property bool keeps: logo
    property bool prepared: false
    property bool preparedDrawing: false
    readonly property CoverBytes _reader: unknown.item as CoverBytes
    readonly property bool largeDrawing: preparedDrawing || (_reader !== null && _reader.largeDrawing)
    readonly property bool _networkDrawing: largeDrawing || CoverLogic.namedSvg(_address)
    readonly property url displaySource: !unknown.active ? source : (_reader ? _reader.output : "")
    readonly property int status: _reader && _reader.failed ? Image.Error
        : unknown.active && !displaySource.toString() ? Image.Loading : img.status
    // The picture's size in pixels as it was read: a raster's own, at most
    // the source size; a drawing's box.
    readonly property size natural: Qt.size(img.implicitWidth, img.implicitHeight)
    // The tests' way to what is drawn.
    readonly property alias _image: img
    readonly property alias _frame: frame

    readonly property string _address: source.toString()
    // The shape of a drawing, 0 by 0 for a raster or while it is not known.
    readonly property size _measured: {
        if (file.imagePath !== "" && file.isValid()) return file.size;
        return sketch.status === Image.Ready ? Qt.size(sketch.implicitWidth, sketch.implicitHeight) : Qt.size(0, 0);
    }
    property size _shape: Qt.size(0, 0)
    readonly property var _box: CoverLogic.box(_shape.width, _shape.height, 600)
    readonly property url _next: _networkDrawing && (sketch.status === Image.Null || sketch.status === Image.Loading)
        ? "" : displaySource
    // An address can turn out to be a stream, which Qt reads for as long as the
    // server plays it. Clearing the source is what closes the connection, so
    // after a minute the owner is told to let the address rest (LogoImage).
    property int patienceMs: 60000
    signal gaveUp()
    onSourceChanged: img.source = ""
    on_AddressChanged: if (patience.running) patience.restart()
    on_NextChanged: Qt.callLater(loadPicture)
    on_MeasuredChanged: Qt.callLater(loadPicture)

    function loadPicture() {
        if (img.source.toString() === _next.toString() && _shape === _measured) return;
        // Changing sourceSize can fetch the current URL again. Release it
        // before changing the box, then load the next picture at that size.
        img.source = "";
        _shape = _measured;
        img.source = _next;
    }
    clip: true

    Timer {
        id: patience
        interval: cover.patienceMs
        running: cover.status === Image.Loading
        onTriggered: cover.gaveUp()
    }
    Loader {
        id: unknown
        active: !cover.prepared && CoverLogic.unknownRemote(cover._address)
        sourceComponent: CoverBytes { address: cover._address; keep: cover.keeps }
    }

    KSvg.Svg {
        id: file
        imagePath: CoverLogic.localPath(cover._address)
    }
    Image {
        id: sketch
        visible: false
        source: cover._networkDrawing ? cover.displaySource : ""
        fillMode: Image.PreserveAspectCrop
        sourceSize: Qt.size(16, 16)
        asynchronous: true
    }
    Loader {
        id: frame
        anchors.fill: parent
        active: cover.logo && img.status === Image.Ready
        sourceComponent: LogoFrame { picture: img; accent: cover.accent; ground: cover.framed }
    }
    Image {
        id: img
        readonly property real k: cover.logo
            ? CoverLogic.largerScale(implicitWidth, implicitHeight, cover.width, cover.height, cover.ratio)
            : CoverLogic.coverScale(implicitWidth, implicitHeight, cover.width, cover.height)
        mipmap: cover.mipmap
        anchors.centerIn: parent
        width: implicitWidth * k
        height: implicitHeight * k
        // With a box of the drawing's own shape, cropping to it scales the
        // drawing to the box and cuts nothing.
        fillMode: cover._box.width > 0 ? Image.PreserveAspectCrop : Image.Stretch
        sourceSize: cover._box.width > 0 ? Qt.size(cover._box.width, cover._box.height) : Qt.size(600, 600)
        asynchronous: true
    }
}
