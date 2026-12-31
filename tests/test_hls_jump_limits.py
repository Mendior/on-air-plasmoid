# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""The recorder follows small changes in the station clock and drops large ones."""

import shutil
import subprocess
from pathlib import Path

import pytest
from test_hls_capture import RUNNER, _commands, _shell
from test_hls_jumps import SEGMENTS, _hashes, _length, _station

pytestmark = pytest.mark.slow


@pytest.mark.parametrize(
    ("jump", "limit", "length"),
    [
        (9, 60, SEGMENTS + 9),
        (10, 60, SEGMENTS),
        (11, 60, SEGMENTS),
        (-1, 60, SEGMENTS - 1),
        (-2, 60, SEGMENTS),
        # A step back within the reader's limit leaves its clock behind.
        # The copier stops a second later. Beyond ten seconds the reader
        # drops the stamp and reaches the five-second limit itself.
        (-9, 5, 6),
        (-10, 5, 6),
        (-11, 5, 5),
    ],
)
def test_the_recorder_follows_only_small_steps_in_the_station_clock(
    tmp_path: Path, jump: int, limit: int, length: int
) -> None:
    if not all(shutil.which(t) for t in (RUNNER, "ffmpeg", "ffprobe", "timeout")):
        pytest.skip("the capture needs Qt, FFmpeg and GNU timeout")
    # The gap between two stamps includes the preceding packet, so a change
    # of +10 s puts the next stamp just beyond ten seconds.
    sent = _station(tmp_path, "air", {3: jump})
    cmds = _commands(tmp_path, "http://127.0.0.1:9/live.m3u8", "original", limit, True)
    _shell(cmds["write"])
    # Allow file input only here, for a local playlist with no network jitter.
    url = (tmp_path / "air/live.m3u8").as_uri()
    Path(cmds["cfg"]).write_text(
        f"ffconcat version 1.0\nfile '{url}'\noption protocol_whitelist file\n"
    )
    run = cmds["run"].replace("pipe,http,https,tcp,tls,crypto", "pipe,file")
    reply = subprocess.check_output(["sh", "-c", run], text=True, timeout=35)
    assert "__REC_DONE__ rc=0 " in reply
    out = Path(cmds["out"])
    assert _length(out) == pytest.approx(length, abs=0.1)
    if limit > SEGMENTS:
        assert _hashes(out) == sent
