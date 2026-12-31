// SPDX-FileCopyrightText: 2026 Egon Greenberg
// SPDX-License-Identifier: LGPL-2.0-or-later
// The sync engine's state machine, driven end to end through a mock app and
// a mock config — the exact seam SyncEngine.qml was extracted to create.
// Everything here used to be untestable inside main.qml: enable/disable
// round-trips, superseded-generation acks, the loopback shell command
// construction (quoting, delays, channel maps), the calibration loudness
// math with its cubic fold-back, the join watchdog's kick cycle and the
// default-sink steal watch.
//
// The mocks are QtObjects, not plain JS objects: a JS object handed through
// createObject's initial properties is copied, and the engine would write
// into a twin the assertions never see.
import QtQuick
import QtTest

import "../../package/contents/ui"
import "../../package/contents/ui/SeqLogic.js" as SeqLogic

Item {
    id: harness

    // Engine notifications call i18n(); qmltestrunner has no KLocalizedContext,
    // so the scope chain finds this stand-in (production resolves the real one
    // from the plasmoid context — main.qml defines no such function).
    function i18n(s) {
        var out = s;
        for (var i = 1; i < arguments.length; i++)
            out = out.replace("%" + i, arguments[i]);
        return out;
    }

    Component {
        id: engineComp
        SyncEngine {}
    }

    Component {
        id: mockAppComp
        QtObject {
            property var execLog: []
            property int seqN: 0
            property var notes: []
            property var lastOutputDevice: null
            property int btListed: 0
            property var castApplied: []
            property bool playing: false
            property bool anythingPlaying: false
            property bool thrifty: false
            property bool recording: false
            property bool alarmEngaged: false
            property var mediaDevs: ({ audioOutputs: [] })
            // A QtObject, not a plain JS object: the engine's volume observer
            // needs a real volumeChanged signal to fire, exactly as the live
            // AudioOutput does.
            property QtObject playerOutput: QtObject {
                property real volume: 0.5
                property var device: null
            }
            property real lastUserVolume: -1
            // Mirrors main.qml: only a deliberate gesture stamps the pending
            // pct, and it is stamped AFTER the volume write. The step flag
            // says whether it was a wheel step (folds during a park) or an
            // absolute level (applies as spoken).
            property int _pendingUserVolumePct: -1
            property bool _pendingUserVolumeStep: false
            function setUserVolume(v, fromStep) {
                lastUserVolume = v;
                playerOutput.volume = Math.max(0, Math.min(1, v));
                _pendingUserVolumeStep = fromStep === true;
                _pendingUserVolumePct = Math.round(playerOutput.volume * 100);
            }
            property string instanceId: "7"
            property string _btConnectingMac: ""
            property string _btPairingMac: ""
            property string _btPendingSinkName: ""
            // notifyThrows replays the 2026.18 disease: the autoDelete'd
            // KNotification self-destructed after its first close and every
            // later notify() threw mid-caller. The engine must survive it.
            property bool notifyThrows: false
            function exec(cmd) { execLog.push(cmd); }
            property var rings: ({})
            function nextSeq(ring, skip) { return ring ? (rings[ring] = SeqLogic.next(rings[ring] || 0, skip)) : ++seqN; }
            // The real facade's A2DP bounce, shared with main.qml's solo
            // kick. The engine only concatenates it, so the mock needs the
            // same shape — enough of it that the kick assertions still read
            // the profile names out of the command.
            function btProfileBounceShell(mac) {
                var macU = String(mac).replace(/:/g, "_");
                return "c=bluez_card." + macU
                     + "; p=$(timeout 3 pactl list cards | awk '/Name: bluez_card." + macU + "/{f=1}"
                     + " f && /Active Profile:/{print $3; exit}');"
                     + " timeout 5 pactl set-card-profile \"$c\" off >/dev/null 2>&1; sleep 1;"
                     + " case \"$p\" in a2dp*) timeout 5 pactl set-card-profile \"$c\" \"$p\" >/dev/null 2>&1;; *) false;; esac"
                     + " || timeout 5 pactl set-card-profile \"$c\" a2dp-sink >/dev/null 2>&1"
                     + " || timeout 5 pactl set-card-profile \"$c\" a2dp_sink >/dev/null 2>&1; true";
            }
            function notify(t, x, i) {
                if (notifyThrows) throw new Error("the messenger died mid-sentence");
                notes.push({ title: t, text: x, icon: i });
            }
            function isPlaying() { return playing; }
            property int btLost: 0
            function noteBtMemberLost() { btLost++; }
            function setAudioOutputDevice(id) { lastOutputDevice = id; }
            function btList() { btListed++; }
            function _btValidMac(mac) { return /^([0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}$/.test(mac); }
            property bool castLive: false
            function castTrimActive(id) { return castLive; }
            function applyCastTrim(uuid) { castApplied.push(uuid); }
        }
    }

    Component {
        id: mockCfgComp
        QtObject {
            property int syncOffsetMs: 0
            property int syncVerifiedMs: -1
            // Mirrors config/main.xml: the ear's window is written down so a
            // panel restart inside it does not hand the room to the sweeps.
            property double syncEarSetAt: 0
            property string syncOffsetMap: "{}"
            property string syncRefLatMap: "{}"
            property string syncSweepBiasMap: "{}"
            property bool syncAutoCare: false
            // Mirrors config/main.xml's default: the sweep is on unless
            // someone turns it off.
            property bool syncUltrasonic: true
            // By-ear mode: the microphone road is refused entirely.
            property bool syncManualOnly: false
            property string syncMicName: ""
            property string deviceTrims: "{}"
            property string deviceChannels: "{}"
            property string syncExcluded: "{}"
            property string combinePrevOutput: ""
            property string combinePrevDefault: ""
            // 0 = never set, exactly as main.xml has it: the first enable then
        // inherits the machine's own level instead of ramping to full.
            property int combineMasterPct: 0
            property bool combineWanted: false
            property string audioOutputDevice: ""
            property string combineHeld: ""
        }
    }

    TestCase {
        name: "SyncEngine"

        readonly property string wired: "alsa_output.pci-0000_00_1f.3.analog-stereo"
        readonly property string wired2: "alsa_output.usb-dock.analog-stereo"
        readonly property string btSink: "bluez_output.AA_BB_CC_DD_EE_FF.1"
        readonly property string btMac: "AA:BB:CC:DD:EE:FF"

        function dev(id) { return { id: id, description: "desc of " + id }; }

        function rig(outputs, cfgProps) {
            var mock = createTemporaryObject(mockAppComp, harness);
            verify(mock !== null);
            mock.mediaDevs = { audioOutputs: outputs || [] };
            var cfg = createTemporaryObject(mockCfgComp, harness, cfgProps || {});
            verify(cfg !== null);
            var e = createTemporaryObject(engineComp, harness, { app: mock, cfg: cfg });
            verify(e !== null);
            return { e: e, mock: mock, cfg: cfg };
        }

        function activate(r) {
            // enable + a clean ack — the shortest path to a live engine.
            r.e._combineAvailable = true;
            r.e.combineOutputsEnable();
            var ok = r.e.handleExec(": PW_COMBINE " + r.e._combineLoadSeq + ";",
                                    "PREVDEF usb_dac\nNULL 77\nLB 101 " + wired
                                    + "\nLB 102 " + btSink + "\n", "");
            verify(ok);
            verify(r.e._combineActive);
            // The enable dispatches the master ramp; the real engine gets its
            // ack a beat later. Deliver it, or the engine stays in "the master
            // is mid-ramp" and every level it reads afterwards is suppressed.
            r.e.handleExec(": PW_RAMP; x", "", "");
            verify(!r.e._combineRamping);
            // The build reloaded a Bluetooth loopback, so the engine has just
            // armed the spend for the first probe (the re-roll, not the
            // room). Every scenario below starts from a settled room and
            // reads the fold itself; the rebuild tests cover the transient.
            r.e._driftSkipNext = false;
        }

        // ── enable: command construction ──────────────────────────────────

        function test_enable_builds_the_load_command() {
            var r = rig([dev(wired), dev(btSink)], { syncOffsetMs: 200 });
            r.e._combineAvailable = true;
            r.e.combineOutputsEnable();
            compare(r.mock.execLog.length, 1);
            var cmd = r.mock.execLog[0];
            verify(cmd.indexOf(": PW_COMBINE 1;") === 0);
            verify(cmd.indexOf("module-null-sink") !== -1);
            verify(cmd.indexOf("sink_name=onair_combined_7") !== -1);
            verify(cmd.indexOf("pactl set-default-sink onair_combined_7") !== -1);
            // Polite flip only — the ramp runs from the generation-checked
            // ack, never from this shell (a superseded enable's shell must
            // not ramp the next generation's sink by name).
            verify(cmd.indexOf("set-sink-volume onair_combined_7 20%") !== -1);
            verify(cmd.indexOf("for rv in") === -1);
            // The same-name sweep makes the enable idempotent against a
            // racing disable's teardown — no same-named twins.
            verify(cmd.indexOf("for sw in $(pactl list short modules") !== -1);
            verify(cmd.indexOf("awk '/onair_combined_7([^0-9]|$)/") !== -1);
            // Braced loopbacks: a failed null sink skips them ALL, or pactl
            // would attach them to the default source — the microphone.
            verify(cmd.indexOf("&& { if pactl list short sinks") !== -1);
            // The slowest device sets the schedule: wired waits the full lag,
            // the lagging Bluetooth sink itself waits nothing extra.
            verify(cmd.indexOf("sink='" + wired + "' latency_msec=260") !== -1);
            verify(cmd.indexOf("sink='" + btSink + "' latency_msec=60") !== -1);
            verify(r.e._combineWantActive);
            verify(!r.e._combineActive);       // ack not in yet
        }

        function test_no_loopback_is_born_at_a_level_the_session_manager_remembered() {
            // WirePlumber files a stream's level under "loopback-<pid>-<n>
            // output", and both halves repeat: the counter cycles 13/14/15
            // and a lingering login lands pipewire-pulse on the same pid boot
            // after boot. A handover fades the old loopback to zero before
            // cutting it, so zero is what stays on disk under its name.
            // Measured 2026-09-20: with 0.0 stored under loopback-1322-15 a
            // fresh loopback came up at 0 % / -inf dB, unmuted and running;
            // with state.restore-props=false the same name came up at 100 %
            // and a level set on it was not written back.
            function loadsAndMarks(cmd) {
                var loads = cmd.split("load-module module-loopback").length - 1;
                var marks = cmd.split("sink_input_properties=state.restore-props=false").length - 1;
                verify(loads > 0);
                compare(marks, loads);
            }
            var r = rig([dev(wired), dev(btSink)], { syncAutoCare: true });
            r.e._combineAvailable = true;
            r.e.combineOutputsEnable();
            loadsAndMarks(r.mock.execLog[r.mock.execLog.length - 1]);      // the enable

            var r2 = rig([dev(wired), dev(btSink)], { syncAutoCare: true });
            activate(r2);
            var from = r2.mock.execLog.length;
            r2.e._combineRebuildLoopbacks();
            var reloop = "";
            for (var i = from; i < r2.mock.execLog.length; i++)
                if (r2.mock.execLog[i].indexOf(": PW_RELOOP") === 0) reloop = r2.mock.execLog[i];
            loadsAndMarks(reloop);                                         // the rebuild

            // Its own rig: the rebuild above is still waiting for its ack.
            var r3 = rig([dev(wired), dev(btSink)], { syncAutoCare: true });
            activate(r3);
            r3.e.setDeviceChannel(wired, "L");
            compare(r3.e._settleQuietSwap("slider", {}, true), "swapped");
            loadsAndMarks(r3.mock.execLog[r3.mock.execLog.length - 1]);    // the quiet swap
        }

        // ── the birth flush waits for sound ───────────────────────────────
        //
        // Measured 2026-09-20 on a JBL Flip 7, five builds out of five (a
        // boot and four panel restarts): the group is built while nothing
        // plays, the shell bounces the speaker's transport 1.2 s later, and
        // when the music starts the speaker is a dead pipe — sink RUNNING,
        // loopback at 100 %, transport "active", nothing in the air. With the
        // bounce taken out of the installed copy: three builds, three live
        // speakers, no backlog. The same bounce under flowing music was
        // harmless four times and is what woke the dead pipe every time.

        function flushesIn(log, from) {
            var n = [];
            for (var i = from; i < log.length; i++)
                if (log[i].indexOf(": PW_FLUSH;") === 0) n.push(log[i]);
            return n;
        }

        function test_a_group_built_in_silence_does_not_bounce_its_bluetooth_speaker() {
            var r = rig([dev(wired), dev(btSink)]);
            r.e._combineAvailable = true;
            r.e.combineOutputsEnable();
            var cmd = r.mock.execLog[r.mock.execLog.length - 1];
            verify(cmd.indexOf(": PW_COMBINE ") === 0);
            verify(cmd.indexOf("load-module module-loopback") !== -1);
            compare(cmd.indexOf("suspend-sink"), -1);
            verify(r.e._birthFlushOwed[btSink] === true);
        }

        function test_the_owed_flush_is_paid_once_when_sound_flows() {
            var r = settleRig();
            r.mock.anythingPlaying = false;
            var from = r.mock.execLog.length;
            r.e._birthFlushTick();                          // silence: nothing yet
            compare(flushesIn(r.mock.execLog, from).length, 0);
            verify(r.e._birthFlushOwed[btSink] === true);   // and still owed
            r.mock.playing = true;
            r.mock.anythingPlaying = true;
            r.e._settleReadsLeft = 0;
            r.e._birthFlushTick();
            var paid = flushesIn(r.mock.execLog, from);
            compare(paid.length, 1);
            verify(paid[0].indexOf("suspend-sink '" + btSink + "' 1") !== -1);
            verify(paid[0].indexOf("suspend-sink '" + btSink + "' 0") !== -1);
            compare(paid[0].indexOf(wired), -1);            // the wire is left alone
            // The bounce re-rolls the transport: the room it leaves is a new
            // one and gets a settle round of its own.
            compare(r.e._settleReadsLeft, 5);
            r.e._birthFlushTick();
            compare(flushesIn(r.mock.execLog, from).length, 1);
        }

        function test_the_owed_flush_waits_out_a_busy_room() {
            var r = settleRig();
            r.mock.playing = true;
            var from = r.mock.execLog.length;
            var busy = ["_calibrating", "_verifyPending", "_combineReloopBusy", "_btKickInFlight"];
            for (var b = 0; b < busy.length; b++) {
                r.e[busy[b]] = true;
                r.e._birthFlushTick();
                r.e[busy[b]] = false;
            }
            r.mock.alarmEngaged = true;
            r.e._birthFlushTick();
            r.mock.alarmEngaged = false;
            compare(flushesIn(r.mock.execLog, from).length, 0);
            verify(r.e._birthFlushOwed[btSink] === true);
            r.e._birthFlushTick();
            compare(flushesIn(r.mock.execLog, from).length, 1);
        }

        function test_a_speaker_joining_mid_song_is_still_flushed_at_birth() {
            // The lesson the flush exists for: a loopback attached to a sink
            // that is still settling keeps a backlog it can never drain —
            // 2.3 s of permanent echo, measured. With music already flowing
            // through the group the bounce is safe and stays where it was.
            var r = rig([dev(wired), dev(wired2)], { syncAutoCare: true });
            r.e._combineAvailable = true;
            r.e.combineOutputsEnable();
            r.e.handleExec(": PW_COMBINE " + r.e._combineLoadSeq + ";",
                           "PREVDEF usb_dac\nNULL 77\nLB 101 " + wired + "\nLB 103 " + wired2 + "\n", "");
            r.e.handleExec(": PW_RAMP; x", "", "");
            r.mock.playing = true;
            r.mock.anythingPlaying = true;
            r.mock.mediaDevs = { audioOutputs: [dev(wired), dev(wired2), dev(btSink)] };
            var from = r.mock.execLog.length;
            r.e._combineRebuildLoopbacks();
            var cmd = "";
            for (var i = from; i < r.mock.execLog.length; i++)
                if (r.mock.execLog[i].indexOf(": PW_RELOOP") === 0) cmd = r.mock.execLog[i];
            verify(cmd.indexOf("suspend-sink '" + btSink + "' 1") !== -1);
            verify(r.e._birthFlushOwed[btSink] === undefined);
        }

        function test_the_join_watchdog_owes_its_flush_in_silence_and_sends_it_under_music() {
            // Connecting the speaker from the menu with nothing playing took
            // the same road to the same dead pipe.
            var r = rig([dev(wired), dev(btSink)]);
            activate(r);
            r.e._birthFlushOwed = ({});
            var from = r.mock.execLog.length;
            r.e._btJoinWatchArm(btMac, "JBL");
            r.e._btJoinWatchTick();
            compare(flushesIn(r.mock.execLog, from).length, 0);
            verify(r.e._birthFlushOwed[btSink] === true);
            compare(r.e._btJoinWatchMac, "");               // and the watch signed off

            r.e._birthFlushOwed = ({});
            r.mock.playing = true;
            r.e._btJoinWatchArm(btMac, "JBL");
            r.e._btJoinWatchTick();
            compare(flushesIn(r.mock.execLog, from).length, 1);
            verify(r.e._birthFlushOwed[btSink] === undefined);
        }

        function test_a_debt_does_not_outlive_the_group_it_was_written_for() {
            var r = settleRig();
            r.e.combineOutputsDisable();
            r.e.handleExec(": PW_UNCOMBINE_DONE " + r.e._combineLoadSeq + ";", "", "");
            r.mock.mediaDevs = { audioOutputs: [dev(wired), dev(wired2)] };   // the speaker is gone
            r.e.combineOutputsEnable();
            verify(r.e._birthFlushOwed[btSink] === undefined);
        }

        function test_a_debt_paid_by_a_rebuild_leaves_the_other_debts() {
            var r = rig([dev(wired), dev(wired2)], { syncAutoCare: true });
            r.e._combineAvailable = true;
            r.e.combineOutputsEnable();
            r.e.handleExec(": PW_COMBINE " + r.e._combineLoadSeq + ";",
                           "PREVDEF usb_dac\nNULL 77\nLB 101 " + wired + "\nLB 103 " + wired2 + "\n", "");
            r.e.handleExec(": PW_RAMP; x", "", "");
            r.e._birthFlushOwed = { "bluez_output.other": true };
            r.e._birthFlushOwed[btSink] = true;
            var before = r.e._birthFlushOwed;
            r.mock.playing = true;
            r.mock.anythingPlaying = true;
            r.mock.mediaDevs = { audioOutputs: [dev(wired), dev(wired2), dev(btSink)] };
            r.e._combineRebuildLoopbacks();
            compare(r.e._birthFlushOwed[btSink], undefined);
            compare(r.e._birthFlushOwed["bluez_output.other"], true);
            compare(before[btSink], true);
        }

        function test_enable_quotes_hostile_sink_names() {
            var evil = "alsa_output.it's.analog";
            var r = rig([dev(evil), dev(btSink)]);
            r.e._combineAvailable = true;
            r.e.combineOutputsEnable();
            verify(r.mock.execLog[0].indexOf("sink='alsa_output.it'\\''s.analog'") !== -1);
        }

        function test_enable_respects_channel_and_balance() {
            var r = rig([dev(wired), dev(btSink)],
                        { deviceChannels: JSON.stringify({ "AA:BB:CC:DD:EE:FF": "L" }) });
            r.e._loadDeviceChannels();
            r.e.setDeviceTrim(wired, 0.5);
            r.e._combineAvailable = true;
            r.e.combineOutputsEnable();
            var cmd = r.mock.execLog[r.mock.execLog.length - 1];
            verify(cmd.indexOf("channels=1 channel_map=front-left") !== -1);   // the L pair half
            verify(cmd.indexOf("set-sink-input-volume \"$si\" 50%") !== -1);   // the balance
        }

        function test_a_channel_change_on_a_wired_member_reaches_its_loopback() {
            // The channel map is baked into the loopback, so a click on the
            // L/R/M button has to swap the member. The quiet swap only
            // admitted members whose DELAY moved, so a channel-only change
            // returned "deferred" and the speaker kept playing full stereo
            // until some unrelated rebuild (found 2026-09-05).
            var r = rig([dev(wired), dev(btSink)], { syncAutoCare: true });
            activate(r);
            var before = r.mock.execLog.length;
            r.e.setDeviceChannel(wired, "L");
            compare(r.e._settleQuietSwap("slider", {}, true), "swapped");
            var cmd = r.mock.execLog[r.mock.execLog.length - 1];
            verify(r.mock.execLog.length > before);
            verify(cmd.indexOf(": PW_LBSWAP") === 0);
            verify(cmd.indexOf("sink='" + wired + "' latency_msec=") !== -1);
            verify(cmd.indexOf("channels=1 channel_map=front-left") !== -1);
            // The same click again is not a second swap: the built channel
            // now matches the wanted one.
            r.e.handleExec(": PW_LBSWAP " + r.e._combineLoadSeq + " " + r.e._reloopJob + "; x",
                           "LB 301 " + wired + "\n", "");
            var again = r.mock.execLog.length;
            r.e._settleQuietSwap("slider", {}, true);
            compare(r.mock.execLog.length, again);
        }
        function test_a_channel_change_on_a_bluetooth_member_takes_the_rebuild() {
            // The quiet swap refuses to touch a Bluetooth loopback (the
            // measured clatter and a re-roll), so a channel click on that
            // member would wait for a rebuild nothing schedules. The click
            // IS the user's word: it takes the full rebuild at once.
            var r = rig([dev(wired), dev(btSink)], { syncAutoCare: true });
            activate(r);
            var before = r.mock.execLog.length;
            r.e.setDeviceChannel(btMac, "R");
            verify(r.mock.execLog.length > before);
            var cmd = r.mock.execLog[r.mock.execLog.length - 1];
            verify(cmd.indexOf(": PW_RELOOP") === 0);
            verify(cmd.indexOf("sink='" + btSink + "'") !== -1);
            verify(cmd.indexOf("channels=1 channel_map=front-right") !== -1);
        }

        function test_the_probe_goes_out_after_the_crash_sweep_has_answered() {
            // startup() used to fire the pactl probe and the crash sweep as two
            // shells side by side; an enable the probe triggered could load a
            // fresh combine sink that the sweep then unloaded as a leftover.
            var r = rig([dev(wired), dev(btSink)], {});
            r.e.startup();
            var probes = 0, sweeps = 0;
            for (var i = 0; i < r.mock.execLog.length; i++) {
                if (r.mock.execLog[i].indexOf(": PW_PROBE;") === 0) probes++;
                if (r.mock.execLog[i].indexOf(": PW_COMBINE_CLEAN;") === 0) sweeps++;
            }
            compare(sweeps, 1);
            compare(probes, 0);
            verify(r.e.handleExec(": PW_COMBINE_CLEAN; d=x", "", ""));
            var last = r.mock.execLog[r.mock.execLog.length - 1];
            verify(last.indexOf(": PW_PROBE;") === 0);
        }
        function test_a_missing_sink_takes_its_old_loopback_down_with_it() {
            // A member whose sink is not registered at rebuild time is skipped
            // (LBMISS) — and its previous loopback used to stay loaded, feeding
            // a sink that was not there and doubling the moment the retry
            // seated the new one.
            var r = rig([dev(wired), dev(btSink)], {});
            activate(r);
            r.e._combineRebuildLoopbacks();
            var cmd = r.mock.execLog[r.mock.execLog.length - 1];
            var at = cmd.indexOf('LBMISS ' + btSink + '"; pactl unload-module 102');
            verify(at !== -1);
        }
        function test_a_rebuild_that_never_answers_frees_the_busy_flag() {
            // One hung RELOOP shell used to wedge every rebuild for the session.
            var r = rig([dev(wired), dev(btSink)], {});
            activate(r);
            r.e._combineRebuildLoopbacks();
            verify(r.e._combineReloopBusy);
            r.e._reloopGuardFire();
            verify(!r.e._combineReloopBusy);
            // A flag already cleared by an honest ack is left alone.
            r.e._reloopGuardFire();
            verify(!r.e._combineReloopBusy);
        }
        function test_a_rebuild_queued_behind_a_hung_one_still_runs() {
            // Freeing the flag was only half the job. Both ack roads run a
            // queued rebuild; the guard dropped it, so a speaker that joined
            // or left while the shell hung stayed unaccounted for until
            // something else happened to ask for a rebuild.
            var r = rig([dev(wired), dev(btSink)], {});
            activate(r);
            r.e._combineRebuildLoopbacks();
            verify(r.e._combineReloopBusy);
            r.e._combineReloopPending = true;       // a membership change waits
            var n = r.mock.execLog.length;
            r.e._reloopGuardFire();
            verify(!r.e._combineReloopPending);     // …is taken, not dropped
            verify(r.mock.execLog.length > n);      // …and the rebuild went out
        }

        // ── two rebuilds of one enable, and whose answer is whose ─────────

        function sent(r, tag) {
            var out = [];
            for (var i = 0; i < r.mock.execLog.length; i++)
                if (r.mock.execLog[i].indexOf(tag) === 0) out.push(r.mock.execLog[i]);
            return out;
        }
        function lastSent(r, tag) {
            var all = sent(r, tag);
            return all.length ? all[all.length - 1] : "";
        }

        // ── what the engine asks again and again takes its names from a ring ──

        function rounded(r, tag, ask) {
            r.mock.execLog = [];
            for (var i = 0; i < 200; i++) {
                ask();
                wait(1);   // time goes on between two askings, as in a real room
            }
            var list = sent(r, tag), seen = ({});
            verify(list.length >= 200, tag + " was sent " + list.length + " times");
            for (var j = 0; j < list.length; j++) seen[list[j]] = true;
            verify(Object.keys(seen).length <= 64, tag + " came to " + Object.keys(seen).length + " names");
            return list;
        }

        function test_the_level_watch_takes_its_names_from_a_ring() {
            var r = rig([dev(wired), dev(btSink)]);
            activate(r);
            rounded(r, ": PW_MASTER ", function() { r.e._masterWatchTick(); });
        }

        function test_the_hand_back_takes_its_names_from_a_ring_and_still_knows_a_later_switch_off() {
            var memory = '[{"sink":"usb_dac","before":"35 35","set":"6 6"}]';
            var r = rig([dev(wired), dev(btSink), dev("onair_combined_7")], { combineHeld: memory });
            activate(r);
            function stamp(cmd) { return Number(/-ge (\d+) \]/.exec(cmd)[1]); }
            var list = rounded(r, ": PW_UNHOLD ", function() { r.e._giveBack(); });
            var before = stamp(list[list.length - 1]);
            // A switch off marks the levels with its own moment, and a hand-back asked after it has to be younger.
            wait(5);
            r.e.combineOutputsDisable();
            var mark = Number(/echo (\d+) > "\$XDG_RUNTIME_DIR\/onair_level_7\.off"/.exec(lastSent(r, ": PW_UNCOMBINE_DONE;"))[1]);
            verify(mark > before);
            r.e.handleExec(lastSent(r, ": PW_UNCOMBINE_DONE;"), "", "");
            wait(5);
            activate(r);
            r.e._giveBack();
            verify(stamp(lastSent(r, ": PW_UNHOLD ")) > mark, "the old mark would call every hand-back stale");
        }

        function test_the_question_before_parking_takes_its_names_from_a_ring() {
            var r = rig([dev(wired), dev(btSink)]);
            activate(r);
            rounded(r, ": PW_IDLEQ ", function() { r.e._idleTeardownTick(); });
            verify(r.e._parkAsk >= 1 && r.e._parkAsk <= 64, "zero stands for no question: " + r.e._parkAsk);
        }

        function test_the_alarm_levels_take_their_names_from_a_ring() {
            var r = rig([dev(wired)], { combineHeld: '[{"sink":"usb_dac","before":"35 35","set":"6 6"}]' });
            r.e._ringing = true;
            rounded(r, ": PW_RINGLEVEL;", function() { r.e._ringNow(); });
        }

        function test_the_quiet_room_kick_takes_its_names_from_a_ring() {
            var r = rig([dev(wired), dev(btSink)]);
            activate(r);
            r.mock.playing = true;
            rounded(r, ": PW_ROOMKICK;", function() {
                r.e._quietRoomKickAt = 0;
                r.e._quietRoomStreak = 1;
                r.e._quietRoomNote(false);
            });
        }

        function test_the_drift_check_takes_its_names_from_a_ring_and_skips_a_cancelled_one() {
            var r = rig([dev(wired), dev(btSink)], { syncAutoCare: true });
            activate(r);
            r.e._calibBornMs = 1000;
            r.mock.playing = true;
            r.mock.anythingPlaying = true;
            function probe() {
                r.e._driftProbe();
                var cmd = lastSent(r, ": PW_DRIFT;");
                r.e.handleExec(cmd, "DRIFT_EST 0\n", "");
                return cmd;
            }
            r.mock.execLog = [];
            r.e._driftProbe();
            var first = lastSent(r, ": PW_DRIFT;");
            r.e._driftKill();   // its token stays in the mark file until the next cancel
            var killed = between(lastSent(r, ": PW_DRIFTKILL;"), "printf '%s' '", "' > \"$XDG_RUNTIME_DIR/onair_drift_7.off\"");
            compare(killed, tokenAsked(first));
            var seen = ({});
            for (var i = 0; i < 200; i++) {
                var cmd = probe();
                seen[cmd] = true;
                verify(tokenAsked(cmd) !== killed, "probe " + i + " would find itself already cancelled");
            }
            compare(sent(r, ": PW_DRIFT;").length, 201);
            verify(Object.keys(seen).length <= 64, "the drift check came to " + Object.keys(seen).length + " names");
        }
        // Rebuild A hangs past its thirty seconds and B, queued behind it,
        // goes out. Both shells are alive and both will answer.
        function hungThenNext(r) {
            r.e._combineRebuildLoopbacks();
            var a = lastSent(r, ": PW_RELOOP");
            r.e._combineReloopPending = true;
            r.e._reloopGuardFire();
            var b = lastSent(r, ": PW_RELOOP");
            verify(a !== "" && b !== "" && a !== b);
            verify(r.e._combineReloopBusy);
            return { a: a, b: b };
        }
        function test_a_hung_rebuild_answering_last_is_not_adopted_next_to_its_successor() {
            // Both answers carried the same enable generation, so the late
            // one was taken for a second honest ack: four module ids for two
            // speakers, and a map that knew only the last pair.
            var r = rig([dev(wired), dev(btSink)], {});
            activate(r);
            var j = hungThenNext(r);
            r.e.handleExec(j.b, "LB 201 " + wired + "\nLB 202 " + btSink + "\n", "");
            var n = sent(r, ": PW_UNCOMBINE;").length;
            r.e.handleExec(j.a, "LB 301 " + wired + "\nLB 302 " + btSink + "\n", "");
            compare(r.e._combineLoopbackIds.join(), "201,202");
            compare(r.e._combineLoopbackSinkByModule["201"], wired);
            compare(r.e._combineLoopbackSinkByModule["302"], undefined);
            verify(!r.e._combineReloopBusy);
            // The loopbacks the hung shell did load are taken down again,
            // and only those.
            compare(sent(r, ": PW_UNCOMBINE;").length, n + 1);
            var un = lastSent(r, ": PW_UNCOMBINE;");
            verify(un.indexOf("pactl unload-module 301 ") !== -1);
            verify(un.indexOf("pactl unload-module 302 ") !== -1);
            compare(un.indexOf("unload-module 20"), -1);
        }
        function test_a_hung_rebuild_answering_first_leaves_its_successors_lock_alone() {
            // The other order: the late answer released the flag while B was
            // still loading, and a third rebuild could start beside it.
            var r = rig([dev(wired), dev(btSink)], {});
            activate(r);
            var j = hungThenNext(r);
            r.e.handleExec(j.a, "LB 301 " + wired + "\nLB 302 " + btSink + "\n", "");
            verify(r.e._combineReloopBusy);
            compare(r.e._combineLoopbackIds.length, 0);
            verify(lastSent(r, ": PW_UNCOMBINE;").indexOf("pactl unload-module 301 ") !== -1);
            // A third rebuild asked for now waits its turn behind B.
            var n = sent(r, ": PW_RELOOP").length;
            r.e._combineRebuildLoopbacks();
            compare(sent(r, ": PW_RELOOP").length, n);
            verify(r.e._combineReloopPending);
            // B answers: its pair is adopted and the third goes out, retiring
            // B's two modules and nobody else's.
            r.e.handleExec(j.b, "LB 201 " + wired + "\nLB 202 " + btSink + "\n", "");
            var c = lastSent(r, ": PW_RELOOP");
            verify(c !== j.b);
            verify(c.indexOf("pactl unload-module 201 ") !== -1);
            verify(c.indexOf("pactl unload-module 202 ") !== -1);
            compare(c.indexOf("unload-module 30"), -1);
            r.e.handleExec(c, "LB 401 " + wired + "\nLB 402 " + btSink + "\n", "");
            compare(r.e._combineLoopbackIds.join(), "401,402");
            verify(!r.e._combineReloopBusy);
            verify(!r.e._combineReloopPending);
        }
        function test_a_hung_rebuild_with_no_successor_is_still_adopted_when_it_answers() {
            // Nothing was queued behind it, so its loopbacks are the only
            // ones the room has: dropping them would be silence.
            var r = rig([dev(wired), dev(btSink)], {});
            activate(r);
            r.e._combineRebuildLoopbacks();
            var a = lastSent(r, ": PW_RELOOP");
            r.e._reloopGuardFire();
            var n = sent(r, ": PW_UNCOMBINE;").length;
            r.e.handleExec(a, "LB 301 " + wired + "\nLB 302 " + btSink + "\n", "");
            compare(r.e._combineLoopbackIds.join(), "301,302");
            compare(sent(r, ": PW_UNCOMBINE;").length, n);
        }
        function test_a_rebuild_asked_for_after_the_hang_owns_the_room_in_either_order() {
            // No rebuild was waiting when the thirty seconds ran out; the
            // next one came later, on its own. The hung shell is still not
            // the newest word once that one is out.
            for (var order = 0; order < 2; order++) {
                var r = rig([dev(wired), dev(btSink)], {});
                activate(r);
                r.e._combineRebuildLoopbacks();
                var a = lastSent(r, ": PW_RELOOP");
                r.e._reloopGuardFire();
                r.e._combineRebuildLoopbacks();
                var b = lastSent(r, ": PW_RELOOP");
                verify(a !== b);
                var late = "LB 301 " + wired + "\nLB 302 " + btSink + "\n";
                var live = "LB 201 " + wired + "\nLB 202 " + btSink + "\n";
                if (order === 0) { r.e.handleExec(a, late, ""); verify(r.e._combineReloopBusy); }
                r.e.handleExec(b, live, "");
                if (order === 1) r.e.handleExec(a, late, "");
                compare(r.e._combineLoopbackIds.join(), "201,202", "order " + order);
                verify(!r.e._combineReloopBusy);
            }
        }
        function test_a_superseded_rebuild_that_loaded_nothing_sends_no_unload() {
            var r = rig([dev(wired), dev(btSink)], {});
            activate(r);
            var j = hungThenNext(r);
            var n = r.mock.execLog.length;
            r.e.handleExec(j.a, "", "");
            compare(r.mock.execLog.length, n);
            verify(r.e._combineReloopBusy);
        }
        function test_a_superseded_swap_that_loaded_nothing_sends_no_unload() {
            var r = rig([dev(wired), dev(btSink)], { syncAutoCare: true });
            activate(r);
            r.e.setDeviceChannel(wired, "L");
            compare(r.e._settleQuietSwap("slider", {}, true), "swapped");
            var s = lastSent(r, ": PW_LBSWAP");
            r.e._combineReloopPending = true;
            r.e._reloopGuardFire();
            var n = r.mock.execLog.length;
            r.e.handleExec(s, "LBSWAPFAIL " + wired + "\n", "");
            compare(r.mock.execLog.length, n);
            verify(r.e._combineReloopBusy);
        }
        function test_a_rebuild_answering_a_room_that_was_switched_off_takes_its_loopbacks_down() {
            // The switch went off while the rebuild was loading. Its answer
            // is still the newest job's, and what it loaded has no room to
            // play in: unloaded, nothing adopted, nothing queued.
            var answers = ["LB 301 " + wired + "\nLB 302 " + btSink + "\n", ""];
            for (var i = 0; i < answers.length; i++) {
                var r = rig([dev(wired), dev(btSink)], {});
                activate(r);
                r.e._combineRebuildLoopbacks();
                var a = lastSent(r, ": PW_RELOOP");
                r.e.combineOutputsDisable();
                verify(!r.e._combineActive);
                r.e._combineReloopPending = true;
                var n = r.mock.execLog.length;
                r.e.handleExec(a, answers[i], "");
                compare(r.e._combineLoopbackIds.length, 0);
                verify(!r.e._combineReloopPending);
                if (i === 0) {
                    compare(r.mock.execLog.length, n + 1);
                    compare(r.mock.execLog[n], ": PW_UNCOMBINE; pactl unload-module 301 2>/dev/null;"
                                               + " pactl unload-module 302 2>/dev/null; true");
                } else {
                    compare(r.mock.execLog.length, n, "an answer that loaded nothing sends no shell");
                }
            }
        }
        function test_a_swap_answering_a_room_that_was_switched_off_takes_its_loopback_down() {
            var answers = ["LBSWAP 301 " + wired + " 101\n", "LBSWAPFAIL " + wired + "\n"];
            for (var i = 0; i < answers.length; i++) {
                var r = rig([dev(wired), dev(btSink)], { syncAutoCare: true });
                activate(r);
                r.e.setDeviceChannel(wired, "L");
                compare(r.e._settleQuietSwap("slider", {}, true), "swapped");
                var s = lastSent(r, ": PW_LBSWAP");
                r.e.combineOutputsDisable();
                verify(!r.e._combineActive);
                r.e._combineReloopPending = true;
                var n = r.mock.execLog.length;
                r.e.handleExec(s, answers[i], "");
                compare(r.e._combineLoopbackIds.indexOf("301"), -1);
                verify(!r.e._combineReloopPending);
                if (i === 0) {
                    compare(r.mock.execLog.length, n + 1);
                    compare(r.mock.execLog[n], ": PW_UNCOMBINE; pactl unload-module 301 2>/dev/null; true");
                } else {
                    compare(r.mock.execLog.length, n, "a swap that loaded nothing sends no shell");
                }
            }
        }
        function test_a_rebuild_answer_without_its_number_is_nobodys() {
            // The job number is part of the address. An answer that lost it,
            // or carries a word where it belongs, is not the live rebuild's.
            var r = rig([dev(wired), dev(btSink)], {});
            activate(r);
            r.e._combineRebuildLoopbacks();
            var gen = r.e._combineLoadSeq;
            var bad = [": PW_RELOOP " + gen + "; x", ": PW_RELOOP " + gen + " ; x",
                       ": PW_RELOOP " + gen + " x; x", ": PW_RELOOP " + gen + " -1; x",
                       ": PW_RELOOP; x"];
            for (var i = 0; i < bad.length; i++) {
                r.e.handleExec(bad[i], "LB 301 " + wired + "\n", "");
                verify(r.e._combineReloopBusy, bad[i]);
                compare(r.e._combineLoopbackIds.length, 0, bad[i]);
            }
        }
        function test_fifty_rebuilds_in_a_row_each_leave_one_loopback_a_speaker() {
            var r = rig([dev(wired), dev(btSink)], {});
            activate(r);
            var first = "";
            for (var i = 0; i < 50; i++) {
                r.e._combineRebuildLoopbacks();
                var cmd = lastSent(r, ": PW_RELOOP");
                if (i === 0) first = cmd;
                r.e.handleExec(cmd, "LB " + (500 + 2 * i) + " " + wired
                               + "\nLB " + (501 + 2 * i) + " " + btSink + "\n", "");
                compare(r.e._combineLoopbackIds.length, 2);
                verify(!r.e._combineReloopBusy);
            }
            compare(sent(r, ": PW_RELOOP").length, 50);
            // The very first answer, played again after all that, is nobody's.
            r.e.handleExec(first, "LB 900 " + wired + "\n", "");
            compare(r.e._combineLoopbackIds.join(), "598,599");
        }
        function test_a_hung_swap_cannot_answer_for_the_rebuild_that_followed_it() {
            // The settle swap shares the rebuild's lock and its thirty
            // seconds, so it had the same hole.
            var r = rig([dev(wired), dev(btSink)], { syncAutoCare: true });
            activate(r);
            r.e.setDeviceChannel(wired, "L");
            compare(r.e._settleQuietSwap("slider", {}, true), "swapped");
            var s = lastSent(r, ": PW_LBSWAP");
            r.e._combineReloopPending = true;
            r.e._reloopGuardFire();
            var b = lastSent(r, ": PW_RELOOP");
            verify(b !== "");
            r.e.handleExec(s, "LBSWAP 301 " + wired + " 101\n", "");
            verify(r.e._combineReloopBusy);
            compare(r.e._combineLoopbackIds.indexOf("301"), -1);
            verify(lastSent(r, ": PW_UNCOMBINE;").indexOf("pactl unload-module 301 ") !== -1);
            r.e.handleExec(b, "LB 201 " + wired + "\nLB 202 " + btSink + "\n", "");
            compare(r.e._combineLoopbackIds.join(), "201,202");
            verify(!r.e._combineReloopBusy);
        }
        function test_a_hung_swap_cannot_answer_for_the_swap_that_followed_it() {
            // A swap leaves the module map standing, so a second swap can go
            // out right after the first one's thirty seconds.
            var r = rig([dev(wired), dev(btSink)], { syncAutoCare: true });
            activate(r);
            r.e.setDeviceChannel(wired, "L");
            compare(r.e._settleQuietSwap("slider", {}, true), "swapped");
            var s1 = lastSent(r, ": PW_LBSWAP");
            r.e._reloopGuardFire();
            r.e.setDeviceChannel(wired, "R");
            compare(r.e._settleQuietSwap("slider", {}, true), "swapped");
            var s2 = lastSent(r, ": PW_LBSWAP");
            verify(s1 !== s2);
            r.e.handleExec(s1, "LBSWAP 301 " + wired + " 101\n", "");
            verify(r.e._combineReloopBusy);
            compare(r.e._combineLoopbackIds.indexOf("301"), -1);
            verify(lastSent(r, ": PW_UNCOMBINE;").indexOf("pactl unload-module 301 ") !== -1);
            r.e.handleExec(s2, "LBSWAP 401 " + wired + " 101\n", "");
            verify(!r.e._combineReloopBusy);
            verify(r.e._combineLoopbackIds.indexOf("401") !== -1);
            compare(r.e._combineLoopbackIds.indexOf("101"), -1);
        }

        // ── the PW_COMBINE ack ────────────────────────────────────────────

        function test_the_ramp_runs_from_the_ack_and_ends_at_the_remembered_master() {
            // The room's master is what the volume keys trimmed all evening;
            // the ramp out of the polite 20% flip ends THERE, not at a 100%
            // the user never chose. Full passthrough only when nothing is
            // remembered.
            var r = rig([dev(wired), dev(btSink)], { combineMasterPct: 40 });
            activate(r);
            var ramp = "";
            for (var i = 0; i < r.mock.execLog.length; i++)
                if (r.mock.execLog[i].indexOf(": PW_RAMP;") === 0) ramp = r.mock.execLog[i];
            verify(ramp !== "");
            verify(ramp.indexOf("set-sink-volume onair_combined_7 35%") !== -1);
            verify(ramp.indexOf("set-sink-volume onair_combined_7 40%") !== -1);
            verify(ramp.indexOf("100%") === -1);       // remembered beats blast
        }

        function test_disable_remembers_the_rooms_master_level() {
            var r = rig([dev(wired), dev(btSink)]);
            activate(r);
            r.e.combineOutputsDisable();
            var un = r.mock.execLog[r.mock.execLog.length - 1];
            verify(un.indexOf(": PW_UNCOMBINE_DONE;") === 0);
            verify(un.indexOf("cm=$(pactl get-sink-volume onair_combined_7") !== -1);
            verify(un.indexOf("[ -n \"$cm\" ] && echo \"MASTER $cm\"") !== -1);
            compare(un.indexOf(":-100"), -1);   // a read that failed is not a level
            r.e.handleExec(": PW_UNCOMBINE_DONE;", "MASTER 40\n", "");
            compare(r.cfg.combineMasterPct, 40);
        }

        // ── the room's level is remembered while the room is alive ────────
        //
        // Measured 2026-09-20: the config held 30 while the listener had kept
        // the room at 40 with the volume keys all evening. The only writer
        // was the disable's ack, and a panel restart or a reboot destroys
        // the engine before that ack can land — so the next enable ramped to
        // 30 and the room came back close to inaudible.

        function masterWatchCmd(r, from) {
            for (var i = r.mock.execLog.length - 1; i >= from; i--)
                if (r.mock.execLog[i].indexOf(": PW_MASTER " + r.e._combineLoadSeq + ";") === 0)
                    return r.mock.execLog[i];
            return "";
        }

        function test_a_level_set_mid_session_is_remembered_without_a_disable() {
            var r = rig([dev(wired), dev(btSink)], { combineMasterPct: 30 });
            activate(r);
            var from = r.mock.execLog.length;
            r.e._masterWatchTick();
            var cmd = masterWatchCmd(r, from);
            verify(cmd !== "");
            verify(cmd.indexOf("pactl get-sink-volume onair_combined_7") !== -1);
            verify(cmd.indexOf("onair_park_") !== -1);      // a parked room is not the room
            compare(cmd.indexOf("set-sink-volume"), -1);    // it only ever reads
            compare(cmd.indexOf(":-100"), -1);
            verify(r.e.handleExec(cmd, "MASTER 40\n", ""));
            compare(r.cfg.combineMasterPct, 40);
        }

        function test_the_watch_stays_silent_while_the_master_is_held() {
            var held = ["_combineRamping", "_calibrating", "_verifyPending"];
            for (var h = 0; h < held.length; h++) {
                var r = rig([dev(wired), dev(btSink)], { combineMasterPct: 30 });
                activate(r);
                var from = r.mock.execLog.length;
                r.e[held[h]] = true;
                r.e._masterWatchTick();
                compare(masterWatchCmd(r, from), "");
                // A hold that began inside the shell's round-trip: the verify
                // parks the master at 100 and the ramp climbs through levels
                // nobody chose. The answer is dropped.
                r.e[held[h]] = false;
                r.e._masterWatchTick();
                var cmd = masterWatchCmd(r, from);
                verify(cmd !== "");
                r.e[held[h]] = true;
                verify(r.e.handleExec(cmd, "MASTER 100\n", ""));
                compare(r.cfg.combineMasterPct, 30);
            }
        }

        function test_a_watch_from_the_previous_generation_is_dropped() {
            var r = rig([dev(wired), dev(btSink)], { combineMasterPct: 30 });
            activate(r);
            var from = r.mock.execLog.length;
            r.e._masterWatchTick();
            var stale = masterWatchCmd(r, from);
            verify(stale !== "");
            r.e.combineOutputsDisable();
            r.e.handleExec(": PW_UNCOMBINE_DONE;", "", "");
            activate(r);
            // The new generation's polite 20 % flip must not become the memory.
            verify(r.e.handleExec(stale, "MASTER 20\n", ""));
            compare(r.cfg.combineMasterPct, 30);
        }

        function test_the_watch_ignores_a_dead_group_and_a_volume_turned_to_nothing() {
            var idle = rig([dev(wired), dev(btSink)], { combineMasterPct: 40 });
            idle.e._masterWatchTick();
            compare(masterWatchCmd(idle, 0), "");
            var r = rig([dev(wired), dev(btSink)], { combineMasterPct: 40 });
            activate(r);
            var from = r.mock.execLog.length;
            r.e._masterWatchTick();
            var cmd = masterWatchCmd(r, from);
            r.e.handleExec(cmd, "MASTER 0\n", "");          // turned all the way down: a mute by hand
            compare(r.cfg.combineMasterPct, 40);
            r.e.handleExec(cmd, "", "");                    // pactl did not answer
            compare(r.cfg.combineMasterPct, 40);
            r.e.handleExec(cmd, "MASTER 150\n", "");
            compare(r.cfg.combineMasterPct, 100);
        }

        function test_a_teardown_that_read_nothing_remembers_nothing() {
            // The read used to fall back to 100 when pactl did not answer —
            // a sink that died first, a pipewire restart — and the ack filed
            // full blast as the level the room had been left at.
            var r = rig([dev(wired), dev(btSink)], { combineMasterPct: 40 });
            activate(r);
            r.e.combineOutputsDisable();
            r.e.handleExec(": PW_UNCOMBINE_DONE;", "", "");
            compare(r.cfg.combineMasterPct, 40);
            var z = rig([dev(wired), dev(btSink)], { combineMasterPct: 40 });
            activate(z);
            z.e.combineOutputsDisable();
            z.e.handleExec(": PW_UNCOMBINE_DONE;", "MASTER 0\n", "");
            compare(z.cfg.combineMasterPct, 40);
        }

        function test_a_mid_ramp_disable_does_not_persist_the_ramp_level() {
            // The ramp climbs through levels the user never chose; a disable
            // landing inside that window used to read one off the sink and
            // file it as "the level the room was left at".
            var r = rig([dev(wired), dev(btSink)]);
            r.e._combineAvailable = true;
            r.e.combineOutputsEnable();
            r.e.handleExec(": PW_COMBINE " + r.e._combineLoadSeq + ";",
                           "PREVDEF usb_dac\nNULL 77\nLB 101 " + wired + "\n", "");
            verify(r.e._combineRamping);          // ramp dispatched, unacked
            r.e.combineOutputsDisable();
            var un = r.mock.execLog[r.mock.execLog.length - 1];
            verify(un.indexOf("MASTER") === -1);  // nothing read, nothing remembered
        }

        function test_the_master_read_defers_to_an_outstanding_park() {
            // Flags answer "is a measurement running NOW"; a cancelled run
            // clears them while its shell still owes the room its levels.
            // The park file outlives the flags — the read asks it too.
            var r = rig([dev(wired), dev(btSink)]);
            activate(r);
            r.e.combineOutputsDisable();
            var un = r.mock.execLog[r.mock.execLog.length - 1];
            verify(un.indexOf("onair_park_") !== -1);
            verify(un.indexOf("[ -n \"$cm\" ] && echo \"MASTER $cm\"") !== -1);
            compare(un.indexOf(":-100"), -1);   // a read that failed is not a level
        }

        function test_every_cancel_road_ends_the_measurement_process() {
            // Only the user's own button used to send the kill; the disable
            // and the resurrect cleared the flags and left calibrate.py
            // clicking into a room being torn down under it.
            var roads = [
                function(r) { r.e.calibrateCancel() },
                function(r) { r.e.combineOutputsDisable() },
                function(r) { r.e._combineResurrect() }
            ]
            for (var i = 0; i < roads.length; i++) {
                var r = rig([dev(wired), dev(btSink)])
                activate(r)
                r.e._calibrating = true
                var before = r.mock.execLog.length
                roads[i](r)
                var killed = false
                for (var j = before; j < r.mock.execLog.length; j++)
                    if (r.mock.execLog[j].indexOf(": PW_CALIBKILL;") === 0) killed = true
                verify(killed, "road " + i + " must issue the kill")
                verify(!r.e._calibrating)
            }
        }

        function test_a_first_enable_keeps_the_rooms_own_volume() {
            // The combined sink BECOMES the system output. With no
            // remembered master the ramp assumed 100%, so switching the
            // sync on put the whole machine at full scale — at night, the
            // whole house. The room's current level is inherited instead.
            // 0 = the key the real config has never been written to.
            var r = rig([dev(wired), dev(btSink)], { combineMasterPct: 0 })
            r.e._combineAvailable = true
            r.e.combineOutputsEnable()
            r.e.handleExec(": PW_COMBINE " + r.e._combineLoadSeq + ";",
                           "PREVDEF usb_dac\nPREVVOL 30\nNULL 77\nLB 101 " + wired + "\n", "")
            var ramp = ""
            for (var i = 0; i < r.mock.execLog.length; i++)
                if (r.mock.execLog[i].indexOf(": PW_RAMP;") === 0) ramp = r.mock.execLog[i]
            verify(ramp !== "")
            verify(ramp.indexOf("onair_combined_7 30%") !== -1)   // ends where the room was
            verify(ramp.indexOf("100%") === -1)                   // never full blast
        }

        function test_an_unreadable_room_level_still_passes_sound() {
            // PREVVOL 0 means the level could not be read — acoustic
            // passthrough is the only safe answer there, not silence.
            var r = rig([dev(wired), dev(btSink)], { combineMasterPct: 0 })
            r.e._combineAvailable = true
            r.e.combineOutputsEnable()
            r.e.handleExec(": PW_COMBINE " + r.e._combineLoadSeq + ";",
                           "PREVDEF usb_dac\nPREVVOL 0\nNULL 77\nLB 101 " + wired + "\n", "")
            var ramp = ""
            for (var j = 0; j < r.mock.execLog.length; j++)
                if (r.mock.execLog[j].indexOf(": PW_RAMP;") === 0) ramp = r.mock.execLog[j]
            verify(ramp.indexOf("onair_combined_7 100%") !== -1)
        }

        function test_the_sync_wish_survives_a_login() {
            // The startup sweep tears the group down and nothing rebuilt it:
            // "all speakers" used to mean "until the next reboot". The wish
            // persists; the probe ack rebuilds; only the USER's off clears
            // it — a logout's teardown does not.
            var r = rig([dev(wired), dev(btSink)]);
            activate(r);
            compare(r.cfg.combineWanted, true);
            r.e.combineOutputsDisable(true);              // logout teardown
            compare(r.cfg.combineWanted, true);           // wish survives
            var r2 = rig([dev(wired), dev(btSink)], { combineWanted: true });
            r2.e.handleExec(": PW_PROBE;", "__PACTL_YES__\n", "");
            verify(r2.e._combineWantActive);              // the room is coming back
            var cmd = r2.mock.execLog[r2.mock.execLog.length - 1];
            verify(cmd.indexOf(": PW_COMBINE ") === 0);
            var r3 = rig([dev(wired), dev(btSink)]);
            activate(r3);
            r3.e.combineOutputsDisable();                 // the user's own off
            compare(r3.cfg.combineWanted, false);         // wish cleared
        }

        function test_resurrect_draws_the_same_generation_boundary_as_disable() {
            // A rebuild in flight when the sink dies acks as stale and keeps
            // its hands off the flags — the resurrect must reset them itself
            // or every later rebuild parks behind an ack that never comes.
            var r = rig([dev(wired), dev(btSink)]);
            activate(r);
            r.e._combineReloopBusy = true;
            r.mock.mediaDevs = { audioOutputs: [dev(wired), dev(btSink), dev("onair_combined_7")] };
            r.e.onOutputsChanged();
            r.mock.mediaDevs = { audioOutputs: [dev(wired), dev(btSink)] };
            r.e.onOutputsChanged();
            verify(!r.e._combineReloopBusy);
            verify(!r.e._combineReloopPending);
        }

        function test_disable_mid_measurement_does_not_remember_the_park() {
            // The verify parks the master at 100% for the clicks; a disable
            // landing inside that window must not write the PARK into
            // combineMasterPct — the next enable would ramp to a blast.
            var r = rig([dev(wired), dev(btSink)], { combineMasterPct: 40 });
            activate(r);
            r.e._verifyPending = true;
            r.e._verifyArmTimers();
            r.e.combineOutputsDisable();
            var un = "";
            for (var i = 0; i < r.mock.execLog.length; i++)
                if (r.mock.execLog[i].indexOf(": PW_UNCOMBINE_DONE;") === 0) un = r.mock.execLog[i];
            verify(un !== "");
            verify(un.indexOf("MASTER") === -1);        // nothing to remember
            compare(r.cfg.combineMasterPct, 40);        // the real level stands
        }

        function test_the_verify_union_is_consumed_on_use() {
            // Last evening's frozen member set must not ride along in a later
            // cancel's unmute — the user may have silenced a speaker on
            // purpose since, and a clicks-phase cancel never muted anything.
            var r = rig([dev(wired), dev(btSink)]);
            activate(r);
            r.e._verifyPending = true;
            r.e._verifyArmTimers();
            r.e.handleExec(": PW_VERIFY " + r.e._calibRunSeq + ";", "VERIFY_OK 3\n", "");
            compare(r.e._verifyMembers.length, 0);
        }

        function test_the_park_survives_a_logout_in_a_restore_file() {
            // A logout SIGTERMs the whole cgroup — the in-shell restore
            // never runs and the next session would play every speaker at
            // the 55/85% park. The saved levels go to a runtime file only a
            // COMPLETED restore deletes; startup replays the leftovers.
            var r = rig([dev(wired), dev(btSink)]);
            activate(r);
            r.e.calibrateSync();
            var cal = r.mock.execLog[r.mock.execLog.length - 1];
            verify(cal.indexOf("onair_park_7.sh") !== -1);
            verify(cal.indexOf("printf 'pactl set-sink-volume '\\''%s'\\'' %s\\n' \"$s0\"") !== -1);
            // XDG_RUNTIME_DIR only — the /tmp fallback was a world-writable
            // path that startup() then replays with sh (security fix).
            verify(cal.indexOf("rm -f \"$XDG_RUNTIME_DIR/onair_park_7.sh\"") !== -1);
            r.e._verifyPending = true;
            r.e._verifyArmTimers();
            r.e._verifyLaunch();
            var ver = r.mock.execLog[r.mock.execLog.length - 1];
            verify(ver.indexOf("onair_park_7.sh") !== -1);
            verify(ver.indexOf("printf 'pactl set-sink-mute '\\''%s'\\'' 0\\n' \"$w0\"") !== -1);
            var r2 = rig([]);
            r2.e.startup();
            var seen = false;
            for (var i = 0; i < r2.mock.execLog.length; i++)
                if (r2.mock.execLog[i].indexOf(": PW_PARKREST;") === 0
                    && r2.mock.execLog[i].indexOf("onair_park_7.sh") !== -1) seen = true;
            verify(seen);
        }

        function test_a_dead_null_sink_resurrects_the_group() {
            // A PipeWire restart (or a hand-typed unload) kills the combined
            // sink under a live group and NOTHING else notices — its name is
            // filtered out of the group math. Once the sink has been seen
            // alive and then goes missing, the engine rebuilds the whole
            // group; an unrelated device event BEFORE the sink ever appeared
            // must not read as a corpse.
            var r = rig([dev(wired), dev(btSink)]);
            activate(r);
            var before = r.mock.execLog.length;
            r.e.onOutputsChanged();                     // sink not seen yet
            verify(r.e._combineActive);                 // no false resurrect
            r.mock.mediaDevs = { audioOutputs: [dev(wired), dev(btSink), dev("onair_combined_7")] };
            r.e.onOutputsChanged();                     // seen alive
            r.mock.mediaDevs = { audioOutputs: [dev(wired), dev(btSink)] };
            r.e.onOutputsChanged();                     // and now it is gone
            verify(r.e._combineWantActive);             // fresh enable armed
            var cmd = r.mock.execLog[r.mock.execLog.length - 1];
            verify(cmd.indexOf(": PW_COMBINE ") === 0);
            verify(cmd.indexOf("for sw in $(pactl list short modules") !== -1);
        }

        function test_ack_activates_and_remembers_the_previous_default() {
            var r = rig([dev(wired), dev(btSink)]);
            activate(r);
            compare(r.e._combinePrevDefault, "usb_dac");
            compare(r.cfg.combinePrevDefault, "usb_dac");
            compare(r.e._combineLoopbackIds.length, 2);
        }

        function test_ack_never_adopts_our_own_sink_as_previous_default() {
            var r = rig([dev(wired), dev(btSink)]);
            r.e._combineAvailable = true;
            r.e.combineOutputsEnable();
            r.e.handleExec(": PW_COMBINE 1;",
                           "PREVDEF onair_combined_7\nNULL 77\nLB 101 " + wired + "\n", "");
            compare(r.e._combinePrevDefault, "");
            compare(r.cfg.combinePrevDefault, "");
        }

        function test_stale_generation_ack_is_unloaded_not_adopted() {
            var r = rig([dev(wired), dev(btSink)]);
            r.e._combineAvailable = true;
            r.e.combineOutputsEnable();        // generation 1 in flight
            var before = r.mock.execLog.length;
            var ok = r.e.handleExec(": PW_COMBINE 99;", "NULL 88\nLB 200 " + wired + "\n", "");
            verify(ok);
            verify(!r.e._combineActive);       // state untouched
            verify(r.e._combineWantActive);
            var cleanup = r.mock.execLog[before];
            verify(cleanup.indexOf(": PW_UNCOMBINE;") === 0);
            verify(cleanup.indexOf("unload-module 88") !== -1);
            verify(cleanup.indexOf("unload-module 200") !== -1);
        }

        function test_disable_during_load_clears_the_persisted_key_on_ack() {
            var r = rig([dev(wired), dev(btSink)]);
            r.e._combineAvailable = true;
            r.e.combineOutputsEnable();
            r.cfg.combinePrevOutput = wired;   // as if a device had been chosen
            r.e.combineOutputsDisable();       // withdrawn while in flight
            r.e.handleExec(": PW_COMBINE 1;",
                           "PREVDEF usb_dac\nNULL 77\nLB 101 " + wired + "\n", "");
            verify(!r.e._combineActive);
            // The stale-key bug: this used to survive and re-point the system
            // default on every later login.
            compare(r.cfg.combinePrevOutput, "");
        }

        function test_all_lbmiss_enable_waits_instead_of_failing() {
            var r = rig([dev(wired), dev(btSink)]);
            r.e._combineAvailable = true;
            r.e.combineOutputsEnable();
            r.e.handleExec(": PW_COMBINE 1;",
                           "PREVDEF usb_dac\nNULL 77\nLBMISS " + wired
                           + "\nLBMISS " + btSink + "\n", "");
            verify(r.e._combineActive);        // healthy build, waiting for its sinks
            compare(r.mock.notes.length, 0);   // no failure notification
            verify(r.e._combineLbRetries > 0); // retry pass armed
        }

        // ── disable: conditional default hand-back ────────────────────────

        function test_disable_hands_the_default_back_conditionally() {
            var r = rig([dev(wired), dev(btSink)]);
            activate(r);
            var before = r.mock.execLog.length;
            r.e.combineOutputsDisable();
            var cmd = r.mock.execLog[before];
            verify(cmd.indexOf(": PW_UNCOMBINE_DONE;") === 0);
            verify(cmd.indexOf("d=$(pactl get-default-sink") !== -1);
            verify(cmd.indexOf("unload-module 77") !== -1);
            // Restore happens only when the default is still ours AND our
            // sink is really gone — a disable followed at once by an enable
            // rebuilds it under the same name, and this shell, still walking
            // its tail, must not take the default off the live new group.
            verify(cmd.indexOf("[ \"$d\" = \"onair_combined_7\" ]") !== -1);
            verify(cmd.indexOf("! pactl list short sinks 2>/dev/null | cut -f2 | grep -Fxq 'onair_combined_7'") !== -1);
            verify(cmd.indexOf("pactl set-default-sink 'usb_dac'") !== -1);
            // The persisted key survives until the teardown's own ack.
            compare(r.cfg.combinePrevDefault, "usb_dac");
            r.e.handleExec(": PW_UNCOMBINE_DONE; x", "", "");
            compare(r.cfg.combinePrevDefault, "");
        }

        // ── rebuilds: generation guard and retry budget ───────────────────

        function test_stale_reloop_ack_keeps_hands_off_the_busy_flag() {
            var r = rig([dev(wired), dev(btSink)]);
            activate(r);
            r.e._combineReloopBusy = true;     // the live generation is rebuilding
            r.e._combineLoadSeq = 5;           // ...and the ack below is from gen 1
            var before = r.mock.execLog.length;
            r.e.handleExec(": PW_RELOOP 1 " + r.e._reloopJob + "; x", "LB 300 " + wired + "\n", "");
            verify(r.e._combineReloopBusy);    // untouched
            verify(r.mock.execLog[before].indexOf("unload-module 300") !== -1);
        }

        function test_matching_reloop_ack_adopts_and_clears_busy() {
            var r = rig([dev(wired), dev(btSink)]);
            activate(r);
            r.e._combineReloopBusy = true;
            r.e.handleExec(": PW_RELOOP " + r.e._combineLoadSeq + " " + r.e._reloopJob + "; x",
                           "LB 300 " + wired + "\nLB 301 " + btSink + "\n", "");
            verify(!r.e._combineReloopBusy);
            verify(r.e._combineLoopbackIds.indexOf("300") >= 0);
        }

        function test_a_new_missing_sink_gets_a_fresh_retry_budget() {
            var r = rig([dev(wired), dev(btSink)]);
            activate(r);
            for (var i = 0; i < 10; i++) r.e._combineHandleMiss("LBMISS sink_a");
            compare(r.e._combineLbRetries, 8); // budget exhausted against sink_a
            r.e._combineHandleMiss("LBMISS sink_b");
            compare(r.e._combineLbRetries, 1); // sink_b starts over
            r.e._combineHandleMiss("");
            compare(r.e._combineLbRetries, 0); // clean build resets everything
        }

        // ── calibration: the loudness math ────────────────────────────────

        function test_calibration_folds_the_real_sink_volume_back_in() {
            var r = rig([dev(wired), dev(btSink)]);
            activate(r);
            // wired parked from 110%: it plays (110/55)^3 = 8× louder than the
            // parked click measured; bt parked from its true 55%.
            var out = "CALIBVOL " + wired + " 110% 110%\n"
                    + "CALIBVOL " + btSink + " 55% 55%\n"
                    + "CALIB_LVL " + wired + " 20000\n"
                    + "CALIB_LVL " + btSink + " 10000\n"
                    + "CALIB_OK 150\n";
            r.e.handleExec(": PW_CALIB " + r.e._calibRunSeq + " " + btMac + " ;", out, "");
            compare(r.cfg.syncOffsetMs, 150);
            compare(JSON.parse(r.cfg.syncOffsetMap)[btMac], 150);
            // wired: effective amp 20000*8=160000 vs bt 10000 → trim (1/16)^(1/3)
            fuzzyCompare(r.e.trimOf(wired), 0.4, 0.011);
            compare(r.e.trimOf(btMac), 1.0);   // the quietest is the reference
            compare(r.mock.notes.length, 1);
            compare(r.mock.notes[0].title, "Speakers calibrated");
        }

        function test_the_measurement_and_its_cancel_go_out_as_the_dry_run_reads_them() {
            // tests/test_calibrate_cancel.py runs these commands under sh
            // with stand-ins for pactl and python, and cancels at every
            // stage of the preparation. Only the engine can say what it
            // would hand the shell, so it says it here, on one line.
            var r = rig([dev(wired), dev(btSink), dev(wired2)]);
            activate(r);
            // One balance below full, so the loopback that is raised for the
            // measurement and lowered after it is in the commands too.
            r.e.setDeviceTrim(wired, 0.5);
            var from = r.mock.execLog.length;
            r.e.calibrateSync();
            r.e.calibrateCancel();
            r.e.calibrateSync();
            var cmds = { sinks: [wired, btSink, wired2], master: r.e._combineSinkName, run: "", kill: "", next: "" };
            for (var i = from; i < r.mock.execLog.length; i++) {
                var c = r.mock.execLog[i];
                if (c.indexOf(": PW_CALIBKILL;") === 0) cmds.kill = c;
                else if (c.indexOf(": PW_CALIB ") === 0) cmds[cmds.run === "" ? "run" : "next"] = c;
            }
            verify(cmds.run !== "" && cmds.kill !== "" && cmds.next !== "");
            verify(cmds.run !== cmds.next);
            // The check that follows a calibration is launched by the same
            // hand and called off by the same button.
            r.e.calibrateCancel();
            r.e._verifyPending = true;
            r.e._verifyArmTimers();
            r.e._verifyLaunch();
            cmds.check = r.mock.execLog[r.mock.execLog.length - 1];
            verify(cmds.check.indexOf(": PW_VERIFY ") === 0);
            r.e.calibrateCancel();
            cmds.checkKill = r.mock.execLog[r.mock.execLog.length - 1];
            verify(cmds.checkKill.indexOf(": PW_CALIBKILL;") === 0);
            r.cfg.syncAutoCare = true;
            r.e._driftProbe();
            cmds.probe = lastSent(r, ": PW_DRIFT;");
            r.cfg.syncManualOnly = true;
            cmds.probeKill = lastSent(r, ": PW_DRIFTKILL;");
            verify(cmds.probe !== "" && cmds.probeKill !== "");
            console.log("ONAIR_CALIB_DRYRUN " + JSON.stringify(cmds));
        }

        // What a command says its run is called, and what a cancel writes.
        function between(text, head, tail) {
            var a = text.indexOf(head);
            var b = a < 0 ? -1 : text.indexOf(tail, a + head.length);
            return b < 0 ? "" : text.substring(a + head.length, b);
        }
        function tokenAsked(cmd) {
            return between(cmd, "2>/dev/null)\" = '", "' ]; };");
        }
        function tokenMarked(cmd) {
            return between(cmd, "printf '%s' '", "' > \"$XDG_RUNTIME_DIR/onair_calib_7.off\";");
        }
        function test_a_cancel_marks_the_run_that_was_in_flight() {
            // The mark is the only word a shell still asking the speakers
            // for their levels can get: it has no pid to be found by. And it
            // must name the run that was going, not the number the engine
            // moves on to in the same breath.
            var roads = [
                function(r) { r.e.calibrateCancel() },
                function(r) { r.e.combineOutputsDisable() },
                function(r) { r.e._combineResurrect() }
            ];
            for (var i = 0; i < roads.length; i++) {
                var r = rig([dev(wired), dev(btSink)]);
                activate(r);
                r.e._calibBornMs = 1731359000123;
                r.e.calibrateSync();
                var run = r.mock.execLog[r.mock.execLog.length - 1];
                var seq = r.e._calibRunSeq;
                compare(tokenAsked(run), seq + ".1731359000123", "road " + i);
                var before = r.mock.execLog.length;
                roads[i](r);
                var kill = "";
                for (var j = before; j < r.mock.execLog.length; j++)
                    if (r.mock.execLog[j].indexOf(": PW_CALIBKILL;") === 0) kill = r.mock.execLog[j];
                compare(tokenMarked(kill), seq + ".1731359000123", "road " + i);
                verify(r.e._calibRunSeq > seq);
                // Mark first, pid second.
                verify(kill.indexOf("printf '%s'") < kill.indexOf("p=$(cat"), "road " + i);
            }
        }
        function test_every_run_and_every_session_has_a_token_of_its_own() {
            var r = rig([dev(wired), dev(btSink)]);
            activate(r);
            verify(r.e._calibBornMs > 1.7e12);      // the clock, not a constant
            r.e._calibBornMs = 1000;
            r.e.calibrateSync();
            var first = tokenAsked(r.mock.execLog[r.mock.execLog.length - 1]);
            r.e.calibrateCancel();
            r.e.calibrateSync();
            var second = tokenAsked(r.mock.execLog[r.mock.execLog.length - 1]);
            verify(first !== "" && second !== "" && first !== second);
            // A panel restarted a moment later counts its runs from one
            // again. The mark the old panel left must not be this run's.
            var r2 = rig([dev(wired), dev(btSink)]);
            activate(r2);
            r2.e._calibBornMs = 2000;
            r2.e.calibrateSync();
            var reborn = tokenAsked(r2.mock.execLog[r2.mock.execLog.length - 1]);
            compare(first, "1.1000");
            compare(reborn, "1.2000");
        }
        function test_the_check_after_a_calibration_asks_the_mark_before_it_starts() {
            var r = rig([dev(wired), dev(btSink)]);
            activate(r);
            r.e._calibBornMs = 1000;
            r.e._verifyPending = true;
            r.e._verifyArmTimers();
            r.e._verifyLaunch();
            var check = r.mock.execLog[r.mock.execLog.length - 1];
            verify(check.indexOf(": PW_VERIFY ") === 0);
            compare(tokenAsked(check), r.e._calibRunSeq + ".1000");
            verify(check.indexOf(" if ! off; then ONAIR_LEASH_PID=$$ timeout ") !== -1);
            verify(check.indexOf(" off && kill \"$cp\" 2>/dev/null; wait \"$cp\";") !== -1);
            // The mark is defined before the first level is asked for.
            verify(check.indexOf(" off() {") < check.indexOf("pactl get-sink-volume"));
            r.e.calibrateCancel();
            compare(tokenMarked(r.mock.execLog[r.mock.execLog.length - 1]), tokenAsked(check));
        }
        function test_by_ear_cancels_the_probe_even_before_its_pid_is_written() {
            var r = rig([dev(wired), dev(btSink)], { syncAutoCare: true });
            activate(r);
            r.e._calibBornMs = 1000;
            r.mock.playing = true;
            r.mock.anythingPlaying = true;
            r.e._driftProbe();
            var probe = lastSent(r, ": PW_DRIFT;");
            verify(probe !== "");
            r.cfg.syncManualOnly = true;
            var stop = lastSent(r, ": PW_DRIFTKILL;");
            verify(stop !== "");
            verify(tokenAsked(probe) !== "");
            verify(stop.indexOf("'" + tokenAsked(probe) + "' > \"$XDG_RUNTIME_DIR/onair_drift_7.off\"") !== -1);
            verify(probe.indexOf(" if ! off; then ONAIR_LEASH_PID=$$ timeout ") !== -1);
            verify(probe.indexOf("off && kill \"$cp\"") !== -1);
            verify(probe.indexOf("onair_drift_7.pid") !== -1);
            verify(probe.indexOf("onair_calib_7") === -1);
            r.cfg.syncManualOnly = false;
            r.e._driftProbe();
            var next = lastSent(r, ": PW_DRIFT;");
            verify(tokenAsked(next) !== tokenAsked(probe));
            r.e.handleExec(probe, "DRIFT_EST 70\n", "");
            // A late answer must leave the current probe's guard armed.
            r.e._driftProbe();
            compare(sent(r, ": PW_DRIFT;").length, 2);
        }

        function test_neither_measurement_starts_its_park_file_with_a_word_that_can_end_the_shell() {
            // `: > file` exits a POSIX shell when the file cannot be opened,
            // and it stood after the parks: a runtime folder that was gone
            // left every speaker at the measuring level.
            var r = rig([dev(wired), dev(btSink)]);
            activate(r);
            r.e.calibrateSync();
            var cal = r.mock.execLog[r.mock.execLog.length - 1];
            r.e.calibrateCancel();
            r.e._verifyPending = true;
            r.e._verifyArmTimers();
            r.e._verifyLaunch();
            var both = [cal, r.mock.execLog[r.mock.execLog.length - 1]];
            verify(both[0].indexOf(": PW_CALIB ") === 0 && both[1].indexOf(": PW_VERIFY ") === 0);
            var file = "\"$XDG_RUNTIME_DIR/onair_park_7.sh\"";
            for (var i = 0; i < 2; i++) {
                compare(both[i].indexOf(": > "), -1);
                verify(both[i].indexOf("; [ -n \"$XDG_RUNTIME_DIR\" ] && true > " + file + " && pk=1;") !== -1);
                // Every line written to the file waits for the file.
                var lines = both[i].split(" >> " + file + ";").length - 1;
                verify(lines >= 2);
                compare(both[i].split(" [ -n \"$pk\" ] && printf ").length - 1, lines);
            }
        }

        function test_calibrate_builds_the_full_measurement_shell() {
            var r = rig([dev(wired), dev(btSink)]);
            activate(r);
            r.e.calibrateSync();
            verify(r.e._calibrating);
            compare(r.mock.playerOutput.volume, 0);        // stream muted for the clicks
            compare(r.e._calibVolumeBefore, 0.5);
            var cmd = r.mock.execLog[r.mock.execLog.length - 1];
            verify(cmd.indexOf(": PW_CALIB ") === 0);
            verify(cmd.indexOf(" " + btMac + " P55 ;") !== -1); // mac + park level
            // Park, echo the real level for the loudness math, restore after.
            verify(cmd.indexOf("pactl set-sink-volume \"$s0\" 55%") !== -1);
            verify(cmd.indexOf("echo \"CALIBVOL $s0 ${v0:-55%}\"") !== -1);
            verify(cmd.indexOf("pactl set-sink-volume \"$s0\" ${v0:-55%}") !== -1);
            // The mic placeholder sits between the timing pair and the extras.
            verify(cmd.indexOf("\"$s1\" ''") !== -1);
            // A wedged measurement dies INSIDE the guard window (90s - 10s).
            // The base grew with the run: the timing pair is measured with
            // the inaudible sweep AND with the clicks, and the old 50 s cut
            // a healthy run off partway through.
            verify(cmd.indexOf(" timeout 80 python3 '") !== -1);
        }

        function test_a_dead_microphone_never_escalates_the_park() {
            // Every mic delivered exact zeros (a hardware touch-mute no
            // software flag reports): louder clicks cannot fix a deaf ear.
            // No 85% retry, a specific verdict, and the stream comes back.
            var r = rig([dev(wired), dev(btSink)]);
            activate(r);
            r.e.calibrateSync();
            var before = r.mock.execLog.length;
            r.e.handleExec(": PW_CALIB " + r.e._calibRunSeq + " " + btMac + " P55 ;",
                           "CALIB_FAIL microphone silent\n", "");
            verify(!r.e._calibrating);
            compare(r.mock.execLog.length, before);   // no louder retry launched
            var note = r.mock.notes[r.mock.notes.length - 1];
            verify(note.text.indexOf("pure silence") !== -1);
            fuzzyCompare(r.mock.playerOutput.volume, 0.5, 0.001);
        }

        function test_a_stand_in_microphone_is_credited() {
            var r = rig([dev(wired), dev(btSink)]);
            activate(r);
            r.e.calibrateSync();
            r.e.handleExec(": PW_CALIB " + r.e._calibRunSeq + " " + btMac + " P55 ;",
                           "CALIB_MIC Stub Webcam Microphone\n"
                           + "CALIB_LVL " + wired + " 10000\n"
                           + "CALIB_LVL " + btSink + " 10000\n"
                           + "CALIB_OK 200\n", "");
            var note = r.mock.notes[r.mock.notes.length - 1];
            compare(note.title, "Speakers calibrated");
            verify(note.text.indexOf("Measured with Stub Webcam Microphone") !== -1);
        }

        // ── Whose zero is it: the lag frame ───────────────────────────────
        // Only DIFFERENCES between the stored lags ever reach a speaker, so
        // the set carries a free constant — and three writers used to each
        // pick their own. The calibration measures everything against the
        // wired speaker and files the Bluetooth number as though that
        // speaker sat at zero, without ever writing the zero; the verify
        // only ever adds; the slider only ever touched the Bluetooth entry.
        // Measured on real hardware: a stale 154 left under a fresh 171 put
        // 17 ms of delay between two speakers the microphone had just timed
        // 156 ms apart, and every road out of that state made it worse.
        // A stale entry of 154 with a fresh measurement of 156 is the exact
        // shape of that room.

        function test_calibration_clears_the_reference_speakers_stale_lag() {
            var r = rig([dev(wired), dev(btSink)],
                        { syncOffsetMap: '{"' + wired + '":154,"' + btMac + '":171}' });
            activate(r);
            r.e.calibrateSync();
            r.e.handleExec(": PW_CALIB " + r.e._calibRunSeq + " " + btMac + " P55 ;",
                           "CALIB_LVL " + wired + " 10000\n"
                           + "CALIB_LVL " + btSink + " 10000\n"
                           + "CALIB_REF " + wired + "\n"
                           + "CALIB_OK 156\n", "");
            var map = JSON.parse(r.cfg.syncOffsetMap);
            // Absent, not zero: that is how _lagForSink already reads a
            // speaker nobody has measured a lag for.
            compare(map[wired], undefined);
            compare(map[btMac], 156);
            // And the whole measured difference reaches the speakers —
            // without the reference line this landed at 2 ms.
            var s = r.e._combineRealSinks();
            compare(r.e._appliedDelayMs(wired, s) - r.e._appliedDelayMs(btSink, s), 156);
        }

        function test_the_verify_correction_lands_anchored_at_zero() {
            // The residuals are measured against the EARLIEST arrival, so
            // they are never negative and the correction can only push the
            // set upward. Unanchored it walks: this room went 145, 214, 267
            // while the sound stayed put.
            var r = rig([dev(wired), dev(btSink)],
                        { syncOffsetMap: '{"' + wired + '":154,"' + btMac + '":171}' });
            activate(r);
            r.e._verifyPending = true;
            r.e._verifyCorrected = false;
            var vOut = "VERIFY_LAG " + wired + " 0\n"
                     + "VERIFY_LAG " + btSink + " 139\n"
                     + "VERIFY_OK 139\n";
            r.e.handleExec(": PW_VERIFY " + r.e._calibRunSeq + ";", vOut, "");
            // Pass 1 only proposes — the map must not move on one reading.
            compare(JSON.parse(r.cfg.syncOffsetMap)[btMac], 171);
            verify(r.e._verifyPending);
            r.e.handleExec(": PW_VERIFY " + r.e._calibRunSeq + ";", vOut, "");
            var map = JSON.parse(r.cfg.syncOffsetMap);
            compare(map[wired], 0);
            compare(map[btMac], 156);   // 171 + 139, slid back down to the anchor
            var s = r.e._combineRealSinks();
            compare(r.e._appliedDelayMs(wired, s) - r.e._appliedDelayMs(btSink, s), 156);
        }

        function test_a_wired_residual_finally_lowers_the_map() {
            // The live case, 2026-08-11: ear says 152, map says 195, verify
            // reads the WIRED member 43 ms late twice — which IS what a
            // too-high map looks like — and used to write nothing. Only
            // differences ever mattered, so the wired residual shifts the
            // reference: every Bluetooth member is 43 early, and the map
            // finally has a road down that is not the listener's hand.
            var r = rig([dev(wired), dev(btSink)],
                        { syncOffsetMap: '{"' + btMac + '":195}' });
            activate(r);
            r.e._verifyPending = true;
            r.e._verifyCorrected = false;
            var vOut = "VERIFY_LAG " + wired + " 43\n"
                     + "VERIFY_LAG " + btSink + " 0\n"
                     + "VERIFY_OK 43\n";
            r.e.handleExec(": PW_VERIFY " + r.e._calibRunSeq + ";", vOut, "");
            compare(JSON.parse(r.cfg.syncOffsetMap)[btMac], 195);   // one pass proposes only
            r.e.handleExec(": PW_VERIFY " + r.e._calibRunSeq + ";", vOut, "");
            var map = JSON.parse(r.cfg.syncOffsetMap);
            compare(map[btMac], 152);                               // 195 - 43
            compare(map[wired], undefined);                         // still never written
        }

        function test_an_artifact_sized_wired_residual_still_writes_nothing() {
            // The fence the old refusal was built for: a member woken
            // mid-measurement reads hundreds of ms late (419-508 live).
            // That class must not become a "correction" either way.
            var r = rig([dev(wired), dev(btSink)],
                        { syncOffsetMap: '{"' + btMac + '":195}' });
            activate(r);
            r.e._verifyPending = true;
            r.e._verifyCorrected = false;
            var vOut = "VERIFY_LAG " + wired + " 111\n"
                     + "VERIFY_LAG " + btSink + " 0\n"
                     + "VERIFY_OK 111\n";
            r.e.handleExec(": PW_VERIFY " + r.e._calibRunSeq + ";", vOut, "");
            r.e.handleExec(": PW_VERIFY " + r.e._calibRunSeq + ";", vOut, "");
            compare(JSON.parse(r.cfg.syncOffsetMap)[btMac], 195);   // untouched
        }

        function test_the_verify_teaches_the_sweep_its_own_error() {
            // The loop that closes the whole morning: sweeps called an
            // ear-perfect room 24 ms out and walked the map three times.
            // When the music-path check finds the wired member late, that
            // number is not only a correction - it is the sweep's measured
            // bias on this desk, and the sweep gets taught.
            var r = rig([dev(wired), dev(btSink)],
                        { syncOffsetMap: '{"' + btMac + '":195}' });
            activate(r);
            r.e._verifyPending = true;
            r.e._verifyCorrected = false;
            var vOut = "VERIFY_LAG " + wired + " 43\n"
                     + "VERIFY_LAG " + btSink + " 0\n"
                     + "VERIFY_OK 43\n";
            r.e.handleExec(": PW_VERIFY " + r.e._calibRunSeq + ";", vOut, "");
            r.e.handleExec(": PW_VERIFY " + r.e._calibRunSeq + ";", vOut, "");
            compare(JSON.parse(r.cfg.syncSweepBiasMap)[btMac], 43);   // seeded whole
            // A second lesson averages in - a fluke never owns the number.
            // (A completed cycle arms a confirming pass; clear the whole
            // verify state so this reads as a fresh measurement, the same
            // way a new calibration day would.)
            r.e._verifyPending = true;
            r.e._verifyCorrected = false;
            r.e._verifyProposal = null;
            // 31, not something smaller: the verify acts only above its own
            // 25 ms threshold, and a lesson it never acts on is no lesson.
            var vOut2 = "VERIFY_LAG " + wired + " 31\n"
                      + "VERIFY_LAG " + btSink + " 0\n"
                      + "VERIFY_OK 31\n";
            r.e.handleExec(": PW_VERIFY " + r.e._calibRunSeq + ";", vOut2, "");
            r.e.handleExec(": PW_VERIFY " + r.e._calibRunSeq + ";", vOut2, "");
            compare(JSON.parse(r.cfg.syncSweepBiasMap)[btMac], 37);   // (43+31)/2
        }

        function test_a_learned_bias_stops_the_settle_walking() {
            // The 09:22 case replayed with a taught sweep: readings 23/24/25
            // were genuinely flat and genuinely wrong - pure systematic
            // bias. With 24 learned, the same room reads ~0 and the settle
            // finds nothing to fix, which is what the ear said all along.
            var r = settleRig();
            r.cfg.syncSweepBiasMap = '{"' + btMac + '":24}';
            r.e._settleTick();
            r.e.handleExec(": PW_DRIFT;", settleEars(1460, 1483), "");   // raw +23
            r.e._settleTick();
            r.e.handleExec(": PW_DRIFT;", settleEars(1450, 1474), "");   // raw +24
            r.e._settleTick();
            r.e.handleExec(": PW_DRIFT;", settleEars(1452, 1477), "");   // raw +25
            compare(JSON.parse(r.cfg.syncOffsetMap)[btMac], 145);        // stays put
        }

        function test_the_listeners_hand_teaches_the_sweep() {
            // Measured live, twice in one morning: the ear called the room
            // right, the sweeps kept reading the Bluetooth member ~20 late,
            // and no microphone run was needed to know which one to
            // believe. Setting the slider IS an ear verdict - the next
            // three flat periodic readings on that unchanged deployment are
            // the sweep's own error, and half of it gets learned.
            var r = rig([dev(wired), dev(btSink)],
                        { syncAutoCare: true, syncOffsetMap: '{"' + btMac + '":173}' });
            activate(r);
            r.e.setSyncOffset(173);                    // the ear speaks
            function probe(off) {
                return "DRIFT_EAR " + wired + " 1400\n"
                     + "DRIFT_EAR " + btSink + " " + (1400 + off) + "\n"
                     + "DRIFT_EST " + Math.abs(off) + "\n";
            }
            // Five readings with a flyer at each end - what a real room
            // delivers (measured spreads that session: 124, 3, 2, 7, 126,
            // 1, 4, 9, 35, 6). Extremes trimmed, the middle three agree,
            // their median teaches.
            r.e.handleExec(": PW_DRIFT;", probe(124), "");   // flyer
            r.e.handleExec(": PW_DRIFT;", probe(20), "");
            // Mid-lesson the history must ALREADY be empty — not only after.
            // A lesson abandoned here (another road rewriting the map)
            // would otherwise leave two ear-calibration readings sitting in
            // the fold's evidence, and the fold walks off them later.
            compare(r.e._driftHistory.length, 0);
            r.e.handleExec(": PW_DRIFT;", probe(21), "");
            r.e.handleExec(": PW_DRIFT;", probe(19), "");
            r.e.handleExec(": PW_DRIFT;", probe(-40), "");   // flyer
            compare(JSON.parse(r.cfg.syncSweepBiasMap)[btMac], 10);   // half of 20
            // The three lesson readings are the ear's calibration data, not
            // drift evidence: the fold must not have walked the map off the
            // very deployment the listener just approved.
            compare(JSON.parse(r.cfg.syncOffsetMap)[btMac], 173);
            compare(r.e._driftHistory.length, 0);
        }

        function test_a_lesson_dies_when_another_road_rewrites_the_map() {
            // A settle or fold landing between the hand and the readings
            // means the deployment the ear approved no longer exists - the
            // lesson must retire, not learn from the wrong room.
            var r = rig([dev(wired), dev(btSink)],
                        { syncAutoCare: true, syncOffsetMap: '{"' + btMac + '":173}' });
            activate(r);
            r.e.setSyncOffset(173);
            r.cfg.syncOffsetMap = '{"' + btMac + '":190}';   // another road wrote
            function probe(off) {
                return "DRIFT_EAR " + wired + " 1400\n"
                     + "DRIFT_EAR " + btSink + " " + (1400 + off) + "\n"
                     + "DRIFT_EST " + Math.abs(off) + "\n";
            }
            r.e.handleExec(": PW_DRIFT;", probe(20), "");
            r.e.handleExec(": PW_DRIFT;", probe(21), "");
            r.e.handleExec(": PW_DRIFT;", probe(19), "");
            r.e.handleExec(": PW_DRIFT;", probe(20), "");
            r.e.handleExec(": PW_DRIFT;", probe(21), "");
            compare(r.cfg.syncSweepBiasMap, "{}");           // nothing learned
        }

        function test_the_slider_sets_the_difference_not_one_end() {
            // The complaint that found all of this: typing 145 changed
            // nothing audible, because the wired member's own 154 subtracted
            // itself from every value the slider could write.
            var r = rig([dev(wired), dev(btSink)],
                        { syncOffsetMap: '{"' + wired + '":154,"' + btMac + '":171}' });
            activate(r);
            r.e.setSyncOffset(145);
            var map = JSON.parse(r.cfg.syncOffsetMap);
            compare(map[wired], 0);
            compare(map[btMac], 145);
            var s = r.e._combineRealSinks();
            compare(r.e._appliedDelayMs(wired, s) - r.e._appliedDelayMs(btSink, s), 145);
        }

        function test_anchoring_moves_the_numbers_and_not_the_sound() {
            // What makes the anchor safe to run after every write: sliding
            // the whole set by one constant is inaudible by construction.
            var r = rig([dev(wired), dev(btSink)],
                        { syncOffsetMap: '{"' + wired + '":154,"' + btMac + '":171}' });
            activate(r);
            var s = r.e._combineRealSinks();
            var before = r.e._appliedDelayMs(wired, s) - r.e._appliedDelayMs(btSink, s);
            var m = JSON.parse(r.cfg.syncOffsetMap);
            r.e._anchorLags(m, s);
            r.cfg.syncOffsetMap = JSON.stringify(m);
            compare(m[wired], 0);
            compare(m[btMac], 17);
            compare(r.e._appliedDelayMs(wired, s) - r.e._appliedDelayMs(btSink, s), before);
        }

        function test_an_already_anchored_frame_is_left_alone() {
            // A speaker with no entry reads as zero everywhere else, so a
            // healthy frame is already anchored and must not be rewritten —
            // otherwise every save would churn the config for nothing.
            var r = rig([dev(wired), dev(btSink)],
                        { syncOffsetMap: '{"' + btMac + '":145}' });
            activate(r);
            var m = JSON.parse(r.cfg.syncOffsetMap);
            r.e._anchorLags(m, r.e._combineRealSinks());
            compare(m[wired], undefined);
            compare(m[btMac], 145);
        }

        function test_verify_with_dead_mics_reports_honestly() {
            var r = rig([dev(wired), dev(btSink)]);
            activate(r);
            r.e._verifyPending = true;
            r.e.handleExec(": PW_VERIFY " + r.e._calibRunSeq + ";",
                           "VERIFY_FAIL microphone silent\n", "");
            verify(!r.e._verifyPending);
            var note = r.mock.notes[r.mock.notes.length - 1];
            compare(note.title, "Sync check");
            verify(note.text.indexOf("pure silence") !== -1);
        }

        function test_inaudible_clicks_escalate_the_park_once() {
            // A noisy room buries the 55% clicks (measured here: 1976 over a
            // floor of ~570). The failure handler retries ONCE at 85% —
            // stream still muted, original volume remembered, no premature
            // failure toast — and only the louder round's failure is final.
            var r = rig([dev(wired), dev(btSink)]);
            activate(r);
            r.e.calibrateSync();
            compare(r.e._calibVolumeBefore, 0.5);
            var seq = r.e._calibRunSeq;
            r.e.handleExec(": PW_CALIB " + seq + " " + btMac + " P55 ;",
                           "CALIB_FAIL no click heard from the wired speaker\n", "");
            verify(r.e._calibrating);                        // retry in flight
            compare(r.e._calibParkPct, 85);
            compare(r.e._calibVolumeBefore, 0.5);            // not clobbered to 0
            compare(r.mock.playerOutput.volume, 0);          // still muted
            var cmd = r.mock.execLog[r.mock.execLog.length - 1];
            verify(cmd.indexOf(" " + btMac + " P85 ;") !== -1);
            verify(cmd.indexOf("pactl set-sink-volume \"$s0\" 85%") !== -1);
            verify(cmd.indexOf("${v0:-85%}") !== -1);
            var lastNote = r.mock.notes[r.mock.notes.length - 1];
            verify(lastNote.text.indexOf("too quiet") !== -1);
            // The louder round failing too is the end of the road.
            r.e.handleExec(": PW_CALIB " + r.e._calibRunSeq + " " + btMac + " P85 ;",
                           "CALIB_FAIL no click heard from the wired speaker\n", "");
            verify(!r.e._calibrating);
            compare(r.mock.notes[r.mock.notes.length - 1].title, "Calibration did not succeed");
            fuzzyCompare(r.mock.playerOutput.volume, 0.5, 0.001);  // stream restored
        }

        function test_an_unsettled_sweep_escalates_the_park_once() {
            // The sweep genuinely gains level with the park: its stream
            // compensation is capped at 171%, which a cubic 55% park cannot
            // fill and an 85% one can. So a sweep reading that would not
            // settle earns the same single louder pass the clicks get — and
            // both toasts name the actual problem instead of promising
            // clicks to a listener who asked for silence or blaming a
            // microphone that heard everything.
            var r = rig([dev(wired), dev(btSink)]);
            activate(r);
            r.e.calibrateSync();
            var seq = r.e._calibRunSeq;
            r.e.handleExec(": PW_CALIB " + seq + " " + btMac + " P55 ;",
                           "CALIB_FAIL inaudible reading would not settle\n", "");
            verify(r.e._calibrating);                        // retry in flight
            compare(r.e._calibParkPct, 85);
            var rnote = r.mock.notes[r.mock.notes.length - 1];
            verify(rnote.text.indexOf("would not settle") !== -1);
            verify(rnote.text.indexOf("clicks") === -1);
            // The louder round failing the same way is the end of the road,
            // and the verdict talks about settling, not about microphones.
            r.e.handleExec(": PW_CALIB " + r.e._calibRunSeq + " " + btMac + " P85 ;",
                           "CALIB_FAIL inaudible reading would not settle\n", "");
            verify(!r.e._calibrating);
            var fnote = r.mock.notes[r.mock.notes.length - 1];
            compare(fnote.title, "Calibration did not succeed");
            verify(fnote.text.indexOf("turned up") !== -1);
            fuzzyCompare(r.mock.playerOutput.volume, 0.5, 0.001);
        }

        function test_retry_that_cannot_launch_still_returns_the_music() {
            // The louder pass may refuse to arm — the Bluetooth member
            // vanished mid-run, which is the LIKELIEST reason no click was
            // heard. A toast promising "once more" over a stream nothing
            // will ever unmute is the silent-forever bug; the failure path
            // must run instead: volume restored, honest verdict.
            var r = rig([dev(wired), dev(btSink)]);
            activate(r);
            r.e.calibrateSync();
            compare(r.e._calibVolumeBefore, 0.5);
            var seq = r.e._calibRunSeq;
            r.mock.mediaDevs = { audioOutputs: [dev(wired)] };   // JBL powered off
            r.e.handleExec(": PW_CALIB " + seq + " " + btMac + " P55 ;",
                           "CALIB_FAIL no click heard from the wired speaker\n", "");
            verify(!r.e._calibrating);                           // nothing armed
            fuzzyCompare(r.mock.playerOutput.volume, 0.5, 0.001); // music is back
            compare(r.mock.notes[r.mock.notes.length - 1].title, "Calibration did not succeed");
        }

        function test_level_fold_uses_the_runs_own_park() {
            // An escalated run parks at 85: a sink restored to 110% is
            // (110/85)^3 louder in playback than it measured — the fold must
            // use the run's park, not the historic 55.
            var r = rig([dev(wired), dev(btSink)]);
            activate(r);
            var out = "CALIBVOL " + wired + " 110%\n"
                    + "CALIBVOL " + btSink + " 85%\n"
                    + "CALIB_LVL " + wired + " 10000\n"
                    + "CALIB_LVL " + btSink + " 10000\n"
                    + "CALIB_OK 200\n";
            r.e.handleExec(": PW_CALIB " + r.e._calibRunSeq + " " + btMac + " P85 ;", out, "");
            // wired eff = 10000*(110/85)^3 = 21670 vs bt 10000 → wired trims
            // to (10000/21670)^(1/3) ≈ 0.774
            fuzzyCompare(r.e.trimOf(wired), 0.77, 0.011);
            compare(r.e.trimOf(btMac), 1.0);
        }

        function test_verify_rides_at_known_levels() {
            // The deployed-path check must not inherit the evening's knobs:
            // combined master to acoustic passthrough, members to the park
            // the calibration measured at, trims to full — all restored in
            // the same shell.
            var r = rig([dev(wired), dev(btSink)]);
            activate(r);
            r.e._calibParkPct = 85;
            r.e._verifyPending = true;
            r.e._verifyMembers = [wired, btSink];
            r.e._verifyLaunch();
            var cmd = r.mock.execLog[r.mock.execLog.length - 1];
            verify(/^: PW_VERIFY \d+;/.test(cmd));
            verify(cmd.indexOf("pactl set-sink-volume onair_combined_7 100%") !== -1);
            verify(cmd.indexOf("pactl set-sink-volume onair_combined_7 ${cm:-100%}") !== -1);
            verify(cmd.indexOf("pactl set-sink-volume \"$w0\" 85%") !== -1);
            verify(cmd.indexOf("${y0:-85%}") !== -1);
            verify(cmd.indexOf("' verify '") !== -1);
        }

        function test_the_check_keeps_the_inaudible_promise_without_auto_care() {
            // The setting reads "measure with a tone too high to hear", and
            // the calibration has kept that promise for a while. The check
            // did not: it asked for _autoCareParked, which only the drift
            // probe ever sets, so every check that followed a manual
            // Calibrate fell back to audible clicks with the box ticked.
            var r = rig([dev(wired), dev(btSink)], { syncUltrasonic: true });
            activate(r);
            verify(!r.e._autoCareParked);
            r.e._verifyPending = true;
            r.e._verifyMembers = [wired, btSink];
            r.e._verifyLaunch();
            var cmd = r.mock.execLog[r.mock.execLog.length - 1];
            verify(/^: PW_VERIFY \d+;/.test(cmd));
            verify(cmd.indexOf("ONAIR_ULTRA_ONLY=1") !== -1);
        }

        function test_the_check_clicks_when_the_listener_asked_for_clicks() {
            var r = rig([dev(wired), dev(btSink)], { syncUltrasonic: false });
            activate(r);
            r.e._verifyPending = true;
            r.e._verifyMembers = [wired, btSink];
            r.e._verifyLaunch();
            var cmd = r.mock.execLog[r.mock.execLog.length - 1];
            verify(cmd.indexOf("ONAIR_ULTRA_ONLY=1") === -1);
            verify(cmd.indexOf("ONAIR_NO_ULTRA=1") !== -1);
        }

        function test_an_inaudible_calibration_keeps_its_wired_reference() {
            // An inaudible run prints no level line for anyone
            // (CALIB_NOLEVELS), so the heard-map came back holding only the
            // Bluetooth member — and two checks later the healthy wired
            // reference had been ticked out of its own group. CALIB_REF
            // names the sink every other lag was timed against, which is
            // proof it was heard.
            var r = rig([dev(wired), dev(wired2), dev(btSink)]);
            activate(r);
            for (var i = 0; i < 2; i++) {
                r.e.handleExec(": PW_CALIB " + r.e._calibRunSeq + " " + btMac + " ;",
                               "CALIB_BY sweep\nCALIB_NOLEVELS\nCALIB_REF " + wired
                               + "\nCALIB_OK 150\n", "");
                r.e.handleExec(": PW_VERIFY " + r.e._calibRunSeq + ";",
                               "VERIFY_BY clicks\nVERIFY_PARTIAL " + wired + "\n", "");
            }
            verify(r.e.syncDeviceIncluded(wired));
        }

        function test_anchor_keeps_an_entry_less_bluetooth_members_offset() {
            // A member with no entry is not a member at zero: a Bluetooth
            // sink without one deploys the global offset. Reading that
            // absence as zero let the anchor write an entry in and the
            // speaker lost the whole compensation it was playing with —
            // 250 ms of it, silently, on a map save nobody asked for.
            var m = {};
            m[wired2] = -60;
            var r = rig([dev(wired), dev(wired2), dev(btSink)],
                        { syncOffsetMs: 250, syncOffsetMap: JSON.stringify(m) });
            activate(r);
            var s = r.e._combineRealSinks();
            var before = r.e._appliedDelayMs(wired, s) - r.e._appliedDelayMs(btSink, s);
            var mm = JSON.parse(r.cfg.syncOffsetMap);
            r.e._anchorLags(mm, s);
            r.cfg.syncOffsetMap = JSON.stringify(mm);
            compare(r.e._appliedDelayMs(wired, s) - r.e._appliedDelayMs(btSink, s), before);
        }

        function test_sync_offset_persists_per_mac_and_lands_wired_only() {
            // The slider used to trigger a FULL rebuild, and the rebuild's
            // handover re-rolled the Bluetooth transport on every nudge —
            // the listener set 154 by ear and the room had moved before
            // their hand left the slider (live, 2026-08-11). An ear-tune
            // only ever changes the WIRED delays on the ordinary desk, so
            // it lands through the quiet swap now: wired re-delayed,
            // Bluetooth stream untouched.
            var r = rig([dev(wired), dev(btSink)]);
            activate(r);
            r.e.setSyncOffset(250);
            compare(r.cfg.syncOffsetMs, 250);
            compare(JSON.parse(r.cfg.syncOffsetMap)[btMac], 250);
            var before = r.mock.execLog.length;
            wait(500);                          // the 300 ms landing debounce
            verify(r.mock.execLog.length > before);
            var cmd = r.mock.execLog[r.mock.execLog.length - 1];
            verify(cmd.indexOf(": PW_LBSWAP ") === 0);
            verify(cmd.indexOf("sink='" + wired + "' latency_msec=310") !== -1);
            verify(cmd.indexOf(btSink) === -1);   // the BT stream is not touched
        }

        function test_calibration_failure_is_a_notification_not_a_crash() {
            var r = rig([]);
            r.e.handleExec(": PW_CALIB " + r.e._calibRunSeq + " " + btMac + " ;", "CALIB_FAIL no click heard\n", "");
            compare(r.mock.notes.length, 1);
            compare(r.mock.notes[0].icon, "dialog-warning");
        }

        function test_calibration_stores_wired_lags_and_arms_the_verify() {
            // CALIB_XLAG: the extras' clicks are timed too — a USB DAC in
            // the group gets its measured lag instead of an assumed zero,
            // in the same map the MACs live in.
            var r = rig([dev(wired), dev(wired2), dev(btSink)]);
            activate(r);
            var out = "CALIB_LVL " + wired + " 20000\n"
                    + "CALIB_XLAG " + wired2 + " 34\n"
                    + "CALIB_OK 150\n";
            r.e.handleExec(": PW_CALIB " + r.e._calibRunSeq + " " + btMac + " ;", out, "");
            var map = JSON.parse(r.cfg.syncOffsetMap);
            compare(map[btMac], 150);
            compare(map[wired2], 34);
            verify(r.e._verifyPending);        // the check-measure is armed
        }

        function test_a_screaming_messenger_cannot_stop_the_show() {
            // main.qml's notify() wraps the KNotification in a try/catch,
            // but the engine must not lean on that belt: state lands BEFORE
            // any toast. For a whole session the autoDelete'd notification
            // object read null and every notify threw — and because the
            // "Speakers calibrated" toast came before the verify arming,
            // the stream stayed parked at volume 0 with nothing left to
            // ever restore it. Music silent after every calibration.
            var r = rig([dev(wired), dev(btSink)]);
            activate(r);
            r.e._calibVolumeBefore = 0.5;
            r.mock.playerOutput.volume = 0;    // parked for the clicks
            r.mock.notifyThrows = true;
            var threw = false;
            try {
                r.e.handleExec(": PW_CALIB " + r.e._calibRunSeq + " " + btMac + " ;",
                               "CALIB_LVL " + wired + " 20000\nCALIB_OK 150\n", "");
            } catch (e) { threw = true; }
            verify(threw);                     // the scream really happened
            verify(r.e._verifyPending);        // and the verify is armed anyway
            verify(r.e.verifySettleInterval() >= 8000);
            var threw2 = false;
            try {
                r.e.handleExec(": PW_VERIFY " + r.e._calibRunSeq + ";", "VERIFY_OK 12\n", "");
            } catch (e2) { threw2 = true; }
            verify(threw2);
            compare(r.mock.playerOutput.volume, 0.5);  // the stream came back
            compare(r.cfg.syncVerifiedMs, 12);
            verify(!r.e._verifyPending);
        }

        function test_a_clipped_mic_is_reported_not_silently_swallowed() {
            var r = rig([dev(wired), dev(btSink)]);
            activate(r);
            var out = "CALIB_LVL " + wired + " 20000\n"
                    + "CALIB_CLIP " + btSink + "\n"
                    + "CALIB_OK 150\n";
            r.e.handleExec(": PW_CALIB " + r.e._calibRunSeq + " " + btMac + " ;", out, "");
            verify(r.mock.notes[0].text.indexOf("clipped") !== -1);
        }

        function test_wired_lag_feeds_the_loopback_schedule() {
            var m = {};
            m[wired2] = 40;
            var r = rig([dev(wired), dev(wired2), dev(btSink)],
                        { syncOffsetMs: 200, syncOffsetMap: JSON.stringify(m) });
            r.e._combineAvailable = true;
            r.e.combineOutputsEnable();
            var cmd = r.mock.execLog[0];
            // Slowest is the bt sink at 200: the unmeasured wired waits the
            // full 200, the measured dock (40 ahead of nothing — it LAGS 40)
            // waits the 160 difference, the bt itself waits nothing extra.
            verify(cmd.indexOf("sink='" + wired + "' latency_msec=260") !== -1);
            verify(cmd.indexOf("sink='" + wired2 + "' latency_msec=220") !== -1);
            verify(cmd.indexOf("sink='" + btSink + "' latency_msec=60") !== -1);
        }

        function test_verify_verdict_reports_and_unmutes() {
            var r = rig([dev(wired), dev(btSink)]);
            r.e._calibVolumeBefore = 0.5;
            r.mock.playerOutput.volume = 0;    // as the calibration left it
            r.e._verifyPending = true;
            r.e.handleExec(": PW_VERIFY " + r.e._calibRunSeq + ";", "VERIFY_OK 12\n", "");
            compare(r.cfg.syncVerifiedMs, 12);
            compare(r.mock.playerOutput.volume, 0.5);
            compare(r.mock.notes[r.mock.notes.length - 1].title, "Sync verified");
            verify(!r.e._verifyPending);
        }

        function test_verify_timers_scale_with_the_group() {
            // The fixed 35 s guard fired mid-isolation on every 5-speaker
            // run — the arithmetic must come from the group size.
            var r = rig([dev(wired), dev(btSink)]);
            activate(r);
            r.e._verifyArmTimers();
            // n=2 members, 1 bluetooth: settle 8s + 3s, guard = settle +
            // (10 + 2*27)s + 12s headroom. The 27 is what one member costs
            // when it needs its retry round: two rounds of up to three
            // 0.6+3.2 s captures.
            compare(r.e.verifySettleInterval(), 11000);
            compare(r.e.verifyGuardInterval(), 11000 + 64000 + 12000);
        }

        function test_empty_jacks_step_aside_from_the_clicks() {
            // Jack detection said "not available" — nobody clicks into a
            // hole in the air, and the start note says who sat out. The
            // real room this comes from: two never-used front-panel jacks
            // took turns failing the verify, one alarming verdict per run.
            var r = rig([dev(wired), dev(wired2), dev(btSink)]);
            activate(r);
            r.e.handleExec(": PW_PORTS;", JSON.stringify([
                { name: wired2, active_port: "p",
                  ports: [{ name: "p", availability: "not available" }] },
                { name: wired, active_port: "q",
                  ports: [{ name: "q", availability: "availability unknown" }] }
            ]), "");
            verify(r.e.portUnplugged(wired2));
            verify(!r.e.portUnplugged(wired));   // unknown is not unplugged
            r.e.calibrateSync();
            var cal = r.mock.execLog[r.mock.execLog.length - 1];
            verify(cal.indexOf(": PW_CALIB") === 0);
            verify(cal.indexOf(wired2) === -1);
            verify(cal.indexOf(wired) !== -1);
            var note = r.mock.notes[r.mock.notes.length - 1];
            compare(note.title, "Calibration started");
            verify(note.text.indexOf("desc of " + wired2) !== -1);
        }

        function test_silent_in_both_rounds_leaves_the_group_by_itself() {
            // Deaf through both rounds of a run is one strike, not a
            // verdict: a loud room can bury a healthy speaker's clicks.
            // Only a SECOND deaf run makes it a property of the output —
            // then it steps out, with a note saying how to come back.
            var r = rig([dev(wired), dev(wired2), dev(btSink)]);
            activate(r);
            r.e.handleExec(": PW_CALIB " + r.e._calibRunSeq + " " + btMac + " ;",
                           "CALIB_LVL " + wired + " 20000\nCALIB_OK 150\n", "");
            r.e.handleExec(": PW_VERIFY " + r.e._calibRunSeq + ";", "VERIFY_PARTIAL " + wired2 + "\n", "");
            verify(r.e.syncDeviceIncluded(wired2));         // strike one: kept
            var warn = r.mock.notes[r.mock.notes.length - 1];
            verify(warn.text.indexOf("next calibration") !== -1);
            r.e.handleExec(": PW_CALIB " + r.e._calibRunSeq + " " + btMac + " ;",
                           "CALIB_LVL " + wired + " 20000\nCALIB_OK 150\n", "");
            r.e.handleExec(": PW_VERIFY " + r.e._calibRunSeq + ";", "VERIFY_PARTIAL " + wired2 + "\n", "");
            verify(!r.e.syncDeviceIncluded(wired2));        // strike two: out
            var note = r.mock.notes[r.mock.notes.length - 1];
            verify(note.text.indexOf("left out of the group") !== -1);
        }

        function test_a_heard_speaker_wipes_its_eviction_slate() {
            // One deaf run, then a run where the mic DID hear the speaker:
            // the strike is wiped — a later deaf run starts the count over
            // instead of finishing an old one.
            var r = rig([dev(wired), dev(wired2), dev(btSink)]);
            activate(r);
            r.e.handleExec(": PW_CALIB " + r.e._calibRunSeq + " " + btMac + " ;",
                           "CALIB_LVL " + wired + " 20000\nCALIB_OK 150\n", "");
            r.e.handleExec(": PW_VERIFY " + r.e._calibRunSeq + ";", "VERIFY_PARTIAL " + wired2 + "\n", "");
            verify(r.e.syncDeviceIncluded(wired2));          // strike one
            r.e.handleExec(": PW_CALIB " + r.e._calibRunSeq + " " + btMac + " ;",
                           "CALIB_LVL " + wired + " 20000\n"
                           + "CALIB_LVL " + wired2 + " 8000\nCALIB_OK 150\n", "");
            r.e.handleExec(": PW_VERIFY " + r.e._calibRunSeq + ";", "VERIFY_OK 12\n", "");
            r.e.handleExec(": PW_CALIB " + r.e._calibRunSeq + " " + btMac + " ;",
                           "CALIB_LVL " + wired + " 20000\nCALIB_OK 150\n", "");
            r.e.handleExec(": PW_VERIFY " + r.e._calibRunSeq + ";", "VERIFY_PARTIAL " + wired2 + "\n", "");
            verify(r.e.syncDeviceIncluded(wired2));          // strike ONE again, not two
        }

        // A table that lives as long as the engine loses a key to a new
        // table, never to delete (TableLogic.js says why), so whatever was
        // held from before still has it.
        function test_a_heard_speaker_leaves_the_strikes_and_the_others_stay() {
            var r = rig([dev(wired), dev(wired2), dev(btSink)]);
            activate(r);
            r.e._verifyPartialStrikes = { "other_sink": 1 };
            r.e._verifyPartialStrikes[wired2] = 1;
            var before = r.e._verifyPartialStrikes;
            r.e.handleExec(": PW_CALIB " + r.e._calibRunSeq + " " + btMac + " ;",
                           "CALIB_LVL " + wired2 + " 8000\nCALIB_OK 150\n", "");
            compare(r.e._verifyPartialStrikes[wired2], undefined);
            compare(r.e._verifyPartialStrikes["other_sink"], 1);
            compare(before[wired2], 1);
        }

        function test_an_evicted_speaker_leaves_the_strikes_and_the_others_stay() {
            var r = rig([dev(wired), dev(wired2), dev(btSink)]);
            activate(r);
            r.e._verifyPartialStrikes = { "other_sink": 1 };
            r.e._verifyPartialStrikes[wired2] = 1;          // one deaf run behind it
            var before = r.e._verifyPartialStrikes;
            r.e.handleExec(": PW_CALIB " + r.e._calibRunSeq + " " + btMac + " ;",
                           "CALIB_LVL " + wired + " 20000\nCALIB_OK 150\n", "");
            r.e.handleExec(": PW_VERIFY " + r.e._calibRunSeq + ";", "VERIFY_PARTIAL " + wired2 + "\n", "");
            verify(!r.e.syncDeviceIncluded(wired2));         // strike two: out
            compare(r.e._verifyPartialStrikes[wired2], undefined);
            compare(r.e._verifyPartialStrikes["other_sink"], 1);
            verify(before[wired2] !== undefined);
        }

        function test_disable_makes_the_running_calibrations_ack_stale() {
            // Disable mid-clicks bumps the run generation: the orphaned
            // shell's ack minutes later must not arm a verify against a dead
            // group — nor launch an unasked-for 85% run over whatever the
            // user is listening to by then.
            var r = rig([dev(wired), dev(btSink)]);
            activate(r);
            r.e.calibrateSync();
            var seq = r.e._calibRunSeq;
            r.e.combineOutputsDisable();
            var before = r.mock.execLog.length;
            var notesBefore = r.mock.notes.length;
            r.e.handleExec(": PW_CALIB " + seq + " " + btMac + " P55 ;",
                           "CALIB_FAIL no click heard\n", "");
            compare(r.mock.execLog.length, before);          // no 85% retry
            compare(r.mock.notes.length, notesBefore);       // no toast
            verify(!r.e._calibrating);
            verify(!r.e._verifyPending);
        }

        function test_a_speaker_too_loud_to_measure_is_not_evicted() {
            // A speaker so loud its clicks saturate the mic gets CALIB_XLAG
            // and CALIB_CLIP but no CALIB_LVL. It was heard as loudly as
            // physically possible — the eviction road must NOT then kick it
            // out as "silent through both rounds".
            var r = rig([dev(wired), dev(wired2), dev(btSink)]);
            activate(r);
            r.e.handleExec(": PW_CALIB " + r.e._calibRunSeq + " " + btMac + " ;",
                           "CALIB_LVL " + wired + " 20000\n"
                           + "CALIB_XLAG " + wired2 + " 30\n"
                           + "CALIB_CLIP " + wired2 + "\nCALIB_OK 150\n", "");
            r.e.handleExec(": PW_VERIFY " + r.e._calibRunSeq + ";", "VERIFY_PARTIAL " + wired2 + "\n", "");
            verify(r.e.syncDeviceIncluded(wired2));   // kept, loud is not silent
            var note = r.mock.notes[r.mock.notes.length - 1];
            verify(note.text.indexOf("may be muted or off") !== -1);
        }

        function test_a_speaker_heard_in_round_one_is_not_thrown_out() {
            // The same partial verdict for a sink that DID click in round 1
            // is a real problem worth a warning — but not an eviction: a
            // muted amp or a walked-off Bluetooth speaker comes back.
            var r = rig([dev(wired), dev(wired2), dev(btSink)]);
            activate(r);
            r.e.handleExec(": PW_CALIB " + r.e._calibRunSeq + " " + btMac + " ;",
                           "CALIB_LVL " + wired + " 20000\n"
                           + "CALIB_LVL " + wired2 + " 9000\nCALIB_OK 150\n", "");
            r.e.handleExec(": PW_VERIFY " + r.e._calibRunSeq + ";", "VERIFY_PARTIAL " + wired2 + "\n", "");
            verify(r.e.syncDeviceIncluded(wired2));
            var note = r.mock.notes[r.mock.notes.length - 1];
            verify(note.text.indexOf("may be muted or off") !== -1);
        }

        function test_verify_clicks_ride_at_a_known_volume() {
            // The connect cap (or a night-time turn-down) leaves a sink at
            // 40% — through-path clicks at that level fall under the noise
            // gate and a healthy speaker reads as unheard. The check parks
            // every member at the calibration's 55% and restores the exact
            // levels in the same shell.
            var r = rig([dev(wired), dev(btSink)]);
            activate(r);
            r.e._verifyPending = true;
            // Members are frozen when the timers arm; the launch measures
            // exactly that set (guard budget and argv can't disagree).
            r.e._verifyArmTimers();
            r.e._verifyLaunch();
            var cmd = r.mock.execLog[r.mock.execLog.length - 1];
            verify(/^: PW_VERIFY \d+;/.test(cmd));
            verify(cmd.indexOf("pactl set-sink-volume \"$w0\" 55%") !== -1);
            verify(cmd.indexOf("pactl set-sink-volume \"$w1\" 55%") !== -1);
            verify(cmd.indexOf("${y0:-55%}") !== -1);   // the exact level returns
            verify(cmd.indexOf("${y1:-55%}") !== -1);
            verify(cmd.indexOf("' verify '") !== -1);
        }

        function test_empty_jack_does_not_inflate_the_verify_budget() {
            var r = rig([dev(wired), dev(wired2), dev(btSink)]);
            activate(r);
            r.e.handleExec(": PW_PORTS;", JSON.stringify([
                { name: wired2, active_port: "p",
                  ports: [{ name: "p", availability: "not available" }] }
            ]), "");
            r.e._verifyArmTimers();
            // Two measurable members (wired + bt), not three.
            compare(r.e.verifySettleInterval(), 11000);
            compare(r.e.verifyGuardInterval(), 11000 + 64000 + 12000);
        }

        function test_rebuild_holds_during_measurement_and_releases_after() {
            // A rebuild landing mid-verify unloads the loopback a click is
            // riding — nudges and retries must wait their turn.
            var r = rig([dev(wired), dev(btSink)]);
            activate(r);
            var before = r.mock.execLog.length;
            r.e._verifyPending = true;
            r.e._combineRebuildLoopbacks();
            compare(r.mock.execLog.length, before);   // nothing fired
            verify(r.e._rebuildHeld);
            r.e.handleExec(": PW_VERIFY " + r.e._calibRunSeq + ";", "VERIFY_OK 3\n", "");
            var reloop = false;
            for (var i = before; i < r.mock.execLog.length; i++)
                if (r.mock.execLog[i].indexOf(": PW_RELOOP") === 0) reloop = true;
            verify(reloop);                            // held rebuild ran
            verify(!r.e._rebuildHeld);
        }

        function test_every_verdict_wears_the_unmute_belt() {
            // The script's own unmutes can be swallowed by a drowsy pactl —
            // the widget re-asserts them on every verdict, idempotently.
            var r = rig([dev(wired), dev(btSink)]);
            activate(r);
            r.e._verifyPending = true;
            r.e._verifyArmTimers();
            r.e._verifyLaunch();
            r.mock.mediaDevs = { audioOutputs: [dev(wired), dev(btSink), dev(wired2)] };
            r.e.handleExec(": PW_VERIFY " + r.e._calibRunSeq + ";", "VERIFY_OK 3\n", "");
            var belted = false;
            for (var i = 0; i < r.mock.execLog.length; i++)
                if (r.mock.execLog[i].indexOf(": PW_UNMUTE;") === 0
                    && r.mock.execLog[i].indexOf("set-sink-mute '" + btSink + "' 0") !== -1)
                    belted = true;
            verify(belted);
            // A speaker plugged in during the check never took part.
            verify(lastSent(r, ": PW_UNMUTE;").indexOf(wired2) === -1);
        }

        function test_a_check_without_a_verdict_cannot_say_who_was_muted() {
            var r = rig([dev(wired), dev(btSink)]);
            activate(r);
            r.e._verifyPending = true;
            r.e._verifyArmTimers();
            r.e._verifyLaunch();
            r.e.handleExec(lastSent(r, ": PW_VERIFY "), "", "python3 not found");
            compare(sent(r, ": PW_UNMUTE;").length, 0);
            compare(r.e._verifyMembers.length, 0);
        }

        function test_verify_partial_names_the_unheard_speaker() {
            // A speaker that DID click in round 1 but vanished in round 2
            // must fail the verify LOUDLY — a small spread computed from
            // the survivors is the same optimistic-signal disease the wake
            // tone was cured of. (A speaker silent in BOTH rounds takes the
            // eviction road instead — its own test below.)
            var r = rig([dev(wired), dev(btSink)]);
            r.e._calibHeard = (function() { var h = {}; h[btSink] = true; return h; })();
            r.e._calibVolumeBefore = 0.5;
            r.mock.playerOutput.volume = 0;
            r.e._verifyPending = true;
            r.e.handleExec(": PW_VERIFY " + r.e._calibRunSeq + ";", "VERIFY_PARTIAL " + btSink + "\n", "");
            compare(r.cfg.syncVerifiedMs, -1);            // NOT confirmed
            compare(r.mock.playerOutput.volume, 0.5);     // volume still returns
            var note = r.mock.notes[r.mock.notes.length - 1];
            compare(note.icon, "dialog-warning");
            verify(note.text.indexOf("Could not hear") !== -1);
            verify(!r.e._verifyPending);
        }

        function test_verify_residual_feeds_back_and_reverifies_once() {
            // The closed loop: a measured through-path residual lands in the
            // speaker's stored lag, the loopbacks rebuild, and ONE more
            // verify runs — volume stays muted until the second verdict.
            var m = {}; m[btMac] = 213;
            var r = rig([dev(wired), dev(btSink)],
                        { syncOffsetMap: JSON.stringify(m) });
            activate(r);
            r.e._calibVolumeBefore = 0.5;
            r.mock.playerOutput.volume = 0;
            r.e._verifyPending = true;
            r.e.handleExec(": PW_VERIFY " + r.e._calibRunSeq + ";",
                           "VERIFY_LAG " + wired + " 0\nVERIFY_LAG " + btSink + " 149\nVERIFY_OK 149\n", "");
            // The first reading proposes and stays muted for its twin.
            compare(JSON.parse(r.cfg.syncOffsetMap)[btMac], 213);
            verify(r.e._verifyPending);
            compare(r.mock.playerOutput.volume, 0);
            r.e.handleExec(": PW_VERIFY " + r.e._calibRunSeq + ";",
                           "VERIFY_LAG " + wired + " 0\nVERIFY_LAG " + btSink + " 149\nVERIFY_OK 149\n", "");
            compare(JSON.parse(r.cfg.syncOffsetMap)[btMac], 362);  // 213 + 149
            verify(r.e._verifyCorrected);
            verify(r.e._verifyPending);                 // confirming round armed
            compare(r.mock.playerOutput.volume, 0);     // still muted for it
            r.e.handleExec(": PW_VERIFY " + r.e._calibRunSeq + ";", "VERIFY_OK 3\n", "");
            compare(r.cfg.syncVerifiedMs, 3);
            compare(r.mock.playerOutput.volume, 0.5);   // and now released
            verify(!r.e._verifyPending);
        }

        function test_verify_pathology_flushes_the_bluetooth_route() {
            // Past ~900 ms the number is not a lag but a stuck buffer —
            // more delay never cures it; a suspend/resume bounce does.
            var r = rig([dev(wired), dev(btSink)]);
            activate(r);
            r.e._verifyPending = true;
            r.e.handleExec(": PW_VERIFY " + r.e._calibRunSeq + ";",
                           "VERIFY_LAG " + wired + " 0\nVERIFY_LAG " + btSink + " 2320\nVERIFY_OK 2320\n", "");
            var flushed = false;
            for (var i = 0; i < r.mock.execLog.length; i++)
                if (r.mock.execLog[i].indexOf(": PW_FLUSH;") === 0
                    && r.mock.execLog[i].indexOf("suspend-sink '" + btSink + "'") !== -1)
                    flushed = true;
            verify(flushed);
            verify(r.e._verifyPending);                 // round two armed
        }

        function test_verify_failure_unmutes_without_extra_noise() {
            // The calibration verdict was already reported; a verify that
            // heard nothing must hand the volume back and stay quiet.
            var r = rig([dev(wired), dev(btSink)]);
            r.e._calibVolumeBefore = 0.5;
            r.mock.playerOutput.volume = 0;
            r.e._verifyPending = true;
            r.e.handleExec(": PW_VERIFY " + r.e._calibRunSeq + ";", "VERIFY_FAIL nothing heard\n", "");
            compare(r.cfg.syncVerifiedMs, -1);
            compare(r.mock.playerOutput.volume, 0.5);
            compare(r.mock.notes.length, 0);
            verify(!r.e._verifyPending);
        }

        function test_trim_moved_during_rebuild_lands_on_the_fresh_modules() {
            // The rebuild kills the module→sink map with the modules; a
            // slider moved mid-flight used to volume a corpse. The ack's
            // reconcile pass must bring the FRESH module to the stored value.
            var r = rig([dev(wired), dev(btSink)]);
            activate(r);
            r.e._combineRebuildLoopbacks();
            compare(r.e._combineModuleForKey(wired), "");   // map died with the flight
            r.e.setDeviceTrim(wired, 0.5);                  // dragged mid-rebuild
            r.e.handleExec(": PW_RELOOP " + r.e._combineLoadSeq + " " + r.e._reloopJob + ";",
                           "LB 201 " + wired + "\nLB 202 " + btSink + "\n", "");
            wait(400);                                      // the 250 ms apply debounce
            var last = r.mock.execLog[r.mock.execLog.length - 1];
            verify(last.indexOf(": PW_TRIM;") === 0);
            verify(last.indexOf("m=201") !== -1);           // the fresh module id
            verify(last.indexOf("50%") !== -1);             // the stored balance
        }

        function test_trim_moved_during_enable_lands_on_the_adopted_modules() {
            var r = rig([dev(wired), dev(btSink)]);
            r.e._combineAvailable = true;
            r.e.combineOutputsEnable();
            r.e.setDeviceTrim(wired, 0.6);                  // dragged mid-load
            r.e.handleExec(": PW_COMBINE " + r.e._combineLoadSeq + ";",
                           "PREVDEF usb_dac\nNULL 77\nLB 101 " + wired
                           + "\nLB 102 " + btSink + "\n", "");
            wait(400);
            var last = r.mock.execLog[r.mock.execLog.length - 1];
            verify(last.indexOf(": PW_TRIM;") === 0);
            verify(last.indexOf("m=101") !== -1);
            verify(last.indexOf("60%") !== -1);
        }

        function test_watchdog_queues_a_second_speaker() {
            // Two speakers connecting back to back: the single slot used to
            // be overwritten and the first speaker's watch silently died.
            var r = rig([dev(wired), dev(btSink)]);
            activate(r);
            r.e._btJoinWatchArm(btMac, "JBL");
            r.e._btJoinWatchArm("11:22:33:44:55:66", "Sony");
            compare(r.e._btJoinWatchMac, btMac);            // first keeps the slot
            compare(r.e._btJoinWatchQueue.length, 1);
            r.e._btJoinWatchStop();                         // first resolved
            compare(r.e._btJoinWatchMac, "11:22:33:44:55:66");
            compare(r.e._btJoinWatchQueue.length, 0);
        }

        function test_a_dismissed_speaker_loses_its_queued_turn_too() {
            // Disconnect/forget used to clear only the active slot: a QUEUED
            // speaker was still paged and kicked after the slot freed up.
            var r = rig([dev(wired), dev(btSink)]);
            activate(r);
            r.e._btJoinWatchArm(btMac, "JBL");
            r.e._btJoinWatchArm("11:22:33:44:55:66", "Sony");
            compare(r.e._btJoinWatchQueue.length, 1);
            r.e._btJoinWatchDismiss("11:22:33:44:55:66");
            compare(r.e._btJoinWatchQueue.length, 0);
            compare(r.e._btJoinWatchMac, btMac);            // the active watch stays
            r.e._btJoinWatchStop();
            compare(r.e._btJoinWatchMac, "");               // and Sony is not armed
        }

        function test_dismissing_the_active_watch_promotes_the_next_in_line() {
            var r = rig([dev(wired), dev(btSink)]);
            activate(r);
            r.e._btJoinWatchArm(btMac, "JBL");
            r.e._btJoinWatchArm("11:22:33:44:55:66", "Sony");
            r.e._btJoinWatchDismiss(btMac);
            compare(r.e._btJoinWatchMac, "11:22:33:44:55:66");
            compare(r.e._btJoinWatchQueue.length, 0);
        }

        function test_a_dismissal_also_forgets_the_lost_member() {
            // The lost-members sweep remembers who played in the group; a
            // hand-disconnected speaker must not be "walked back in" when
            // its sink disappears a moment later.
            var r = rig([dev(wired), dev(btSink)]);
            activate(r);
            r.e._btWatchLostMembers();                      // seeds _btMembersSeen
            verify(r.e._btMembersSeen[btMac] !== undefined);
            r.e._btJoinWatchDismiss(btMac);
            verify(r.e._btMembersSeen[btMac] === undefined);
            r.mock.mediaDevs = { audioOutputs: [dev(wired)] };   // the sink is gone
            r.e._btWatchLostMembers();
            compare(r.e._btJoinWatchMac, "");               // nobody is paged
        }

        function test_a_lost_or_dismissed_member_leaves_the_others_remembered() {
            var second = "bluez_output.11_22_33_44_55_66.1", third = "bluez_output.77_88_99_AA_BB_CC.1";
            var secondMac = "11:22:33:44:55:66", thirdMac = "77:88:99:AA:BB:CC";
            var r = rig([dev(wired), dev(btSink), dev(second), dev(third)]);
            activate(r);
            r.e._btWatchLostMembers();                      // seeds all three
            var before = r.e._btMembersSeen;
            r.e._btJoinWatchDismiss(secondMac);
            compare(r.e._btMembersSeen[secondMac], undefined);
            compare(r.e._btMembersSeen[btMac], btSink);
            compare(before[secondMac], second);
            before = r.e._btMembersSeen;
            r.mock.mediaDevs = { audioOutputs: [dev(wired), dev(third)] };
            r.e._btWatchLostMembers();                      // the first one left on its own
            compare(r.e._btMembersSeen[btMac], undefined);
            compare(r.e._btMembersSeen[thirdMac], third);
            compare(before[btMac], btSink);
            compare(r.e._btJoinWatchMac, btMac);            // and is walked back in
        }

        function test_watchdog_stop_clears_a_stranded_kick_flag() {
            // A kick whose ack never lands used to leave _btKickInFlight
            // stuck true — every later watch's tick hold froze forever.
            var r = rig([dev(wired), dev(btSink)]);
            activate(r);
            r.e._btJoinWatchArm(btMac, "JBL");
            r.e._btKickInFlight = true;
            r.e._btJoinWatchStop();
            verify(!r.e._btKickInFlight);
        }

        // ── balance adoption (cast devices joining the group) ────────────

        function test_adopt_trim_keeps_a_remembered_choice() {
            var r = rig([]);
            r.e.adoptTrim("uuid-1", 0.6);
            fuzzyCompare(r.e.trimOf("uuid-1"), 0.6, 0.001);
            verify(r.e.hasTrim("uuid-1"));
            r.e.adoptTrim("uuid-1", 0.2);       // a stored balance always wins
            fuzzyCompare(r.e.trimOf("uuid-1"), 0.6, 0.001);
        }

        function test_adopt_trim_ignores_full_level_and_clamps() {
            var r = rig([]);
            r.e.adoptTrim("uuid-2", 1.0);       // full level = no entry
            verify(!r.e.hasTrim("uuid-2"));
            r.e.adoptTrim("uuid-3", 3.7);       // clamped into the valid range
            verify(!r.e.hasTrim("uuid-3"));     // ...which lands on full level
            r.e.adoptTrim("uuid-4", 0.0001);    // below the smallest step a device is told
            fuzzyCompare(r.e.trimOf("uuid-4"), 0.001, 0.0001);
        }

        // ── the join watchdog ─────────────────────────────────────────────

        function test_watchdog_kicks_once_then_waits_out_its_own_cure() {
            // Two wired devices make the sync; the WATCHED Bluetooth sink
            // never appears — the watchdog's reason to exist.
            var r = rig([dev(wired), dev(wired2)]);
            activate(r);
            r.e._btJoinWatchMac = btMac;
            r.e._btJoinWatchName = "JBL";
            for (var i = 0; i < 4; i++) r.e._btJoinWatchTick();
            compare(r.e._btJoinWatchTicks, 4);
            verify(r.e._btKickInFlight);
            var kick = r.mock.execLog[r.mock.execLog.length - 1];
            verify(kick.indexOf(": BT_KICK " + btMac + ";") === 0);   // MAC in sentinel
            // The kick is a PROFILE bounce now — measured on a real JBL
            // Flip 7, a software bluetoothctl disconnect can destroy the
            // pairing outright, so the link must never be touched.
            verify(kick.indexOf("set-card-profile") !== -1);
            verify(kick.indexOf("bluetoothctl disconnect") === -1);
            // Held while the kick is in flight — the countdown must not
            // starve the cure it started itself.
            r.e._btJoinWatchTick();
            compare(r.e._btJoinWatchTicks, 4);
            // A STALE kick's ack (some other MAC) must not touch this state.
            r.e.handleExec(": BT_KICK AA:BB:CC:DD:EE:00; x", "", "");
            compare(r.e._btJoinWatchTicks, 4);
            verify(r.e._btKickInFlight);
            // The matching kick's ack resets the window for the reconnect.
            r.e.handleExec(": BT_KICK " + btMac + "; x", "", "");
            compare(r.e._btJoinWatchTicks, 0);
            verify(!r.e._btKickInFlight);
            compare(r.mock.btListed, 1);
        }

        function test_watchdog_gives_up_with_a_note_after_the_window() {
            var r = rig([dev(wired), dev(wired2)]);
            activate(r);
            r.e._btJoinWatchMac = btMac;
            r.e._btJoinWatchName = "JBL";
            r.e._btJoinKicked = true;          // the kick already happened
            for (var i = 0; i < 15; i++) r.e._btJoinWatchTick();
            compare(r.e._btJoinWatchMac, "");  // watch stopped
            compare(r.mock.notes.length, 1);
            compare(r.mock.notes[0].title, "JBL did not join the sync");
        }

        function test_watchdog_holds_while_a_connect_is_in_flight() {
            var r = rig([dev(wired), dev(wired2)]);
            activate(r);
            r.e._btJoinWatchMac = btMac;
            r.mock._btConnectingMac = btMac;
            r.e._btJoinWatchTick();
            compare(r.e._btJoinWatchTicks, 0); // held, not counted
        }

        // ── idle teardown ─────────────────────────────────────────────────

        // What the question prints back: the widget's host is pid 100, the
        // group's sink is number 57 and `speaker`, when named, is number 60.
        function parkReply(r, streams, speaker) {
            return "HOST 100\n57\t" + r.e._combineSinkName + "\tPipeWire\tfloat32le 2ch 48000Hz\tIDLE\n"
                 + (speaker ? "60\t" + speaker + "\tPipeWire\ts32le 2ch 48000Hz\tRUNNING\n" : "")
                 + (streams || []).map((s, i) => "Sink Input #" + (200 + i)
                       + "\n\tOwner Module: n/a\n\tClient: n/a\n\tSink: " + s.sink
                       + "\n\tProperties:\n\t\tapplication.process.id = \"" + s.pid + "\"\n").join("\n")
                 + "\nEND\n";
        }

        // One idle tick, and the answer to whatever it asked.
        function idleRound(r, streams, reply) {
            var lenBefore = r.mock.execLog.length;
            r.e._idleTeardownTick();
            r.mock.execLog.slice(lenBefore).filter(c => c.indexOf(": PW_IDLEQ ") === 0)
                .forEach(c => r.e.handleExec(c, reply === undefined ? parkReply(r, streams) : reply, ""));
        }

        function test_idle_teardown_parks_and_sound_wakes_the_graph() {
            var r = rig([dev(wired), dev(btSink)]);
            activate(r);
            idleRound(r, []);
            verify(!r.e._combineActive);            // parked...
            compare(r.cfg.combineWanted, true);     // ...but still wanted
            verify(r.e._combineIdleParked);
            // Sound comes back INSIDE the park's async tail — the wake must
            // queue for the unload ack, not race it for the default sink.
            var lenBefore = r.mock.execLog.length;
            r.mock.anythingPlaying = true;
            verify(r.mock.execLog.slice(lenBefore).join("\n").indexOf(": PW_COMBINE") === -1);
            verify(r.e._combineWakeQueued);
            // The tail lands — the queued wake takes the normal enable road.
            r.e.handleExec(": PW_UNCOMBINE_DONE;", "MASTER 80\n", "");
            verify(!r.e._combineIdleParked);
            var fresh = r.mock.execLog.slice(lenBefore).join("\n");
            verify(fresh.indexOf(": PW_COMBINE") !== -1);
        }

        function test_idle_teardown_waits_out_a_measurement() {
            var r = rig([dev(wired), dev(btSink)]);
            activate(r);
            r.e._calibrating = true;
            r.e._idleTeardownTick();
            verify(r.e._combineActive);             // never parked mid-run
            r.e._calibrating = false;
            r.mock.anythingPlaying = true;
            r.mock.anythingPlaying = false;
            idleRound(r, []);
            verify(!r.e._combineActive);
        }

        // The teardown moves every stream in the group onto a speaker at its
        // own level. A browser playing through a 15 % group would come out
        // about 50 dB louder, so the group stays while it plays.
        function test_idle_teardown_keeps_a_group_another_program_plays_into() {
            var r = rig([dev(wired), dev(btSink)]);
            activate(r);
            var clock = findChild(r.e, "idleClock");
            if (clock) clock.stop();
            idleRound(r, [{ sink: 57, pid: "200" }]);
            verify(r.e._combineActive, "the browser's sound stays where it is");
            verify(!r.e._combineIdleParked);
            verify(clock && clock.running, "asked again in another quarter of an hour");
            idleRound(r, []);                       // the browser fell quiet
            verify(!r.e._combineActive);
            verify(r.e._combineIdleParked);
        }

        // A call that plays straight into a speaker the park turns down.
        function test_idle_teardown_waits_for_a_call_in_a_speaker_it_turns_down_data() {
            return [{ tag: "a speaker of the group", speaker: wired },
                    { tag: "the default from before the group", speaker: "usb_dac" },
                    { tag: "the widget's output from before the group", speaker: "usb_headset" }];
        }
        function test_idle_teardown_waits_for_a_call_in_a_speaker_it_turns_down(data) {
            var r = rig([dev(wired), dev(btSink)]);
            r.cfg.audioOutputDevice = "usb_headset";
            activate(r);
            idleRound(r, [], parkReply(r, [{ sink: 60, pid: "200" }], data.speaker));
            verify(r.e._combineActive, "the call dropped to the group's share of the speaker");
            verify(!r.e._combineIdleParked);
            idleRound(r, [], parkReply(r, [], data.speaker));       // hung up
            verify(r.e._combineIdleParked);
        }

        function test_idle_teardown_moves_nothing_without_an_answer() {
            var r = rig([dev(wired), dev(btSink)]);
            activate(r);
            var clock = findChild(r.e, "idleClock");
            if (clock) clock.stop();
            var lenBefore = r.mock.execLog.length;
            r.e._idleTeardownTick();
            verify(r.e._combineActive, "nothing comes down before the answer");
            verify(clock && clock.running);
            compare(r.mock.execLog.length, lenBefore + 1);
            // A wedged sound server, and a reply cut short half way.
            r.e.handleExec(r.mock.execLog[lenBefore], "", "");
            verify(r.e._combineActive);
            idleRound(r, [], "HOST 100\n57\t" + r.e._combineSinkName + "\tPipeWire\n");
            verify(r.e._combineActive);
            verify(!r.e._combineIdleParked);
        }

        function test_idle_teardown_knows_the_widgets_own_paused_stream() {
            var own = [{ sink: 57, pid: "100" }];
            var r = rig([dev(wired), dev(btSink)]);
            activate(r);
            idleRound(r, own);                      // nothing paused: not this widget's
            verify(r.e._combineActive);
            r.e.holdsPause = true;
            idleRound(r, own);
            verify(!r.e._combineActive);
        }

        function test_idle_teardown_drops_an_answer_that_is_out_of_date() {
            var r = rig([dev(wired), dev(btSink)]);
            activate(r);
            var lenBefore = r.mock.execLog.length;
            r.e._idleTeardownTick();
            var asked = r.mock.execLog[lenBefore];
            r.mock.anythingPlaying = true;          // a song in between
            r.mock.anythingPlaying = false;
            r.e.handleExec(asked, parkReply(r, []), "");
            verify(r.e._combineActive);
            // The same for a measurement that began while the question was out.
            lenBefore = r.mock.execLog.length;
            r.e._idleTeardownTick();
            r.e._calibrating = true;
            r.e.handleExec(r.mock.execLog[lenBefore], parkReply(r, []), "");
            verify(r.e._combineActive);
        }

        // ── the automatic caretaker ───────────────────────────────────────

        function test_only_the_users_click_sweeps_stale_exclusions() {
            // Every speaker unticked, the wish still on from an earlier
            // evening: the startup probe and the resurrect knocks replay the
            // wish, and replaying it must not undo per-speaker choices that
            // were each an explicit act — the group would come back playing
            // on ALL of them with no gesture at all.
            var r = rig([dev(wired), dev(btSink)], { combineWanted: true });
            r.cfg.syncExcluded = JSON.stringify(_allExcluded(r));
            r.e._loadSyncExcluded();
            r.e._combineAvailable = true;
            r.e.combineOutputsEnable();
            compare(r.mock.execLog.length, 0);
            verify(!r.e._combineWantActive);
            // The user's own click IS the explicit action of right now —
            // the sweep runs and the group builds.
            r.e.combineOutputsEnable(true);
            compare(r.cfg.syncExcluded, "{}");
            verify(r.e._combineWantActive);
            verify(r.mock.execLog.length > 0);
            verify(r.mock.execLog[0].indexOf(": PW_COMBINE") === 0);
        }

        function _allExcluded(r) {
            // Key exclusions exactly as the engine would: through its own
            // trim-key mapping, so the test cannot drift from the code.
            var m = {};
            var all = r.e._combineAllSinks();
            for (var i = 0; i < all.length; i++)
                m[r.e._trimKeyForSink(all[i])] = true;
            return m;
        }

        function test_switching_the_caretaker_off_stops_its_listening() {
            // Off has to mean off from the moment it is switched — the
            // periodic listening stops and the probe in flight is killed,
            // not merely forgotten.
            var r = rig([dev(wired), dev(btSink)], { syncAutoCare: true });
            activate(r);
            r.mock.execLog = [];
            r.cfg.syncAutoCare = false;
            verify(!r.e._verifyPending);
            verify(!r.e.verifySettleRunning());
            var killed = false;
            for (var i = 0; i < r.mock.execLog.length; i++)
                if (String(r.mock.execLog[i]).indexOf("PW_DRIFTKILL") !== -1
                    || String(r.mock.execLog[i]).indexOf("kill") !== -1)
                    killed = true;
            verify(killed);
        }

        function test_a_hand_started_calibration_is_not_cancelled_by_the_switch() {
            // The switch governs the caretaker, not the user: a calibration
            // started by hand keeps going when auto-care is turned off.
            var r = rig([dev(wired), dev(btSink)], { syncAutoCare: true });
            activate(r);
            r.e.calibrateSync();
            verify(r.e._calibrating);
            verify(!r.e._autoCareParked);
            r.cfg.syncAutoCare = false;
            verify(r.e._calibrating);
        }

        function test_a_fresh_install_inherits_the_level_instead_of_blasting() {
            // The stored master starts at "never set". A fresh install must
            // then ramp to what the machine was ALREADY playing at, because
            // the combined sink becomes the system output — assuming full
            // scale hands the room a volume nobody asked for. The old
            // default of 100 made this branch unreachable.
            var r = rig([dev(wired), dev(btSink)]);
            compare(r.cfg.combineMasterPct, 0);
            r.e._combineAvailable = true;
            r.e.combineOutputsEnable(true);
            r.mock.execLog = [];
            r.e.handleExec(": PW_COMBINE " + r.e._combineLoadSeq + ";",
                           "PREVDEF usb_dac\nPREVVOL 35\nNULL 77\nLB 101 " + wired
                           + "\nLB 102 " + btSink + "\n", "");
            var ramp = "";
            for (var i = 0; i < r.mock.execLog.length; i++)
                if (r.mock.execLog[i].indexOf(": PW_RAMP;") === 0) ramp = r.mock.execLog[i];
            verify(ramp !== "");
            // Ends where the machine was, not at full scale.
            verify(ramp.indexOf("35%") !== -1, ramp);
            verify(ramp.indexOf("100%") === -1, ramp);
        }

        function test_a_speaker_deaf_to_the_sweep_is_not_thrown_out() {
            // Measured on a real JBL: it plays music perfectly and carries
            // nothing at 18 kHz. Two inaudible checks in a row and the widget
            // ticked it out of its own group, with the user never touching
            // the box — the eviction rule was written for the AUDIBLE click,
            // where silence really does mean nothing audible behind it.
            var r = rig([dev(wired), dev(btSink)], { syncAutoCare: true });
            activate(r);
            r.e._verifyPending = true;
            r.e.handleExec(": PW_VERIFY " + r.e._calibRunSeq + ";",
                           "VERIFY_BY sweep\nVERIFY_PARTIAL " + btSink + "\n", "");
            verify(r.e.syncDeviceIncluded(r.e._trimKeyForSink(btSink)));
            verify(r.e._ultraDeaf[btSink] === true);
            // The audible road keeps its teeth: two strikes there still mean
            // an output with nothing behind it.
            r.e._verifyPending = true;
            r.e.handleExec(": PW_VERIFY " + r.e._calibRunSeq + ";",
                           "VERIFY_BY clicks\nVERIFY_PARTIAL " + btSink + "\n", "");
            r.e._verifyPending = true;
            r.e.handleExec(": PW_VERIFY " + r.e._calibRunSeq + ";",
                           "VERIFY_BY clicks\nVERIFY_PARTIAL " + btSink + "\n", "");
            verify(!r.e.syncDeviceIncluded(r.e._trimKeyForSink(btSink)));
        }

        function test_a_member_that_lost_its_loopback_is_rebuilt() {
            // A Bluetooth sink that dies and comes back wears the SAME name,
            // so the group signature never changes — and the rebuild that
            // would re-attach its loopback never ran. The speaker then plays
            // nothing for the rest of the session while the group looks
            // healthy. Measured on a real JBL: worked alone, silent in the
            // group, one loopback where there should have been two.
            var r = rig([dev(wired), dev(btSink)]);
            activate(r);
            verify(!r.e._combineMemberMissingLoopback());
            // The BT sink's loopback dies with its transport: the module map
            // loses that pair while the device itself is still listed.
            var pairs = {};
            for (var k in r.e._combineLoopbackSinkByModule)
                if (r.e._combineLoopbackSinkByModule[k] !== btSink)
                    pairs[k] = r.e._combineLoopbackSinkByModule[k];
            r.e._combineLoopbackSinkByModule = pairs;
            verify(r.e._combineMemberMissingLoopback());
            // A device event with an unchanged signature must still rebuild.
            r.mock.execLog = [];
            r.e.onOutputsChanged();
            verify(r.e.offsetDebounceRunning());
        }

        function test_the_drift_check_needs_a_bluetooth_ear() {
            var r = rig([dev(wired), dev(btSink)], { syncAutoCare: true });
            activate(r);
            verify(r.e._combineHasBtMember());
            // The speaker left with its sink: a wired-only room resamples
            // against the graph's own clock and drifts against nothing, so
            // the probe must not touch the microphone.
            r.mock.mediaDevs = { audioOutputs: [dev(wired), dev(wired2)] };
            verify(!r.e._combineHasBtMember());
            r.mock.execLog = [];
            r.e._driftProbe();
            compare(r.mock.execLog.length, 0);
            // The Bluetooth ear is back — the same probe listens again.
            r.mock.mediaDevs = { audioOutputs: [dev(wired), dev(btSink)] };
            r.e._driftProbe();
            compare(r.mock.execLog.length, 1);
            verify(r.mock.execLog[0].indexOf(": PW_DRIFT;") === 0);
        }

        function test_the_drift_probe_names_the_members_for_the_sweep() {
            // The probe measures each speaker with the inaudible sweep
            // instead of correlating whatever the music carries — which it
            // can only do if it is told who the speakers ARE. Before this
            // it passed the group's name and nothing else, and answered
            // "too quiet to tell" on any material without a beat.
            var r = rig([dev(wired), dev(btSink)], { syncAutoCare: true });
            activate(r);
            r.mock.execLog = [];
            r.e._driftProbe();
            compare(r.mock.execLog.length, 1);
            var cmd = r.mock.execLog[0];
            verify(cmd.indexOf(": PW_DRIFT;") === 0);
            verify(cmd.indexOf(" drift ") > 0);
            verify(cmd.indexOf(wired) > 0);
            verify(cmd.indexOf(btSink) > 0);
            // Nothing switched the sweep off, so nothing opts out of it.
            compare(cmd.indexOf("ONAIR_NO_ULTRA"), -1);
        }

        function test_unticking_the_caretaker_stops_a_probe_already_sweeping() {
            // The probe writes its pid and nobody ever read it back, so
            // there was no road that could stop one already measuring.
            // _autoCareParked is set when the RESULT lands, which means it
            // is false for the whole time the probe is actually playing —
            // the one moment the switch most needs to reach it.
            var r = rig([dev(wired), dev(btSink)], { syncAutoCare: true });
            activate(r);
            r.mock.execLog = [];
            r.e._driftProbe();
            verify(r.mock.execLog[0].indexOf(": PW_DRIFT;") === 0);
            verify(!r.e._autoCareParked);
            r.cfg.syncAutoCare = false;
            var killed = false;
            for (var i = 0; i < r.mock.execLog.length; i++)
                if (r.mock.execLog[i].indexOf(": PW_DRIFTKILL;") === 0) killed = true;
            verify(killed);
        }

        function test_each_member_carries_the_delay_it_is_played_with() {
            // The sweep is aimed at the member sink and so goes round the
            // loopback holding that member back. Without the lag travelling
            // with it, a room in perfect tune measures the entire spread the
            // calibration cancels and the caretaker "confirms" a drift that
            // is not there, every six minutes, forever.
            var r = rig([dev(wired), dev(btSink)],
                        { syncAutoCare: true, syncOffsetMs: 150 });
            activate(r);
            r.mock.execLog = [];
            r.e._driftProbe();
            var cmd = r.mock.execLog[0];
            // Each sink is followed by the delay its loopback ACTUALLY
            // carries: the slowest device sets the schedule and gets the
            // floor, everyone faster waits out the difference.
            verify(cmd.indexOf("'" + btSink + "' 60") > 0, cmd);
            verify(cmd.indexOf("'" + wired + "' 210") > 0, cmd);
        }

        function test_the_check_credits_what_is_deployed_not_what_the_map_says() {
            // A quiet fold writes the map and leaves the loopbacks alone
            // until a rebuild that costs the listener nothing. Between those
            // two moments the map is a promise and the room is a fact, and
            // the check has to add back the fact.
            //
            // Crediting the map is a feedback loop, and it ran: measured on
            // 2026-08-01 the map walked 207 -> 173 -> 150 while every
            // loopback still carried 207, because each fold's own step came
            // back to the next check looking like fresh drift in the same
            // direction and earned another fold. The room never moved.
            var r = rig([dev(wired), dev(btSink)],
                        { syncAutoCare: true, syncOffsetMs: 150 });
            activate(r);
            // The map moves — as a fold would move it — with no rebuild.
            var m = {}; m[btMac] = 168;
            r.cfg.syncOffsetMap = JSON.stringify(m);
            r.mock.execLog = [];
            r.e._driftProbe();
            var cmd = r.mock.execLog[0];
            // Still the delays the loopbacks were built with, not the new map.
            verify(cmd.indexOf("'" + btSink + "' 60") > 0, cmd);
            verify(cmd.indexOf("'" + wired + "' 210") > 0, cmd);
            verify(cmd.indexOf("'" + wired + "' 228") < 0, cmd);
        }

        function test_a_speaker_deaf_to_the_band_is_not_played_into_twice() {
            // Opening a stream is not free even when nothing comes back: two
            // outputs on the reporting desk are UCM devices of ONE USB card,
            // and waking the second switches the card's output path with an
            // audible relay click — heard twice, seconds after a periodic
            // check, while the sweep itself measures clean.
            var r = rig([dev(wired), dev(wired2), dev(btSink)], { syncAutoCare: true });
            activate(r);
            r.mock.execLog = [];
            r.e._driftProbe();
            verify(r.mock.execLog[0].indexOf(wired2) > 0);

            // The probe reports which one was deaf; it must not be played
            // into again.
            r.e.handleExec(": PW_DRIFT;",
                           "DRIFT_DEAF " + wired2 + "\nDRIFT_PARTIAL 1\nDRIFT_EST 4\n", "");
            r.mock.execLog = [];
            r.e._driftProbe();
            compare(r.mock.execLog.length, 1, "teine probe ei k\u00e4ivitunud");
            compare(r.mock.execLog[0].indexOf(wired2), -1);
            verify(r.mock.execLog[0].indexOf(btSink) > 0);
            verify(r.mock.execLog[0].indexOf(wired) > 0);

            // Rebuilding the group asks the question again — a speaker
            // replugged into a live jack deserves a fresh hearing. Checked
            // on the memory itself: the rebuild also raises its own busy
            // flag, and the probe correctly refuses to run over it.
            // A rebuild with the SAME speakers — which is what dragging
            // the fine-tune slider causes — must not forget: a speaker deaf
            // at 145 ms is just as deaf at 200, and re-testing it would hand
            // back the relay click on every nudge.
            r.e._combineRebuildLoopbacks();
            compare(Object.keys(r.e._ultraDeaf).length, 1);
            // A speaker leaving the group does reopen the question.
            r.mock.mediaDevs = { audioOutputs: [dev(wired), dev(btSink)] };
            r.e._combineRebuildLoopbacks();
            compare(Object.keys(r.e._ultraDeaf).length, 0);
        }

        function test_a_flickering_device_list_cannot_become_a_second_timer() {
            // The check's running condition reads the device list, which is
            // rebuilt on every refresh. Restarting the early check on each
            // one turned "a probe every six minutes" into probes 33 to 104 s
            // apart, measured live — and every probe opens a stream on each
            // member, which broke up the audio.
            var r = rig([dev(wired), dev(btSink)], { syncAutoCare: true });
            activate(r);
            r.mock.execLog = [];
            r.e._driftProbe();
            compare(r.mock.execLog.length, 1);
            var stamped = r.e._lastDriftProbeMs;
            verify(stamped > 0);

            // The list churns: same speakers, new array. The early check
            // must NOT re-arm.
            for (var i = 0; i < 5; i++)
                r.mock.mediaDevs = { audioOutputs: [dev(wired), dev(btSink)] };
            compare(r.e._lastDriftProbeMs, stamped);

            // A deliberate tick still answers at once — someone is waiting.
            r.e.noteAutoCareEnabled();
            compare(r.e._lastDriftProbeMs, 0);
            verify(r.e._autoCareJustArmed);
        }

        function test_by_ear_mode_never_reaches_the_microphone() {
            // Hiding the button is a UI fact; this is the contract. Someone
            // who says "do not listen to my room" must have that hold even
            // if a caretaker was already armed when they said it.
            var r = rig([dev(wired), dev(btSink)],
                        { syncAutoCare: true, syncManualOnly: true });
            activate(r);
            r.mock.execLog = [];
            r.e.calibrateSync(55);
            compare(r.mock.execLog.length, 0);
            r.e._driftProbe();
            compare(r.mock.execLog.length, 0);
            // And the periodic timer does not even arm.
            verify(!r.e._driftTimerRunningForTest());
        }

        function test_by_ear_stops_a_hand_measurement_and_ignores_its_late_result() {
            for (var enabled of [true, false]) {
                var r = rig([dev(wired), dev(btSink)], { syncAutoCare: enabled });
                activate(r);
                r.mock.playerOutput.volume = 0.63;
                r.e.calibrateSync();
                var run = lastSent(r, ": PW_CALIB ");
                verify(run !== "");
                r.cfg.syncManualOnly = true;
                r.cfg.syncAutoCare = false;
                compare(sent(r, ": PW_CALIBKILL;").length, 1);
                compare(tokenMarked(lastSent(r, ": PW_CALIBKILL;")), tokenAsked(run));
                compare(r.e.calibPhase, "");
                compare(r.mock.playerOutput.volume, 0.63);
                r.e.handleExec(run, "CALIB_OK 200\n", "");
                verify(!r.e.verifySettleRunning());
                r.e._verifyLaunch();
                compare(sent(r, ": PW_VERIFY ").length, 0);
            }
        }

        function test_by_ear_cancels_both_a_waiting_and_a_running_check() {
            for (var launched of [false, true]) {
                var r = rig([dev(wired), dev(btSink)]);
                activate(r);
                r.e.calibrateSync();
                r.e.handleExec(lastSent(r, ": PW_CALIB "), "CALIB_OK 160\n", "");
                verify(r.e.verifySettleRunning());
                if (launched) r.e._verifyLaunch();
                r.cfg.syncManualOnly = true;
                verify(!r.e.verifySettleRunning());
                compare(r.e.calibPhase, "");
                compare(r.mock.playerOutput.volume, 0.5);
                compare(sent(r, ": PW_CALIBKILL;").length, 1);
                compare(sent(r, ": PW_UNMUTE;").length, 0);
                r.e._verifyLaunch();
                compare(sent(r, ": PW_VERIFY ").length, launched ? 1 : 0);
            }
        }

        function test_a_check_cannot_launch_when_by_ear_is_already_selected() {
            var r = rig([dev(wired), dev(btSink)], { syncManualOnly: true });
            activate(r);
            r.e._verifyPending = true;
            r.e._verifyArmTimers();
            r.e._verifyLaunch();
            compare(sent(r, ": PW_VERIFY ").length, 0);
            compare(r.e.calibPhase, "");
            verify(!r.e.verifySettleRunning());
        }

        function test_cancel_does_not_unmute_speakers_the_listener_silenced() {
            var r = rig([dev(wired), dev(btSink)]);
            activate(r);
            r.e.calibrateSync();
            r.e.calibrateCancel();
            compare(sent(r, ": PW_UNMUTE;").length, 0);
            r.e._verifyPending = true;
            r.e._verifyArmTimers();
            r.e.calibrateCancel();
            compare(sent(r, ": PW_UNMUTE;").length, 0);
            compare(r.e._verifyMembers.length, 0);
        }

        function test_a_correction_lands_on_the_number_people_read() {
            // The slider shows syncOffsetMs; corrections land in the map.
            // With ONE Bluetooth speaker there is no doubt which number the
            // slider stands for, so it must follow — otherwise a speaker
            // quietly retuned for a week still reads as the value typed once.
            var r = rig([dev(wired), dev(btSink)],
                        { syncAutoCare: true, syncOffsetMs: 145 });
            activate(r);
            r.cfg.syncOffsetMap = JSON.stringify({ "AA:BB:CC:DD:EE:FF": 168 });
            r.e._mirrorTunedToSlider();
            compare(r.cfg.syncOffsetMs, 168);
            // Past the slider's own scale it stays put: a pinned slider
            // reads as a wrong number rather than a big one.
            r.cfg.syncOffsetMap = JSON.stringify({ "AA:BB:CC:DD:EE:FF": 1400 });
            r.e._mirrorTunedToSlider();
            compare(r.cfg.syncOffsetMs, 168);
        }

        function test_the_automatic_check_moves_the_number_people_read() {
            // End to end, the way a room does it: the check comes back with a
            // spread, the fold writes the map, and the slider — the only
            // number anyone actually reads — follows. The mirror was covered
            // on its own; the road from a verdict to that number was not, so
            // "does the automatic result move the number on screen" had no
            // answer in the suite at all.
            var r = rig([dev(wired), dev(btSink)],
                        { syncAutoCare: true, syncOffsetMs: 234 });
            activate(r);
            r.e._verifyPending = true;
            var care = "VERIFY_LAG " + wired + " 0\n"
                     + "VERIFY_LAG " + btSink + " 60\n"
                     + "VERIFY_OK 60\n";
            r.e.handleExec(": PW_VERIFY " + r.e._calibRunSeq + ";", care, "");
            r.e.handleExec(": PW_VERIFY " + r.e._calibRunSeq + ";", care, "");
            // The map carries the twice-confirmed correction...
            var m = JSON.parse(r.cfg.syncOffsetMap);
            compare(m[btMac], 294);
            // ...and so does the number on the slider.
            compare(r.cfg.syncOffsetMs, 294);
        }

        function test_an_implausible_pair_does_not_blame_the_microphone() {
            // Measured on the home desk: the run refused a -174 ms pair and
            // the SAME stdout carried six clean captures from both speakers,
            // yet the widget answered "make sure the microphone is not
            // covered". The refusal is right; the advice was not.
            var r = rig([dev(wired), dev(btSink)]);
            activate(r);
            r.e.calibrateSync(85);          // already the louder pass — no retry road
            r.e.handleExec(": PW_CALIB " + r.e._calibRunSeq + " " + btMac + " P85 ;",
                           "CALIB_SRC deadbeef1234\n"
                           + "CALIB_RAW sweep " + wired + " 1149.8 1135.0 1134.7\n"
                           + "CALIB_RAW sweep " + btSink + " 961.6 959.3 979.6\n"
                           + "CALIB_FAIL implausible result -174 ms\n", "");
            var inote = r.mock.notes[r.mock.notes.length - 1];
            compare(inote.title, "Calibration did not succeed");
            verify(inote.text.indexOf("microphone") === -1);
            verify(inote.text.indexOf("settle") !== -1);
            verify(!r.e._calibrating);
        }

        function test_an_unsteady_reading_is_not_a_deaf_speaker() {
            // The settle window refuses captures that scatter — but that
            // refusal must not land on the band-deaf shelf, which strikes
            // the member off the drift watch for the life of the group.
            var r = rig([dev(wired), dev(btSink)]);
            activate(r);
            r.e._calibVolumeBefore = 0.5;
            r.mock.playerOutput.volume = 0;
            r.e._verifyPending = true;
            r.e.handleExec(": PW_VERIFY " + r.e._calibRunSeq + ";",
                           "VERIFY_BY sweep\nVERIFY_UNSTEADY " + btSink + "\n", "");
            compare(r.e._ultraDeaf[btSink], undefined);  // not shelved
            compare(r.cfg.syncVerifiedMs, -1);           // no verdict claimed
            verify(!r.e._verifyPending);
            compare(r.mock.playerOutput.volume, 0.5);    // music handed back
            var unote = r.mock.notes[r.mock.notes.length - 1];
            verify(unote.text.indexOf("would not settle") !== -1);
        }

        function test_three_checks_that_agree_correct_the_map_without_a_sound() {
            // The road that measures in the state the listener listens in —
            // music flowing, the link warm, nobody muted — may fix the room
            // itself. Sign pinned against the room: with the fine-tune at
            // 152 the Bluetooth speaker was heard 13 ms EARLY, and an
            // independent sweep put the ideal at 165, so the stored lag has
            // to come DOWN by 13. Getting this backwards would drive a tuned
            // room apart every few minutes, which is why it has its own test.
            var m0 = {}; m0[btMac] = 178;
            var r = rig([dev(wired), dev(btSink)],
                        { syncAutoCare: true, syncOffsetMap: JSON.stringify(m0) });
            activate(r);
            var out = "DRIFT_EAR " + wired + " 1460\n"
                    + "DRIFT_EAR " + btSink + " 1447\n"
                    + "DRIFT_EST 13\n";
            r.e.handleExec(": PW_DRIFT;", out, "");
            compare(JSON.parse(r.cfg.syncOffsetMap)[btMac], 178);
            r.e.handleExec(": PW_DRIFT;", out, "");
            compare(JSON.parse(r.cfg.syncOffsetMap)[btMac], 178);   // two is not a median
            var quietFrom = r.mock.execLog.length;      // ignore the setup's own build
            r.e.handleExec(": PW_DRIFT;", out, "");     // three: the median stands
            compare(JSON.parse(r.cfg.syncOffsetMap)[btMac], 165);   // 178 - 13
            // The correction LANDS now, and the "without a sound" in this
            // test's name is still the whole point — it just stopped meaning
            // "nothing moved". Until 2026-08-12 the loopbacks were left
            // alone here, because the first correction that landed under
            // live music was a startling clatter. The make-before-break
            // crossfade fixed that for the settle road and this one
            // inherits it: the swap touches the WIRED loopback only, the
            // Bluetooth stream is never cut, and nothing is muted or parked.
            var swap = "";
            for (var j = quietFrom; j < r.mock.execLog.length; j++)
                if (r.mock.execLog[j].indexOf(": PW_LBSWAP") === 0) swap = r.mock.execLog[j];
            verify(swap !== "");
            verify(swap.indexOf("sink='" + wired + "'") !== -1);
            verify(swap.indexOf("sink='" + btSink + "'") === -1);
            verify(swap.indexOf("suspend-sink") === -1);
            // And nothing was muted or parked on the way — still the point.
            var muted = false;
            for (var i = 0; i < r.mock.execLog.length; i++)
                if (r.mock.execLog[i].indexOf("set-sink-mute") !== -1) muted = true;
            verify(!muted);
        }

        function test_the_check_says_which_number_it_measured() {
            // The reading used to be published as a distance only, so the
            // right value sat in the journal behind a subtraction the
            // listener had no reason to know how to do: "31 ms apart" and
            // a slider at 172 does not say whether to type 141 or 203.
            var m0 = {}; m0[btMac] = 172;
            var r = rig([dev(wired), dev(btSink)],
                        { syncAutoCare: true, syncOffsetMap: JSON.stringify(m0) });
            activate(r);
            r.e.handleExec(": PW_DRIFT;",
                           "DRIFT_EAR " + wired + " 1483\n"
                           + "DRIFT_EAR " + btSink + " 1452\n"
                           + "DRIFT_EST 31\n", "");
            verify(r.e.driftLastText.indexOf("141") !== -1);   // 172 - 31
        }

        function test_the_history_survives_the_switch_but_not_an_hour() {
            // Toggling auto-care used to discard the half-finished pair,
            // which punished the one gesture a listener makes when they want
            // the widget to hurry up. Age is what makes a reading stale.
            var m0 = {}; m0[btMac] = 172;
            var r = rig([dev(wired), dev(btSink)],
                        { syncAutoCare: true, syncOffsetMap: JSON.stringify(m0) });
            activate(r);
            var p1 = "DRIFT_EAR " + wired + " 1483\nDRIFT_EAR " + btSink + " 1452\nDRIFT_EST 31\n";
            var p2 = "DRIFT_EAR " + wired + " 1476\nDRIFT_EAR " + btSink + " 1456\nDRIFT_EST 20\n";
            r.e.handleExec(": PW_DRIFT;", p1, "");
            r.cfg.syncAutoCare = false;                 // the listener fidgets
            r.cfg.syncAutoCare = true;
            r.e.handleExec(": PW_DRIFT;", p2, "");
            r.e.handleExec(": PW_DRIFT;", p2, "");
            compare(JSON.parse(r.cfg.syncOffsetMap)[btMac], 152);   // 172 - 20
            // An hour-old reading is a different room; it may not take part.
            var r2 = rig([dev(wired), dev(btSink)],
                         { syncAutoCare: true, syncOffsetMap: JSON.stringify(m0) });
            activate(r2);
            r2.e.handleExec(": PW_DRIFT;", p1, "");
            r2.e.handleExec(": PW_DRIFT;", p1, "");
            r2.e._driftHistoryAt = [Date.now() - 60 * 60 * 1000,
                                    Date.now() - 60 * 60 * 1000];
            r2.e.handleExec(": PW_DRIFT;", p2, "");
            compare(r2.e._driftHistory.length, 1);
            compare(JSON.parse(r2.cfg.syncOffsetMap)[btMac], 172);  // untouched
        }

        function test_a_reading_of_zero_is_never_half_a_correction() {
            // Caught live: a probe read the room exactly in step and the
            // next read +12; their average moved the map by six. "Nothing
            // to do" averaged with "a little" is noise in a correction's
            // clothes, and a tuned room that keeps being nudged wanders.
            var m0 = {}; m0[btMac] = 144;
            var r = rig([dev(wired), dev(btSink)],
                        { syncAutoCare: true, syncOffsetMap: JSON.stringify(m0) });
            activate(r);
            r.e.handleExec(": PW_DRIFT;",
                           "DRIFT_EAR " + wired + " 1455\nDRIFT_EAR " + btSink + " 1455\nDRIFT_EST 0\n", "");
            r.e.handleExec(": PW_DRIFT;",
                           "DRIFT_EAR " + wired + " 1449\nDRIFT_EAR " + btSink + " 1461\nDRIFT_EST 12\n", "");
            compare(JSON.parse(r.cfg.syncOffsetMap)[btMac], 144);   // untouched
        }

        function test_the_probe_after_a_deploying_rebuild_is_spent_not_stored() {
            // The reload that LANDS a correction re-rolls the Bluetooth
            // buffering the next probe measures, so that reading describes
            // the correction rather than the room. Live: -17 right after a
            // reload, 0 next. The fold itself moves nothing physical and
            // spends nothing — the spent-at-fold flag used to throw away a
            // valid reading of a room the fold had not touched yet.
            // The wired member is the slower one here (200 against the
            // Bluetooth 125), so the correction cannot land without moving
            // the Bluetooth loopback and the fold takes its DEFERRED road:
            // map written, nothing deployed. Since 2026-08-12 the fold can
            // also land its own correction where the geometry allows, and
            // that is the other test — this one is about the case where the
            // rebuild really is the moment the room changes.
            var m0 = {}; m0[wired] = 200; m0[btMac] = 125;
            var r = rig([dev(wired), dev(btSink)],
                        { syncAutoCare: true, syncOffsetMap: JSON.stringify(m0) });
            activate(r);
            var p1 = "DRIFT_EAR " + wired + " 1434\nDRIFT_EAR " + btSink + " 1446\nDRIFT_EST 12\n";
            var p2 = "DRIFT_EAR " + wired + " 1435\nDRIFT_EAR " + btSink + " 1461\nDRIFT_EST 26\n";
            r.e.handleExec(": PW_DRIFT;", p1, "");
            r.e.handleExec(": PW_DRIFT;", p1, "");
            r.e.handleExec(": PW_DRIFT;", p1, "");
            compare(JSON.parse(r.cfg.syncOffsetMap)[btMac], 137);    // 125 + 12
            // A promise was written; the room has not moved. Nothing spent.
            verify(!r.e._driftSkipNext);
            compare(r.e._driftHistory.length, 0);
            // The rebuild that deploys 137 is the moment the room changes.
            r.e._combineRebuildLoopbacks();
            verify(r.e._driftSkipNext);
            compare(r.e._driftHistory.length, 0);
            r.e.handleExec(": PW_RELOOP " + r.e._combineLoadSeq + " " + r.e._reloopJob + "; x",
                           "LB 301 " + wired + "\nLB 302 " + btSink + "\n", "");
            // The very next probe is spent, however loud it reads.
            r.e.handleExec(": PW_DRIFT;", p2, "");
            verify(!r.e._driftSkipNext);
            compare(r.e._driftHistory.length, 0);
            compare(JSON.parse(r.cfg.syncOffsetMap)[btMac], 137);
        }

        function test_an_undeployed_fold_is_not_compounded_by_the_next() {
            // The step is measured against what the loopbacks CARRY, so
            // folding it onto the map walked the map away while nothing
            // deployed: watched live 2026-08-02, 124 -> 170 -> 213 across
            // two folds of the same ~46 ms room, radio playing the whole
            // time so no rebuild ever landed them — and the eventual one
            // would have dropped the whole surplus on the room at once.
            // On the deployed base the fold is idempotent.
            var m0 = {}; m0[btMac] = 125;
            var r = rig([dev(wired), dev(btSink)],
                        { syncAutoCare: true, syncOffsetMap: JSON.stringify(m0) });
            activate(r);
            var p1 = "DRIFT_EAR " + wired + " 1434\nDRIFT_EAR " + btSink + " 1446\nDRIFT_EST 12\n";
            for (var i = 0; i < 3; i++) r.e.handleExec(": PW_DRIFT;", p1, "");
            compare(JSON.parse(r.cfg.syncOffsetMap)[btMac], 137);
            // No rebuild lands it; the room keeps reading the same 12 ms.
            for (var j = 0; j < 3; j++) r.e.handleExec(": PW_DRIFT;", p1, "");
            // 125 + 12 however many times it is computed — never 137 + 12.
            compare(JSON.parse(r.cfg.syncOffsetMap)[btMac], 137);
        }

        function test_a_wired_only_rebuild_that_changes_nothing_spends_nothing() {
            // Same lags out, same room after — with no Bluetooth loopback to
            // re-roll, a reload with an unchanged schedule is not a
            // correction landing, and the half-finished history is still
            // about the room it describes.
            var r = rig([dev(wired), dev(wired2)], { syncAutoCare: true });
            r.e._combineAvailable = true;
            r.e.combineOutputsEnable();
            verify(r.e.handleExec(": PW_COMBINE " + r.e._combineLoadSeq + ";",
                                  "PREVDEF usb_dac\nNULL 77\nLB 101 " + wired
                                  + "\nLB 102 " + wired2 + "\n", ""));
            verify(!r.e._driftSkipNext);
            r.e._driftHistory = [{}]; r.e._driftHistoryAt = [Date.now()]; r.e._driftEstHistory = [12];
            r.e._combineRebuildLoopbacks();
            verify(!r.e._driftSkipNext);
            compare(r.e._driftHistory.length, 1);
        }
        function test_a_rebuild_with_a_bluetooth_member_spends_the_next_probe_even_when_nothing_changed() {
            // The number on the loopback did not move; the transport under
            // it did. Every reload of a Bluetooth loopback re-rolls its
            // buffering — measured on the work machine 2026-08-13, a
            // park→wake with the same lags read 47 ms at the first probe
            // and 8 at the next, and the 47 went into the history as drift.
            // "Same lags, same room" is only true without Bluetooth; here
            // the half-finished history describes a room that is gone.
            var m0 = {}; m0[btMac] = 125;
            var r = rig([dev(wired), dev(btSink)],
                        { syncAutoCare: true, syncOffsetMap: JSON.stringify(m0) });
            activate(r);
            var p1 = "DRIFT_EAR " + wired + " 1434\nDRIFT_EAR " + btSink + " 1446\nDRIFT_EST 12\n";
            r.e.handleExec(": PW_DRIFT;", p1, "");
            compare(r.e._driftHistory.length, 1);
            r.e._combineRebuildLoopbacks();
            verify(r.e._driftSkipNext);
            compare(r.e._driftHistory.length, 0);
            r.e.handleExec(": PW_RELOOP " + r.e._combineLoadSeq + " " + r.e._reloopJob + "; x",
                           "LB 301 " + wired + "\nLB 302 " + btSink + "\n", "");
            // The very next probe is spent, however sensible it reads.
            r.e.handleExec(": PW_DRIFT;", p1, "");
            verify(!r.e._driftSkipNext);
            compare(r.e._driftHistory.length, 0);
        }
        function test_the_build_itself_arms_the_spend_for_a_bluetooth_group() {
            // The first probe after enabling reads the fresh transport, not
            // the room — the same reason the settle road waits 150 s.
            var r = rig([dev(wired), dev(btSink)], { syncAutoCare: true });
            r.e._combineAvailable = true;
            r.e.combineOutputsEnable();
            verify(r.e._driftSkipNext);
        }

        function test_a_fold_under_a_transport_shift_writes_the_map_frame() {
            // A reconnect that moves the link arms a session shift, and the
            // deployed lag then carries map + shift. The map must stay clean
            // of the shift — every read adds it back — so a fold that writes
            // the deployed value raw doubles it at the next rebuild: map
            // 125, shift 150, a 12 ms residual has to land the map at 137,
            // never 287.
            var m0 = {}; m0[btMac] = 125;
            var r = rig([dev(wired), dev(btSink)],
                        { syncAutoCare: true, syncOffsetMap: JSON.stringify(m0) });
            activate(r);
            var sh = {}; sh[btMac] = 150;
            r.e._refLatShiftByMac = sh;
            // The recompensation rebuild deploys map + shift.
            r.e._combineRebuildLoopbacks();
            r.e.handleExec(": PW_RELOOP " + r.e._combineLoadSeq + " " + r.e._reloopJob + "; x",
                           "LB 301 " + wired + "\nLB 302 " + btSink + "\n", "");
            var p1 = "DRIFT_EAR " + wired + " 1434\nDRIFT_EAR " + btSink + " 1446\nDRIFT_EST 12\n";
            r.e.handleExec(": PW_DRIFT;", p1, "");    // spent: the rebuild armed the skip
            for (var i = 0; i < 3; i++) r.e.handleExec(": PW_DRIFT;", p1, "");
            compare(JSON.parse(r.cfg.syncOffsetMap)[btMac], 137);   // 275 - 150 + 12
        }

        function test_the_advertised_number_stays_in_the_map_frame_too() {
            // The advice is typed into the MAP, and the map re-adds the
            // session shift on every read. With the room deployed at
            // map 125 + shift 150, a 43 ms residual is 318 at the ear —
            // and 318 typed in would come back as 468.
            var m0 = {}; m0[btMac] = 125;
            var r = rig([dev(wired), dev(btSink)],
                        { syncAutoCare: true, syncOffsetMap: JSON.stringify(m0) });
            activate(r);
            var sh = {}; sh[btMac] = 150;
            r.e._refLatShiftByMac = sh;
            r.e._combineRebuildLoopbacks();
            r.e.handleExec(": PW_RELOOP " + r.e._combineLoadSeq + " " + r.e._reloopJob + "; x",
                           "LB 301 " + wired + "\nLB 302 " + btSink + "\n", "");
            var p = "DRIFT_EAR " + wired + " 1400\nDRIFT_EAR " + btSink + " 1443\nDRIFT_EST 43\n";
            r.e.handleExec(": PW_DRIFT;", p, "");     // spent by the rebuild's skip
            r.e.handleExec(": PW_DRIFT;", p, "");
            verify(r.e.driftLastText.indexOf("168") >= 0, r.e.driftLastText);
            verify(r.e.driftLastText.indexOf("318") === -1, r.e.driftLastText);
        }

        function test_folds_stay_idempotent_when_the_map_floor_is_not_zero() {
            // The anchor slides the whole map frame, and between a fold and
            // its rebuild the deployed lags keep the old one. Anchoring at
            // fold time let a second fold write an old-frame number next to
            // re-anchored entries: with the wired member at 25 the map
            // walked 21 -> 46 while the room never moved. The fold now
            // leaves the frame alone; a floor above zero deploys the same
            // sound, because only differences reach a speaker.
            var m0 = {}; m0[wired] = 25; m0[btMac] = 0;
            var r = rig([dev(wired), dev(btSink)],
                        { syncAutoCare: true, syncOffsetMap: JSON.stringify(m0) });
            activate(r);
            var p1 = "DRIFT_EAR " + wired + " 1400\nDRIFT_EAR " + btSink + " 1446\nDRIFT_EST 46\n";
            for (var i = 0; i < 3; i++) r.e.handleExec(": PW_DRIFT;", p1, "");
            var m1 = JSON.parse(r.cfg.syncOffsetMap);
            compare(m1[btMac], 46);                    // deployed 0 + 46
            compare(m1[wired], 25);                    // frame untouched at fold
            // Nothing deployed it; the same readings fold to the same map.
            for (var j = 0; j < 3; j++) r.e.handleExec(": PW_DRIFT;", p1, "");
            var m2 = JSON.parse(r.cfg.syncOffsetMap);
            compare(m2[btMac], 46);
            compare(m2[wired], 25);
            // The slider mirrors the anchored-frame DIFFERENCE, the same
            // number setSyncOffset would write back — mirroring the lifted
            // absolute (46) made a one-tick nudge leap by the whole floor.
            compare(r.cfg.syncOffsetMs, 21);
            // The rebuild deploys it as-is — and the sound is the anchored
            // sound: the Bluetooth member held back 21 ms past the wired.
            r.e._combineRebuildLoopbacks();
            var m3 = JSON.parse(r.cfg.syncOffsetMap);
            compare(m3[wired], 25);
            compare(m3[btMac], 46);
            var s = r.e._combineRealSinks();
            compare(r.e._appliedDelayMs(wired, s) - r.e._appliedDelayMs(btSink, s), 21);
        }

        function test_the_fold_subtracts_the_shift_as_built_not_as_recorded() {
            // A re-roll can be recorded while a reloop is mid-flight: the
            // ledger says 400, the loopbacks still carry 0. Subtracting the
            // ledger's number would push the whole undeployed move into the
            // map; the fold subtracts what the room was BUILT with.
            var m0 = {}; m0[btMac] = 125;
            var r = rig([dev(wired), dev(btSink)],
                        { syncAutoCare: true, syncOffsetMap: JSON.stringify(m0) });
            activate(r);
            var sh = {}; sh[btMac] = 400;
            r.e._refLatShiftByMac = sh;                // recorded, NOT deployed
            var p1 = "DRIFT_EAR " + wired + " 1434\nDRIFT_EAR " + btSink + " 1446\nDRIFT_EST 12\n";
            for (var i = 0; i < 3; i++) r.e.handleExec(": PW_DRIFT;", p1, "");
            compare(JSON.parse(r.cfg.syncOffsetMap)[btMac], 137);   // 125 + 12
        }

        function test_a_members_built_shift_survives_a_rebuild_without_it() {
            // _builtLags keeps an absent member's entry, so the shift that
            // entry was baked with has to stay next to it. Wiping one side
            // of the pair hands the fold a deployed number whose shift it
            // cannot see — and the whole shift walks into the map on the
            // first fold after a leave-and-rejoin.
            var m0 = {}; m0[btMac] = 125;
            var r = rig([dev(wired), dev(btSink)],
                        { syncAutoCare: true, syncOffsetMap: JSON.stringify(m0) });
            activate(r);
            var sh = {}; sh[btMac] = 150;
            r.e._refLatShiftByMac = sh;
            r.e._combineRebuildLoopbacks();
            r.e.handleExec(": PW_RELOOP " + r.e._combineLoadSeq + " " + r.e._reloopJob + "; x",
                           "LB 301 " + wired + "\nLB 302 " + btSink + "\n", "");
            compare(r.e._builtShiftByMac[btMac], 150);
            // The speaker drops off the list for one rebuild.
            r.mock.mediaDevs = { audioOutputs: [dev(wired)] };
            r.e._combineRebuildLoopbacks();
            r.e.handleExec(": PW_RELOOP " + r.e._combineLoadSeq + " " + r.e._reloopJob + "; x",
                           "LB 303 " + wired + "\n", "");
            compare(r.e._builtShiftByMac[btMac], 150);
            // Back in range. The fold reads the retained deployed lag and
            // must subtract the shift it was built with, not zero.
            r.mock.mediaDevs = { audioOutputs: [dev(wired), dev(btSink)] };
            var p1 = "DRIFT_EAR " + wired + " 1434\nDRIFT_EAR " + btSink + " 1446\nDRIFT_EST 12\n";
            r.e.handleExec(": PW_DRIFT;", p1, "");   // spent: the shift rebuild armed the skip
            for (var i = 0; i < 3; i++) r.e.handleExec(": PW_DRIFT;", p1, "");
            compare(JSON.parse(r.cfg.syncOffsetMap)[btMac], 137);   // 275 - 150 + 12
        }

        function test_a_recompensation_waits_out_a_busy_reloop_instead_of_dying() {
            // The shift used to be recorded and the rebuild silently
            // skipped when a reloop was in flight — nothing ever
            // rescheduled it, and the room played the whole move out loud
            // until an unrelated rebuild happened by.
            var m0 = {}; m0[btMac] = 125;
            var ref = {}; ref[btMac] = 250;
            var r = rig([dev(wired), dev(btSink)],
                        { syncOffsetMap: JSON.stringify(m0),
                          syncRefLatMap: JSON.stringify(ref) });
            activate(r);
            r.e._combineReloopBusy = true;
            r.e.handleExec(": PW_REFLAT S " + btMac + ";", "REFLAT 400000", "");
            compare(r.e._refLatShiftByMac[btMac], 150);
            // The debounce fires into the busy rebuild, which parks it.
            wait(400);
            compare(r.e._combineReloopPending, true);
        }

        function test_a_new_verify_run_forgets_the_last_runs_sat_out_set() {
            // The sat-out set belongs to its own ack. Carried into a fresh
            // launch, a guard timeout would skip the blanket unmute for a
            // member THIS run muted itself — the half-silenced machine the
            // blanket exists to prevent.
            var r = rig([dev(wired), dev(btSink)], {});
            activate(r);
            var so = {}; so[btSink] = true;
            r.e._verifySatOut = so;
            r.e._verifyPending = true;
            r.e._verifyLaunch();
            compare(JSON.stringify(r.e._verifySatOut), "{}");
        }

        function test_the_vote_compares_only_members_both_passes_measured() {
            // A member one pass sat out has ONE reading; the missing pass
            // did not measure zero. Fabricating the zero vetoed corrections
            // the twice-measured members had agreed on.
            var bt2 = "bluez_output.11_22_33_44_55_66.1";
            var mac2 = "11:22:33:44:55:66";
            var m0 = {}; m0[btMac] = 100; m0[mac2] = 100;
            var r = rig([dev(wired), dev(btSink), dev(bt2)],
                        { syncOffsetMap: JSON.stringify(m0) });
            activate(r);
            r.e._verifyPending = true;
            r.e._verifyCorrected = false;
            r.e.handleExec(": PW_VERIFY " + r.e._calibRunSeq + ";",
                           "VERIFY_LAG " + wired + " 0\nVERIFY_LAG " + bt2 + " 40\n"
                           + "VERIFY_OK 40\n", "");
            verify(r.e._verifyProposal !== null);
            // Pass 2 sees a third member pass 1 never measured.
            r.e.handleExec(": PW_VERIFY " + r.e._calibRunSeq + ";",
                           "VERIFY_LAG " + wired + " 0\nVERIFY_LAG " + bt2 + " 38\n"
                           + "VERIFY_LAG " + btSink + " 250\nVERIFY_OK 250\n", "");
            var map = JSON.parse(r.cfg.syncOffsetMap);
            compare(map[mac2], 139);      // 100 + mean(40, 38)
            compare(map[btMac], 100);     // one reading moves nothing
            for (var i = 0; i < r.mock.notes.length; i++)
                verify(r.mock.notes[i].text.indexOf("disagreed") === -1,
                       r.mock.notes[i].text);
        }

        function test_a_rebuild_over_a_shrunken_group_leaves_the_map_alone() {
            // A rebuild sees only who is connected RIGHT NOW. Anchoring that
            // subset would rewrite the survivors against a floor the absent
            // member never agreed to — a speaker walking out of Bluetooth
            // range for one rebuild came back to a calibration zeroed under
            // it. The rebuild deploys the map; it never edits it.
            var m0 = {}; m0[btMac] = 210;
            var r = rig([dev(wired), dev(btSink)],
                        { syncOffsetMap: JSON.stringify(m0) });
            activate(r);
            r.mock.mediaDevs = { audioOutputs: [dev(btSink)] };
            r.e._combineRebuildLoopbacks();
            compare(JSON.parse(r.cfg.syncOffsetMap)[btMac], 210);
        }

        function test_an_answer_from_before_the_rebuild_cannot_spend_the_skip() {
            // A probe is out when a correction lands. Its answer describes
            // the room the rebuild just replaced — spending the skip on it
            // hands the NEXT reading, the one that measures the re-roll,
            // into a fresh history as a wrong-signed flyer with a veto.
            var m0 = {}; m0[btMac] = 125;
            var r = rig([dev(wired), dev(btSink)],
                        { syncAutoCare: true, syncOffsetMap: JSON.stringify(m0) });
            activate(r);
            r.e._driftProbe();                         // out, guard running
            var m1 = {}; m1[btMac] = 150;
            r.cfg.syncOffsetMap = JSON.stringify(m1);
            r.e._combineRebuildLoopbacks();
            r.e.handleExec(": PW_RELOOP " + r.e._combineLoadSeq + " " + r.e._reloopJob + "; x",
                           "LB 301 " + wired + "\nLB 302 " + btSink + "\n", "");
            verify(r.e._driftSkipNext);
            var p = "DRIFT_EAR " + wired + " 1434\nDRIFT_EAR " + btSink + " 1451\nDRIFT_EST 17\n";
            // The old probe's answer: dropped whole, the skip stays armed.
            r.e.handleExec(": PW_DRIFT;", p, "");
            verify(r.e._driftSkipNext);
            compare(r.e._driftHistory.length, 0);
            // The first post-rebuild reading is the re-roll; the skip eats it.
            r.e.handleExec(": PW_DRIFT;", p, "");
            verify(!r.e._driftSkipNext);
            compare(r.e._driftHistory.length, 0);
            // And the room's own readings count from here.
            r.e.handleExec(": PW_DRIFT;", p, "");
            compare(r.e._driftHistory.length, 1);
        }

        function test_a_stale_mark_dies_with_its_probe_not_with_the_next() {
            // The marked probe's answer may simply never come back (guard
            // timeout). The mark must not sit there and eat the NEXT
            // probe's answer — that would lose two readings per rebuild.
            var m0 = {}; m0[btMac] = 125;
            var r = rig([dev(wired), dev(btSink)],
                        { syncAutoCare: true, syncOffsetMap: JSON.stringify(m0) });
            activate(r);
            r.e._driftProbe();                         // this one gets lost
            var m1 = {}; m1[btMac] = 150;
            r.cfg.syncOffsetMap = JSON.stringify(m1);
            r.e._combineRebuildLoopbacks();
            r.e.handleExec(": PW_RELOOP " + r.e._combineLoadSeq + " " + r.e._reloopJob + "; x",
                           "LB 301 " + wired + "\nLB 302 " + btSink + "\n", "");
            verify(r.e._driftProbeStale);
            // No answer ever arrives: the lost probe's leash runs out
            // FIRST — one probe in the air at a time means the next launch
            // waits for the guard, exactly as the wall clock has it (the
            // leash is ≤93 s, the next tick six minutes away). Then the
            // next probe launches fresh.
            r.e._driftGuardExpired();
            r.e._driftProbe();
            verify(!r.e._driftProbeStale);
            var p = "DRIFT_EAR " + wired + " 1434\nDRIFT_EAR " + btSink + " 1451\nDRIFT_EST 17\n";
            // Its answer is the first post-rebuild reading: the SKIP takes
            // it — it is not dropped as stale on the dead probe's account.
            r.e.handleExec(": PW_DRIFT;", p, "");
            verify(!r.e._driftSkipNext);
            r.e.handleExec(": PW_DRIFT;", p, "");
            compare(r.e._driftHistory.length, 1);
        }

        // ── verify: members the listener muted ────────────────────────────

        function test_a_sat_out_member_is_named_once_and_left_muted() {
            var r = rig([dev(wired), dev(btSink)], {});
            activate(r);
            var unmutesBefore = r.mock.execLog.filter(function(c) {
                return c.indexOf("PW_UNMUTE") !== -1; }).length;
            var vOut = "VERIFY_MUTED " + btSink + "\n"
                     + "VERIFY_LAG " + wired + " 0\nVERIFY_OK 10\n";
            r.e._verifyPending = true;
            r.e._verifyArmTimers();
            r.e.handleExec(": PW_VERIFY " + r.e._calibRunSeq + ";", vOut, "");
            var mutedNotes = r.mock.notes.filter(function(n) {
                return n.text.indexOf("muted") !== -1; });
            compare(mutedNotes.length, 1);
            // The second pass says the same thing; the listener hears it once.
            r.e._verifyPending = true;
            r.e._verifyArmTimers();
            r.e.handleExec(": PW_VERIFY " + r.e._calibRunSeq + ";", vOut, "");
            mutedNotes = r.mock.notes.filter(function(n) {
                return n.text.indexOf("muted") !== -1; });
            compare(mutedNotes.length, 1);
            // The cleanup's blanket unmute steps around the listener's mute.
            var unmutes = r.mock.execLog.filter(function(c) {
                return c.indexOf("PW_UNMUTE") !== -1; }).slice(unmutesBefore);
            verify(unmutes.length > 0);
            for (var i = 0; i < unmutes.length; i++) {
                verify(unmutes[i].indexOf(wired) !== -1, unmutes[i]);
                verify(unmutes[i].indexOf(btSink) === -1, unmutes[i]);
            }
        }

        function test_a_room_muted_whole_fails_with_one_honest_word() {
            var r = rig([dev(wired), dev(btSink)], {});
            activate(r);
            var notesBefore = r.mock.notes.length;
            var vOut = "VERIFY_MUTED " + wired + "\nVERIFY_MUTED " + btSink + "\n"
                     + "VERIFY_FAIL members muted\n";
            r.e._verifyPending = true;
            r.e.handleExec(": PW_VERIFY " + r.e._calibRunSeq + ";", vOut, "");
            // One toast, the verdict's own — not one per member, and not the
            // inaudible-tone misdiagnosis further down the handler.
            compare(r.mock.notes.length, notesBefore + 1);
            var note = r.mock.notes[r.mock.notes.length - 1];
            verify(note.text.indexOf("too many are muted") !== -1, note.text);
            // And neither leg is forced back on mid-phone-call.
            var unmutes = r.mock.execLog.filter(function(c) {
                return c.indexOf("PW_UNMUTE") !== -1; });
            for (var i = 0; i < unmutes.length; i++) {
                verify(unmutes[i].indexOf(wired) === -1, unmutes[i]);
                verify(unmutes[i].indexOf(btSink) === -1, unmutes[i]);
            }
        }

        function test_a_correction_below_zero_lifts_the_room_instead_of_vanishing() {
            // _lagForSink clamps a MAC entry at zero on every read, so map
            // {wired:25, bt:-46} deploys exactly like {wired:25, bt:0}: the
            // correction never reached the room, the fold rewrote the same
            // -46 forever, and the journal claimed the room was cared for.
            // A fold that dips under zero lifts the whole group instead —
            // the wired member waits more, which is the same sound, and it
            // deploys.
            var m0 = {}; m0[wired] = 25; m0[btMac] = 0;
            var r = rig([dev(wired), dev(btSink)],
                        { syncAutoCare: true, syncOffsetMap: JSON.stringify(m0) });
            activate(r);
            // The Bluetooth member lands 46 ms EARLY against the wired one.
            var p = "DRIFT_EAR " + wired + " 1446\nDRIFT_EAR " + btSink + " 1400\nDRIFT_EST 46\n";
            for (var i = 0; i < 3; i++) r.e.handleExec(": PW_DRIFT;", p, "");
            var m1 = JSON.parse(r.cfg.syncOffsetMap);
            compare(m1[btMac], 0);
            compare(m1[wired], 71);      // 25 + the 46 the lift carried over
            // Idempotent while nothing deploys: the same room measured again
            // writes the same numbers, never a second lift.
            for (var j = 0; j < 3; j++) r.e.handleExec(": PW_DRIFT;", p, "");
            var m2 = JSON.parse(r.cfg.syncOffsetMap);
            compare(m2[btMac], 0);
            compare(m2[wired], 71);
            // And the rebuild sees a changed schedule — the correction LANDS.
            r.e._combineRebuildLoopbacks();
            verify(r.e._driftSkipNext);
        }

        function test_the_mirror_speaks_the_map_frame_not_the_shifted_one() {
            // The mirrored number is what the slider writes back into the
            // map, and every read of the map adds the live transport shift
            // again. A mirror built on _lagForSink advertised map+shift —
            // 137 under a 150 ms shift mirrored 287 — and one slider tick
            // would have deployed the shift twice.
            var m0 = {}; m0[btMac] = 137;
            var r = rig([dev(wired), dev(btSink)],
                        { syncAutoCare: true, syncOffsetMap: JSON.stringify(m0) });
            activate(r);
            var sh = {}; sh[btMac] = 150;
            r.e._refLatShiftByMac = sh;
            r.e._mirrorTunedToSlider();
            compare(r.cfg.syncOffsetMs, 137);
        }

        function test_the_advertised_number_lands_in_the_frame_the_slider_writes() {
            // setSyncOffset anchors the map before writing, so the number
            // the listener is invited to type lands in the post-anchor
            // frame. With map {wired:300, bt:387} the mirror says 87;
            // advertising the raw 387 had one popup speak two frames at
            // once, and typing the advertised number moved the room by
            // exactly the floor.
            var m0 = {}; m0[wired] = 300; m0[btMac] = 387;
            var r = rig([dev(wired), dev(btSink)],
                        { syncAutoCare: true, syncOffsetMap: JSON.stringify(m0) });
            activate(r);
            // In step: both land together, so the advertised number is the
            // current tune itself.
            var p = "DRIFT_EAR " + wired + " 1446\nDRIFT_EAR " + btSink + " 1446\nDRIFT_EST 0\n";
            r.e.handleExec(": PW_DRIFT;", p, "");
            verify(r.e.driftLastText.indexOf("measured 87 ms") >= 0,
                   r.e.driftLastText);
        }

        function test_the_advertised_number_stands_on_the_deployed_lag() {
            // Seen live 2026-08-02: with a fold pending, the popup said
            // "measured 265" for a room whose right answer was 167 — a
            // listener typing that into the fine-tune would have done the
            // walking by hand.
            var m0 = {}; m0[btMac] = 125;
            var r = rig([dev(wired), dev(btSink)],
                        { syncAutoCare: true, syncOffsetMap: JSON.stringify(m0) });
            activate(r);
            // A fold is pending: the map moved, the loopbacks did not.
            var m1 = {}; m1[btMac] = 170;
            r.cfg.syncOffsetMap = JSON.stringify(m1);
            var p = "DRIFT_EAR " + wired + " 1400\nDRIFT_EAR " + btSink + " 1443\nDRIFT_EST 43\n";
            r.e.handleExec(": PW_DRIFT;", p, "");
            verify(r.e.driftLastText.indexOf("168") >= 0, r.e.driftLastText);  // 125 + 43
        }

        function test_a_single_flyer_cannot_cry_drift() {
            // Scatter is sd 21 ms: one reading over the line is a coin
            // toss, and the toast holds itself to the history's middle,
            // the same bar the fold does.
            var r = rig([dev(wired), dev(btSink)], { syncAutoCare: true });
            activate(r);
            r.e.handleExec(": PW_DRIFT;", "DRIFT_EST 3\n", "");
            r.e.handleExec(": PW_DRIFT;", "DRIFT_EST 4\n", "");
            r.e.handleExec(": PW_DRIFT;", "DRIFT_EST 30\n", "");
            compare(r.mock.notes.length, 0);    // median 4 — a tuned room
        }

        function test_the_age_window_follows_the_battery_cadence() {
            // Probes twelve minutes apart can never hold three readings
            // inside a fixed twenty-minute window — on battery the fold
            // and the notification were both structurally starved. The
            // window follows the cadence it has to feed.
            var r = rig([dev(wired), dev(btSink)], { syncAutoCare: true });
            activate(r);
            compare(r.e._driftPendingMaxAgeMs, 20 * 60 * 1000);
            r.mock.thrifty = true;
            compare(r.e._driftPendingMaxAgeMs, 30 * 60 * 1000);
        }

        function test_a_quiet_fold_needs_the_checks_to_agree_on_the_direction() {
            // Readings can report the same SPREAD for opposite reasons.
            // Agreeing on how far apart is not agreeing on which way, and a
            // room that cannot say which way is not out — it is unsettled.
            // All but one reading must point the same way.
            var m0 = {}; m0[btMac] = 178;
            var r = rig([dev(wired), dev(btSink)],
                        { syncAutoCare: true, syncOffsetMap: JSON.stringify(m0) });
            activate(r);
            var late = "DRIFT_EAR " + wired + " 1420\nDRIFT_EAR " + btSink + " 1460\nDRIFT_EST 40\n";
            var early = "DRIFT_EAR " + wired + " 1460\nDRIFT_EAR " + btSink + " 1420\nDRIFT_EST 40\n";
            r.e.handleExec(": PW_DRIFT;", late, "");
            r.e.handleExec(": PW_DRIFT;", early, "");
            r.e.handleExec(": PW_DRIFT;", late, "");
            r.e.handleExec(": PW_DRIFT;", early, "");
            compare(JSON.parse(r.cfg.syncOffsetMap)[btMac], 178);   // untouched
        }

        function test_a_quiet_fold_lands_its_correction_without_a_rebuild() {
            // The map used to be written and left there — "applies at the
            // next rebuild" — which is fine for a room somebody keeps
            // starting and stopping and useless for one that plays all
            // evening. Measured 2026-08-12: the link drifted 1 -> 24 ms
            // across forty minutes, the fold tracked it exactly right
            // (134 -> 149 -> 157), and not one millisecond reached the
            // speakers because no rebuild was due. The crossfade that made
            // the settle's landing inaudible carries this one too.
            var m0 = {}; m0[btMac] = 145;
            var r = rig([dev(wired), dev(btSink)],
                        { syncAutoCare: true, syncOffsetMap: JSON.stringify(m0) });
            activate(r);
            var from = r.mock.execLog.length;
            var late = function (d) {
                return "DRIFT_EAR " + wired + " 1400\nDRIFT_EAR " + btSink + " "
                     + (1400 + d) + "\nDRIFT_EST " + d + "\n";
            };
            r.e.handleExec(": PW_DRIFT;", late(40), "");
            r.e.handleExec(": PW_DRIFT;", late(38), "");
            r.e.handleExec(": PW_DRIFT;", late(42), "");
            compare(JSON.parse(r.cfg.syncOffsetMap)[btMac], 185);   // 145 + median 40
            var swap = "";
            for (var i = from; i < r.mock.execLog.length; i++)
                if (r.mock.execLog[i].indexOf(": PW_LBSWAP") === 0) swap = r.mock.execLog[i];
            verify(swap !== "");                                     // it LANDED
            verify(swap.indexOf("sink='" + wired + "'") !== -1);     // wired carries it
            verify(swap.indexOf("sink='" + btSink + "'") === -1);    // Bluetooth untouched
            verify(swap.indexOf("suspend-sink") === -1);             // and no birth flush
            verify(r.e._combineReloopBusy);
        }

        function test_a_fold_that_would_move_the_bluetooth_loopback_still_waits() {
            // Same refusal the settle makes, for the same reason: with a
            // wired member slower than the corrected Bluetooth one, landing
            // the correction would re-delay the BT loopback — the measured
            // clatter AND a fresh re-roll. The map is written and the
            // landing waits for a rebuild, exactly as before.
            // 130, not 145: the fold clamps its step to 60, so from 145 the
            // Bluetooth member would land at 85 and still be the slowest —
            // the correction would live in the wired loopback and land
            // quietly, which is the OTHER test. From 130 it lands at 70,
            // below the wired member's 80, and now the geometry needs the
            // Bluetooth loopback moved. That is the case that must refuse.
            var m0 = {}; m0[wired] = 80; m0[btMac] = 130;
            var r = rig([dev(wired), dev(btSink)],
                        { syncAutoCare: true, syncOffsetMap: JSON.stringify(m0) });
            activate(r);
            var from = r.mock.execLog.length;
            var early = function (d) {
                return "DRIFT_EAR " + wired + " " + (1400 + d) + "\nDRIFT_EAR "
                     + btSink + " 1400\nDRIFT_EST " + d + "\n";
            };
            r.e.handleExec(": PW_DRIFT;", early(100), "");
            r.e.handleExec(": PW_DRIFT;", early(98), "");
            r.e.handleExec(": PW_DRIFT;", early(102), "");
            // 130 - 60: the fold's own step clamp, not the median. The
            // settle may leap 600 because it measured a fresh rebuild; the
            // periodic road runs every few minutes and a correction that
            // cannot leap cannot run away either.
            compare(JSON.parse(r.cfg.syncOffsetMap)[btMac], 70);
            for (var i = from; i < r.mock.execLog.length; i++)
                verify(r.mock.execLog[i].indexOf(": PW_LBSWAP") !== 0);
            verify(r.e.driftLastText.indexOf("next time the music pauses") !== -1);
            verify(!r.e._combineReloopBusy);                         // no full rebuild either
        }

        function test_a_wired_residual_is_never_folded() {
            // Measured live, twice in one evening: the verify read the
            // wired member 508 then 493 ms late minutes after the direct
            // calibration had timed the same room tight — a systematic
            // artifact that the two-pass vote happily confirms. Wired
            // chains do not re-roll; their residuals are evidence against
            // the reading, not numbers to persist.
            var mw = {}; mw[btMac] = 209;
            var r = rig([dev(wired), dev(btSink)],
                        { syncOffsetMap: JSON.stringify(mw) });
            activate(r);
            r.e._calibVolumeBefore = 0.5;
            r.mock.playerOutput.volume = 0;
            r.e._verifyPending = true;
            var wOut = "VERIFY_LAG " + wired + " 508\nVERIFY_LAG " + btSink + " 0\nVERIFY_OK 508\n";
            r.e.handleExec(": PW_VERIFY " + r.e._calibRunSeq + ";", wOut, "");
            verify(r.e._verifyPending);                 // pass 1 proposed
            r.e.handleExec(": PW_VERIFY " + r.e._calibRunSeq + ";",
                           "VERIFY_LAG " + wired + " 493\nVERIFY_LAG " + btSink + " 0\nVERIFY_OK 493\n", "");
            var mwAfter = JSON.parse(r.cfg.syncOffsetMap);
            compare(mwAfter[btMac], 209);               // calibration stands
            compare(mwAfter[wired], undefined);         // no wired entry born
            verify(r.e._verifyCorrected);
            verify(!r.e._verifyPending);                // honest stop, no pass 3
            compare(r.mock.playerOutput.volume, 0.5);   // music handed back
            var wnote = r.mock.notes[r.mock.notes.length - 1];
            verify(wnote.text.indexOf("wired") !== -1);
        }

        function test_verify_passes_that_disagree_change_nothing() {
            // The 2026-07-29 inversion: one pass read a member 419 ms late
            // (two jittered captures agreeing on garbage) where the room
            // was ~30 ms out. Under the vote a reading like that has to
            // repeat itself, and one that cannot leaves the map alone.
            var m0 = {}; m0[btMac] = 150;
            var r = rig([dev(wired), dev(btSink)],
                        { syncOffsetMap: JSON.stringify(m0) });
            activate(r);
            r.e._calibVolumeBefore = 0.5;
            r.mock.playerOutput.volume = 0;
            r.e._verifyPending = true;
            r.e.handleExec(": PW_VERIFY " + r.e._calibRunSeq + ";",
                           "VERIFY_LAG " + wired + " 419\nVERIFY_LAG " + btSink + " 0\nVERIFY_OK 419\n", "");
            compare(JSON.parse(r.cfg.syncOffsetMap)[btMac], 150);
            verify(r.e._verifyPending);
            r.e.handleExec(": PW_VERIFY " + r.e._calibRunSeq + ";",
                           "VERIFY_LAG " + wired + " 0\nVERIFY_LAG " + btSink + " 31\nVERIFY_OK 31\n", "");
            var mAfter = JSON.parse(r.cfg.syncOffsetMap);
            compare(mAfter[btMac], 150);                // nothing folded
            compare(mAfter[wired], undefined);          // no fabricated entry
            verify(r.e._verifyCorrected);               // and no third try
            verify(!r.e._verifyPending);
            compare(r.mock.playerOutput.volume, 0.5);   // music handed back
            var dnote = r.mock.notes[r.mock.notes.length - 1];
            compare(dnote.icon, "dialog-warning");
            verify(dnote.text.indexOf("disagreed") !== -1);
        }

        function test_a_speaker_that_drops_out_is_walked_back_in() {
            // The morning this was written, a JBL's A2DP transport died
            // mid-check and the group played on without it until a human
            // reconnected by hand. The join watchdog knew the cure — it was
            // only ever armed when a speaker CONNECTS, so a speaker that
            // LEAVES had nobody watching.
            var r = rig([dev(wired), dev(btSink)]);
            activate(r);
            r.e.onOutputsChanged();               // the group is seen intact
            compare(r.e._btJoinWatchMac, "");
            r.mock.mediaDevs = { audioOutputs: [dev(wired)] };   // transport dies
            r.e.onOutputsChanged();
            compare(r.e._btJoinWatchMac, btMac);
        }

        function test_a_speaker_the_listener_sat_out_is_left_alone() {
            var r = rig([dev(wired), dev(btSink)]);
            activate(r);
            r.e.onOutputsChanged();
            r.e.setSyncDeviceIncluded(btMac, false);
            r.mock.mediaDevs = { audioOutputs: [dev(wired)] };
            r.e.onOutputsChanged();
            compare(r.e._btJoinWatchMac, "");
        }

        function test_no_measurement_road_runs_over_a_recording() {
            // All three roads play into the room and park or mute speakers.
            // Only the periodic check refused during a recording; the two
            // that a person notices most did not, which was the wrong way
            // round. The hand-started one SAYS why — a button that silently
            // does nothing is its own bug.
            var r = rig([dev(wired), dev(btSink)], { syncAutoCare: true });
            activate(r);
            r.mock.recording = true;

            r.mock.execLog = [];
            r.mock.notes = [];
            r.e.calibrateSync(55);
            compare(r.mock.execLog.length, 0);
            verify(!r.e._calibrating);
            compare(r.mock.notes.length, 1);

            // The automatic one is held, not cancelled: the drift that armed
            // it is still real and the next check re-arms.
            r.e._verifyPending = true;
            r.mock.execLog = [];
            r.e._verifyLaunch();
            compare(r.mock.execLog.length, 0);
            verify(!r.e._verifyPending);

            // The periodic check keeps the refusal it always had.
            r.mock.execLog = [];
            r.e._driftProbe();
            compare(r.mock.execLog.length, 0);

            // Recording over: the hand-started road works again.
            r.mock.recording = false;
            r.mock.execLog = [];
            r.e.calibrateSync(55);
            verify(r.mock.execLog.length > 0);
        }

        function test_the_probe_and_the_loopbacks_use_one_delay_formula() {
            // Two places compute this and they must never drift apart — the
            // probe's number is only meaningful if it is the delay the
            // loopback really applies.
            var r = rig([dev(wired), dev(btSink)],
                        { syncAutoCare: true, syncOffsetMs: 145 });
            activate(r);
            var members = r.e._combineRealSinks();
            var applied = [];
            for (var i = 0; i < members.length; i++)
                applied.push(r.e._appliedDelayMs(members[i], members));
            // The slowest member rides the floor and nobody is below it.
            compare(Math.min.apply(null, applied), r.e._loopbackFloorMs);
            // Whatever the lags, the ONE built into every real loopback
            // command is the same number.
            r.mock.execLog = [];
            r.e._combineRebuildLoopbacks();
            var built = r.mock.execLog.join(" ");
            for (var k = 0; k < members.length; k++) {
                if (built.indexOf(members[k]) === -1) continue;
                verify(built.indexOf("latency_msec=" + applied[k]) > 0,
                       "loopback for " + members[k] + " does not carry "
                       + applied[k] + ": " + built);
            }
        }

        function test_the_ultrasonic_switch_reaches_the_probe_without_orphaning_it() {
            // Whoever turns the sweep off because of a pet must have it off
            // on every road. The opt-out rides the environment, and it must
            // sit BEHIND the sentinel: this dispatcher matches on the
            // command's opening ": PW_x;", so anything in front of it
            // silently orphans the handler and the ack never lands.
            var r = rig([dev(wired), dev(btSink)],
                        { syncAutoCare: true, syncUltrasonic: false });
            activate(r);
            r.mock.execLog = [];
            r.e._driftProbe();
            compare(r.mock.execLog.length, 1);
            var cmd = r.mock.execLog[0];
            compare(cmd.indexOf(": PW_DRIFT;"), 0);
            verify(cmd.indexOf("ONAIR_NO_ULTRA=1") > 0);
            // And the handler still recognises its own command.
            verify(r.e.handleExec(": PW_DRIFT;", "DRIFT_QUIET\n", ""));
        }

        function test_the_number_on_screen_is_the_one_actually_in_force() {
            // The fine-tune slider shows the seed the user set; every
            // automatic correction lands in the per-device map instead. A
            // speaker the caretaker had been retuning for a week still read
            // as the original number and nothing on screen said otherwise.
            var r = rig([dev(wired), dev(btSink)],
                        { syncAutoCare: true, syncOffsetMs: 145 });
            activate(r);
            // Map agrees with the slider — one number is enough, so no line.
            r.cfg.syncOffsetMap = JSON.stringify({ "AA:BB:CC:DD:EE:FF": 145 });
            compare(r.e.autoTunedSummary(), "");
            // The caretaker has moved it. Now the screen has to admit that.
            r.cfg.syncOffsetMap = JSON.stringify({ "AA:BB:CC:DD:EE:FF": 168 });
            var s = r.e.autoTunedSummary();
            verify(s.indexOf("168") > 0);
            verify(s.indexOf("desc of " + btSink) === 0);
            // A wired speaker carries no per-device lag of its own and must
            // not be listed as "tuned" just for sitting at zero.
            verify(s.indexOf(wired) === -1);
        }

        function test_ticking_the_box_answers_now_not_in_six_minutes() {
            var r = rig([dev(wired), dev(btSink)], { syncAutoCare: true });
            activate(r);
            verify(!r.e._autoCareJustArmed);
            compare(r.e.driftLastText, "");
            r.e.noteAutoCareEnabled();
            // Something in the line straight away: a checkbox that answers
            // in six minutes reads as a checkbox that does nothing.
            verify(r.e.driftLastText !== "");
            verify(r.e._autoCareJustArmed);
            // And the flag clears once the quick check has been spent, so a
            // later automatic arming waits out its full settle again.
            r.e._autoCareJustArmed = false;
            verify(!r.e._autoCareJustArmed);
        }

        function test_a_confirmed_drift_says_so_and_never_takes_the_music() {
            // The loud road does not start itself, whatever the number says.
            // It parks the music, mutes the speakers in turn and takes about
            // a minute; a listener does not get that in the middle of a song
            // because a reading crossed a line. Measured on this desk over
            // twenty consecutive checks, the check's own scatter is sd 21 ms,
            // so a single reading past the 25 ms threshold can be noise —
            // and on 2026-08-01 the minute of silence was started off two
            // readings pointing in OPPOSITE directions (-21 then +29), a pair
            // the quiet fold had just refused for exactly that reason.
            var r = rig([dev(wired), dev(btSink)], { syncAutoCare: true });
            activate(r);
            // No landings in these, so the quiet fold has nothing to work on
            // and the check can only speak.
            r.e.handleExec(": PW_DRIFT;", "DRIFT_EST 80\n", "");
            r.e.handleExec(": PW_DRIFT;", "DRIFT_EST 85\n", "");
            verify(!r.e._verifyPending);
            compare(r.mock.notes.length, 0);
            r.e.handleExec(": PW_DRIFT;", "DRIFT_EST 82\n", "");
            verify(!r.e._verifyPending);
            fuzzyCompare(r.mock.playerOutput.volume, 0.5, 0.001);
            compare(r.mock.notes.length, 1);
            compare(r.mock.notes[0].title, "Sync has drifted");
            // Once per spell, not once per check: a wandering link must not
            // nag every six minutes.
            r.e.handleExec(": PW_DRIFT;", "DRIFT_EST 90\n", "");
            r.e.handleExec(": PW_DRIFT;", "DRIFT_EST 92\n", "");
            compare(r.mock.notes.length, 1);
            verify(!r.e._verifyPending);
        }

        function test_a_room_back_in_sync_earns_a_fresh_word_later() {
            // Said once per spell. A room that goes out, comes back and goes
            // out again is two pieces of news, and the listener hears both —
            // but a single spell of drift is one.
            var r = rig([dev(wired), dev(btSink)], { syncAutoCare: true });
            activate(r);
            for (var a = 0; a < 3; a++)
                r.e.handleExec(": PW_DRIFT;", "DRIFT_EST 8" + a + "\n", "");
            compare(r.mock.notes.length, 1);
            // The room reads in step again — TWICE. One sub-25 reading is
            // as cheap as one flyer (scatter is sd 21 ms), and a room
            // sitting near the line crossed it both ways all evening,
            // opening a fresh "spell" for every upward crossing to toast
            // about. A single calm reading must not end the spell.
            r.e.handleExec(": PW_DRIFT;", "DRIFT_EST 8\n", "");
            for (var b0 = 0; b0 < 3; b0++)
                r.e.handleExec(": PW_DRIFT;", "DRIFT_EST 8" + b0 + "\n", "");
            compare(r.mock.notes.length, 1);    // still the same spell
            r.e.handleExec(": PW_DRIFT;", "DRIFT_EST 8\n", "");
            r.e.handleExec(": PW_DRIFT;", "DRIFT_EST 9\n", "");
            // A fresh drift is a new event and gets its own word.
            for (var b = 0; b < 3; b++)
                r.e.handleExec(": PW_DRIFT;", "DRIFT_EST 8" + b + "\n", "");
            compare(r.mock.notes.length, 2);
            verify(!r.e._verifyPending);
        }

        function test_one_wild_reading_cannot_move_the_room() {
            // A median, not a mean: measured here, one check in twelve comes
            // back a flyer (46 and 49 where the neighbours read 7). Averaging
            // hands that flyer a share of the correction; a median hands it
            // nothing, which is the whole reason the pair rule was dropped.
            var m0 = {}; m0[btMac] = 200;
            var r = rig([dev(wired), dev(btSink)],
                        { syncAutoCare: true, syncOffsetMap: JSON.stringify(m0) });
            activate(r);
            function probe(off) {
                return "DRIFT_EAR " + wired + " 1400\n"
                     + "DRIFT_EAR " + btSink + " " + (1400 + off) + "\n"
                     + "DRIFT_EST " + Math.abs(off) + "\n";
            }
            r.e.handleExec(": PW_DRIFT;", probe(20), "");
            r.e.handleExec(": PW_DRIFT;", probe(300), "");   // the flyer
            r.e.handleExec(": PW_DRIFT;", probe(22), "");
            // Median of 20, 22, 300 is 22 — and the mean would have been 114.
            compare(JSON.parse(r.cfg.syncOffsetMap)[btMac], 222);
        }

        function test_twin_window_stays_tight_just_over_the_threshold() {
            // The scaling must not read as a licence. Just over the 25 ms
            // floor a fifth of the reading is under 15, so the flat guard
            // still stands and a 30 against a 50 remains two guesses.
            var r = rig([dev(wired), dev(btSink)], { syncAutoCare: true });
            activate(r);
            r.e.handleExec(": PW_DRIFT;", "DRIFT_EST 30\n", "");
            r.e.handleExec(": PW_DRIFT;", "DRIFT_EST 50\n", "");
            verify(!r.e._verifyPending);
        }

        function test_the_caretaker_never_touches_the_volume() {
            // Three tests used to live here, all of them about surviving the
            // park: a wheel nudge folding onto the pre-park level, an
            // absolute gesture applying as spoken, a programmatic write not
            // being mistaken for a gesture. None of them can happen any more,
            // because the caretaker no longer parks anything. What is worth
            // keeping is the promise itself.
            var r = rig([dev(wired), dev(btSink)], { syncAutoCare: true });
            activate(r);
            r.mock.playerOutput.volume = 0.5;
            for (var i = 0; i < 6; i++)
                r.e.handleExec(": PW_DRIFT;", "DRIFT_EST " + (80 + i) + "\n", "");
            fuzzyCompare(r.mock.playerOutput.volume, 0.5, 0.001);
            verify(!r.e._autoCareParked);
            verify(!r.e._verifyPending);
        }


        function test_drift_ack_during_a_busy_state_never_arms_the_verify() {
            // The probe is out for up to 20 s. A manual calibration (or a
            // recording, or an alarm) starting inside that window must not
            // have the confirming ack hardware-mute speakers over it — the
            // calibration would measure silence and persist garbage lags.
            var r = rig([dev(wired), dev(btSink)], { syncAutoCare: true });
            activate(r);
            r.e.handleExec(": PW_DRIFT;", "DRIFT_EST 80\n", "");
            r.e._calibrating = true;
            verify(r.e.handleExec(": PW_DRIFT;", "DRIFT_EST 85\n", ""));
            verify(!r.e._verifyPending);                  // consumed, not armed
            r.e._calibrating = false;
            r.mock.recording = true;
            verify(r.e.handleExec(": PW_DRIFT;", "DRIFT_EST 84\n", ""));
            verify(!r.e._verifyPending);
        }


        function test_drift_quiet_or_small_resets_the_pending_sighting() {
            var r = rig([dev(wired), dev(btSink)], { syncAutoCare: true });
            activate(r);
            r.e.handleExec(": PW_DRIFT;", "DRIFT_EST 80\n", "");
            // Silence between the sighting and its would-be twin retires it.
            r.e.handleExec(": PW_DRIFT;", "DRIFT_QUIET\n", "");
            r.e.handleExec(": PW_DRIFT;", "DRIFT_EST 82\n", "");
            verify(!r.e._verifyPending);        // first sight again
            // An in-sync reading does the same.
            r.e.handleExec(": PW_DRIFT;", "DRIFT_EST 0\n", "");
            r.e.handleExec(": PW_DRIFT;", "DRIFT_EST 81\n", "");
            verify(!r.e._verifyPending);
        }

        function test_drift_stale_ack_after_toggle_off_never_arms() {
            // The probe is out for up to 20 s — an ack landing after the
            // user toggled auto-care off (or the group died) must be
            // consumed without arming the audible verify, the same liveness
            // contract PW_CALIB/PW_VERIFY keep through their seq gates.
            var r = rig([dev(wired), dev(btSink)], { syncAutoCare: true });
            activate(r);
            r.e.handleExec(": PW_DRIFT;", "DRIFT_EST 80\n", "");
            r.cfg.syncAutoCare = false;
            verify(r.e.handleExec(": PW_DRIFT;", "DRIFT_EST 85\n", ""));
            verify(!r.e._verifyPending);
            fuzzyCompare(r.mock.playerOutput.volume, 0.5, 0.001);
        }

        // ── the silent Bluetooth recompensation ───────────────────────────
        // A2DP buffering re-rolls on every transport (re)establishment;
        // the reported-latency probe shifts the applied lag against the
        // calibration-time reference — no clicks, no user, no staleness.

        function test_reflat_shift_recompensates_a_rerolled_transport() {
            var r = rig([dev(wired), dev(btSink)],
                        { syncOffsetMap: JSON.stringify({ "AA:BB:CC:DD:EE:FF": 300 }),
                          syncRefLatMap: JSON.stringify({ "AA:BB:CC:DD:EE:FF": 250 }) });
            activate(r);
            compare(r.e._lagForSink(btSink), 300);
            // The transport came back 150 ms deeper than at calibration.
            r.e.handleExec(": PW_REFLAT S " + btMac + "; x", "REFLAT 400000\n", "");
            compare(r.e._lagForSink(btSink), 450);
            // Inside the ±25 ms dead zone nothing moves — that band is the
            // transport's own measured jitter, not a re-roll.
            r.e.handleExec(": PW_REFLAT S " + btMac + "; x", "REFLAT 410000\n", "");
            compare(r.e._lagForSink(btSink), 450);
            // A fresh calibration snapshot retires the session shift and
            // becomes the new reference.
            r.e.handleExec(": PW_REFLAT C " + btMac + "; x", "REFLAT 400000\n", "");
            compare(r.e._lagForSink(btSink), 300);
            compare(JSON.parse(r.cfg.syncRefLatMap)["AA:BB:CC:DD:EE:FF"], 400);
        }

        function test_reflat_large_shift_needs_a_confirming_twin() {
            var r = rig([dev(wired), dev(btSink)],
                        { syncOffsetMap: JSON.stringify({ "AA:BB:CC:DD:EE:FF": 300 }),
                          syncRefLatMap: JSON.stringify({ "AA:BB:CC:DD:EE:FF": 250 }) });
            activate(r);
            // A codec-switch transient reads seconds-deep ONCE — a single
            // large reading must never move the room.
            r.e.handleExec(": PW_REFLAT S " + btMac + "; x", "REFLAT 2300000\n", "");
            compare(r.e._lagForSink(btSink), 300);
            // A contradicting follow-up replaces the pending one; still hold.
            r.e.handleExec(": PW_REFLAT S " + btMac + "; x", "REFLAT 900000\n", "");
            compare(r.e._lagForSink(btSink), 300);
            // The confirming twin (within 100 ms) makes it real.
            r.e.handleExec(": PW_REFLAT S " + btMac + "; x", "REFLAT 910000\n", "");
            compare(r.e._lagForSink(btSink), 960);   // 300 + (910 − 250)
        }

        function test_reflat_without_reference_adopts_only_a_twinned_reading() {
            var r = rig([dev(wired), dev(btSink)],
                        { syncOffsetMap: JSON.stringify({ "AA:BB:CC:DD:EE:FF": 300 }) });
            activate(r);
            // Calibrated before the mechanism existed: a SINGLE reading is
            // never adopted — a codec-switch transient as the persisted
            // reference would drive every later shift from a lie.
            r.e.handleExec(": PW_REFLAT S " + btMac + "; x", "REFLAT 500000\n", "");
            verify(JSON.parse(r.cfg.syncRefLatMap)["AA:BB:CC:DD:EE:FF"] === undefined);
            // The confirming twin adopts; no shift is invented from thin air.
            r.e.handleExec(": PW_REFLAT S " + btMac + "; x", "REFLAT 505000\n", "");
            compare(JSON.parse(r.cfg.syncRefLatMap)["AA:BB:CC:DD:EE:FF"], 505);
            compare(r.e._lagForSink(btSink), 300);
        }

        function test_reflat_unusable_reading_retires_a_pending_sighting() {
            var r = rig([dev(wired), dev(btSink)],
                        { syncOffsetMap: JSON.stringify({ "AA:BB:CC:DD:EE:FF": 300 }),
                          syncRefLatMap: JSON.stringify({ "AA:BB:CC:DD:EE:FF": 250 }) });
            activate(r);
            r.e.handleExec(": PW_REFLAT S " + btMac + "; x", "REFLAT 900000\n", "");
            // A suspended (0) reading between the sighting and its would-be
            // twin retires the sighting — minutes-later confirmation of a
            // stale transient must be impossible.
            r.e.handleExec(": PW_REFLAT S " + btMac + "; x", "REFLAT 0\n", "");
            r.e.handleExec(": PW_REFLAT S " + btMac + "; x", "REFLAT 905000\n", "");
            compare(r.e._lagForSink(btSink), 300);   // first sight again, no move
        }

        function test_wake_from_park_arms_the_resurrect_insurance() {
            var r = rig([dev(wired), dev(btSink)]);
            activate(r);
            idleRound(r, []);
            // The park's async tail: its unload ack lands before the wake.
            r.e.handleExec(": PW_UNCOMBINE_DONE;", "MASTER 80\n", "");
            verify(!r.e._combineActive);
            // The Bluetooth speaker auto-powered off during the park — the
            // wake's enable no-ops on a thin device list, but the resurrect
            // insurance is armed so the sink's return can retry it.
            r.mock.mediaDevs = { audioOutputs: [dev(wired)] };
            var lenBefore = r.mock.execLog.length;
            r.mock.anythingPlaying = true;
            verify(r.mock.execLog.slice(lenBefore).join("\n").indexOf(": PW_COMBINE") === -1);
            compare(r.e._resurrectTries, 6);
        }

        // ── the steal watch ───────────────────────────────────────────────

        function test_steal_watch_takes_back_only_just_appeared_sinks() {
            var r = rig([dev(wired), dev(btSink)]);
            r.e._combineDefaultStealWatch();   // startup seed, sync still off
            compare(r.e._defaultStealSuspects.length, 0);
            activate(r);
            r.e._combineDefaultStealWatch();   // same set: nothing new
            compare(r.e._defaultStealSuspects.length, 0);
            var newcomer = "bluez_output.11_22_33_44_55_66.1";
            r.mock.mediaDevs = { audioOutputs: [dev(wired), dev(btSink), dev(newcomer)] };
            r.e._combineDefaultStealWatch();
            compare(r.e._defaultStealSuspects.length, 1);
            compare(r.e._defaultStealSuspects[0], newcomer);
            var before = r.mock.execLog.length;
            wait(1400);                        // the deliberate WirePlumber-race delay
            verify(r.mock.execLog.length > before);
            var cmd = r.mock.execLog[r.mock.execLog.length - 1];
            verify(cmd.indexOf(": PW_STEALBACK;") === 0);
            verify(cmd.indexOf("[ \"$d\" = '" + newcomer + "' ] && pactl set-default-sink onair_combined_7") !== -1);
            compare(r.e._defaultStealSuspects.length, 0);
        }

        function test_steal_watch_is_inert_while_the_sync_is_off() {
            var r = rig([dev(wired)]);
            r.e._combineDefaultStealWatch();
            r.mock.mediaDevs = { audioOutputs: [dev(wired), dev(btSink)] };
            r.e._combineDefaultStealWatch();
            compare(r.e._defaultStealSuspects.length, 0);
        }

        // ── what a held or interrupted measurement owes the room ──────────

        function test_a_recording_between_arm_and_launch_gives_the_music_back() {
            // The arm pulls the player to 0 and says "music pauses for about
            // a minute". If a recording starts before the launch, the check
            // stands down — and used to walk away with the stream still at
            // 0, because the release rides on a verdict this road never
            // reaches. Silent for the rest of the session.
            var r = rig([dev(wired), dev(btSink)]);
            activate(r);
            r.mock.playerOutput.volume = 0.62;
            r.e._calibVolumeBefore = r.mock.playerOutput.volume;
            r.e._autoCareParked = true;
            r.mock.playerOutput.volume = 0;
            r.e._verifyPending = true;
            r.mock.recording = true;
            r.e._verifyLaunch();
            compare(r.e._verifyPending, false);
            compare(r.mock.playerOutput.volume, 0.62);
            compare(r.e._autoCareParked, false);
        }

        function test_a_recording_during_settle_releases_the_speaker_change() {
            var r = rig([dev(wired), dev(btSink)]);
            activate(r);
            r.e._verifyPending = true;
            r.e._verifyArmTimers();
            r.e.setSyncDeviceIncluded(btMac, false);
            tryVerify(function() { return r.e._rebuildHeld; });
            r.mock.recording = true;
            r.e._verifyLaunch();
            verify(!r.e._rebuildHeld);
            compare(r.e._verifyMembers.length, 0);
            compare(sent(r, ": PW_RELOOP ").length, 1);
            compare(sent(r, ": PW_UNMUTE;").length, 0);
            compare(sent(r, ": PW_VERIFY ").length, 0);
        }

        function test_a_hand_pressed_measurement_stops_the_caretakers_probe() {
            // The probe sets neither _calibrating nor _verifyPending, so the
            // guards at the top of calibrateSync never saw it: two processes
            // could sweep the same room at once, each hearing the other, and
            // the contaminated lag was the one that got stored.
            var r = rig([dev(wired), dev(btSink)]);
            activate(r);
            var before = r.mock.execLog.length;
            r.e.calibrateSync();
            var kills = 0, killAt = -1, calibAt = -1;
            for (var i = before; i < r.mock.execLog.length; i++) {
                if (r.mock.execLog[i].indexOf(": PW_DRIFTKILL;") === 0) {
                    kills++;
                    if (killAt < 0) killAt = i;
                }
                if (calibAt < 0 && r.mock.execLog[i].indexOf(": PW_CALIB ") === 0)
                    calibAt = i;
            }
            compare(kills, 1);
            // And BEFORE the measurement it is protecting, not after it.
            verify(calibAt >= 0);
            verify(killAt < calibAt);
        }

        function test_every_bluetooth_speaker_a_run_remeasured_gets_a_fresh_reference() {
            // Two Bluetooth speakers in the group. One comes back as
            // CALIB_OK, the other as a CALIB_XLAG line — both had their lag
            // rewritten by this run, so both need their transport reference
            // taken again. Only the headline one used to get it, and the
            // other went on being corrected against a calibration that no
            // longer existed.
            var bt2 = "bluez_output.11_22_33_44_55_66.1";
            var bt2Mac = "11:22:33:44:55:66";
            var r = rig([dev(wired), dev(btSink), dev(bt2)]);
            activate(r);
            r.e.calibrateSync();
            var before = r.mock.execLog.length;
            r.e.handleExec(": PW_CALIB " + r.e._calibRunSeq + " " + btMac + " P55 ;",
                           "CALIB_REF " + wired + "\n"
                           + "CALIB_XLAG " + bt2 + " 120\n"
                           + "CALIB_OK 156\n", "");
            var seen = {};
            for (var i = before; i < r.mock.execLog.length; i++) {
                var m = r.mock.execLog[i].match(/^: PW_REFLAT C ([0-9A-F:]{17})/);
                if (m) seen[m[1]] = true;
            }
            verify(seen[btMac] === true);
            verify(seen[bt2Mac] === true);
            // The wired reference is not Bluetooth and has no transport to ask.
            var wiredAsked = false;
            for (var j = before; j < r.mock.execLog.length; j++)
                if (r.mock.execLog[j].indexOf(": PW_REFLAT C " + wired) === 0) wiredAsked = true;
            compare(wiredAsked, false);
        }

        // ── the settle road: full-size repair of a freshly rebuilt room ──

        function settleRig(mapObj) {
            var r = rig([dev(wired), dev(btSink)],
                        { syncAutoCare: true,
                          syncOffsetMap: JSON.stringify(mapObj || { "AA:BB:CC:DD:EE:FF": 145 }) });
            activate(r);
            r.mock.anythingPlaying = true;
            return r;
        }

        function settleEars(wiredAt, btAt) {
            return "DRIFT_EAR " + wired + " " + wiredAt + "\n"
                 + "DRIFT_EAR " + btSink + " " + btAt + "\n"
                 + "DRIFT_EST " + Math.abs(btAt - wiredAt) + "\n";
        }

        function test_the_periodic_check_stands_aside_while_a_settle_round_lives() {
            // The settle round's third tick lands 150 + 105 + 105 = 360 s
            // after it arms, and the periodic check is a six-minute timer that
            // starts at the same moment. Measured twice on 2026-09-21 (04:06
            // and 06:14): the periodic probe went out three seconds ahead,
            // the settle tick found a probe in the air, called the room busy
            // and came back a minute later — a fifth probe and sixty seconds
            // added to every round, to measure what the round was already
            // measuring.
            var r = settleRig();
            compare(r.e._settleReadsLeft, 5);
            r.mock.execLog = [];
            r.e._driftPeriodicTick();
            compare(r.mock.execLog.length, 0);
            // A finished or dead round holds no reads, and the check is back.
            r.e._settleReadsLeft = 0;
            r.e._driftPeriodicTick();
            compare(r.mock.execLog.length, 1);
            verify(r.mock.execLog[0].indexOf(": PW_DRIFT;") === 0);
            // Reads left with nothing to tick them is a corpse, not a round:
            // standing aside for it would silence the check for good.
            var c = rig([dev(wired), dev(btSink)], { syncAutoCare: false });
            activate(c);
            c.mock.anythingPlaying = true;
            verify(!c.e._settleTimerRunningForTest());
            c.e._settleReadsLeft = 5;
            c.mock.execLog = [];
            c.e._driftPeriodicTick();
            compare(c.mock.execLog.length, 1);
        }

        function test_a_build_arms_the_settle_road_only_with_the_caretaker_on() {
            var r = settleRig();
            verify(r.e._settleTimerRunningForTest());
            var r2 = rig([dev(wired), dev(btSink)], { syncAutoCare: false });
            activate(r2);
            verify(!r2.e._settleTimerRunningForTest());
        }

        function test_the_engine_writes_its_journal_for_the_reader_of_the_lines() {
            // tests/test_sync_journal.py reads what the engine logs during
            // this function, step by step. A QML test cannot see a
            // console.log, and these lines are the whole point: which road
            // moved the delay map, and how a settle round ended.
            var m181 = {}; m181[btMac] = 181;
            var m145 = {}; m145[btMac] = 145;
            var unread = "DRIFT_UNSTEADY " + btSink + " " + wired + "\nDRIFT_NOSIG\n";
            var r, i;

            console.log("STEP hand");
            r = settleRig(m181);
            console.log("MAP " + r.cfg.syncOffsetMap);
            r.e.setSyncOffset(161);
            console.log("MAP " + r.cfg.syncOffsetMap);

            console.log("STEP same");
            r.e.setSyncOffset(161);

            console.log("STEP notches");
            for (i = 0; i < 3; i++) r.e.setSyncOffset(171 + 10 * i);
            console.log("MAP " + r.cfg.syncOffsetMap);

            console.log("STEP no bluetooth");
            r = rig([dev(wired), dev(wired2)], { syncOffsetMap: JSON.stringify(m181) });
            r.e.setSyncOffset(120);
            compare(r.cfg.syncOffsetMs, 120);
            compare(r.cfg.syncOffsetMap, JSON.stringify(m181));

            console.log("STEP settle");
            r = settleRig(m145);
            var settle = [[1460, 1563], [1450, 1547], [1440, 1540]];
            for (i = 0; i < 3; i++) {
                r.e._settleTick();
                r.e.handleExec(": PW_DRIFT;", settleEars(settle[i][0], settle[i][1]), "");
            }
            compare(JSON.parse(r.cfg.syncOffsetMap)[btMac], 245);

            console.log("STEP fold");
            r = rig([dev(wired), dev(btSink)], { syncAutoCare: true, syncOffsetMap: JSON.stringify(m145) });
            activate(r);
            var late = [40, 38, 42];
            for (i = 0; i < 3; i++)
                r.e.handleExec(": PW_DRIFT;", "DRIFT_EAR " + wired + " 1400\nDRIFT_EAR " + btSink + " "
                               + (1400 + late[i]) + "\nDRIFT_EST " + late[i] + "\n", "");
            compare(JSON.parse(r.cfg.syncOffsetMap)[btMac], 185);

            console.log("STEP calibration");
            r = rig([dev(wired), dev(btSink)]);
            activate(r);
            r.e.handleExec(": PW_CALIB " + r.e._calibRunSeq + " " + btMac + " ;",
                           "CALIBVOL " + wired + " 55% 55%\nCALIBVOL " + btSink + " 55% 55%\nCALIB_OK 150\n", "");
            compare(JSON.parse(r.cfg.syncOffsetMap)[btMac], 150);

            console.log("STEP verify");
            var m213 = {}; m213[btMac] = 213;
            r = rig([dev(wired), dev(btSink)], { syncOffsetMap: JSON.stringify(m213) });
            activate(r);
            r.e._calibVolumeBefore = 0.5;
            r.e._verifyPending = true;
            for (i = 0; i < 2; i++)
                r.e.handleExec(": PW_VERIFY " + r.e._calibRunSeq + ";",
                               "VERIFY_LAG " + wired + " 0\nVERIFY_LAG " + btSink + " 149\nVERIFY_OK 149\n", "");
            compare(JSON.parse(r.cfg.syncOffsetMap)[btMac], 362);

            console.log("STEP unread");
            r = settleRig(m145);
            for (i = 0; i < 7; i++) {
                var n = r.mock.execLog.length;
                r.e._settleTick();
                if (r.mock.execLog.length > n) r.e.handleExec(r.mock.execLog[r.mock.execLog.length - 1], unread, "");
            }
            compare(r.e._settleReadsLeft, 0);
            compare(JSON.parse(r.cfg.syncOffsetMap)[btMac], 145);

            console.log("STEP short");
            r = settleRig(m145);
            for (i = 0; i < 5; i++) {
                r.e._settleTick();
                r.e.handleExec(r.mock.execLog[r.mock.execLog.length - 1],
                               i === 1 || i === 3 ? settleEars(1450, 1550) : unread, "");
            }
            compare(r.e._settleReadsLeft, 0);

            console.log("STEP end");
        }

        function test_three_flat_settle_readings_repair_the_room_whole() {
            // A restart-sized error (100 ms) — far past the periodic fold's
            // 60 ms leash — lands in ONE move, and the landing touches only
            // the wired loopback: no suspend-flush, no Bluetooth unload, so
            // the very operating point the readings measured stays put.
            var r = settleRig();
            r.e._settleTick();
            verify(r.mock.execLog[r.mock.execLog.length - 1].indexOf(": PW_DRIFT;") === 0);
            r.e.handleExec(": PW_DRIFT;", settleEars(1460, 1563), "");   // +103
            compare(JSON.parse(r.cfg.syncOffsetMap)[btMac], 145);        // one reading moves nothing
            r.e._settleTick();
            r.e.handleExec(": PW_DRIFT;", settleEars(1450, 1547), "");   // +97
            compare(JSON.parse(r.cfg.syncOffsetMap)[btMac], 145);        // two is not a verdict
            r.e._settleTick();
            var from = r.mock.execLog.length;
            r.e.handleExec(": PW_DRIFT;", settleEars(1440, 1540), "");   // +100 — flat, same sign
            compare(JSON.parse(r.cfg.syncOffsetMap)[btMac], 245);        // 145 + median 100
            var swapCmd = "";
            for (var i = from; i < r.mock.execLog.length; i++)
                if (r.mock.execLog[i].indexOf(": PW_LBSWAP") === 0) swapCmd = r.mock.execLog[i];
            verify(swapCmd !== "");
            verify(swapCmd.indexOf("sink='" + wired + "' latency_msec=305") !== -1);  // 60+(245-0)
            verify(swapCmd.indexOf("unload-module 101") !== -1);          // the wired module
            verify(swapCmd.indexOf("unload-module 102") === -1);          // never the Bluetooth one
            verify(swapCmd.indexOf("suspend-sink") === -1);               // and no birth flush
            // Make before break: the replacement loads FIRST, muzzled at
            // birth, and the old stream is cut only after the crossfade
            // has taken it to zero — a live cut was the measured crack.
            verify(swapCmd.indexOf("load-module") < swapCmd.indexOf("unload-module 101"));
            verify(swapCmd.indexOf("\"$nsi\" 0%") !== -1);                // muzzled birth
            verify(swapCmd.indexOf("\"$osi\" 0%") !== -1);                // faded out before the cut
            verify(swapCmd.indexOf("sleep 0.8") !== -1);                  // buffer fill at the new delay
            verify(r.e._combineReloopBusy);
            r.e.handleExec(": PW_LBSWAP " + r.e._combineLoadSeq + " " + r.e._reloopJob + "; x",
                           "LBSWAP 205 " + wired + " 101\n", "");
            verify(!r.e._combineReloopBusy);
            verify(r.e._combineLoopbackIds.indexOf("205") !== -1);
            verify(r.e._combineLoopbackIds.indexOf("101") === -1);
            verify(r.e._combineLoopbackIds.indexOf("102") !== -1);
            compare(r.e._builtLags[btSink], 245);                         // the frame moved whole
            compare(r.e._driftHistory.length, 0);
        }

        function test_settle_readings_that_keep_moving_never_move_the_map() {
            // A reading that will not sit still is a link still settling:
            // the road waits it out, and when the round runs dry it walks
            // away with the map exactly as it found it.
            var r = settleRig();
            var jolts = [[1460, 1563], [1490, 1450], [1440, 1520],
                         [1520, 1460], [1450, 1500]];   // +103 -40 +80 -60 +50
            for (var t = 0; t < 5; t++) {
                r.e._settleTick();
                r.e.handleExec(": PW_DRIFT;", settleEars(jolts[t][0], jolts[t][1]), "");
            }
            compare(JSON.parse(r.cfg.syncOffsetMap)[btMac], 145);
            for (var i = 0; i < r.mock.execLog.length; i++)
                verify(r.mock.execLog[i].indexOf(": PW_LBSWAP") !== 0);
            // And the round is spent — no sixth reading gets taken.
            compare(r.e._settleReadsLeft, 0);
        }

        function test_a_warming_ramp_cannot_become_a_correction() {
            // The regression behind this rule, replayed: a warming link
            // rose about ten ms a minute, adjacent readings agreed pair by
            // pair, and the +13 their mean produced put a room the listener
            // had just called good audibly out. Every three-read window on
            // a steady ramp fails first-against-last flatness, so the round
            // burns its reads and leaves the map alone.
            var r = settleRig();
            var ramp = [7, 19, 31, 43, 55];
            for (var t = 0; t < 5; t++) {
                r.e._settleTick();
                r.e.handleExec(": PW_DRIFT;", settleEars(1450, 1450 + ramp[t]), "");
            }
            compare(JSON.parse(r.cfg.syncOffsetMap)[btMac], 145);
            for (var i = 0; i < r.mock.execLog.length; i++)
                verify(r.mock.execLog[i].indexOf(": PW_LBSWAP") !== 0);
        }

        function test_a_settle_round_that_never_gets_a_turn_stops_and_says_so() {
            // Ten refusals in a row used to end the round in total silence.
            // Reading the home journal on 2026-08-12 there was a rebuild and
            // then nothing at all — which reads exactly like a settle that
            // never armed, the opposite defect wanting the opposite fix. The
            // round must stop retrying, must not spend a reading on a room
            // nobody measured, and must not leave "confirming…" standing.
            // Clearing the word is what the give-up does and the retry does
            // not, so it — not the timer, which a hand-driven tick never lets
            // fire and stop itself — is what tells the two apart.
            var r = settleRig();
            var confirming = "Auto-check 10:00: confirming the room…";
            r.e.driftLastText = confirming;
            r.mock.recording = true;            // one gate, held for every try
            for (var t = 0; t < 9; t++) r.e._settleTick();
            compare(r.e._settleGateRetries, 1);
            compare(r.e.driftLastText, confirming);   // still retrying, still says so
            r.e._settleTick();                        // the tenth refusal ends the round
            compare(r.e._settleGateRetries, 0);
            compare(r.e.driftLastText, "");
            compare(r.e._settleReadsLeft, 0);   // a dead round looks dead
            verify(!r.e._settleTimerRunningForTest());
            for (var i = 0; i < r.mock.execLog.length; i++)
                verify(r.mock.execLog[i].indexOf(": PW_DRIFT") !== 0);
        }

        function test_a_room_that_comes_back_unconfirmed_gets_a_second_round() {
            // The nine-hour failure, measured 2026-08-12: a rebuild at 00:54
            // armed a round, the music stopped around 00:57, the round died
            // of its gates with every read unspent — and nothing ever armed
            // another, because a settle round could only be born at a build
            // and no build came. The room stayed 55-60 ms out until a human
            // happened to play something for six uninterrupted minutes.
            // Coming back is a birth too now.
            var r = settleRig();
            verify(r.e._settleUnconfirmed);        // the build armed one
            r.mock.recording = true;               // a gate that holds every try
            for (var t = 0; t < 10; t++) r.e._settleTick();
            compare(r.e._settleGateRetries, 0);    // the round is dead
            verify(r.e._settleUnconfirmed);        // the room is still unproven
            r.mock.recording = false;
            verify(r.e._combineActive);            // no build is coming
            r.mock.anythingPlaying = false;
            r.mock.anythingPlaying = true;
            compare(r.e._settleGateRetries, 10);   // a fresh round, whole
            compare(r.e._settleReadsLeft, 5);
            verify(r.e._settleTimerRunningForTest());
        }

        function test_a_room_already_proven_in_step_is_not_measured_again() {
            // Three readings inside the don't-care band are a verdict too —
            // the room is right. Coming back must not spend five more
            // microphone captures re-proving what was just proved, or the
            // second chance turns into a tax on every pause.
            var r = settleRig();
            for (var t = 0; t < 3; t++) {
                r.e._settleTick();
                r.e.handleExec(": PW_DRIFT;", settleEars(1450, 1452), "");  // +2
            }
            verify(!r.e._settleUnconfirmed);
            compare(r.e._settleReadsLeft, 0);      // verdict landed, round closed
            r.mock.anythingPlaying = false;
            r.mock.anythingPlaying = true;
            compare(r.e._settleReadsLeft, 0);      // nothing armed a new one
            compare(JSON.parse(r.cfg.syncOffsetMap)[btMac], 145);  // map untouched
        }

        function test_a_settle_fix_that_would_move_the_bluetooth_loopback_waits() {
            // With a wired member slower than the corrected Bluetooth one,
            // landing the fix would re-delay the BT loopback itself — the
            // measured clatter AND a fresh re-roll. The map is written, the
            // landing waits for a rebuild that was going to happen anyway.
            var m0 = {}; m0[wired] = 80; m0[btMac] = 145;
            var r = settleRig(m0);
            r.e._settleTick();
            r.e.handleExec(": PW_DRIFT;", settleEars(1560, 1462), "");    // -98: bt heard early
            r.e._settleTick();
            r.e.handleExec(": PW_DRIFT;", settleEars(1550, 1448), "");    // -102
            r.e._settleTick();
            r.e.handleExec(": PW_DRIFT;", settleEars(1548, 1448), "");    // -100 — flat
            compare(JSON.parse(r.cfg.syncOffsetMap)[btMac], 45);          // 145 + median(-100)
            for (var i = 0; i < r.mock.execLog.length; i++)
                verify(r.mock.execLog[i].indexOf(": PW_LBSWAP") !== 0);
            verify(r.e.driftLastText.indexOf("next time the music pauses") !== -1);
            verify(!r.e._combineReloopBusy);
        }

        function test_a_failed_settle_swap_rebuilds_the_group_whole() {
            var r = settleRig();
            r.e._settleTick();
            r.e.handleExec(": PW_DRIFT;", settleEars(1460, 1563), "");
            r.e._settleTick();
            r.e.handleExec(": PW_DRIFT;", settleEars(1450, 1547), "");
            r.e._settleTick();
            r.e.handleExec(": PW_DRIFT;", settleEars(1440, 1540), "");
            var from = r.mock.execLog.length;
            r.e.handleExec(": PW_LBSWAP " + r.e._combineLoadSeq + " " + r.e._reloopJob + "; x",
                           "LBSWAPFAIL " + wired + "\n", "");
            var rebuilt = false;
            for (var i = from; i < r.mock.execLog.length; i++)
                if (r.mock.execLog[i].indexOf(": PW_RELOOP") === 0) rebuilt = true;
            verify(rebuilt);
        }

        function test_a_faint_but_audible_residual_is_fixed_too() {
            // The first live round left 17 ms standing under a 25 ms
            // threshold and the listener heard it. The band the road may
            // call "nothing" ends at 10 now.
            var r = settleRig();
            r.e._settleTick();
            r.e.handleExec(": PW_DRIFT;", settleEars(1460, 1475), "");    // +15
            r.e._settleTick();
            r.e.handleExec(": PW_DRIFT;", settleEars(1450, 1467), "");    // +17
            r.e._settleTick();
            r.e.handleExec(": PW_DRIFT;", settleEars(1452, 1467), "");    // +15 — flat
            compare(JSON.parse(r.cfg.syncOffsetMap)[btMac], 160);         // 145 + median 15
            var swapped = false;
            for (var i = 0; i < r.mock.execLog.length; i++)
                if (r.mock.execLog[i].indexOf(": PW_LBSWAP") === 0
                    && r.mock.execLog[i].indexOf("latency_msec=220") !== -1) swapped = true;
            verify(swapped);                                              // 60+(160-0)
        }

        function test_one_probe_in_the_air_routes_to_its_own_road() {
            // Two roads, one badge: a periodic launch over an in-flight
            // settle probe used to erase the badge and hand the settle
            // answer to the periodic history. The second launch is refused
            // outright now, so the answer lands where its probe belongs.
            var r = settleRig();
            r.e._settleTick();
            var flights = 0;
            for (var i = 0; i < r.mock.execLog.length; i++)
                if (r.mock.execLog[i].indexOf(": PW_DRIFT;") === 0) flights++;
            compare(flights, 1);
            r.e._driftProbe();                       // the periodic road tries
            var flights2 = 0;
            for (var j = 0; j < r.mock.execLog.length; j++)
                if (r.mock.execLog[j].indexOf(": PW_DRIFT;") === 0) flights2++;
            compare(flights2, 1);                    // refused: one in the air
            r.e.handleExec(": PW_DRIFT;", settleEars(1460, 1563), "");
            compare(r.e._settleEarsRuns.length, 1);  // the settle road got it
            compare(r.e._driftHistory.length, 0);    // the periodic one did not
        }

        function test_a_settle_probe_lost_with_its_shell_rearms_the_round() {
            var r = settleRig();
            r.e._settleTick();
            verify(r.e._settleProbeOut);
            r.e._driftGuardExpired();                // the shell never answered
            verify(!r.e._settleProbeOut);
            verify(r.e._settleTimerRunningForTest());
        }

        function test_a_deferred_settle_repair_is_fenced_from_the_fold() {
            // Multi-Bluetooth geometry defers the landing; the periodic
            // fold used to rewrite those map entries from the deployed
            // base and clamp a waiting 150 ms repair back to 60.
            var r = settleRig();
            r.e._settleDeferredMacs = ({ "AA:BB:CC:DD:EE:FF": true });
            var p = "DRIFT_EAR " + wired + " 1460\nDRIFT_EAR " + btSink + " 1447\nDRIFT_EST 13\n";
            r.e.handleExec(": PW_DRIFT;", p, "");
            r.e.handleExec(": PW_DRIFT;", p, "");
            r.e.handleExec(": PW_DRIFT;", p, "");
            compare(JSON.parse(r.cfg.syncOffsetMap)[btMac], 145);   // fold declined
            // The rebuild lands the map and takes the fence down.
            r.e._combineRebuildLoopbacks();
            r.e.handleExec(": PW_RELOOP " + r.e._combineLoadSeq + " " + r.e._reloopJob + "; x",
                           "LB 301 " + wired + "\nLB 302 " + btSink + "\n", "");
            var fenced = false;
            for (var m in r.e._settleDeferredMacs) fenced = true;
            verify(!fenced);
        }

        function test_a_folds_deferral_joins_the_fence_instead_of_replacing_it() {
            // A settle parked a big repair behind the fence; a later fold
            // deferring its own small step used to swap the whole fence
            // for its own members — and the next fold overwrote the very
            // correction the settle had measured. The fence takes members
            // in, it never trades them away.
            var r = settleRig();
            r.e._settleDeferredMacs = ({ "AA:BB:CC:DD:EE:FF": true });
            r.e._settleGuardDeferral({ "11:22:33:44:55:66": true });
            verify(r.e._settleDeferredMacs["AA:BB:CC:DD:EE:FF"] === true);
            verify(r.e._settleDeferredMacs["11:22:33:44:55:66"] === true);
        }

        function test_an_empty_swap_answer_is_a_failure_not_an_adoption() {
            // A shell killed mid-swap answers with nothing; adopting that
            // as success wrote a frame no loopback carries.
            var r = settleRig();
            r.e._settleTick(); r.e.handleExec(": PW_DRIFT;", settleEars(1460, 1563), "");
            r.e._settleTick(); r.e.handleExec(": PW_DRIFT;", settleEars(1450, 1547), "");
            r.e._settleTick(); r.e.handleExec(": PW_DRIFT;", settleEars(1440, 1540), "");
            var from = r.mock.execLog.length;
            r.e.handleExec(": PW_LBSWAP " + r.e._combineLoadSeq + " " + r.e._reloopJob + "; x", "", "");
            var rebuilt = false;
            for (var i = from; i < r.mock.execLog.length; i++)
                if (r.mock.execLog[i].indexOf(": PW_RELOOP") === 0) rebuilt = true;
            verify(rebuilt);
            // The rescue rebuild recomputes the frame from the map it is
            // now deploying — what must NOT happen is a silent adoption
            // with no rebuild, which left books no loopback carried.
            verify(r.e._combineReloopBusy);          // the rescue is in flight
            compare(r.e._builtLags[btSink], 245);    // the frame follows the deploy
        }

        function test_the_settle_road_stays_home_when_it_cannot_measure() {
            // No sweep tone or no wired reference means no landings can
            // ever come — five doomed microphone captures per rebuild.
            var r2 = rig([dev(wired), dev(btSink)],
                         { syncAutoCare: true, syncUltrasonic: false });
            activate(r2);
            verify(!r2.e._settleTimerRunningForTest());
            var r3 = rig([dev(btSink), dev("bluez_output.11_22_33_44_55_66.1")],
                         { syncAutoCare: true });
            r3.e._combineAvailable = true;
            r3.e.combineOutputsEnable();
            verify(!r3.e._settleTimerRunningForTest());
        }

        function test_a_stale_settle_swap_ack_unloads_its_strays() {
            var r = settleRig();
            var from = r.mock.execLog.length;
            r.e.handleExec(": PW_LBSWAP 9999 " + r.e._reloopJob + "; x", "LBSWAP 205 " + wired + " 101\n", "");
            var swept = false;
            for (var i = from; i < r.mock.execLog.length; i++)
                if (r.mock.execLog[i].indexOf(": PW_UNCOMBINE;") === 0
                    && r.mock.execLog[i].indexOf("unload-module 205") !== -1) swept = true;
            verify(swept);
            verify(r.e._combineLoopbackIds.indexOf("205") === -1);
            verify(r.e._combineLoopbackIds.indexOf("101") !== -1);
        }
    function test_a_joining_speaker_hands_the_others_over_instead_of_cutting_them() {
        // The listener connected a Bluetooth speaker mid-song and the wired
        // pair CRACKED - hard enough to startle (2026-08-11). The rebuild
        // that lets the newcomer in was tearing every existing loopback
        // down first, and a stream cut mid-waveform is a step function.
        var r = rig([dev(wired), dev(btSink)], { syncOffsetMs: 150 });
        activate(r);
        var from = r.mock.execLog.length;
        r.e._combineRebuildLoopbacks();
        var cmd = "";
        for (var i = from; i < r.mock.execLog.length; i++)
            if (r.mock.execLog[i].indexOf(": PW_RELOOP") === 0) cmd = r.mock.execLog[i];
        verify(cmd !== "");
        // The wired member was playing through module 101 (see activate):
        // its replacement must be LOADED before that one is unloaded, be
        // muzzled at birth, and the old one cut only after the fade.
        var loadAt = cmd.indexOf("load-module module-loopback");
        var unloadAt = cmd.indexOf("unload-module 101");
        verify(loadAt !== -1);
        verify(unloadAt !== -1);
        verify(loadAt < unloadAt);
        verify(cmd.indexOf("\"$nsi\" 0%") !== -1);        // born silent
        verify(cmd.indexOf("sleep 0.8") !== -1);           // filled first
        verify(cmd.indexOf("\"$osi\" 0%") !== -1);        // faded out before the cut
    }

    function test_a_member_that_left_is_still_unloaded_up_front() {
        // A loopback whose sink is gone has nobody to hand over to: the
        // blanket unload stays for exactly those.
        var r = rig([dev(wired), dev(btSink)]);
        activate(r);
        r.mock.mediaDevs = { audioOutputs: [dev(wired)] };   // the speaker left
        var from = r.mock.execLog.length;
        r.e._combineRebuildLoopbacks();
        var cmd = "";
        for (var i = from; i < r.mock.execLog.length; i++)
            if (r.mock.execLog[i].indexOf(": PW_RELOOP") === 0) cmd = r.mock.execLog[i];
        verify(cmd !== "");
        verify(cmd.indexOf("unload-module 102") !== -1);     // the departed one
        verify(cmd.indexOf("unload-module 102") < cmd.indexOf("load-module"));
    }

    function test_every_adopted_loopback_gets_its_level_asserted() {
        // A handover muzzles the newborn and fades it up, so a shell that
        // dies mid-fade leaves a member at 0 % while the widget insists it
        // is playing — found live on this desk, the Bluetooth loopback at
        // -inf dB after a restart landed in the middle of a rebuild. The
        // ack now asserts the intended level for EVERY adopted module, not
        // just the trimmed ones.
        var r = rig([dev(wired), dev(btSink)]);
        activate(r);
        r.e._combineRebuildLoopbacks();
        var from = r.mock.execLog.length;
        r.e.handleExec(": PW_RELOOP " + r.e._combineLoadSeq + " " + r.e._reloopJob + "; x",
                       "LB 301 " + wired + "\nLB 302 " + btSink + "\n", "");
        // The pending map is what the apply timer drains.
        compare(r.e._trimPendingLocal["301"], 100);
        compare(r.e._trimPendingLocal["302"], 100);
    }

    function test_two_silent_sweeps_while_playing_kick_the_zombie_node() {
        // Live incident: a powered-off speaker's lingering bluez node
        // wedged the whole combined graph - wired silent too, and no
        // event ever fired because the device never left. Two sweeps the
        // microphone cannot hear, while music claims to flow, resuscitate
        // the room with the same suspend-cycle a power-cycle performs.
        var r = rig([dev(wired), dev(btSink)], { syncAutoCare: true });
        activate(r);
        r.mock.playing = true;
        var from = r.mock.execLog.length;
        r.e.handleExec(": PW_DRIFT;", "no signal\n", "");     // quiet #1
        compare(r.mock.execLog.length, from);                  // one is patience
        r.e.handleExec(": PW_DRIFT;", "no signal\n", "");     // quiet #2
        var kick = "";
        for (var i = from; i < r.mock.execLog.length; i++)
            if (r.mock.execLog[i].indexOf(": PW_ROOMKICK;") === 0) kick = r.mock.execLog[i];
        verify(kick !== "");
        verify(kick.indexOf("suspend-sink '" + btSink + "' 1") !== -1);
        verify(kick.indexOf("suspend-sink '" + btSink + "' 0") !== -1);
        verify(kick.indexOf(wired) === -1);                    // wired is never cycled
        // And the cooldown holds: two more silences do not kick again.
        var after = r.mock.execLog.length;
        r.e.handleExec(": PW_DRIFT;", "no signal\n", "");
        r.e.handleExec(": PW_DRIFT;", "no signal\n", "");
        for (var j = after; j < r.mock.execLog.length; j++)
            verify(r.mock.execLog[j].indexOf(": PW_ROOMKICK;") !== 0);
    }

    function test_a_readable_sweep_resets_the_silence_streak() {
        var r = rig([dev(wired), dev(btSink)], { syncAutoCare: true });
        activate(r);
        r.mock.playing = true;
        var from = r.mock.execLog.length;
        r.e.handleExec(": PW_DRIFT;", "no signal\n", "");
        r.e.handleExec(": PW_DRIFT;",
                       "DRIFT_EAR " + wired + " 1400\nDRIFT_EAR " + btSink
                       + " 1410\nDRIFT_EST 10\n", "");       // the room speaks
        r.e.handleExec(": PW_DRIFT;", "no signal\n", "");     // silence again, but streak restarted
        for (var i = from; i < r.mock.execLog.length; i++)
            verify(r.mock.execLog[i].indexOf(": PW_ROOMKICK;") !== 0);
    }

    function test_a_departed_member_takes_the_full_rebuild_road() {
        // The live silent-room incident (2026-08-11 13:0x): the speaker
        // left, the debounce landed on the QUIET road, which re-delays
        // what exists and cannot retire the departed member's loopback -
        // the orphan stayed loaded, WirePlumber moved its stream onto the
        // wired sink, and the room wedged. Membership changes must take
        // the full rebuild, which unloads the orphan up front.
        var r = rig([dev(wired), dev(btSink)], { syncAutoCare: true });
        activate(r);
        r.mock.mediaDevs = { audioOutputs: [dev(wired)] };   // the speaker left
        var from = r.mock.execLog.length;
        r.e.onOutputsChanged();
        wait(500);                                           // the debounce
        var cmd = "";
        for (var i = from; i < r.mock.execLog.length; i++) {
            verify(r.mock.execLog[i].indexOf(": PW_LBSWAP") !== 0);
            if (r.mock.execLog[i].indexOf(": PW_RELOOP") === 0) cmd = r.mock.execLog[i];
        }
        verify(cmd !== "");
        verify(cmd.indexOf("unload-module 102") !== -1);     // the orphan dies
    }

    function test_settle_readings_teach_the_lesson_and_defer_to_the_ear() {
        // The afternoon the map ate three ear-sets (152 -> 172 -> 176):
        // post-rebuild settle readings routed AROUND the lesson and wrote
        // the map first, killing the armed lesson every time - so the
        // bias was never learned and the walking never stopped. Now the
        // ear's window outranks the settle verdict, and the settle's own
        // readings are the lesson's teachers.
        var r = settleRig();
        r.e.setSyncOffset(145);                     // the ear speaks
        r.e._settleTick();
        r.e.handleExec(": PW_DRIFT;", settleEars(1460, 1480), "");   // +20
        r.e._settleTick();
        r.e.handleExec(": PW_DRIFT;", settleEars(1450, 1471), "");   // +21
        r.e._settleTick();
        r.e.handleExec(": PW_DRIFT;", settleEars(1452, 1471), "");   // +19
        r.e._settleTick();
        r.e.handleExec(": PW_DRIFT;", settleEars(1455, 1477), "");   // +22
        r.e._settleTick();
        r.e.handleExec(": PW_DRIFT;", settleEars(1458, 1476), "");   // +18
        compare(JSON.parse(r.cfg.syncOffsetMap)[btMac], 145);        // the map STAYS
        compare(JSON.parse(r.cfg.syncSweepBiasMap)[btMac], 10);      // and the sweep learned
    }

    function test_an_enable_that_never_answers_drops_the_wish_and_knocks_again() {
        // Seen live 2026-09-20 from 14:16 to 15:40: the engine dispatched an
        // enable, its ack never landed, and _combineWantActive stayed up with
        // _combineActive down. combineOutputsEnable() refuses while the wish
        // is up, the resurrect knocks refuse while it is up, and the drift
        // monitor is bound to _combineActive — so the room sat at -15 ms with
        // every corrector silent and nothing in the log. Every other in-flight
        // shell here has a guard (reloop, verify, calib, park tail); the
        // enable is the one that never did.
        var r = rig([dev(wired), dev(btSink)]);
        r.e._combineAvailable = true;
        r.e.combineOutputsEnable();
        verify(r.e._combineWantActive);
        verify(!r.e._combineActive);
        var sent = r.mock.execLog.filter(function (c) { return c.indexOf(": PW_COMBINE ") === 0; }).length;
        compare(sent, 1);
        // No ack ever comes. The guard fires instead of the ack.
        r.e._enableAckGuardFire();
        // The wish was dropped and raised again in the same breath: a fresh
        // enable is in flight, so the flag reads true — with the graph still down.
        verify(r.e._combineWantActive);
        verify(!r.e._combineActive);
        compare(r.e._enableAckMisses, 1);
        // ...and that fresh enable went out with the next sequence.
        var again = r.mock.execLog.filter(function (c) { return c.indexOf(": PW_COMBINE ") === 0; }).length;
        compare(again, 2);
        // A guard that fires after a real ack must do nothing.
        activate(r);
        verify(r.e._combineActive);
        r.e._enableAckGuardFire();
        verify(r.e._combineActive);
        verify(r.e._combineWantActive);
    }

    function test_the_enable_retry_is_bounded_and_then_waits_for_a_knock() {
        // Three silent enables in a row mean the shell road is broken, not
        // slow; retrying every half minute forever would sweep and rebuild the
        // graph on a loop, audibly. After the third miss the engine stops
        // dispatching and leaves the resurrect knocks armed instead.
        var r = rig([dev(wired), dev(btSink)]);
        r.e._combineAvailable = true;
        r.e.combineOutputsEnable();
        for (var i = 0; i < 4; i++) r.e._enableAckGuardFire();
        var sent = r.mock.execLog.filter(function (c) { return c.indexOf(": PW_COMBINE ") === 0; }).length;
        compare(sent, 3);                               // 1 + 2 retries, then no more
        verify(!r.e._combineWantActive);
        verify(r.e._resurrectTries > 0);                // the knocks stay armed
    }

    function test_a_bluetooth_member_deaf_under_its_codec_is_moved_to_one_it_can_be_heard_on() {
        // Seen 2026-09-20 on a JBL Flip 7: for twelve minutes after a panel
        // restart the 18.5 kHz band arrived at 15 on its link, the sweep
        // reported the speaker DEAF, and the engine shelved it for the life of
        // the group: "fewer
        // than two members carry the band — not playing", and the room
        // drifted with every corrector silent. The engine's own kick already
        // treats AAC as the codec it cannot see through. Renegotiating the
        // link by moving the card to SBC-XQ brought the band back at 4322
        // (AAC itself read 4700-7500 in later trials — the cause was the
        // link's state, not the codec). A deaf member is now offered that
        // move once and given the sweep again.
        var r = rig([dev(wired), dev(btSink)], { syncAutoCare: true });
        activate(r);
        r.mock.execLog = [];
        r.e.handleExec(": PW_DRIFT;", "DRIFT_DEAF " + btSink + "\nDRIFT_EST 4\n", "");
        verify(r.e._ultraDeaf[btSink] === true);        // shelved for now, as before
        var hear = r.mock.execLog.filter(function (c) { return c.indexOf(": PW_HEARING " + btMac + ";") === 0; });
        compare(hear.length, 1);                        // one switch dispatched...
        verify(hear[0].indexOf("a2dp-sink-sbc_xq") > 0); // ...to the codec the band survives
        verify(hear[0].indexOf("bluez_card.AA_BB_CC_DD_EE_FF") > 0);
        // The switch answers: the profile is now SBC-XQ.
        verify(r.e.handleExec(": PW_HEARING " + btMac + ";", "HEARING " + btMac + " a2dp-sink-sbc_xq\n", ""));
        verify(r.e._ultraDeaf[btSink] !== true);        // off the shelf
        verify(r.e._sweepRearmed);                      // and the sweep is coming back
    }

    function test_the_hearing_switch_is_tried_once_per_speaker_and_a_truly_deaf_one_stays_shelved() {
        var r = rig([dev(wired), dev(btSink)], { syncAutoCare: true });
        activate(r);
        r.mock.execLog = [];
        r.e.handleExec(": PW_DRIFT;", "DRIFT_DEAF " + btSink + "\n", "");
        // The card has no SBC-XQ seat, or it was already there: nothing changed.
        verify(r.e.handleExec(": PW_HEARING " + btMac + ";", "HEARING " + btMac + " none\n", ""));
        verify(r.e._ultraDeaf[btSink] === true);        // stays shelved — it really is deaf
        r.mock.execLog = [];
        r.e.handleExec(": PW_DRIFT;", "DRIFT_DEAF " + btSink + "\n", "");
        var again = r.mock.execLog.filter(function (c) { return c.indexOf(": PW_HEARING ") === 0; });
        compare(again.length, 0);                       // no second attempt this session
        // A wired member has no codec to switch: never dispatched for it.
        r.e.handleExec(": PW_DRIFT;", "DRIFT_DEAF " + wired + "\n", "");
        var wiredHear = r.mock.execLog.filter(function (c) { return c.indexOf(": PW_HEARING ") === 0; });
        compare(wiredHear.length, 0);
    }

    function test_a_shelved_bluetooth_speaker_gets_one_more_look_and_only_one() {
        // Seen 2026-09-20: a speaker shelved at 22:10 was healthy again at
        // 22:14 and the shelf kept every corrector silent until the panel was
        // restarted. A band that was too faint at one volume is loud enough
        // at another, so the shelf may be wrong later. Once per speaker, not
        // sooner than ten minutes, and never for a wired member: the beeping
        // this shelf was built to stop came from sweeping a deaf speaker on
        // every check.
        var r = rig([dev(wired), dev(btSink)], { syncAutoCare: true });
        activate(r);
        r.e.handleExec(": PW_DRIFT;", "DRIFT_DEAF " + btSink + "\n", "");
        r.e.handleExec(": PW_HEARING " + btMac + ";", "HEARING " + btMac + " already\n", "");
        verify(r.e._ultraDeaf[btSink] === true);
        r.mock.execLog = [];
        r.e._driftProbe();                              // a minute later: too soon
        compare(r.mock.execLog.length, 0);
        var aged = {};
        aged[btMac] = Date.now() - 11 * 60 * 1000;
        r.e._hearingTried = aged;
        r.e._driftProbe();
        compare(r.mock.execLog.length, 1);
        verify(r.mock.execLog[0].indexOf(": PW_DRIFT;") === 0);
        verify(r.mock.execLog[0].indexOf(btSink) > 0);  // swept again
        verify(r.e._ultraDeaf[btSink] !== true);
        compare(r.e._hearingTried[btMac], 2);           // and that was the look
        // Still deaf: back on the shelf, this time for the group's life.
        r.e.handleExec(": PW_DRIFT;", "DRIFT_DEAF " + btSink + "\n", "");
        verify(r.e._ultraDeaf[btSink] === true);
        r.mock.execLog = [];
        r.e._driftProbe();
        compare(r.mock.execLog.length, 0);
        compare(r.e._hearingTried[btMac], 2);
    }

    function test_a_speaker_shelved_by_the_verify_gets_the_same_offer_as_one_shelved_by_the_sweep() {
        // The periodic sweep shelves a deaf Bluetooth speaker, offers it the
        // SBC-XQ seat once and stamps the offer, which is also what earns it
        // the one later look. The verify's sweep shelved the same speaker and
        // did neither: no offer, no stamp, so no later look either — shelved
        // for the life of the group by the one road that never asked.
        var r = rig([dev(wired), dev(btSink)], { syncAutoCare: true });
        activate(r);
        r.e._verifyPending = true;
        r.mock.execLog = [];
        r.e.handleExec(": PW_VERIFY " + r.e._calibRunSeq + ";",
                       "VERIFY_BY sweep\nVERIFY_PARTIAL " + btSink + "\n", "");
        verify(r.e._ultraDeaf[btSink] === true);
        var hear = r.mock.execLog.filter(function (c) { return c.indexOf(": PW_HEARING " + btMac + ";") === 0; });
        compare(hear.length, 1);
        verify(r.e._hearingTried[btMac] > 2);           // stamped: the later look is owed
        // A wired speaker has no codec to move; nothing is dispatched for it.
        var w = rig([dev(wired), dev(btSink)], { syncAutoCare: true });
        activate(w);
        w.e._verifyPending = true;
        w.mock.execLog = [];
        w.e.handleExec(": PW_VERIFY " + w.e._calibRunSeq + ";",
                       "VERIFY_BY sweep\nVERIFY_PARTIAL " + wired + "\n", "");
        compare(w.mock.execLog.filter(function (c) { return c.indexOf(": PW_HEARING ") === 0; }).length, 0);
    }

    function test_a_shelved_wired_speaker_is_never_swept_again() {
        var r = rig([dev(wired), dev(btSink)], { syncAutoCare: true });
        activate(r);
        r.e.handleExec(": PW_DRIFT;", "DRIFT_DEAF " + wired + "\n", "");
        verify(r.e._ultraDeaf[wired] === true);
        r.mock.execLog = [];
        r.e._driftProbe();
        compare(r.mock.execLog.length, 0);
        verify(r.e._ultraDeaf[wired] === true);
    }

    function test_the_check_says_fewer_than_two_for_none_and_for_one_and_not_for_two() {
        // The sentence read "only one speaker can hear the inaudible tone",
        // and it is said for none as well as for one. A speaker does not
        // hear either: it reproduces the tone or it does not.
        var want = ": fewer than two speakers can reproduce the test tone — nothing to compare";
        var shelved = [[wired, btSink], [btSink], [wired], []];
        for (var i = 0; i < shelved.length; i++) {
            var r = rig([dev(wired), dev(btSink)], { syncAutoCare: true });
            activate(r);
            r.mock.playing = true;
            r.mock.anythingPlaying = true;
            var shelf = {};
            for (var j = 0; j < shelved[i].length; j++) shelf[shelved[i][j]] = true;
            r.e._ultraDeaf = shelf;
            r.e.driftLastText = "";
            r.mock.execLog = [];
            r.e._driftProbe();
            var said = r.e.driftLastText;
            if (shelved[i].length > 0) {
                compare(r.mock.execLog.length, 0, "nothing is played, case " + i);
                compare(said.indexOf("Auto-check "), 0, said);
                compare(said.substring(said.length - want.length), want, "case " + i);
                // The time stands where it stood, between the two.
                verify(/^Auto-check \d\d:\d\d: fewer /.test(said), said);
            } else {
                compare(said.indexOf("fewer than two"), -1, said);
                compare(said.indexOf("nothing to compare"), -1, said);
                compare(r.mock.execLog.length, 1);
                compare(r.mock.execLog[0].indexOf(": PW_DRIFT;"), 0);
            }
        }
    }

    function test_an_unsteady_answer_is_read_the_same_with_one_name_or_with_all_of_them() {
        // calibrate.py names every member that answered now. The engine
        // only asks whether the line is there: the words shown are the same,
        // and it is not counted as a silent room, however many names follow.
        var names = [btSink, btSink + " " + wired];
        for (var i = 0; i < names.length; i++) {
            var r = rig([dev(wired), dev(btSink)], { syncAutoCare: true });
            activate(r);
            r.mock.playing = true;
            r.mock.anythingPlaying = true;
            for (var twice = 0; twice < 2; twice++) {
                r.mock.execLog = [];
                r.e.handleExec(": PW_DRIFT;", "DRIFT_UNSTEADY " + names[i] + "\nDRIFT_NOSIG\n", "");
                verify(r.e.driftLastText.indexOf(": reading would not settle") !== -1, r.e.driftLastText);
                compare(r.e._quietRoomStreak, 0);
                compare(r.mock.execLog.length, 0, "nothing is kicked, case " + i);
            }
            compare(Object.keys(r.e._ultraDeaf).length, 0);
        }
    }

    function test_the_ears_window_survives_a_panel_restart() {
        // A hand on the fine-tune slider is the room's highest court, and a
        // panel restart is not the listener changing their mind. The window
        // used to live only in memory, so an update or a logout inside its
        // ten minutes handed the room straight back to the sweeps — which is
        // the race the window was added to stop.
        var r = settleRig();
        r.e.setSyncOffset(145);
        verify(Number(r.cfg.syncEarSetAt) > 0);        // the hand is written down

        // The panel goes down and comes back four minutes later.
        var r2 = rig([dev(wired), dev(btSink)],
                     { syncEarSetAt: Date.now() - 4 * 60 * 1000 });
        verify(!r2.e._earWindowOpen());                 // nothing read yet
        r2.e.startup();                                 // the real road, not the loader alone
        verify(r2.e._earWindowOpen());                  // and the window is back

        // A window that already expired before the restart stays shut.
        var r3 = rig([dev(wired), dev(btSink)],
                     { syncEarSetAt: Date.now() - 11 * 60 * 1000 });
        r3.e._loadEarWindow();
        verify(!r3.e._earWindowOpen());

        // Nonsense in the key must not open it either.
        var r4 = rig([dev(wired), dev(btSink)], { syncEarSetAt: 0 });
        r4.e._loadEarWindow();
        verify(!r4.e._earWindowOpen());
    }

    function test_the_ears_window_expires_and_the_settle_resumes_duty_data() {
        return [
            { tag: "ten minutes passed", minutes: -11, restart: false },
            { tag: "clock turned back during play", minutes: 60, restart: false },
            { tag: "clock turned back before startup", minutes: 60, restart: true }
        ];
    }

    function test_the_ears_window_expires_and_the_settle_resumes_duty(data) {
        var r = settleRig();
        r.e.setSyncOffset(145);
        r.cfg.syncEarSetAt = Date.now() + data.minutes * 60000;
        if (data.restart) {
            r.e._loadEarWindow();
            compare(r.cfg.syncEarSetAt, 0);  // even in a room that stays idle
        } else {
            r.e._earSetAt = r.cfg.syncEarSetAt;
        }
        r.e._earLessonLeft = 0;                        // lesson long since done
        r.e._settleTick();
        r.e.handleExec(": PW_DRIFT;", settleEars(1460, 1563), "");   // +103
        r.e._settleTick();
        r.e.handleExec(": PW_DRIFT;", settleEars(1450, 1547), "");   // +97
        r.e._settleTick();
        r.e.handleExec(": PW_DRIFT;", settleEars(1452, 1552), "");   // +100
        compare(JSON.parse(r.cfg.syncOffsetMap)[btMac], 245);        // 145 + median 100
        if (data.minutes > 0) {
            // A later restart, when the clock has caught up, must not
            // give the old hand another ten minutes.
            compare(r.cfg.syncEarSetAt, 0);
        }
    }






    function test_a_departure_walks_the_speaker_back_in_and_tells_the_player_nothing() {
        // A member that vanishes without being asked is walked back in; that
        // is the engine's whole part. It used to tell the player too, and the
        // only thing the player ever did with the news was undo a pause — on
        // the desk, 2026-09-21, a pause sent over MPRIS was undone five
        // seconds after the speaker's link dropped. The mock still offers the
        // old hook, so a call creeping back is counted here.
        var r = rig([dev(wired), dev(btSink)], { syncAutoCare: true });
        activate(r);
        r.mock.mediaDevs = { audioOutputs: [dev(wired)] };
        r.e.onOutputsChanged();
        compare(r.e._btJoinWatchMac, btMac);
        compare(r.mock.btLost, 0);
    }

    // A balance moved on a playing network device's own row is sent to it.
    function test_a_balance_moved_on_a_playing_devices_row_reaches_the_device() {
        var r = rig([dev(wired)]);
        r.mock.castLive = true;
        r.e.setDeviceTrim("tv-uuid", 0.5);
        compare(r.e.trimOf("tv-uuid"), 0.5);
        wait(400);                                      // the 250 ms apply debounce
        compare(r.mock.castApplied.length, 1);
        compare(r.mock.castApplied[0], "tv-uuid");
    }

    // A balance that is only read against another master is the same loudness
    // under another number: the store takes it and the device is told nothing.
    function test_a_balance_only_stored_tells_a_playing_device_nothing() {
        var r = rig([dev(wired)]);
        r.mock.castLive = true;
        r.e.setDeviceTrim("tv-uuid", 0.2, true);
        compare(r.e.trimOf("tv-uuid"), 0.2);
        verify(r.e.hasTrim("tv-uuid"));
        wait(400);
        compare(r.mock.castApplied.length, 0);
        // Anything but a plain true is the row: an answer nobody can read sends.
        r.e.setDeviceTrim("tv-uuid", 0.3, "true");
        r.e.setDeviceTrim("kitchen-uuid", 0.4, 1);
        wait(400);
        compare(r.mock.castApplied.length, 2);
    }

    function test_a_balance_only_stored_is_kept_for_the_next_start() {
        var r = rig([dev(wired)]);
        r.mock.castLive = true;
        r.e.setDeviceTrim("tv-uuid", 0.2, true);
        wait(1200);                                     // the 1 s write
        compare(JSON.parse(r.cfg.deviceTrims)["tv-uuid"], 0.2);
        // Full level stored is no entry, as from the row.
        r.e.setDeviceTrim("tv-uuid", 1, true);
        verify(!r.e.hasTrim("tv-uuid"));
        wait(400);
        compare(r.mock.castApplied.length, 0);
    }

    // A balance the widget worked out by itself may lie below the 5 % a row's slider starts at.
    function test_a_stored_balance_below_five_per_cent_is_kept_and_read_as_it_is() {
        var r = rig([dev(wired)]);
        r.e.setDeviceTrim("tv-uuid", 0.01, true);
        compare(r.e.trimOf("tv-uuid"), 0.01);
        r.e.setDeviceTrim("tv-uuid", 0.014, true);
        compare(r.e.trimOf("tv-uuid"), 0.014);
        // Never below the thousandth a device can be told, and full level only at full level.
        r.e.setDeviceTrim("tv-uuid", 0.0001, true);
        compare(r.e.trimOf("tv-uuid"), 0.001);
        r.e.setDeviceTrim("tv-uuid", 0.999, true);
        verify(r.e.hasTrim("tv-uuid"));
        compare(r.e.trimOf("tv-uuid"), 0.999);
        r.e.setDeviceTrim("tv-uuid", 1, true);
        verify(!r.e.hasTrim("tv-uuid"));
    }

    function test_a_rows_slider_keeps_its_five_per_cent_and_its_whole_per_cents() {
        var r = rig([dev(wired)]);
        r.e.setDeviceTrim("tv-uuid", 0.01);
        compare(r.e.trimOf("tv-uuid"), 0.05);
        r.e.setDeviceTrim(wired, 0.014);
        compare(r.e.trimOf(wired), 0.05);
        r.e.setDeviceTrim(wired, 0.337);
        compare(r.e.trimOf(wired), 0.34);
        r.e.setDeviceTrim(wired, 0.996);
        verify(!r.e.hasTrim(wired));
    }

    function test_a_joining_device_far_below_the_master_keeps_its_small_share() {
        var r = rig([dev(wired)]);
        r.e.adoptTrim("tv-uuid", 0.02);
        compare(r.e.trimOf("tv-uuid"), 0.02);
        r.e.adoptTrim("kitchen-uuid", 0.0001);
        compare(r.e.trimOf("kitchen-uuid"), 0.001);
        r.e.adoptTrim("hall-uuid", 0.999);
        compare(r.e.trimOf("hall-uuid"), 0.999);
        r.e.adoptTrim("attic-uuid", 1);
        verify(!r.e.hasTrim("attic-uuid"));
        // One that has a balance is never measured over.
        r.e.adoptTrim("tv-uuid", 0.5);
        compare(r.e.trimOf("tv-uuid"), 0.02);
    }

    function test_what_the_store_cannot_read_is_full_level() {
        var r = rig([dev(wired)], { deviceTrims: JSON.stringify({ "a": 0.0005, "b": 0, "c": -1, "d": "0.5", "e": 1.5, "f": 0.001, "g": 1 }) });
        r.e._loadDeviceTrims();
        compare(r.e.trimOf("a"), 1);
        compare(r.e.trimOf("b"), 1);
        compare(r.e.trimOf("c"), 1);
        compare(r.e.trimOf("d"), 1);
        compare(r.e.trimOf("e"), 1);
        compare(r.e.trimOf("f"), 0.001);
        compare(r.e.trimOf("g"), 1);
        compare(r.e.trimOf("nobody"), 1);
    }

    // ── the group coming down keeps the room as loud ──────────────────────
    //
    // Heard is the group's level times the speaker's own, on a cubic curve:
    // the group at 15 % over a speaker at 35 % measured -71.7 dBFS, and the
    // same speaker without the group -21.3. The level goes down before
    // anything reaches the speaker, so the widget's own route waits for that.

    readonly property string headset: "alsa_output.usb-headset.analog-stereo"

    // A live group over a listener who had picked an output for the widget.
    function picked(cfgProps) {
        var r = rig([dev(wired), dev(btSink)], cfgProps);
        r.cfg.audioOutputDevice = headset;
        activate(r);
        r.cfg.audioOutputDevice = r.e._combineSinkName;   // as the route leaves it
        return r;
    }

    function offCommand(r) {
        var from = r.mock.execLog.length;
        r.e.combineOutputsDisable();
        for (var i = from; i < r.mock.execLog.length; i++)
            if (r.mock.execLog[i].indexOf(": PW_UNCOMBINE_DONE;") === 0) return r.mock.execLog[i];
        return "";
    }

    function test_off_moves_the_widget_only_once_the_speakers_are_down() {
        var r = picked();
        var cmd = offCommand(r);
        compare(r.mock.lastOutputDevice, null, "the widget left the group ahead of the level");
        compare(r.cfg.combinePrevOutput, headset);   // a restart inside the wait still finds the pick
        r.e.handleExec(cmd, "", "");
        compare(r.mock.lastOutputDevice, headset);
        compare(r.cfg.combinePrevOutput, "");
    }

    function test_off_is_off_when_the_shell_never_answers() {
        var r = picked();
        offCommand(r);
        var guard = findChild(r.e, "routeGuard");
        verify(guard && guard.running, "nothing waits for an answer that may not come");
        compare(guard.interval, 2000);
        guard.triggered();
        compare(r.mock.lastOutputDevice, headset);
    }

    function test_an_older_teardowns_answer_does_not_move_the_widget() {
        var r = picked();
        var first = offCommand(r);
        r.e.combineOutputsEnable();
        r.e.handleExec(": PW_COMBINE " + r.e._combineLoadSeq + ";",
                       "PREVDEF usb_dac\nNULL 78\nLB 103 " + wired + "\n", "");
        var second = offCommand(r);
        r.e.handleExec(first, "", "");
        compare(r.mock.lastOutputDevice, null, "the second off has not set its levels yet");
        r.e.handleExec(second, "", "");
        compare(r.mock.lastOutputDevice, headset);
    }

    function test_a_pick_made_while_the_answer_is_out_is_not_overridden() {
        var r = picked();
        var cmd = offCommand(r);
        r.cfg.audioOutputDevice = "alsa_output.hdmi";
        r.e.handleExec(cmd, "", "");
        compare(r.mock.lastOutputDevice, null);
        compare(r.cfg.combinePrevOutput, "");
    }

    // The menu stays open to the listener while the group plays. The system's
    // own default is a pick like any other.
    function test_a_pick_made_under_the_group_outlives_it_data() {
        return [{ tag: "the system's default", pick: "", logout: false },
                { tag: "another speaker", pick: "alsa_output.hdmi", logout: false },
                { tag: "at the logout", pick: "", logout: true }];
    }

    function test_a_pick_made_under_the_group_outlives_it(data) {
        var r = picked();
        r.cfg.audioOutputDevice = data.pick;
        if (data.logout) r.e.combineOutputsDisable(true);
        else r.e.handleExec(offCommand(r), "", "");
        compare(r.mock.lastOutputDevice, null);
        compare(r.cfg.combinePrevOutput, "");
    }

    function test_switched_back_on_before_the_answer_the_widget_stays() {
        var r = picked();
        var cmd = offCommand(r);
        r.e.combineOutputsEnable();
        r.e.handleExec(cmd, "", "");
        compare(r.mock.lastOutputDevice, null);
        compare(r.e._combinePrevOutput, headset);   // the next off still knows where to go
    }

    function test_an_abandoned_switch_on_still_leaves_the_group_data() {
        return [
            { tag: "switched off before it loaded", off: true,
              reply: "PREVDEF usb_dac\nNULL 78\nLB 103 alsa_output.pci-0000_00_1f.3.analog-stereo\n" },
            { tag: "pactl refused it", off: false, reply: "PREVDEF usb_dac\n" }
        ];
    }

    function test_an_abandoned_switch_on_still_leaves_the_group(data) {
        var r = picked();
        var cmd = offCommand(r);
        r.e.combineOutputsEnable();
        r.e.handleExec(cmd, "", "");                  // answers while the new group is wanted
        if (data.off) r.e.combineOutputsDisable();
        r.e.handleExec(": PW_COMBINE " + r.e._combineLoadSeq + ";", data.reply, "");
        compare(r.mock.lastOutputDevice, headset, "the widget is left on a group that is gone");
    }

    function test_the_answer_files_what_was_turned_down() {
        var r = picked();
        r.e.handleExec(offCommand(r), "MASTER 15\nHELD\tusb_dac\t35 35\t6 6\n", "");
        compare(r.cfg.combineHeld, '[{"sink":"usb_dac","before":"35 35","set":"6 6"}]');
        compare(r.cfg.combineMasterPct, 15);
    }

    function test_the_idle_park_answers_the_same_way() {
        var r = picked();
        var from = r.mock.execLog.length;
        idleRound(r, []);
        var park = "";
        for (var i = from; i < r.mock.execLog.length; i++)
            if (r.mock.execLog[i].indexOf(": PW_UNCOMBINE_DONE;") === 0) park = r.mock.execLog[i];
        verify(park !== "");
        compare(r.mock.lastOutputDevice, null, "the widget left ahead of the level");
        r.e.handleExec(park, "HELD\tusb_dac\t35 35\t6 6\n", "");
        compare(r.mock.lastOutputDevice, headset);
        compare(r.cfg.combineHeld, '[{"sink":"usb_dac","before":"35 35","set":"6 6"}]');
    }

    // The teardown at logout has no answer to wait for and nothing to keep.
    function test_the_logout_teardown_leaves_at_once() {
        var r = picked();
        r.e.combineOutputsDisable(true);
        compare(r.mock.lastOutputDevice, headset);
    }

    function test_the_next_switch_on_asks_for_the_levels_back() {
        var memory = '[{"sink":"usb_dac","before":"35 35","set":"6 6"}]';
        var r = rig([dev(wired), dev(btSink), dev("onair_combined_7")], { combineHeld: memory });
        activate(r);
        var ask = lastSent(r, ": PW_UNHOLD ");
        verify(ask !== "", "nothing gives the level back");
        r.e.handleExec(ask, "", "");                        // cut short: kept
        compare(r.cfg.combineHeld, memory);
        r.e.handleExec(ask, "FREED\tusb_dac\n", "");
        compare(r.cfg.combineHeld, "[]");
    }

    function test_a_speaker_that_comes_back_is_asked_for_again() {
        var memory = '[{"sink":"usb_dac","before":"35 35","set":"6 6"}]';
        var r = rig([dev(wired), dev(btSink)], { combineHeld: memory });
        activate(r);
        var before = sent(r, ": PW_UNHOLD ").length;
        r.mock.mediaDevs = { audioOutputs: [dev(wired), dev(btSink), dev("onair_combined_7")] };
        r.e.onOutputsChanged();
        verify(sent(r, ": PW_UNHOLD ").length > before);
        var again = sent(r, ": PW_UNHOLD ").length;
        r.e._masterWatchTick();                             // and on the slow clock
        verify(sent(r, ": PW_UNHOLD ").length > again);
    }

    function test_an_answer_for_a_group_that_is_gone_forgets_nothing() {
        var memory = '[{"sink":"usb_dac","before":"35 35","set":"6 6"}]';
        var r = rig([dev(wired), dev(btSink), dev("onair_combined_7")], { combineHeld: memory });
        activate(r);
        var ask = lastSent(r, ": PW_UNHOLD ");
        r.e.combineOutputsDisable();
        r.e.handleExec(ask, "FREED\tusb_dac\n", "");
        compare(r.cfg.combineHeld, memory);
    }

    // An alarm after the group was switched off, or after it parked itself and
    // the Bluetooth speaker went away: no switch on comes to give the level back.
    readonly property string lowered: '[{"sink":"usb_dac","before":"35 35","set":"6 6"}]'

    function test_the_speakers_are_at_their_own_level_for_the_alarm_and_no_longer() {
        var r = rig([dev(wired)], { combineHeld: lowered });
        r.e.ringOver();
        compare(sent(r, ": PW_HUSHLEVEL;").length, 0, "a stop with no alarm behind it moved a speaker");
        r.e.ringLevels();
        verify(lastSent(r, ": PW_RINGLEVEL;").indexOf("'usb_dac' '6 6' 35 35;") > 0, "the alarm rings at the level the group left behind");
        r.e.handleExec(lastSent(r, ": PW_RINGLEVEL;"), "", "");
        compare(r.cfg.combineHeld, lowered, "forgotten: the next evening starts at the alarm's level");
        compare(sent(r, ": PW_HUSHLEVEL;").length, 0, "turned down while it rings");
        r.e.ringOver();
        verify(lastSent(r, ": PW_HUSHLEVEL;").indexOf("'usb_dac' '35 35' 6 6;") > 0, "the alarm's level stays on for the day");
        r.e.handleExec(lastSent(r, ": PW_HUSHLEVEL;"), "", "");
        r.e.ringOver();
        compare(sent(r, ": PW_HUSHLEVEL;").length, 1);
        compare(r.cfg.combineHeld, lowered);
    }

    function test_a_speaker_that_turns_up_under_the_alarm_is_raised_too() {
        var r = rig([dev(wired)], { combineHeld: lowered });
        r.e.onOutputsChanged();
        compare(sent(r, ": PW_RINGLEVEL;").length, 0, "raised with no alarm");
        r.e.ringLevels();
        var asked = sent(r, ": PW_RINGLEVEL;").length;
        r.e.onOutputsChanged();
        compare(sent(r, ": PW_RINGLEVEL;").length, asked + 1);
        // The sound server can bring it back before the level it had.
        tryVerify(() => sent(r, ": PW_RINGLEVEL;").length === asked + 2, 2000, "nobody looks again");
        r.e.ringOver();
        asked = sent(r, ": PW_RINGLEVEL;").length;
        r.e.onOutputsChanged();
        wait(1200);
        compare(sent(r, ": PW_RINGLEVEL;").length, asked, "raised after the alarm was answered");
    }

    function test_the_looks_for_a_late_level_come_to_an_end() {
        var r = rig([dev(wired)], { combineHeld: lowered });
        r.e.ringLevels();
        var again = findChild(r.e, "ringAgain");
        verify(again !== null, "nothing looks again");
        for (var i = 0; again.running && i < 60; i++) again.triggered();
        verify(i >= 3 && i <= 10, i);
        r.e.onOutputsChanged();
        verify(again.running, "a speaker that comes hours later gets its looks too");
    }

    // The levels go down in a shell. An alarm at that moment knew no speaker
    // to raise, and rang at 6 %.
    function test_an_alarm_on_the_heels_of_the_off_is_heard() {
        var r = rig([dev(wired), dev(btSink)]);
        activate(r);
        var off = offCommand(r);
        r.e.ringLevels();
        compare(sent(r, ": PW_RINGLEVEL;").length, 0);
        r.e.handleExec(off, "HELD\tusb_dac\t35 35\t6 6\n", "");
        compare(sent(r, ": PW_RINGLEVEL;").length, 1);
    }

    function test_an_alarm_on_the_heels_of_a_panel_restart_is_heard() {
        var r = rig([], { combinePrevDefault: "usb_dac", combineMasterPct: 15 });
        r.e.startup();
        r.e.ringLevels();
        r.e.handleExec(lastSent(r, ": PW_COMBINE_CLEAN;"), "HELD\tusb_dac\t35 35\t6 6\n", "");
        compare(sent(r, ": PW_RINGLEVEL;").length, 1);
    }

    function test_an_alarm_leaves_the_levels_of_a_playing_group_alone() {
        var r = rig([dev(wired), dev(btSink), dev("onair_combined_7")], { combineHeld: lowered });
        activate(r);
        r.e.ringLevels();
        r.e.ringOver();
        compare(sent(r, ": PW_RINGLEVEL;").length + sent(r, ": PW_HUSHLEVEL;").length, 0);
    }

    // The room stays as loud as the group had it, as with any other off.
    function test_a_group_switched_off_under_the_alarm_stays_as_loud() {
        var r = rig([dev(wired), dev(btSink)]);
        activate(r);
        r.e.ringLevels();
        r.e.handleExec(offCommand(r), "HELD\tusb_dac\t35 35\t6 6\n", "");
        r.e.onOutputsChanged();
        r.e.ringOver();
        compare(sent(r, ": PW_RINGLEVEL;").length + sent(r, ": PW_HUSHLEVEL;").length, 0);
    }

    function test_a_parked_group_switched_off_under_the_alarm_is_still_hushed_after_it() {
        var r = rig([dev(wired), dev(btSink)]);
        activate(r);
        idleRound(r, []);
        verify(!r.e._combineActive);
        r.e.handleExec(lastSent(r, ": PW_UNCOMBINE_DONE;"), "HELD\tusb_dac\t35 35\t6 6\n", "");
        r.e.ringLevels();
        r.e.combineOutputsDisable();
        r.e.ringOver();
        compare(sent(r, ": PW_HUSHLEVEL;").length, 1);
    }

    // Two shells, and nothing says which ends first.
    function test_a_raise_that_lands_after_the_stop_is_taken_back() {
        var r = rig([dev(wired)], { combineHeld: lowered });
        r.e.ringLevels();
        r.e.ringOver();
        compare(sent(r, ": PW_HUSHLEVEL;").length, 1);
        r.e.handleExec(lastSent(r, ": PW_RINGLEVEL;"), "", "");
        compare(sent(r, ": PW_HUSHLEVEL;").length, 2);
        r.e.handleExec(lastSent(r, ": PW_HUSHLEVEL;"), "", "");
        compare(sent(r, ": PW_HUSHLEVEL;").length, 2);
    }

    function test_nothing_is_asked_back_while_a_measurement_holds_the_speakers() {
        var r = rig([dev(wired), dev(btSink)],
                    { combineHeld: '[{"sink":"usb_dac","before":"35 35","set":"6 6"}]' });
        activate(r);
        var held = ["_calibrating", "_verifyPending"];
        for (var i = 0; i < held.length; i++) {
            r.e[held[i]] = true;
            r.e._masterWatchTick();
            r.e[held[i]] = false;
        }
        compare(sent(r, ": PW_UNHOLD ").length, 0);
    }

    function test_a_restart_files_what_its_sweep_turned_down() {
        var r = rig([], { combinePrevDefault: "usb_dac", combinePrevOutput: headset,
                          audioOutputDevice: "onair_combined_7", combineMasterPct: 15 });
        r.e.startup();
        compare(r.cfg.audioOutputDevice, headset);
        compare(r.cfg.combinePrevDefault, "");
        compare(r.cfg.combinePrevOutput, "");
        r.e.handleExec(lastSent(r, ": PW_COMBINE_CLEAN;"),
                       "HELD\tusb_dac\t35 35\t6 6\nHELD\t" + headset + "\t60 60\t9 9\n", "");
        compare(r.cfg.combineHeld, '[{"sink":"usb_dac","before":"35 35","set":"6 6"},'
                + '{"sink":"' + headset + '","before":"60 60","set":"9 9"}]');
        compare(r.cfg.combineMasterPct, 15);
        verify(lastSent(r, ": PW_PROBE;") !== "");   // the probe still follows
    }

    // The commands test_level_hold.py runs under sh with a stand-in pactl.
    function test_the_level_commands_go_out_as_the_stand_ins_read_them() {
        var cmds = {};
        function off(cfgProps, before, after) {
            var r = rig([dev(wired), dev(btSink)], cfgProps);
            if (before) before(r);
            activate(r);
            if (after) after(r);
            return offCommand(r);
        }
        cmds.off = off({});
        cmds.pinned = off({}, r => { r.cfg.audioOutputDevice = headset; });
        cmds.ramping = off({ combineMasterPct: 15 }, null, r => { r.e._combineRamping = true; });
        cmds.checking = off({ combineMasterPct: 15 }, null, r => { r.e._verifyPending = true; });
        cmds.again = off({ combineHeld: '[{"sink":"usb_dac","before":"35 35","set":"6 6"}]' });
        var p = picked();
        var from = p.mock.execLog.length;
        idleRound(p, []);
        cmds.park = sent(p, ": PW_UNCOMBINE_DONE;")[0];
        var d = picked();
        var at = d.mock.execLog.length;
        d.e.combineOutputsDisable(true);
        cmds.logout = d.mock.execLog[at];

        function sweep(cfgProps) {
            var r = rig([], cfgProps);
            r.e.startup();
            return lastSent(r, ": PW_COMBINE_CLEAN;");
        }
        var restart = { combinePrevDefault: "usb_dac", combinePrevOutput: headset,
                        audioOutputDevice: "onair_combined_7", combineMasterPct: 15 };
        cmds.restart = sweep(restart);
        cmds.restartAgain = sweep(Object.assign({}, restart, {
            combineHeld: '[{"sink":"usb_dac","before":"35 35","set":"6 6"}]' }));
        cmds.restartUnread = sweep({ combinePrevDefault: "usb_dac" });

        function give(shown) {
            var r = rig([dev(wired), dev(btSink), dev("onair_combined_7")],
                        { combineHeld: '[{"sink":"usb_dac","before":"35 35","set":"6 6"}]' });
            activate(r);
            r.cfg.audioOutputDevice = shown;
            r.e.onOutputsChanged();
            return lastSent(r, ": PW_UNHOLD ");
        }
        var a = rig([dev(wired)], { combineHeld: '[{"sink":"usb_dac","before":"35 35","set":"6 6"}]' });
        a.e.ringLevels();
        cmds.ring = lastSent(a, ": PW_RINGLEVEL;");
        a.e.ringOver();
        cmds.hush = lastSent(a, ": PW_HUSHLEVEL;");
        cmds.give = give("onair_combined_7");
        cmds.givePinned = give("usb_dac");
        console.log("ONAIR_LEVEL_DRYRUN " + JSON.stringify(cmds));
    }
    }
}
