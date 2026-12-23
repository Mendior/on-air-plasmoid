/*
 *  SPDX-FileCopyrightText: 2026 Egon Greenberg
 *
 *  SPDX-License-Identifier: LGPL-2.0-or-later
 */
.pragma library

// The rules of a box that holds an hour or a minute of the clock.

// What a number read from the box makes of it. A time of the clock stays as it
// is. Anything else leaves the box on the last time it was really given: 75 is
// not 55, and the 7 typed on the way to it was never meant. `digits` is how
// long the text was, because a lone digit may only be the start of a number.
function typed(n, digits, kept, from, to) {
    if (n >= from && n <= to)
        return { value: n, kept: digits > 1 ? n : kept, refused: false };
    return { value: kept, kept: kept, refused: true };
}

// Where a button, an arrow key or the wheel takes the box: from where it stood
// (`before`) to the next or previous multiple of the step. `raw` is where Qt
// put it, which is `before` plus or minus the step, cut or wrapped at the ends.
// A touchpad sends a wheel notch in slices; `turned` adds them up until they
// make a whole one, so that a swipe does not run through the hour.
function turn(before, raw, turned, step, from, to, wrap) {
    var moved = raw - before;
    if (moved === 0)
        return { value: before, turned: turned };
    var up = (wrap && Math.abs(moved) > step) ? moved < 0 : moved > 0;
    if (Math.abs(moved) < step && raw !== from && raw !== to) {
        turned += moved;
        if (Math.abs(turned) < step)
            return { value: before, turned: turned };
        up = turned > 0;
    }
    var next = up ? (Math.floor(before / step) + 1) * step
                  : (Math.ceil(before / step) - 1) * step;
    if (next > to)
        next = wrap ? from : before;
    else if (next < from)
        next = wrap ? Math.floor(to / step) * step : before;
    return { value: next, turned: 0 };
}
