# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
#
# The loopback tap of the Ogg relay: serves the growing buffer file to the
# player, one client at a time, raw bytes. The first tap remuxed
# through ffmpeg, and a station whose upstream drops the connection writes
# a fresh Ogg chain into the file on every reconnect; the remuxer died at
# each boundary and the listener heard "plays, goes quiet, plays" (Lapfox,
# measured live 2026-08-05). The same station then ran eight minutes on
# the untouched bytes. Qt's FFmpeg backend needs a fresh decoder at a new
# FLAC identification page, even when the sample rate and bit depth match.
import fcntl
import os
import socket
import subprocess
import sys
import termios
import time
from collections.abc import Iterator
from contextlib import suppress
from typing import BinaryIO

from flactap import ChainReader

buf_path, port_file = sys.argv[1], sys.argv[2]
# "hls-live": nobody can go back in this buffer, so what the player has been
# sent leaves the disk.
forgets = sys.argv[3:4] == ["hls-live"]
hls = forgets or sys.argv[3:4] == ["hls"]
options = sys.argv[4 if hls else 3:]
writer_cfg = options[1] if len(options) == 2 and options[0] == "--writer-config" else ""

# A head start before the first byte, the same trick Icecast plays on its
# own clients (burst-on-connect) and for the same reason. The first tap
# began sending the moment the buffer file appeared, which handed the
# player the live edge with no cushion at all: every time it caught up it
# waited on the network for the next packet. A listener reported the
# result exactly — a 1.5 Mbps FLAC station stuttering for its first ten
# seconds, then settling. The player's own buffer is counted in BYTES,
# so the same 64 KiB holds 0.35 s of that FLAC and 4 s of a 128 kbps
# stream: the fat ones run dry first, which is why only they stuttered.
# Whichever arrives first — enough bytes for a fat stream, or the clock
# for a thin one, where a byte target would mean a half-minute wait. The
# clock is deliberately short: a 128 kbps stream never starved in the
# first place, so making its listener wait for a cushion it does not need
# would be a fresh bug. A fat stream reaches the byte target well inside
# it anyway (measured on a 1 Mbps FLAC: 0.8 s, thanks to the burst
# Icecast itself sends on connect).
LEAD_BYTES = 512 * 1024
LEAD_SEC = 1.5
# ...but the clock was releasing the fat streams too, which is the whole
# reason they were given a byte target in the first place. Measured on
# the two stations the reporter named (2026-08-11): frequence3gold.flac
# arrives at 1181 kbps and radioparadise flacm at 749 kbps, so the byte
# target needs 3.6 s and 5.6 s of collecting — the 1.5 s clock always won
# first, and they started with a fifth of the intended cushion. The
# burst-on-connect the old comment counted on is not there on these two.
# So the clock now releases only a stream thin enough never to have
# starved; a fat one collects until the byte target or the cap, whichever
# comes first. The cap keeps a stalled source from holding a listener
# forever, and five seconds of silence before a lossless station is a
# fair trade against the micro-cuts they reported through its first ten.
FAT_RATE = 50 * 1024
MAX_LEAD_SEC = 5.0
# At 3.57 Mbit/s the player fell silent during a 1.5 s delivery gap.
# Measure playable seconds on fast FLAC once the first 512 KiB arrive.
FLAC_BUFFER_BPS = 3_000_000
FLAC_AUDIO_SEC = 2.5
FLAC_START_LIMIT = 3.0
# If collecting the first 512 KiB already took two seconds, only extend
# the wait for rates where that buffer holds less than 0.7 s of sound.
MID_FLAC_START_LIMIT = 2.0
LATE_FLAC_BPS = 6_000_000
# A corrupt file can contain thousands of empty pages before any audio.
FLAC_PROBE_PAGES = 1024
# A Vorbis or Opus header says on the first page that the stream is thin, so
# the clock above has nothing to protect. FFmpeg still holds the newest page
# back, and a station with one-second pages sends nothing more for a second:
# released at once, its first second runs dry before the next is in. So the
# first audio waits this long for what follows, and a burst longer than any
# such page goes at once.
LOSSY_WAIT_SEC = 0.3
LOSSY_BURST_SEC = 1.2
# The direct road gives a station this long for its first byte.
FIRST_BYTE_SEC = 15.0
# The wait between "the file has nothing new" and the next look. At 200 ms
# this was itself a stall the player could hear once its own buffer ran
# thin; the read costs nothing when the answer is empty.
IDLE_SLEEP = 0.05

# The start of a buffer stays on the disk: the loudness reading and the
# broadcast's clock open the file from there. The rest goes a piece at a time.
KEPT_START = 8 * 1024 * 1024
HEARD_PIECE = 4 * 1024 * 1024

# The kernel picks the port. The first tap took a number derived from the
# widget's global exec counter — which every metadata poll advances, so the
# 180-slot range recycled within minutes and a collision meant this bind
# died silently while the shell reported the OTHER listener as ours. An
# ephemeral bind cannot collide, and writing the number down only after
# listen() makes the file's existence the real "you may connect now".
tap_started = time.monotonic()
srv = socket.socket()
try:
    srv.bind(("127.0.0.1", 0))
    srv.listen(1)
except OSError:
    sys.exit(1)
chain_file = port_file + ".next"


def _publish(path: str, text: str) -> None:
    with open(path + ".tmp", "w", encoding="ascii") as f:
        f.write(text)
    os.replace(path + ".tmp", path)


def _clear_chain() -> None:
    with suppress(FileNotFoundError):
        os.unlink(chain_file)


def _note_empty() -> None:
    """Tell the widget that this body ends with nothing in it. A tap that only
    closed was built again and again, two minutes before the direct road."""
    with suppress(OSError):
        _publish(chain_file, "[General]\nempty=1\n")


_clear_chain()
_publish(port_file, str(srv.getsockname()[1]))
# The one seat is the player's. If nobody sits down (the arm was torn
# down before its ack landed), leave instead of holding the port forever.
srv.settimeout(60.0)
try:
    conn, _ = srv.accept()
except (TimeoutError, OSError):
    sys.exit(0)
if hls:
    srv.close()
# A frozen client would park sendall for good; the stop road only reaps
# by deleting the buffer, which a blocked writer never notices.
conn.settimeout(600.0)


def _page_times(stream: BinaryIO, size: int, serial: bytes) -> Iterator[tuple[int, int, int]]:
    """End offset, sample position and number of packets finished on each complete page."""
    sequence = 1
    while stream.tell() + 27 <= size:
        page = stream.read(27)
        if (len(page) != 27 or page[:5] != b"OggS\x00" or page[14:18] != serial
                or int.from_bytes(page[18:22], "little") != sequence):
            return
        sequence += 1
        lacing = stream.read(page[26])
        if len(lacing) != page[26] or stream.seek(sum(lacing), os.SEEK_CUR) > size:
            return
        sample = int.from_bytes(page[6:14], "little", signed=True)
        yield stream.tell(), sample, len(lacing) - lacing.count(255)


def _flac_rate(head: bytes) -> int:
    if (len(head) != 79 or head[:6] != b"OggS\x00\x02" or head[26:35] != b"\x01\x33\x7fFLAC\x01\x00"
            or head[37:45] != b"fLaC\x00\x00\x00\x22"):
        return 0
    return int.from_bytes(head[55:58], "big") >> 4


def _lossy_audio(path: str, size: int) -> float | None:
    """Seconds of Vorbis or Opus on the buffer's whole pages, -1 while it holds no
    audio page yet. None for anything else: that keeps the byte and clock limits."""
    with open(path, "rb") as stream:
        head = stream.read(58)
        if head[:6] != b"OggS\x00\x02":
            return None
        if head[26:37] == b"\x01\x13OpusHead\x01" and head[46:47] == b"\x00" and head[37] in (1, 2):
            # The mapping-family-zero header ends at byte 47. Opus positions
            # always count at 48 kHz, regardless of the input rate. A packet
            # holds 120 ms at most.
            stream.seek(47)
            rate, longest = 48_000, 5760
        elif head[26:39] == b"\x01\x1e\x01vorbis\x00\x00\x00\x00":
            rate, longest = int.from_bytes(head[40:44], "little"), 8192
        else:
            return None
        # The first page may start at any place in the broadcast. A jump beyond
        # what its packets can hold proves nothing from there on.
        first = previous = 0
        for _, sample, packets in _page_times(stream, size, head[14:18]):
            if sample <= 0:
                continue
            if not first:
                first = sample
            elif not 0 < sample - previous <= packets * longest:
                break
            previous = sample
        return (previous - first) / rate if first and rate else -1.0


def _burst_lead(path: str, size: int, flac_seconds: float) -> bool | None:
    """True if ready, False for a short FLAC burst, None for the ordinary byte and clock limits."""
    with open(path, "rb") as stream:
        head = stream.read(58)
        if head[:6] != b"OggS\x00\x02":
            return None
        head += stream.read(21)
        rate = _flac_rate(head)
        block = int.from_bytes(head[45:47], "big")
        if not rate or block < 16 or head[45:47] != head[47:49]:
            return None
        # With a fixed FLAC block size, every complete audio packet holds a
        # block except possibly the last. A jump in the station's timestamps
        # cannot stand in for packets that have never arrived.
        samples_held = -block
        previous = 0
        for i, (_, sample, packets) in enumerate(_page_times(stream, size, head[14:18])):
            if i >= FLAC_PROBE_PAGES:
                break
            if sample <= 0:
                continue
            if sample <= previous:
                return False
            samples_held += min(sample - previous, packets * block)
            if samples_held >= rate * flac_seconds:
                return True
            previous = sample
        return False


def _missing_flac_seconds(path: str, size: int, threshold_bps: int) -> float:
    """Seconds of head start missing from a measured high-rate FLAC capture."""
    with open(path, "rb") as stream:
        # The muxer's first page holds the FLAC mapping header and STREAMINFO.
        head = stream.read(79)
        rate = _flac_rate(head)
        if not rate:
            return 0.0
        first = None
        bytes_per_second = 0.0
        length = 0
        for page_num, (end, sample, _) in enumerate(_page_times(stream, size, head[14:18])):
            if page_num >= FLAC_PROBE_PAGES:
                return 0.0
            if sample <= 0:
                continue
            if first is None:
                first = (end, sample)
                continue
            length = sample - first[1]
            if length <= 0 or length >= rate * FLAC_AUDIO_SEC:
                return 0.0
            if end <= LEAD_BYTES:
                bytes_per_second = (end - first[0]) * rate / length
        if bytes_per_second * 8 >= threshold_bps:
            return FLAC_AUDIO_SEC - length / rate
        return 0.0


def _starved_flac(path: str, size: int) -> bool:
    """Even at the largest block size, is there less than a quarter second?"""
    with open(path, "rb") as stream:
        head = stream.read(79)
        rate = _flac_rate(head)
        block = int.from_bytes(head[47:49], "big")
        if not rate or block < 16:
            return False
        end = len(head)
        samples = 0
        for page_end, sample, packets in _page_times(stream, size, head[14:18]):
            end = page_end
            if sample > 0:
                # The first timestamp can be hours into a song. Only count
                # packets that are actually present in this connection.
                samples += packets * block
                if samples * 4 >= rate:
                    return False
        # A partial page or a new chain needs the normal reader.
        return end == size


def _give_back(start: int, end: int) -> bool:
    """Take these bytes of the buffer off the disk. The file keeps its size."""
    try:
        return not subprocess.run(["fallocate", "--punch-hole", "--offset", str(start), "--length", str(end - start), buf_path],
                                  stdin=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=2).returncode
    except (OSError, subprocess.SubprocessError):
        return False


def _send_parkable(sock: socket.socket, chunk: bytes) -> bool:
    """Keep a paused reader's byte offset as long as its buffer exists."""
    rest = memoryview(chunk)
    while rest:
        try:
            n = sock.send(rest)
        except TimeoutError:
            if not os.path.exists(buf_path):
                return False
            continue
        if n == 0:
            return False
        rest = rest[n:]
    return True


_OK = (b"HTTP/1.0 200 OK\r\nContent-Type: application/octet-stream\r\n"
       b"Cache-Control: no-cache\r\n\r\n")
_CHUNKED = (b"HTTP/1.1 200 OK\r\nContent-Type: application/octet-stream\r\n"
            b"Transfer-Encoding: chunked\r\nConnection: close\r\nCache-Control: no-cache\r\n\r\n")


def _request(sock: socket.socket) -> tuple[bytes, bool]:
    request = bytearray()
    deadline = time.monotonic() + 2
    while len(request) < 8192 and time.monotonic() < deadline:
        part = sock.recv(4096)
        if not part:
            break
        request.extend(part)
        if b"\r\n\r\n" in request:
            fields = request.partition(b"\r\n")[0].split()
            if len(fields) == 3 and fields[0] == b"GET":
                return bytes(fields[1]), fields[2] == b"HTTP/1.1"
            break
    return b"", False


def _heard_out(sock: socket.socket) -> bool:
    """Nothing more has to reach this player: it has acknowledged every byte, or
    it has gone. A reset leaves the queue at its old size, so ask for that too."""
    try:
        if sock.getsockopt(socket.SOL_SOCKET, socket.SO_ERROR):
            return True
        return not int.from_bytes(fcntl.ioctl(sock, termios.TIOCOUTQ, bytes(4)), sys.byteorder)
    except OSError:
        return True  # closed already


def _finish(sock: socket.socket) -> None:
    """End the body and keep the socket. The kernel gives a closed one a few
    minutes and then drops what is still queued, and a paused player reads
    nothing: a FLAC song paused near its end came back seconds short."""
    with suppress(OSError):
        sock.shutdown(socket.SHUT_WR)


def _next_player(chain: int, last: socket.socket) -> tuple[socket.socket, bool] | None:
    target = f"/?chain={chain}".encode()
    _finish(last)
    srv.settimeout(0.5)
    while os.path.exists(buf_path):
        if _heard_out(last):
            last.close()
        try:
            client, _ = srv.accept()
        except TimeoutError:
            continue
        try:
            client.settimeout(1.0)
            path, chunked = _request(client)
            if path == target and os.path.exists(buf_path):
                client.sendall(_CHUNKED if chunked else _OK)
                last.close()  # a player that asks for the next song is done with this one
                return client, chunked
            client.sendall(b"HTTP/1.0 404 Not Found\r\nContent-Length: 0\r\n\r\n")
        except OSError:
            # A rejected or abandoned request does not take the waiting chain.
            pass
        client.close()
    return None


def serve(sock: socket.socket) -> bool:
    """Stream the buffer to the player until one of them goes away. True when the
    body ended without a byte and the widget has been told."""
    path, chunked = _request(sock)
    if not path:
        return False
    sock.sendall(_CHUNKED if chunked else _OK)
    # The writer creates the file a beat after this tap launches — wait
    # for it, but not forever: a writer that never wrote has failed, and
    # the engine handles a tap that closes. Holding the headers back
    # until the file exists was tried and dropped: the backend sits
    # through an empty body just as patiently (measured against a writer
    # made five seconds late — same time to sound either way), so the
    # change bought nothing and only moved a proven behaviour.
    waited = 0.0
    while not os.path.exists(buf_path):
        time.sleep(0.05)
        waited += 0.05
        if waited > FIRST_BYTE_SEC:
            _note_empty()
            return True
    # Let the writer get ahead before the player hears anything (see the
    # constants). A buffer that vanishes mid-wait is a torn-down arm: the
    # open below fails and the caller's handler ends this tap.
    lead = 0.0
    last_growth = 0.0
    checked = 0
    thin = False
    heard_at = 0.0
    flac_until = tap_started + FLAC_START_LIMIT
    # The HLS writer reads ahead itself. Forward the first packets immediately.
    while not hls and lead < MAX_LEAD_SEC:
        try:
            have = os.path.getsize(buf_path)
        except OSError:
            break
        if have > checked:
            last_growth = lead
        lossy = _lossy_audio(buf_path, have)
        if lossy is not None and lossy >= 0:
            heard_at = heard_at or time.monotonic()
            if lossy >= LOSSY_BURST_SEC or time.monotonic() - heard_at >= LOSSY_WAIT_SEC:
                break
            time.sleep(0.05)
            lead += 0.05
            continue
        if have >= LEAD_BYTES:
            now = time.monotonic()
            if now >= flac_until:
                break
            if have != checked:
                late_start = checked < LEAD_BYTES and now - tap_started >= MID_FLAC_START_LIMIT
                missing = _missing_flac_seconds(buf_path, have, LATE_FLAC_BPS if late_start else FLAC_BUFFER_BPS)
                if not missing:
                    break
                # Wait at most one wall-clock second per missing second of audio.
                flac_until = min(flac_until, now + missing)
                checked = have
        # One late FLAC page can look like a thin station under the wall
        # clock while holding less than a second of music. Once the short
        # clock has elapsed, let it go as soon as it has a playable lead.
        if not thin and lead >= LEAD_SEC and have / max(lead, 0.1) < FAT_RATE:
            thin = True
            checked = -1
        if have != checked:
            ready = _burst_lead(buf_path, have, FLAC_AUDIO_SEC if thin else MAX_LEAD_SEC)
            if ready or (thin and ready is None):
                break
            checked = have
        # A lossy header means the first audio is about to land, and into an
        # empty file it can land together with its header.
        pace = 0.1 if lossy is None and have else 0.05
        time.sleep(pace)
        lead += pace
    # Four frames followed by a silent connection left Qt waiting for
    # more data with the player already marked as playing. End the empty
    # response while the widget can still reconnect the live station.
    if writer_cfg and lead >= MAX_LEAD_SEC and os.path.exists(writer_cfg):
        size = os.path.getsize(buf_path)
        # A late burst can straddle the deadline. Give a recovering writer
        # the rest of the short lead, without delaying a silent connection.
        if size > checked:
            last_growth = lead
        while size < LEAD_BYTES and _starved_flac(buf_path, size):
            if lead - last_growth >= LEAD_SEC:
                if chunked:
                    sock.sendall(b"0\r\n\r\n")
                return False
            time.sleep(0.1)
            lead += 0.1
            if not os.path.exists(writer_cfg):
                break
            size = os.path.getsize(buf_path)
    idle = 0.0
    sent = 0
    gone = KEPT_START if forgets else -1  # how far the file is empty, -1 for one that stays whole
    parkable = hls or buf_path.endswith(".ogg")
    if parkable:
        sock.settimeout(1.0)  # wake only to check a blocked, paused reader's buffer
    with open(buf_path, "rb") as f:
        reader = ChainReader(not hls)
        chain = 0
        pending = False
        writer_done = False
        while True:
            chunk, changed = reader.read(f)
            if reader.page is None and srv.fileno() >= 0:
                srv.close()  # an ordinary single-client tap has no successor
            if chunk:
                body = f"{len(chunk):x}\r\n".encode() + chunk + b"\r\n" if chunked else chunk
                if parkable:
                    if not _send_parkable(sock, body):
                        return False
                else:
                    sock.sendall(body)
                sent += len(chunk)
                if 0 <= gone <= sent - HEARD_PIECE:
                    gone = sent if _give_back(gone, sent) else -1
                if pending:
                    _clear_chain()
                    pending = False
                idle = 0.0
            if changed:
                # Publish before EOF: Qt can check the marker synchronously
                # when it finishes draining its old decoder's audio.
                chain += 1
                marker = f"[General]\nchain={chain}\n"
                if reader.elapsed_ms is not None:
                    marker += f"elapsedMs={reader.elapsed_ms}\n"
                _publish(chain_file, marker)
                if chunked:
                    _send_parkable(sock, b"0\r\n\r\n")
                client = _next_player(chain, sock)
                if client is None:
                    return False
                sock, chunked = client
                pending = True
                continue
            if chunk:
                continue
            if writer_done:
                # This read took place after the writer closed its output
                # and removed the config. A partial final header is an error.
                if chunked and f.tell() == os.fstat(f.fileno()).st_size:
                    _send_parkable(sock, b"0\r\n\r\n")
                break
            time.sleep(IDLE_SLEEP)
            idle += IDLE_SLEEP
            try:
                os.stat(buf_path)
            except FileNotFoundError:
                return False         # the stop road took the buffer
            # Vorbis and Opus need EOF too. Only FLAC tracks page boundaries.
            if writer_cfg and sent and not os.path.exists(writer_cfg):
                # More bytes might have arrived after the empty read above.
                # Drain them before telling the decoder its last body is complete.
                writer_done = True
                continue
            # A body that never began is not a body worth waiting on: a
            # writer that dies at birth (a container ffmpeg refuses to
            # mux, issue #11) leaves a zero-byte file behind, and the
            # player sat on 200-OK headers with no bytes for as long as
            # the idle cap allowed — silence with a playing icon. Ten
            # seconds is far past any lead-in; close instead, so the
            # player gets an honest end and the engine's recovery wakes.
            if sent == 0 and idle > 10.0:
                _note_empty()
                return True          # writer never wrote a byte
            if idle > 900.0:
                break                # writer long dead, nobody re-armed
    # No song follows this one, but its player may still have it to hear.
    srv.close()
    _finish(sock)
    while os.path.exists(buf_path) and not _heard_out(sock):
        time.sleep(0.5)
    return False


empty = False
try:
    empty = serve(conn)
except (BrokenPipeError, ConnectionResetError, TimeoutError, OSError):
    pass
finally:
    srv.close()
    if not empty:
        _clear_chain()
