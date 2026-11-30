# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""My Music opens newest first and keeps a newly saved track in view."""

import json
import os
import re
import shutil
import subprocess
import time
from pathlib import Path

import pytest

RUNNER = os.environ.get("QMLTESTRUNNER", "/usr/lib/qt6/bin/qmltestrunner")


@pytest.mark.skipif(shutil.which(RUNNER) is None, reason="requires Qt Quick")
@pytest.mark.parametrize("folder", ["music", "Music #1", "Music?100%23"])
def test_new_music_arrives_at_the_top_of_the_open_library(tmp_path, folder):
    music = tmp_path / folder
    music.mkdir()
    now = time.time()
    for name, age in (("A-old.mp3", 7200), ("Z-recent.opus", 3600)):
        track = music / name
        track.write_bytes(b"track")
        os.utime(track, (now - age, now - age))

    ui = Path(__file__).resolve().parents[1] / "package/contents/ui/FullRepresentation.qml"
    model = re.search(r"^([ \t]*)FolderListModel \{\s*id: musicFolder\b.*?^\1\}",
                      ui.read_text(encoding="utf-8"), re.MULTILINE | re.DOTALL)
    assert model, "My Music's FolderListModel is missing"
    case = tmp_path / "tst_library.qml"
    case.write_text("""
import QtQuick
import QtTest
import Qt.labs.folderlistmodel
import "%s" as PathLogic
TestCase {
    id: root
    name: "MyMusic"
    readonly property bool _musicDirEnsured: true
    readonly property string downloadDirPath: %s
    %s
    function names() {
        var items = [];
        for (var i = 0; i < musicFolder.count; ++i) items.push(musicFolder.get(i, "fileName"));
        return items;
    }
    function test_saved_file_becomes_first() {
        tryCompare(musicFolder, "count", 2);
        var opened = names();
        var save = new XMLHttpRequest();
        save.open("PUT", %s, false);
        save.send("new recording");
        tryCompare(musicFolder, "count", 3);
        compare(opened, ["Z-recent.opus", "A-old.mp3"], "Initial order");
        compare(names(), ["M-new.mka", "Z-recent.opus", "A-old.mp3"], "Order after saving");
    }
}
""" % ((ui.parent / "PathLogic.js").as_uri(), json.dumps(str(music)), model[0],
       json.dumps((music / "M-new.mka").as_uri())), encoding="utf-8")
    result = subprocess.run(
        [RUNNER, "-input", str(case)],
        env={**os.environ, "QT_QPA_PLATFORM": "offscreen", "QML_XHR_ALLOW_FILE_WRITE": "1"},
        capture_output=True, text=True, timeout=25, check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
