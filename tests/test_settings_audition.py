# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""The settings page's own audition of an HLS station is heard at once."""

import functools
import http.server
import os
import shutil
import subprocess
import threading
from collections.abc import Iterator
from pathlib import Path

import pytest

UI = Path(__file__).resolve().parents[1] / "package/contents/ui"
RUNNER = os.environ.get("QMLTESTRUNNER", "/usr/lib/qt6/bin/qmltestrunner")
pytestmark = pytest.mark.slow


@pytest.fixture(scope="module")
def station(tmp_path_factory: pytest.TempPathFactory) -> Iterator[str]:
    """A live list of six three-second segments that stands still, silent ones."""
    if not all(shutil.which(t) for t in (RUNNER, "ffmpeg")):
        pytest.skip("the audition needs Qt Multimedia and FFmpeg")
    folder = tmp_path_factory.mktemp("audition")
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono", "-t", "18",
                    "-c:a", "aac", "-f", "hls", "-hls_time", "3", "-hls_list_size", "0",
                    "-hls_flags", "omit_endlist", str(folder / "live.m3u8")], check=True)

    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, format: str, *args: object) -> None:
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=str(folder)))
    thread = threading.Thread(target=server.serve_forever)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}/live.m3u8"
    finally:
        server.shutdown()
        thread.join()
        server.server_close()


def test_an_hls_audition_is_heard_at_once(tmp_path: Path, station: str) -> None:
    suite = tmp_path / "tst_audition.qml"
    suite.write_text("""
import QtQuick
import QtQuick.Templates as T
import QtTest

TestCase {
    id: tc
    name: "SettingsAudition"
    when: windowShown
    width: 760
    height: 580
    property QtObject plasmoid: QtObject {
        property QtObject configuration: QtObject {
            property string servers: "[]"
            property bool showExtraDirectories: true
            property real speedfactor: 1
            function writeConfig() {}
        }
        function internalAction(name) { return null }
    }
    function i18n(s, arg) { return arg === undefined ? s : s.replace("%1", arg) }
    function i18np(one, many, n) { return i18n(n === 1 ? one : many, n) }
    function test_hls_audition() {
        const c = Qt.createComponent("file://""" + str(UI) + """/config/configSearch.qml")
        compare(c.status, Component.Ready, c.errorString())
        const request = function() {
            return {open: function() {}, setRequestHeader: function() {}, send: function() {}, abort: function() {}}
        }
        const page = createTemporaryObject(c, tc.Window.window.contentItem, {
            width: tc.width, height: tc.height, makeRequest: request, makeCheckRequest: request
        })
        verify(page)
        const player = findChild(page, "auditionPlayer")
        player.audioOutput.muted = true
        page._appendRow({stationuuid: "a", name: "Live", url_resolved: '""" + station + """', lastcheckok: 1})
        tryVerify(() => page.view.itemAtIndex(0) !== null)
        findChild(page.view.itemAtIndex(0), "previewStationButton").clicked()
        // Without the release Qt holds these samples for some nine seconds.
        tryVerify(() => player.position > 0, 4000, "the station is silent")
    }
}
""")
    run = subprocess.run([RUNNER, "-input", str(suite)], env={**os.environ, "QT_QPA_PLATFORM": "offscreen"},
                         capture_output=True, text=True, errors="replace", timeout=60, check=False)
    assert run.returncode == 0, run.stdout + run.stderr
