// SPDX-FileCopyrightText: 2026 Egon Greenberg
// SPDX-License-Identifier: LGPL-2.0-or-later
import QtQuick
import "PodcastLogic.js" as PodcastLogic
import "SeqLogic.js" as SeqLogic

QtObject {
    id: clock
    required property var app
    property string pending: ""
    property string probe: ""
    property int tries: 0
    property double asked: 0
    property bool buffered: false
    property double opened: 0
    property double earliest: 0
    property double latest: 0
    property double zeroAt: 0   // the second position zero stands for, as last reported
    readonly property bool tap: buffered && probe !== ""
    property double songEnd: -1
    property var airing: null

    // A tap starts with the first packet in its local file. A direct HLS
    // player can start anywhere in the broadcaster's initial live window.
    function open(station, bufferPath, now) {
        pending = "";
        probe = "";
        tries = 0;
        earliest = latest = zeroAt = 0;
        songEnd = -1;
        airing = null;
        if (!/^https?:\/\/aud-stream-hitmix\.nm-elemental\.nelonenmedia\.fi\/playlist(?:-256000)?\.m3u8$/.test(station)) return;
        opened = now;
        buffered = !!bufferPath;
        var script = Qt.resolvedUrl("hlsanchor.py").toString().substring(7);
        probe = ": HLS_CLOCK; python3 " + PodcastLogic.shQuote(script)
                + (buffered ? " " + PodcastLogic.shQuote(bufferPath) : " --native " + opened);
        ask(now);
    }

    function ask(now) {
        ++tries;
        asked = now;
        pending = " # " + app.nextSeq();
        app.exec(probe + pending);
    }

    function accept(cmd, stdout, now) {
        if (cmd.indexOf(": HLS_CLOCK;") !== 0) return false;
        if (!pending || !cmd.endsWith(pending)) return true;
        pending = "";
        var elapsed = (now - opened) / 1000;
        var words = stdout.trim().split(/\s+/);
        var exact = words.length === 2;
        if (elapsed < 0 || elapsed > 30 || (!exact && (buffered || words.length !== 3))) return true;
        var first = Number(words[0]), last = Number(words[1]), segment = Number(words[2]);
        if (!(first > 0 && last >= first && last <= now / 1000 + 1
              && now / 1000 - first <= 180 && last - first <= 120)) return true;
        if (exact ? first !== last : !(segment > 0 && segment <= last - first)) return true;
        // The manifest may roll while the source opens and the copy arrives.
        earliest = exact ? first : first - elapsed - segment;
        latest = last;
        return true;
    }

    // Report only time ranges supported by the playing decoder. During
    // startup Qt may hold its position at zero while it finds the first PTS.
    function options(position, now) {
        // A new writer may not have produced its first cluster yet. Retry on
        // ordinary title polls while its opening can still be in the manifest.
        if (probe && !pending && !earliest && tries < 3 && now - asked >= 1000 && now - opened < 24000) ask(now);
        if (!(earliest > 0 && position > 0 && isFinite(position))) return "";
        // Two reads of one playback differ by milliseconds and every new range is a new
        // command name, so a read within a quarter of a second of the last one repeats it.
        var zero = zeroAt = SeqLogic.steady(zeroAt, (now - position) / 1000, 0.25);
        // The programme date and Qt's audible position have limited precision.
        var shortest = Math.max(0, zero - latest - 1);
        var longest = zero - earliest + 1;
        // The same buffer can resume up to four hours behind its live start.
        // The playlist reader still requires an actual entry for that time.
        if (!(longest >= shortest && longest <= 180 + (tap ? 4 * 3600 : 0))) return "";
        return " --air-delay " + shortest.toFixed(3) + " " + longest.toFixed(3);
    }

    function allowSong(track, cmd) {
        if (!tap) return true;
        var delay = / --air-delay (\d+(?:\.\d+)?) \d+(?:\.\d+)? # ICYGEN /.exec(cmd);
        if (!delay || !track.until) return false;
        // The reader rounds down the broadcast end plus this poll's shortest
        // delay. Undo the addition: two estimates of one airing differ by < 1 s.
        var end = track.until - Number(delay[1]) * 1000;
        if (airing && airing.closed && airing.artist === track.artist && airing.title === track.title
                && Math.abs(airing.end - end) < 1000) return false;
        airing = { artist: track.artist, title: track.title, end: end, closed: false };
        return true;
    }

    function finishSong() {
        if (airing) airing.closed = true;
        app.metadata = "";
    }
}
