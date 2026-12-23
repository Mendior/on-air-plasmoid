/*
 *  SPDX-FileCopyrightText: 2026 Egon Greenberg
 *
 *  SPDX-License-Identifier: LGPL-2.0-or-later
 */
// Which saved rows the popup looks a logo up for, and in what order.
// Pure list logic, no network, under qmltestrunner.
.pragma library
.import "DoorLogic.js" as DoorLogic
.import "FaviconLogic.js" as FaviconLogic

// Rows looked up at once. A row with a dead homepage takes 13 s, and one at
// a time each such row kept every row behind it waiting.
var ROWS_AT_ONCE = 3;

// The saved list as rows, null when it does not read as one.
function parse(json) {
    try {
        var rows = JSON.parse(json);
        return Array.isArray(rows) ? rows : null;
    } catch (e) {
        return null;
    }
}

// The station keys of a list, to tell later which stations are new to it.
function keys(rows) {
    var seen = {};
    for (var i = 0; i < rows.length; i++)
        if (rows[i]) seen[DoorLogic.logoKey(rows[i])] = true;
    return seen;
}

// The rows whose station was not in the list at the last look; none before
// the first look.
function added(rows, known) {
    if (!known) return [];
    return rows.filter(function(r) { return r && !known[DoorLogic.logoKey(r)]; });
}

// A job for every row that has an address, no web logo and was not looked up
// yet. tried is marked here, before anything is asked: it is all that keeps
// a change of the list from starting the same lookup again. byListener: these
// rows are the ones the listener just added; a lone one is express.
function blankJobs(rows, tried, byListener) {
    var jobs = [];
    for (var i = 0; i < rows.length; i++) {
        var r = rows[i] || {};
        var host = (r.hostname || "").toString();
        var key = DoorLogic.logoKey(r);
        if (host === "" || tried[key] || FaviconLogic.webUrlOrEmpty(r.favicon) !== "") continue;
        tried[key] = true;
        jobs.push({ key: key, host: host, name: (r.name || "").toString(),
                    uuid: (r.uuid || "").toString(), before: r.favicon || "",
                    added: byListener === true, express: byListener === true && rows.length === 1 });
    }
    return jobs;
}

// The showing rows whose logo may be measured from the disk cache: a web
// logo that is on disk and decodes, on a station not asked about a better one
// yet. An SVG paints at any size.
function upgradeRows(rows, asked, cached, broken) {
    var jobs = [];
    for (var i = 0; i < rows.length; i++) {
        var r = rows[i] || {};
        var key = DoorLogic.logoKey(r), logo = FaviconLogic.webUrlOrEmpty(r.favicon);
        if (!r.hostname || r.active === false || logo === "" || asked[key] || !cached[logo]
            || broken[logo] || /\.svgz?($|[?#])/i.test(logo)) continue;
        jobs.push({ key: key, host: r.hostname.toString(), name: (r.name || "").toString(),
                    uuid: (r.uuid || "").toString(), before: r.favicon, logo: logo,
                    file: cached[logo], upgrade: true, added: false, express: false });
    }
    return jobs;
}

// What the listener added goes ahead of the rest of the list, and a station
// added by itself ahead of those.
function enqueue(waiting, jobs) {
    for (var i = 0; i < jobs.length; i++) {
        var at = 0;
        if (!jobs[i].added) at = waiting.length;
        else if (!jobs[i].express)
            while (at < waiting.length && waiting[at].added) at++;
        waiting.splice(at, 0, jobs[i]);
    }
}

// The next job to start, taken off waiting, or null. Three at a time, except
// that a station added by itself does not wait for one of the three to end:
// behind dead homepages that took 13 s. While the list settles only what the
// listener added goes out.
function take(waiting, running, holding) {
    var job = waiting[0];
    if (!job || (holding && !job.added) || (running >= ROWS_AT_ONCE && !job.express)) return null;
    return waiting.shift();
}
