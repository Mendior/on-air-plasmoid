# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""Check the Stations page between changing the query and its delayed request."""

import os
import subprocess
from pathlib import Path

import pytest


def test_old_search_leaves_the_screen_as_soon_as_the_text_changes(tmp_path: Path) -> None:
    runner = os.environ.get("QMLTESTRUNNER", "/usr/lib/qt6/bin/qmltestrunner")
    if not os.access(runner, os.X_OK):
        pytest.skip(f"no Qt 6 qmltestrunner at {runner}")
    ui = Path(__file__).resolve().parents[1] / "package/contents/ui"
    (tmp_path / "ui").symlink_to(ui, target_is_directory=True)
    source = (ui / "FullRepresentation.qml").read_text()
    start = source.index("function onSearchFilterChanged()")
    end = source.index("function onFavoritesOnlyChanged()", start)
    handler = source[start:end]
    (tmp_path / "tst_search.qml").write_text("""
import QtQuick
import QtTest
import "ui/SearchLogic.js" as SearchLogic
TestCase {
    id: fullRepresentation
    name: "ChangedSearch"
    property int _webSearchSeq: 4
    property string _webScopeReleasedFor: ""
    property var _webHeld: []
    property var _webPage: ({more:true})
    property bool webSearching: true
    property bool webSearchFailed: true
    property bool directoryPartial: true
    property var _directorySpec: ({query:"KEXP"})
    function rebuildFilteredModel() {}
    QtObject { id: root; property string searchFilter: "KEXP" }
    Timer { id: webSearchDebounce; interval: 600 }
    ListModel { id: webResultsModel }
    Connections { target: root
""" + handler + """
    }
    function test_no_old_row_no_old_reply_before_the_next_search() {
        const sent = _webSearchSeq
        webResultsModel.append({name:"KEXP"})
        root.searchFilter = "Raadio Kadi"
        verify(webSearchDebounce.running)
        compare(webResultsModel.count, 0, "A click can still open a result for KEXP")
        verify(_webSearchSeq !== sent, "An outstanding KEXP reply still belongs to the new query")
        verify(!_webPage.more, "Show more still offers the previous page")
        verify(!webSearchFailed, "The previous directory failure is still shown")
        verify(!directoryPartial && !_directorySpec, "The previous directory still owns this query")
    }
}
""")
    result = subprocess.run(
        [runner, "-input", str(tmp_path)], env={**os.environ, "QT_QPA_PLATFORM": "offscreen"},
        capture_output=True, text=True, check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
