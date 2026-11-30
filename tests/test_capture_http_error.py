# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""Only a station's successful response body belongs on the decoder's input."""

import json
import os
import re
import shutil
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

UI = Path(__file__).resolve().parents[1] / "package/contents/ui"


@pytest.mark.parametrize("first_status", [503, 404])
def test_an_http_error_page_never_reaches_the_audio_pipe(tmp_path: Path, first_status: int) -> None:
    runner = os.environ.get("QMLTESTRUNNER", "/usr/lib/qt6/bin/qmltestrunner")
    if not Path(runner).is_file() or not shutil.which("curl"):
        pytest.skip("the capture reader needs Qt and curl")
    calls = []
    audio = b"OggS\x00\x02radio"

    class Station(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            calls.append(self.path)
            if len(calls) == 1:
                self.send_error(first_status)
            else:
                self.send_response(200)
                self.end_headers()
                self.wfile.write(audio)

    with HTTPServer(("127.0.0.1", 0), Station) as server:
        cfg = tmp_path / "station.conf"
        cfg.write_text(f'url = "http://127.0.0.1:{server.server_port}/stream"\n')
        harness = tmp_path / "tst_reader.qml"
        harness.write_text(f'''import QtTest
import "{UI}/RecLogic.js" as Rec
TestCase {{
    name: "CaptureReader"
    function test_command() {{
        console.log("READER " + JSON.stringify(Rec.captureInput(false, {json.dumps(str(cfg))}, true)))
    }}
}}''')
        result = subprocess.run([runner, "-input", str(harness)], capture_output=True, text=True, check=True,
                                env={**os.environ, "QT_QPA_PLATFORM": "offscreen"}, timeout=10)
        command = re.search(r"READER (.+)$", result.stdout, re.MULTILINE)
        assert command is not None, result.stdout
        thread = threading.Thread(target=server.serve_forever)
        thread.start()
        try:
            got = subprocess.run(["sh", "-c", json.loads(command[1])], capture_output=True, timeout=8)
        finally:
            server.shutdown()
            thread.join()
    if first_status == 503:
        assert calls == ["/stream"] * 2
        assert got.returncode == 0
        assert got.stdout == audio
    else:
        assert calls == ["/stream"]
        assert got.returncode != 0
        assert got.stdout == b""
