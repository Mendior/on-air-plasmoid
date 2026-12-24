/*
 *  SPDX-FileCopyrightText: 2026 Egon Greenberg
 *
 *  SPDX-License-Identifier: LGPL-2.0-or-later
 */
import QtQuick

import "FaviconLogic.js" as FaviconLogic
import "HostGuard.js" as HostGuard

// The network half of looking for a station's logo on its homepage, one copy
// for both roads that do it: the settings page's Fetch missing logos and the
// popup's backfill, which runs with no click at all. Every request here has
// passed the private-host gate before it is sent, has its answer thrown away
// when its redirects ended on a private host, and is given up at a size or by
// a timer. An address is looked at first (headers), so a stream is never
// read, and the reads go through headers.bounded(), which closes the
// connection at the limit: a page or picture that never ends looks like any
// other by its headers. What to ask and what to keep is FaviconLogic's.
QtObject {
    id: hunt

    // Has _armXhrTimeout(xhr, ms) and _clearXhrTimeout(timer): main.qml's
    // root and the settings page both do. QML's own xhr.timeout does nothing.
    required property var app
    // Tests hand in a stand-in request here; null sends real ones.
    property var makeRequest: null
    // A HeaderAsk for the first look and the bounded reads; null reads every
    // address straight away.
    property var headers: null

    // Read-only, so neither road can loosen them. Icons live in <head>, and
    // the head of a page is in its first 96 KiB.
    readonly property int pageCap: 524288
    readonly property int pageKept: 98304
    readonly property int imageCap: 524288
    readonly property int channelPngCap: 1048576
    readonly property int pageTimeoutMs: 12000
    readonly property int probeTimeoutMs: 6000
    readonly property string pageAgent: "Mozilla/5.0 (compatible; OnAir/2026.47)"

    // keepHead: over the limit, hand over the part that fitted.
    function _request(limit, keepHead, ms) {
        if (hunt.makeRequest) return hunt.makeRequest();
        return hunt.headers ? hunt.headers.bounded(limit, keepHead, ms) : new XMLHttpRequest();
    }

    // Every answer is handed over a turn later, outside its request's own
    // handler, and the settings page can be closed within that turn.
    function _later(run) {
        Qt.callLater(function() { if (hunt) run(); });
    }

    // What a homepage names as its logo: onDone([{url, kind}], from, silent),
    // its icon links and og:image, and the address the answer came from after
    // Qt's own redirects. [] and "" when the address is not public, nobody
    // answered, the answer came from a private host or was no page. silent is
    // true when nobody answered at all: refused, no such name or no word in
    // time.
    // Both roads call in from inside a directory request's own handler, and
    // the page is asked only once that handler has returned. strict: an
    // answer counts only where Qt names a public host as its end
    // (HostGuard.answerKnownPublic), for the road nobody clicked.
    function readPage(homepage, onDone, strict) {
        _later(function() { hunt._lookAtPage(homepage, onDone, strict === true); });
    }

    // A directory's homepage is sometimes the stream itself.
    function _lookAtPage(homepage, onDone, strict) {
        var page = FaviconLogic.webUrlOrEmpty(homepage);
        var read = function() { hunt._readPageNow(homepage, onDone, strict); };
        if (!hunt.headers || page === "") {
            read();
            return;
        }
        hunt.headers.look(page, hunt.pageAgent, hunt.pageTimeoutMs, function(worth, silent) {
            if (worth) read(); else onDone([], "", silent === true);
        });
    }

    function _fromPublicHost(xhr, strict) {
        return strict ? HostGuard.answerKnownPublic(xhr) : HostGuard.answerFromPublicHost(xhr);
    }

    function _readPageNow(homepage, onDone, strict) {
        var page = FaviconLogic.webUrlOrEmpty(homepage);
        var xhr = null, guard = null, settled = false;
        var finish = function(body, from, silent) {
            var images = [];
            if (from !== "" && body.indexOf("<") !== -1)
                images = FaviconLogic.extractIconLinks(body.substring(0, hunt.pageKept), from);
            hunt._later(function() { onDone(images, from, silent === true); });
        };
        if (page === "") {
            finish("", "");
            return;
        }
        try {
            xhr = _request(hunt.pageCap, true, hunt.pageTimeoutMs);
            xhr.open("GET", page);
            xhr.setRequestHeader("User-Agent", hunt.pageAgent);
            xhr.setRequestHeader("Accept", "text/html,application/xhtml+xml,*/*");
        } catch (e) {
            finish("", "");
            return;
        }
        xhr.onreadystatechange = function() {
            var text = "", from = "";
            if (settled || (xhr.readyState !== xhr.LOADING && xhr.readyState !== xhr.DONE)) return;
            try { text = xhr.responseText || ""; } catch (e) { text = ""; }
            if (xhr.readyState === xhr.LOADING && text.length <= hunt.pageCap) return;
            settled = true;
            app._clearXhrTimeout(guard);
            // Many station sites answer an unknown path with a 404 that is
            // the whole page, icons included, so the status is not asked.
            // Where the answer came from is: a redirect Qt followed into the
            // LAN would turn an internal page's links into candidates. The
            // verdict is taken before the abort below, which empties the
            // reply; responseURL already names the last hop while LOADING
            // (measured on Qt 6.12).
            if (hunt._fromPublicHost(xhr, strict))
                from = String(xhr.responseURL || "") || page;
            // A body streaming past the cap is given up. Never abort from
            // inside this handler: that has crashed plasmashell.
            if (xhr.readyState === xhr.LOADING)
                Qt.callLater(function() { try { xhr.abort(); } catch (e) {} });
            finish(text, from, xhr.readyState === xhr.DONE && xhr.status === 0);
        };
        guard = app._armXhrTimeout(xhr, hunt.pageTimeoutMs);
        try {
            xhr.send();
        } catch (e) {
            settled = true;
            app._clearXhrTimeout(guard);
            finish("", "");
        }
    }

    // Asks the candidates in FaviconLogic.probeOrder's order until
    // FaviconLogic.huntSettled says it has asked enough, and hands the best
    // real picture to onDone({url, size}), or null. A candidate on a
    // private host is skipped unasked, on both roads; strict as readPage's.
    // accepts(size), when given, says which pictures count at all.
    function probe(candidates, onDone, strict, accepts) {
        var order = FaviconLogic.probeOrder(candidates);
        var found = [], asked = 0, next = 0;
        var step = function() {
            var target = "";
            while (target === "" && next < order.length && !FaviconLogic.huntSettled(found, asked))
                target = FaviconLogic.webUrlOrEmpty(order[next++]);
            if (target === "") {
                hunt._later(function() { onDone(FaviconLogic.bestLogo(found)); });
                return;
            }
            asked++;
            var channelPng = FaviconLogic.skyStationImage(target) && /\.png$/i.test(target)
                && candidates.some(c => c?.kind === "station" && c.url === target);
            var got = function(size, isImage) {
                if (isImage && (!accepts || accepts(size))) found.push({ url: target, size: size });
                step();
            };
            var take = function(worth) {
                if (worth) _fetchImage(target, got, strict === true, channelPng);
                else got(null, false);
            };
            if (hunt.headers) hunt.headers.look(target, "OnAir/2026.47", hunt.probeTimeoutMs, take);
            else take(true);
        };
        // The settings page calls this from inside a directory request's
        // handler; the first picture is asked after it has returned.
        _later(step);
    }

    // The popup's whole hunt: what the page names and the well-known paths
    // on its origin, and no private host at all. onDone(url), "" for none.
    // Nobody clicked, so every answer has to name its public end, and a
    // tab-sized icon is no logo: blown up in the list it reads as broken,
    // and saved it would stand for good, the next hunt asking only for an
    // empty one. The station keeps its initials instead.
    function huntHomepage(homepage, onDone, stationName, channelOnly) {
        // A station's own address that forwards to a landlord's page is read
        // as that page.
        readPage(homepage, function(images, from, silent) {
            // A server that answered nothing has no icons to hand out either:
            // its well-known paths cost a wait each, 54 s for one dead station.
            if (silent) { onDone(""); return; }
            var candidates = FaviconLogic.homepageCandidates(images, from || homepage, stationName);
            if (channelOnly) candidates = candidates.filter(c => c.kind === "station");
            probe(candidates, function(best) {
                var tiny = best && FaviconLogic.logoRank(best.url, best.size) >= 4;
                onDone(best && !tiny ? best.url : "");
            }, true);
        }, true);
    }

    // For a logo that is there but poor, a tab icon or a strip: onDone(url)
    // with a square icon of FaviconLogic.BETTER_SIDE or more that the
    // homepage names and that opens at that size, "" for none. Icons only, a
    // sharing picture is as often a photograph. Nobody clicked, so strict.
    function squareIcon(homepage, onDone, stationName) {
        readPage(homepage, function(images, from, silent) {
            if (silent) { onDone(""); return; }
            var candidates = FaviconLogic.homepageCandidates(images, from || homepage, stationName)
                .filter(c => c.kind !== "share" && !FaviconLogic.tinyLogoUrl(c.url));
            probe(candidates, function(best) { onDone(best ? best.url : ""); }, true, FaviconLogic.fillsSquare);
        }, true);
    }

    // A saved logo failed in the row. If the directory has no replacement,
    // use the same verified homepage pictures as an empty row.
    function replacement(failed, directory, homepage, metered, onDone, stationName) {
        var fresh = FaviconLogic.webUrlOrEmpty(directory);
        var fallback = fresh !== failed ? fresh : "";
        var page = FaviconLogic.webUrlOrEmpty(homepage);
        var sharedIcon = FaviconLogic.skyNetworkIcon(fresh) && FaviconLogic.skyChannelPage(page, stationName);
        if (metered || page === "" || (fallback !== "" && !sharedIcon)) { onDone(fallback); return; }
        huntHomepage(page, function(url) { onDone(url && url !== failed ? url : fallback); }, stationName, sharedIcon);
    }

    // One candidate: onDone(size, isImage), always from outside the
    // request's own handler, so the next request starts clean.
    function _fetchImage(url, onDone, strict, channelPng) {
        var xhr = null, guard = null, settled = false;
        var finish = function(size, isImage) {
            hunt._later(function() { onDone(size, isImage); });
        };
        try {
            xhr = _request(channelPng ? hunt.channelPngCap : hunt.imageCap, false, hunt.probeTimeoutMs);
            xhr.open("GET", url);
            xhr.responseType = "arraybuffer";
            xhr.setRequestHeader("User-Agent", "OnAir/2026.47");
        } catch (e) {
            finish(null, false);
            return;
        }
        xhr.onreadystatechange = function() {
            var bytes = null, got = 0;
            if (settled) return;
            // The official 1024px Sky channel PNGs are about 750 kB.
            // A redirect or an ordinary page image keeps the usual limit.
            var limit = channelPng && String(xhr.responseURL || "") === url ? hunt.channelPngCap : hunt.imageCap;
            if (xhr.readyState === xhr.LOADING) {
                try { got = xhr.response ? xhr.response.byteLength : 0; } catch (e) { got = 0; }
                if (!(got > limit)) return;
                settled = true;
                app._clearXhrTimeout(guard);
                Qt.callLater(function() { try { xhr.abort(); } catch (e) {} });
                finish(null, false);
                return;
            }
            if (xhr.readyState !== xhr.DONE) return;
            settled = true;
            app._clearXhrTimeout(guard);
            // The address was judged before the request, but Qt follows
            // redirects inside the network layer: a station page answering
            // "302 to http://192.168.1.1/x.png" would hand an internal
            // host's bytes to the picture check and the result would be
            // saved as this station's logo.
            if (xhr.status >= 200 && xhr.status < 400 && xhr.response
                && hunt._fromPublicHost(xhr, strict)) {
                try { bytes = new Uint8Array(xhr.response); } catch (e) { bytes = null; }
            }
            // Whether the bytes are a picture, and one a hunt nobody clicked
            // may keep, is FaviconLogic.logoVerdict's to say.
            if (bytes && bytes.length > limit) bytes = null;
            var verdict = FaviconLogic.logoVerdict(bytes, strict, bytes && bytes.length > hunt.imageCap);
            finish(verdict.size, verdict.image);
        };
        guard = app._armXhrTimeout(xhr, hunt.probeTimeoutMs);
        try {
            xhr.send();
        } catch (e) {
            settled = true;
            app._clearXhrTimeout(guard);
            finish(null, false);
        }
    }
}
