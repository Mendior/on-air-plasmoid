/*
 *  SPDX-FileCopyrightText: 2026 Egon Greenberg
 *
 *  SPDX-License-Identifier: LGPL-2.0-or-later
 */
.pragma library

// A table that lives as long as the widget does not lose a key to delete.
// Before Qt 6.11.2 a key deleted from a plain object and added back to it later
// is a step towards a crash of the whole shell (QTBUG-147153), and a station or
// a device does come back under the same name. A table built anew without the
// key carries none of that history.

// The table without one key, as a new object. The same object when the key was
// not there, so nothing is copied for nothing.
function without(table, key) {
    const gone = String(key);
    if (!Object.prototype.hasOwnProperty.call(table, gone)) return table;
    const kept = {};
    for (const other in table)
        if (other !== gone) kept[other] = table[other];
    return kept;
}
