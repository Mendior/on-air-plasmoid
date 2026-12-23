/*
 *  SPDX-FileCopyrightText: 2026 Egon Greenberg
 *
 *  SPDX-License-Identifier: LGPL-2.0-or-later
 */
import QtQuick
import QtNetwork

import "DoorLogic.js" as DoorLogic
import "FaviconLogic.js" as FaviconLogic
import "HealLogic.js" as HealLogic
import "LogoQueue.js" as LogoQueue
import "SearchLogic.js" as SearchLogic

// A station whose favicon field is EMPTY (the shipped defaults, a ⭐
// add from a catalog row without one, a hand-added entry) used to stay
// logo-less forever unless the user found the settings button. Ask the
// directory once per station per session (byuuid, or a name search whose
// donor FaviconLogic.donorRows picks); a record with no logo but a
// homepage sends LogoHunt to that page. A find is written to the list a
// second later, with whatever else arrived in that second: measured with
// twenty rows, a write at the end of the queue put one logo on the screen
// in 265 s although the first was found at 7.6 s. The cache is filled once
// the lookups are through. A logo on disk that is tiny or a strip is looked
// up once more, for a square icon on the station's homepage: 32x32 logos and
// a 125x36 strip stood beside homepages that offer 180x180.
Item {
    id: backfill

    // main.qml's root. Used: _rbFetch(), _faviconStore(), syncFavicons().
    required property var app
    // Plasmoid's configuration in production; a plain object in tests.
    required property var cfg
    // The LogoHunt that reads homepages.
    required property var hunt
    required property bool connected
    property bool metered: NetworkInformation.isMetered
    // The logo cache: address -> local file, and the addresses whose copy
    // does not decode.
    property var cached: ({})
    property var broken: ({})
    onCachedChanged: _measureRows()

    // True while our own write is on its way to the saved list.
    property bool storing: false

    property var _tried: ({})    // stations looked up this session
    property var _asked: ({})    // stations asked about a better logo
    property var _records: ({})  // what the directory said of a station
    property var _sizes: ({})    // logo address -> its size
    property var _unmeasured: []
    property var _measuring: null
    property var _known: null    // station keys at the last look at the list
    property bool _holding: true    // the list waits for its settle beat
    property var _waiting: []
    property int _running: 0
    property var _finds: ({})    // found, not yet written
    property bool _uncached: false

    Timer {
        id: settleTimer
        objectName: "logoSettle"
        // A beat after startup/config churn so the popup, the favicon sync
        // and a possible settings session get the bus first. A station the
        // listener adds does not wait for it.
        interval: 12000
        repeat: false
        onTriggered: backfill._scan()
    }

    // Reads a cached logo's own size: no request, one picture at a time.
    Image {
        id: ruler
        objectName: "logoRuler"
        visible: false
        asynchronous: true
        cache: false
        onStatusChanged: if (status === Image.Ready || status === Image.Error) Qt.callLater(backfill._measured)
    }

    Timer {
        id: gatherTimer
        objectName: "logoGather"
        interval: 1000
        repeat: false
        onTriggered: backfill._write()
    }

    // Startup and a returning network: the whole list waits the beat.
    function settle() {
        var rows = LogoQueue.parse(cfg.servers);
        if (rows) _known = LogoQueue.keys(rows);
        _holding = true;
        settleTimer.restart();
    }

    // The saved list changed. A station new to it is the listener's and is
    // looked up now; anything else gets the usual look a beat later.
    function listChanged() {
        var rows = LogoQueue.parse(cfg.servers);
        if (!rows) return;
        var fresh = LogoQueue.added(rows, _known);
        _known = LogoQueue.keys(rows);
        LogoQueue.enqueue(_waiting, LogoQueue.blankJobs(fresh, _tried, true));
        Qt.callLater(backfill._pump);
        settleTimer.restart();
    }

    function _scan() {
        _holding = false;
        var rows = LogoQueue.parse(cfg.servers);
        if (!connected || !rows) return;
        _known = LogoQueue.keys(rows);
        LogoQueue.enqueue(_waiting, LogoQueue.blankJobs(rows, _tried));
        _pump();
        _measureRows();
    }

    function _pump() {
        while (connected) {
            var job = LogoQueue.take(_waiting, _running, _holding);
            if (!job) return;
            _running++;
            _start(job);
        }
    }

    function _start(job) {
        var done = function(fav) { backfill._finished(job, fav); };
        _catalogue(job, function(logos, fav, home) {
            // Empty and broken rows use the same station identity and metering policy.
            if (!job.upgrade)
                hunt.replacement("", fav, home, backfill.metered, done, job.name);
            // Only a logo the directory lists itself is replaced: a row does
            // not say whether the listener typed its address in.
            else if (home === "" || backfill.metered
                     || logos.indexOf(FaviconLogic.webUrlOrEmpty(job.before)) < 0)
                done("");
            else
                hunt.squareIcon(home, done, job.name);
        });
    }

    // What the directory says of a station: onAnswer(logos, fav, home), the
    // logos its records list, the one to save and the homepage. Asked once;
    // a second look at the station reuses the answer.
    function _catalogue(job, onAnswer) {
        var said = _records[job.key];
        if (said) { onAnswer(said.logos, said.fav, said.home); return; }
        var tell = function(records, fav, home) {
            var logos = records.map(function(r) { return FaviconLogic.webUrlOrEmpty(r.favicon); });
            backfill._records[job.key] = { logos: logos, fav: fav, home: home };
            onAnswer(logos, fav, home);
        };
        if (job.uuid !== "") {
            // Identity road: the catalog's own record for THIS station.
            // encodeURIComponent: a hand-edited config uuid must stay a
            // path SEGMENT, never reshape the path.
            app._rbFetch("/json/stations/byuuid/" + encodeURIComponent(job.uuid), 5000, function(xhr) {
                var row = null, fav = "", home = "";
                try {
                    row = DoorLogic.logoRecord(JSON.parse(xhr.responseText), job.uuid);
                    if (row) {
                        fav = FaviconLogic.webUrlOrEmpty(row.favicon);
                        home = FaviconLogic.webUrlOrEmpty(row.homepage);
                    }
                } catch (e) {}
                tell(row ? [row] : [], fav, home);
            });
            return;
        }
        var norm = HealLogic.normName(job.name);
        if (norm === "") { tell([], "", ""); return; }
        app._rbFetch("/json/stations/search?name=" + SearchLogic.uriPart(job.name)
                     + "&limit=30&order=votes&reverse=true", 5000, function(xhr) {
            var records = [], fav = "", home = "";
            try {
                var rows = JSON.parse(xhr.responseText) || [];
                records = FaviconLogic.donorRows(rows, norm, HealLogic.normName, job.host, 30);
                fav = FaviconLogic.pickFavicon(rows, norm, HealLogic.normName, job.host, 30);
                home = FaviconLogic.pickHomepage(rows, norm, HealLogic.normName, job.host, 30);
            } catch (e) {}
            tell(records, fav, home);
        });
    }

    function _measureRows() {
        if (_holding || metered) return;
        var rows = LogoQueue.parse(cfg.servers);
        if (!rows) return;
        _unmeasured = LogoQueue.upgradeRows(rows, _asked, cached, broken);
        _measureNext();
    }

    function _measureNext() {
        while (!_measuring && _unmeasured.length > 0) {
            var job = _unmeasured.shift();
            if (_sizes[job.logo] !== undefined) {
                _judge(job);
                continue;
            }
            _measuring = job;
            ruler.source = job.file;
        }
    }

    function _measured() {
        var job = _measuring;
        if (!job) return;
        _sizes[job.logo] = ruler.status === Image.Ready
            ? { width: ruler.sourceSize.width, height: ruler.sourceSize.height } : null;
        _measuring = null;
        ruler.source = "";
        _judge(job);
        _measureNext();
    }

    // Asked once a session, whatever comes of it.
    function _judge(job) {
        if (_asked[job.key] || !FaviconLogic.isThin(_sizes[job.logo])) return;
        _asked[job.key] = true;
        LogoQueue.enqueue(_waiting, [job]);
        Qt.callLater(backfill._pump);
    }

    function _finished(job, fav) {
        _running--;
        if (fav !== "") {
            _finds[job.key] = {before: job.before, url: fav};
            // Not restarted by the next find: the first waits a second, no more.
            if (!gatherTimer.running) gatherTimer.start();
        }
        // The next row starts once this one's callbacks have returned.
        Qt.callLater(backfill._pump);
        _syncWhenDone();
    }

    function _write() {
        var finds = _finds;
        _finds = {};
        storing = true;
        try { app._faviconStore(finds); } finally { storing = false; }
        _uncached = true;
        _syncWhenDone();
    }

    // A sync asks for every logo not yet on disk, so one after each write
    // would start the same downloads over and over.
    function _syncWhenDone() {
        if (!_uncached || _running > 0 || _waiting.length > 0 || gatherTimer.running) return;
        _uncached = false;
        app.syncFavicons();
    }
}
