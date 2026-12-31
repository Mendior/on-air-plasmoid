/*
 *  SPDX-FileCopyrightText: 2026 Egon Greenberg
 *
 *  SPDX-License-Identifier: LGPL-2.0-or-later
 */
// The arithmetic of pausing live radio. A background ffmpeg keeps copying
// the stream into a growing local file; the player either drinks from the
// live stream or from a position inside that file. Everything here is the
// judgment layer for that: how far behind live a position is, where a seek
// may land, how much disk a buffer is allowed to eat. Pure functions —
// they exist before the engine does, so the engine can be built against
// tested ground instead of the other way around.
.pragma library
.import "StreamLogic.js" as StreamLogic
.import "PodcastLogic.js" as PodcastLogic
.import "RecLogic.js" as RecLogic

// The buffer and the recorder use the same input.
function canTimeshift(url) {
    return RecLogic.canRecordUrl(url);
}

// A live HLS reader needs the AAC headers from the very first packet.
// Matroska finalizes them when the writer closes, too late for HE-AAC.
// NUT keeps the packets readable while the file grows. For other streams
// a known codec takes precedence over a guess from the address (issue #11).
function relayExtension(url, oggFamily) {
    var fmt = StreamLogic.streamFormat(url, true);
    if (fmt === "hls") return "nut";
    if (oggFamily !== undefined) return oggFamily ? "ogg" : "mka";
    return (fmt === "ogg" || fmt === "opus" || fmt === "flac") ? "ogg" : "mka";
}

// Each mix has two Ogg FLAC streams. Only the one ending in "m" carries
// the title and sleeve. A plain mount with a listener's query stays private.
function radioParadiseTitleUrl(url) {
    var address = /^https?:\/\/stream\.radioparadise\.com(\/.*)$/i.exec(url);
    if (!address) return "";
    var mount = /^\/(?:(?:mellow|rock|global)-)?flac(m(?:[?#].*)?)?$/.exec(address[1]);
    if (!mount) return "";
    return mount[1] ? String(url) : String(url) + "m";
}

// Where a relayed Ogg stream's titles are read. Its comment tags sit in the
// buffer file, and reading them there opens no second connection. A stream
// can be in an Ogg shell and still have none: a plain FLAC station the
// rescue or an audition's label sent through the relay keeps its titles in
// ICY (measured 2026-11-11 on two such stations: titles straight off the
// socket, none in 25 s through the relay). So a buffer that came back empty
// a few times running hands the question to the ICY reader, instead of the
// buffer and not beside it, until ICY itself says it has none.
// Radio Paradise publishes the title outside the Ogg stream from the start.
// An explicit ICY refusal always sends the reader back to the buffer.
var BUFFER_TITLE_MISSES = 3;
function titleRoad(misses, icyRefused, url) {
    return icyRefused !== true && (misses >= BUFFER_TITLE_MISSES || radioParadiseTitleUrl(url)) ? "icy" : "buffer";
}

// The buffer always copies, never re-encodes — it runs in the background
// for as long as the radio plays, so its CPU cost has to stay near zero.
// Judged strictly on the extension: a fuzzy "probably mp3" written into a
// .mp3 shell breaks the moment the codec is anything else; unknown codecs
// go into mka, which holds anything.
function bufferExtension(url) {
    var extMap = { "mp3": "mp3", "aac": "aac", "ogg": "ogg", "opus": "opus", "flac": "flac", "hls": "nut" };
    return extMap[StreamLogic.streamFormat(url, true)] || "mka";
}

// How far behind the live edge a playback position is. Wall time since the
// capture began is all the buffer can possibly hold; the player's position
// inside the file is how much of it has been spent.
function behindLiveMs(captureStartMs, nowMs, playPosMs) {
    var behind = (nowMs - captureStartMs) - playPosMs;
    return behind > 0 ? behind : 0;
}

// "Live" is a band, not a point — a file reader always trails the writer
// by a moment, and a chip that flickers between live and behind on every
// position event would be worse than none.
function isAtLiveEdge(behindMs, thresholdMs) {
    return behindMs <= thresholdMs;
}

// Where a seek may actually land: never before the buffer's start, never
// into the file's unfinished tail. The writer is mid-frame at the very
// end — a player sent there stalls or spits decoder errors, so the last
// edgeGuardMs stays out of reach.
function clampSeekMs(targetPosMs, capturedMs, edgeGuardMs) {
    var ceiling = capturedMs - edgeGuardMs;
    if (ceiling < 0) ceiling = 0;
    if (targetPosMs < 0) return 0;
    if (targetPosMs > ceiling) return ceiling;
    return targetPosMs;
}

// What the writer's disk pre-flight demands, in KiB. A station whose
// earlier buffer showed what it writes is judged by that: a 192 kHz FLAC
// runs 36-40 MB a minute. An unknown one keeps two honest rates: plain
// compressed radio runs ≈2 MiB per minute (the recorder's measured
// estimate), FLAC about 135 KB/s, measured live 2026-08-05, near 8 MiB per
// minute. The old flat 2 MiB figure let a four-hour FLAC arm start with a
// quarter of the disk it was actually going to eat. An Ogg relay may hold
// either: it is let in at the compressed rate, and the writer is told
// whether there is room for FLAC (buildBufferCommands).
function bufferNeedKiB(windowMin, lossless, kibPerMin) {
    var rate = kibPerMin > 0 ? kibPerMin : (lossless ? 8192 : 2048);
    return Math.max(1, Math.floor(windowMin)) * Math.ceil(rate);
}

// What the disk keeps free: 500 MiB. A buffer is not started under it,
// and the writer's guard ends one before the disk gets there. The largest
// possible rate is not asked for up front; the guard watches instead.
var LOW_DISK_KIB = 512000;

function preflightKiB(windowMin, lossless, kibPerMin) {
    return Math.max(LOW_DISK_KIB, bufferNeedKiB(windowMin, lossless, kibPerMin));
}

// What a writer wrote per minute, in KiB, from the bytes its exit reports.
// 0 after less than a minute: a server's opening burst would read as the
// station's rate.
function writtenKiBPerMinute(bytes, ms) {
    if (!(bytes > 0) || !(ms >= 60000)) return 0;
    return Math.ceil(bytes / 1024 / (ms / 60000));
}

// True in the shell when the disk has less than needKiB left; $avail is
// spaceCheck's. What the buffer being replaced holds counts as free: its
// stop takes it off the disk a second later, so at the hour's end a nearly
// full disk refused the next one for no reason.
function _tooTight(needKiB, retiring) {
    var q = PodcastLogic.shQuote;
    var need = Math.floor(needKiB);
    var tight = "[ -n \"$avail\" ] && [ \"$avail\" -lt " + need + " ] 2>/dev/null";
    if (retiring && retiring.length)
        tight += " && [ $((avail + $(du -skc -- " + retiring.map(q).join(" ")
                 + " 2>/dev/null | awk 'END{print $1+0}'))) -lt " + need + " ] 2>/dev/null";
    return tight;
}

// The pre-flight of a writer.
function spaceCheck(dirPath, needKiB, retiring) {
    return "avail=$(df -Pk " + PodcastLogic.shQuote(dirPath) + " 2>/dev/null | awk 'NR==2{print $4}'); "
           + "if " + _tooTight(needKiB, retiring) + "; then cln; echo __TS_NOSPACE__; exit 0; fi; ";
}

// The floor under a running writer. args go to tsguard.sh's watch after the
// pids; the guard leaves a note beside the buffer when it ends the writer,
// and report turns the note into a line of the writer's answer.
function diskFloor(dirPath, outPath, floorKiB) {
    if (!(floorKiB > 0)) return { args: "", report: "" };
    var q = PodcastLogic.shQuote, note = q(outPath + ".low");
    return { args: " 5 " + q(dirPath) + " " + Math.floor(floorKiB) + " " + note,
             report: "if [ -e " + note + " ]; then rm -f " + note + "; echo __TS_LOW_DISK__; fi; " };
}

// Coming back to the broadcast, the title and the sleeve on screen are
// still the best guess about what is on air: after a short pause it is the
// same song. They stay until live says otherwise — its first title either
// agrees, and nothing blinks, or replaces them. Without this the restart
// wiped both and the listener looked at an empty sleeve until the first
// title came in and the cover was found again. After a press of Live the
// keep is bounded: a station that never sends a title must not wear the
// old one for good. A listener who pressed stop in the meantime gets a
// clean header.
// Contract: true only while the listener still wants sound, a return was
// noted (returnAtMs > 0) and no more than SLEEVE_KEEP_MS have passed.
var SLEEVE_KEEP_MS = 15000;

function sleeveKept(returnAtMs, nowMs, wantsPlaying) {
    if (wantsPlaying !== true || !(returnAtMs > 0)) return false;
    var since = nowMs - returnAtMs;
    return since >= 0 && since <= SLEEVE_KEEP_MS;
}

// What the pause button means while a buffer runs: remember where the
// listener stopped drinking, let the file keep growing, come back to the
// exact same sentence. The return is the file position to resume at —
// clamped like any other seek, because a pause can outlive the buffer
// cap and the start of the file may have been trimmed away by then.
function resumePositionMs(pausedAtPosMs, capturedMs, edgeGuardMs) {
    return clampSeekMs(pausedAtPosMs, capturedMs, edgeGuardMs);
}

// Where the reader stood when the player said the single file had ended.
// The player's position is that place as long as it lies inside what was
// captured. On a Matroska buffer it does not: the header is written with
// the whole window as the file's length, and a reader that runs into the
// unfinished end is reported at that length. Measured 2026-11-12 with a
// five-minute window and a pause of four seconds: the end came 3.6 s after
// Play, the position read 300000 ms with 22 s captured, and the listener
// was put back on the broadcast. For that end the engine keeps the last
// place it saw the reader at.
// Contract: posMs when it is a number from 0 to capturedMs; else heardMs
// when it is a number from 0 up; else -1, a reader nobody can place.
function endPlaceMs(posMs, capturedMs, heardMs) {
    if (typeof posMs === "number" && typeof capturedMs === "number" && posMs >= 0 && posMs <= capturedMs) return posMs;
    return (typeof heardMs === "number" && heardMs >= 0 && isFinite(heardMs)) ? heardMs : -1;
}

// How far behind its writer the single file's reader is put when the file
// is opened. Nearer than that it runs into the file's unfinished end, is
// reopened a little further back, and runs into it again. Measured
// 2026-11-12 on a Matroska buffer after a pause of four seconds: the reader
// started 7.8 s behind the writer and met the end four times in 21 s, each
// time with about a second heard twice (at 7.8, 8.6, 9.2 and 10.4 s
// behind), and from 10.4 s on it played without a break. The sliding buffer
// opens this far short of its newest segment for the same reason, and the
// number is the same one (SlideLogic.OPEN_GAP_MS).
var OPEN_GAP_MS = 12000;

// Where the single file is opened: the place asked for, moved back until it
// is gapMs behind what was captured, and never before the file's start. A
// place that far behind already stays as it is: a park is three seconds
// behind the writer, so a pause of nine or more resumes where it was pressed.
// Contract: min(placeMs, capturedMs - gapMs), and 0 when that is below 0.
// A placeMs that is no number from 0 up reads as 0. With a capturedMs or a
// gapMs that is no number, or a gap below 0, there is nothing to measure
// against and the place stays where it was.
function openPlaceMs(placeMs, capturedMs, gapMs) {
    var place = (typeof placeMs === "number" && isFinite(placeMs) && placeMs > 0) ? placeMs : 0;
    if (typeof capturedMs !== "number" || !isFinite(capturedMs)) return place;
    if (typeof gapMs !== "number" || !isFinite(gapMs) || gapMs < 0) return place;
    return Math.max(0, Math.min(place, capturedMs - gapMs));
}

// Curl reads the station using the recorder's VLC agent, retry and stall
// limits. The address stays in a 0600 config file until the writer exits.
// An Ogg/FLAC broadcast keeps its own pages. Other inputs pass through
// FFmpeg, which copies and flushes packets as they arrive. Without the
// flush the growing file was still empty six seconds into playback.
function buildBufferCommands(o) {
    var q = PodcastLogic.shQuote;
    var hls = StreamLogic.streamFormat(o.url, true) === "hls";
    var cfgLine = RecLogic.captureConfig(o.url, hls);
    // mkdir lives HERE, not only in the run command — the config write is
    // the first thing to touch the directory, and without it the very
    // first arm on a machine failed before the writer ever existed. The
    // find sweep clears leftovers of crashed sessions. The longest writer
    // runs thirteen hours, and stopping one reads its url and pid files,
    // so nothing younger than fifteen goes.
    var writeUrl = ": TS_URL; umask 077; mkdir -p " + q(o.dirPath) + " 2>/dev/null; "
        + "find " + q(o.dirPath) + " -maxdepth 1 -type f -mmin +900 -delete 2>/dev/null; "
        + "printf '%s' " + q(cfgLine)
        + " > " + q(o.cfgPath)
        + " && echo __TS_URL_OK__ || echo __TS_URL_FAIL__; true # " + o.seq;
    var windowSec = Math.max(60, Math.floor(o.windowSec));
    var wallSec = windowSec + Math.max(300, Math.ceil(windowSec * 0.10));
    // Intense sends a short Ogg/FLAC introduction, then joins its live
    // clock. Qt plays the jump as silence. Timestamp the copied packets
    // by their sample durations; the encoded audio stays untouched.
    var ogg = String(o.outPath).endsWith(".ogg");
    var vorbis = ogg && RecLogic.vorbisMount(o.url);
    // curl's later word wins. A station nothing has come from is asked once, as the direct road asks it.
    var once = o.once ? " --retry 0" : "";
    var writer, flacRoom = "";
    if (ogg && !vorbis && !hls) {
        // Only the station's first page says whether this is FLAC, so the
        // writer that reads the page is told here when there is no room for
        // it. A station measured before was asked for by what it wrote.
        if (!o.measured)
            flacRoom = "if " + _tooTight(bufferNeedKiB(windowSec / 60, true), o.retiring)
                + "; then export ONAIR_NO_FLAC_ROOM=1; fi; ";
        // A new lossless format needs its own STREAMINFO page. FFmpeg can
        // copy the next frames while repeating the previous chain's format.
        const intense = o.url === "http://secure.live-streams.nl/flac.ogg" || o.url === "https://secure.live-streams.nl/flac.ogg";
        const helper = decodeURIComponent(Qt.resolvedUrl("flacbuffer.py").toString().substring(7));
        writer = `python3 ${q(helper)} ${windowSec} ${q(o.outPath)}`
            + (intense ? RecLogic.packetClock("0") : "") + " " + RecLogic.captureInput(false, o.cfgPath, true) + once;
    } else {
        writer = RecLogic.captureInput(hls, o.cfgPath, vorbis);
        if (vorbis) {
            // curl gathers a pipe's worth before it passes anything on.
            writer += " --no-buffer" + once;
            // FFmpeg applies -t before output bitstream filters. Start the
            // window on the corrected Ogg timeline or a station clock jump
            // cuts it short even after the packets sound continuous.
            writer = `exec 4< <(${writer}); reader=$!; ${RecLogic.vorbisPacketStream()}`
                + " <&4 | { ffmpeg -hide_banner -nostdin -loglevel error -f ogg -probesize 2048 -analyzeduration 1 -i pipe:0";
        }
        // Short pages for the Vorbis mount too: FFmpeg holds one back.
        writer += ` -c copy ${vorbis ? "-page_duration 20000 " : ""}-flush_packets 1 -t ${windowSec} -y `;
        if (vorbis) {
            // The muxer has filled its window. A silent station might never
            // write again to tell curl that its pipe has closed.
            writer += '"$1"; rc=$?; [ "/proc/$reader/fd/3" -ef /proc/self/fd/3 ] && kill -TERM "$reader" 2>/dev/null; exit "$rc"; }';
            writer = `bash -c ${q(writer)} onair `;
        }
        writer += q(o.outPath);
    }
    var floor = diskFloor(o.dirPath, o.outPath, o.floorKiB);
    var run = ": TS_RUN; cln() { rm -f " + q(o.cfgPath) + "; }; "
        + "if ! command -v ffmpeg >/dev/null 2>&1; then cln; echo __TS_NO_TOOL__; exit 0; fi; "
        + (hls ? "" : "if ! command -v curl >/dev/null 2>&1; then cln; echo __TS_NO_TOOL__; exit 0; fi; ")
        + "mkdir -p " + q(o.dirPath) + " || { cln; echo __TS_FAIL__; exit 0; }; "
        + spaceCheck(o.dirPath, o.needKiB, o.retiring) + flacRoom
        + "if [ ! -r " + q(o.cfgPath) + " ]; then exit 0; fi; "
        + (hls ? RecLogic.readAheadCheck() : "")
        + "exec 3<" + q(o.cfgPath) + "; "
        + "timeout --signal=INT --kill-after=30 " + wallSec + " "
        + writer
        // The pid file names the writer's owner too (this shell and the
        // host that started it), so the next start can tell a writer whose
        // widget is alive from one whose widget died under it. The guard
        // beside it is what stops the second kind without waiting for a
        // next start: a host that crashes runs no teardown, and a killed
        // viewer left this chain copying FLAC at ~128 KiB/s under systemd
        // --user until its hour cap (bench, 2026-09-23). Its output stays
        // off the host's pipe, or the run's ack would wait on its last tick.
        + " & pid=$!; echo \"$pid $$ $PPID\" > " + q(o.pidPath) + "; "
        + "[ -e " + q(o.cfgPath) + " ] || kill -TERM \"$pid\" 2>/dev/null; "
        + (o.guardPath ? "bash " + q(o.guardPath) + " watch \"$$\" \"$PPID\" \"$pid\"" + floor.args
                         + " >/dev/null 2>&1 & " : "")
        + "wait $pid; rc=$?; rm -f " + q(o.pidPath) + " " + q(o.cfgPath) + "; " + floor.report
        + "bytes=$(stat -c %s " + q(o.outPath) + " 2>/dev/null || echo 0); "
        + "echo \"__TS_EXIT__ rc=$rc bytes=$bytes\"; true # " + o.seq;
    return { writeUrl: writeUrl, run: run };
}

// The startup half of the same net. A writer from before the guard existed
// is still running after its host died, and even a guarded one leaves its
// buffer behind, which can be hundreds of megabytes of FLAC. The age line is
// the moment this session started; it keeps the sweep off the session's own
// first arm. The ack is the guard's "__TS_SWEEP__ stopped=N removed=M" line.
function buildSweepCommand(guardPath, dirPath, sinceSec, seq) {
    var q = PodcastLogic.shQuote;
    return ": TS_SWEEP; bash " + q(guardPath) + " sweep " + q(dirPath) + " "
        + Math.floor(sinceSec) + " 2>/dev/null; true # " + seq;
}

function _stopTap(pidPath, portPath, bufPath) {
    var q = PodcastLogic.shQuote;
    // A stale pid file must never send TERM to a different process.
    return "p=$(cat " + q(pidPath) + " 2>/dev/null); "
        + "grep -qzxF -- " + q(bufPath) + " \"/proc/$p/cmdline\" 2>/dev/null"
        + " && grep -qzxF -- " + q(portPath) + " \"/proc/$p/cmdline\" 2>/dev/null"
        + " && kill \"$p\" 2>/dev/null; ";
}

// The loopback tap for streams the backend cannot drink from the socket:
// live Ogg-family wedges the ffmpeg backend within the first frames, but
// the SAME bytes served clean over loopback HTTP play indefinitely
// (measured 2026-08-05: direct socket froze at 278 ms; through the tap
// Lapfox ran eight minutes without a stall, duration pinned at 0 so the
// player treats it as the live stream it is). The tap is a raw-byte
// python server on purpose — an ffmpeg remuxer in this seat died at
// every Ogg chain boundary a reconnecting upstream wrote, a few seconds
// of silence apiece. The tap binds an ephemeral port and reports it in a
// file it writes only after listen() — so the file appearing IS the "you
// may connect" (a player sent to a refused port never retries, measured).
// The first version guessed a port up front and scanned ss for it, which
// matched ANY listener on that number and answered UP with no ss at all.
function buildServeCommands(o) {
    var q = PodcastLogic.shQuote;
    const writerConfig = o.cfgPath && (o.hls || String(o.bufPath).endsWith(".ogg"))
        ? ` --writer-config ${q(o.cfgPath)}` : "";
    var run = ": TS_SRV; "
        + "if ! command -v python3 >/dev/null 2>&1; then echo __TS_SRV_DOWN__; exit 0; fi; "
        // A leftover port file (this arm's own failed first launch, on the
        // retry road) would fake an instant UP with a dead port in it.
        + "rm -f " + q(o.portPath) + "; "
        + "python3 " + q(o.scriptPath) + " " + q(o.bufPath) + " " + q(o.portPath)
        + (o.hls ? (o.forgets ? " hls-live" : " hls") : "") + writerConfig
        + " >/dev/null 2>&1 & echo $! > " + q(o.srvPidPath) + "; "
        // Python is ready within a tenth of a second.
        + "i=0; while [ $i -lt 200 ]; do "
        + "if [ -s " + q(o.portPath) + " ]; then "
        + "p=$(cat " + q(o.portPath) + "); echo \"__TS_SRV_UP__ port=$p\"; exit 0; fi; "
        + "i=$((i+1)); sleep 0.05; done; "
        // No port file within ten seconds (python crashed at bind, disk
        // refused the write): a stuck tap would hold its seat forever —
        // reap it and let the player stand pat.
        + _stopTap(o.srvPidPath, o.portPath, o.bufPath)
        + "rm -f " + q(o.srvPidPath) + " " + q(o.portPath) + "; "
        + "echo __TS_SRV_DOWN__; true # " + o.seq;
    return { run: run };
}

// TERM reaches the writer even before its signal handlers are installed.
// ffmpeg finalizes the container; curl leaves with the broken pipe. The
// buffer file goes too — a stopped shift has nothing to come back to —
// and so does the url config: a disarm can land in the window between
// the config write and the writer launch, where no cln exists yet to
// take the address off the disk. A relay arm's tap pid rides along; the
// buffer deletion doubles as its failsafe — the tap notices the file
// vanish and leaves on its own even when the pid file never got written.
function buildStopCommand(pidPath, outPath, cfgPath, seq, srvPidPath, srvPortPath, hls) {
    var q = PodcastLogic.shQuote;
    var srv = "";
    if (srvPidPath) {
        srv = _stopTap(srvPidPath, srvPortPath, outPath)
            + "rm -f " + q(srvPidPath)
            + (srvPortPath ? ` ${q(srvPortPath)} ${q(`${srvPortPath}.next`)}` : "") + "; ";
    }
    // The writer is the pid file's first field; the other two name its owner.
    // Unlinking the config cancels a writer that has not published its pid.
    // Its open inode still identifies a writer which has already started.
    // The HLS reader can be blocked in a segment request. Its buffer is
    // being discarded; stop that child immediately and let timeout reap it.
    var killReader = hls ? "{ read -r kid _ < \"/proc/$p/task/$p/children\"; "
                           + "if [ -n \"$kid\" ] && [ \"/proc/$kid/fd/3\" -ef /proc/self/fd/3 ]; "
                           + "then kill -KILL \"$kid\"; else kill -TERM \"$p\"; fi; }"
                         : "kill -TERM \"$p\"";
    return ": TS_STOP; " + srv + "if [ -f " + q(cfgPath) + " ]; then { rm -f " + q(cfgPath) + "; "
        + "[ -f " + q(pidPath) + " ] && read -r p _ < " + q(pidPath)
        + " && [ \"/proc/$p/fd/3\" -ef /proc/self/fd/3 ] && " + killReader + " 2>/dev/null; } 3<"
        + q(cfgPath) + "; fi; sleep 1; rm -f " + q(outPath) + " " + q(pidPath) + " " + q(cfgPath) + " "
        + q(outPath + ".head") + " " + q(outPath + ".head.tmp") + "; true # " + seq;
}
