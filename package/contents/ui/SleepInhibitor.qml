/*
 *  SPDX-FileCopyrightText: 2026 Egon Greenberg
 *
 *  SPDX-License-Identifier: LGPL-2.0-or-later
 */

import org.kde.guiaddons as KGuiAddons

KGuiAddons.SystemInhibitor {
    // Suspend prevents automatic sleep/hibernate. Idle is deliberately not
    // included, so Plasma remains free to lock the screen while audio plays.
    types: KGuiAddons.SystemInhibitor.Suspend
    enabled: true
    reason: i18n("OnAir: Audio playback")
}
