# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""Speech-only broadcast edges may be removed from a separate listening copy."""

import hashlib
import importlib
import io
import json
import os
import shutil
import signal
import subprocess
import sys
import time
from array import array
from pathlib import Path
from types import SimpleNamespace

import pytest

UI = Path(__file__).resolve().parents[1] / "package/contents/ui"
sys.path.insert(0, str(UI))
needs_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg is not installed")


@needs_ffmpeg
def test_terminating_a_trim_stops_the_encoder_and_leaves_no_partial_copy(tmp_path):
    real_ffmpeg = shutil.which("ffmpeg")
    assert real_ffmpeg
    source = tmp_path / "original.mp3"
    subprocess.run([real_ffmpeg, "-v", "error", "-f", "lavfi", "-i", "sine=duration=12", str(source)], check=True)
    original = source.read_bytes()
    wrapper = tmp_path / "ffmpeg"
    pidfile = tmp_path / "pid"
    wrapper.write_text(f"""#!{sys.executable}
import os, sys
from pathlib import Path
args = sys.argv[1:]
if '-af' in args:
    Path({str(pidfile)!r}).write_text(str(os.getpid()))
    args.insert(args.index('-i'), '-re')
os.execv({real_ffmpeg!r}, [{real_ffmpeg!r}, *args])
""")
    wrapper.chmod(0o700)
    script = """
import hashlib, sys
from pathlib import Path
import speechtrim as s
p = Path(sys.argv[1]); s.tool_dir = lambda:p.parent
model = b'test'; (p.parent/'yamnet.tflite').write_bytes(model)
s.MODEL_HASH = hashlib.sha256(model).hexdigest()
s._boundaries = lambda *args: (1, 1)
s.clean(p)
"""
    job = subprocess.Popen([sys.executable, "-c", script, str(source)],
                           env={**os.environ, "PYTHONPATH": str(UI), "PATH": str(tmp_path) + os.pathsep + os.environ["PATH"]})
    encoder = 0
    try:
        for _ in range(150):
            if pidfile.exists() and pidfile.read_text():
                encoder = int(pidfile.read_text())
                break
            time.sleep(.02)
        assert encoder > 0, "the export never started"
        job.kill()
        job.wait(timeout=3)
        stat = Path(f"/proc/{encoder}/stat")

        def ended() -> bool:
            try:
                return stat.read_text().split()[2] == "Z"
            except (FileNotFoundError, ProcessLookupError):
                # Gone between two looks: asked first whether the file is
                # there, the read then failed on a busy machine.
                return True

        for _ in range(60):
            if ended():
                break
            time.sleep(.02)
        else:
            pytest.fail("the FLAC encoder outlived its Plasma job")
        assert not list(tmp_path.glob(".onair-trim-*"))
        assert not list(tmp_path.glob("*.flac"))
        assert source.read_bytes() == original
    finally:
        job.kill()
        job.wait()
        if encoder and Path(f"/proc/{encoder}").exists():
            os.kill(encoder, signal.SIGKILL)


def test_unavailable_trim_keeps_the_saved_original(tmp_path, monkeypatch):
    trim = importlib.import_module("speechtrim")
    path = tmp_path / "Radio - Song.mp3"
    path.write_bytes(b"unaltered broadcast")
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "empty"))
    assert trim.main(["process", str(path)]) == {"result": "saved", "name": path.name,
                                                "trim": "unavailable"}
    assert path.read_bytes() == b"unaltered broadcast"


def test_finish_reports_original_when_audio_decoder_fails(tmp_path, monkeypatch):
    trim = importlib.import_module("speechtrim")
    path = tmp_path / "Artist - Song.mp3"
    path.write_bytes(b"broadcast")

    def fail(_source):
        raise OSError("decoder unavailable")

    monkeypatch.setattr(trim, "clean", fail)
    assert trim.main(["finish", str(path)]) == {"result": "saved", "name": path.name, "trim": "unchecked"}
    assert path.read_bytes() == b"broadcast"


@pytest.mark.parametrize("enabled", [False, True])
def test_processing_only_starts_after_requested_recording_is_saved(tmp_path, monkeypatch, capsys, enabled):
    capture = importlib.import_module("songcapture")
    trim = importlib.import_module("speechtrim")
    path = tmp_path / "Artist - Song.mp3"
    launches = []

    def save(*_args):
        path.write_bytes(b"original")
        return {"result": "saved", "name": path.name}

    def launch(python, args):
        assert path.read_bytes() == b"original"
        assert args == [python, "-Es", trim.__file__, "finish", str(path)]
        launches.append(python)
        raise OSError("private interpreter unavailable")

    monkeypatch.setattr(capture, "record", save)
    monkeypatch.setattr(trim, "available", lambda: True)
    monkeypatch.setattr(trim.os, "execv", launch)
    args = ["station", "song", str(tmp_path), "Artist", "Song"]
    assert capture.main(args) == 0
    saved = json.loads(capsys.readouterr().out)
    assert saved["result"] == "saved" and saved["name"] == path.name
    assert not launches and "trim" not in saved
    if enabled:
        saved = trim.main(["process", str(tmp_path / saved["name"])])
    assert ("trim" in saved) == enabled
    assert bool(launches) == enabled


@pytest.mark.parametrize(("windows", "expect_cut"), [
    ("ssssssmmm", True), ("mmssssmmm", False), ("ssssss", False),
    ("ssmmm", False), ("vvvvvmmm", False), ("oooooommm", False),
    ("sssssooommm", False), ("uuusssssmmm", False), ("ussssssmm", True),
    ("ssbsssmmm", True), ("ssbbsssmmm", False), ("ssvsssmmm", False),
])
def test_only_cut_spoken_edges_next_to_confirmed_music(windows, expect_cut):
    trim = importlib.import_module("speechtrim")
    # Scores for speech, music and sung/rapped vocals. One observation per half-window.
    scores = {"s": (.99, .01, .01), "m": (.01, .95, .01), "v": (.93, .04, .45),
              "o": (.94, .40, .01), "u": (.25, .04, .01), "b": (.5, .01, .01)}
    cut = trim.spoken_edge([scores[c] for c in windows])
    assert (cut > 0) == expect_cut
    if expect_cut:
        assert cut < windows.index("m") * trim.HOP / trim.RATE + .2


def test_a_listening_copy_gets_the_permissions_the_session_gives_new_files(tmp_path, monkeypatch):
    trim = importlib.import_module("speechtrim")
    source = tmp_path / "Song.mp3"
    source.write_bytes(b"broadcast")
    monkeypatch.setattr(sys, "stdin", SimpleNamespace(buffer=io.BytesIO(b"trimmed audio")))
    previous = os.umask(0o022)
    try:
        answer = trim._publish(source)
    finally:
        os.umask(previous)
    assert answer == {"trim": "trimmed", "copy": "Song (trimmed).flac"}
    copy = tmp_path / answer["copy"]
    assert copy.read_bytes() == b"trimmed audio"
    assert copy.stat().st_mode & 0o777 == 0o644


@needs_ffmpeg
def test_listening_copy_uses_the_original_stereo_samples_and_preserves_files(tmp_path, monkeypatch):
    trim = importlib.import_module("speechtrim")
    monkeypatch.setattr(trim, "tool_dir", lambda: tmp_path)
    model = b"classifier fixture"
    (tmp_path / "yamnet.tflite").write_bytes(model)
    monkeypatch.setattr(trim, "MODEL_HASH", hashlib.sha256(model).hexdigest())
    source = tmp_path / "Song.mp3"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                    "aevalsrc=0.2*sin(2*PI*220*t)|0.2*sin(2*PI*523*t):s=44100:d=12",
                    "-c:a", "libmp3lame", str(source)], check=True)
    original = source.read_bytes()
    existing = tmp_path / "Song (trimmed).flac"
    existing.write_bytes(b"earlier recording")
    monkeypatch.setattr(trim, "_boundaries", lambda *_args: (2.0, 2.0))
    answer = trim.clean(source)
    assert answer["copy"] == "Song (trimmed) (2).flac"
    assert source.read_bytes() == original and existing.read_bytes() == b"earlier recording"
    decode = ["ffmpeg", "-v", "error", "-i"]
    fmt = ["-f", "s16le", "-c:a", "pcm_s16le", "pipe:1"]
    pcm = subprocess.check_output([*decode, str(source), *fmt])
    kept = subprocess.check_output([*decode, str(tmp_path / answer["copy"]), *fmt])
    # Two 16-bit channels at 44.1 kHz, from 2 s to 10 s, with no rate or pitch change.
    stride = 44100 * 4
    assert len(kept) == 8 * stride
    wanted = array("h", pcm[2 * stride:10 * stride])
    actual = array("h", kept)
    assert max(abs(a - b) for a, b in zip(actual, wanted, strict=True)) <= 1
