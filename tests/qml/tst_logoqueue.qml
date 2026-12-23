// SPDX-FileCopyrightText: 2026 Egon Greenberg
// SPDX-License-Identifier: LGPL-2.0-or-later
// Which saved rows get a logo lookup and in what order they are started.
import QtQuick
import QtTest
import "../../package/contents/ui/LogoQueue.js" as LogoQueue
import "../../package/contents/ui/DoorLogic.js" as DoorLogic

TestCase {
    name: "LogoQueue"

    function row(name, logo) {
        return { name: name, hostname: "https://" + name + ".example/live", uuid: "id-" + name,
                 favicon: logo === undefined ? "" : logo }
    }
    function names(jobs) { return jobs.map(job => job.name) }

    function test_a_list_that_does_not_read_is_no_list() {
        compare(LogoQueue.parse("nonsense"), null)
        compare(LogoQueue.parse("{}"), null)
        compare(LogoQueue.parse(""), null)
        compare(LogoQueue.parse("[]"), [])
    }

    function test_a_row_without_a_web_logo_is_looked_up_once() {
        const rows = [row("A"), row("B", "https://b.example/logo.png"), null,
                      { name: "C", hostname: "", favicon: "" }, row("D", "null"),
                      row("E", "file:///tmp/e.png")]
        const tried = {}
        compare(names(LogoQueue.blankJobs(rows, tried)), ["A", "D", "E"])
        compare(LogoQueue.blankJobs(rows, tried), [], "asked twice in one session")
    }

    // The write compares what the row held when the question went out.
    function test_a_job_carries_the_row_it_was_made_from() {
        const made = row("A", "null")
        const job = LogoQueue.blankJobs([made], {})[0]
        compare(job.before, "null")
        compare(job.host, made.hostname)
        compare(job.uuid, "id-A")
        compare(job.key, DoorLogic.logoKey(made))
    }

    function test_three_rows_are_out_at_once() {
        const waiting = LogoQueue.blankJobs([row("A"), row("B"), row("C"), row("D")], {})
        compare(LogoQueue.take(waiting, 0).name, "A")
        compare(LogoQueue.take(waiting, 2).name, "B")
        compare(LogoQueue.take(waiting, 3), null, "a fourth")
        compare(names(waiting), ["C", "D"])
        compare(LogoQueue.take([], 0), null)
    }

    function test_the_rows_that_are_new_since_the_last_look() {
        compare(LogoQueue.added([row("A")], null), [], "the first look has nothing to compare with")
        const known = LogoQueue.keys([row("A"), row("B")])
        compare(names(LogoQueue.added([row("B"), null, row("C"), row("A")], known)), ["C"])
        // Another name on the same address is another station.
        const renamed = row("A")
        renamed.name = "Z"
        compare(names(LogoQueue.added([renamed], known)), ["Z"])
    }

    function test_what_the_listener_added_goes_ahead() {
        const waiting = LogoQueue.blankJobs([row("A"), row("B")], {})
        LogoQueue.enqueue(waiting, LogoQueue.blankJobs([row("C"), row("D")], {}, true))
        compare(names(waiting), ["C", "D", "A", "B"])
        LogoQueue.enqueue(waiting, LogoQueue.blankJobs([row("E")], {}, true))
        compare(names(waiting), ["E", "C", "D", "A", "B"], "one added by hand goes first")
    }

    function test_one_station_added_by_hand_does_not_wait_for_a_free_slot() {
        compare(LogoQueue.take(LogoQueue.blankJobs([row("E")], {}, true), 3).name, "E")
        compare(LogoQueue.take(LogoQueue.blankJobs([row("C"), row("D")], {}, true), 3), null)
    }

    function test_which_logos_on_disk_are_measured() {
        const logo = name => "https://" + name + ".example/logo.png"
        const rows = ["A", "B", "C", "D", "E", "F"].map(name => row(name, logo(name)))
        rows.push(row("G"), null)
        rows[4].active = false
        rows[5].favicon = "https://F.example/mark.svg?v=2"
        const cached = {}
        for (const r of rows.slice(0, 7)) if (r.favicon) cached[r.favicon] = "file:///cache/" + r.name
        delete cached[logo("B")]                    // not on disk yet
        const broken = {}
        broken[logo("C")] = true                     // the copy does not decode
        const asked = {}
        asked[DoorLogic.logoKey(rows[3])] = true     // had its question
        const jobs = LogoQueue.upgradeRows(rows, asked, cached, broken)
        compare(names(jobs), ["A"])
        compare(jobs[0].before, logo("A"))
        compare(jobs[0].logo, logo("A"))
        compare(jobs[0].file, "file:///cache/A")
        compare(jobs[0].upgrade, true)
        compare(jobs[0].added, false)
    }

    function test_while_the_list_settles_only_what_was_added_goes_out() {
        const waiting = LogoQueue.blankJobs([row("A")], {})
        compare(LogoQueue.take(waiting, 0, true), null)
        LogoQueue.enqueue(waiting, LogoQueue.blankJobs([row("C"), row("D")], {}, true))
        compare(LogoQueue.take(waiting, 0, true).name, "C")
    }
}
