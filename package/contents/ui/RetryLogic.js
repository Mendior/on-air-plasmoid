/*
 *  SPDX-FileCopyrightText: 2026 Egon Greenberg
 *
 *  SPDX-License-Identifier: LGPL-2.0-or-later
 */
// How long to keep knocking at a station that went quiet.
//
// The widget cannot tell "the connection dropped" from "this station is
// gone" — three of the four ways a stream dies arrive with no error at
// all, just silence. Time tells them apart without needing to know:
// something that really dropped answers again within seconds to a couple
// of minutes, and something that is gone never answers. So the ladder is
// given a budget instead of a diagnosis.
//
// Counted in knocks, not minutes, deliberately — the interval sequence is
// fixed, so a knock count IS a duration, and it needs no clock to compare
// against. Wall-clock arithmetic has been the source of two separate bugs
// in this file's neighbourhood.
.pragma library
.import "StreamLogic.js" as StreamLogic

// The ladder itself: 30 s, 1, 2, 4, 8 minutes, then flat at 10. An outage
// that ends early is caught by the close knocks; a long one is not worth
// hammering. Widening rather than fixed so a station coming back up gets
// found fast without the widget behaving like a retry storm.
function nextRetryMs(attempts) {
    var n = attempts | 0;
    if (n < 0) n = 0;
    if (n > 5) n = 5;
    return Math.min(600000, 30000 * Math.pow(2, n));
}

// The first rung is not waited out in one piece. An encoder that restarts or
// a mount that drops is back in seconds, and the one knock before the ladder
// lands inside the outage as often as not: on 2026-12-14 a FLAC station's
// mount answered 404 for a moment at 08:42 and the next try was this rung's,
// half a minute on; on the bench a mount gone for 20 s cost 35.5 s of
// silence through the relay and 24.6 s straight. These are the marks inside
// the rung at which the saved address is knocked on before the rung's own
// knock at its end. They are not counted: the rungs, and with them the
// budget and what the settings say about it, are where they were.
var EARLY_KNOCKS_MS = [3000, 8000, 16000];

// When is the next knock due, and does it take a new rung of the ladder?
//   attempts  rungs armed since data last flowed
//   rungAt    when the first of them was armed, by the wall clock; 0 for never
//   nowMs     the wall clock
// Contract: { waitMs, rung }.
//   No rung armed (attempts 0 or less, or no number): the first of
//   EARLY_KNOCKS_MS, rung true.
//   Inside the first rung (attempts 1, rungAt above 0 and not after nowMs):
//   the wait from nowMs to the next mark that is a second or more away, the
//   marks being EARLY_KNOCKS_MS and the rung's end at nextRetryMs(0); rung
//   false. With no such mark left, as for every later rung:
//   nextRetryMs(attempts), rung true.
// The rungs end where they always did, so budgetMs and the settings' own
// words about it hold. Never throws.
function nextKnock(attempts, rungAt, nowMs) {
    var n = attempts | 0;
    if (n <= 0) return { waitMs: EARLY_KNOCKS_MS[0], rung: true };
    if (n === 1 && rungAt > 0 && nowMs >= rungAt) {
        var marks = EARLY_KNOCKS_MS.concat([nextRetryMs(0)]), gone = nowMs - rungAt;
        for (var i = 0; i < marks.length; i++)
            if (marks[i] - gone >= 1000) return { waitMs: marks[i] - gone, rung: false };
    }
    return { waitMs: nextRetryMs(n), rung: true };
}

// May the ladder arm for another round?
//
// `exempt` is the alarm's standing order and it wins over everything: a
// wake-up was promised in advance and must not end in silence because of
// a setting about ordinary listening. `cap` of 0 means knock until it
// comes back — the behaviour before the budget existed, kept reachable.
function shouldKnock(enabled, exempt, attempts, cap) {
    if (exempt === true) return true;
    if (enabled !== true) return false;
    var c = cap | 0;
    if (c <= 0) return true;
    return (attempts | 0) < c;
}

// What the chosen cap costs in wall time, for the one message the user
// actually sees. Derived from the ladder rather than written down beside
// it, so the two can never drift apart.
function budgetMs(cap) {
    var c = cap | 0;
    if (c <= 0) return 0;
    var total = 0;
    for (var i = 0; i < c; i++) total += nextRetryMs(i);
    return total;
}

// Is the standing order older than it is allowed to get?
//
// The budget above is counted in knocks, and the knocks ride timers that
// stand still while the machine sleeps: a station that goes quiet at eleven
// with the lid closed a minute later still has knocks left at eight the next
// morning, and the network coming back hands it one. So the order also
// carries the wall-clock moment it went quiet. Twice the budget and five
// minutes, because the knocks and the connects between them take longer than
// the sum of the waits (3.7 to 7 minutes for the default three), and the
// point is to end an order hours old, not to race the ladder to its last
// knock. An alarm never expires, and neither does a listener's own choice of
// knocking until it comes back.
function orderExpired(sinceMs, nowMs, exempt, cap) {
    if (exempt === true) return false;
    var c = cap | 0;
    if (c <= 0 || !(sinceMs > 0)) return false;
    return nowMs - sinceMs > budgetMs(c) * 2 + 300000;
}

// Is a quiet station waiting for its next knock?
//
// wantsPlaying: the standing order holds. attempts: knocks armed since the
// last time data flowed (the counter the ladder keeps; buffering, a stop and
// a spent budget all put it back to 0).
function betweenKnocks(wantsPlaying, attempts) {
    return wantsPlaying === true && (attempts | 0) > 0;
}

// Which moment does the deadline above measure from?
//
// `orderExpired` needs a moment to subtract, and until now `_replayOrder`
// handed it `Date.now()` whenever the order carried no quiet stamp — which
// always passes, since nothing is older than the instant it is asked about.
// That was not a corner: main.qml clears the quiet stamp every time audio
// buffers, so a station playing normally carries no stamp at all. Radio on at
// eleven, lid closed, network back at eight: no stamp, stamped "now", deadline
// cleared, and the station plays nine hours late — the very report the
// deadline was added for.
//
// quietSince: when the ladder armed, 0 while audio flows. heardAt: the last
// moment the widget was alive with this order and audio running, which a timer
// keeps — and that timer stands still with the machine, so after a night it
// still reads last night. nowMs: only for an order that has neither, where the
// first try has to be allowed.
function orderSince(quietSince, heardAt, nowMs) {
    if (quietSince > 0) return quietSince;
    if (heardAt > 0) return heardAt;
    return nowMs;
}

// Has the standing order outlived its deadline? orderExpired's question,
// dated the way _replayOrder dates it, for every automatic road that can put
// sound back without a person asking. Until 2026-09-29 only the ladder's
// replay asked; the heal lookup, the bitrate fallback and the relay's re-arm
// played straight on, so a death first noticed in the morning still brought
// last night's station back. No order, no question: a preview or a file
// played after a stop is nobody's standing order.
function orderLapsed(wantsPlaying, quietSince, heardAt, nowMs, exempt, cap) {
    if (wantsPlaying !== true) return false;
    return orderExpired(orderSince(quietSince, heardAt, nowMs), nowMs, exempt, cap);
}

// Did this heartbeat tick come on time? A QML timer stands still while the
// machine sleeps, so the first tick after a wake arrives far later than its
// interval by the wall clock, and that tick is the one moment the widget knows
// it slept. The player cannot tell: measured 2026-09-29, a stream that stops
// sending stays Playing and Buffered with no error, and its position is no
// witness either: on an Ogg FLAC station, straight or through the relay tap,
// it sat at 278 ms the whole time the player reported Playing and Buffered.
function beatOnTime(prevAt, nowAt, intervalMs) {
    return prevAt > 0 && nowAt - prevAt <= 2 * intervalMs;
}

// Whether opening the popup asks for the title at once, ahead of the title
// poll's next tick. The poll runs every five seconds, eight on battery, and
// a popup opened just after a song changed showed the old title for up to
// that long. One request per opening, and only where the poll is the road
// the titles come by. planar: the desktop form, which stays expanded for
// its whole life and has no opening to speak of. ticking: the title poll's
// timer is running. listening: a station is playing without an error, on a
// player that delivers no titles of its own. Saving battery does not hold
// this one request back. getStreamInfo's single reader at a time and the
// no-titles pin still stand behind it.
// Contract: titleOnOpen(false, true, true) = true; titleOnOpen(true, true,
//   true) = false; titleOnOpen(false, false, true) = false;
//   titleOnOpen(false, true, false) = false; titleOnOpen() = false.
function titleOnOpen(planar, ticking, listening) {
    return planar === false && ticking === true && listening === true;
}

// Playlist replies carry a line of their own before the two published fields.
// null is another kind of reader reply; "" is a playlist with no current song.
function stationPlaylistTitle(record) {
    var marker = "__STATION_PLAYLIST__";
    if (record === marker) return "";
    if (record.indexOf(marker + "\n") !== 0) return null;
    return record.substring(marker.length + 1);
}

// A playlist supplies the fields that an ICY free-text title can only hint at.
function stationPlaylistTrack(record, publicUrl) {
    var line = stationPlaylistTitle(record);
    var parts = line ? line.split("\t") : [];
    if (!parts[0] || !parts[1]) return null;
    if (parts.length === 2) return { artist: parts[0], title: parts[1] };
    if ((parts.length === 3 || parts.length === 4) && /^[1-9]\d{9}$/.test(parts[2])) {
        const cover = typeof publicUrl === "function" && /^https:\/\//i.test(parts[3] || "") ? publicUrl(parts[3]) : "";
        return { artist: parts[0], title: parts[1], until: Number(parts[2]) * 1000, cover: cover };
    }
    return null;
}

// Qt repeats a title without the StreamUrl that came with it on ICY.
function qtTitleRecord(record, shown, title) {
    return record && shown === title ? record : title + "\t";
}

// What the handler is to make of the reader's answer. reader.py prints
// __ICY_CLEAR__ for an empty StreamTitle, which is how a station that
// announces it ends a song. From a station that has shown no title it ends
// nothing: it is one more poll that came back empty, and six of those stop
// the poll until the five-minute recheck. Read as an end every time, it
// started that count over, and a station whose title is always empty had a
// reader and a second connection every five seconds for the whole listen,
// 720 an hour where the count and its recheck make about 42.
// titled: the caller's word that this station has shown a title; main.qml
// keeps the one whose title was shown last.
// Contract: icyAnswer("__ICY_CLEAR__", true) = "__ICY_CLEAR__";
//   icyAnswer("__ICY_CLEAR__", false) = ""; any other text is returned as it is.
function icyAnswer(text, titled) {
    return text === "__ICY_CLEAR__" && titled !== true ? "" : text;
}

// Poll delays in milliseconds. An ICY poll opens the stream to read its tag.
// Fifteen seconds on battery left the previous song on screen for a mean of
// eight seconds plus the reader's own 1.2 s. Eight keeps that mean under five.
// The broadcaster's playlist needs only one small request per half minute,
// or per minute on battery. The source-file acknowledgement asks for the
// first title without waiting for any of these intervals.
// An HLS poll waits two seconds past takeTitleTurn's ten, so a tick that follows
// an ask made between ticks is not turned away.
function titlePollInterval(playlist, thrifty, betweenSongs, url) {
    if (playlist && betweenSongs) return thrifty ? 15000 : 8000;
    if (playlist) return thrifty ? 60000 : 30000;
    if (_namedInPlaylist(url)) return thrifty ? 22000 : 12000;
    return thrifty ? 8000 : 5000;
}

// An HLS station names its songs, if at all, in its playlist or newest segment,
// so every ask is a download of its own.
function _namedInPlaylist(url) {
    return StreamLogic.streamFormat(url, true) === "hls";
}

// Blank answers before a station is taken to name nothing.
function blankTitleLimit(url) {
    return _namedInPlaylist(url) ? 3 : 6;
}

// Whether an ask may go out now, written into turn when it may. An HLS station is
// asked at most once in ten seconds, twenty on battery, and a new source at once.
function takeTitleTurn(turn, url, source, nowMs, thrifty) {
    if (!_namedInPlaylist(url)) return true;
    if (turn.source === source && Math.abs(nowMs - turn.at) < (thrifty ? 20000 : 10000)) return false;
    turn.source = source;
    turn.at = nowMs;
    return true;
}
