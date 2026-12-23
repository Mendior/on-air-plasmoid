// SPDX-FileCopyrightText: 2026 Egon Greenberg
// SPDX-License-Identifier: LGPL-2.0-or-later
import org.kde.notification

// A wake-up's notice, with a Stop on it: a listener half asleep reaches for
// the notice, not for the panel. What the Stop does is the alarm's to say.
Notification {
    id: notice
    required property string actionLabel
    required property var stopRadio
    componentName: "plasma_workspace"
    eventId: "notification"
    onClosed: destroy()
    actions: [NotificationAction {
        label: notice.actionLabel
        onActivated: notice.stopRadio()
    }]
}
