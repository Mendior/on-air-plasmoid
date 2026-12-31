/*
 *  SPDX-FileCopyrightText: 2026 Egon Greenberg
 *
 *  SPDX-License-Identifier: LGPL-2.0-or-later
 */

import QtQuick

import "AlarmLogic.js" as AlarmLogic
import "KindLogic.js" as KindLogic
import "PlaylistLogic.js" as PlaylistLogic
import "PodcastLogic.js" as PodcastLogic
import "RecLogic.js" as RecLogic
import "StreamLogic.js" as StreamLogic
import "TableLogic.js" as TableLogic
import "TrackLogic.js" as TrackLogic

// ── The recording engine ─────────────────────────────────────────────────────
// A SECOND ffmpeg connection captures the raw stream bit-exactly (-c copy),
// one at a time, personal use only. Two kinds: instant (follows playback) and
// scheduled (independent of it). Everything here is engine-owned; the widget
// reaches in only through the facade for the handful of PLAYER facts a capture
// needs — is a stream playing, what is its source, is a stop fade running —
// plus exec/notify/nextSeq and the run-dir the pid and url files live in.
Item {
    id: engine

    // main.qml's root. Used: exec, nextSeq, notify, downloadDirPath,
    // _mprisRunDir, _mprisId, isPlaying(), upstreamSourceString(),
    // _unwrapPlaylist(), currentStation, _currentOrigUrl, fadeStopInProgress.
    required property var app
    // Plasmoid configuration in production; a plain object in tests.
    required property var cfg
    // main's KinHunt, so a scheduled recording opens what playback would
    // (firstDoor); null leaves every recording on the saved address.
    property var doors: null
    // KiB a minute each address was seen to write (the pause buffer measures
    // it), for the disk check.
    property var rates: ({})

    property bool recording: false
    // A programme can fall due while the previous file is closing.
    // Let its completion settle the schedule and any backoff first.
    onRecordingChanged: {
        if (!recording && recSchedules.length) Qt.callLater(_recScheduleTick);
    }
    // Whether the current recording was started by the scheduler
    property bool _recScheduled: false
    property string _recUrl: ""
    property string _recStationName: ""
    property string _recFilePath: ""
    property string _recTracksPath: ""
    property var _lastTrack: null
    property string _recPart: ""
    // Wall-clock seconds since REC was pressed. The completion verdicts
    // (ran full, too small, failed fast) read this one, less what was slept.
    property int recElapsedSec: 0
    // The capture's file exists: ffmpeg has the stream and opened its
    // output. The REC counter waits for it.
    property bool recOnDisk: false
    // Seconds since recOnDisk — what the REC counter shows. The saved toast
    // and the tracklist leave out what was slept: the file holds none of it.
    property int recCapturedSec: 0
    // When each counter was last exact, and how much of it the machine was
    // asleep for (RecLogic.countOn).
    property double _recElapsedAt: 0
    property double _recCapturedAt: 0
    property int _recElapsedSlept: 0
    property int _recCapturedSlept: 0
    // Each of those sleeps with its place on the counter, for the tracklist.
    property var _recSleeps: []
    onRecOnDiskChanged: if (recOnDisk) _recCapturedAt = Date.now()
    // Which recording a disk probe was asked for; an answer for an older
    // one is dropped.
    property int _recGen: 0
    property bool _recProbeInFlight: false
    // Requested length of the current recording — the completion handler
    // compares the actual elapsed time against it to tell "ran to the end"
    // from "the stream died halfway through".
    property int _recDurationSec: 0
    // Identifies the schedule entry being recorded (url + nextRun), so the
    // completion handler can advance exactly that entry — and only after the
    // recording actually finished, not when it started.
    property string _recActiveSchedKey: ""
    // Consecutive-failure backoff for scheduled recordings, keyed by
    // schedule key: how many times in a row it failed, and the epoch ms
    // before which the tick must not retry it. Cleared when it succeeds or
    // the occurrence advances. Without this a persistently-failing entry
    // (ffmpeg missing, disk full, stream refusing) relaunched every 30 s.
    property var _recRetryCount: ({})
    property var _recRetryAfter: ({})
    // Same stable-id pattern as the MPRIS files: two widget instances must
    // never kill each other's recording via a shared pid file.
    readonly property string _recPidFile: app._mprisRunDir + "/arp-rec-" + app._mprisId + ".pid"
    readonly property string _recReaderPid: _recPidFile + ".reader"
    readonly property string _recFinisher: decodeURIComponent(Qt.resolvedUrl("flacfinish.py").toString().substring(7))
    // The recording's own input config, same owner-only road the podcast
    // downloads take. A recording runs for minutes or hours, so a stream URL
    // on ffmpeg's argv was the LONGEST-lived leak in the widget: anyone with
    // a shell on the machine could read a per-listener token out of
    // /proc/<pid>/cmdline the whole time. curl or the HLS reader opens the
    // station from the file.
    //
    // Each recording has a file of its own, this beginning and then its
    // token. With one file for all of them, a command already handed to the
    // shell could reach the next recording's address: run in a chosen order,
    // the late write of a recording called off put its own address there
    // and the next capture recorded the station just left under the new
    // station's name, and its late cleanup deleted the file and the capture
    // ended empty. The number an answer carries guards the answer only.
    readonly property string _recUrlBase: app._mprisRunDir + "/arp-rec-url-" + app._mprisId
    // The current recording's file, and after it the last one's. Before the
    // first it is the bare beginning, the name older versions wrote under:
    // main.qml removes this path when the widget goes, and it must never be
    // an empty one.
    property string _recUrlFile: _recUrlBase
    // When this engine came up. A file whose name carries an earlier start
    // time belongs to an earlier session. Recovery takes it after the lists.
    property double _recBornMs: Date.now()
    // The start time the last recording's token carries; the next one's
    // comes after it.
    property double _recLastMs: 0
    // The recording waiting for its config file to land (the write is its
    // own short command — putting it in the same string as the recording
    // would park the URL on THAT shell's argv for the whole session).
    property var _recPending: null
    // What the current capture was started with, kept for a second go at it
    // and for the schedule's bookkeeping.
    property var _recAsked: ({})
    // Entries whose front door has just given nothing, by schedule key, and
    // whether the capture under way went through a door.
    property var _recDoorEmpty: ({})
    property bool _recViaDoor: false
    // The entry whose start was already said when its door failed it: the
    // saved address starts without saying it again.
    property string _recStartTold: ""
    // The curl config that asks a segmented door for its byte. The recording's
    // own file is a list only ffmpeg reads.
    property string _recAskFile: ""
    // The stop mark. A stop writes the running recording's token here before
    // it looks for a pid, and the capture shell reads it twice: just before
    // it asks for the stream, and again once the pid is written down.
    // Measured with df held back: at Stop there was no pid file, nothing was
    // signalled, and the shell went on to record what had been called off.
    readonly property string _recStopFile: app._mprisRunDir + "/arp-rec-stop-" + app._mprisId
    // Names one recording, in the mark and in its own capture command, so a
    // mark the recording before left behind stops nothing. The counter
    // starts over with the panel; the start time tells two sessions apart.
    property string _recToken: ""
    // The first title can arrive before the music folder is ready.
    // Leftovers age out with this capture's address file.
    readonly property string _recTrackPart: _recUrlBase + "-tracks-" + _recToken
    property var recSchedules: []

    // Set when the user (or a station switch) asked the recording to stop —
    // ffmpeg then exits via SIGINT with a nonzero code that is NOT an error.
    // Without this flag the completion handler can't tell a requested stop
    // from a stream that died on its own.
    property bool _recStopRequested: false
    // Set when it was the schedule tick that asked, because the capture
    // was still running after its window. The stop is handled like any
    // other; the verdict must not call such a file saved.
    property bool _recOverran: false

    // Say why a programme is waiting only once, not every thirty seconds.
    property var _recSchedNotified: ({})

    function _pad2(n) { return ("0" + n).slice(-2); }

    // Both live in RecLogic.js with their tests.
    function _recSanitizeName(name) {
        return RecLogic.sanitizeStationName(name);
    }

    function canRecordUrl(url) {
        return RecLogic.canRecordStation(url);
    }

    // What the REC button, bar and footer show: "Connecting…" until the
    // file is on disk, then the time since.
    function recCounterText() {
        return recording && !recOnDisk ? i18n("Connecting…")
                                       : RecLogic.elapsedText(recCapturedSec);
    }

    // Asks whether the capture's file exists yet. Existence and not size:
    // ffmpeg opens its output only once the stream has answered, but writes
    // it in 256 KiB blocks. Measured on the bench at 128 kbps, the file sat
    // at 0 bytes for 15 s after it appeared, which at 32 kbps would be a
    // minute of recorded audio the counter never counted.
    function _recProbe() {
        if (_recProbeInFlight || !recording || recOnDisk || _recOpening) return;
        _recProbeInFlight = true;
        var file = PodcastLogic.shQuote(_recPart);
        // The HLS muxer flushes packets to disk. Its container header alone
        // is smaller than 1 KiB; the first audio bytes take it past that.
        var ready = _recIsHls(_recUrl)
                    ? "[ \"$(stat -c %s " + file + " 2>/dev/null)\" -gt 1024 ] 2>/dev/null"
                    : "[ -e " + file + " ]";
        app.exec(": REC_PROBE " + _recGen + "; " + ready + " && echo __REC_ON_DISK__; true # " + app.nextSeq("rec"));
    }

    // REC button: record what is playing right now.
    function recStartCurrent() {
        // app.fadeStopInProgress = a stop is in progress; playbackState is
        // still Playing then, and a recording started now would survive the stop.
        if (recording || !app.isPlaying() || app.fadeStopInProgress) return;
        // The station's own address, not the player's: while the timeshift
        // tap feeds the player the source reads 127.0.0.1, and that port has
        // exactly one seat (traced 2026-09-03, __REC_EMPTY__ on a FLAC station).
        var url = app.upstreamSourceString();
        if (!canRecordUrl(url)) return;
        var maxMin = Math.max(1, cfg.recordMaxMinutes || 180);
        _recOpen(app.currentStation, url, maxMin * 60, false, app._currentOrigUrl);
    }

    // A .pls or .m3u is a list with the stream inside. The player opens it
    // before it plays (main.qml _unwrapPlaylist) and the recorder takes the
    // same road, so a station saved or moved to a list is recorded from the
    // stream the listener would hear. While the list is read the recording
    // counts as begun: the button, a Stop and a station switch call it off.
    property bool _recOpening: false
    function _recOpen(stationName, address, durationSec, scheduled, saved) {
        if (!PlaylistLogic.isWrapper(address)) {
            _recStart(stationName, address, durationSec, scheduled, saved);
            return;
        }
        recording = true;
        recOnDisk = false;
        recElapsedSec = 0;
        recCapturedSec = 0;
        _recScheduled = scheduled;
        if (!scheduled) _recActiveSchedKey = "";
        _recStopRequested = false;
        _recStationName = _recSanitizeName(stationName);
        _recOpening = true;
        var gen = ++_recGen;
        app._unwrapPlaylist(address, function(stream, kind) {
            // Called off meanwhile, or another recording has been asked for.
            if (!_recOpening || gen !== _recGen) return;
            _recStart(stationName, stream, durationSec, scheduled, saved || address, false, kind === "hls");
        });
    }

    // An HLS address, or a list that turned out to hold HLS media.
    function _recIsHls(url) {
        return _recAsked.hlsList === true || StreamLogic.streamFormat(url, true) === "hls";
    }

    // A recording that ends BEFORE its shell ever ran never reaches the
    // completion handler — and that handler is the only place the scheduled
    // bookkeeping is settled. Without this, a scheduled occurrence that fails
    // this early keeps its key marked active with no backoff written, so the
    // 30 s tick relaunches it (and notifies) for the whole window.
    // stopped: the user called it off, so the occurrence is spent rather than
    // retried — the same distinction the completion handler draws.
    function _recFinishAborted(stopped) {
        var key = _recActiveSchedKey;
        var wasScheduled = _recScheduled;
        recording = false;
        recOnDisk = false;
        _recScheduled = false;
        _recStopRequested = false;
        _recActiveSchedKey = "";
        _recUrl = "";
        _recFilePath = "";
        _recTracksPath = "";
        _recPending = null;
        _recOpening = false;
        // The address may already be on disk with nothing left to read it.
        app.exec(": REC_URLCLEAN; rm -f " + PodcastLogic.shQuote(_recUrlFile)
                 + " " + PodcastLogic.shQuote(_recTrackPart)
                 + (_recAskFile ? " " + PodcastLogic.shQuote(_recAskFile) : "") + "; true # " + app.nextSeq());
        if (!wasScheduled || key === "") return;
        if (stopped) {
            _recRetryCount = TableLogic.without(_recRetryCount, key);
            _recRetryAfter = TableLogic.without(_recRetryAfter, key);
            _recSchedAdvance(key);
            return;
        }
        var n = (_recRetryCount[key] || 0) + 1;
        _recRetryCount[key] = n;
        _recRetryAfter[key] = n >= 6
            ? Date.now() + 3600000
            : Date.now() + Math.min(240000, 30000 * Math.pow(2, n - 1));
    }

    function recordsStation(url, home) { return RecLogic.sameStation(_recUrl, _recAsked.home, url, home); }

    function recStop() {
        if (!recording) return;
        _recStopRequested = true;
        // A stop can land in the gap between the url-file write and its ack,
        // where there is no pid yet and nothing to signal. The pending job is
        // dropped here so the ack cannot start a recording the user (or a
        // station switch) has already called off — it used to start anyway,
        // and on a station switch it recorded the PREVIOUS station.
        if (_recPending !== null || _recOpening) {
            _recFinishAborted(true);
            return;
        }
        var safePid = _recPidFile.replace(/'/g, "'\\''");
        // The mark goes down before the pid is looked for. A capture shell
        // still at its mkdir or df has no pid yet, and reads the mark when it
        // gets to the stream; one that is past its last look at the mark has
        // written its pid by then, and is found here.
        //
        // The pid is the pipeline's ffmpeg — SIGINT (not KILL) is what lets it
        // finish the container. Verify it is really ours before signalling: a
        // hard-killed wrapper can leave a stale pid file, and after pid reuse
        // a blind kill would hit an unrelated process.
        //
        // An ffmpeg a few ms old still ignores SIGINT, as every background
        // job of a shell does until it sets its own handlers. Measured: a
        // stop sent as the pid file appeared met SigIgn 0x6 and the capture
        // ran on; 50 ms later the handlers were in. SIGTERM is not ignored
        // there, and ffmpeg with its handlers in closes the file on either.
        var stopSignal = _recIsHls(_recUrl) ? " kill -KILL \"$p\";"
            : " if grep -q '^SigIgn:.*[2367abef]$' \"/proc/$p/status\" 2>/dev/null;"
              + " then kill -TERM \"$p\"; else kill -INT \"$p\"; fi;";
        app.exec(": REC_STOP; printf '%s' " + PodcastLogic.shQuote(_recToken)
            + " > " + PodcastLogic.shQuote(_recStopFile) + "; p=$(cat '" + safePid + "' 2>/dev/null);"
            + " [ -n \"$p\" ] && [ \"/proc/$p/fd/3\" -ef " + PodcastLogic.shQuote(_recUrlFile) + " ] && {"
            + stopSignal + " } 2>/dev/null; "
            + RecLogic.stopReaderCommand(_recReaderPid, _recUrlFile) + "; true");
    }

    function _recStart(stationName, url, durationSec, scheduled, saved, anyCodec, hlsList) {
        // A second go at a refused container runs under the recording it
        // already is, and so does one whose list has just been read.
        if (recording && !anyCodec && !_recOpening) return;
        _recOpening = false;
        // The address the list knows the station by. The one being opened
        // can differ: a front door, a playlist's stream, a better mount.
        var home = saved || url;
        var label = KindLogic.labelFor("", cfg.servers, home) || KindLogic.labelFor("", cfg.servers, url);
        // Format choice. "original" (-c copy) is the professional default: the
        // stream is already lossy-compressed, so a bit-exact copy is the best
        // quality that exists. MP3 re-encodes for maximum device compatibility
        // (high-quality VBR); WAV decodes to uncompressed PCM — huge files,
        // NO quality gain over the stream, offered for editing workflows only.
        var recFmt = (cfg.recordFormat || "original").toLowerCase();
        var vorbis = RecLogic.vorbisMount(url);
        // anyCodec: the first go's container refused the stream.
        var plan = RecLogic.capturePlan(url, vorbis ? "vorbis" : label, recFmt, anyCodec);
        var codecArgs = plan.args, ext = plan.ext;
        var d = new Date();
        var stamp = d.getFullYear() + "-" + _pad2(d.getMonth() + 1) + "-" + _pad2(d.getDate())
                    + " " + _pad2(d.getHours()) + "." + _pad2(d.getMinutes()) + "." + _pad2(d.getSeconds());
        var cleanName = _recSanitizeName(stationName);
        recording = true;
        _recScheduled = scheduled;
        if (!scheduled) _recActiveSchedKey = "";
        _recStopRequested = false;
        _lastTrack = null;
        recElapsedSec = 0;
        recOnDisk = false;
        recCapturedSec = 0;
        _recElapsedAt = _recCapturedAt = d.getTime();
        _recElapsedSlept = _recCapturedSlept = 0;
        _recSleeps = [];
        _recGen++;
        _recLastMs = RecLogic.startStamp(d.getTime(), _recBornMs, _recLastMs);
        _recToken = _recGen + "." + _recLastMs;
        var base = "REC " + cleanName + " " + stamp + "." + ("00" + (_recLastMs % 1000)).slice(-3)
                   + "-" + app._mprisId;
        _recUrlFile = _recUrlBase + "-" + _recToken;
        _recProbeInFlight = false;
        _recDurationSec = Math.max(scheduled ? 1 : 60, Math.floor(durationSec));
        _recAsked = { "station": stationName, "url": url, "home": home,
                      "narrow": plan.narrow, "hlsList": hlsList === true,
                      "endMs": d.getTime() + _recDurationSec * 1000 };
        _recUrl = url;
        _recStationName = cleanName;
        _recFilePath = app.downloadDirPath + "/" + base + "." + ext;
        _recTracksPath = app.downloadDirPath + "/" + base + ".tracks.txt";
        var staging = app.downloadDirPath + "/.onair-" + app._mprisId + "-" + _recToken;
        _recPart = staging + "/audio." + ext;
        var work = PodcastLogic.shQuote(staging);
        // The name the recording is to get, beside its folder, for a start of
        // the panel to use if this shell never gets to the end.
        var nameFile = PodcastLogic.shQuote(staging + ".name");
        var part = PodcastLogic.shQuote(_recPart);
        var tracks = PodcastLogic.shQuote(_recTrackPart);
        var safeDir = app.downloadDirPath.replace(/'/g, "'\\''");
        var safeOut = _recFilePath.replace(/'/g, "'\\''");
        var safeTracks = _recTracksPath.replace(/'/g, "'\\''");
        var safePid = _recPidFile.replace(/'/g, "'\\''");
        // "-t" caps recorded media time. The network reader's wall clock is
        // bounded by the timeout prefix (~1.1× the requested duration), so even
        // an orphaned recording can neither fill the disk nor run forever. A
        // fixed grace was too tight — a stream that stalls burns wall time with
        // no media progress, and -t counts only media, so a long recording got
        // cut off before -t completed. The VLC user agent matches
        // reader.py (some stations block ffmpeg's default UA).
        // Pre-flight free-space check: refusing up front beats ffmpeg dying
        // mid-file on a full disk (rates in RecLogic.needKiBPerMinute);
        // an empty/odd df answer fails open (the check is best-effort).
        // Instant REC carries the full cap (up to 180 min) as its "duration"
        // with no known length, so size its estimate against a modest floor —
        // else an ordinary short capture is refused under ~2 GiB free. A truly
        // full disk still trips this; mid-recording disk-full is caught later.
        var recEstMin = scheduled ? Math.ceil(_recDurationSec / 60)
                                  : Math.min(30, Math.ceil(_recDurationSec / 60));
        var kind = KindLogic.kindAt(cfg.streamKinds, url) || KindLogic.kindAt(cfg.streamKinds, home);
        var recNeedKiB = recEstMin * RecLogic.needKiBPerMinute(ext, RecLogic.isLossless(url, label, kind),
                                                                rates[url] || rates[home]);
        var safeCfg = _recUrlFile.replace(/'/g, "'\\''");
        var hls = _recIsHls(url);
        // A scheduled programme opened from a front door asks it first.
        var door = scheduled && _recViaDoor;
        _recAskFile = door && hls ? _recUrlBase + "-ask-" + _recToken : "";
        // Said already, when this entry's door was tried.
        var told = scheduled && _recStartTold !== "" && _recStartTold === _recActiveSchedKey;
        _recStartTold = "";
        var piped = hls || (vorbis && plan.copy);
        var markQ = PodcastLogic.shQuote(_recStopFile);
        var wallSec = _recDurationSec + Math.max(300, Math.ceil(_recDurationSec * 0.10));
        // A control character would smuggle a second directive into the curl
        // config — the same guard the podcast download applies to its own.
        if (/[\x00-\x1f\x7f]/.test(url)) {
            app.notify(i18n("Recording failed"), stationName, "dialog-error");
            _recFinishAborted(false);
            return;
        }
        // Everything the recording command needs EXCEPT the address. It waits
        // for the config write below, which is deliberately its own short
        // command: one string carrying both would put the URL on the
        // recording shell's argv for the whole recording — the very leak.
        var output = codecArgs + " -metadata title=" + PodcastLogic.shQuote(base)
                     + " -metadata artist=" + PodcastLogic.shQuote(cleanName) + " -n " + part;
        var capture;
        if (piped) {
            var flush = ext === "mka" ? "-cluster_time_limit 100 -cluster_size_limit 4100 " : "";
            capture = RecLogic.pipedRecordingCommand(_recUrlFile, _recPidFile, _recStopFile, _recToken,
                                                     _recDurationSec, wallSec, flush + "-flush_packets 1 " + output, vorbis);
        } else {
            // wait on a pipeline can wait for both processes. Give the
            // file writer its own wait so a full file can close curl,
            // even if the station sends no more bytes after the limit.
            var stopReader = RecLogic.stopReaderCommand(_recReaderPid, _recUrlFile) + "; ";
            capture = RecLogic.recordedInputCommand(_recReaderPid, _recStopFile, _recToken,
                                                    wallSec, RecLogic.captureInput(false, _recUrlFile, true))
                      + " | { ffmpeg -hide_banner -nostdin -loglevel error -i pipe:0"
                      + (vorbis ? " -af asetpts=N/SR/TB" : "") + " -t " + _recDurationSec + " " + output
                      + " <&4 & pid=$!; echo $pid > '" + safePid + "'; off && kill -TERM $pid 2>/dev/null; "
                      + "if off; then " + stopReader + "fi; wait $pid; rc=$?; " + stopReader + "exit \"$rc\"; } 4<&0";
        }
        _recPending = {
            // Every early exit takes the config file with it — the address
            // must not outlive the recording that never started. The stop
            // mark goes the same way, on every way out.
            "cmd": ": REC_START; cln() { rm -f '" + safeCfg + "' " + markQ
                + (_recAskFile ? " " + PodcastLogic.shQuote(_recAskFile) : "") + "; }; "
                + "tracks=" + tracks + "; trap 'rm -f \"$tracks\"' EXIT; "
                // A shell that is ended with the rest of Plasma keeps the list
                // for the next start to save.
                + "trap 'trap - EXIT; exit 143' HUP TERM; "
                // Whether this recording has been called off: the mark holds
                // its own token. Another recording's token, or none, is no.
                + "off() { [ \"$(cat " + markQ + " 2>/dev/null)\" = "
                + PodcastLogic.shQuote(_recToken) + " ]; }; "
                + "if ! command -v ffmpeg >/dev/null 2>&1; then cln; echo __NO_FFMPEG__; exit 0; fi; "
                + (hls ? "" : "if ! command -v curl >/dev/null 2>&1; then cln; echo __NO_CURL__; exit 0; fi; ")
                + "mkdir -p '" + safeDir + "' || { cln; echo __REC_EMPTY__; exit 0; }; "
                + "avail=$(df -Pk '" + safeDir + "' 2>/dev/null | awk 'NR==2{print $4}'); "
                + "if [ -n \"$avail\" ] && [ \"$avail\" -lt " + recNeedKiB + " ] 2>/dev/null; then cln; echo __REC_NOSPACE__; exit 0; fi; "
                // The first look at the mark: after the slow steps, so a stop
                // during any of them is seen, and before a byte is asked for.
                + "if off; then cln; echo __REC_OFF__; exit 0; fi; "
                // Both sides of the fork own this descriptor before the
                // pid becomes visible, even when the child has yet to exec.
                + "exec 3<'" + safeCfg + "' || { cln; echo __REC_EMPTY__; exit 0; }; "
                // A dead door answers here in seconds, and the saved address
                // gets the programme. Without curl a segmented door goes unasked.
                + (door ? (hls ? "! command -v curl >/dev/null 2>&1 || " : "")
                          + RecLogic.doorAskCommand(_recReaderPid, _recStopFile, _recToken, _recUrlFile,
                                                    _recAskFile || _recUrlFile)
                          + " || { rm -f " + PodcastLogic.shQuote(_recReaderPid) + "; cln; echo __REC_EMPTY__; exit 0; }; "
                        : "")
                // A failed -n used to leave us measuring or removing the
                // other recorder's file. Only our private directory is
                // ever cleared. Publish without replacing a late arrival.
                + "if [ -e '" + safeOut + "' ] || [ -L '" + safeOut + "' ]"
                + " || [ -e '" + safeTracks + "' ] || [ -L '" + safeTracks + "' ]"
                + " || ! mkdir -m 700 " + work + "; then cln; echo __REC_EMPTY__; exit 0; fi; "
                // A failed write costs only the name, and says nothing: its
                // error would become the text of a failed recording.
                + "{ printf '%s\\n' " + PodcastLogic.shQuote(base) + " > " + nameFile + "; } 2>/dev/null; "
                + capture + "; rc=$?; rm -f '" + safePid + "' " + PodcastLogic.shQuote(_recReaderPid) + "; cln; "
                // Report the exit code AND the file size — "file is not empty"
                // alone reported half-dead recordings (disk full, stream died) as
                // successes. The QML side combines rc with the elapsed time to tell
                // a requested stop / duration cap from a mid-recording failure.
                + "bytes=$(stat -c %s " + part + " 2>/dev/null || echo 0); "
                + "if [ \"$bytes\" -gt 0 ] 2>/dev/null; then "
                + "mv -nT " + part + " '" + safeOut + "' && [ ! -e " + part + " ]"
                + " || { if [ -s " + tracks + " ]; then mv -nT " + tracks + " " + work + "/audio.tracks.txt; fi; "
                + "echo __REC_KEPT__; exit 0; }; "
                + "if [ -s " + tracks + " ]; then mv -nT " + tracks + " '" + safeTracks + "'; fi; "
                + "else rm -f " + part + "; fi; rmdir " + work + " && rm -f " + nameFile + "; "
                // And the length the file itself gives, in whole seconds. It
                // costs one ffprobe at the end, inside this shell: measured
                // 26 ms on a three-hour MP3, since it reads headers and not
                // the audio. Without ffprobe, or for a container that cannot
                // say (a FLAC copied from a pipe answers N/A), secs= stays
                // empty and the verdict falls back on the clock.
                + "if [ \"$bytes\" -gt 0 ] 2>/dev/null; then "
                + "secs=$(timeout 10 ffprobe -v error -show_entries format=duration -of csv=p=0 '"
                + safeOut + "' 2>/dev/null); "
                + "echo \"__REC_DONE__ rc=$rc bytes=$bytes secs=${secs%%.*}\"; "
                + "else echo \"__REC_EMPTY__ rc=$rc\"; fi",
            "announce": scheduled && !anyCodec && !told,
            "station": stationName
        };
        var recCfgLine = RecLogic.captureConfig(url, hls);
        // The write says which recording it is for, as the disk probe does,
        // so its answer can be told from an earlier recording's.
        //
        // A late write can leave a station address behind. Only sweep this
        // session: recovery may still need an older recording's track list.
        app.exec(": REC_URL " + _recGen + "; umask 077; "
            + RecLogic.olderFilesLine(PodcastLogic.shQuote(_recUrlBase + "-"), _recLastMs, _recBornMs)
            + (_recAskFile ? "printf '%s' " + PodcastLogic.shQuote(RecLogic.captureConfig(url, false))
                             + " > " + PodcastLogic.shQuote(_recAskFile) + " && " : "")
            + "printf '%s' "
            + PodcastLogic.shQuote(recCfgLine)
            + " > " + PodcastLogic.shQuote(_recUrlFile)
            + " && echo __REC_URL_OK__ || echo __REC_URL_FAIL__; true # " + app.nextSeq());
    }

    // A copy the container refused left nothing behind, so the same programme
    // gets one more go in Matroska and nobody hears of the first. A stop, or a
    // window that has closed meanwhile, ends it here.
    function _recRetryRefused(stdout, stderr) {
        var asked = _recAsked;
        if (!asked.narrow || _recStopRequested || !RecLogic.refusedContainer(stdout, stderr))
            return false;
        var left = _recScheduled ? Math.round((asked.endMs - Date.now()) / 1000) : _recDurationSec;
        if (left <= 0) return false;
        _recStart(asked.station, asked.url, left, _recScheduled, asked.home, true, asked.hlsList);
        return true;
    }

    function _loadRecSchedules() {
        // Field-by-field validation lives in AlarmLogic (tested): a config
        // entry with a mangled nextRun or a hand-edited hour used to sit in
        // the list looking armed and never record anything.
        recSchedules = AlarmLogic.sanitizeRecSchedules(cfg.recSchedules);
    }

    function _saveRecSchedules() {
        cfg.recSchedules = JSON.stringify(recSchedules);
    }

    // Next occurrence of hh:mm strictly after fromMs — the wall-clock (DST
    // safe) math lives in AlarmLogic.js, where qmltestrunner covers it.
    function _nextOccurrence(hh, mm, repeat, weekday, fromMs) {
        return AlarmLogic.nextOccurrence(hh, mm, repeat, weekday, fromMs);
    }

    function addRecSchedule(stationName, url, hh, mm, durationMin, repeat, weekday) {
        if (!url || !canRecordUrl(url)) return;
        // One defaulted weekday for BOTH the stored entry and the schedule
        // math — same fix as addAlarm; the raw undefined made a weekly
        // schedule's first nextRun disagree with its stored weekday.
        var wd = weekday === undefined ? new Date().getDay() : weekday;
        var list = recSchedules.slice();
        list.push({
            "station": stationName || url,
            "url": url,
            "hh": hh, "mm": mm,
            "durationMin": Math.max(1, durationMin),
            "repeat": repeat || "once",
            "weekday": wd,
            "nextRun": _nextOccurrence(hh, mm, repeat || "once", wd, Date.now())
        });
        recSchedules = list;
        _saveRecSchedules();
    }

    // The running instant recording knows its station by its home. The
    // caller moves it only where it has rewritten the station's own address:
    // otherwise the station is still opened under the old one.
    function moveHome(oldUrl, newUrl) {
        if (!_recScheduled && _recAsked.home === oldUrl) _recAsked.home = newUrl;
    }

    // A scheduled recording carries its own copy of the address and has no
    // heal road at all: after a station moved, ffmpeg was started on the dead
    // address every day and the programme was never recorded.
    // Contract: every schedule whose url IS oldUrl gets newUrl; true only
    // when something was rewritten. What the engine remembers about a
    // rewritten entry moves with it (_recSchedRefiled).
    function retargetStation(oldUrl, newUrl) {
        if (!oldUrl || !newUrl || oldUrl === newUrl) return false;
        var list = [], changed = false;
        for (var i = 0; i < recSchedules.length; i++) {
            var a = recSchedules[i];
            if ((a.url || "") === oldUrl) {
                var b = {}; for (var k in a) b[k] = a[k];
                b.url = newUrl;
                _recSchedRefiled(_recSchedKey(a), _recSchedKey(b));
                a = b; changed = true;
            }
            list.push(a);
        }
        if (changed) {
            recSchedules = list;
            _saveRecSchedules();
        }
        return changed;
    }

    // An occurrence is filed under address@time, and so is everything kept
    // about it. With the address rewritten and the filing left behind, a
    // running capture was a stranger to its own entry: the tick called it
    // skipped, and when it finished there was no entry to settle.
    // Contract: the running capture and a word already said follow the entry
    // from was to key. The failure backoff does not. It was earned by the
    // address that went away, and the new one gets its first try at once.
    function _recSchedRefiled(was, key) {
        if (_recActiveSchedKey === was) _recActiveSchedKey = key;
        if (_recSchedNotified[was]) {
            _recSchedNotified = TableLogic.without(_recSchedNotified, was);
            _recSchedNotified[key] = true;
        }
        _recRetryCount = TableLogic.without(_recRetryCount, was);
        _recRetryAfter = TableLogic.without(_recRetryAfter, was);
        _recDoorEmpty = TableLogic.without(_recDoorEmpty, was);
    }

    function removeRecSchedule(index) {
        if (index < 0 || index >= recSchedules.length) return;
        var list = recSchedules.slice();
        list.splice(index, 1);
        recSchedules = list;
        _saveRecSchedules();
    }

    function _recSchedKey(s) {
        return s.url + "@" + s.nextRun;
    }

    function _recSchedNotifyOnce(key, title, text, icon) {
        if (_recSchedNotified[key]) return;
        if (Object.keys(_recSchedNotified).length > 50) _recSchedNotified = {};
        _recSchedNotified[key] = true;
        app.notify(title, text, icon);
    }

    // Advance (or remove, for "once") the schedule entry that just produced a
    // FINISHED recording. Called from the completion handler and from the
    // tick's missed-window path — advancing at start (the old behaviour) threw
    // the rest of the window away whenever a recording died halfway: the entry
    // had already moved to tomorrow, so nothing ever resumed.
    function _recSchedAdvance(key) {
        if (!key) return;
        // The occurrence is over — its failure backoff dies with it (the key
        // embeds nextRun, so the advanced entry gets a clean slate anyway).
        _recRetryCount = TableLogic.without(_recRetryCount, key);
        _recRetryAfter = TableLogic.without(_recRetryAfter, key);
        _recSchedNotified = TableLogic.without(_recSchedNotified, key);
        _recDoorEmpty = TableLogic.without(_recDoorEmpty, key);
        var list = recSchedules.slice();
        for (var i = 0; i < list.length; i++) {
            var s = list[i];
            if (_recSchedKey(s) !== key) continue;
            if (s.repeat === "once") {
                list.splice(i, 1);
            } else {
                s.nextRun = _nextOccurrence(s.hh, s.mm, s.repeat, s.weekday, Date.now());
            }
            recSchedules = list;
            _saveRecSchedules();
            return;
        }
    }

    // What a scheduled programme is opened from: whatever playback would open
    // for the saved address (KinHunt.firstDoor). Asked at the start and not
    // when the programme was set, so entries made long ago follow too. "" for
    // the saved address itself, also after a door has just given nothing.
    function _recDoor(s, key, now) {
        if (!doors || !cfg.autoHeal || _recDoorEmpty[key]) return "";
        var door = doors.firstDoor(s.url, s.station, now);
        return canRecordUrl(door) ? door : "";
    }

    function _recScheduleTick(now) {
        if (recSchedules.length === 0 && !(recording && _recScheduled)) return;
        if (now === undefined) now = Date.now();
        // Same zone watch the alarm tick runs — a recording schedule used to
        // go an hour wrong at a DST flip while the machine was running,
        // because only alarms watched the offset.
        app._schedApplyTzChange(now);
        // Snapshot: _recSchedAdvance below replaces recSchedules itself.
        var due = recSchedules.slice();
        // A capture whose entry was deleted meanwhile keeps its own end. The
        // loop below holds the ones that still have theirs. One still reading
        // its station's list has none yet: _recAsked is the last recording's.
        if (recording && !_recOpening && _recScheduled && !_recStopRequested && RecLogic.captureOverran(now, _recAsked.endMs)
            && !due.some(function(s) { return _recSchedKey(s) === _recActiveSchedKey; })) {
            if (_recPending === null) {
                _recOverran = true;
                recStop();
            } else {
                _recFinishAborted(true);
            }
        }
        for (var i = 0; i < due.length; i++) {
            var s = due[i];
            if (now < s.nextRun) continue;
            var key = _recSchedKey(s);
            var endMs = s.nextRun + s.durationMin * 60000;
            // Our own entry, still recording past the nominal window end:
            // ffmpeg's connect/buffer latency pushes its real exit a few
            // seconds past endMs, and the completion handler owns advancing
            // it. This guard MUST precede the missed branch, or a tick in
            // that gap fires a false "missed" toast and advances the entry
            // out from under a recording that is seconds from finishing.
            if (recording && _recActiveSchedKey === key) {
                if (_recStopRequested || !RecLogic.captureOverran(now, endMs)) continue;
                // Five minutes past the end: the machine slept through
                // it, or the stream stalled that long. With the window 150
                // minutes gone the tick used to pass the capture by, and
                // the answer that came later was reported as saved.
                if (_recPending === null && !_recOpening) {
                    _recOverran = true;
                    recStop();
                    continue;
                }
                // The capture itself never started, so there is nothing to
                // signal and no file. It is a missed window, said below.
                _recFinishAborted(false);
            }
            if (now >= endMs) {
                // The window closed without a completed recording (the machine
                // was off, or every attempt failed) — only now is it missed.
                app.notify(i18n("Scheduled recording missed"), s.station, "dialog-warning");
                _recSchedAdvance(key);
                continue;
            }
            if (recording) {
                _recSchedNotifyOnce(key, i18n("Scheduled recording delayed"),
                                    i18n("%1 — another recording is already running.", s.station),
                                    "dialog-warning");
                continue; // the entry stays — it can still start if REC ends in time
            }
            // A persistently failing entry (ffmpeg missing, disk full, stream
            // refusing) must not be re-launched on every 30 s tick — that is
            // a notification and process storm for the whole window. Hold off
            // until the backoff deadline this entry earned from its failures.
            if (_recRetryAfter[key] !== undefined && now < _recRetryAfter[key])
                continue;
            var remainSec = Math.round((endMs - now) / 1000);
            if (remainSec > 0) {
                // Record the remainder of the window. The entry is advanced
                // when the recording FINISHES — if the stream dies mid-way,
                // the next tick lands back here and resumes with what's left.
                _recActiveSchedKey = key;
                var door = _recDoor(s, key, now);
                _recViaDoor = door !== "";
                _recOpen(s.station, door || s.url, remainSec, true, s.url);
            }
        }
        _recArmStart();
    }

    Timer {
        id: recScheduleTimer
        interval: 30000
        repeat: true
        running: recSchedules.length > 0 || (engine.recording && engine._recScheduled)
        onTriggered: _recScheduleTick()
    }

    // A start does not wait for the regular look to come round: one that
    // falls inside the coming period gets this timer, set to the moment
    // (RecLogic.startsWithin; 18:30 used to begin at 18:30:09.8). Set anew
    // by every look and by every change of the list, so a clock that was
    // moved, a zone change and a sleep are caught by the look as before.
    // _recStartWaitMs is what the timer was last set to, -1 for not at all.
    property int _recStartWaitMs: -1
    function _recArmStart() {
        _recStartWaitMs = RecLogic.startsWithin(recSchedules, Date.now(), recScheduleTimer.interval);
        if (_recStartWaitMs < 0) { recStartTimer.stop(); return; }
        recStartTimer.interval = _recStartWaitMs;
        recStartTimer.restart();
    }
    onRecSchedulesChanged: _recArmStart()
    Timer {
        id: recStartTimer
        repeat: false
        onTriggered: engine._recScheduleTick()
    }

    Timer {
        id: recElapsedTimer
        interval: 1000
        repeat: true
        running: recording
        onTriggered: engine._countElapsed(Date.now())
    }

    Timer {
        id: recCapturedTimer
        interval: 1000
        repeat: true
        running: engine.recording && engine.recOnDisk
        onTriggered: engine._countCaptured(Date.now())
    }

    function _countElapsed(nowMs) {
        var c = RecLogic.countOn(recElapsedSec, _recElapsedAt, nowMs);
        recElapsedSec = c.seconds;
        _recElapsedAt = c.markMs;
        _recElapsedSlept += c.slept;
    }

    function _countCaptured(nowMs) {
        var c = RecLogic.countOn(recCapturedSec, _recCapturedAt, nowMs);
        if (c.slept > 0) _recSleeps.push({ from: recCapturedSec, sec: c.slept });
        recCapturedSec = c.seconds;
        _recCapturedAt = c.markMs;
        _recCapturedSlept += c.slept;
    }

    // Only while the capture shell runs and its file is not there yet —
    // usually one or two asks. A server that keeps the recorder waiting
    // (141 s on 2026-09-23) is asked every second for the first half
    // minute, then every two. The interval is how late the counter can
    // start: with five here the bench counter read 0:53 over a 58.3 s file.
    Timer {
        id: recDiskProbe
        interval: engine.recElapsedSec < 30 ? 1000 : 2000
        repeat: true
        running: engine.recording && !engine.recOnDisk && engine._recPending === null
        onTriggered: engine._recProbe()
    }

    // The instant-recording tracklist sidecar: one line per title change
    // while THIS stream records. target is _icyStreamTarget(playerSource),
    // computed by the app because it owns the player. lagSec says how long
    // ago the song went on air, when the listener hears it behind live.
    function noteTrack(target, artist, title, lagSec) {
        if (recording && !_recScheduled && _recTracksPath !== ""
            && recordsStation(target, app._currentOrigUrl) && title) {
            if (_lastTrack && TrackLogic.sameSong(_lastTrack, artist, title)) return;
            if (recOnDisk) _countCaptured(Date.now());
            var lag = typeof lagSec === "number" && isFinite(lagSec) && lagSec > 0 ? lagSec : 0;
            // Only the sleeps before the song went on air move its place: a
            // delay reaching back over a later one already has it inside.
            var aired = RecLogic.placeInFile(recCapturedSec - lag, _recSleeps);
            // On air before the file began: no row, and the song may still get one.
            if (aired < 0) return;
            _lastTrack = { artist: artist, trackName: title };
            var recLine = "[" + RecLogic.elapsedText(aired) + "] "
                          + (artist ? artist + " - " : "") + title;
            app.exec(": REC_TRACK; umask 077; printf '%s\\n' " + PodcastLogic.shQuote(recLine)
                     + " >> " + PodcastLogic.shQuote(_recTrackPart));
        }
    }

    // Zone-change retime for the recording schedules (the alarm half stays in
    // main's _schedApplyTzChange, which calls this). The active recording's
    // url@nextRun key follows its retimed instant so its guards keep matching.
    function applyTzRetime(now, previousOffset) {
        if (recSchedules.length === 0) return;
        var rl = recSchedules.slice();
        for (var r = 0; r < rl.length; r++) {
            if (!AlarmLogic.shouldRetime(rl[r], now)) continue;
            var wasKey = _recSchedKey(rl[r]);
            rl[r].nextRun = AlarmLogic.retimeForZone(rl[r], now, previousOffset);
            if (recording && _recActiveSchedKey === wasKey)
                _recActiveSchedKey = _recSchedKey(rl[r]);
        }
        recSchedules = rl;
        _saveRecSchedules();
    }

    // A previous capture may still own its address file after a panel
    // crash. Older versions identify the reader through its recording shell.
    function start() {
        var safePid = _recPidFile.replace(/'/g, "'\\''");
        var legacyPidWrite = "& pid=$!; echo $pid > " + PodcastLogic.shQuote(_recPidFile) + ";";
        var readerPid = PodcastLogic.shQuote(_recReaderPid);
        app.exec(": REC_CLEAN; p=$(cat " + readerPid + " 2>/dev/null);"
            + " if [ -n \"$p\" ]; then for f in " + PodcastLogic.shQuote(_recUrlBase + "-") + "*; do"
            + " [ -f \"$f\" ] && [ \"/proc/$p/fd/3\" -ef \"$f\" ] && kill -TERM \"$p\" 2>/dev/null; done; fi;"
            // The pid and the mark go before the wait below: a recording started meanwhile has its own.
            + " rm -f " + readerPid + "; p=$(cat '" + safePid + "' 2>/dev/null);"
            + " rm -f '" + safePid + "' " + PodcastLogic.shQuote(_recStopFile) + ";"
            + " if [ -n \"$p\" ]; then ours=; held=; for f in " + PodcastLogic.shQuote(_recUrlBase + "-") + "*; do"
            + " [ -f \"$f\" ] && [ \"/proc/$p/fd/3\" -ef \"$f\" ] && { ours=1; held=$f; break; }; done;"
            + " if [ -z \"$ours\" ] && grep -qx ffmpeg \"/proc/$p/comm\" 2>/dev/null; then"
            + " parent=$(awk '/^PPid:/{print $2}' \"/proc/$p/status\" 2>/dev/null);"
            + " grep -qzF ': REC_START;' \"/proc/$parent/cmdline\" 2>/dev/null"
            + " && grep -qzF -- " + PodcastLogic.shQuote(legacyPidWrite) + " \"/proc/$parent/cmdline\" 2>/dev/null && ours=1; fi;"
            + " if [ -n \"$ours\" ]; then sig=TERM;"
            + " grep -qzxF nut \"/proc/$p/cmdline\" 2>/dev/null && grep -qzxF pipe:1 \"/proc/$p/cmdline\" 2>/dev/null && sig=KILL;"
            + " kill \"-$sig\" \"$p\" 2>/dev/null;"
            // The old shell deletes the pid files on its way out and its own
            // address file last. Until then those names are not free: the
            // next recording's pid would go too, and Stop would miss it. A
            // file no process has open belongs to a shell killed outright.
            + " i=0; while [ -n \"$held\" ] && [ -e \"$held\" ] && [ \"$i\" -lt 50 ]; do busy=;"
            + " for q in /proc/[0-9]*/fd/3; do [ \"$q\" -ef \"$held\" ] && { busy=1; break; }; done;"
            + " [ -n \"$busy\" ] || break; sleep 0.1; i=$((i+1)); done; fi; fi; true");
    }

    // Rewriting a long file can take a minute. Give the schedule its turn
    // as soon as the old recorder is stopped, while this command is still out.
    function _recoverRecordings() {
        app.exec(": REC_RECOVER; "
            + RecLogic.recoverLine(app.downloadDirPath, _recUrlBase, app._mprisId, _recBornMs, _recFinisher)
            // Address files a session before this one left behind, a crash
            // among them, and the one name older versions wrote under. A
            // recording of this session is never older than the session,
            // so this line can run as late as it likes.
            + RecLogic.olderFilesLine(PodcastLogic.shQuote(_recUrlBase + "-"), _recBornMs, 0,
                                      app.downloadDirPath + "/.onair-" + app._mprisId + "-")
            + "rm -f " + PodcastLogic.shQuote(_recUrlBase) + "; true");
    }

    // The engine's half of the recording exec round-trips.
    function handleExec(cmd, stdout, stderr, exitCode) {
            if (cmd.indexOf(": REC_URL ") === 0) {
            // An answer for a recording called off since, with another one
            // waiting by now. Taken for that one's, a late yes started its
            // capture before its own address was written and a late no
            // reported it failed. The gap is one shell round trip, about
            // 1 ms measured.
            if (parseInt(cmd.substring(10), 10) !== _recGen) return true;
            var recJob = _recPending;
            _recPending = null;
            // Called off in the gap (a stop, a station switch): recStop
            // already settled the state, and starting now would record
            // the address of a station the user has left.
            if (!recJob) return true;
            if ((stdout || "").indexOf("__REC_URL_OK__") === -1) {
                app.notify(i18n("Recording failed"), recJob.station, "dialog-error");
                _recFinishAborted(false);
                return true;
            }
            app.exec(recJob.cmd);
            if (recJob.announce)
                app.notify(i18n("Scheduled recording started"), recJob.station, "media-record");
            return true;
        }
            if (cmd.indexOf(": REC_PROBE ") === 0) {
            var probeGen = parseInt(cmd.substring(12), 10);
            if (probeGen !== _recGen) return true;
            _recProbeInFlight = false;
            if (recording && (stdout || "").indexOf("__REC_ON_DISK__") !== -1) recOnDisk = true;
            return true;
        }
            if (cmd.indexOf(": REC_FINISH;") === 0) {
            if (stderr) console.log("[ARP] " + String(stderr).trim());
            return true;
        }
            if (cmd.indexOf(": REC_CLEAN;") === 0) {
            Qt.callLater(_recScheduleTick);
            _recoverRecordings();
            return true;
        }
            if (cmd.indexOf(": REC_RECOVER;") === 0) return true;
            if (cmd.indexOf(": REC_START;") === 0) {
            if (_recRetryRefused(stdout, stderr)) return true;
            var recKept = (stdout || "").indexOf("__REC_KEPT__") !== -1;
            var recFile = recKept ? _recPart : _recFilePath;
            // The time since the file appeared, and whether it was seen to
            // appear at all: a clock that never started is no witness.
            _countElapsed(Date.now());
            if (recOnDisk) _countCaptured(Date.now());
            var recHeard = recCapturedSec - _recCapturedSlept;
            var recClock = recOnDisk ? recHeard : NaN;
            var recElapsed = recElapsedSec - _recElapsedSlept;
            var recWanted = _recDurationSec;
            var recWasScheduled = _recScheduled;
            var recSchedKey = _recActiveSchedKey;
            var recWasStopRequested = _recStopRequested;
            var recOverran = _recOverran;
            recording = false;
            recOnDisk = false;
            _recScheduled = false;
            _recStopRequested = false;
            _recOverran = false;
            _recActiveSchedKey = "";
            _recUrl = "";
            _recFilePath = "";
            _recTracksPath = "";
            var recOut = stdout || "";
            var recName = recFile.substring(recFile.lastIndexOf("/") + 1);
            // Success is judged on evidence, not on "the file is not empty":
            //   • a user stop / the duration cap ending the recording is fine;
            //   • anything that ends the recording early on its own (stream
            //     died, disk full) is an interruption, whatever ffmpeg's rc;
            //   • a file far too small for its duration (< ~10 KB/min — real
            //     audio is at least 60 KB/min) is a broken capture;
            //   • the time running out proves nothing by itself: a capture
            //     that connected late, or stalled, ends on time with a
            //     fraction of the audio, and that is an interruption too.
            var recDone = recOut.indexOf("__REC_DONE__") !== -1;
            // On its own once the capture is over, so the next one is not
            // kept waiting.
            var finish = recDone || recKept ? RecLogic.finishCommand(_recFinisher, recFile) : "";
            if (finish !== "") app.exec(finish + " # " + app.nextSeq());
            // The file's own length when the shell could read it. The toast
            // names what is in the file, so it reads this before the clock.
            var recMedia = RecLogic.mediaSeconds(recOut);
            var recDur = RecLogic.elapsedText(RecLogic.heardSeconds(recMedia, recHeard));
            var recShort = RecLogic.fallsShort(recWanted, recMedia, recClock);
            var recBytesM = recOut.match(/__REC_DONE__ rc=(-?\d+) bytes=(\d+)/);
            var recRc = recBytesM ? parseInt(recBytesM[1], 10) : -1;
            var recBytes = recBytesM ? parseInt(recBytesM[2], 10) : 0;
            // A station's initial burst can carry the entire remaining
            // programme before that many seconds pass on the wall clock.
            // The file's length comes in rounded down.
            var recRanFull = recMedia >= recWanted - 1 || recElapsed >= recWanted - 5;
            var sizeSeconds = recWasScheduled && recWanted < 60 ? recWanted : Math.max(60, recElapsed);
            var recTooSmall = recBytes < sizeSeconds / 60 * 10240;
            // A capture the tick had to stop past its window is a file with
            // a hole in it or with the next programme on its end: interrupted.
            var recOk = recDone && !recOverran
                        && (recWasStopRequested || (recRanFull && recRc === 0 && !recShort))
                        && !recTooSmall;
            // The copier reached its own limit (RecLogic.jumpCheck): the whole
            // length is in the file, and the reader's cut write is no failure.
            recOk = recOk || (recDone && !recOverran && !recTooSmall && recOut.indexOf("__REC_FULL__") !== -1);
            var recInterrupted = recDone && !recOk;
            var recTitle = "", recText, recIcon;
            if (recOut.indexOf("__NO_FFMPEG__") !== -1) {
                recTitle = i18n("ffmpeg is not installed");
                recText = i18n("Install ffmpeg to record radio.");
                recIcon = "dialog-warning";
            } else if (recOut.indexOf("__NO_CURL__") !== -1) {
                // curl fetches the stream so the address never rides on a
                // command line — no curl, no recording.
                recTitle = i18n("curl is not installed");
                recText = i18n("Install curl to record radio.");
                recIcon = "dialog-warning";
            } else if (recOut.indexOf("__REC_NOSPACE__") !== -1) {
                recTitle = i18n("Not enough disk space for this recording");
                recText = i18n("Free some space in %1 and try again.", app.downloadDirPath);
                recIcon = "dialog-warning";
            } else if (recKept) {
                recTitle = i18n("Recording interrupted (%1 captured)", recDur);
                recText = recFile;
                recIcon = "dialog-warning";
            } else if (RecLogic.calledOff(recWasStopRequested, recOverran, recDone)) {
                // Stopped before anything was on disk, by the mark or by the
                // signal. That is what was asked for, and there is no word
                // for it: recTitle stays empty.
            } else if (recOk) {
                recTitle = i18n("Recording saved ✓ (%1)", recDur);
                recText = recName;
                recIcon = "media-record";
            } else if (recInterrupted) {
                recTitle = i18n("Recording interrupted (%1 captured)", recDur);
                recText = recTooSmall
                    ? i18n("%1 — the file is much smaller than expected.", recName)
                    : recName;
                recIcon = "dialog-warning";
            } else {
                recTitle = i18n("Recording failed");
                recText = ((stderr || "").split("\n").filter(function(l){ return l.trim() !== ""; })[0] || i18n("The stream could not be captured.")).substring(0, 120);
                recIcon = "dialog-error";
            }
            // A missing tool is a missing tool — curl counts like ffmpeg:
            // neither will appear inside a recording window.
            var recNoFfmpeg = recOut.indexOf("__NO_FFMPEG__") !== -1
                              || recOut.indexOf("__NO_CURL__") !== -1;
            var recNoSpace = recOut.indexOf("__REC_NOSPACE__") !== -1;
            // A near-instant failure (ffmpeg absent, mkdir/disk failure,
            // stream refused at once) is what storms — a real capture
            // that ran a while and got interrupted is not. Only the
            // former earns backoff; the latter resumes right away.
            // A capture that held the connection but wrote nothing is not
            // the latter: measured on a host that answers, keeps the socket
            // open past five seconds and closes clean with an empty file,
            // the resume road erased its own counter and relaunched on the
            // next tick — a toast and a process per tick for the whole
            // window, which is exactly what the backoff exists to stop.
            var recFailedFast = !recOk && !recWasStopRequested
                                && (recNoFfmpeg || recElapsed < 5 || !recDone || recTooSmall);
            // A front door that failed is not news: the saved address takes
            // the programme over at once.
            var recDoorFailed = recWasScheduled && _recViaDoor
                                && RecLogic.doorFailed(recOut, recWasStopRequested, recOk, recFailedFast,
                                                       RecLogic.heardSeconds(recMedia, recClock));
            if (recDoorFailed) recTitle = "";
            if (recTitle !== "") app.notify(recTitle, recText, recIcon, recOk || recKept ? recFile : "");
            if (recWasScheduled && recSchedKey) {
                // A door that failed hands the next go to the saved address,
                // as playback does. If that fails too, the door is asked again.
                if (recFailedFast || recDoorFailed)
                    _recDoorEmpty[recSchedKey] = recDoorFailed;
                if (recOk || recWasStopRequested) {
                    // The occurrence is done — move the entry forward (or
                    // drop a "once") only NOW, after the actual outcome.
                    _recRetryCount = TableLogic.without(_recRetryCount, recSchedKey);
                    _recRetryAfter = TableLogic.without(_recRetryAfter, recSchedKey);
                    _recSchedAdvance(recSchedKey);
                } else if (recNoFfmpeg || recNoSpace) {
                    // ffmpeg (or the missing disk space) will not appear
                    // inside this window — retrying is pointless. Give up
                    // on the occurrence with the one toast already shown,
                    // and advance it.
                    _recRetryCount = TableLogic.without(_recRetryCount, recSchedKey);
                    _recRetryAfter = TableLogic.without(_recRetryAfter, recSchedKey);
                    _recSchedAdvance(recSchedKey);
                } else if (recDoorFailed) {
                    // No wait and no second word: the look that follows this
                    // answer opens the saved address.
                    _recStartTold = recSchedKey;
                } else if (recFailedFast) {
                    // Back off: 30 s, then doubling to 4 min, and after
                    // six straight fast failures let the window age into
                    // "missed" rather than keep pounding a dead stream.
                    var rc = (_recRetryCount[recSchedKey] || 0) + 1;
                    _recRetryCount[recSchedKey] = rc;
                    if (rc >= 6) {
                        _recRetryAfter[recSchedKey] = Date.now() + 3600000;
                    } else {
                        _recRetryAfter[recSchedKey] =
                            Date.now() + Math.min(240000, 30000 * Math.pow(2, rc - 1));
                    }
                } else {
                    // A real interruption mid-window (stream died after
                    // recording a while): resume with the remaining time.
                    _recRetryCount = TableLogic.without(_recRetryCount, recSchedKey);
                    _recRetryAfter = TableLogic.without(_recRetryAfter, recSchedKey);
                }
            }
            return true;
        }
        return false;
    }
}
