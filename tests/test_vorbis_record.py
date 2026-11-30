# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""Record synthesized Vorbis with a live broadcaster's jump in its granule clock."""

import json
import shutil
import subprocess
from itertools import pairwise
from pathlib import Path

import pytest
from test_hls_capture import RUNNER, _commands, _shell

pytestmark = pytest.mark.slow
MOUNT = "https://ogg.theradio.cc/"


@pytest.fixture(scope="module")
def recordings(tmp_path_factory: pytest.TempPathFactory) -> dict[bool, Path]:
    if not all(shutil.which(t) for t in (RUNNER, "ffmpeg", "ffprobe", "curl")):
        pytest.skip("the capture needs Qt, curl and FFmpeg")
    folder = tmp_path_factory.mktemp("vorbis")
    good, broken = folder / "smooth.ogg", folder / "jump.ogg"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=duration=14",
                    "-c:a", "libvorbis", str(good)], check=True)
    subprocess.run(["ffmpeg", "-v", "error", "-i", str(good), "-c:a", "copy", "-bsf:a",
                    r"setts=ts=if(lt(N\,60)\,PTS\,PTS+7/TB)", "-page_duration", "100000",
                    str(broken)], check=True)
    return {True: broken, False: good}


def _packets(path: Path) -> list[dict[str, str]]:
    info = subprocess.check_output(["ffprobe", "-v", "error", "-select_streams", "a",
                                    "-show_packets", "-show_data_hash", "sha256", "-show_entries",
                                    "packet=pts_time,duration_time,data_hash", "-of", "json", str(path)])
    return json.loads(info)["packets"]


@pytest.mark.parametrize(("fmt", "jump", "scheduled"), [
    ("original", True, False), ("original", False, False), ("original", True, True),
    ("mp3", True, True), ("wav", True, True),
])
def test_vorbis_captures_the_sound_for_the_requested_window(
    tmp_path: Path, recordings: dict[bool, Path], fmt: str, jump: bool, scheduled: bool,
) -> None:
    # Instant REC runs until the finite example ends; a schedule needs ten
    # seconds of samples even when the source clock skips seven seconds.
    seconds = 10 if scheduled else 60
    src = recordings[jump]
    cmd = _commands(tmp_path, MOUNT, fmt, seconds, scheduled)
    assert MOUNT not in cmd["run"]
    _shell(cmd["write"])
    cfg = Path(cmd["cfg"])
    assert cfg.stat().st_mode & 0o777 == 0o600
    cfg.write_text(cfg.read_text().replace(MOUNT, src.as_uri()))
    _shell(cmd["run"])
    saved = Path(cmd["out"])
    pcm = subprocess.check_output(["ffmpeg", "-v", "error", "-i", str(saved), "-ac", "1",
                                   "-ar", "44100", "-f", "s16le", "-"])
    assert len(pcm) / 88200 == pytest.approx(10 if scheduled else 14, abs=0.05)
    if fmt == "original":
        packets, source = _packets(saved), _packets(src)
        gap = max(float(b["pts_time"]) - float(a["pts_time"]) - float(a["duration_time"])
                  for a, b in pairwise(packets))
        assert gap < 0.005, f"playback would wait {gap:.3f} s between adjacent coded packets"
        prefix = source[:len(packets)] if scheduled else source
        assert [p["data_hash"] for p in packets] == [p["data_hash"] for p in prefix]
