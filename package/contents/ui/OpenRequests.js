/*
 *  SPDX-FileCopyrightText: 2026 Egon Greenberg
 *
 *  SPDX-License-Identifier: LGPL-2.0-or-later
 */
// The requests a settings page still has out. The page can close while the
// directory is answering: the request timers die with it, but an
// XMLHttpRequest goes on, and its handler then runs where the page's functions
// are gone ("_clearXhrTimeout is not defined", met leaving the Search page
// quickly).
//
// open is a plain array the page owns. A request goes in when its timer is
// armed and out when the timer is cleared, which is when it has answered.
.pragma library

function add(open, xhr, timer) {
    open.push({xhr: xhr, timer: timer});
}

function drop(open, timer) {
    for (var i = open.length - 1; i >= 0; i--)
        if (open[i].timer === timer) open.splice(i, 1);
}

// Deaf first and then given up: abort() runs whatever handler it finds, and
// the old one would ask again or write into a page that is going away.
function close(open) {
    for (const item of open.splice(0)) {
        try {
            item.xhr.onreadystatechange = function() {};
            item.xhr.abort();
        } catch (e) {}
    }
}
