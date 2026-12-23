/*
 *  SPDX-FileCopyrightText: 2026 Egon Greenberg
 *
 *  SPDX-License-Identifier: LGPL-2.0-or-later
 */
// Where a list view stands when the code, not the listener, changed what it
// holds. The view itself is passed in: the trap is in Qt's own layout timing,
// and a test that faked the view would fake exactly that away.
.pragma library
.import "ReorderLogic.js" as ReorderLogic

// Put `rows` on the list. While the search and the filters (`asked`) stay the
// same the listener keeps their place; a new question starts from the top.
function showRows(owner, view, model, rows, asked) {
    var key = JSON.stringify(asked)
    var same = owner._listed === key
    owner._listed = key
    if (ReorderLogic.syncModelToRows(model, rows)) return
    if (same) {
        keepPlace(view, function(top, current) {
            return ReorderLogic.reconcileModel(model, rows, top, current)
        })
        return
    }
    model.clear()
    for (var r = 0; r < rows.length; r++) model.append(rows[r])
}

// Run `change` on what the view holds and leave what is on screen where it is.
// ListView holds the first row in view by itself while rows come and go around
// it, with two exceptions, both measured on Qt 6.12: it scrolls after the
// current row when that row moves out of view, and with no row of the list in
// view one more above moved the footer down by its height. `change` is told the
// first row in view and the current one, and returns where the current one
// went (-1 when gone).
function keepPlace(view, change) {
    var foot = view.footerItem
    var from = view.count > 0 && foot && view.contentY >= foot.y ? foot.y - view.contentY : NaN
    var x = view.contentX + view.leftMargin + 1
    var top = view.indexAt(x, view.contentY)
    if (top < 0) top = view.indexAt(x, view.contentY + view.spacing + 1)
    var current = change(top, view.currentIndex)
    view.forceLayout()
    if (current >= 0) view.currentIndex = current
    // Writing the position, even unchanged, stops the scroll after the current
    // row. A flick under the listener's finger is left alone.
    if (!view.moving) view.contentY = isNaN(from) ? view.contentY : foot.y - from
    if (!isNaN(from)) view.returnToBounds()
}

// The Playing page at the popup's height. Measured at 378x576: with fonts at
// 150% a My Music file was 106 px taller than the page, and the cover's own
// floor kept the buttons under the footer. The rows come first and the cover
// takes what they leave.

// Height of the shown ones among `rows`, stacked under the cover: each takes
// its gap, and so do the cover and the breather at the bottom. With no gap it
// is the rows alone.
function rowsHeight(gap, rows) {
    var h = 2 * gap;
    for (var i = 0; i < rows.length; i++)
        if (rows[i].visible) h += rows[i].implicitHeight + gap;
    return h;
}

// The cover's side. `fits` is what the rows leave of the page, `roomy` what the
// cover takes when there is plenty, and `floor` what it wants on a tighter page.
// Smaller than `smallest` it is not worth showing, and its gap goes with it. So
// it does on a page too low for the rows alone: kept there, it was all that a
// popup of 400 pixels showed, with the stop button below the edge.
function coverSide(fits, roomy, floor, smallest) {
    var wish = Math.max(roomy, floor);
    var side = Math.min(fits, wish);
    return side >= smallest ? side : 0;
}

// The song title gets two lines where the page has room for them.
function titleLines(pageHeight, lineHeight) {
    return pageHeight >= lineHeight * 9 ? 2 : 1;
}

// Whether a press belongs to the gesture of the one before it, a double click.
// Never longer than half a second: KDE's double-click time goes up to two, and
// two separate clicks a second apart then answered nothing.
var GESTURE_MS = 500
function sameGesture(lastPressMs, pressMs, doubleClickMs) {
    return pressMs - lastPressMs < Math.min(doubleClickMs, GESTURE_MS)
}

// Open-and-type on the station page: which character a key press adds to the
// search field. "" means the press is not text for the field, and the caller
// then leaves the field, the focus and the event alone.
//
// rowShown: the search row is on screen (Appearance, "Search field").
// chord: Ctrl or Alt is held (Ctrl+Up reorders, Ctrl+Return stars).
// text: the key event's text.
//
// With the row switched off there is nothing to type into. A letter used to
// filter the list from a field nobody could see and left the focus in it, so
// the next Space typed a space where it should have stopped the radio.
// Space stays with the list, where it is play and stop. Control characters
// are keys and not text, DEL among them: xkb hands the Delete key 0x7f as its
// text, that sorts above space, and one press blanked the list into a %7F
// search.
function typedChar(rowShown, chord, text) {
    if (rowShown !== true || chord) return "";
    if (typeof text !== "string" || text.length !== 1) return "";
    var cc = text.charCodeAt(0);
    return (cc <= 0x20 || cc === 0x7f) ? "" : text;
}

// The popup's pages by number: 0 Stations, 1 Playing, 2 My Music, 3 Podcasts,
// 4 Timers. Appearance can switch each one's tab off; `shown` holds one flag
// per page in that order, and only a plain true is a page with a tab.

// Where to stand when the listener arrives at page `from`: there if it has a
// tab, else on the nearest page that has one, looking first the way they were
// going (dir < 0 is back, anything else forward) and then the other way.
// The walk used to look forward first whatever the direction: with Playing
// switched off, a step back from My Music landed on My Music again.
// A `from` outside the pages counts from the nearer end. 0 when no page is
// shown at all, which is the page main.qml keeps standing in that case.
function nextVisibleView(from, dir, shown) {
    var n = shown ? (shown.length | 0) : 0;
    if (n <= 0) return 0;
    var at = Math.floor(Number(from));
    if (!(at >= 0)) at = 0;
    if (at > n - 1) at = n - 1;
    if (shown[at] === true) return at;
    var step = dir < 0 ? -1 : 1;
    for (var turn = 0; turn < 2; turn++, step = -step)
        for (var i = at + step; i >= 0 && i < n; i += step)
            if (shown[i] === true) return i;
    return 0;
}

// The page Escape goes home to: the first one that has a tab. Escape went to
// page 0 whatever was shown, so with Stations switched off the guard walked
// it on to Playing every time and the key never reached the popup: four
// presses, four times Playing, popup still open.
function firstVisibleView(shown) {
    return nextVisibleView(0, 1, shown);
}

// The keyboard opens on the header, so the first Up or Down has to take it to
// the list: onto the playing station (`playing` is its place in the saved list,
// -1 for none) or else the first row, or the first web result when the list is
// empty. Any other key is left alone and nothing is returned.
function enterList(event, view, playing, contain) {
    if ((event.key !== Qt.Key_Up && event.key !== Qt.Key_Down)
        || (event.modifiers & ~Qt.KeypadModifier)) return false
    if (view.count > 0) {
        var row = 0
        for (var i = 0; i < view.count; i++)
            if (view.model.get(i).originalIndex === playing) { row = i; break }
        view.spaceIsPlay = true
        view.currentIndex = row
        view.positionViewAtIndex(row, contain)
        // The row, not a button the keyboard once held inside the list, takes
        // the keys: Return pressed that button instead of playing the row
        view.currentItem.focus = true
        view.forceActiveFocus()
    } else if (view.webRows && view.webRows.count > 0) {
        view.webRows.itemAt(0).forceActiveFocus()
    } else {
        return false
    }
    event.accepted = true
    return true
}

// Enter on a word too short for the web to be asked by itself asks it then,
// while neither the list nor the web has anything to land on. Returns whether
// it asked; the caller jumps to the results otherwise.
function askShortWord(face, typed, view) {
    var word = typed.trim()
    if (word === "" || word.length >= 3 || view.count > 0 || face.webSearching
        || (view.webRows && view.webRows.count > 0)) return false
    face._webEntered = word
    face.runWebSearch(typed)
    return true
}

// What an empty station list says:
//   "favorites"    the favourites view of a listener who has starred nothing
//   "unreachable"  the station directory did not answer
//   "nomatch"      a search found nothing
//   "none"         there are no stations
//
// The favourites view said "No favorite stations yet, tap the star on a
// station" whenever it was empty: also to a listener with favourites whose
// search had found none of them, and when the directory could not be reached.
// It says so now only when nothing is typed and nothing is starred. Anything
// typed is a search, a space included, as the list's own filter has it.
function emptyList(favoritesOnly, favoriteCount, searchFilter, directoryFailed) {
    var typed = (searchFilter === null || searchFilter === undefined) ? "" : String(searchFilter);
    if (favoritesOnly === true && typed === "" && !(Number(favoriteCount) > 0)) return "favorites";
    if (directoryFailed === true) return "unreachable";
    return typed !== "" ? "nomatch" : "none";
}

// A search chip's text as a button has to be given it. A button reads "&"
// as the mark of its keyboard shortcut, so the history chip for "r&b" read
// "rb". A doubled "&" is shown as one. An "&" with a space after it is left
// alone: the Plasma button doubles that one itself, and doubled twice it
// shows twice, "drum & bass" as "drum && bass" (both measured on
// PlasmaComponents3.ToolButton). The click and the accessible name keep the
// text as it was typed. Nothing readable is an empty label.
function chipLabel(text) {
    if (text === null || text === undefined) return "";
    return String(text).replace(/&(?! )/g, "&&");
}

// Contract: revealFooter(view) scrolls a ListView so its footer is in sight,
//   all of it when it fits, its top at the view's top when it does not.
//   A view without a visible footer is left alone. Returns whether there
//   was a footer to show.
function revealFooter(view) {
    var f = view ? view.footerItem : null;
    if (!f || !f.visible || typeof view.positionViewAtEnd !== "function") return false;
    // The rows went into the model a moment ago, but a Column places them once
    // a frame. Without this the footer is still its old height here, and a
    // thirty-row answer left its heading under the fold (tst_viewlogic).
    if (typeof f.forceLayout === "function") f.forceLayout();
    // The view's own end knows where the last rows really are, where a
    // footer y read before them is only an estimate.
    view.positionViewAtEnd();
    if (view.count === 0 || f.height > view.height) view.contentY = f.y;
    return true;
}

// Whether the popup's footer says the network is gone, in its red.
// The footer read "Check internet connection…" over a downloaded episode
// and over a My Music file that were playing fine from disk.
// Contract: offlineWord(connected, local, active) is true when connected is
//   false, unless a local file is playing: local says the player's source
//   is a file, active that sound is coming out. A file that is loaded but
//   silent hides nothing, since the next pick may be a station. Only a
//   plain false is offline and only a plain true is a file playing, so a
//   value that is not there yet reads as a station with the network up.
function offlineWord(connected, local, active) {
    return connected === false && !(local === true && active === true);
}

// The footer says "Connecting…" about a loading player only while somebody is
// starting it: it plays, or a station is awaited. A bare stop() leaves the
// source loaded, and after Apply on the settings page the status alone read
// "Connecting…" over a radio nobody had asked for.
function startingUp(loading, playing, awaited) {
    return loading === true && (playing === true || awaited === true);
}

// The decoder clock must advance between two samples of the same station.
// A stalled FLAC decoder can retain both its first position and its title.
function positionAdvanced(previous, posMs) {
    return Number.isFinite(previous) && previous >= 0 && Number.isFinite(posMs) && posMs > previous;
}

// A list row that is a button, under the keyboard. Return, Enter and Space
// press it, and a press is the row's own clicked(): the one the pointer and a
// screen reader's press end in too, so the row has a single way to act.
// Contract: pressRow(event, row) returns false and touches nothing for any
//   other key, or without an event or a row. For the three keys it takes the
//   event (accepted = true) and returns true, and it clicks the row once,
//   unless the key is being held down or the row is not on screen.
// A held key repeats some 25 times a second, and an episode row plays on one
// press and stops on the next. A row whose list was hidden keeps the focus
// (measured on Qt 6.12: activeFocus stays true), so after a show is opened
// the next Enter would fetch its feed again under the episode list. And the
// event is taken even then: a Space left alone goes on to the delegate, which
// is a button itself and would click on the release.
function pressRow(event, row) {
    if (!event || !row) return false;
    var key = event.key;
    if (key !== Qt.Key_Return && key !== Qt.Key_Enter && key !== Qt.Key_Space) return false;
    if (event.isAutoRepeat !== true && row.visible === true) row.clicked();
    event.accepted = true;
    return true;
}

// Whether a page of the popup takes input. The SwipeView keeps every page
// side by side, and the ones off screen stayed in the Tab chain: Tab went to
// buttons nobody could see and Space pressed them. The current page is live,
// and so is any page that shows while the view slides, or a swipe would grey
// the page it is bringing in.
function pageLive(page, swipe) {
    if (swipe.currentItem === page) return true;
    return Math.abs(page.x - swipe.contentItem.contentX) < page.width - 1;
}

// The font size at which the longest word of some labels still fits `room`.
// A tab breaks a longer word in the middle: the five labels are an equal
// share of the bar each, and at 16 points the Ukrainian ones came out as
// "Подкаст" and "и" under it (measured, 2026-12-22). `width` measures one
// word at `size`. The size goes down by whole pixels, three quarters of a
// point each: a font is drawn at none between them, and rounded up the word
// was too long again. Below six tenths of the size nothing is gained any more.
function labelSize(labels, width, room, size) {
    const widest = Math.max(0, ...labels.join(" ").split(" ").map(width));
    return widest > room ? Math.floor(Math.max(size * 0.6, size * room / widest) / 0.75) * 0.75 : size;
}
