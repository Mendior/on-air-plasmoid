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

// No tick comes this late on a machine that is awake: the seconds of such
// a gap were spent asleep, and the capture holds nothing from them.
var SLEPT_AFTER_SEC = 60

// A recording's counter moved on to nowMs, by the clock and not by counting
// ticks: they stand still while the machine sleeps and come late when it is
// busy. seconds is what the counter reads and markMs the moment that was
// exact. Contract: { seconds, markMs, slept }. A clock set back leaves the
// count where it was and measures from the new time on.
function countOn(seconds, markMs, nowMs) {
    if (nowMs < markMs - 1000) return { seconds: seconds, markMs: nowMs, slept: 0 }
    var passed = Math.max(0, Math.round((nowMs - markMs) / 1000))
    return { seconds: seconds + passed, markMs: markMs + passed * 1000,
             slept: passed > SLEPT_AFTER_SEC ? passed : 0 }
}

// Where in the file a moment of the recording's counter is. The file holds
// nothing of what was slept, so each sleep before that moment comes off it,
// and a moment inside a sleep is where the file breaks off. sleeps is a list
// of { from, sec } on the counter.
function placeInFile(atSec, sleeps) {
    var place = atSec
    for (var i = 0; i < sleeps.length; i++)
        if (atSec > sleeps[i].from) place -= Math.min(sleeps[i].sec, atSec - sleeps[i].from)
    return place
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

// A new recording sweeps from sinceMs (the panel's start) up to beforeMs
// (the recording's start). Recovery can go all the way back to zero once
// it has the track lists. A file's name ends in its start time, so which files
// are older is read from the names and does not depend on when the line
// runs: run late, it still takes nothing that was started after it.
// quotedPrefix is the files' common beginning as shQuote gives it. The line
// is empty, and nothing is removed, unless that is a quoted name (a bare *
// would run through whatever folder the shell stands in) and both times
// are whole numbers that print as their digits.
function olderFilesLine(quotedPrefix, beforeMs, sinceMs, folderPrefix) {
    if (typeof quotedPrefix !== "string" || quotedPrefix.length < 3
        || quotedPrefix.charAt(0) !== "'" || quotedPrefix.charAt(quotedPrefix.length - 1) !== "'")
        return ""
    // Past 2^53 a number's last digits are not the ones that were meant.
    if (sinceMs === undefined) sinceMs = 0
    if (beforeMs !== _wholeMs(beforeMs) || beforeMs > 9007199254740991
        || sinceMs !== _wholeMs(sinceMs) || sinceMs > 9007199254740991)
        return ""
    // Another widget can hold the folder lock and still be looking for a
    // writer. Leave its list until it has taken the recording. Addresses
    // can go even when the folder is busy.
    const keepList = folderPrefix
        ? `case $f in ${quotedPrefix}tracks-*) d=${PodcastLogic.shQuote(folderPrefix)}"\${f##*-}"; `
          + "if [ -d \"$d\" ] && [ ! -L \"$d\" ]; then flock -n -E 75 9 2>/dev/null 9<\"$d\"; "
          + "[ $? != 75 ] || continue; fi;; esac; "
        : ""
    return "for f in " + quotedPrefix + "*; do t=${f##*.}; [ \"$t\" -lt " + beforeMs
           + " ] 2>/dev/null && [ \"$t\" -ge " + sinceMs + " ] || continue; "
           + keepList + "rm -f \"$f\"; done; "
}

// Another widget's folder is taken once its start and its last write are this old.
var FOREIGN_AGE_MS = 86400000

// A recording cut off with the power has the header it was begun with: the
// three hours of the cap, or no length at all. mend writes the audio into a
// new file beside it, which replaces the old only when every byte of audio
// came over (pk) and, for Matroska and MP3, the old header was wrong (len),
// so a finished file or an MP3 at one rate is left as it was. A WAV's sizes
// stay unset whatever length is read off it, and FLAC is flacfinish's.
function _mendLines(finisher) {
    return "pk() { timeout 600 ffmpeg -nostdin -v error -i \"$1\" -map 0:a:0 -c copy -f hash -hash md5 - </dev/null 2>/dev/null; }; "
        + "len() { timeout 60 ffprobe -v error -show_entries format=duration -of csv=p=0 \"$1\" 2>/dev/null; }; "
        + "mend() { case $e in "
        + "flac|ogg|oga) timeout 900 nice -n 10 python3 " + PodcastLogic.shQuote(finisher || "")
        + " --cut-short \"$a\" </dev/null >/dev/null 2>&1;; "
        + "mka|wav|mp3) x=$d/fixed.$e; r=; [ $e != wav ] || r='-rf64 auto'; "
        + "h=$(pk \"$a\") && [ -n \"$h\" ] "
        + "&& timeout 600 nice -n 10 ffmpeg -nostdin -v error -i \"$a\" -map 0:a:0 -c copy $r \"$x\" </dev/null >/dev/null 2>&1 "
        + "&& [ -s \"$x\" ] && [ \"$(pk \"$x\")\" = \"$h\" ] "
        + "&& awk -v o=\"$(len \"$a\")\" -v n=\"$(len \"$x\")\" -v e=$e "
        + "'BEGIN { exit !(n + 0 > 0 && (e == \"wav\" || o - n > 1 || n - o > 1)) }' "
        + "&& touch -r \"$a\" \"$x\" && sync \"$x\" && mv -f \"$x\" \"$a\"; "
        + "rm -f \"$x\";; esac; }; "
}

// The shell lines a panel's start runs for recordings it never finished:
// Plasma ended while they ran, and their audio is still in the hidden folders
// .onair-<id>-<number>.<start ms>. Only sessions before beforeMs are looked at.
// Each recording gets the name its capture wrote beside the folder, or one made
// from its start time, with " (2)", " (3)" and so on when that is taken, as a
// saved song does, and its track list goes along. No file the user sees is
// overwritten and no audio is lost. A folder is left alone while a process
// still names it, which the capture shell and its ffmpeg both do from first to
// last. A widget removed from the panel and added again has a new number, so
// other numbers' folders are taken too, once they are this user's and a day
// old. "" when an input cannot be trusted in a command.
function recoverLine(folder, urlBase, id, beforeMs, finisher) {
    if (typeof folder !== "string" || folder.charAt(0) !== "/"
        || typeof urlBase !== "string" || urlBase.charAt(0) !== "/"
        || typeof id !== "string" || !/^\d+$/.test(id)
        || beforeMs !== _wholeMs(beforeMs) || beforeMs > 9007199254740991)
        return ""
    var q = PodcastLogic.shQuote
    return "m=" + q(folder) + "; u=" + q(urlBase) + "; w=" + q(id) + "; "
        + _mendLines(finisher)
        + "for d in \"$m\"/.onair-*; do [ -d \"$d\" ] && [ ! -L \"$d\" ] || continue; "
        + "j=${d##*/.onair-}; o=${j%%-*}; k=${j#*-}; case $o in ''|*[!0-9]*) continue;; esac; "
        + "case $k in *[!0-9.]*|*.*.*|.*|*.) continue;; *.*) ;; *) continue;; esac; "
        + "ms=${k#*.}; [ \"$ms\" -lt " + beforeMs + " ] 2>/dev/null || continue; "
        // Another number's folder is taken only when everything in it is this
        // user's, and a day has passed since its start and its last write.
        + "if [ \"$o\" != \"$w\" ]; then [ \"$ms\" -lt " + (beforeMs - FOREIGN_AGE_MS) + " ] 2>/dev/null || continue; "
        + "j=$(find \"$d\" ! -user \"$(id -u)\" 2>&1 && find \"$d\" -mindepth 1 -mmin -1440 2>&1) "
        + "&& [ -z \"$j\" ] || continue; fi; "
        // One start at a time works a folder. Without flock a widget still
        // takes its own.
        + "( flock -n -E 75 9 2>/dev/null; r=$?; [ $r != 75 ] && { [ $r = 0 ] || [ \"$o\" = \"$w\" ]; } && [ -d \"$d\" ] || exit 0; "
        // Five seconds for a writer the start has just ended. The pattern goes
        // in on stdin, or grep would find it in its own command line. Another
        // number's writer is not waited for.
        + "i=0; while printf %s \"${d##*/}/\" | grep -qsFf - /proc/[0-9]*/cmdline; do "
        + "[ \"$o\" = \"$w\" ] && [ $i -lt 25 ] || exit 0; i=$((i+1)); sleep 0.2; done; [ -d \"$d\" ] || exit 0; "
        // A name without its newline was cut off while it was written.
        + "b=; [ -f \"$d.name\" ] && [ ! -L \"$d.name\" ] && IFS= read -r b < \"$d.name\" || b=; "
        + "case $b in */*) b=;; 'REC '?*) ;; *) b=;; esac; "
        + "[ -n \"$b\" ] || { s=${ms%???}; b=" + q("REC " + sanitizeStationName("") + " ")
        + "\"$(date -d \"@$s\" '+%Y-%m-%d %H.%M.%S').${ms#\"$s\"}-$o\"; }; "
        + "t=${u%-*}-$o-tracks-$k; [ -s \"$t\" ] || t=$d/audio.tracks.txt; "
        + "rm -f \"$d\"/fixed.* \"$d\"/.onair-flac-*.part; "
        + "for a in \"$d\"/audio.*; do case $a in *.tracks.txt) continue;; esac; "
        + "[ -f \"$a\" ] && [ ! -L \"$a\" ] && [ -s \"$a\" ] || continue; "
        // Keep the list beside its audio so another restart, even a reboot
        // during the rewrite, can find both in the same folder.
        + "mv -nT \"$t\" \"$d/audio.tracks.txt\" 2>/dev/null; [ -s \"$t\" ] || t=$d/audio.tracks.txt; "
        + "e=${a##*.}; mend; n=1; while [ $n -le 1000 ]; do c=$m/$b; [ $n -eq 1 ] || c=\"$c ($n)\"; "
        + "if ! { [ -e \"$c.$e\" ] || [ -L \"$c.$e\" ] || [ -e \"$c.tracks.txt\" ] || [ -L \"$c.tracks.txt\" ]; }; then "
        + "mv -nT \"$a\" \"$c.$e\" 2>/dev/null; "
        + "[ -e \"$a\" ] || { [ -s \"$t\" ] && mv -nT \"$t\" \"$c.tracks.txt\" 2>/dev/null; break; }; "
        // Not moved and nothing there either: another name will not help.
        + "[ -e \"$c.$e\" ] || break; fi; n=$((n+1)); done; done; "
        + "rmdir \"$d\" 2>/dev/null && rm -f \"$d.name\"; ) 9<\"$d\"; done; "
}

// Where a capture writes and how: { ext, args, copy, narrow }. A stream copy
// is first tried in the container its address ends in: a right ending stays
// out of Matroska whatever a wrong directory row says. A wrong ending is
// refused before the first byte (of ten stations tried, AAC behind .mp3 and
// the like, all ten were), and a `narrow` first go then gets another: `again`
// takes Matroska, or encodes when MP3 was asked for.
function capturePlan(url, label, format, again) {
    var ending = StreamLogic.streamFormat(url, true)
    var ext = "mka", args = "-c copy"
    if (format === "wav") {
        ext = "wav"
        args = "-c:a pcm_s16le"
    } else if (format === "mp3") {
        ext = "mp3"
        // Left as it is where anything calls it MP3, or nothing says what it
        // is: encoding MP3 again only loses quality.
        var named = StreamLogic.namedCodec(label)
        if (again || !(ending === "mp3" || named === "mp3" || (named === "" && ending === "unknown")))
            args = "-c:a libmp3lame -q:a 0"
    } else if (!again && /^(mp3|aac|ogg|opus|flac)$/.test(ending)) {
        ext = ending
        // The Opus muxer takes Vorbis and FLAC as well; its filter does not.
        if (ending === "opus") args += " -bsf:a opus_metadata"
    }
    var copy = args.indexOf("-c copy") === 0
    return { ext: ext, args: args, copy: copy, narrow: copy && ext !== "mka" }
}

// The command that joins a FLAC recording into one stream with a length
// (flacfinish.py), or "" for a file that cannot hold one. A station that
// starts an Ogg stream for every song leaves them all in the file.
function finishCommand(helper, file) {
    if (!/\.(flac|ogg|oga)$/i.test(file)) return ""
    return ": REC_FINISH; nice -n 10 python3 " + PodcastLogic.shQuote(helper) + " " + PodcastLogic.shQuote(file)
}

// Whether a capture ended with nothing because its container would not take
// the stream: ffmpeg then says it could not write the header. Whatever else
// leaves no file (a dead station, a lapsed certificate) says no such thing,
// and another container cures none of it.
function refusedContainer(answer, errors) {
    return String(answer || "").indexOf("__REC_EMPTY__") !== -1
           && /Could not write header|incorrect codec parameters|[Bb]itstream filter/.test(String(errors || ""))
}

// Whether what is coming is FLAC, by any sign the widget has of it. The kind
// a start read off the stream's own bytes (KindLogic) is believed first,
// then the saved row's codec. A lossy codec the row or the ending names
// outranks the word "flac" in an address.
function isLossless(url, label, kind) {
    if (kind) return kind === "flac" || kind === "ogg-flac"
    if (/flac/i.test(label || "")) return true
    if (/aac|mp3|mpeg|opus|vorbis/i.test(label || "")
        || /^(aac|mp3|opus)$/.test(StreamLogic.streamFormat(url, true))) return false
    return /flac/i.test(url)
}

// What the free-space check asks for, KiB per minute written. Compressed
// radio and an MP3 encode run about 2 MiB, CD sound 7 as FLAC and 10 as WAV.
// FLAC asks what the pause buffer measured off this station (measuredKiB),
// and 8 MiB a minute without that. A 192 kHz stream writes four times CD
// sound, and which of the two is coming is not known before the first byte.
// Asking for the larger would turn an hour that takes 0.4 GiB away from a
// disk with 2 GiB free, while a disk that does fill up keeps what was
// recorded until then.
function needKiBPerMinute(ext, lossless, measuredKiB) {
    if (ext === "wav") return 10240
    if (ext !== "flac" && (!lossless || ext === "mp3")) return 2048
    return measuredKiB > 0 ? Math.ceil(measuredKiB) : 8192
}

// An HLS playlist describes the audio segments. A station list does not
// identify a single programme to capture. Both config syntaxes are line based.
function canRecordUrl(url) {
    return canRecordStation(url) && StreamLogic.streamFormat((url || "").toString()) !== "playlist";
}

// What the recorder may be asked for: a .pls or .m3u too, which it opens
// first and records the stream inside, as the player does.
function canRecordStation(url) {
    return /^https?:\/\/[\x20-\x7e\u0080-\uffff]*$/i.test((url || "").toString());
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

// FFmpeg plays the first quality a master playlist lists and downloads the
// rest beside it. hlsvariant.py names the best one instead and becomes the
// reader in the same process, so a Stop still finds it on fd 3. Without
// Python the reader takes the list as it is.
function _bestQuality() {
    var helper = decodeURIComponent(Qt.resolvedUrl("hlsvariant.py").toString().substring(7));
    var choose = 'command -v python3 >/dev/null 2>&1 && exec python3 -I "$0" "$@"; exec "$@"';
    return "sh -c " + PodcastLogic.shQuote(choose) + " " + PodcastLogic.shQuote(helper) + " ";
}

// At the playing clock a reader asks for a segment just as the one before
// runs out. RDS sends a new list only every nine seconds, and FFmpeg 8 makes
// up for a wait at a twentieth of a second per second: the reader fell off
// the end of the list and half of a recording was missing. It may take what
// a list holds and catch up at once. Past thirty seconds the clock holds it
// again, or a finished list would come down whole. FFmpeg before 8 lacks the
// second word and makes up for a wait on its own.
var READ_AHEAD = "-readrate_initial_burst 30 -readrate_catchup 100"

// Sets $ahead for the reader below.
function readAheadCheck() {
    return `ahead=; if ffmpeg ${READ_AHEAD} -version >/dev/null 2>&1; then ahead="${READ_AHEAD}"; fi; `;
}

// A station starts its clock over at an ad break, forwards or back, and a
// recording went by the new stamps: the reader slept a jump ahead out and its
// -t counted it, and a jump back pressed what followed into one instant. Past
// JUMP_SEC the reader now drops the stamp, and its -re and -t go by what it
// estimates. The filter gets every dropped stamp as the same value, which is
// how it knows them, and writes each such packet right after the one before.
// The step is counted in samples: 1024 at 44.1 kHz are 2089.8 of the
// station's ticks, and adding 2089 each time lost 1.4 s in an hour.
var JUMP_SEC = 10
function jumpArgs() {
    const step = `if(gt(PREV_OUTDURATION\\,0)\\,PREV_OUTDURATION\\,DURATION)`;
    return `-dts_error_threshold ${JUMP_SEC} -bsf:a 'setts=ts=if(eq(N\\,0)\\,PTS\\,`
           + `if(min(between(PTS-PREV_INPTS\\,-1/TB\\,${JUMP_SEC}/TB)\\,`
           + `not(min(eq(PTS\\,PREV_INPTS)\\,eq(NEXT_PTS\\,PTS))))\\,PREV_OUTPTS+PTS-PREV_INPTS\\,`
           + `if(gt(SR\\,0)\\,round((round(PREV_OUTPTS*TB*SR)+round(${step}*TB*SR))/SR/TB)\\,`
           + `PREV_OUTPTS+${step})))'`;
}
// Sets $jumps for the reader below. An FFmpeg that cannot do this reads as before.
function jumpCheck() {
    return `jumps=; if ffmpeg -v quiet -f lavfi -i anullsrc -frames:a 2 -c:a pcm_s16le ${jumpArgs()}`
           + ` -f null - </dev/null >/dev/null 2>&1; then jumps=1; fi; `;
}

// The HLS demuxer needs the original address to resolve relative media
// URLs. Only its local concat descriptor comes from stdin.
function captureInput(hls, configPath, curlOnly) {
    var cfg = PodcastLogic.shQuote(configPath);
    var ffmpeg = "ffmpeg -hide_banner -nostdin -loglevel error";
    if (hls)
        return _bestQuality() + ffmpeg
               + " -re $ahead"
               + " -f concat -safe 0 -protocol_whitelist pipe,http,https,tcp,tls,crypto"
               + " -i pipe:0 -map 0:a:0 < " + cfg + " 2>/dev/null";
    var curl = "curl -sS -L --http0.9 -K " + cfg + " -A 'VLC/3.0.20 LibVLC/3.0.20'"
               + " --retry 20 --retry-delay 2 --speed-limit 1 --speed-time 30 --fail";
    return curlOnly ? curl : `${curl} | ${ffmpeg} -i pipe:0`;
}

// The reader holds this recording's config on fd 3. A stale PID alone
// must never be enough to signal a process.
function stopReaderCommand(pidFile, cfg, force) {
    var q = PodcastLogic.shQuote;
    return `reader=$(cat ${q(pidFile)} 2>/dev/null); [ -n "$reader" ]`
           + ` && [ "/proc/$reader/fd/3" -ef ${q(cfg)} ] && kill -${force ? "KILL" : "TERM"} "$reader" 2>/dev/null`;
}

// Keep the network reader and the recording's muxer on opposite sides of
// a pipe. Stop can then cancel even a blocked HLS segment request while
// the local muxer receives EOF and finishes its file without a signal.
function recordedInputCommand(pidFile, stopFile, token, wallSec, input) {
    var q = PodcastLogic.shQuote;
    var pid = q(pidFile);
    // Publish the reader itself and check for a Stop that arrived before
    // its pid. No station addresses or output names enter this inner shell.
    var start = 'echo $$ > "$1"; [ "$(cat "$2" 2>/dev/null)" != "$3" ] || exit 0; shift 3; exec "$@"';
    return ` timeout --foreground --signal=TERM --kill-after=1 ${wallSec} sh -c ${q(start)}`
           + ` onair ${pid} ${q(stopFile)} ${q(token)} ${input}`;
}

// A programme's front door is asked for one byte before the capture is
// trusted to it. The door answers in a second or two or not at all; the
// capture's own retries and waits are minutes, out of the programme. The
// reader is published and held to the stop mark like the capture's, so
// Stop ends it too, and it is let go as soon as the byte is in. cfg is the
// recording's own address file, ask the curl config naming the door.
var DOOR_ASK_SEC = 8
function doorAskCommand(pidFile, stopFile, token, cfg, ask) {
    var curl = "curl -N -sS -L --http0.9 -K " + PodcastLogic.shQuote(ask)
               + " -A 'VLC/3.0.20 LibVLC/3.0.20' --fail --connect-timeout 5"
    return "[ \"$(" + recordedInputCommand(pidFile, stopFile, token, DOOR_ASK_SEC, curl)
           + " 2>/dev/null | { head -c 1 | wc -c; " + stopReaderCommand(pidFile, cfg) + "; })\" -gt 0 ] 2>/dev/null"
}

// Whether a front door has failed its programme: nothing came of the go, or
// only its first seconds. The saved address then takes over at once. A stop,
// a missing tool or a full disk says nothing about the door.
var DOOR_MIN_SEC = 5
function doorFailed(answer, stopAsked, ok, failedFast, heardSec) {
    if (stopAsked || ok || /__NO_FFMPEG__|__NO_CURL__|__REC_NOSPACE__|__REC_KEPT__/.test(String(answer || "")))
        return false
    return !!failedFast || (_counts(heardSec) && heardSec < DOOR_MIN_SEC)
}

function pipedRecordingCommand(cfg, pidFile, stopFile, token, seconds, wallSec, output, vorbis) {
    var q = PodcastLogic.shQuote;
    // TheRadio.CC can join the live clock several seconds into the first
    // Ogg page. FFmpeg checks -t before its bitstream filters. Copy the
    // corrected packets to the local muxer and apply the limit there.
    var input = vorbis ? `${captureInput(false, cfg, true)} | ${vorbisPacketStream()}`
                       : `${captureInput(true, cfg)} \${jumps:+${jumpArgs()}} -t ${seconds} -c:a copy -f nut -flush_packets 1 pipe:1`;
    var source = (vorbis ? "" : jumpCheck()) + recordedInputCommand(pidFile, stopFile, token, wallSec, input);
    // The capped Vorbis muxer finishes while curl is still receiving radio.
    // Close that reader even after a successful capture or a silent upstream
    // could hold the recording open. The muxer owns this branch's status.
    var stopReader = stopReaderCommand(pidFile, cfg, true);
    // A codec FFmpeg cannot time gives the reader no clock after a jump, and
    // its -t never comes. The copier stops a second later, and says so when
    // the reader is still sending. Its -t is on the input: on the output it
    // would be the length in the header of a file that never got finished.
    var full = `if [ "$rc" -eq 0 ] && [ "$(timeout 10 head -c 1 | wc -c)" -gt 0 ]; then echo __REC_FULL__; ${stopReader}; fi; `;
    var sink = "ffmpeg -hide_banner -nostdin -loglevel error -f " + (vorbis ? "ogg" : "nut") + " -probesize 2048 -analyzeduration 1"
               + (vorbis ? "" : ` -t ${seconds + 1}`)
               + " -i pipe:0 " + (vorbis ? `-t ${seconds} ` : "") + output + "; rc=$?; "
               + (vorbis ? stopReader : `${full}if [ "$rc" -ne 0 ]; then ${stopReader}; fi`) + "; exit \"$rc\"";
    return (vorbis ? "bash -c " : "bash -o pipefail -c ") + q(`${vorbis ? "" : readAheadCheck()}${source} | { ${sink}; }`);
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

// Whether what is starting is the station the instant recording is capturing.
// The same station comes back at other addresses (a better mount, a front
// door, a recovery), so besides the very address being recorded, one opened
// under the recording's home, the address the list knows the station by, is
// it too. Only a stream can be: a chime or a file of one's own has no station
// behind it. With nothing being recorded yet there is no home to go by.
function sameStation(recUrl, recHome, url, home) {
    var to = String(url || "");
    if (!recUrl || !/^https?:\/\//i.test(to)) return false;
    return to === recUrl || (!!home && home === recHome);
}
