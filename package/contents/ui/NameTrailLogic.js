// SPDX-FileCopyrightText: 2026 Egon Greenberg
// SPDX-License-Identifier: LGPL-2.0-or-later
.pragma library
.import "RetryLogic.js" as RetryLogic
.import "TrackLogic.js" as TrackLogic

function interval(listed, thrifty, bare, url) {
    return Math.max(10000, RetryLogic.titlePollInterval(listed, thrifty, bare, url));
}

// The poll timer waits through sleep. A writer that slept with it put
// only one tick of audio in the file, however far the wall clock moved.
function skipped(last, now, step) {
    const gap = now - last;
    return last > 0 && (gap > 2 * step || gap < 0) ? gap - step : 0;
}

// A sleeve can arrive on the next poll of the same song.
function song(text) {
    const listed = RetryLogic.stationPlaylistTrack(text);
    return listed ? listed.artist + "\t" + listed.title : text.split("\t")[0];
}

// The buffer dates the first answer. The wall clock dates the last one,
// so a repeat can still tell us what's live after a long pause.
function remember(rows, at, text, keepMs, now) {
    if (!Number.isFinite(at) || at < 0 || !(keepMs > 0)) return false;
    const last = rows[rows.length - 1];
    let changed = false;
    if (typeof text === "string") {
        if (last && song(last.text) === song(text)) {
            last.seen = now;
            last.text = text;
        } else {
            rows.push({ at: at, seen: now, text: text });
            changed = true;
        }
        // The published end is wall time; the rows run on the buffer's clock.
        // It is set here, before trimming below can move a row's start past it.
        const row = rows[rows.length - 1];
        const listed = RetryLogic.stationPlaylistTrack(text);
        const end = listed && listed.until ? at + listed.until - now : Infinity;
        row.end = end > row.at ? end : Infinity;
    }
    // The song already on when the window opens can still be heard.
    const first = at - keepMs;
    while (rows.length > 400 || (rows.length > 1 && rows[1].at <= first)) rows.shift();
    if (rows.length && rows[0].at < first) rows[0].at = first;
    return changed;
}

// An unanswered question says nothing about when the song ended.
function title(text) {
    if (!text || text === "__STATION_PLAYLIST_UNAVAILABLE__") return null;
    if (text === "__ICY_CLEAR__") return "";
    if (RetryLogic.stationPlaylistTitle(text) !== null && !RetryLogic.stationPlaylistTrack(text)) return "";
    return text;
}

function recordingTrack(text, station) {
    const raw = TrackLogic.tidyTitle(text.split("\t")[0]);
    return RetryLogic.stationPlaylistTrack(text) || TrackLogic.parseTrackString(TrackLogic.preCleanTrack(raw, station));
}

function rowAt(rows, at) {
    for (let i = rows.length - 1; i >= 0; --i) {
        if (rows[i].at <= at) return rows[i];
    }
    return null;
}

// null leaves the header alone. An empty string takes the song down.
function atTime(rows, at) {
    const row = rowAt(rows, at);
    return row ? at >= row.end ? "" : row.text : null;
}

// Whether the published end is what takes the name down there.
function ended(rows, at) {
    const row = rowAt(rows, at);
    return !!row && at >= row.end;
}

function latest(rows, now, step) {
    const last = rows[rows.length - 1];
    if (!last || now < last.seen || now - last.seen >= step) return null;
    // A published song past its end is off the air, however fresh the answer.
    const listed = RetryLogic.stationPlaylistTrack(last.text);
    return listed && listed.until <= now ? "" : last.text;
}
