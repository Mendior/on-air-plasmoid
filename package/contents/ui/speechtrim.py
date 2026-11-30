# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""Make a separate listening copy when a recording starts or ends with speech."""

import ctypes
import fcntl
import hashlib
import importlib
import itertools
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path

RATE = 16000
WINDOW = 15600
HOP = WINDOW // 2
EDGE = 24 * RATE
LIMIT = 1200
MODEL_URL = "https://storage.googleapis.com/mediapipe-models/audio_classifier/yamnet/float32/1/yamnet.tflite"
MODEL_HASH = "4d8b4a53282dc83ef04e3e7dbc4fbc98082e34e44ed798e16c3a0cdd4c584faf"
RUNTIME = "2.4.1"


def tool_dir() -> Path:
    """Use a private runtime compatible with this version of Python."""
    data = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")
    return data / "onair" / "speech-trim" / f"{sys.implementation.cache_tag}-{RUNTIME}"


def available() -> bool:
    """Check for a completed setup without loading the classifier while listening."""
    root = tool_dir()
    if not (root / "ready").is_file() or not os.access(root / "bin/python", os.X_OK) or not shutil.which("ffmpeg"):
        return False
    try:
        return hashlib.sha256((root / "yamnet.tflite").read_bytes()).hexdigest() == MODEL_HASH
    except OSError:
        return False


def setup() -> bool:
    """Install optional tools in user data after a listener requests the download."""
    import venv

    if not shutil.which("ffmpeg"):
        return False
    root = tool_dir()
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (root / "setup.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if available():
            return True
        with urllib.request.urlopen(MODEL_URL, timeout=25) as response:
            model = response.read(4_126_811)
        if hashlib.sha256(model).hexdigest() != MODEL_HASH:
            return False
        venv.EnvBuilder(with_pip=True).create(root)
        python = str(root / "bin/python")
        subprocess.run([python, "-Im", "pip", "--isolated", "install", "--disable-pip-version-check",
                        "--only-binary=:all:", "--index-url", "https://pypi.org/simple", f"ai-edge-litert=={RUNTIME}"],
                       stdout=subprocess.DEVNULL, timeout=240, check=True)
        path = root / "yamnet.tflite"
        path.write_bytes(model)
        subprocess.run([python, "-I", "-c",
                        "from ai_edge_litert.interpreter import Interpreter; import sys; "
                        "Interpreter(model_path=sys.argv[1], num_threads=1).allocate_tensors()", str(path)],
                       timeout=30, check=True)
        (root / "ready").touch()
        return True


def spoken_edge(scores: list[tuple[float, float, float]]) -> float:
    """Return seconds to trim at one edge, reading its windows from outside in."""
    first = 0
    last = -1
    strong = 0
    for i, (speech, music, vocals) in enumerate(scores):
        if speech >= .78 and music <= .08 and vocals <= .08:
            last = i
            strong += 1
            continue
        if i == 0 and max(music, vocals) < .08:
            first = 1
            continue
        # A breath between clear speech windows can lower a single score.
        if (last >= first and i == last + 1 and speech >= .4 and max(music, vocals) <= .08
                and i + 1 < len(scores) and scores[i + 1][0] >= .78 and max(scores[i + 1][1:]) <= .08):
            continue
        break
    if strong < 4:
        return 0
    # A mixed transition is kept. Require two music windows close to the speech.
    music_windows = [music >= .55 for _, music, _ in scores[last + 1:last + 5]]
    if not any(a and b for a, b in itertools.pairwise(music_windows)):
        return 0
    return (last + 1) * HOP / RATE + .15


def _scores(audio: bytes, interpreter, inputs: int, outputs: int, backwards: bool) -> list[tuple[float, float, float]]:
    numpy = importlib.import_module("numpy")
    samples = numpy.frombuffer(audio, dtype="<f4")
    last = len(samples) - WINDOW
    starts = range(last, -1, -HOP) if backwards else range(0, last + 1, HOP)
    scores = []
    for i in starts:
        # The tail is visited from the end. Each individual sound still plays forwards.
        interpreter.set_tensor(inputs, samples[i:i + WINDOW])
        interpreter.invoke()
        row = interpreter.get_tensor(outputs)[0]
        # Indices in the pinned model's yamnet_label_list: Speech, Music, Singing through Humming.
        scores.append((float(row[0]), float(row[132]), float(max(row[24:33]))))
        if len(scores) == 1 and max(scores[0][1:]) > .08:
            break
    return scores


def _boundaries(model: bytes, head: bytes, tail: bytes) -> tuple[float, float]:
    runtime = importlib.import_module("ai_edge_litert.interpreter")
    interpreter = runtime.Interpreter(model_content=model, num_threads=1)
    interpreter.allocate_tensors()
    inputs = interpreter.get_input_details()[0]["index"]
    outputs = interpreter.get_output_details()[0]["index"]
    return (spoken_edge(_scores(head, interpreter, inputs, outputs, False)),
            spoken_edge(_scores(tail, interpreter, inputs, outputs, True)))


def clean(source: Path) -> dict:
    """Classify bounded edges and export the retained PCM at its native sample rate."""
    root = tool_dir()
    model = (root / "yamnet.tflite").read_bytes()
    if hashlib.sha256(model).hexdigest() != MODEL_HASH:
        return {"trim": "unavailable"}
    args = [sys.executable, __file__, "ffmpeg", str(os.getpid()),
            "-nostdin", "-hide_banner", "-loglevel", "error", "-threads", "1",
            "-filter_threads", "1", "-protocol_whitelist", "file,pipe", "-f", "mp3", "-i", str(source),
            "-map", "0:a:0", "-vn"]
    with tempfile.TemporaryFile() as pcm:
        subprocess.run([*args, "-t", str(LIMIT), "-ar", str(RATE), "-ac", "1", "-f", "f32le", "-"],
                       stdout=pcm, timeout=60, check=True)
        count = pcm.tell() // 4
        if count < RATE * 8 or count >= RATE * LIMIT:
            return {"trim": "unchecked"}
        size = min(EDGE, count // 2) * 4
        pcm.seek(0)
        head = pcm.read(size)
        pcm.seek(-size, os.SEEK_END)
        tail = pcm.read(size)
    start, end = _boundaries(model, head, tail)
    duration = count / RATE
    if not start + end or duration - start - end < 6:
        return {"trim": "unchanged"}
    # A killed encoder cannot leave a partial FLAC on the music volume.
    # /proc/self/fd/1 is seekable, so the FLAC muxer can write the final length.
    with tempfile.TemporaryFile(dir=source.parent) as encoded:
        keep = f"atrim=start={start}"
        if end:
            keep += f":end={duration - end}"
        subprocess.run([*args, "-af", keep, "-map_metadata", "-1", "-c:a", "flac", "-sample_fmt", "s32",
                        "-compression_level", "3", "-threads", "1", "-f", "flac", "-y", "/proc/self/fd/1"],
                       stdout=encoded, timeout=120, check=True)
        encoded.seek(0)
        # Once encoding is complete this short publisher owns its own staging
        # name. It finishes the atomic rename even if the widget exits.
        saved = subprocess.run([sys.executable, __file__, "publish", str(source)], stdin=encoded,
                               stdout=subprocess.PIPE, text=True, check=True)
        result = json.loads(saved.stdout)
        if result.get("trim") == "trimmed":
            result.update(start=start, end=end)
        return result


def _publish(source: Path) -> dict:
    from songcapture import _publish_as

    with tempfile.TemporaryDirectory(dir=source.parent, prefix=".onair-trim-") as staging:
        output = Path(staging) / "copy.flac"
        # Readable like the broadcast it was cut from: the umask decides.
        with os.fdopen(os.open(output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o666), "wb") as ready:
            shutil.copyfileobj(sys.stdin.buffer, ready)
        for i in range(1, 1001):
            suffix = "" if i == 1 else f" ({i})"
            name = f"{source.stem} (trimmed){suffix}.flac"
            try:
                _publish_as(output, source.with_name(name))
            except FileExistsError:
                continue
            return {"trim": "trimmed", "copy": name}
    return {"trim": "unchecked"}


def main(args: list[str]) -> dict:
    """Return one result to the Plasma job, including the name of the saved original."""
    if args[:1] == ["ffmpeg"] and len(args) > 2:
        # PR_SET_PDEATHSIG survives exec. Check the parent after installing it
        # to cover Plasma ending the job before this subprocess starts.
        if ctypes.CDLL(None).prctl(1, signal.SIGKILL, 0, 0, 0) or os.getppid() != int(args[1]):
            sys.exit(1)
        os.execvp("ffmpeg", ["ffmpeg", *args[2:]])  # noqa: S606 - the user's FFmpeg installation
    if len(args) == 2 and args[0] == "publish":
        return _publish(Path(args[1]))
    if len(args) == 2 and args[0] in ("process", "finish"):
        source = Path(args[1])
        result = {"result": "saved", "name": source.name}
        try:
            if args[0] == "finish":
                result.update(clean(source))
            else:
                result["trim"] = "unavailable"
                if available():
                    python = str(tool_dir() / "bin/python")
                    os.execv(python, [python, "-Es", __file__, "finish", str(source)])  # noqa: S606 - setup supplies the interpreter for this script
        except (OSError, ImportError, ValueError, RuntimeError, subprocess.SubprocessError):
            result["trim"] = "unchecked"
        return result
    try:
        if args == ["setup"]:
            return {"available": setup()}
        if args == ["status"]:
            return {"available": available()}
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError):
        return {"available": False}
    return {"available": False}


if __name__ == "__main__":
    os.environ.update(OPENBLAS_NUM_THREADS="1", OMP_NUM_THREADS="1")
    print(json.dumps(main(sys.argv[1:]), ensure_ascii=False))
