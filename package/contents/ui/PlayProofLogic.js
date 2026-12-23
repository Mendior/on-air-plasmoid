/*
 *  SPDX-FileCopyrightText: 2026 Egon Greenberg
 *
 *  SPDX-License-Identifier: LGPL-2.0-or-later
 */
// How long a station has really been heard, counted on the player's clock.
//
// BufferedMedia is no measure of that: on Qt 6.12 a live station sending no
// more than a few seconds ahead reaches it after one to three minutes, or not
// at all, and everything waiting for it waited that long. Measured with a
// station sending 1.6 s ahead and 12 s outages at 20, 60, 140 and 280 s: the
// retry ladder never started over, so the silences grew to 62 and 125 s and
// the fourth outage stopped the radio. The clock only moves while audio plays,
// so it is counted instead. Pure functions; PlayProof.qml feeds them.
.pragma library

// The station plays: its logo, its click and a healed address.
var HEARD_MS = 2000;
// The outage is over: the retry ladder, the standing order's age and the stall count.
var STEADY_MS = 10000;
// Longer than this between two steps and the run was broken.
var GAP_MS = 3000;

// A new connection, nothing heard of it.
function fresh() {
    return { at: 0, pos: -1, total: 0, run: 0, heard: false, steady: false };
}

// The run ends here: a stall or a pause.
function broke(s) {
    s.pos = -1;
    s.run = 0;
    s.steady = false;
}

// The clock reads pos ms at wall time now ms.
// Contract: {heard, steady}, true on the one step that crossed the mark. heard
//   comes once per connection, steady once per unbroken run.
function step(s, pos, now) {
    var none = { heard: false, steady: false };
    if (!(pos > 0) || (s.pos >= 0 && pos === s.pos)) return none;
    if (s.pos < 0 || pos < s.pos || now - s.at > GAP_MS) {
        broke(s);
        s.pos = pos;
        s.at = now;
        return none;
    }
    // A jump of the clock is not audio: a step counts for no more than the time it took.
    var played = Math.min(pos - s.pos, now - s.at + 500);
    s.pos = pos;
    s.at = now;
    s.total += played;
    s.run += played;
    var heard = !s.heard && s.total >= HEARD_MS;
    var steady = !s.steady && s.run >= STEADY_MS;
    s.heard = s.heard || heard;
    s.steady = s.steady || steady;
    return { heard: heard, steady: steady };
}
