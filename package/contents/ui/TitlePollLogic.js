/*
 *  SPDX-FileCopyrightText: 2026 Egon Greenberg
 *
 *  SPDX-License-Identifier: LGPL-2.0-or-later
 */
// When a live stream's song name is asked for, and what an empty answer calls for.
//
// The first question of a source goes out when the player's clock first moves,
// or when its buffer fills, whichever comes first. On Qt 6.12 a live station
// that sends no more than a few seconds ahead stays at BufferingMedia for
// minutes, and waiting for BufferedMedia left the name to the poll's first
// tick: measured, 16 of 39 stations showed it 5.3 to 5.8 s after the command
// with the sound there in 0.2 to 0.4 s. Asked at the clock's first step the
// name came in 0.36 to 0.59 s. Pure functions; NamePoll.qml asks.
.pragma library
.import "TimeshiftLogic.js" as TimeshiftLogic

// The early seconds of a source count against no station: the first question
// goes out before it may have sent a name, and a fresh buffer file may not
// hold one yet.
var GRACE_MS = 6000;
// Empty answers after which the station is taken to have no names, where the
// caller names no limit of its own. The five-minute recheck lifts that.
var EMPTY_LIMIT = 6;
// Reading the buffer file opens no connection, so it is tried again sooner.
var BUFFER_RETRY_MS = 500;
var RETRY_MS = 2000;

// A new source: nothing has been asked of it. at: when it started, epoch ms.
function fresh(at) {
    return { at: at || 0, asked: false, filled: false };
}

// The player's clock moved, or (filled) its buffer filled. "first" is the
// source's early question, "filled" the first fill of a source already asked,
// "again" a refill after a stall, "" nothing to do.
// Contract: step(fresh(0), false) = "first", and after that
//   step(s, false) = "", step(s, true) = "filled", step(s, true) = "again".
function step(s, filled) {
    if (!s.asked) {
        s.asked = true;
        s.filled = filled === true;
        return "first";
    }
    if (filled !== true) return "";
    if (s.filled) return "again";
    s.filled = true;
    return "filled";
}

// An answer with no name in it. o: bare (a station plays and the header shows
// no song), ageMs (since this source started), empties (counted so far),
// fromBuffer (the buffer file was read), misses (buffer reads in a row without
// a name), limit (the empty answers this kind of station is allowed). retryMs 0
// leaves the next question to the poll.
// Contract: {empties, pin, retryMs}; pin is true at limit, EMPTY_LIMIT without
//   one, and never within GRACE_MS of the source's start.
function blank(o) {
    var counts = o.bare === true && o.ageMs >= GRACE_MS;
    var empties = o.empties + (counts ? 1 : 0);
    var pin = counts && empties >= (o.limit || EMPTY_LIMIT);
    // The first misses of the buffer hand the question to ICY (titleRoad), so
    // they are not left to the poll even under a name already shown.
    var soon = o.fromBuffer === true && o.misses <= TimeshiftLogic.BUFFER_TITLE_MISSES;
    var retryMs = pin ? 0 : soon ? BUFFER_RETRY_MS : o.bare === true ? RETRY_MS : 0;
    return { empties: empties, pin: pin, retryMs: retryMs };
}

// A reader asked under generation gen, the player now at current. A change of
// road (the tap for the direct stream, or back) makes new generations of the
// same station, so those readers still answer for it: routeFrom is where such a
// run began, -1 outside one.
// Contract: answers(3, 3, -1, false) = true; answers(3, 5, 3, true) = true;
//   answers(2, 5, 3, true) = false; answers(3, 5, 3, false) = false.
function answers(gen, current, routeFrom, sameStation) {
    return gen === current || (sameStation === true && routeFrom >= 0 && gen >= routeFrom);
}

// routeFrom as the source changes once more from generation current.
function routeFrom(previous, current, rerouting) {
    if (rerouting !== true) return -1;
    return previous < 0 ? current : previous;
}
