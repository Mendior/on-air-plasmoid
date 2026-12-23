// SPDX-FileCopyrightText: 2026 Egon Greenberg
// SPDX-License-Identifier: LGPL-2.0-or-later
import QtQuick
import QtTest
import Qt.labs.folderlistmodel
import "../../package/contents/ui"

TestCase {
    id: tc
    name: "SavedFile"
    property string opened: ""
    property int freed: 0
    FolderListModel {
        id: files
        folder: Qt.resolvedUrl(".")
        nameFilters: ["tst_savedfile.qml", "tst_playerwindow.qml"]
        showDirs: false
    }
    LibraryReveal { id: selection; folderModel: files }
    Component {
        id: message
        SavedFileNotice {
            onRevealRequested: path => tc.opened = path
            Component.onDestruction: tc.freed++
        }
    }

    function test_a_notification_that_has_closed_is_freed() {
        // One is made for every saved file, and a widget runs for weeks.
        var notice = message.createObject(tc, { filePath: "/Music/a.flac", actionLabel: "Show" });
        var before = tc.freed;
        notice.actions[0].activated();
        wait(0);
        compare(tc.freed, before, "freed while its button could still be pressed");
        notice.closed();
        tryCompare(tc, "freed", before + 1);
    }

    function test_each_notification_keeps_its_file() {
        var first = createTemporaryObject(message, tc, { filePath: "/Music/First #2.mp3", actionLabel: "Show" });
        var last = createTemporaryObject(message, tc, { filePath: "/Music/Last?.aac", actionLabel: "Show" });
        compare(first.actions.length, 1);
        last.defaultAction.activated();
        compare(tc.opened, "/Music/Last?.aac");
        first.actions[0].activated();
        compare(tc.opened, "/Music/First #2.mp3");
    }

    function test_select_an_older_file_and_clear_a_missing_one() {
        tryCompare(files, "count", 2);
        var older = files.get(1, "filePath");
        selection.selectFile(older);
        compare(selection.row, 1);
        var equivalent = older.replace(/\/([^/]+)$/, "/.//$1");
        selection.selectFile(equivalent);
        compare(selection.row, 1, "A trailing dot on the music directory still refers to this file");
        selection.selectFile("/different/" + files.get(1, "fileName"));
        compare(selection.row, -1, "Another folder can contain a recording with the same name");
        selection.selectFile(older + ".gone");
        compare(selection.row, -1);
        compare(selection.filePath, older + ".gone");
        selection.selectFile("");
        compare(selection.filePath, "");
    }
}
