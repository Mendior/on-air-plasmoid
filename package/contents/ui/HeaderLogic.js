/*
 *  SPDX-FileCopyrightText: 2026 Egon Greenberg
 *
 *  SPDX-License-Identifier: LGPL-2.0-or-later
 */
// What HeaderAsk puts on curl's command line and what its answer means.
// Pure string logic, no network, under qmltestrunner. One command is one
// request and ends at the response headers; a redirect is a new command, so
// that where it goes is judged first.
.pragma library
.import "HostGuard.js" as HostGuard
.import "PodcastLogic.js" as PodcastLogic
.import "RecLogic.js" as RecLogic

var MAX_HOPS = 20;
// sh -c takes its command as one argument of at most 128 KiB, and a command
// that cannot start is never answered.
var MAX_COMMAND = 40000;

// curl before 8.4, or none at all, is not asked: exit 127, "cannot ask".
function _guard(tag) {
    return ": HEADER_ASK " + tag + "; case $(curl -q -V) in ''|'curl '[0-7].*|'curl 8.'[0-3].*) exit 127;; esac; ";
}

function fitCommand(tag) {
    return _guard(tag) + "printf '000\\n\\n\\n\\n\\n'";
}

// The address as XMLHttpRequest would put it on the wire (measured on Qt
// 6.12.1): curl sends spaces and non-ASCII as they are.
function wireAddress(address) {
    var m = /^([a-z][a-z0-9+.-]*:\/\/[^\/?#]*)([\s\S]*)$/i.exec(String(address));
    if (!m) return String(address);
    var rest = m[2].replace(/%(?![0-9a-f]{2})/gi, "%25")
                   .replace(/[\ud800-\udbff][\udc00-\udfff]|[^\x21-\x7e]|["<>\\^`{|}]/g, function(c) {
                       try { return encodeURIComponent(c); } catch (e) { return "%EF%BF%BD"; }
                   });
    return m[1] + rest;
}

// Any account on the computer can read a command line, and an address may carry
// a listener's key, so curl reads it from fd 4, and the cookie jar from stdin.
// Quoted, a here-document expands nothing, and the address is one line that
// starts with "url", so it cannot be the word that ends it.
function _handed(jar) {
    return " 4<<'ONAIR_URL'" + (jar ? " <<'ONAIR_JAR'" : "");
}

function _papers(address, jar) {
    return "\n" + RecLogic.captureConfig(wireAddress(address), false) + "\nONAIR_URL"
        + (jar ? "\n" + jar.replace(/\n?$/, "\n") + "ONAIR_JAR" : "");
}

// "" for an address that is not asked: not http or https, holding a control
// character, or too long. jar is the cookie file the hop before printed,
// "" for none.
function command(tag, address, agent, ms, jar) {
    // A line break would give curl's config a second line, another order to it.
    if (!/^https?:\/\//i.test(address) || /[\x00-\x1f\x7f]/.test(address)) return "";
    var cmd = _guard(tag)
        + "exec curl -q -g -s -I -X GET --proto '=http,https' -m " + (Math.max(1, ms) / 1000).toFixed(3)
        + " -o /dev/null -w '%{http_code}\\n%{url_effective}\\n%{redirect_url}\\n%header{content-length}"
        + "\\n%{content_type}\\n' -c - " + (jar ? "-b - " : "")
        + "-A " + PodcastLogic.shQuote(agent) + " -K /dev/fd/4" + _handed(jar) + _papers(address, jar);
    return cmd.length <= MAX_COMMAND ? cmd : "";
}

// A GET whose body is read, no further than limit bytes: head closes the pipe
// one byte past them, curl leaves with it and takes the connection along,
// which abort() never managed. curl's fields, cookie jar and exit code go to
// stderr and the body alone to stdout, as base64 where bytes is set. headers
// are the caller's, as XMLHttpRequest would send them.
function bodyCommand(tag, address, headers, ms, jar, limit, bytes) {
    if (!/^https?:\/\//i.test(address) || /[\x00-\x1f\x7f]/.test(address)) return "";
    var words = "";
    for (var name in headers) {
        words += name.toLowerCase() === "user-agent" ? "-A " + PodcastLogic.shQuote(headers[name]) + " "
            : "-H " + PodcastLogic.shQuote(name + ": " + headers[name]) + " ";
    }
    // The shell waits for the pipe to end with its whole command line in view,
    // so it becomes one that reads these lines from fd 5.
    var cmd = _guard(tag) + "exec sh /dev/fd/5 5<<'ONAIR_READ'\n"
        + "{ curl -q -g -s --compressed --proto '=http,https' -m "
        + (Math.max(1, ms) / 1000).toFixed(3)
        + " -o /dev/fd/3 -w '%{http_code}\\n%{url_effective}\\n%{redirect_url}\\n%{size_download}"
        + "\\n%{content_type}\\n%header{content-length}\\n' -c - "
        + (jar ? "-b - " : "") + words + "-K /dev/fd/4 >&2; echo \"exit $?\" >&2; } 3>&1" + _handed(jar)
        + " | head -c " + (limit + 1) + (bytes ? " | base64" : "") + _papers(address, jar) + "\nONAIR_READ";
    return cmd.length <= MAX_COMMAND ? cmd : "";
}

// status: the HTTP code, 0 where no server answered, -1 where it could not
// be asked at all.
function unanswered(status) {
    return { status: status, url: "", next: "", length: -1, type: "", jar: "",
             timedOut: false, barred: false, unfit: false };
}

// The answer to a hop that is not sent: out of time, too long for a command
// line, or no web address.
function unasked(url, left) {
    var said = unanswered(left > 0 && /^https?:\/\//i.test(url) ? -1 : 0);
    said.timedOut = left <= 0;
    return said;
}

// One curl run. Exit 2 and 4 are an option or a feature this curl lacks, 5 and
// 97 a proxy from the environment that cannot be used, 77 a CA bundle it cannot
// read, 126 and 127 no curl to run.
function reply(exitCode, exitStatus, stdout) {
    var lines = String(stdout || "").split("\n");
    var said = unanswered(-1);
    said.unfit = exitStatus !== 0 || lines.length < 6 || [2, 4, 5, 77, 97, 126, 127].indexOf(exitCode) >= 0;
    if (said.unfit) return said;
    said.status = parseInt(lines[0], 10) || 0;
    // curl names the address it was given even when nothing answered.
    if (said.status !== 0) said.url = lines[1];
    said.next = lines[2];
    if (/^\d+$/.test(lines[3])) said.length = Number(lines[3]);
    said.type = lines[4];
    said.jar = lines.slice(5).join("\n");
    said.timedOut = exitCode === 28;
    return said;
}

// One bodyCommand run: what reply() gives, and body (text, or base64 where
// asked), cut (over the limit), unreached (curl got no answer it could read)
// and failed (the answer broke off or ran out of time). An answer here is what
// XMLHttpRequest calls one, measured on Qt 6.12.1: a short Content-Length or
// chunk is none, a connection reset after the body is one.
function bodyReply(exitCode, exitStatus, stdout, stderr, limit) {
    var lines = String(stderr || "").replace(/\n+$/, "").split("\n");
    var ran = /^exit (\d+)$/.exec(lines[lines.length - 1]);
    var code = ran ? Number(ran[1]) : exitCode;
    var said = unanswered(-1);
    said.body = String(stdout || "");
    // Exit 23 with nothing read is no head to read it, or no /dev/fd.
    said.unfit = exitStatus !== 0 || !ran || lines.length < 7 || (code === 23 && said.body === "")
        || [2, 4, 5, 77, 97, 126, 127].indexOf(code) >= 0;
    if (said.unfit) return said;
    said.status = parseInt(lines[0], 10) || 0;
    if (said.status !== 0) said.url = lines[1];
    said.next = lines[2];
    said.type = lines[4];
    if (/^\d+$/.test(lines[5])) said.length = Number(lines[5]);
    said.jar = lines.slice(6, -1).join("\n");
    said.cut = code === 23 || Number(lines[3]) > limit;
    said.timedOut = code === 28;
    // 61 is an encoding curl does not know, which Qt hands through as it is.
    said.unreached = (said.status === 0 && !said.timedOut) || code === 61;
    said.failed = !said.cut && code !== 0 && code !== 56;
    return said;
}

// base64, line breaks and all, back into bytes.
function bytesOf(base64) {
    var text = String(base64).replace(/[^A-Za-z0-9+\/]/g, "");
    var out = new Uint8Array(Math.floor(text.length * 3 / 4));
    var bits = 0, held = 0, at = 0;
    for (var i = 0; i < text.length; i++) {
        var c = text.charCodeAt(i);
        bits = (bits << 6) | (c >= 97 ? c - 71 : c >= 65 ? c - 65 : c >= 48 ? c + 4 : c === 43 ? 62 : 63);
        held += 6;
        if (held >= 8) {
            held -= 8;
            out[at++] = (bits >> held) & 255;
        }
    }
    return out;
}

// What one hop's answer leads to: { next } to ask on, or { answer } to hand
// back. Followed is what XMLHttpRequest follows (301, 302, 303, 307 and 308,
// measured on Qt 6.12.1; curl -L takes every 3xx), and never into private
// space the question was not already about.
function step(said, asked, hops) {
    // Unredirected, the end is the address as the caller spelled it.
    if (hops === 0 && said.url !== "") said.url = asked;
    if (!/^30[12378]$/.test(said.status) || !/^https?:\/\//i.test(said.next) || hops >= MAX_HOPS)
        return { next: "", answer: said };
    if (said.jar.length > MAX_COMMAND / 2) {
        said.status = -1;
        return { next: "", answer: said };
    }
    var host = HostGuard.hostOf(said.next);
    if (HostGuard.isPrivateHost(host) && host !== HostGuard.hostOf(asked)) {
        said.url = said.next;
        said.barred = true;
        return { next: "", answer: said };
    }
    return { next: said.next };
}

// Whether the address is worth reading with XMLHttpRequest, which takes a
// body to its end: a page, a picture or a playlist, or anything short. A
// stream has no end, and neither has the silence of a server that says
// nothing. Where curl could not be asked, it is read as it always was.
function worthReading(said) {
    if (said.status < 0) return true;
    if (said.barred) return false;
    if (said.status === 0) return !said.timedOut;
    var mime = said.type.split(";")[0].trim().toLowerCase();
    return (said.length >= 0 && said.length <= 1048576) || /^(text|image)\/|html|xml|json|mpeg-?url|pls|playlist/.test(mime);
}
