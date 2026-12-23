/*
 *  SPDX-FileCopyrightText: 2026 Egon Greenberg
 *
 *  SPDX-License-Identifier: LGPL-2.0-or-later
 */

import QtQuick
import org.kde.kirigami as Kirigami

// A search field that takes Ctrl+F only while its page is in front. The other
// pages stay visible to Qt, and two fields asking for the same keys got none.
Kirigami.SearchField {
    id: pageSearchField

    property bool inFront: true
    // The page is in front but shows something else where the field was, an
    // opened show's episodes for one. Ctrl+F asks the page for the field back.
    property bool hiddenByPage: false
    signal wanted()

    // Kirigami's own shortcut sleeps while the field is out of sight.
    Shortcut {
        sequences: [StandardKey.Find]
        enabled: pageSearchField.hiddenByPage
        onActivated: {
            pageSearchField.wanted()
            pageSearchField.forceActiveFocus(Qt.ShortcutFocusReason)
            pageSearchField.selectAll()
        }
    }

    // Kirigami 6.18 turned the one focus key into a list. Named in plain QML,
    // the list would keep the whole popup from loading on anything older.
    Component.onCompleted: {
        if ("focusSequences" in pageSearchField)
            pageSearchField["focusSequences"] = Qt.binding(() => pageSearchField.inFront ? [StandardKey.Find] : [])
        else
            pageSearchField["focusSequence"] = Qt.binding(() => pageSearchField.inFront ? StandardKey.Find : "")
    }
}
