# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""Drive the real Plasma executable engine through saving, cancelling and finishing."""

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

UI = Path(__file__).resolve().parents[1] / "package/contents/ui"


def test_close_or_cancel_before_and_after_publication(tmp_path):
    runner = "/usr/lib/qt6/bin/qmltestrunner"
    if not os.access(runner, os.X_OK):
        pytest.skip("Qt 6 qmltestrunner unavailable")
    shutil.copy(UI / "SongCapture.qml", tmp_path)
    shutil.copy(UI / "CommandRunner.qml", tmp_path)
    shutil.copy(UI / "LiveSongSearch.qml", tmp_path)
    for module in UI.glob("*.js"):
        (tmp_path / module.name).symlink_to(module)
    frame = bytes.fromhex("fffb9000") + bytes(413)
    for title in ("Song", "Close", "Keep", "Broken"):
        blocks = []
        for now in ("Other - Opening", "Artist - " + title, "Other - Next"):
            metadata = f"StreamTitle='{now}';".encode()
            size = (len(metadata) + 15) // 16
            blocks.append(frame * 4 + bytes([size]) + metadata.ljust(size * 16, b"\x00"))
        (tmp_path / (title + ".icy")).write_bytes(b"".join(blocks))
    # Keep a real exit-to-notification gap so cancel can arrive on either side.
    (tmp_path / "songcapture.py").write_text("""
import sys, time
from pathlib import Path
sys.path.insert(0, UI_PATH)
import songcapture as recorder

def station(_id, query, folder, artist, title):
    if query == 'waiting':
        (folder / 'waiting.txt').write_text('waiting for the stream')
        time.sleep(15)
        return {'result': 'expired'}
    with (folder / (title + '.icy')).open('rb') as stream:
        result = recorder.capture(stream, 417 * 4, query, folder, artist, title)
    (folder / (title + '.published')).write_text('published')
    time.sleep(.65)
    return result

recorder.record = station
sys.exit(recorder.main(sys.argv[1:]))
""".replace("UI_PATH", repr(str(UI))))
    (tmp_path / "speechtrim.py").write_text("""
import json, sys, time
from pathlib import Path
source = Path(sys.argv[-1])
assert len(source.read_bytes()) == 417 * 4
if 'Broken' in source.name:
    sys.exit(1)
source.with_suffix('.processing').write_text('processing')
time.sleep(.65)
source.with_suffix('.flac').write_bytes(b'finished copy')
print(json.dumps({'result':'saved','name':source.name,'trim':'trimmed','copy':source.with_suffix('.flac').name}))
""")
    (tmp_path / "tst_jobs.qml").write_text("""
import QtQuick
import QtTest
TestCase {
    name: "CaptureJobs"
    when: windowShown
    width: 700
    height: 600
    function i18n(s, a, b) { return s.replace("%1", a).replace("%2", b) }
    LiveSongSearch { id: dialog; musicDir: DIR }
    function read(name) {
        const xhr = new XMLHttpRequest()
        xhr.open("GET", "file://" + dialog.musicDir + "/" + name, false)
        xhr.send()
        return xhr.responseText
    }
    function control(text) { return dialog.contentItem.children.find(x => x.text === text) }
    function start(query, title, trim) {
        dialog.open()
        tryCompare(dialog, "opened", true)
        control("Trim spoken intros and outros (keep original)").checked = trim
        dialog.startCapture({stationuuid: "11111111-1111-1111-1111-111111111111"}, query, "Artist", title)
    }
    function waitForMessage(text) { tryVerify(() => !!control(text), 7000, text) }
    function cleanup() { dialog.close(); tryCompare(dialog, "visible", false) }
    function test_cancel_after_complete_audio() {
        start("artist", "Song", true)
        tryVerify(() => read("Song.published") === "published")
        control("Cancel recording").clicked()
        waitForMessage("Saved Artist - Song.mp3 and Artist - Song.flac in My Music.")
    }
    function test_close_during_processing_finishes_the_copy() {
        start("artist", "Close", true)
        tryVerify(() => read("Artist - Close.processing") === "processing")
        verify(!control("Cancel recording").visible)
        dialog.close()
        tryVerify(() => read("Artist - Close.flac") === "finished copy")
        dialog.open()
        waitForMessage("Saved Artist - Close.mp3 and Artist - Close.flac in My Music.")
    }
    function test_close_while_waiting_interrupts_the_blocked_recorder() {
        start("waiting", "Wait", true)
        tryVerify(() => read("waiting.txt") === "waiting for the stream")
        dialog.close()
        dialog.open()
        waitForMessage("Recording cancelled.")
    }
    function test_trim_off_saves_just_the_recording() {
        start("artist", "Keep", false)
        waitForMessage("Saved Artist - Keep.mp3 in My Music.")
    }
    function test_failed_helper_reports_the_original_name() {
        start("artist", "Broken", true)
        waitForMessage("Saved Artist - Broken.mp3. Speech trimming was unavailable for this recording.")
    }
}
""".replace("DIR", json.dumps(str(tmp_path))))
    result = subprocess.run([runner, "-input", str(tmp_path)], capture_output=True, text=True, timeout=20,
                            env={**os.environ, "QT_QPA_PLATFORM": "offscreen", "QML_XHR_ALLOW_FILE_READ": "1"})
    assert result.returncode == 0, result.stdout + result.stderr
    for title in ("Song", "Close", "Keep", "Broken"):
        assert (tmp_path / f"Artist - {title}.mp3").read_bytes() == frame * 4
    assert (tmp_path / "Artist - Song.flac").read_bytes() == b"finished copy"
    assert not (tmp_path / "Artist - Keep.processing").exists()
    assert not (tmp_path / "Artist - Wait.mp3").exists()
