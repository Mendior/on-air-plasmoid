// SPDX-FileCopyrightText: 2026 Egon Greenberg
// SPDX-License-Identifier: LGPL-2.0-or-later
// The number in the name of a command the widget repeats on its own. An
// executable engine keeps every name it is handed, those of the other widgets
// on the panel too, so a repeated command takes its names from a ring. A name
// comes round long after the engine has dropped its last answer for it.
.pragma library

var SIZE = 64;

// The number after last, 1 to SIZE. skip is one that must not be used yet.
function next(last, skip) {
    var n = last % SIZE + 1;
    return n === skip ? n % SIZE + 1 : n;
}

// A measured value that goes into a repeated command's name: the kept one for
// as long as the fresh one is nearer to it than within.
function steady(kept, fresh, within) {
    return Math.abs(fresh - kept) < within ? kept : fresh;
}
