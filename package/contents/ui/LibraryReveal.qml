// SPDX-FileCopyrightText: 2026 Egon Greenberg
// SPDX-License-Identifier: LGPL-2.0-or-later
import QtQuick
import Qt.labs.folderlistmodel
import "PathLogic.js" as PathLogic

QtObject {
    id: selection
    required property FolderListModel folderModel
    property string filePath: ""
    property int row: -1
    signal located(int index)

    function selectFile(path: string): void {
        filePath = path;
        refresh(true);
    }
    function refresh(requested: bool): void {
        const previous = row;
        const index = filePath && folderModel.status === FolderListModel.Ready
            ? folderModel.indexOf(PathLogic.fileUrl(filePath)) : -1;
        // FolderListModel.indexOf also matches the same name in a different directory.
        const requestedPath = filePath.replace(/\/+(?:\.\/+)*/g, "/");
        row = index >= 0 && folderModel.get(index, "filePath") === requestedPath ? index : -1;
        if (row >= 0 && (requested || row !== previous)) located(row);
    }
    readonly property Connections watcher: Connections {
        target: selection.folderModel
        function onStatusChanged() { selection.refresh(false); }
        function onCountChanged() { selection.refresh(false); }
        function onDataChanged() { selection.refresh(false); }
        function onModelReset() { selection.refresh(false); }
    }
}
