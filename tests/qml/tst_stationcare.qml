// SPDX-FileCopyrightText: 2026 Egon Greenberg
// SPDX-License-Identifier: LGPL-2.0-or-later
import QtQuick
import QtTest
import "../../package/contents/ui" as Ui
import "../../package/contents/ui/StationHealth.js" as Health

TestCase {
    name: "StationCare"
    ListModel { id: rows }
    QtObject { id: settings; property string stationFailures: "{}" }
    Ui.StationCare { id: care; stations: rows; config: settings }
    readonly property string url: "https://radio.example/live"
    readonly property string station: "Deep House Lounge"
    readonly property var outage: ({orig: url, name: station, profile: {}, rows: []})

    function init() {
        rows.clear()
        rows.append({name: station, hostname: url})
        settings.stationFailures = "{}"
        care.dismiss()
    }

    function test_network_trouble_is_not_a_station_history() {
        care.report(outage, "directory", true)
        verify(care.problem !== null)
        compare(care.problem.query, "deep house")
        compare(settings.stationFailures, "{}")
        care.report(outage, "missing", false)
        compare(settings.stationFailures, "{}")
    }

    function test_identity_survives_reordering_but_not_an_edit() {
        care.report(outage, "missing", true)
        compare(care.index, 0)
        rows.insert(0, {name: station, hostname: url + "2"})
        compare(care.index, 1)
        rows.setProperty(1, "name", "Another programme")
        compare(care.index, -1)
        care.dismiss()
        compare(care.problem, null)
        compare(rows.count, 2)
    }

    function test_only_the_stream_that_recovered_loses_its_mark() {
        const key = Qt.md5(JSON.stringify([station, url]))
        settings.stationFailures = Health.record("{}", key, Date.now() - 90000000)
        care.report(outage, "failed", true)
        verify(care.recurring(station, url))
        verify(!settings.stationFailures.includes("radio.example"))
        care.heard(station, url + "2")
        verify(care.problem !== null)
        verify(care.recurring(station, url))
        care.heard(station, url)
        compare(care.problem, null)
        verify(!care.recurring(station, url))
    }

    function test_only_an_identified_station_supplies_its_genre() {
        const other = {name: "My FM", orig: url, profile: {}, rows: [
            {url: url + "2", tags: "hip hop"}, {url: url, tags: "smooth jazz"}
        ]}
        care.report(other, "unverified", true)
        compare(care.problem.query, "smooth jazz")
    }
}
