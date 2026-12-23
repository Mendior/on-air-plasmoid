/*
 *  SPDX-FileCopyrightText: 2026 Egon Greenberg
 *
 *  SPDX-License-Identifier: LGPL-2.0-or-later
 */
// Keeping the room as loud when the combined output goes away.
//
// What reaches a speaker is the group's level times the speaker's own, on a
// cubic curve, so the percentages multiply. Without the group the speaker has
// to stand at that product, or the next sound out of it is louder by the whole
// group level: measured -71.7 dBFS with a group at 15 % and -21.3 without it.
// Here are the shell lines that turn speakers down before anything can reach
// them, the memory of what was turned down, and the lines that give it back at
// the next switch on. SyncEngine.qml decides when.
.pragma library
.import "PodcastLogic.js" as PodcastLogic

// ── the memory ───────────────────────────────────────────────────────────
// [{ sink, before, set }], levels as pactl prints them, one number for each
// channel. They end up on a command line, so nothing but numbers is read.
var _LEVELS = /^\d+( \d+)*$/;

function list(json) {
    var all;
    try { all = JSON.parse(json || "[]"); } catch (e) { return []; }
    if (!Array.isArray(all)) return [];
    return all.filter(function (e) {
        return !!e && typeof e.sink === "string" && e.sink !== ""
            && typeof e.before === "string" && _LEVELS.test(e.before)
            && typeof e.set === "string" && _LEVELS.test(e.set);
    });
}

// The memory with a shell's HELD lines added, or json itself when it had none.
// A shell names a speaker before it sets the level and again after it, and the
// last word counts.
function held(json, reply) {
    var lines = String(reply || "").split("\n");
    var said = Object.create(null), order = [];
    for (var i = 0; i < lines.length; i++) {
        var m = /^HELD\t([^\t]+)\t(\d+(?: \d+)*)\t(\d+(?: \d+)*)$/.exec(lines[i]);
        if (!m) continue;
        if (!said[m[1]]) order.push(m[1]);
        said[m[1]] = { "sink": m[1], "before": m[2], "set": m[3] };
    }
    if (order.length === 0) return json;
    var kept = list(json);
    for (var j = 0; j < order.length; j++) {
        var now = said[order[j]], at = -1;
        for (var k = 0; k < kept.length; k++) if (kept[k].sink === now.sink) at = k;
        // Turned down from where an earlier turn down left it: the level to
        // give back is still the one from before the first.
        if (at >= 0 && kept[at].set === now.before) now.before = kept[at].before;
        if (at >= 0) kept[at] = now;
        else kept.push(now);
    }
    return JSON.stringify(kept);
}

// The memory without the speakers a give-back shell is done with.
function released(json, reply) {
    var done = Object.create(null);
    var lines = String(reply || "").split("\n");
    for (var i = 0; i < lines.length; i++) {
        var m = /^(?:FREED|MOVED)\t([^\t]+)$/.exec(lines[i]);
        if (m) done[m[1]] = true;
    }
    var all = list(json);
    var kept = all.filter(function (e) { return !done[e.sink]; });
    return kept.length === all.length ? json : JSON.stringify(kept);
}

// ── the shell ────────────────────────────────────────────────────────────

function _q(s) { return PodcastLogic.shQuote(s); }

// A speaker's level, one number for each channel, nothing when it is not there.
var _LVL = "lvl() { pactl get-sink-volume \"$1\" 2>/dev/null | grep -o '[0-9]*%' | tr -d % | paste -sd' ' -; };";

// low() turns one speaker down to its share of a group at $m percent, once. One
// that an earlier teardown left there is not turned down again. It is named
// before the level is set, so a shell that is cut off still leaves the memory.
function _lowering(memory) {
    var was = "", mem = list(memory);
    for (var i = 0; i < mem.length; i++) was += _q(mem[i].sink) + ") echo " + _q(mem[i].set) + ";; ";
    var say = " printf 'HELD\\t%s\\t%s\\t%s\\n' \"$1\" \"$v\" ";
    return _LVL + " was() { case $1 in " + was + "esac; }; seen=;"
        + " low() { case $1 in ''|onair_combined*) return;; esac;"
        + " case \" $seen \" in *\" $1 \"*) return;; esac; seen=\"$seen $1\";"
        + " v=$(lvl \"$1\"); [ -n \"$v\" ] || return;"
        + " [ \"$v\" = \"$(was \"$1\")\" ] && return;"
        + " n=; for c in $v; do k=$(( (c * m + 99) / 100 )); [ \"$k\" -lt 1 ] && k=1;"
        + " [ \"$k\" -gt 100 ] && k=100; n=\"$n $k\"; done; n=${n# };"
        + " [ \"$n\" = \"$v\" ] && return;"
        + say + "\"$n\";"
        + " pactl set-sink-volume \"$1\" $(printf '%s%% ' $n) 2>/dev/null;"
        + " r=$(lvl \"$1\"); [ -n \"$r\" ] && [ \"$r\" != \"$v\" ] &&" + say + "\"$r\"; };";
}

// A measurement keeps every speaker at its park until its own shell has put the
// levels back and removed this file: up to 0.8 s for it.
function _parkWait(park) {
    return " i=0; while [ -e " + park + " ] && [ \"$i\" -lt 8 ]; do sleep 0.1; i=$((i+1)); done;";
}

// The step between reading the group and unloading it. A group built again
// under the same name in the meantime is left alone. 1.5 s at the outside:
// "off" is the listener's word and a speaker that does not answer cannot hold
// it up.
function _turnDown(o) {
    var fallback = o.pct >= 1 ? Math.min(100, Math.round(o.pct)) : 100;
    var members = "";
    for (var i = 0; i < o.members.length; i++) members += " low " + _q(o.members[i]) + ";";
    var script = "d=$1; m=$2; [ -n \"$m\" ] || m=" + fallback + "; [ \"$m\" -lt 100 ] || exit 0; "
        + _lowering(o.memory)
        // What follows the default hears the group only while it is the default.
        + " def=$d; [ \"$d\" = " + _q(o.group) + " ] && def=" + _q(o.before) + ";"
        + " [ -n \"$def\" ] && [ -n \"$(lvl \"$def\")\" ] || def=;"
        + " w=" + _q(o.output) + "; [ -n \"$w\" ] && [ -n \"$(lvl \"$w\")\" ] || w=$def;"
        // With no default to go back to the server picks: every member then.
        + " if [ \"$d\" = " + _q(o.group) + " ]; then low \"$def\"; [ -n \"$def\" ] || {" + members + " :; }; fi;"
        + " low \"$w\";";
    return " if pactl list short modules 2>/dev/null | cut -f1 | grep -Fxq " + _q(o.module)
        + " || ! pactl list short sinks 2>/dev/null | cut -f2 | grep -Fxq " + _q(o.group) + "; then"
        + (o.measuring ? " sleep 0.3;" : "")
        + _parkWait(o.park)
        + " [ -e " + o.park + " ] || timeout 1.5 sh -c " + _q(script) + " sh \"$d\" \"$cm\";"
        + (o.before !== "" ? " [ \"$d\" = " + _q(o.group) + " ] && pactl set-default-sink " + _q(o.before) + " 2>/dev/null;" : "")
        + " fi;";
}

// A teardown's whole command, "" when there is nothing to take down.
//
// o.group      the combined sink's name
// o.module     the id of its own module
// o.unload     the unload commands for all of its modules
// o.before     the default from before the group, "" when unknown
// o.output     the output the widget goes back to, "" to follow the default
// o.members    the group's speakers
// o.memory     cfg.combineHeld
// o.pct        the remembered group level, 0 when there is none
// o.held       the group's level is not the listener's own right now
// o.measuring  a calibration or a check is at the speakers
// o.lower      turn speakers down (not at logout, where no answer is read)
// o.park       the file a measurement keeps the levels in
// o.mark       the file a teardown stamps with o.now, so that a give-back still
//              out stands down
function teardownShell(o) {
    if (o.unload === "" && o.before === "") return "";
    var sh = o.lower ? "[ -n \"$XDG_RUNTIME_DIR\" ] && echo " + o.now + " > " + o.mark + "; " : "";
    // The default AND the group's level are read BEFORE the unloads: destroying
    // the combined sink makes WirePlumber re-point the default on its own, and
    // the level the volume keys trimmed all evening dies with the sink. It is
    // echoed back and remembered, so the next enable's ramp ends where the
    // listener left the room and not at a 100 % they never chose.
    // o.held answers "is a measurement running now", which is not the whole
    // question: a cancelled or guard-expired run clears the flags while its
    // shell is still walking the restore, and the read then caught the 100 %
    // park. The park file is deleted only once the levels are back.
    sh += "d=$(pactl get-default-sink 2>/dev/null);"
        + (o.held ? " " :
           " if [ -z \"$XDG_RUNTIME_DIR\" ] || [ ! -e " + o.park + " ]; then"
           + " cm=$(pactl get-sink-volume " + o.group
           + " 2>/dev/null | grep -o '[0-9]*%' | head -1 | tr -d '%');"
           + " [ -n \"$cm\" ] && echo \"MASTER $cm\"; fi;")
        + (o.lower ? _turnDown(o) : "")
        + " " + o.unload;
    // The default goes back only if it is still OURS to hand back: one the
    // listener moved elsewhere mid-session is their word. And only once the
    // group is gone for good: a switch on right behind this rebuilds it under
    // the same name, and this shell, still walking its tail, would take the
    // default off the live new group.
    if (o.before !== "")
        sh += "[ \"$d\" = \"" + o.group + "\" ]"
            + " && ! pactl list short sinks 2>/dev/null | cut -f2 | grep -Fxq '" + o.group + "'"
            + " && pactl set-default-sink " + _q(o.before) + " 2>/dev/null; ";
    return sh;
}

// The panel restart. The sweep is about to destroy a group the last session
// left as the default, and the default goes back to the output from before it.
// Answers the lines that go before the sweep and those that go after it.
//
// o.before, o.output, o.memory, o.pct, o.park as above; o.volume the widget's
// own level, which is all there is to go by when the group's was never read.
function restartShell(o) {
    if (o.before === "") return ["", ""];
    var back = " pactl set-default-sink " + _q(o.before) + " 2>/dev/null;";
    var clamp = " pactl set-sink-volume " + _q(o.before) + " "
              + Math.max(0, Math.min(100, Math.round(o.volume !== undefined ? o.volume : 75))) + "% 2>/dev/null;";
    var mine = " case \"$d\" in onair_combined*)";
    if (!(o.pct >= 1)) return ["", mine + back + clamp + "; esac;"];
    var script = "m=" + Math.min(100, Math.round(o.pct)) + "; [ \"$m\" -lt 100 ] || exit 0; "
               + _lowering(o.memory) + " low " + _q(o.before) + "; low " + _q(o.output) + ";";
    return [mine + _parkWait(o.park)
            + " if [ -e " + o.park + " ]; then" + clamp + " else timeout 1.5 sh -c " + _q(script) + "; fi;"
            + back + "; esac;", ""];
}

// Which streams are the widget's own and where each one plays, as "stream sink"
// numbers: h is the process that runs the shell, and a native PipeWire stream
// may name its process on its client only.
var _OWN = '/^Client #/ { c = substr($2, 2); i = "" }'
    + ' /^Sink Input #/ { i = substr($3, 2); c = "" }'
    + ' i != "" && /^\\tSink: / { if (!(i in at)) at[i] = $2 }'
    + ' i != "" && /^\\tClient: / { if (!(i in by)) by[i] = $2 }'
    + ' /^\\t\\tapplication\\.process\\.id = "/ { p = $3; gsub(/"/, "", p);'
    + ' if (i != "") { if (!(i in pid)) pid[i] = p } else if (c != "") of[c] = p }'
    + ' END { for (x in at) if (((x in pid) ? pid[x] : of[by[x]]) == h) print x, at[x] }';

// Gives every remembered speaker that still stands where it was put its own
// level back and names it. One moved since is the listener's; one that is away
// or refuses is not named, so it stays remembered. `unless` is shell that
// returns when the speaker, $s, has to stay down.
function _freeing(memory, unless) {
    var calls = "", mem = list(memory);
    for (var i = 0; i < mem.length; i++)
        calls += " free " + _q(mem[i].sink) + " " + _q(mem[i].set) + " " + mem[i].before + ";";
    return _LVL
        + " free() { s=$1; was=$2; shift 2; v=$(lvl \"$s\"); [ -n \"$v\" ] || return;"
        + " [ \"$v\" = \"$was\" ] || { printf 'MOVED\\t%s\\n' \"$s\"; return; };"
        + unless
        + " pactl set-sink-volume \"$s\" $(printf '%s%% ' \"$@\") 2>/dev/null && printf 'FREED\\t%s\\n' \"$s\"; };"
        + calls + " ";
}

// An alarm with no group to ring in: the speakers at their own levels, or a
// group at 15 % switched off in the evening leaves the morning at 6 %. Once it
// is answered they go back to where the evening left them, and the memory
// waits for the next switch on as before. One that stands anywhere else is the
// listener's.
function ringShell(memory) { return _moving(memory, "set", "before"); }
function hushShell(memory) { return _moving(memory, "before", "set"); }
function _moving(memory, from, to) {
    var calls = "", mem = list(memory);
    for (var i = 0; i < mem.length; i++)
        calls += " put " + _q(mem[i].sink) + " " + _q(mem[i][from]) + " " + mem[i][to] + ";";
    return calls === "" ? "" : _LVL + " put() { s=$1; at=$2; shift 2; [ \"$(lvl \"$s\")\" = \"$at\" ] || return;"
        + " pactl set-sink-volume \"$s\" $(printf '%s%% ' \"$@\") 2>/dev/null; };" + calls + " ";
}

// The next switch on, once the streams are on the group: the levels go back.
// Not while the default or the widget still plays straight into the speaker.
//
// o.memory, o.group, o.park, o.mark, o.now as above; o.joined the widget is
// routed to the group, so a stream of its own left behind is moved there.
function giveBackShell(o) {
    return "sleep 0.3; [ -e " + o.park + " ] && exit 0;"
        // Switched off again since this was sent: the levels stay down.
        + " stale() { t=$(cat " + o.mark + " 2>/dev/null); [ \"${t:-0}\" -ge " + o.now + " ] 2>/dev/null; };"
        + " pactl list short sinks 2>/dev/null | cut -f2 | grep -Fxq " + _q(o.group) + " || exit 0;"
        + " stale && exit 0;"
        + " def=$(pactl get-default-sink 2>/dev/null);"
        + " ours=$({ pactl list clients; pactl list sink-inputs; } 2>/dev/null | awk -v h=\"$PPID\" " + _q(_OWN) + ");"
        + " " + _freeing(o.memory, " [ \"$s\" = \"$def\" ] && return;"
            + " n=$(pactl list short sinks 2>/dev/null | awk -F'\\t' -v s=\"$s\" '$2 == s { print $1 }');"
            + " for x in $(printf '%s\\n' \"$ours\" | awk -v n=\"$n\" '$2 == n { print $1 }'); do "
            + (o.joined ? "pactl move-sink-input \"$x\" " + _q(o.group) + " 2>/dev/null || return;" : "return;")
            + " done; stale && return;");
}
