/*
 *  SPDX-FileCopyrightText: 2026 Egon Greenberg
 *
 *  SPDX-License-Identifier: LGPL-2.0-or-later
 */
// A long list put into a model a piece at a time, so a settings page with
// thousands of stations opens at once: in one go, 5000 rows held it for a
// quarter of a second. Whoever reads the whole model calls finish() first.
import QtQuick

Timer {
    // Rows per piece, about 10 ms of work on a desktop machine.
    property int piece: 200
    property var _rows: []
    property int _at: 0
    property var _put: null

    // Runs only while rows are still to go in.
    interval: 1
    repeat: true
    onTriggered: _feed(piece)

    function fill(rows, put) {
        _rows = rows
        _at = 0
        _put = put
        _feed(piece)
        if (_at < _rows.length) start()
    }
    function finish() { _feed(_rows.length - _at) }
    function _feed(count) {
        const end = Math.min(_at + count, _rows.length)
        while (_at < end) _put(_rows[_at++])
        if (_at >= _rows.length) {
            stop()
            _rows = []
            _at = 0
        }
    }
}
