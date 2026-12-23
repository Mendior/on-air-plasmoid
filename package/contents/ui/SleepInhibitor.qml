/*
 * SPDX-FileCopyrightText: 2026 Andreas Bontozoglou
 * SPDX-FileCopyrightText: 2026 Egon Greenberg
 * SPDX-License-Identifier: LGPL-2.0-or-later
 */
import QtQml
import org.kde.guiaddons as KGuiAddons

KGuiAddons.SystemInhibitor {
    types: KGuiAddons.SystemInhibitor.Suspend
    enabled: true
    reason: i18n("On Air is playing audio")
}
