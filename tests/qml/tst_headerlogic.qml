// SPDX-FileCopyrightText: 2026 Egon Greenberg
// SPDX-License-Identifier: LGPL-2.0-or-later
// What HeaderAsk puts on a command line and what it makes of curl's answer.
// The same commands run against local servers in tests/test_header_ask.py.
import QtQuick
import QtTest
import "../../package/contents/ui/HeaderLogic.js" as HeaderLogic

TestCase {
    name: "HeaderLogic"

    function command(address, jar) {
        return HeaderLogic.command("t.1", address, "OnAir/1", 1500, jar || "");
    }

    // One curl run's output: the five fields -w asks for, then the cookie jar.
    function printed(code, url, next, length, type, jar) {
        return [code, url, next, length, type, jar || ""].join("\n");
    }

    function answer(status, fields) {
        const said = HeaderLogic.unanswered(status);
        for (const key in fields) said[key] = fields[key];
        return said;
    }

    function test_the_address_goes_on_the_wire_as_XMLHttpRequest_sends_it_data() {
        return [
            { tag: "plain", address: "http://radio.example:8000/live?x=1&y=2", wire: "http://radio.example:8000/live?x=1&y=2" },
            { tag: "space", address: "http://radio.example/my stream", wire: "http://radio.example/my%20stream" },
            { tag: "accent", address: "http://radio.example/p\u00e4ike", wire: "http://radio.example/p%C3%A4ike" },
            { tag: "emoji", address: "http://radio.example/\ud83d\udcfb", wire: "http://radio.example/%F0%9F%93%BB" },
            { tag: "half a surrogate", address: "http://radio.example/\ud800", wire: "http://radio.example/%EF%BF%BD" },
            { tag: "escapes stay", address: "http://radio.example/a%2Fb%20c", wire: "http://radio.example/a%2Fb%20c" },
            { tag: "lone percent", address: "http://radio.example/100%", wire: "http://radio.example/100%25" },
            { tag: "newline", address: "http://radio.example/a\nb", wire: "http://radio.example/a%0Ab" },
            { tag: "braces", address: "http://radio.example/{a}|\\^`\"<>", wire: "http://radio.example/%7Ba%7D%7C%5C%5E%60%22%3C%3E" },
            { tag: "the host is left alone", address: "http://user@[::1]:80/a b", wire: "http://user@[::1]:80/a%20b" },
            { tag: "quotes and dollar stay", address: "http://radio.example/it's$(x)[1]", wire: "http://radio.example/it's$(x)[1]" },
        ];
    }

    function test_the_address_goes_on_the_wire_as_XMLHttpRequest_sends_it(data) {
        compare(HeaderLogic.wireAddress(data.address), data.wire);
    }

    function test_only_a_web_address_gets_a_command_line() {
        for (const bad of ["ftp://radio.example/a", "file:///etc/passwd", "javascript:alert(1)", "-o/tmp/x",
                           "--version", " http://radio.example/", "http:/radio.example", ""])
            compare(command(bad), "", bad);
        verify(command("HTTPS://radio.example/a") !== "");
    }

    function test_no_word_from_outside_can_run() {
        const cmd = HeaderLogic.command("t.1", "http://radio.example/it's $(reboot) -x", "On'Air", 1500, "");
        verify(cmd.indexOf(" -A 'On'\\''Air' ") >= 0, cmd);
        // The address is a line of curl's config in a quoted here-document,
        // which expands nothing.
        verify(cmd.endsWith(" -K /dev/fd/4 4<<'ONAIR_URL'\nurl = \"http://radio.example/it's%20$(reboot)%20-x\"\nONAIR_URL"), cmd);
    }

    function test_the_address_is_no_word_of_curl() {
        const words = command("http://radio.example/a?key=secret").split("\n")[0];
        verify(words.indexOf("radio.example") < 0 && words.indexOf("secret") < 0, words);
        verify(words.indexOf(" --url ") < 0, words);
    }

    function test_a_quote_or_a_backslash_cannot_end_the_address_early() {
        const cmd = command("http://a\"b\\c.example/x");
        verify(cmd.indexOf("\nurl = \"http://a\\\"b\\\\c.example/x\"\n") > 0, cmd);
    }

    function test_an_address_with_a_control_character_gets_no_command_line() {
        for (const bad of ["http://radio.example/a\nb", "http://radio.example\noutput = x", "http://radio.example/a\r",
                           "http://radio.example/\ta", "http://radio.example/a\u0000", "http://radio.example/\u007f",
                           "http://radio.example\nONAIR_URL\nreboot"])
            compare(command(bad), "", JSON.stringify(bad));
    }

    function test_the_question_ends_at_the_headers_and_follows_nothing_by_itself() {
        const cmd = command("http://radio.example/a");
        verify(cmd.indexOf(": HEADER_ASK t.1; ") === 0, cmd);
        verify(cmd.indexOf("exec curl -q -g -s -I -X GET ") > 0, cmd);
        verify(cmd.indexOf(" --proto '=http,https' ") > 0, cmd);
        verify(cmd.indexOf(" -m 1.500 ") > 0, cmd);
        verify(!/ (-L|--location) /.test(cmd), cmd);
    }

    function test_a_curl_older_than_8_4_is_not_asked() {
        const cmd = command("http://radio.example/a");
        verify(cmd.indexOf("case $(curl -q -V) in ''|'curl '[0-7].*|'curl 8.'[0-3].*) exit 127;; esac; ") > 0, cmd);
        verify(HeaderLogic.fitCommand("t").indexOf("case $(curl -q -V) in ") > 0);
        const said = HeaderLogic.reply(0, 0, "000\n\n\n\n\n");
        compare(said.unfit, false);
    }

    function test_cookies_go_in_and_come_back_through_the_shell() {
        const jar = "127.0.0.1\tFALSE\t/\tFALSE\t0\tk\t$(reboot)'\n";
        const cmd = command("http://radio.example/a", jar);
        verify(cmd.indexOf(" -c - -b - ") > 0, cmd);
        // The quoted here-document expands nothing, and a cookie line has tabs,
        // so none of them can end it early. Its body follows the address's.
        verify(cmd.indexOf(" 4<<'ONAIR_URL' <<'ONAIR_JAR'\n") > 0, cmd);
        verify(cmd.endsWith("\nONAIR_URL\n" + jar + "ONAIR_JAR"), cmd);
        const bare = command("http://radio.example/a");
        verify(bare.indexOf(" -c - ") > 0 && bare.indexOf(" -b ") < 0 && bare.indexOf("ONAIR_JAR") < 0, bare);
    }

    function body(jar, bytes) {
        return HeaderLogic.bodyCommand("t.1", "http://radio.example/a b", { "User-Agent": "On'Air", "Accept": "text/html" },
                                       4000, jar || "", 1000, bytes === true);
    }

    function test_a_body_is_cut_one_byte_past_its_limit_and_the_connection_with_it() {
        const cmd = body();
        verify(cmd.indexOf(": HEADER_ASK t.1; case $(curl -q -V) in ") === 0, cmd);
        // The shell that waits for the pipe reads the rest from fd 5, so nothing
        // of the question stands on its command line either.
        verify(cmd.indexOf(" exec sh /dev/fd/5 5<<'ONAIR_READ'\n{ curl -q -g -s --compressed --proto '=http,https' -m 4.000 -o /dev/fd/3 ") > 0, cmd);
        verify(cmd.indexOf("\\n%{content_type}\\n%header{content-length}\\n' -c - ") > 0, cmd);
        verify(cmd.indexOf(" -A 'On'\\''Air' -H 'Accept: text/html' -K /dev/fd/4 >&2; echo \"exit $?\" >&2; } 3>&1 4<<'ONAIR_URL' | head -c 1001\n") > 0, cmd);
        verify(cmd.endsWith("\nurl = \"http://radio.example/a%20b\"\nONAIR_URL\nONAIR_READ"), cmd);
        verify(body("", true).indexOf(" | head -c 1001 | base64\n") > 0, body("", true));
        const jar = "127.0.0.1\tFALSE\t/\tFALSE\t0\tk\tv\n";
        verify(body(jar).indexOf(" -c - -b - ") > 0, body(jar));
        verify(body(jar).indexOf(" 3>&1 4<<'ONAIR_URL' <<'ONAIR_JAR' | head -c 1001\n") > 0, body(jar));
        verify(body(jar).endsWith("\nONAIR_URL\n" + jar + "ONAIR_JAR\nONAIR_READ"), body(jar));
        for (const bad of ["http://radio.example/a\nb", "http://radio.example/a\u0000b", "http://radio.example/\u007f"])
            compare(HeaderLogic.bodyCommand("t.1", bad, {}, 4000, "", 1000, false), "", bad);
        compare(HeaderLogic.bodyCommand("t.1", "file:///etc/passwd", {}, 4000, "", 1000, false), "");
    }

    // curl's six fields, the cookie jar and its exit code, as stderr has them.
    function ran(code, size, exit, jar) {
        return [code, "http://radio.example/a", "", size, "", ""].join("\n") + "\n" + (jar || "") + "exit " + exit + "\n";
    }

    function test_what_a_body_run_leads_to_data() {
        return [
            { tag: "whole", exit: 0, out: "abc", err: ran("200", 3, 0), status: 200 },
            { tag: "cut at the limit", exit: 0, out: "a".repeat(1001), err: ran("200", 1001, 23), status: 200,
              cut: true },
            { tag: "longer than the limit", exit: 0, out: "a".repeat(1001), err: ran("200", 4096, 0), status: 200,
              cut: true },
            { tag: "stopped short", exit: 0, out: "ab", err: ran("200", 2, 18), status: 200, failed: true },
            { tag: "out of time", exit: 0, out: "ab", err: ran("200", 2, 28), status: 200, failed: true,
              timedOut: true },
            { tag: "reset after the body", exit: 0, out: "abc", err: ran("200", 3, 56), status: 200 },
            { tag: "an encoding of its own", exit: 0, out: "", err: ran("200", 0, 61), status: 200, unreached: true,
              failed: true },
            { tag: "nobody there", exit: 0, out: "", err: ran("000", 0, 7), status: 0, unreached: true,
              failed: true },
            { tag: "silent", exit: 0, out: "", err: ran("000", 0, 28), status: 0, timedOut: true, failed: true },
        ];
    }

    function test_what_a_body_run_leads_to(data) {
        const said = HeaderLogic.bodyReply(data.exit, 0, data.out, data.err, 1000);
        compare(said.unfit, false);
        compare(said.status, data.status);
        compare(said.body, data.out);
        compare(said.cut, data.cut === true);
        compare(said.failed, data.failed === true);
        compare(said.unreached, data.unreached === true);
        compare(said.timedOut, data.timedOut === true);
    }

    function test_a_body_run_that_cannot_ask_is_no_answer_data() {
        return [
            { tag: "curl too old", exit: 127, crashed: 0, out: "", err: "" },
            { tag: "unknown option", exit: 0, crashed: 0, out: "", err: ran("000", 0, 2) },
            { tag: "no /dev/fd", exit: 0, crashed: 0, out: "", err: ran("200", 0, 23) },
            { tag: "killed", exit: 0, crashed: 1, out: "a", err: ran("200", 1, 0) },
            { tag: "printed nothing", exit: 0, crashed: 0, out: "", err: "" },
        ];
    }

    function test_a_body_run_that_cannot_ask_is_no_answer(data) {
        const said = HeaderLogic.bodyReply(data.exit, data.crashed, data.out, data.err, 1000);
        compare(said.status, -1);
        compare(said.unfit, true);
    }

    function test_a_body_runs_cookies_and_redirect_come_back() {
        const err = "302\nhttp://radio.example/a\nhttp://radio.example/b\n0\n\n\n# jar\nline\nexit 0\n";
        const said = HeaderLogic.bodyReply(0, 0, "", err, 1000);
        compare(said.next, "http://radio.example/b");
        compare(said.jar, "# jar\nline");
        compare(said.length, -1);
    }

    function test_a_body_runs_type_and_declared_length_come_back() {
        const err = "200\nhttp://radio.example/a\n\n2\nimage/svg+xml\n3145728\nexit 23\n";
        const said = HeaderLogic.bodyReply(0, 0, "ab", err, 1);
        compare(said.type, "image/svg+xml");
        compare(said.length, 3145728);
        verify(said.cut);
    }

    function test_bytes_come_back_from_base64_as_they_went_in() {
        compare(Array.from(HeaderLogic.bytesOf("iVBORw0KGgoAAAAN\n")),
                [0x89, 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A, 0, 0, 0, 13]);
        compare(Array.from(HeaderLogic.bytesOf("/w==")), [255]);
        compare(Array.from(HeaderLogic.bytesOf("+/8=")), [251, 255]);
        compare(HeaderLogic.bytesOf("").length, 0);
    }

    function test_a_command_the_system_cannot_start_is_not_built() {
        // sh -c takes one argument of at most 128 KiB; the executable source
        // never answers for a command that does not start.
        compare(command("http://radio.example/" + "a".repeat(100000)), "");
    }

    function test_a_curl_that_cannot_ask_is_no_answer_data() {
        return [
            { tag: "missing or too old", code: 127, crashed: 0, out: "" },
            { tag: "unknown option", code: 2, crashed: 0, out: "" },
            { tag: "feature not built in", code: 4, crashed: 0, out: printed("000", "u", "", "", "") },
            { tag: "no CA bundle", code: 77, crashed: 0, out: printed("000", "u", "", "", "") },
            { tag: "proxy name unknown", code: 5, crashed: 0, out: printed("000", "u", "", "", "") },
            { tag: "proxy refused us", code: 97, crashed: 0, out: printed("000", "u", "", "", "") },
            { tag: "not executable", code: 126, crashed: 0, out: "" },
            { tag: "killed", code: 0, crashed: 1, out: printed("200", "u", "", "", "audio/mpeg") },
            { tag: "printed nothing", code: 0, crashed: 0, out: "" },
        ];
    }

    function test_a_curl_that_cannot_ask_is_no_answer(data) {
        const said = HeaderLogic.reply(data.code, data.crashed, data.out);
        compare(said.status, -1);
        compare(said.url, "");
        compare(said.unfit, true);
    }

    function test_what_curl_printed() {
        let said = HeaderLogic.reply(0, 0, printed("200", "http://radio.example/a", "", "1234", "audio/mpeg", "# jar\nline\n"));
        compare(said.status, 200);
        compare(said.url, "http://radio.example/a");
        compare(said.next, "");
        compare(said.length, 1234);
        compare(said.type, "audio/mpeg");
        compare(said.jar, "# jar\nline\n");
        compare(said.timedOut, false);
        compare(said.unfit, false);
        said = HeaderLogic.reply(0, 0, printed("302", "http://radio.example/a", "http://radio.example/b", "0", ""));
        compare(said.next, "http://radio.example/b");
        compare(said.length, 0);
        said = HeaderLogic.reply(0, 0, printed("200", "http://radio.example/a", "", "", "text/plain"));
        compare(said.length, -1);
    }

    function test_silence_and_a_refused_connection_are_status_0() {
        let said = HeaderLogic.reply(28, 0, printed("000", "http://radio.example/a", "", "", ""));
        compare(said.status, 0);
        compare(said.url, "");
        compare(said.timedOut, true);
        compare(said.unfit, false);
        said = HeaderLogic.reply(7, 0, printed("000", "http://radio.example/a", "", "", ""));
        compare(said.status, 0);
        compare(said.timedOut, false);
        said = HeaderLogic.unanswered(0);
        compare(said.status, 0);
        compare(said.url, "");
    }

    function test_a_question_that_is_not_sent() {
        // A web address too long for a command line cannot be asked: that is
        // not the server's silence.
        compare(HeaderLogic.unasked("http://radio.example/" + "a".repeat(100000), 3000).status, -1);
        compare(HeaderLogic.unasked("ftp://radio.example/a", 3000).status, 0);
        const late = HeaderLogic.unasked("http://radio.example/a", 0);
        compare(late.status, 0);
        compare(late.timedOut, true);
    }

    function test_only_the_redirects_XMLHttpRequest_follows_data() {
        return [301, 302, 303, 307, 308].map(c => ({ tag: String(c), code: c, on: true }))
            .concat([200, 300, 304, 305, 306, 404].map(c => ({ tag: String(c), code: c, on: false })));
    }

    function test_only_the_redirects_XMLHttpRequest_follows(data) {
        const said = answer(data.code, { url: "http://a.example/x", next: "http://b.example/y" });
        const step = HeaderLogic.step(said, "http://a.example/x", 0);
        compare(step.next, data.on ? "http://b.example/y" : "");
    }

    function test_private_space_is_entered_only_where_the_question_already_was_data() {
        const open = "http://radio.example/x", home = "http://192.168.1.5:8000/list.m3u";
        return [
            { tag: "loopback", asked: open, next: "http://127.0.0.1/a", follow: false },
            { tag: "router", asked: open, next: "http://192.168.1.1/a", follow: false },
            { tag: "ipv6", asked: open, next: "http://[::1]/a", follow: false },
            { tag: "localhost", asked: open, next: "http://localhost:80/a", follow: false },
            { tag: "decimal", asked: open, next: "http://2130706433/a", follow: false },
            { tag: "userinfo", asked: open, next: "http://radio.example@10.0.0.5/a", follow: false },
            { tag: "the home server again", asked: home, next: "http://192.168.1.5:8000/stream", follow: true },
            { tag: "the home server, another port", asked: home, next: "http://192.168.1.5:9000/stream", follow: true },
            { tag: "another home server", asked: home, next: "http://192.168.1.6/stream", follow: false },
            { tag: "home to the open net", asked: home, next: "https://radio.example/a", follow: true },
            { tag: "open to open", asked: open, next: "https://cdn.example/a", follow: true },
        ];
    }

    function test_private_space_is_entered_only_where_the_question_already_was(data) {
        const step = HeaderLogic.step(answer(302, { url: data.asked, next: data.next }), data.asked, 0);
        compare(step.next, data.follow ? data.next : "");
        if (data.follow) return;
        // The callers judge the end by its address, and it is the private one.
        compare(step.answer.url, data.next);
        compare(step.answer.barred, true);
        compare(step.answer.status, 302);
    }

    function test_the_chain_stops_at_another_scheme_and_after_twenty_hops() {
        let step = HeaderLogic.step(answer(302, { url: "http://a.example/x", next: "ftp://a.example/y" }),
                                    "http://a.example/x", 0);
        compare(step.next, "");
        compare(step.answer.status, 302);
        step = HeaderLogic.step(answer(302, { url: "http://a.example/x", next: "http://a.example/y" }),
                                "http://a.example/x", 20);
        compare(step.next, "");
        step = HeaderLogic.step(answer(302, { url: "http://a.example/x", next: "http://a.example/y" }),
                                "http://a.example/x", 19);
        compare(step.next, "http://a.example/y");
    }

    function test_an_unredirected_answer_names_the_address_as_it_was_asked() {
        let step = HeaderLogic.step(answer(200, { url: "http://a.example/my%20mount" }), "http://a.example/my mount", 0);
        compare(step.answer.url, "http://a.example/my mount");
        step = HeaderLogic.step(answer(200, { url: "http://b.example/x" }), "http://a.example/x", 1);
        compare(step.answer.url, "http://b.example/x");
    }

    function test_a_hoard_of_cookies_is_no_answer() {
        const step = HeaderLogic.step(answer(302, { url: "http://a.example/x", next: "http://a.example/y",
                                                    jar: "x".repeat(40000) }), "http://a.example/x", 0);
        compare(step.next, "");
        compare(step.answer.status, -1);
    }

    function test_only_what_has_an_end_is_read_data() {
        return [
            { tag: "stream", status: 200, type: "audio/mpeg", worth: false },
            { tag: "video stream", status: 200, type: "video/mp2t", worth: false },
            { tag: "ogg stream", status: 200, type: "application/ogg", worth: false },
            { tag: "m3u", status: 200, type: "audio/x-mpegurl", worth: true },
            { tag: "hls", status: 200, type: "application/vnd.apple.mpegurl", worth: true },
            { tag: "pls", status: 200, type: "audio/x-scpls; charset=utf-8", worth: true },
            { tag: "pls+xml", status: 200, type: "application/pls+xml", worth: true },
            { tag: "another playlist name", status: 200, type: "application/x-winamp-playlist", worth: true },
            { tag: "page", status: 200, type: "text/html", worth: true },
            { tag: "xhtml", status: 200, type: "Application/XHTML+XML", worth: true },
            { tag: "json", status: 200, type: "application/json", worth: true },
            { tag: "picture", status: 200, type: "image/png", worth: true },
            { tag: "svg", status: 200, type: "image/svg+xml", worth: true },
            { tag: "small and whole", status: 200, type: "audio/mpeg", length: 500, worth: true },
            { tag: "a long file", status: 200, type: "audio/mpeg", length: 2000000, worth: false },
            { tag: "nameless and endless", status: 200, type: "", worth: false },
            { tag: "bytes without end", status: 200, type: "application/octet-stream", worth: false },
            { tag: "error page", status: 404, type: "text/html", worth: true },
            { tag: "refused or ICY", status: 0, type: "", worth: true },
            { tag: "silent", status: 0, type: "", timedOut: true, worth: false },
            { tag: "no usable curl", status: -1, type: "", worth: true },
            { tag: "a door into the LAN", status: 302, type: "text/html", barred: true, worth: false },
        ];
    }

    function test_only_what_has_an_end_is_read(data) {
        const said = answer(data.status, { type: data.type, timedOut: data.timedOut === true,
                                           barred: data.barred === true });
        if (data.length !== undefined) said.length = data.length;
        compare(HeaderLogic.worthReading(said), data.worth);
    }
}
