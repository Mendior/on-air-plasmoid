/*
 *  SPDX-FileCopyrightText: 2026 Egon Greenberg
 *
 *  SPDX-License-Identifier: LGPL-2.0-or-later
 */
// The recorder's small judgments: what a station may be called on disk,
// how elapsed time reads on the button, and whether a URL can be recorded
// at all. The name sanitizer is the security-sensitive one — its output
// rides into a shell command and a file path.
.pragma library
.import "StreamLogic.js" as StreamLogic
.import "PodcastLogic.js" as PodcastLogic

function _pad2(n) { return ("0" + n).slice(-2); }

// Station names come from an external catalogue — make them file-name safe
// (and quote-free, so they are also shell-safe after the dir escaping).
function sanitizeStationName(name) {
    var s = (name || "").replace(/[\/\\:*?"<>|'\t\r\n]/g, "-").replace(/\s+/g, " ").trim();
    if (s.length > 60) s = s.substring(0, 60).trim();
    return s || "Radio";
}

function elapsedText(seconds) {
    var h = Math.floor(seconds / 3600);
    var m = Math.floor((seconds % 3600) / 60);
    var s = seconds % 60;
    return (h > 0 ? h + ":" + _pad2(m) : m) + ":" + _pad2(s);
}

// How long after the end of its window a scheduled capture may still be
// running before the schedule tick stops it. A healthy one has left by
// then, also one that was slow to connect: it runs its own length and ends
// as late as it began, and 141 s to connect has been measured. A machine
// that slept through the window is hours late, not minutes.
var OVERRUN_GRACE_MS = 300000

// Whether a scheduled capture has outlived its window, by the wall clock.
// Nothing else that bounds a capture reads it. The shell's timeout is a
// relative one, ffmpeg's -t counts seconds of audio and the elapsed
// counter counts timer ticks, and all three stand still while the machine
// sleeps. A window that cannot be read (no end, no clock) stops nothing.
function captureOverran(nowMs, windowEndMs, graceMs) {
    var grace = graceMs === undefined ? OVERRUN_GRACE_MS : graceMs
    if (typeof nowMs !== "number" || typeof windowEndMs !== "number" || !(windowEndMs > 0))
        return false
    return nowMs - windowEndMs > grace
}

// Whether a finished capture with nothing on disk needs no word said. The
// listener asked for the stop, so nothing on disk is what was asked for;
// it used to read "Recording failed". The schedule tick's own stop, of a
// capture past its window, is nobody's wish: a programme that left nothing
// behind has to be heard of. Anything but a plain true or false counts as
// not known, and then the word is said.
function calledOff(stopAsked, overran, onDisk) {
    return stopAsked === true && overran === false && onDisk === false
}

// What the capture's own shell says the file holds, in whole seconds: the
// " secs=N" after the size, which it reads off the finished file with
// ffprobe. NaN when the shell could not say: no ffprobe on the machine, a
// container that does not know its own length (measured: a FLAC copied
// from a pipe answers N/A), or an answer of another shape.
function mediaSeconds(answer) {
    var text = (answer === null || answer === undefined) ? "" : String(answer)
    var m = /__REC_DONE__ rc=-?\d+ bytes=\d+ secs=(\d{1,9})(?=\s|$)/.exec(text)
    return m ? parseInt(m[1], 10) : NaN
}

function _counts(sec) {
    return typeof sec === "number" && isFinite(sec) && sec >= 0
}

// The seconds of audio a finished capture is taken to hold: what the file
// says when it could be asked, otherwise the time since it appeared.
function heardSeconds(mediaSec, clockSec) {
    return _counts(mediaSec) ? mediaSec : clockSec
}

// How far below its asked length a capture may end and still be whole: a
// tenth, and never less than the witness can be wrong by. The file's own
// length is exact for MP3, Opus and Matroska and an estimate for raw AAC
// (measured 295.4 s for 300.0). The clock since the file appeared runs
// behind the audio by what the server sent in its first burst: the bench
// counter read 0:53 over a 58.3 s file.
var SHORT_SHARE = 0.1
var MEDIA_SLACK_SEC = 10
var CLOCK_SLACK_SEC = 60

// Whether a capture whose time ran out holds far less than was asked for.
// The wall clock alone cannot tell: measured, a station that sent ten
// seconds and then held the socket silent kept a one-minute capture going
// for its whole six-minute cap, and the answer was rc=0 with ten seconds
// in the file. mediaSec is the file's own word and is believed first;
// clockSec, the time since the file appeared, only when the file has none
// (pass NaN for a file that was never seen). With neither, or with no
// asked length to compare with, nothing is called short.
function fallsShort(wantedSec, mediaSec, clockSec) {
    if (!_counts(wantedSec) || wantedSec === 0) return false
    if (_counts(mediaSec)) {
        // A schedule resumed in its last seconds can be shorter than the
        // usual allowance. ffprobe's length is rounded down to whole seconds.
        const slack = wantedSec < 60 ? 1 : MEDIA_SLACK_SEC
        return mediaSec < wantedSec - Math.max(slack, wantedSec * SHORT_SHARE)
    }
    if (_counts(clockSec))
        return clockSec < wantedSec - Math.max(CLOCK_SLACK_SEC, wantedSec * SHORT_SHARE)
    return false
}

// The start time a recording's token and its address file's name carry.
// It is the clock's, but never before the session began and always after
// the recording before it, so within one session the names sort by start
// whatever is done to the clock meanwhile. What is no time at all (not a
// number, negative, not finite) counts as zero and a fraction is cut off.
function startStamp(nowMs, bornMs, lastMs) {
    return Math.max(_wholeMs(nowMs), _wholeMs(bornMs), _wholeMs(lastMs) + 1)
}

// A time as a whole number of milliseconds, and zero for what is none.
function _wholeMs(ms) {
    return (typeof ms === "number" && isFinite(ms) && ms >= 0) ? Math.floor(ms) : 0
}

// The shell line that removes the address files of recordings started before
// beforeMs. A file's name ends in its recording's start time, so which files
// are older is read from the names and does not depend on when the line
// runs: run late, it still takes nothing that was started after it.
// quotedPrefix is the files' common beginning as shQuote gives it. The line
// is empty, and nothing is removed, unless that is a quoted name (a bare *
// would run through whatever folder the shell stands in) and beforeMs is a
// whole number that prints as its digits.
function olderFilesLine(quotedPrefix, beforeMs) {
    if (typeof quotedPrefix !== "string" || quotedPrefix.length < 3
        || quotedPrefix.charAt(0) !== "'" || quotedPrefix.charAt(quotedPrefix.length - 1) !== "'")
        return ""
    // Past 2^53 a number's last digits are not the ones that were meant.
    if (beforeMs !== _wholeMs(beforeMs) || beforeMs > 9007199254740991)
        return ""
    return "for f in " + quotedPrefix + "*; do t=${f##*.}; [ \"$t\" -lt " + beforeMs
           + " ] 2>/dev/null && rm -f \"$f\"; done; "
}

// An HLS playlist describes the audio segments. A station list does not
// identify a single programme to capture. Both config syntaxes are line based.
function canRecordUrl(url) {
    var s = (url || "").toString();
    return /^https?:\/\/[\x20-\x7e\u0080-\uffff]*$/i.test(s)
           && StreamLogic.streamFormat(s) !== "playlist";
}

// The address is staged in an owner-only file; it must never appear on
// the command line of either long-running reader.
function captureConfig(url, hls) {
    if (!hls)
        return 'url = "' + String(url).replace(/\\/g, "\\\\").replace(/"/g, '\\"') + '"';
    return "ffconcat version 1.0\nfile " + PodcastLogic.shQuote(url)
           + "\noption tls_verify 1\noption rw_timeout 30000000"
           + "\noption protocol_whitelist http,https,tcp,tls,crypto\n";
}

function vorbisMount(url) {
    return /^https:\/\/ogg\.theradio\.cc\/?$/i.test(url);
}

// Keep the encoded packets and place each after the preceding packet's
// samples. Vorbis needs its negative first timestamp for decoder preroll.
function packetClock(firstPts) {
    var first = firstPts === "PTS" ? "PTS" : "0";
    return " -bsf:a 'setts=ts=if(N\\,PREV_OUTPTS+"
           + "if(gt(PREV_OUTDURATION\\,0)\\,PREV_OUTDURATION\\,"
           + "if(gt(DURATION\\,0)\\,DURATION\\,max(0\\,PTS-PREV_INPTS)))\\," + first + ")'";
}

function vorbisPacketStream() {
    return "ffmpeg -hide_banner -nostdin -loglevel error -i pipe:0 -map 0:a:0" + packetClock("PTS")
           + " -c:a copy -f ogg -page_duration 20000 -flush_packets 1 pipe:1";
}

// The HLS demuxer needs the original address to resolve relative media
// URLs. Only its local concat descriptor comes from stdin. Feed packets
// at playback rate even if a station delivers several segments at once.
function captureInput(hls, configPath, curlOnly) {
    var cfg = PodcastLogic.shQuote(configPath);
    var ffmpeg = "ffmpeg -hide_banner -nostdin -loglevel error";
    if (hls)
        return ffmpeg
               + " -re -f concat -safe 0 -protocol_whitelist pipe,http,https,tcp,tls,crypto"
               + " -i pipe:0 -map 0:a:0 < " + cfg + " 2>/dev/null";
    var curl = "curl -sS -L --http0.9 -K " + cfg + " -A 'VLC/3.0.20 LibVLC/3.0.20'"
               + " --retry 20 --retry-delay 2 --speed-limit 1 --speed-time 30 --fail";
    return curlOnly ? curl : `${curl} | ${ffmpeg} -i pipe:0`;
}

// Keep the network reader and the recording's muxer on opposite sides of
// a pipe. Stop can then cancel even a blocked HLS segment request while
// the local muxer receives EOF and finishes its file without a signal.
function pipedRecordingCommand(cfg, pidFile, stopFile, token, seconds, wallSec, output, vorbis) {
    var q = PodcastLogic.shQuote;
    var pid = q(pidFile);
    // Publish the reader itself and check for a Stop that arrived before
    // its pid. No station addresses or output names enter this inner shell.
    var start = 'echo $$ > "$1"; [ "$(cat "$2" 2>/dev/null)" != "$3" ] || exit 0; shift 3; exec "$@"';
    // TheRadio.CC can join the live clock several seconds into the first
    // Ogg page. FFmpeg checks -t before its bitstream filters. Copy the
    // corrected packets to the local muxer and apply the limit there.
    var input = vorbis ? `${captureInput(false, cfg, true)} | ${vorbisPacketStream()}`
                       : `${captureInput(true, cfg)} -t ${seconds} -c:a copy -f nut -flush_packets 1 pipe:1`;
    var source = "timeout --foreground --signal=TERM --kill-after=1 " + wallSec + " sh -c " + q(start)
                 + " onair " + pid + " " + q(stopFile) + " " + q(token) + " " + input;
    // The capped Vorbis muxer finishes while curl is still receiving radio.
    // Close that reader even after a successful capture or a silent upstream
    // could hold the recording open. The muxer owns this branch's status.
    var stopReader = `read -r p < ${pid} && [ "/proc/$p/fd/3" -ef ${q(cfg)} ] && kill -KILL "$p" 2>/dev/null`;
    var sink = "ffmpeg -hide_banner -nostdin -loglevel error -f " + (vorbis ? "ogg" : "nut") + " -probesize 2048 -analyzeduration 1"
               + " -i pipe:0 " + (vorbis ? `-t ${seconds} ` : "") + output + "; rc=$?; "
               + (vorbis ? stopReader : `if [ "$rc" -ne 0 ]; then ${stopReader}; fi`) + "; exit \"$rc\"";
    return (vorbis ? "bash -c " : "bash -o pipefail -c ") + q(`${source} | { ${sink}; }`);
}

// The minutes typed into the "Max length" box, read back from the box's own
// text. The box shows "180 min", and from a thousand up KDE writes the number
// grouped: "1,440 min" in English, "1 440 min" in Finnish (measured with
// KI18n). parseInt read both as 1. So every digit counts, whatever stands
// between them, and the unit after them is ignored. A text without a digit
// is `fallback`. Past six digits the rest is dropped; the box has its own
// ceiling to hold the answer to.
function typedMinutes(text, fallback) {
    var digits = (text === null || text === undefined) ? "" : String(text).replace(/\D/g, "");
    if (digits === "") return fallback;
    return parseInt(digits.substring(0, 6), 10);
}

// How long until the next scheduled start that falls before the regular
// check comes round again, in ms; -1 when none does.
//
// schedules: the entries, each with nextRun, the start as ms of the clock.
// nowMs: the clock. withinMs: the regular check's period.
//
// The schedule was looked at every 30 seconds and a start waited for the
// look: a recording set for 18:30 began at 18:30:09.8, and since what is
// recorded is the rest of its window, the file was 290 seconds of 300
// (measured 2026-11-11). A start that falls inside the coming period gets a
// timer of its own, set by this. One that is due already is the regular
// check's to deal with, and one further off is found by a later check, so a
// machine that slept through its timers loses nothing.
//
// What is no list reads as empty, an entry without a readable start is
// passed over, and the answer is a whole number of ms, at least 1.
function startsWithin(schedules, nowMs, withinMs) {
    if (!Array.isArray(schedules)) return -1
    if (typeof withinMs !== "number" || !(withinMs > 0)) return -1
    var nearest = -1
    for (var i = 0; i < schedules.length; i++) {
        var s = schedules[i]
        if (s === null || typeof s !== "object" || typeof s.nextRun !== "number") continue
        var wait = s.nextRun - nowMs
        if (wait > 0 && wait <= withinMs && (nearest < 0 || wait < nearest)) nearest = wait
    }
    return nearest < 0 ? -1 : Math.max(1, Math.ceil(nearest))
}

