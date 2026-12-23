# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""Check what the podcast engine actually publishes after curl finishes."""

import io
import json
import os
import re
import shutil
import subprocess
import threading
import wave
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

UI = Path(__file__).resolve().parents[1] / "package/contents/ui"


def _download_command(folder: Path, cfg: Path) -> str:
    runner = os.environ.get("QMLTESTRUNNER", "/usr/lib/qt6/bin/qmltestrunner")
    if not Path(runner).is_file() or not shutil.which("curl"):
        pytest.skip("running the episode transfer needs Qt and curl")
    harness = folder / "tst_transfer.qml"
    harness.write_text(f"""import QtQuick
import QtTest
import "{UI.as_uri()}"
TestCase {{
    Component {{ id: engine; PodcastEngine {{}} }}
    function test_command() {{
        let app = {{downloadDirPath: {json.dumps(str(folder))}, _podUrlFile: {json.dumps(str(cfg))},
                    nextSeq: () => 1, exec: c => console.log("TRANSFER " + JSON.stringify(c))}}
        let e = engine.createObject(this, {{app:app, cfg:{{}}}})
        e._podDownloadMeta = {{file: "Episode [12345678].mp3"}}
        e._podRunDownload()
    }}
}}""")
    log = subprocess.check_output(
        [runner, "-input", str(harness)],
        env={**os.environ, "QT_QPA_PLATFORM": "offscreen"},
        text=True,
        stderr=subprocess.STDOUT,
        timeout=10,
    )
    match = re.search(r"TRANSFER (.+)$", log, re.MULTILINE)
    assert match, log
    return json.loads(match[1])


@pytest.mark.parametrize("with_probe", [True, False])
def test_only_audio_replaces_an_existing_episode(
    tmp_path: Path, with_probe: bool
) -> None:
    """Keep the saved copy even if the server serves its login page with HTTP 200."""
    cfg = tmp_path / "url"
    command = _download_command(tmp_path, cfg)
    env = {**os.environ, "HOME": str(tmp_path), "NO_PROXY": "127.0.0.1"}
    if not with_probe:
        tools = tmp_path / "bin"
        tools.mkdir()
        for name in ("curl", "mkdir", "mktemp", "rm", "mv", "od", "tr"):
            (tools / name).symlink_to(
                shutil.which(name) or pytest.fail(f"missing {name}")
            )
        env["PATH"] = str(tools)
    audio = io.BytesIO()
    with wave.open(audio, "wb") as track:
        track.setparams((1, 2, 8000, 0, "NONE", ""))
        track.writeframes(b"\x10\x00\xf0\xff" * 800)
    bodies = {
        "/audio": audio.getvalue(),
        "/login": b"\xef\xbb\xbf  <!DOCTYPE html><html>Sign in</html>",
        "/empty": b"",
        "/error": b'{"error":"unavailable"}',
        "/truncated": b"ID3",
        "/broken": b"\xff\xef",
    }

    class Station(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            self.send_response(204 if self.path == "/empty" else 200)
            self.send_header("Content-Type", "audio/mpeg")
            self.end_headers()
            self.wfile.write(bodies[self.path])

    saved = tmp_path / "Podcasts/Episode [12345678].mp3"
    with HTTPServer(("127.0.0.1", 0), Station) as server:
        thread = threading.Thread(target=server.serve_forever, args=(0.02,))
        thread.start()
        try:
            for path in bodies:
                cfg.write_text(f'url = "http://127.0.0.1:{server.server_port}{path}"')
                out = subprocess.check_output(
                    ["/bin/sh", "-c", command], env=env, timeout=10
                )
                expected = b"__POD_OK__" if path == "/audio" else b"__POD_FAIL__"
                assert expected in out, path
                assert saved.read_bytes() == bodies["/audio"]
                assert list(saved.parent.iterdir()) == [saved]
                assert not cfg.exists()
        finally:
            server.shutdown()
            thread.join()
