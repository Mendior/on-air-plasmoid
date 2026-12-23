/*
 *  SPDX-FileCopyrightText: 2026 Egon Greenberg
 *
 *  SPDX-License-Identifier: LGPL-2.0-or-later
 */
// Who else plays into the combined output and its speakers. The idle clock asks
// before it takes the output down, because the sound server then moves every
// stream in it to a speaker at the stream's own level: from a group at 15 %
// that is, by the volume curve, about 50 dB louder. The speakers it goes back
// to are turned down by as much (LevelHold.js), and a call that plays straight
// into one of them would fall from 35 % to 6 %.
.pragma library

// One shell line: the sinks, the streams and the clients, closed by END only
// when all three answered. HOST is the process that ran it, the widget's own.
var QUESTION = "sinks=$(timeout 5 pactl list short sinks)"
    + " && streams=$(timeout 5 pactl list sink-inputs)"
    + " && clients=$(timeout 5 pactl list clients)"
    + " && printf 'HOST %s\\n%s\\n%s\\n%s\\nEND\\n' \"$PPID\" \"$sinks\" \"$streams\" \"$clients\"";

// True only when the reply is whole, no other program plays into one of
// `speakers`, and every stream in the group's sink is the widget's own: one of
// its loopback modules, or the one stream its paused player keeps (Qt neither
// corks nor closes it until the player stops).
function alone(reply, sink, modules, paused, speakers) {
    var lines = String(reply || "").replace(/\s+$/, "").split("\n");
    if (lines.pop() !== "END") return false;
    var host = "", group = "", direct = [], streams = [], clients = {}, block = null;
    for (var i = 0; i < lines.length; i++) {
        var line = lines[i], m;
        if ((m = /^HOST (\d+)$/.exec(line))) host = m[1];
        else if (/^Sink Input #\d+$/.test(line)) streams.push(block = {});
        else if ((m = /^Client #(\d+)$/.exec(line))) clients[m[1]] = block = {};
        else if (block === null) {
            var cols = line.split("\t");
            if (cols[1] === sink) group = cols[0];
            else if (speakers.indexOf(cols[1]) >= 0) direct.push(cols[0]);
        } else if ((m = /^\t(Sink|Owner Module|Client): (\d+)$/.exec(line))) {
            // The first one is pactl's: a title printed below cannot move its stream.
            if (block[m[1]] === undefined) block[m[1]] = m[2];
        } else if ((m = /^\t\tapplication\.process\.id = "(\d+)"$/.exec(line))) {
            if (block.pid === undefined) block.pid = m[1];
        }
    }
    if (host === "" || group === "") return false;
    var spare = paused === true ? 1 : 0;
    for (var s = 0; s < streams.length; s++) {
        var stream = streams[s];
        if (stream.Sink === undefined) return false;
        if ((modules || []).indexOf(stream["Owner Module"]) >= 0) continue;
        // A native PipeWire stream may name its process on its client only.
        var pid = stream.pid || (clients[stream.Client] || {}).pid;
        if (stream.Sink === group ? pid !== host || spare-- < 1
                                  : pid !== host && direct.indexOf(stream.Sink) >= 0) return false;
    }
    return true;
}
