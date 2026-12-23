/*
 *  SPDX-FileCopyrightText: 2026 Egon Greenberg
 *
 *  SPDX-License-Identifier: LGPL-2.0-or-later
 */
// The station's logo on the record's label, cut to a circle. It is read the
// way the page's cover is read, so a logo on both is asked for once.

import QtQuick
import QtQuick.Effects

CoverImage {
    id: label

    // Read at up to 600 pixels and drawn at a quarter of that on a record
    // that turns: without smaller copies of it the fine lines shimmer.
    mipmap: true
    keeps: true
    layer.enabled: true
    layer.effect: MultiEffect {
        maskEnabled: true
        // The mask is drawn at the screen's own pixels (at 64 it was stretched
        // 3.7 times at 175%), and the edge keeps its anti-aliasing: the default
        // threshold keeps every covered pixel whole.
        maskThresholdMin: 0.5
        maskSpreadAtMin: 1.0
        maskSource: ShaderEffectSource {
            textureSize: Qt.size(Math.ceil(label.width * label.ratio), Math.ceil(label.height * label.ratio))
            sourceItem: Rectangle { width: label.width; height: label.height; radius: width / 2; color: "white" }
        }
    }
}
