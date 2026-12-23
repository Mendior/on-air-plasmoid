// SPDX-FileCopyrightText: 2026 Egon Greenberg
// SPDX-License-Identifier: LGPL-2.0-or-later
import QtQuick
import "CoverLogic.js" as CoverLogic
import "FaviconLogic.js" as FaviconLogic
import "HostGuard.js" as HostGuard

// Qt scales a drawing served without an extension into a square. Read one
// response and let Qt decode its bytes locally. Only a PNG drawn by Qt
// reaches Image, whose error messages would otherwise include the response.
Canvas {
    id: reader
    required property string address
    property string output: ""
    property bool failed: false
    property bool largeDrawing: false
    // A station's logo: what is read here is kept for the next time it is shown.
    property bool keep: false
    property var request: null
    property string input: ""
    property int pass: 0
    property size exportSize: Qt.size(0, 0)
    readonly property int byteLimit: 2097152  // the station logo cache's limit
    readonly property int largestCover: 33554432
    // XMLHttpRequest's abort() ends only our side, so an icon address that was
    // really a station's stream was read for as long as the server played it.
    HeaderAsk { id: asker }
    width: 1
    height: 1
    visible: false
    contextType: "2d"
    onAddressChanged: if (available) start()
    onAvailableChanged: if (available) start()
    Component.onDestruction: cancel()
    Timer {
        interval: 12000
        running: reader.request !== null
        onTriggered: {
            reader.cancel();
            reader.failed = true;
        }
    }

    function cancel() {
        var old = request;
        request = null;
        if (old) old.abort();
        if (input) unloadImage(input);
        input = "";
    }

    function start() {
        cancel();
        output = CoverLogic.keptReading(address);
        largeDrawing = false;
        failed = false;
        if (!address || output) return;
        var xhr = asker.bounded(byteLimit, true, 12000);
        request = xhr;
        xhr.open("GET", address);
        xhr.setRequestHeader("User-Agent", "OnAir/2026.46");
        xhr.responseType = "arraybuffer";
        xhr.onreadystatechange = function() {
            if (request !== xhr || xhr.readyState < xhr.LOADING) return;
            if (xhr.status >= 300 && xhr.status < 400 && xhr.readyState !== xhr.DONE) return;
            var body = xhr.response;
            if (!HostGuard.answerPublicOrAsked(address, xhr)) {
                request = null;
                failed = true;
                Qt.callLater(function() { xhr.abort(); });
                return;
            }
            var declared = Number(xhr.getResponseHeader("Content-Length"));
            if (declared > byteLimit || (body && body.byteLength > byteLimit)) {
                // Keep large covers on the original Image path. That one reads
                // to the end, so only an answer that says where its end is,
                // and is no stream, goes there. Abort after Qt returns from
                // its readyRead callback.
                var type = xhr.getResponseHeader("Content-Type") || "";
                var knownSvg = /^image\/svg\+xml(?:\s*;|$)/i.test(type);
                var prefix = new Uint8Array(body || new ArrayBuffer(0));
                largeDrawing = isDrawing(prefix) || (knownSvg && !FaviconLogic.imageSize(prefix));
                request = null;
                if (declared > 0 && declared <= largestCover && !/^(audio|video)\//i.test(type))
                    output = String(xhr.responseURL || address);
                else
                    failed = true;
                Qt.callLater(function() { xhr.abort(); });
            } else if (xhr.readyState === xhr.DONE) {
                request = null;
                if (xhr.status < 200 || xhr.status >= 300 || !body || !body.byteLength) {
                    failed = true;
                    return;
                }
                var bytes = new Uint8Array(body);
                var drawing = isDrawing(bytes);
                input = "data:application/octet-stream;base64," + Qt.btoa(body);
                read(drawing ? 1 : 3, drawing ? Qt.size(16, 0) : Qt.size(600, 600));
            }
        };
        xhr.send();
    }

    function isDrawing(bytes) {
        var head = bytes[0] === 239 && bytes[1] === 187 && bytes[2] === 191 ? bytes.subarray(3) : bytes;
        return FaviconLogic._svgRoot(head) || (bytes[0] === 31 && bytes[1] === 139);
    }

    function read(next, size) {
        pass = next;
        loadImage(input, size);
        // An image already in Qt's cache has no pending imageLoaded signal.
        if (!isImageLoading(input)) Qt.callLater(finish);
    }

    onImageLoaded: finish()
    function finish() {
        if (!input || isImageLoading(input)) return;
        var ok = isImageLoaded(input);
        var ctx = getContext("2d");
        var pixels = ok ? ctx.createImageData(input) : null;
        if (pass === 1 && (!ok || pixels.height < 16)) {
            unloadImage(input);
            read(2, Qt.size(0, 16));
        } else if (pass < 3) {
            var box = CoverLogic.box(ok ? pixels.width : 0, ok ? pixels.height : 0, 600);
            unloadImage(input);
            read(3, box.width ? Qt.size(box.width, box.height) : Qt.size(600, 600));
        } else {
            if (!ok) {
                unloadImage(input);
                input = "";
                failed = true;
                return;
            }
            // Canvas exports the window in physical pixels. Keep the exact
            // fractional window so a 32px logo stays 32px at 175% as well.
            var ratio = Screen.devicePixelRatio || 1;
            exportSize = Qt.size(pixels.width / ratio, pixels.height / ratio);
            width = Math.ceil(exportSize.width);
            height = Math.ceil(exportSize.height);
            canvasSize = Qt.size(width, height);
            canvasWindow = Qt.rect(0, 0, width, height);
            pass = 4;
            requestPaint();
        }
    }
    onPaint: {
        if (pass !== 4 || !input) return;
        var ctx = getContext("2d");
        ctx.clearRect(0, 0, width, height);
        var ratio = Screen.devicePixelRatio || 1;
        ctx.save();
        ctx.scale(1 / ratio, 1 / ratio);
        ctx.drawImage(input, 0, 0);
        ctx.restore();
        canvasWindow = Qt.rect(0, 0, exportSize.width, exportSize.height);
        var png = toDataURL("image/png");
        if (png.indexOf("data:image/png;base64,") === 0) {
            output = png;
            if (keep) CoverLogic.keepReading(address, png);
        }
        unloadImage(input);
        input = "";
        failed = !output;
    }
}
