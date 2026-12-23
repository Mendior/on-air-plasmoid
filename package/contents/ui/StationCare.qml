// SPDX-FileCopyrightText: 2026 Egon Greenberg
// SPDX-License-Identifier: LGPL-2.0-or-later
import QtQuick
import "StationHealth.js" as StationHealth
import "SearchLogic.js" as SearchLogic

// Keep the failed selection independent of the popup and list positions.
QtObject {
    id: care
    required property var stations
    required property var config
    property var problem: null
    readonly property int index: {
        if (problem) {
            for (let i = 0; i < stations.count; ++i) {
                const row = stations.get(i)
                if (row.hostname === problem.url && row.name === problem.name) return i
            }
        }
        return -1
    }

    function key(name, url) {
        return Qt.md5(JSON.stringify([name, url]))
    }

    function recurring(name, url) {
        return StationHealth.recurring(config.stationFailures, key(name, url), Date.now())
    }

    // Tags on a namesake say nothing about the station that failed.
    function report(run, reason, connected) {
        const same = run.rows.find(r => r && (r.url === run.orig || r.url_resolved === run.orig))
        problem = {name: run.name, url: run.orig, reason: reason,
                   query: SearchLogic.similarQuery(run.name, same?.tags, run.profile.country)}
        if (connected && reason !== "directory" && index >= 0)
            config.stationFailures = StationHealth.record(config.stationFailures, key(run.name, run.orig), Date.now())
    }

    function heard(name, url) {
        if (problem && problem.url === url && problem.name === name) dismiss()
        const id = key(name, url)
        if ((config.stationFailures || "").includes(id))
            config.stationFailures = StationHealth.clear(config.stationFailures, id)
    }

    function dismiss() { problem = null }
}
