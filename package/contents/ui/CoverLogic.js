/*
 *  SPDX-FileCopyrightText: 2026 Egon Greenberg
 *
 *  SPDX-License-Identifier: LGPL-2.0-or-later
 */
// How large the cover is drawn, on the Playing page and in the larger view.
// Sizes in, a factor out: the page and CoverTouch.qml place the pictures.
// A picture's own size is what its Image read, in pixels.
.pragma library
.import "ColorLogic.js" as ColorLogic
.import "TimeshiftLogic.js" as TimeshiftLogic
.import "TrackLogic.js" as TrackLogic

// These mounts publish a numeric album sleeve in StreamUrl. Other stations
// often put a homepage or their own logo in that field.
function stationSleeve(stream, url) {
    if (!TimeshiftLogic.radioParadiseTitleUrl(stream)) return "";
    var cover = /^https?:\/\/img\.radioparadise\.com(\/covers\/l\/[0-9]+\.jpg)$/i.exec(url);
    return cover ? "https://img.radioparadise.com" + cover[1] : "";
}

// The player changed title during the poll. Only the new title may supply its
// sleeve. The page shows titles with runs of blanks folded, the reader's
// record has them as sent.
function staleSleeveReply(stream, asked, shown, record) {
    return !!TimeshiftLogic.radioParadiseTitleUrl(stream) && asked !== shown
        && TrackLogic.tidyTitle(record.split("\t")[0]) !== TrackLogic.tidyTitle(shown);
}

// How far past its own pixels the larger view enlarges a picture. Station
// logos of 32 and 64 pixels were looked at on 2026-11-12 at one to nine
// times their size: at twice they are soft and whole, at three times the
// edges smear, from four on a logo is fog. The larger view used to fill its
// room whatever the picture, which put a 32-pixel logo at 600.
// The pixels are the screen's. A size here is in the page's units, and on a
// scaled screen one such unit is more than one pixel: at 175% a cover of 300
// shown 600 wide covered 1050 pixels, three and a half times its own
// (measured on the panel the same day). ratio is how many of the screen's
// pixels one unit is; an Image tells a picture's size in the picture's own
// pixels whatever the screen (Qt 6.12, scale factors 1, 1.75 and 2).
var STRETCH = 2;

// How much larger than the cover on the page the larger view has to be to
// be offered: a quarter, by its side. Less than that is a click for a
// picture that looks the same.
var GAIN = 1.25;

// A size as a number above zero, 0 for anything else.
function _side(v) {
    return typeof v === "number" && isFinite(v) && v > 0 ? v : 0;
}

// The factor at which a picture of natW by natH covers a frame of w by h in
// its own shape: its smaller side fills the frame and the other hangs over,
// for the frame to cut. 0 while any of the four is no size, which is how it
// stands before the picture is read.
// Contract: coverScale(300, 300, 324, 324) = 1.08; coverScale(400, 200, 200,
//   200) = 1; coverScale(0, 0, 324, 324) = 0.
function coverScale(natW, natH, w, h) {
    natW = _side(natW); natH = _side(natH); w = _side(w); h = _side(h);
    if (!natW || !natH || !w || !h) return 0;
    return Math.max(w / natW, h / natH);
}

// The factor for the larger view, and for a station's logo on the page: the
// whole picture in its own shape, as large as a room of roomW by roomH lets
// it be and at most STRETCH times its own pixels, counted in the screen's. 0
// while any of the four is no size; a ratio that is none is a screen that is
// not scaled.
// Contract: largerScale(32, 32, 600, 600) = 2; largerScale(500, 500, 600,
//   600) = 1.2; largerScale(600, 300, 400, 400) = 2/3; largerScale(300, 300,
//   2000, 2000, 1.75) = 2/1.75, which draws it 343 wide.
function largerScale(natW, natH, roomW, roomH, ratio) {
    natW = _side(natW); natH = _side(natH); roomW = _side(roomW); roomH = _side(roomH);
    if (!natW || !natH || !roomW || !roomH) return 0;
    return Math.min(roomW / natW, roomH / natH, STRETCH / (_side(ratio) || 1));
}

// Whether the larger view has anything to add: it draws the picture at
// least GAIN times as large as the page already does in its frame of w by
// h. A view that would show the same picture hardly larger is not offered.
// Contract: largerAdds(32, 32, 126, 126, 600, 600) = false; largerAdds(300,
//   300, 324, 324, 440, 620) = true; largerAdds(300, 300, 310, 310, 600, 600,
//   1.75) = false; any size that is none = false.
function largerAdds(natW, natH, w, h, roomW, roomH, ratio) {
    var page = coverScale(natW, natH, w, h), view = largerScale(natW, natH, roomW, roomH, ratio);
    return page > 0 && view >= page * GAIN;
}

// Whether a logo shown whole (largerScale) leaves part of its frame empty,
// and so wants a ground behind it. A square logo of at least half the frame's
// screen pixels fills the frame, as a cover does.
// Contract: framed(32, 32, 300, 300) = true; framed(200, 200, 300, 300) =
//   false, and true at a ratio of 2; framed(600, 100, 300, 300) = true; any
//   size that is none = false.
function framed(natW, natH, w, h, ratio) {
    var k = largerScale(natW, natH, w, h, ratio);
    return k > 0 && (natW * k < w - 0.5 || natH * k < h - 0.5);
}

// A JPEG has no see-through pixels, so there is nothing to read off it, and
// podcast art is nearly all JPEG.
function mayBeSeeThrough(address) {
    var a = String(address || "");
    return a !== "" && !/^data:image\/jpe?g|\.jpe?g(?:[?#]|$)/i.test(a);
}

// What a logo's ink is, read off a small copy of the picture: its RGBA bytes
// row by row, `width` pixels to the row, and rect = [left, top, right,
// bottom] the part of the copy the picture is painted in. Colours are counted
// in steps of eight, as entries of [r, g, b, a, pixels]; the commonest
// INK_COLOURS of them say enough, and a list keeps hundreds of these. Pixels
// more see-through than half are not ink.
// Contract: opaque = 98 in 100 of the pixels are solid, and then no colours
//   are kept; total = ink pixels; neutral = the share of them that is grey,
//   black or white.
var INK_COLOURS = 64;
function inkOf(data, width, rect) {
    var seen = {}, inks = [], all = 0, solid = 0, total = 0, grey = 0;
    for (var y = rect[1]; y < rect[3]; y++) {
        for (var x = rect[0]; x < rect[2]; x++) {
            var at = (y * width + x) * 4, r = data[at], g = data[at + 1], b = data[at + 2], a = data[at + 3];
            all++;
            if (a >= 250) solid++;
            if (a < 128) continue;
            var key = (r >> 3) << 15 | (g >> 3) << 10 | (b >> 3) << 5 | a >> 3;
            if (!seen[key]) inks.push(seen[key] = [r, g, b, a, 0]);
            seen[key][4]++;
            total++;
            if (Math.max(r, g, b) - Math.min(r, g, b) <= 51) grey++;
        }
    }
    var opaque = all > 0 && solid >= all * 0.98;
    inks.sort(function (a, b) { return b[4] - a[4]; });
    return { "opaque": opaque, "total": total, "neutral": total ? grey / total : 0,
             "inks": opaque ? [] : inks.slice(0, INK_COLOURS) };
}

// The share of the ink that stands at 3:1 or better against `under`, a
// see-through pixel laid over it first. 0 with no ink or no colour.
function readShare(ink, under) {
    var u = ColorLogic.channels(under);
    if (!u || !ink || !ink.total) return 0;
    var read = 0, counted = 0;
    for (var i = 0; i < ink.inks.length; i++) {
        var p = ink.inks[i], a = p[3] / 255;
        counted += p[4];
        var shown = { "r": u.r + (p[0] / 255 - u.r) * a, "g": u.g + (p[1] / 255 - u.g) * a,
                      "b": u.b + (p[2] / 255 - u.b) * a };
        if (ColorLogic.contrast(shown, u) >= 3) read += p[4];
    }
    return counted ? read / counted : 0;
}

// What a logo needs behind it: "" while three quarters of its ink already
// reads on `surface`, where it brings its own ground (opaque), and, with
// neutralOnly, where it has colours of its own. Otherwise the first of
// `plates` on which three quarters reads, else the one that shows most, and
// never one that shows less than the surface does.
// Contract: a white logo on "#eff0f1" with plates ["#9a9b9d", "#1f1f1f"] =
//   "#1f1f1f"; a black one = "".
function plateFor(ink, surface, plates, neutralOnly) {
    if (!ink || ink.opaque || !ink.total || (neutralOnly && ink.neutral < 0.75)) return "";
    var best = readShare(ink, surface), pick = "";
    if (best >= 0.75) return "";
    for (var i = 0; i < plates.length; i++) {
        var share = readShare(ink, plates[i]);
        if (share >= 0.75) return plates[i];
        if (share > best) {
            best = share;
            pick = plates[i];
        }
    }
    return pick;
}

// What has been read off each logo, so a row that scrolls back into view is
// not read again. A data: address is the picture itself and is not kept, and
// neither is a copy that came back with no ink in it: it is read again.
// This table and the next are Maps: they live as long as the shell, old
// addresses leave them and come back, and on a plain object that crashes Qt
// before 6.11.2 (QTBUG-147153).
var INK_LIMIT = 300;
var _inks = new Map();
var _inkOrder = [];

function keptInk(address) {
    return _inks.has(address) ? _inks.get(address) : null;
}

function keepInk(address, ink) {
    if (/^data:/i.test(address) || !ink.total) return;
    if (!_inks.has(address)) _inkOrder.push(address);
    _inks.set(address, ink);
    while (_inkOrder.length > INK_LIMIT) _inks.delete(_inkOrder.shift());
}

// A station's logo read from an address with no format in its name, kept as
// the data: address of its picture: a song's cover comes and goes over the
// logo, and every return fetched it from the station again. The last few
// stations are enough.
var READING_LIMIT = 4;
var _readings = new Map();
var _readingOrder = [];

function keptReading(address) {
    return _readings.has(address) ? _readings.get(address) : "";
}

function keepReading(address, picture) {
    if (!_readings.has(address)) _readingOrder.push(address);
    _readings.set(address, picture);
    while (_readingOrder.length > READING_LIMIT) _readings.delete(_readingOrder.shift());
}

// Keep the last 64 failed picture addresses, newest first. A radio left
// on one station can see a different sleeve every few minutes for days.
// Replacing the map lets QML see the failure and choose the next picture.
// The station logos keep their own map with a longer wait and more room
// (FaviconLogic): a list can hold many more dead addresses than a player.
var FAILURE_LIMIT = 64;
var FAILURE_WAIT_MS = 5 * 60 * 1000;

function marked(set, key, nowMs, waitMs, limit) {
    var now = nowMs === undefined ? Date.now() : nowMs;
    var out = {};
    out[key] = now;
    var count = 1;
    for (var k in set) {
        if (count >= (limit || FAILURE_LIMIT)) break;
        if (k !== key && failedRecently(set, k, now, waitMs)) {
            out[k] = set[k];
            count++;
        }
    }
    return out;
}

function failedRecently(set, key, nowMs, waitMs) {
    if (!set) return false;
    var age = nowMs - set[key];
    return age >= 0 && age < (waitMs || FAILURE_WAIT_MS);
}

// The size a drawing of w by h is rendered at: its own shape, as large as
// fits a square of side. A drawing has no pixels of its own, and how it is
// read decides what comes back: by its name Qt fills the whole source size
// with it, square whatever its shape, and without the name Qt reads it at
// the few pixels it declares (measured in Qt 6.12 on a drawing of 200 by 80:
// 600 by 600 as "wide.svg", 200 by 80 as the same file without the
// extension). Asked for this box instead, it comes back in its shape and
// sharp, and never larger than the source size.
// A shape thinner than one pixel at that size gets no box: { 0, 0 }, and it
// is read like any picture, which bounds it too.
// Contract: box(200, 80, 600) = { 600, 240 }; box(80, 200, 600) = { 240,
//   600 }; box(100000, 10, 600) = { 0, 0 }; a size that is none = { 0, 0 }.
function box(w, h, side) {
    w = _side(w); h = _side(h); side = _side(side);
    var k = w && h && side ? side / Math.max(w, h) : 0;
    if (Math.min(w, h) * k < 1) return { "width": 0, "height": 0 };
    return { "width": Math.round(w * k), "height": Math.round(h * k) };
}

// The path of a local file's address, "" for any other address. A local
// file can be asked what it is; nothing else is.
function localPath(address) {
    var m = /^file:\/\/(\/.*)$/.exec(typeof address === "string" ? address : "");
    if (!m) return "";
    try {
        return decodeURIComponent(m[1]);
    } catch (e) {
        // A "%" that escapes nothing: the path is what is written.
        return m[1];
    }
}

// Whether an address on the network says by its name that it is a drawing:
// its path ends in .svg or .svgz. That name is also what makes Qt fill the
// source size with it.
function namedSvg(address) {
    return /^https?:\/\/[^?#]*\.svgz?(?:[?#]|$)/i.test(typeof address === "string" ? address : "");
}

// Named formats go straight to Qt. A server may also return a picture at
// an endpoint with no image suffix (including a path ending in .php).
function unknownRemote(address) {
    return /^https?:\/\/[^/?#@]+(?:[/?#]|$)/i.test(address)
        && !/\.(?:jpe?g|png|gif|webp|bmp|ico|avif|heic|heif|tiff?|svgz?)$/i.test(address.split(/[?#]/)[0]);
}
