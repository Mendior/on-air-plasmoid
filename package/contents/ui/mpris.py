# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""MPRIS2 DBus bridge for the On Air plasmoid.

The plasmoid spawns this script as a background daemon.
Communication is bidirectional via files:
  * State file (plasmoid -> daemon): JSON describing playback state.
  * Command file (daemon -> plasmoid): newline-separated commands
    (Play, Pause, PlayPause, Stop, Next, Previous).
  * Wake pipe (daemon -> plasmoid, the command file's name + ".wake"): one
    mark per command, so the plasmoid can sleep until there is one.

Each command line includes a unique sequence number so the plasmoid
can read the file again and only react to new commands.
"""
import json
import os
import re
import signal
import sys
import threading
import time
from pathlib import Path

# gi.repository is assembled at import time and ships no stubs on any of the
# machines this runs on: the names are real, the checker cannot see them,
# hence the targeted ignore on that one line.
import dbus
import dbus.mainloop.glib
import dbus.service
from gi.repository import Gio, GLib  # pyright: ignore[reportAttributeAccessIssue]

# The public MPRIS name: what `playerctl -l` and media controls list.
# Renamed from the inherited "advancedradio" to match the published id —
# scripts that matched the old substring need the new one.
BUS_NAME = "org.mpris.MediaPlayer2.onair"
# The command file must not grow unbounded — QML reads the whole file on every event.
CMD_FILE_MAX_BYTES = 8192
OBJ_PATH = "/org/mpris/MediaPlayer2"
ROOT_IF = "org.mpris.MediaPlayer2"
PLAYER_IF = "org.mpris.MediaPlayer2.Player"
PROP_IF = "org.freedesktop.DBus.Properties"


def next_seq(last: int, moments: bool) -> int:
    """The number the widget reads in front of a command.

    A moment, not a count, for the widget that asks for one (--ms-seq). It
    obeys a command once, by taking only numbers above the last it saw, and
    a bridge that started counting at one again handed it numbers it had
    already passed: every media-key press after a bridge restart was dropped
    in silence until the count caught up. A moment also dates the command,
    so one left behind in the file by a crashed session cannot be obeyed an
    hour later. Two commands inside the same millisecond still get their own
    number.

    Without the flag it counts 1, 2, 3 as it did up to 2026.39. That widget
    keeps the number in a 32-bit int, where a moment wraps and every line
    reads as new on every read: on the rig, even with a ten-second rule that
    2026.39 does not have, one Next walked through six stations. It keeps
    running between an update landing on disk and the next plasmashell
    start, and switching its media keys off and on in that window starts
    this file from disk.
    """
    if not moments:
        return last + 1
    return max(int(time.time() * 1000), last + 1)


def bridge_args(argv: list[str]) -> tuple[str, str, int, bool] | None:
    """state_file, cmd_file, host pid (0 = none) and whether the numbers are
    moments, from `mpris.py STATE CMD [HOST_PID] [--ms-seq]`. None when the
    two files are not there."""
    moments = "--ms-seq" in argv
    rest = [a for a in argv if a != "--ms-seq"]
    if len(rest) < 2:
        return None
    try:
        host_pid = int(rest[2]) if len(rest) > 2 else 0
    except ValueError:
        host_pid = 0
    return rest[0], rest[1], host_pid, moments


def wake_pipe(cmd_file: Path) -> int | None:
    """This end of the pipe the widget waits on, open for as long as the bridge lives.

    Open for reading as well: a mark then stays in the pipe until the widget
    reads next, and opening does not wait for the widget. The launcher makes
    the pipe. Without one the widget reads the command file once a second.
    """
    try:
        return os.open(f"{cmd_file}.wake", os.O_RDWR | os.O_NONBLOCK)
    except OSError as exc:
        print(f"[mpris] no wake pipe: {exc!r}", flush=True)
        return None


def shown_names(state: dict) -> dict[str, str]:
    """The title and album the desktop's player shows for this state.

    A name that is not there is left out. Both used to fall back to a single
    space, so with the radio stopped the bus said title ' ' and album ' '
    (read on the test rig on 2026-09-23) and a controller drew a blank line.
    """
    title = str(state.get("title") or state.get("station") or "")
    album = str(state.get("station") or "")
    names = {"xesam:title": title, "xesam:album": album}
    return {key: text for key, text in names.items() if text}


def position_asked(state: dict, playing_track: str, track_id: object, position: object) -> int | None:
    """Where a SetPosition call may move the episode, in microseconds.

    None when the call is to be left alone. The caller names the track it
    means, and a name that is not the playing track's is a call made for one
    that has ended since: obeyed, it moved the episode that came after. Past
    the end and below zero are nowhere, as MPRIS has it. The length counts
    only once it is known; it lands a beat after the episode starts.
    """
    if not state.get("canSeek") or str(track_id) != playing_track:
        return None
    pos = int(str(position))
    length_us = int(float(state.get("durationMs") or 0) * 1000)
    if pos < 0 or (length_us > 0 and pos > length_us):
        return None
    return pos


class MPRISBridge(dbus.service.Object):
    def __init__(self, bus_name, state_file: Path, cmd_file: Path, ms_seq: bool = False):
        super().__init__(bus_name, OBJ_PATH)
        self.state_file = state_file
        self.cmd_file = cmd_file
        self.wake_fd = wake_pipe(cmd_file)
        self.cmd_seq = 0
        self.ms_seq = ms_seq
        self._last_mtime_ns = -1
        self._lock = threading.Lock()
        self._state = {
            "status": "Stopped",
            "station": "",
            "artist": "",
            "title": "",
            "art": "",
            "volume": 0.75,
            "canGoNext": False,
            "canGoPrevious": False,
            "canPlay": False,
            "canPause": False,
            # The podcast half: real position/seek/rate for an episode,
            # all honestly absent for a live radio stream.
            "episode": False,
            "positionMs": 0,
            "durationMs": 0,
            "rate": 1.0,
            "canSeek": False,
        }
        self._track_seq = 0
        self._tracker_path = f"{OBJ_PATH}/Track/0"
        # Position is extrapolated from the last anchor the plasmoid wrote —
        # the state file cannot chase a moving needle four times a second.
        self._pos_anchor_ms = 0.0
        self._pos_anchor_mono = time.monotonic()

    def update_from_state_file(self):
        # mtime gate: this runs every 300 ms for the whole session — reading
        # and JSON-parsing an unchanged file that often is pointless work.
        try:
            mtime_ns = self.state_file.stat().st_mtime_ns
        except OSError:
            return
        if mtime_ns == self._last_mtime_ns:
            return
        try:
            new_state = json.loads(self.state_file.read_text())
        except (OSError, ValueError):
            # A read that raced the writer mid-truncate: do NOT consume the
            # mtime — the finished write can land within the same clock tick,
            # and committing here would make the poll skip it forever.
            return
        self._last_mtime_ns = mtime_ns

        changed_player = {}
        seeked_us = None
        with self._lock:
            # A position jump beyond what playback itself explains means a
            # seek happened — the spec's word for that is the Seeked signal,
            # never a PropertiesChanged on Position.
            if "positionMs" in new_state:
                expected = self._pos_anchor_ms
                if self._state.get("status") == "Playing":
                    expected += ((time.monotonic() - self._pos_anchor_mono)
                                 * 1000.0 * float(self._state.get("rate") or 1.0))
                new_pos = float(new_state.get("positionMs") or 0)
                if self._state.get("episode") and abs(new_pos - expected) > 1500:
                    seeked_us = int(new_pos * 1000)
                self._pos_anchor_ms = new_pos
                self._pos_anchor_mono = time.monotonic()
            for key, value in new_state.items():
                if self._state.get(key) != value:
                    self._state[key] = value
                    changed_player[key] = value
            if "title" in changed_player or "artist" in changed_player:
                # A new track gets a new mpris:trackid — clients that diff
                # Metadata by trackid would otherwise treat the whole session
                # as one long track. Digits only, so the path stays valid.
                self._track_seq += 1
                self._tracker_path = f"{OBJ_PATH}/Track/{self._track_seq}"

        if seeked_us is not None:
            self.Seeked(dbus.Int64(seeked_us))
        if not changed_player:
            return

        prop_changes = dbus.Dictionary({}, signature="sv")
        if "status" in changed_player:
            prop_changes["PlaybackStatus"] = dbus.String(self._state["status"], variant_level=1)
        if any(k in changed_player for k in ("station", "artist", "title", "art")):
            prop_changes["Metadata"] = dbus.Dictionary(self._build_metadata(), signature="sv", variant_level=1)
        if "volume" in changed_player:
            prop_changes["Volume"] = dbus.Double(float(self._state["volume"]), variant_level=1)
        if any(k in changed_player for k in ("canGoNext", "canGoPrevious", "canPlay", "canPause")):
            prop_changes["CanGoNext"] = dbus.Boolean(bool(self._state["canGoNext"]), variant_level=1)
            prop_changes["CanGoPrevious"] = dbus.Boolean(bool(self._state["canGoPrevious"]), variant_level=1)
            prop_changes["CanPlay"] = dbus.Boolean(bool(self._state["canPlay"]), variant_level=1)
            prop_changes["CanPause"] = dbus.Boolean(bool(self._state["canPause"]), variant_level=1)
        if "canSeek" in changed_player:
            prop_changes["CanSeek"] = dbus.Boolean(bool(self._state["canSeek"]), variant_level=1)
        if "rate" in changed_player:
            prop_changes["Rate"] = dbus.Double(float(self._state["rate"] or 1.0), variant_level=1)
        if "durationMs" in changed_player and "Metadata" not in prop_changes:
            # The duration lands a beat after the episode's title did —
            # without this the length never reaches an already-sent Metadata.
            prop_changes["Metadata"] = dbus.Dictionary(self._build_metadata(), signature="sv", variant_level=1)

        if prop_changes:
            self.PropertiesChanged(PLAYER_IF, prop_changes, dbus.Array([], signature="s"))

    def _build_metadata(self):
        meta = dbus.Dictionary({}, signature="sv")
        meta["mpris:trackid"] = dbus.ObjectPath(self._tracker_path, variant_level=1)
        for key, text in shown_names(self._state).items():
            meta[key] = dbus.String(text, variant_level=1)
        artist = self._state.get("artist") or ""
        if artist:
            meta["xesam:artist"] = dbus.Array([artist], signature="s", variant_level=1)
        art = self._state.get("art") or ""
        if art:
            meta["mpris:artUrl"] = dbus.String(art, variant_level=1)
        # Only an episode has an honest length; a live stream's would be a lie.
        duration_ms = float(self._state.get("durationMs") or 0)
        if self._state.get("episode") and duration_ms > 0:
            meta["mpris:length"] = dbus.Int64(int(duration_ms * 1000), variant_level=1)
        return meta

    def _position_us(self):
        # Extrapolated from the last anchor: the plasmoid stamps position on
        # every state write and on every jump, and between those playback
        # advances at the declared rate — nothing else moves the needle.
        pos = float(self._state.get("positionMs") or self._pos_anchor_ms or 0)
        if self._state.get("status") == "Playing" and self._state.get("episode"):
            pos = self._pos_anchor_ms + ((time.monotonic() - self._pos_anchor_mono)
                                         * 1000.0 * float(self._state.get("rate") or 1.0))
        duration_ms = float(self._state.get("durationMs") or 0)
        if duration_ms > 0:
            pos = min(pos, duration_ms)
        return int(max(0.0, pos) * 1000)

    def _emit_command(self, cmd: str):
        with self._lock:
            self.cmd_seq = next_seq(self.cmd_seq, self.ms_seq)
            line = f"{self.cmd_seq}\t{cmd}\n"
        print(f"[mpris] cmd #{self.cmd_seq}: {cmd}", flush=True)
        try:
            # Rotation: if the file has grown past the limit, start fresh —
            # seq numbers keep increasing, so the QML filter won't replay old commands.
            mode = "a"
            try:
                if self.cmd_file.stat().st_size > CMD_FILE_MAX_BYTES:
                    mode = "w"
            except OSError:
                pass
            with open(self.cmd_file, mode, encoding="utf-8") as f:
                f.write(line)
                f.flush()
            if self.wake_fd is not None:
                os.write(self.wake_fd, b"\n")
        except OSError as exc:
            print(f"[mpris] write error: {exc!r}", flush=True)

    def _who(self, sender) -> str:
        """The caller, named. A speaker's own pause and a listener's keypress
        arrive the same way (kded's media-key service forwards both), and a
        radio that stopped by itself used to read exactly like one that was
        told to. On 2026-09-22 a stop at 06:01 could not be explained at all
        because nothing wrote down who asked."""
        if not sender:
            return "?"
        try:
            bus = dbus.SessionBus()
            pid = int(dbus.Interface(
                bus.get_object("org.freedesktop.DBus", "/org/freedesktop/DBus"),
                "org.freedesktop.DBus").GetConnectionUnixProcessID(sender))
            cmd = Path(f"/proc/{pid}/cmdline").read_bytes().replace(b"\0", b" ").decode(errors="replace")
            return f"pid {pid} {cmd.strip()[:80]}"
        except Exception as exc:          # naming the caller must never break a command
            return f"{sender} ({exc!r})"

    @dbus.service.method(ROOT_IF)
    def Raise(self):
        return None

    @dbus.service.method(ROOT_IF)
    def Quit(self):
        return None

    @dbus.service.method(PLAYER_IF, sender_keyword="sender")
    def Play(self, sender=None):
        print(f"[mpris] Play() called by {self._who(sender)}", flush=True)
        self._emit_command("Play")

    @dbus.service.method(PLAYER_IF, sender_keyword="sender")
    def Pause(self, sender=None):
        print(f"[mpris] Pause() called by {self._who(sender)}", flush=True)
        self._emit_command("Pause")

    @dbus.service.method(PLAYER_IF, sender_keyword="sender")
    def PlayPause(self, sender=None):
        print(f"[mpris] PlayPause() called by {self._who(sender)}", flush=True)
        self._emit_command("PlayPause")

    @dbus.service.method(PLAYER_IF, sender_keyword="sender")
    def Stop(self, sender=None):
        print(f"[mpris] Stop() called by {self._who(sender)}", flush=True)
        self._emit_command("Stop")

    @dbus.service.method(PLAYER_IF, sender_keyword="sender")
    def Next(self, sender=None):
        print(f"[mpris] Next() called by {self._who(sender)}", flush=True)
        self._emit_command("Next")

    @dbus.service.method(PLAYER_IF, sender_keyword="sender")
    def Previous(self, sender=None):
        print(f"[mpris] Previous() called by {self._who(sender)}", flush=True)
        self._emit_command("Previous")

    @dbus.service.method(PLAYER_IF, in_signature="x")
    def Seek(self, offset):
        # Honest only for an episode — a live stream has nowhere to seek.
        if self._state.get("canSeek"):
            self._emit_command(f"Seek {int(offset)}")

    @dbus.service.method(PLAYER_IF, in_signature="ox")
    def SetPosition(self, track_id, position):
        pos = position_asked(self._state, self._tracker_path, track_id, position)
        if pos is not None:
            self._emit_command(f"SetPos {pos}")

    @dbus.service.method(PLAYER_IF, in_signature="s")
    def OpenUri(self, uri):
        return None

    @dbus.service.method(PROP_IF, in_signature="ss", out_signature="v")
    def Get(self, interface_name, property_name):
        return self._get_prop(interface_name, property_name)

    @dbus.service.method(PROP_IF, in_signature="s", out_signature="a{sv}")
    def GetAll(self, interface_name):
        with self._lock:
            if interface_name == ROOT_IF:
                return self._root_props()
            if interface_name == PLAYER_IF:
                return self._player_props()
        return {}

    @dbus.service.method(PROP_IF, in_signature="ssv")
    def Set(self, interface_name, property_name, value):
        if interface_name != PLAYER_IF:
            return
        if property_name == "Volume":
            try:
                vol = max(0.0, min(1.0, float(value)))
            except (TypeError, ValueError):
                return
            self._emit_command(f"Volume {vol:.3f}")
        elif property_name == "Rate":
            # Applied through the plasmoid's own clamp and per-show memory —
            # and only to an episode: rate-shifting live radio is refused.
            try:
                rate = float(value)
            except (TypeError, ValueError):
                return
            if self._state.get("episode") and 0.5 <= rate <= 3.0:
                self._emit_command(f"Rate {rate:.2f}")

    @dbus.service.signal(PROP_IF, signature="sa{sv}as")
    def PropertiesChanged(self, interface_name, changed_props, invalidated_props):
        pass

    @dbus.service.signal(PLAYER_IF, signature="x")
    def Seeked(self, position):
        pass

    def _root_props(self):
        return dbus.Dictionary({
            "CanQuit": dbus.Boolean(False, variant_level=1),
            "CanRaise": dbus.Boolean(False, variant_level=1),
            "HasTrackList": dbus.Boolean(False, variant_level=1),
            "Identity": dbus.String("On Air", variant_level=1),
            # Icon lookup hint for media controls. Plasma 6 generates no
            # .desktop file for plasmoids, so this is a soft reference either
            # way — kept aligned with the published package id.
            "DesktopEntry": dbus.String("plasma-applet-io.github.mendior.onair", variant_level=1),
            "SupportedUriSchemes": dbus.Array([], signature="s", variant_level=1),
            "SupportedMimeTypes": dbus.Array([], signature="s", variant_level=1),
        }, signature="sv")

    def _player_props(self):
        return dbus.Dictionary({
            "PlaybackStatus": dbus.String(self._state.get("status", "Stopped"), variant_level=1),
            "LoopStatus": dbus.String("None", variant_level=1),
            "Rate": dbus.Double(float(self._state.get("rate") or 1.0), variant_level=1),
            "Shuffle": dbus.Boolean(False, variant_level=1),
            "Metadata": dbus.Dictionary(self._build_metadata(), signature="sv", variant_level=1),
            "Volume": dbus.Double(float(self._state.get("volume", 0.75)), variant_level=1),
            "Position": dbus.Int64(self._position_us(), variant_level=1),
            # The plasmoid's own clamp: 0.5x to 3x, episodes only.
            "MinimumRate": dbus.Double(0.5, variant_level=1),
            "MaximumRate": dbus.Double(3.0, variant_level=1),
            "CanGoNext": dbus.Boolean(bool(self._state.get("canGoNext", False)), variant_level=1),
            "CanGoPrevious": dbus.Boolean(bool(self._state.get("canGoPrevious", False)), variant_level=1),
            "CanPlay": dbus.Boolean(bool(self._state.get("canPlay", False)), variant_level=1),
            # True while a station plays even with no timeshift buffer to
            # pause into (main.qml sets it). On live radio the widget takes
            # Pause as a stop, which is what issue #13 asked for, and in the
            # MPRIS spec CanPause false means Pause and PlayPause are not to
            # be used at all.
            "CanPause": dbus.Boolean(bool(self._state.get("canPause", False)), variant_level=1),
            "CanSeek": dbus.Boolean(bool(self._state.get("canSeek", False)), variant_level=1),
            "CanControl": dbus.Boolean(True, variant_level=1),
        }, signature="sv")

    def _get_prop(self, interface_name, property_name):
        with self._lock:
            if interface_name == ROOT_IF:
                props = self._root_props()
            elif interface_name == PLAYER_IF:
                props = self._player_props()
            else:
                props = {}
        if property_name in props:
            return props[property_name]
        # Spec-correct error reply: a None return is not marshallable as a
        # variant, so clients saw a generic failure instead of the real cause.
        raise dbus.exceptions.DBusException(
            f"Unknown property {interface_name}.{property_name}",
            name="org.freedesktop.DBus.Error.UnknownProperty")


def main():
    args = bridge_args(sys.argv[1:])
    if args is None:
        sys.exit("Usage: mpris.py <state_file> <cmd_file> [host_pid] [--ms-seq]")
    state_path, cmd_path, host_pid, ms_seq = Path(args[0]), Path(args[1]), args[2], args[3]

    cmd_path.parent.mkdir(parents=True, exist_ok=True)
    cmd_path.write_text("")

    print(f"[mpris] starting state={state_path} cmd={cmd_path} "
          f"numbers={'moments' if ms_seq else 'counter'}", flush=True)
    dbus.mainloop.glib.DBusGMainLoop(set_as_default=True)
    bus = dbus.SessionBus()
    print("[mpris] got session bus", flush=True)
    # Unique bus name per instance (MPRIS allows the .instanceN suffix) —
    # two plasmoid instances no longer fight over the same name.
    instance_id = re.sub(r"\D", "", state_path.stem) or str(os.getpid())
    bus_name_str = f"{BUS_NAME}.instance{instance_id}"
    try:
        bus_name = dbus.service.BusName(
            bus_name_str,
            bus,
            do_not_queue=True,
            replace_existing=True,
        )
        print(f"[mpris] acquired bus name {bus_name_str}", flush=True)
    except dbus.DBusException as exc:
        sys.exit(f"Failed to acquire MPRIS bus name: {exc}")

    bridge = MPRISBridge(bus_name, state_path, cmd_path, ms_seq)
    print("[mpris] bridge initialised", flush=True)
    loop = GLib.MainLoop()

    def poll_state():
        try:
            bridge.update_from_state_file()
        except Exception as exc:
            print(f"[mpris] poll error: {exc!r}", flush=True)
        return True

    # The state file is WATCHED, not polled. The old 300 ms tick woke this
    # process 3.3 times a second for the whole session — silent on a desktop,
    # but on a laptop those are wakeups the CPU cannot sleep through, and the
    # widget spends most of its life with nothing playing. The file lives in
    # XDG_RUNTIME_DIR (tmpfs), where inotify is exact.
    #
    # The slow tick stays as the safety net, not the mechanism: a monitor can
    # miss an event if the writer replaces the file rather than writing into
    # it, and a missed state change would leave the desktop's media controls
    # showing yesterday's track. Two seconds is invisible to a human and is
    # 6.6x fewer wakeups than the old poll even in the worst case.
    monitor = None
    try:
        gfile = Gio.File.new_for_path(str(state_path))
        monitor = gfile.monitor_file(Gio.FileMonitorFlags.NONE, None)
        monitor.connect("changed", lambda *_: poll_state())
        print("[mpris] watching the state file (no polling)", flush=True)
    except Exception as exc:
        print(f"[mpris] file monitor unavailable, polling instead: {exc!r}", flush=True)

    GLib.timeout_add_seconds(2 if monitor is not None else 1, poll_state)

    # Self-termination watchdog: if the hosting process (plasmashell /
    # plasmoidviewer) is gone, there is nobody left to serve — exit cleanly
    # and remove our files instead of polling as an orphan until next login.
    # (A normal restart replaces us via the launcher anyway; this covers the
    # crash path, where no teardown ever runs.)
    if host_pid > 1:
        def watch_host():
            try:
                os.kill(host_pid, 0)
            except ProcessLookupError:
                print(f"[mpris] host pid {host_pid} is gone — exiting", flush=True)
                for p in (state_path, cmd_path, Path(f"{cmd_path}.wake")):
                    try:
                        p.unlink()
                    except OSError:
                        pass
                loop.quit()
                return False
            except PermissionError:
                pass  # exists but owned elsewhere (pid reuse) — treat as alive
            return True

        GLib.timeout_add_seconds(5, watch_host)

    print("[mpris] entering main loop", flush=True)

    def handle_signal(signum, frame):
        loop.quit()

    for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, handle_signal)

    try:
        loop.run()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
