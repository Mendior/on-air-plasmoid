// SPDX-FileCopyrightText: 2026 Egon Greenberg
// SPDX-License-Identifier: LGPL-2.0-or-later
import org.kde.notification

Notification {
    id: notice
    required property string filePath
    required property string actionLabel
    signal revealRequested(string path)
    componentName: "plasma_workspace"
    eventId: "notification"
    onClosed: destroy()
    defaultAction: NotificationAction {
        label: notice.actionLabel
        onActivated: notice.revealRequested(notice.filePath)
    }
    actions: [NotificationAction {
        label: notice.actionLabel
        onActivated: notice.revealRequested(notice.filePath)
    }]
}
