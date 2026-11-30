/*
 *  SPDX-FileCopyrightText: 2026 Egon Greenberg
 *
 *  SPDX-License-Identifier: LGPL-2.0-or-later
 */
// Pure scheduling math for the wake-up alarms — and for the recording
// scheduler, which shares nextOccurrence(). No QML types, no I/O, no
// side effects: everything in this file runs under qmltestrunner
// (tests/qml/), where the logic bugs that actually ship have
// historically lived.
.pragma library

// A missed alarm still fires if the machine comes back within this window;
// beyond it the moment has clearly passed (a 07:00 alarm firing at noon
// helps nobody) and the alarm advances to its next occurrence instead.
var GRACE_MS = 60 * 60 * 1000;

// Next occurrence of hh:mm strictly after fromMs. Recomputed from the wall
// clock each time (not "+24h") so DST changes don't drift the start time.
//
// The spring-forward hole needs its own word: on the night the clock jumps
// 03:00→04:00, a 03:30 simply does not exist — and Qt's JS engine resolves
// the nonexistent time BACKWARD (03:30 becomes wall-clock 02:30, measured
// on Qt 6.11 under Europe/Tallinn), so a 03:30 alarm rang an hour EARLY
// and a scheduled recording captured the hour before the show. V8 resolves
// the same hole forward; relying on either is a coin toss. When the
// resolved wall clock does not read back the asked-for time, the moment
// fell into the hole — push forward by the exact shortfall, which lands on
// the first instant that actually exists (03:30 → 04:30 new time).
function _resolveGap(d, hh, mm) {
    // Shift ONLY the backward case — the resolved clock reading SHORT of
    // the asked-for time (modulo midnight). Gaps are not always one hour:
    // Lord Howe jumps 30 min and Troll 2 h, so the shortfall is measured in
    // minutes and added exactly, capped at 180 (the largest real DST jump).
    // An engine that already resolved the hole FORWARD (the spec-conformant
    // direction) is past the gap and correct — its shortfall wraps to ~1410
    // and stays untouched; shifting that too would ring late, the exact
    // mirror of the bug this cures.
    var diff = ((hh * 60 + mm) - (d.getHours() * 60 + d.getMinutes()) + 1440) % 1440;
    if (diff > 0 && diff <= 180) {
        return new Date(d.getTime() + diff * 60000);
    }
    return d;
}

// "After fromMs" is judged on the instant the occurrence really happens.
// Inside the hole that is the forward-resolved one, so a 03:30 asked for at
// 04:00:30 new time is still today's, half an hour ahead.
function nextOccurrence(hh, mm, repeat, weekday, fromMs) {
    var d = new Date(fromMs);
    // Read before setHours. Where the clock changes at midnight (Cairo,
    // Havana, Beirut, Santiago) a 00:30 on that day resolves back to 23:30
    // the evening before, and the weekday read from there is yesterday's.
    var today = d.getDay();
    d.setHours(hh, mm, 0, 0);
    if (repeat === "weekly") {
        var delta = (weekday - today + 7) % 7;
        d.setDate(d.getDate() + delta);
        if (_resolveGap(d, hh, mm).getTime() <= fromMs) d.setDate(d.getDate() + 7);
    } else if (_resolveGap(d, hh, mm).getTime() <= fromMs) {
        d.setDate(d.getDate() + 1);
    }
    return _resolveGap(d, hh, mm).getTime();
}

// What a scheduler tick should do about one occurrence: nothing yet, fire
// it, or write it off as missed. A malformed nextRun never fires.
function fireDecision(nextRun, nowMs, graceMs) {
    var grace = (graceMs === undefined) ? GRACE_MS : graceMs;
    if (!(nextRun > 0)) return "wait";
    if (nowMs < nextRun) return "wait";
    return (nowMs - nextRun) <= grace ? "fire" : "missed";
}

function clampInt(v, lo, hi, dflt) {
    var n = parseInt(v, 10);
    if (isNaN(n)) return dflt;
    return Math.max(lo, Math.min(hi, n));
}

// The persisted alarm list, validated field by field — configs survive old
// versions and hand edits. Returns [] for anything that is not a
// well-formed array; entries without a stream URL are dropped whole.
// volumePct has a floor of 15: an alarm is never allowed to be silent.
// A missing or mangled nextRun is RECOMPUTED from the wall-clock fields
// rather than zeroed: fireDecision treats 0 as "wait" forever, so a zeroed
// entry would sit armed-looking in the UI and never ring.
function sanitizeAlarms(raw, nowMs) {
    var now = (nowMs === undefined) ? Date.now() : nowMs;
    var arr;
    try {
        arr = JSON.parse(raw || "[]");
    } catch (e) {
        return [];
    }
    if (!Array.isArray(arr)) return [];
    var out = [];
    for (var i = 0; i < arr.length; i++) {
        var a = arr[i];
        if (!a || typeof a !== "object") continue;
        var url = (a.url || "").toString();
        if (url === "") continue;
        var repeat = (a.repeat === "daily" || a.repeat === "weekly") ? a.repeat : "once";
        var hh = clampInt(a.hh, 0, 23, 7);
        var mm = clampInt(a.mm, 0, 59, 0);
        var weekday = clampInt(a.weekday, 0, 6, 0);
        out.push({
            station: (a.station || url).toString(),
            url: url,
            favicon: (a.favicon || "").toString(),
            // Directory identity, kept across save/load: a deleted
            // station's alarm heals by uuid where a name search may miss.
            uuid: (a.uuid || "").toString(),
            hh: hh,
            mm: mm,
            repeat: repeat,
            weekday: weekday,
            volumePct: clampInt(a.volumePct, 15, 100, 40),
            keepAwake: a.keepAwake === true,
            nextRun: (typeof a.nextRun === "number" && isFinite(a.nextRun) && a.nextRun > 0)
                     ? a.nextRun
                     : nextOccurrence(hh, mm, repeat, weekday, now)
        });
    }
    return out;
}

// The recording scheduler's persisted list, same treatment as the alarms:
// validated field by field, entries without a URL dropped whole, a missing
// or mangled nextRun recomputed instead of zeroed (a zeroed entry sits in
// the list looking armed and never records).
function sanitizeRecSchedules(raw, nowMs) {
    var now = (nowMs === undefined) ? Date.now() : nowMs;
    var arr;
    try {
        arr = JSON.parse(raw || "[]");
    } catch (e) {
        return [];
    }
    if (!Array.isArray(arr)) return [];
    var out = [];
    for (var i = 0; i < arr.length; i++) {
        var s = arr[i];
        if (!s || typeof s !== "object") continue;
        var url = (s.url || "").toString();
        if (url === "") continue;
        var repeat = (s.repeat === "daily" || s.repeat === "weekly") ? s.repeat : "once";
        var hh = clampInt(s.hh, 0, 23, 7);
        var mm = clampInt(s.mm, 0, 59, 0);
        var weekday = clampInt(s.weekday, 0, 6, 0);
        out.push({
            station: (s.station || url).toString(),
            url: url,
            hh: hh,
            mm: mm,
            durationMin: clampInt(s.durationMin, 1, 24 * 60, 60),
            repeat: repeat,
            weekday: weekday,
            nextRun: (typeof s.nextRun === "number" && isFinite(s.nextRun) && s.nextRun > 0)
                     ? s.nextRun
                     : nextOccurrence(hh, mm, repeat, weekday, now)
        });
    }
    return out;
}

// The alarm's life after one occurrence has been dealt with:
// -1 = remove the entry (one-shots are spent), otherwise the new nextRun.
function advance(alarm, nowMs) {
    if (alarm.repeat === "once") return -1;
    return nextOccurrence(alarm.hh, alarm.mm, alarm.repeat, alarm.weekday, nowMs);
}

// Re-express one schedule entry's nextRun in the CURRENT time zone after the
// system offset moved (travel, VPN, DST, a tzdata update mid-session or
// across downtime). Stored instants belong to the OLD zone's wall clock; an
// alarm's promise is the wall clock, so 07:00 must stay 07:00 where the
// machine now lives.
//
// Repeating entries look for the next occurrence:
//   * An entry already WAITING to fire (nextRun <= now — the machine was
//     asleep or off across its moment) is anchored a grace window into the
//     past, so the recomputed instant still lands at-or-before now and the
//     fire scan catches it exactly once instead of skipping it to tomorrow.
//   * An entry NOT yet due (already advanced past its last fire, or simply
//     in the future) is anchored at now, so a backward offset shift can
//     never pull it into the past and make it fire a second time.
// Idempotent: re-running with an unchanged offset returns the same instants.
function retimeForZone(entry, nowMs, previousOffset) {
    if (entry.repeat === "once") {
        // Recover the promised calendar day even from an old saved entry.
        // At 00:30, travel can put the stored instant on the previous day
        // here. The last offset belongs to the departure zone. Its offset
        // at the scheduled hour can differ by a DST step, so take the
        // nearest midnight after subtracting the requested wall-clock time.
        const offset = previousOffset === undefined ? new Date(entry.nextRun).getTimezoneOffset() : previousOffset;
        const midnight = entry.nextRun - (offset + entry.hh * 60 + entry.mm) * 60000;
        const day = new Date(Math.round(midnight / 86400000) * 86400000);
        const local = new Date(day.getUTCFullYear(), day.getUTCMonth(), day.getUTCDate(), entry.hh, entry.mm);
        return _resolveGap(local, entry.hh, entry.mm).getTime();
    }
    var anchor = (entry.nextRun <= nowMs) ? nowMs - GRACE_MS : nowMs;
    return nextOccurrence(entry.hh, entry.mm, entry.repeat, entry.weekday, anchor);
}

// The widest wall-clock swing a real zone change can produce (UTC-12 to
// UTC+14). Staleness beyond GRACE plus this bound is missed under EVERY
// possible zone's expression of the promise.
var MAX_TZ_SHIFT_MS = 26 * 3600 * 1000;

// Whether a zone change should re-express this entry at all. Retiming
// anchors a waiting entry one grace window back, which destroys the
// knowledge that its moment passed DAYS ago — a "once" alarm from last
// Saturday would resurrect and ring on whatever day the offset moved.
// An entry no zone shift could still save keeps its stale instant, so
// the fire scan's "missed" road reports and retires it honestly. An
// entry only slightly past stays retimeable: westward travel can put
// its wall-clock moment genuinely back into the future.
function shouldRetime(entry, nowMs) {
    if (!(entry.nextRun > 0)) return true;
    // For a one-off recording the broadcast's end is the deadline.
    const windowMs = entry.repeat === "once" && entry.durationMin > 0 ? entry.durationMin * 60000 : GRACE_MS;
    return nowMs - entry.nextRun <= windowMs + MAX_TZ_SHIFT_MS;
}

// Whether the casting route is proven well enough for the wake tone to
// stand down. `casting` alone is an optimistic flag set the moment the play
// command LEAVES — a speaker unplugged overnight still looks "casting".
// Only a device's actual CAST_PLAY acknowledgement (`confirmed`) counts,
// and a multi-room setup (localPlay) must still pass the local audibility
// check regardless.
function castSilencesWakeTone(casting, confirmed, localPlay) {
    return casting === true && confirmed === true && localPlay !== true;
}

// A station that falls silent while the alarm rings.
//
// The tone's check was passed once, 25 s after the fire, and a station that
// had played five seconds by then was the heal road's from there on. Measured
// 2026-11-12 on a bench station that held its connection and sent nothing
// 8 s into the alarm: the heal road knocked 30, 82 and 165 s into the
// silence and no tone came in the 188 s that were watched. With the
// station's server gone 41 s into the alarm it was 155 s the same way. So
// the check is passed again every time the heal road takes the ringing
// alarm's station for dead, once the knock has had its time.
//
// That time. On the bench the first sound came 1.25 s after the request; a
// station across a network is allowed 2.5 s, and WAKE_BACK_MS of sound then
// stands at 5.5 s.
var WAKE_GRACE_MS = 8000;
// What a station that never fell has to have played: five seconds of media
// is a stream that started (2026-08-10, a live stream ruled dead by its
// status flag while it could be heard).
var WAKE_STARTED_MS = 5000;
// What a connection made after a fall has to have played before the station
// counts as back. StandWatch can only watch a position it has seen 3 s past
// where it began (StandLogic.ARM_MS); a connection let through short of that
// could fall silent again with nobody looking.
var WAKE_BACK_MS = 3000;

// How long an alarm rings. The tone's work is to wake: somebody who has had
// the alarm's station on for half an hour is up, and from there the widget
// is a radio again, with the heal road and its waits as they always are.
// With no end to it, a network that dropped an hour later in an empty flat
// would ring until somebody came home.
var WAKE_WINDOW_MS = 30 * 60 * 1000;

// Does the alarm that fired at firedAtMs still ring at nowMs?
// Contract: true only when both are numbers, firedAtMs is above 0 and nowMs
// is at it or after it by no more than WAKE_WINDOW_MS. A clock set back
// behind the fire or forward past the window ends the ringing; neither can
// lengthen it.
function wakeRings(firedAtMs, nowMs) {
    if (!_finite(firedAtMs) || firedAtMs <= 0 || !_finite(nowMs)) return false;
    if (nowMs < firedAtMs) return false;
    return nowMs - firedAtMs <= WAKE_WINDOW_MS;
}

// How long the tone's check still has to wait for the knock.
// Contract: 0 when fellAtMs is no number above 0 or nowMs is no number.
// Otherwise WAKE_GRACE_MS less the time since fellAtMs, never below 0 and
// never above WAKE_GRACE_MS: a clock set back does not lengthen the wait.
function wakeGraceLeftMs(fellAtMs, nowMs) {
    if (!_finite(fellAtMs) || fellAtMs <= 0 || !_finite(nowMs)) return 0;
    return Math.max(0, Math.min(WAKE_GRACE_MS, fellAtMs + WAKE_GRACE_MS - nowMs));
}

// Is the alarm's station audibly alive?
//   playing   the player is in PlayingState
//   buffered  its status is BufferedMedia
//   posMs     its position
//   fell      the heal road has taken the station for dead since the check
//             last passed
// Contract: false unless playing is exactly true. With fell not exactly
// true: true when buffered is exactly true or posMs is a number above
// WAKE_STARTED_MS. With fell exactly true: true only when posMs is a number
// of WAKE_BACK_MS or more, whatever the status says; the player was stopped
// at the fall, so the position is the new connection's own. Never throws.
function wakeSounds(playing, buffered, posMs, fell) {
    if (playing !== true) return false;
    if (fell === true) return _finite(posMs) && posMs >= WAKE_BACK_MS;
    return buffered === true || (_finite(posMs) && posMs > WAKE_STARTED_MS);
}

function _finite(x) {
    return typeof x === "number" && isFinite(x);
}

// What a podcast alarm wakes with, given the downloaded file picked for it
// (PodcastLogic.newestForAlarm; "" when the show has nothing on disk).
// Contract: "episode" for a file name with something in it, "chime" for
// anything else. What is playing at that moment is deliberately no input:
// with no episode the alarm has promised the chime, and last night's radio
// still running is not a wake-up.
function podcastWake(file) {
    return typeof file === "string" && file !== "" ? "episode" : "chime";
}

// How long one systemd-inhibit holder should hold, in seconds — 0 when
// nothing wants the machine awake. The 12-hour cap bounds ONE holder, not
// the coverage: it is orphan protection, so a holder whose shell dies
// releases within half a day instead of pinning the machine toward a
// weekly alarm six days out. The scheduler tick chains a fresh holder as
// the current one nears expiry, so net coverage runs unbroken right up to
// firing; the +120 s tail keeps the fire moment itself inside the hold.
var INHIBIT_MAX_S = 12 * 3600;

function inhibitSeconds(untilMs, nowMs) {
    if (!(untilMs > 0)) return 0;
    return Math.max(60, Math.min(INHIBIT_MAX_S,
                                 Math.round((untilMs - nowMs) / 1000) + 120));
}

// The soonest keep-awake deadline, or 0 when no alarm wants the machine
// held awake — the QML side turns this into one systemd-inhibit holder.
function earliestKeepAwake(alarms) {
    var best = 0;
    for (var i = 0; i < alarms.length; i++) {
        var a = alarms[i];
        if (!a.keepAwake || !(a.nextRun > 0)) continue;
        if (best === 0 || a.nextRun < best) best = a.nextRun;
    }
    return best;
}
