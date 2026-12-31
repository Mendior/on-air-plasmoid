/*
 *  SPDX-FileCopyrightText: 2026 Egon Greenberg
 *
 *  SPDX-License-Identifier: LGPL-2.0-or-later
 */
// What a podcast feed MEANS — pure string decisions, no network, under
// qmltestrunner. A feed is hostile input: it arrives from an arbitrary
// server the user typed or a directory suggested, it may be HTML, broken
// XML, CDATA soup or a honeypot pointing its enclosures at the LAN. This
// file turns that into clean episode rows or refuses politely; the
// engine in main.qml only ever sees the survivors.
.pragma library
.import "HostGuard.js" as HostGuard
.import "TableLogic.js" as TableLogic

// ── text plumbing ────────────────────────────────────────────────────────

// One CDATA layer off. RSS titles routinely arrive as
// <![CDATA[Show — Episode 12]]>; nested CDATA is not legal XML and the
// leftovers of an attempt at it stay visibly weird rather than parsed.
function stripCdata(s) {
    var m = /^\s*<!\[CDATA\[([\s\S]*?)\]\]>\s*$/.exec(s || "")
    return m ? m[1] : (s || "")
}

// The five named entities XML guarantees plus numeric forms. Anything
// exotic stays literal — better a visible &ouml; than a homemade decoder
// with surprise behavior.
function decodeEntities(s) {
    return (s || "")
        .replace(/&#x([0-9a-fA-F]+);/g, function(_, h) {
            var c = parseInt(h, 16)
            return c > 0 && c <= 0x10FFFF ? String.fromCodePoint(c) : ""
        })
        .replace(/&#(\d+);/g, function(_, d) {
            var c = parseInt(d, 10)
            return c > 0 && c <= 0x10FFFF ? String.fromCodePoint(c) : ""
        })
        .replace(/&lt;/g, "<").replace(/&gt;/g, ">")
        .replace(/&quot;/g, '"').replace(/&apos;/g, "'")
        .replace(/&nbsp;/g, " ")
        .replace(/&amp;/g, "&")   // last, or double-encoded text over-decodes
}

function _cleanText(s) {
    return decodeEntities(stripCdata(s)).replace(/\s+/g, " ").trim()
}

// First <tag>…</tag> body inside a fragment, namespace-tolerant when
// asked ("itunes:duration" matches with or without the prefix — feeds
// disagree about it in the wild).
function _tagBody(fragment, tag) {
    var names = tag.indexOf(":") !== -1
        ? [tag, tag.split(":")[1]]
        : [tag]
    // indexOf and substring only — no regex touches the unbounded fragment.
    // The closing-tag probe that stood here first was a presence test, and a
    // single </title> sitting AHEAD of a wall of bare opens answered it while
    // the real pattern still restarted at every open (measured: 19.2 s at
    // 600 KiB, the same freeze the probe was built against). Each refinement
    // of the probe just moved the hole; a linear scan has nowhere to move it.
    var lower = fragment.toLowerCase()
    for (var i = 0; i < names.length; i++) {
        var name = names[i].toLowerCase()
        var from = 0
        while (true) {
            var open = lower.indexOf("<" + name, from)
            if (open === -1) break
            var next = lower.charAt(open + 1 + name.length)
            // ">" or whitespace ends the NAME; anything else is a longer tag
            // that merely shares the prefix (<titlex>).
            if (next !== ">" && !/^\s$/.test(next)) { from = open + 1; continue }
            var gt = lower.indexOf(">", open + 1 + name.length)
            if (gt === -1) break
            var close = lower.indexOf("</" + name + ">", gt + 1)
            // No close ahead of this open means none ahead of any later one.
            if (close === -1) break
            return fragment.substring(gt + 1, close)
        }
    }
    return ""
}

// One attribute out of a single tag's text, either quote style, any order.
function _attr(tagText, name) {
    var m = new RegExp(name + "\\s*=\\s*\"([^\"]*)\"", "i").exec(tagText)
    if (m) return m[1]
    m = new RegExp(name + "\\s*=\\s*'([^']*)'", "i").exec(tagText)
    return m ? m[1] : ""
}

// ── judgement calls ──────────────────────────────────────────────────────

// May this URL be fetched/downloaded at all? http(s) only, and never a
// private/loopback address in ANY spelling — a hostile feed must not be
// able to point the episode download (or the feed refresh) at the LAN.
// The judgement itself lives in HostGuard.js, shared with the search
// probe and the logo fetcher.
function urlAllowed(url) {
    if (!/^https?:\/\//i.test(url || "")) return false
    var host = HostGuard.hostOf(url)
    return host !== "" && !HostGuard.isPrivateHost(host)
}

// An enclosure the audio player can honestly attempt. Feeds omit the
// type often enough that an empty one passes; a declared non-audio type
// (video, PDF "bonus material") is refused.
function _enclosurePlayable(mime) {
    if (mime === "") return true
    if (/^audio\//i.test(mime)) return true
    return /^application\/octet-stream$/i.test(mime)
}

// itunes:duration wears three coats: plain seconds, m:ss, h:mm:ss.
// -1 = the feed did not say (never 0 — 0 is a real duration claim).
function parseDuration(s) {
    var t = (s || "").trim()
    if (t === "") return -1
    if (/^\d+$/.test(t)) return parseInt(t, 10)
    var m = /^(?:(\d+):)?(\d{1,2}):(\d{2})$/.exec(t)
    if (!m) return -1
    return (parseInt(m[1] || "0", 10) * 3600)
           + (parseInt(m[2], 10) * 60) + parseInt(m[3], 10)
}

// ── show notes ─────────────────────────────────────────────────────────
// Episode notes arrive as untrusted HTML (content:encoded / description).
// This turns them into ONE plain string that is safe to put in a
// PlainText Label — tags stripped, entities decoded, whitespace collapsed,
// length capped. The URL inside an <a href> is inlined as "text (url)" so
// links survive the strip and can be pulled back out; nothing here ever
// produces markup for a rich-text sink.
function notesToPlain(html, cap) {
    var lim = cap > 0 ? cap : 4000
    var s = String(html || "").replace(/<!--[\s\S]*?(?:-->|$)/g, "")
    // <a href="U">T</a> -> "T (U)" (or just "U" when the text IS the url).
    // The inner match is BOUNDED (not a greedy scan to end): an unclosed
    // <a> in a multi-megabyte notes block would otherwise scan quadratically
    // and freeze the UI — the bound keeps this linear whatever the feed
    // sends, without blindly truncating the note (which cut real text when
    // a huge leading tag, e.g. a data-URI image, straddled a byte cap).
    s = s.replace(/<a\b[^>]*?href\s*=\s*["']([^"']+)["'][^>]*>([\s\S]{0,4000}?)<\/a>/gi,
        function(_, url, text) {
            var t = text.replace(/<[^>]+>/g, "").trim()
            var u = url.trim()
            if (t === "" || t === u) return " " + u + " "
            return " " + t + " (" + u + ") "
        })
    // Quotes can contain angle brackets. Two native replacements keep a
    // long description from calling back into JavaScript for every tag.
    s = s.replace(/<(?:br|p|div|li|tr|h[1-6])(?:\s(?:[^<>"']|"[^"]*"|'[^']*')*)?\/?>/gi, "\n")
    s = s.replace(/<\/?[a-zA-Z][\w:.-]*(?:\s(?:[^<>"']|"[^"]*"|'[^']*')*)?\/?>/g, "")
    s = decodeEntities(s)
    s = s.replace(/[ \t\f\v]+/g, " ").replace(/\s*\n\s*/g, "\n")
         .replace(/\n{3,}/g, "\n\n").trim()
    if (s.length > lim) s = s.substring(0, lim).trim() + "…"
    return s
}

// The http(s) links inside plain notes, de-duplicated, order preserved.
// Trailing sentence punctuation is trimmed; the caller still gates each
// through HostGuard before opening. Capped so a link-farm note can't
// spawn a thousand rows.
function extractLinks(plain) {
    var re = /https?:\/\/[^\s<>()"']+/gi
    var seen = {}, out = [], m
    while ((m = re.exec(String(plain || ""))) !== null && out.length < 40) {
        var u = m[0].replace(/[.,;:!?)]+$/, "")
        if (!seen[u]) { seen[u] = true; out.push(u) }
    }
    return out
}

// The HH:MM:SS / MM:SS timestamps in plain notes, as {label, sec} for
// tap-to-seek. Only sensible times survive: minutes/seconds < 60, and a
// bare "M:SS" needs the colon so a price like "5:00" in prose is at least
// shaped like a time (podcasts write chapter marks this way). De-duped,
// capped, sorted by position of appearance.
function extractTimestamps(plain) {
    var re = /\b(?:(\d{1,2}):)?(\d{1,2}):(\d{2})\b/g
    var seen = {}, out = [], m
    var s = String(plain || "")
    while ((m = re.exec(s)) !== null && out.length < 200) {
        var h = m[1] === undefined ? 0 : parseInt(m[1], 10)
        var mi = parseInt(m[2], 10)
        var se = parseInt(m[3], 10)
        if (se >= 60) continue
        if (m[1] !== undefined && mi >= 60) continue
        var sec = h * 3600 + mi * 60 + se
        if (seen[sec]) continue
        seen[sec] = true
        out.push({ label: m[0], sec: sec })
    }
    return out
}

// ── the feed ─────────────────────────────────────────────────────────────

// The zone names RFC 822 allows, in minutes east of Greenwich.
var _RFC822_ZONES = { UT: 0, GMT: 0, Z: 0, EST: -300, EDT: -240, CST: -360,
                      CDT: -300, MST: -420, MDT: -360, PST: -480, PDT: -420 }
var _RFC822_MONTHS = ["jan", "feb", "mar", "apr", "may", "jun",
                      "jul", "aug", "sep", "oct", "nov", "dec"]

// A feed's pubDate as epoch milliseconds, 0 when it cannot be read.
//
// RSS dates are RFC 822, and Date.parse reads only part of that. Measured
// on Qt 6.12: "Tue, 03 Nov 2026 08:00:00 PDT" is NaN, and so are "UT", a
// day name spelled "Tues,", the wrong day name, no day name at all and a
// time without seconds, while EST, GMT and +0200 parse. Those episodes
// were listed without a date. The day name is not checked here, the RFC's
// zone names are looked up, and a time without a zone counts as UTC, as
// Qt already had it. Anything in another shape (ISO 8601, a zone name
// outside the RFC) is left to Date.parse.
function parseRfc822(text) {
    var s = String(text || "").replace(/\s+/g, " ").trim()
    // A date is some forty characters. The cap also keeps the pattern
    // below cheap on whatever a feed puts between its pubDate tags.
    if (s.length > 80) return 0
    var m = /^(?:[a-z]+[.,]? ?)?(\d{1,2}) ([a-z]{3})[a-z]*\.? (\d{2,4}) (\d{1,2}):(\d\d)(?::(\d\d))? ?(\S*)$/i.exec(s)
    if (m) {
        var day = parseInt(m[1], 10)
        var month = _RFC822_MONTHS.indexOf(m[2].toLowerCase())
        var year = parseInt(m[3], 10)
        // RFC 2822 4.3: two digits are 20xx up to 49 and 19xx from 50,
        // three digits are counted from 1900.
        if (m[3].length === 2) year += year < 50 ? 2000 : 1900
        else if (m[3].length === 3) year += 1900
        var hh = parseInt(m[4], 10)
        var mi = parseInt(m[5], 10)
        var ss = m[6] ? parseInt(m[6], 10) : 0
        var zone = m[7].toUpperCase()
        var num = /^([+-])(\d\d):?(\d\d)$/.exec(zone)
        var off = NaN
        if (zone === "")
            off = 0
        else if (num && parseInt(num[3], 10) < 60)
            off = (num[1] === "-" ? -1 : 1) * (parseInt(num[2], 10) * 60 + parseInt(num[3], 10))
        else if (_RFC822_ZONES.hasOwnProperty(zone))
            off = _RFC822_ZONES[zone]
        // Date.UTC rolls 31 February over into March. A day the month does
        // not have is no date, and reading the day back catches it.
        if (!isNaN(off) && month !== -1 && hh < 24 && mi < 60 && ss <= 60
            && new Date(Date.UTC(year, month, day)).getUTCDate() === day)
            return Date.UTC(year, month, day, hh, mi, ss) - off * 60000
    }
    var parsed = Date.parse(s)
    return isNaN(parsed) ? 0 : parsed
}

// One episode row from what parseFeed found for it: the item's own text,
// its enclosure tag, the vetted address and the date.
function _episodeRow(f) {
    var item = f.item
    var title = _cleanText(_tagBody(item, "title"))
    var guid = _cleanText(_tagBody(item, "guid"))
    // Notes: prefer the richer content:encoded, else description, else
    // the itunes summary — all untrusted HTML, sanitized to plain here.
    var rawNotes = _tagBody(item, "content:encoded")
    if (rawNotes === "") rawNotes = _tagBody(item, "description")
    if (rawNotes === "") rawNotes = _tagBody(item, "itunes:summary")
    // CDATA contains the HTML directly. A text node wraps it in one XML
    // entity layer. Some feeds put real child elements here instead.
    var noteBody = rawNotes.indexOf("<") === -1 ? decodeEntities(rawNotes) : stripCdata(rawNotes)
    // Per-episode artwork: the itunes:image href (a self-closing tag,
    // so read the attribute off the tag itself), kept only if it passes
    // the same http(s)-and-not-private gate as every other fetched URL.
    var imgTag = /<itunes:image\b[^>]*>/i.exec(item)
    var img = imgTag ? decodeEntities(_attr(imgTag[0], "href")).trim() : ""
    // No i18n here — a .pragma library has no QML context; an
    // untitled episode ships as "" and the delegate names it.
    return {
        title: title,
        url: f.url,
        // Left empty when the feed gives none — episodeKey() already
        // falls back to the url, so substituting here only threw away the
        // one fact the seen-key needs: whether this show HAS stable ids.
        // A token-carrying feed rotates its url every fetch, so the
        // substituted "guid" changed each cycle and every poll announced
        // the same episode as new. The guid-less branch that was meant to
        // catch exactly that could never run, because nothing was ever
        // guid-less once this line had spoken.
        guid: guid,
        pubMs: f.when,
        durationSec: parseDuration(_tagBody(item, "itunes:duration")),
        sizeBytes: parseInt(_attr(f.enclosure, "length"), 10) || 0,
        notes: notesToPlain(noteBody, 4000),
        image: urlAllowed(img) ? img : ""
    }
}

// RSS text in, episode rows out. Never throws. A page that is not an RSS
// feed (HTML error page, a JSON API response) comes back ok:false so the
// UI can say so instead of showing zero rows with a straight face.
//
// episodes[0] is the newest. Most feeds are written that way and come back
// in file order. One whose every episode is dated, oldest at the top, is
// turned round before the cap: sixty episodes in that order used to give
// Ep 1 to Ep 50, and the refresh took Ep 1 for the latest every time.
function parseFeed(xml, maxItems) {
    var text = String(xml || "")
    var cap = maxItems > 0 ? maxItems : 50
    var out = { ok: false, title: "", episodes: [] }
    if (text.indexOf("<") === -1) return out
    // The channel's own title (fallback naming for a hand-typed feed URL);
    // taken from BEFORE the first item so an episode title cannot shadow it.
    var firstItem = text.search(/<item[\s>]/i)
    var head = firstItem === -1 ? text : text.substring(0, firstItem)
    out.title = _cleanText(_tagBody(head, "title"))
    // The show's own artwork: the itunes:image href, else the plain RSS
    // <image><url>. This is fallback art for episodes carrying none, and the
    // ONLY art a hand-typed feed URL brings (no iTunes row stands behind it).
    // Gated by the same http(s)-and-not-private rule as every fetched URL.
    // Entity-decoded like the enclosure URL — a legal XML href carries
    // &amp; where the fetched address needs a bare &.
    var chImg = /<itunes:image\b[^>]*>/i.exec(head)
    var showImg = chImg ? decodeEntities(_attr(chImg[0], "href")).trim() : ""
    if (showImg === "") {
        // <image><url>…</url></image>, the RSS 2.0 spelling. _tagBody is the
        // same linear scan the field readers use — the dedicated regex that
        // stood here needed its own quadratic probe and shared its hole.
        var rssImg = _tagBody(head, "image")
        if (rssImg !== "") showImg = _cleanText(_tagBody(rssImg, "url"))
    }
    out.image = urlAllowed(showImg) ? showImg : ""
    var itemRe = /<item[\s>][\s\S]*?<\/item>/gi
    // The probe rides along at the same offset as the item scanner. A tail
    // with no </item> left in it is the quadratic case again, and here it
    // survives the whole-body check because an earlier item did close. The
    // probe matches the scanner's full terminator, ">" included — a bare
    // "</item" prefix in the tail would pass a looser probe and put the
    // scanner right back on the expensive path.
    var itemClose = /<\/item>/gi
    var m
    // Where each episode sits and when it came out. The rows themselves are
    // built afterwards, for the ones that are kept. A feed is read past the
    // cap only while it still looks oldest-first; the usual newest-first
    // one gives that away at its second episode and stops at the cap.
    var found = []
    var oldestFirst = true
    while (oldestFirst || found.length < cap) {
        itemClose.lastIndex = itemRe.lastIndex
        if (!itemClose.test(text)) break
        m = itemRe.exec(text)
        if (m === null) break
        var item = m[0]
        var encTag = /<enclosure\b[^>]*>/i.exec(item)
        if (!encTag) continue                       // an episode IS its audio
        var url = decodeEntities(_attr(encTag[0], "url")).trim()
        var mime = _attr(encTag[0], "type").trim()
        if (!urlAllowed(url) || !_enclosurePlayable(mime)) continue
        var when = parseRfc822(_cleanText(_tagBody(item, "pubDate")))
        if (when === 0 || (found.length > 0 && when < found[found.length - 1].when))
            oldestFirst = false
        found.push({ item: item, enclosure: encTag[0], url: url, when: when })
    }
    // Dates that never go down and do go up: the newest is at the bottom.
    if (oldestFirst && found.length > 1 && found[0].when < found[found.length - 1].when)
        found.reverse()
    for (var i = 0; i < found.length && i < cap; i++)
        out.episodes.push(_episodeRow(found[i]))
    // A real feed with zero usable episodes is still a feed — ok reports
    // "this parsed as RSS", not "you will like the contents".
    out.ok = out.episodes.length > 0
             || /<rss[\s>]|<channel[\s>]/i.test(text)
    return out
}

// ── files and positions ──────────────────────────────────────────────────

// The longest start of s that fits both maxUnits UTF-16 units and maxBytes
// of UTF-8, cut between two code points: a surrogate pair is kept whole or
// dropped whole. Linux measures a file name in bytes (NAME_MAX is 255), and
// a Cyrillic letter takes two of them, a CJK one three.
function capText(s, maxUnits, maxBytes) {
    var i = 0
    var bytes = 0
    while (i < s.length) {
        var c = s.charCodeAt(i)
        var low = (c >= 0xD800 && c <= 0xDBFF && i + 1 < s.length) ? s.charCodeAt(i + 1) : 0
        var pair = low >= 0xDC00 && low <= 0xDFFF
        // Half a pair on its own is written to disk as U+FFFD: three bytes.
        var b = pair ? 4 : (c < 0x80 ? 1 : (c < 0x800 ? 2 : 3))
        var units = pair ? 2 : 1
        if (i + units > maxUnits || bytes + b > maxBytes) break
        i += units
        bytes += b
    }
    return s.substring(0, i)
}

// A filename the shell, the filesystem and the eye can all live with.
// Path separators, control characters, quotes and leading dots go; long
// titles are capped at 120 characters, and at maxBytes of UTF-8 where the
// caller gives one.
function safeFileName(title, fallback, maxBytes) {
    var t = String(title || "")
        .replace(/[\x00-\x1f\x7f]/g, " ")
        .replace(/[\/\\:*?"'<>|`$]/g, " ")
        .replace(/\s+/g, " ").trim()
        // Leading dot-runs go WITH their whitespace: "../../etc" arrives
        // here as ".. .. etc" and must shed the whole prefix, not one run.
        .replace(/^[.\s]+/, "")
    t = capText(t, 120, maxBytes > 0 ? maxBytes : Infinity).trim()
    return t !== "" ? t : (fallback || "episode")
}

// The audio extension the enclosure URL wears, whitelisted; anything
// else records as .mp3 — a wrong label plays fine, an injected path
// does not.
function fileExt(url) {
    var m = /\.([a-z0-9]{2,4})(?:[?#]|$)/i.exec(url || "")
    var ext = m ? m[1].toLowerCase() : ""
    return ["mp3", "m4a", "aac", "ogg", "opus", "oga", "flac", "wav"]
           .indexOf(ext) !== -1 ? ext : "mp3"
}

// A short stable tag for a string — djb2, unsigned, hex. Not a security
// hash: it exists to keep two different episodes from sharing a filename.
function shortTag(s) {
    var h = 5381
    var str = String(s || "")
    for (var i = 0; i < str.length; i++) h = ((h << 5) + h + str.charCodeAt(i)) | 0
    var out = (h >>> 0).toString(16)
    while (out.length < 8) out = "0" + out
    return out
}

// The file an episode downloads to. The title ALONE is not an identity:
// two shows both publishing "Trailer" (or one daily feed reusing a title)
// landed on the same name in one flat folder, and everything downstream —
// the ledger, the "Downloaded" badge, auto-clean — keys off that name, so
// the second show played the first one's audio and its own download was
// never fetched. The feed+guid tag makes the name as unique as the episode.
function episodeFileName(title, url, feed, guid) {
    // The feed goes in through feedKey, not raw: directories disagree about
    // scheme, port and trailing slash for the same show, and the raw string
    // would give one show two tags — every file downloaded under the other
    // spelling then reads as "not downloaded".
    //
    // The title gets what NAME_MAX (255 bytes) leaves after " [8hex]." in
    // front of the extension and ".part" behind it, which is 235 bytes for
    // an mp3. Any name that could be saved before is under that and keeps
    // its spelling, so a file already on disk is still recognised.
    var ext = fileExt(url)
    return safeFileName(title, "episode", 255 - 5 - 12 - ext.length)
           + " [" + shortTag(feedKey(feed) + "\n" + episodeKey(guid, url)) + "]."
           + ext
}

// What the same episode was called before the tag existed. Files already
// on disk keep working: every "is it downloaded" check accepts this name
// too, so nothing has to be renamed and no ledger has to be migrated.
// No byte cap here: these names are only compared with files the old
// 120-character rule already wrote.
function legacyEpisodeFileName(title, url) {
    return safeFileName(title, "episode") + "." + fileExt(url)
}

// One episode's identity in the positions map. Capped: this string is
// persisted into the plasma config, which the shell rewrites in full on
// every change, and a feed's <guid> is whatever the publisher wrote —
// every sibling field here is capped, this one was not. 256 characters
// still identify an episode uniquely in practice; a guid longer than that
// changes identity once, and its bookmark starts over.
function episodeKey(guid, url) {
    var k = (guid && guid !== "") ? String(guid) : String(url || "")
    // Bounded, but still an identity. A plain cut is lossy: ad-served shows
    // hand out chained tracking guids ~300 characters long with the episode
    // id at the END, so two episodes can share their first 256 characters —
    // and then they shared a played mark, a resume position, a filename and
    // a place in the download queue. The tail keeps them apart.
    return k.length > 256 ? k.substring(0, 240) + "#" + shortTag(k) : k
}

// A string wrapped as ONE safe POSIX single-quoted shell word. The whole
// value lives inside single quotes, and each embedded single quote is
// closed, an escaped quote is emitted, and quoting reopens — the classic
// '\'' idiom. Written as a JS literal the escaped quote is "'\\''" (FOUR
// visible chars): a plain "'\''" collapses to ''' at runtime and lets a
// feed-supplied URL break out of its quoting — the exact command-
// injection this function exists to make impossible. Every shell word
// built from untrusted input (feed URLs, titles, paths) goes through here.
function shQuote(s) {
    return "'" + String(s === undefined || s === null ? "" : s)
                 .replace(/'/g, "'\\''") + "'"
}

// Sets $apart, to be put in front of a heavy helper. What plasmashell starts is
// charged to plasmashell, and where its memory is limited the kernel makes all
// of them wait: the panel stood still for up to five seconds at a time while
// yt-dlp was at work. In a scope of its own the helper has the wait to itself.
// $apart stays empty where systemd cannot give it one.
function setApart() {
    return "apart='systemd-run --user --scope -q --collect --slice=background.slice'; "
         + "timeout 5 $apart true 2>/dev/null || apart=; "
}

// The resume map, kept honest: entries are {sec, dur, at}; the newest
// `cap` survive. Returns a NEW map — the caller owns persistence.
function prunePositions(map, cap) {
    var keys = Object.keys(map || {})
    if (keys.length <= cap) return map || {}
    // Null-tolerant reads: the map comes from a persisted config a hand
    // edit can corrupt, and one {"key": null} entry must not throw the
    // whole save away.
    keys.sort(function(a, b) {
        return (((map[b] || {}).at || 0)) - (((map[a] || {}).at || 0))
    })
    var out = {}
    for (var i = 0; i < cap; i++) out[keys[i]] = map[keys[i]]
    return out
}

// The per-show speed map, bounded. Entries are bare numbers (feed -> rate),
// so there is no timestamp to sort on; the global "" default is always kept,
// and beyond the cap the most-recently-inserted feeds win (JS preserves key
// insertion order) — a rough recency that keeps a heavy listener's config
// from growing without limit. Returns a NEW map; the caller owns persistence.
function prunePodSpeeds(map, cap) {
    var lim = cap > 0 ? cap : 300
    if (!map || typeof map !== "object" || Array.isArray(map)) return {}
    var keys = Object.keys(map)
    if (keys.length <= lim) return map
    var out = {}
    if (map[""] !== undefined) out[""] = map[""]
    var kept = out[""] !== undefined ? 1 : 0
    for (var i = keys.length - 1; i >= 0 && kept < lim; i--) {
        if (keys[i] === "") continue
        out[keys[i]] = map[keys[i]]
        kept++
    }
    return out
}

// The playback speeds the chip cycles through. 1x always present.
var SPEEDS = [0.8, 1.0, 1.25, 1.5, 1.75, 2.0]

// A safe playback rate. The backend misbehaves outside a sane band and a
// hand-edited config must not hand it a wild value; 0 or negative would
// freeze or reverse. Clamped to [0.5, 3.0], NaN falls back to 1.0.
function clampRate(r) {
    var n = Number(r)
    if (!isFinite(n) || n <= 0) return 1.0
    return Math.max(0.5, Math.min(3.0, n))
}

// The next speed in the ring after `cur` (wraps). Snaps an off-list rate
// to the nearest listed one first, so cycling always lands on a clean step.
function nextRate(cur) {
    var c = clampRate(cur)
    var best = 0, bestD = Infinity
    for (var i = 0; i < SPEEDS.length; i++) {
        var d = Math.abs(SPEEDS[i] - c)
        if (d < bestD) { bestD = d; best = i }
    }
    // On an exact match advance; otherwise jump to the nearest step first.
    if (bestD < 0.001) return SPEEDS[(best + 1) % SPEEDS.length]
    return SPEEDS[best]
}

// A rate reads as "1x" / "1.5x" / "0.8x" — trailing zeros trimmed.
function fmtRate(r) {
    var n = clampRate(r)
    var s = (Math.round(n * 100) / 100).toString()
    return s + "x"
}

// Where a ±N-second skip lands, clamped inside the media. All in ms; a
// skip past either end parks at that end rather than erroring.
function skipTarget(posMs, deltaSec, durMs) {
    var t = (Number(posMs) || 0) + (Number(deltaSec) || 0) * 1000
    var d = Number(durMs) || 0
    if (t < 0) return 0
    if (d > 0 && t > d) return d
    return t
}

// A byte count as "12 MB" / "340 KB" / "1.2 GB" — the enclosure size on
// the meta line so a download's cost is visible before the tap. 0 (a feed
// that omitted length) reads as "".
function fmtSize(bytes) {
    var b = Number(bytes) || 0
    if (b <= 0) return ""
    if (b < 1024) return b + " B"
    var kb = b / 1024
    if (kb < 1024) return Math.round(kb) + " KB"
    var mb = kb / 1024
    if (mb < 1024) return (mb < 10 ? Math.round(mb * 10) / 10 : Math.round(mb)) + " MB"
    return (Math.round(mb / 1024 * 10) / 10) + " GB"
}

// m:ss under an hour, h:mm:ss over it — the seek row's clock.
function fmtTime(sec) {
    var s = Math.max(0, Math.round(sec))
    var h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), r = s % 60
    var mm = (m < 10 ? "0" : "") + m, rr = (r < 10 ? "0" : "") + r
    return h > 0 ? h + ":" + mm + ":" + rr : m + ":" + rr
}

// ── The podcatcher's housekeeping brains — pure, tested ─────────────────

// ffmpeg silencedetect output → [[startSec, endSec], …]. Only closed pairs
// (a start with its end), only stretches at least minLen long, capped at
// 300 — a corrupt log must not balloon the ledger. Input is UNTRUSTED
// process output: everything non-matching is ignored.
function parseSilences(text, minLen) {
    var lo = (minLen > 0 ? minLen : 0.9)
    var out = []
    var start = -1
    var re = /silence_(start|end): ([0-9.]+)/g
    var m
    while ((m = re.exec(String(text || ""))) !== null && out.length < 300) {
        var t = parseFloat(m[2])
        if (!isFinite(t) || t < 0) continue
        if (m[1] === "start") {
            start = t
        } else if (start >= 0) {
            if (t - start >= lo) out.push([start, t])
            start = -1
        }
    }
    return out
}

// The silence interval the position sits INSIDE (with entry/exit pads so a
// seek never lands back in the same stretch), or null. Linear is fine: the
// list is capped and playback asks a few times a second.
function silenceAt(silences, posSec, pad) {
    var p = (pad > 0 ? pad : 0.25)
    var arr = silences || []
    for (var i = 0; i < arr.length; i++) {
        var s = arr[i]
        if (!s || s.length < 2) continue
        if (posSec >= s[0] + p && posSec < s[1] - p) return s
    }
    return null
}

// A GUID is only as unique as its publisher makes it. Keep the original
// key in the queue and the file ledger, which already carry a feed. The
// history maps need both parts in one key. The separator cannot occur in
// XML, and JSON quotes any separators in a feed address.
function historyPrefix(feed) {
    return `\u001f${JSON.stringify(feedKey(feed))}:`
}

function historyKey(key, feed) {
    return key ? historyPrefix(feed) + key : ""
}

// Older bookmarks carried no show. A single known owner can recover them,
// but an inferred played mark is never enough evidence to delete a file.
// The answer is the map handed in when nothing was bare, else a new one.
function recoverHistory(map, downloads, queue, seen, played) {
    const owners = Object.create(null)
    function note(key, feed) {
        if (!key || !feed || !Object.prototype.hasOwnProperty.call(map, key)) return
        const id = historyKey(key, feed)
        if (owners[key] === undefined) owners[key] = id
        else if (owners[key] !== id) owners[key] = ""
    }
    _eachNamedEpisode(downloads, queue, seen, note)
    const bare = Object.keys(map).filter(key => key[0] !== "\u001f")
    if (!bare.length) return map
    const filed = {}
    for (const key of Object.keys(map))
        if (key[0] === "\u001f") filed[key] = map[key]
    for (const key of bare) {
        // Keep unresolved history apart, so a later download or removal
        // cannot hand it out at startup. Opening a show may claim it.
        const target = owners[key] || `\u001f?${key}`
        if (filed[target] === undefined)
            filed[target] = played ? { at: Number(map[key]) || 0 } : map[key]
    }
    return filed
}

// The episodes that can be tied to a show without asking anyone: the
// download ledger, Up next and the newest one a refresh remembers.
function _eachNamedEpisode(downloads, queue, seen, note) {
    for (const file in downloads) {
        const row = downloads[file]
        if (row) note(row.key, row.feed)
    }
    for (let i = 0; i < queue.length; i++) note(queue[i].key, queue[i].feed)
    for (const feed in seen) {
        const k = typeof seen[feed] === "string" ? seen[feed] : seen[feed]?.newest
        if (typeof k === "string" && k.indexOf("t:") !== 0) note(k, feed)
    }
}

// The episode keys another show is known to use. A guid is only unique in its
// own feed, so an old record under one of these cannot be told apart. rows are
// whatever episodes are held in memory: {key or guid and url, feed}.
function keysOfOtherShows(feed, maps, downloads, queue, seen, rows) {
    const own = historyPrefix(feed), mine = feedKey(feed)
    const taken = Object.create(null)
    function note(key, show) {
        if (key && feedKey(show) !== mine) taken[key] = true
    }
    _eachNamedEpisode(downloads, queue, seen, note)
    for (const show in seen)
        for (const key of [].concat(seen[show]?.retry || [], seen[show]?.held || [])) note(key, show)
    for (let i = 0; i < rows.length; i++)
        note(rows[i].key || episodeKey(rows[i].guid, rows[i].url), rows[i].feed)
    // History already filed under another show proves that show has the key.
    for (const map of maps) {
        for (const id of Object.keys(map)) {
            const filed = /^\u001f"(?:[^"\\]|\\.)*":/.exec(id)
            if (filed && id.indexOf(own) !== 0) taken[id.substring(filed[0].length)] = true
        }
    }
    return taken
}

// Old marks and resume points named no show. Once a show's list is in, those
// under its episodes' keys become its own, unless the key is taken. A claimed
// mark stays {at}, so the cleanup never takes it as proof that a file may go.
// What the listener did since the upgrade wins, and the old record goes too,
// or unmarking the episode would bring it back at the next opening.
// Answers with both maps, each the one handed in unless a record left it.
function claimHistory(positions, played, feed, episodes, taken) {
    for (let i = 0; i < episodes.length; i++) {
        const key = episodeKey(episodes[i].guid, episodes[i].url)
        // A guid with the separator in it could name another show's record.
        if (!key || key.indexOf("\u001f") >= 0 || taken[key]) continue
        const id = historyKey(key, feed), old = [`\u001f?${key}`, key]
        // Finished since the upgrade: the old bookmark has nothing to resume.
        const finished = typeof played[id] === "number"
        positions = _claim(positions, id, old, finished, p => p && typeof p === "object" ? p : undefined)
        played = _claim(played, id, old, false, m => ({ at: Number(m?.at !== undefined ? m.at : m) || 0 }))
    }
    return { positions: positions, played: played }
}

// Moves an old record under id, or drops it where id has a newer word. A
// value of the wrong shape stays where it is. Returns the map to go on with.
function _claim(map, id, old, superseded, shaped) {
    for (const from of old) {
        // A bare guid like "constructor" must not read what every object has.
        if (!Object.prototype.hasOwnProperty.call(map, from)) continue
        let value
        if (!superseded && map[id] === undefined) {
            value = shaped(map[from])
            if (value === undefined) continue
        }
        map = TableLogic.without(map, from)
        if (value !== undefined) map[id] = value
    }
    return map
}

// A show's records under its new address. The answer is the map handed in
// when the old address had none, else a new one.
function moveHistory(map, oldFeed, newFeed) {
    const before = historyPrefix(oldFeed), after = historyPrefix(newFeed)
    if (before === after) return map
    const gone = Object.keys(map).filter(key => key.indexOf(before) === 0)
    if (!gone.length) return map
    const moved = {}
    for (const key of Object.keys(map))
        if (key.indexOf(before) !== 0) moved[key] = map[key]
    for (const key of gone) {
        const dest = after + key.substring(before.length)
        if (moved[dest] === undefined) moved[dest] = map[key]
    }
    return moved
}

// The next episode continuous play should start when one ends: same show,
// downloaded, unplayed, not the one that just finished — oldest first, so
// a serial plays forward. broken holds, by historyKey, the ones whose file
// failed to play. Returns the ledger FILENAME or "".
function nextUnplayed(ledger, feed, playedMap, exceptKey, broken) {
    var best = "", bestAt = Infinity
    for (var f in (ledger || {})) {
        var e = ledger[f]
        if (!e || feedKey(e.feed) !== feedKey(feed) || !e.key || e.key === exceptKey) continue
        if (playedMap && playedMap[historyKey(e.key, feed)] !== undefined) continue
        if (broken && broken[historyKey(e.key, feed)] !== undefined) continue
        var at = Number(e.at) || 0
        if (at < bestAt) { bestAt = at; best = f }
    }
    return best
}

// The episode a podcast ALARM wakes with: newest unplayed download of the
// show; when everything is heard, the newest download at all — a re-listen
// beats a chime. "" only when nothing of the show is on disk.
function newestForAlarm(ledger, feed, playedMap) {
    var bestUnplayed = "", bestUnplayedAt = -1
    var bestAny = "", bestAnyAt = -1
    for (var f in (ledger || {})) {
        var e = ledger[f]
        if (!e || feedKey(e.feed) !== feedKey(feed)) continue
        var at = Number(e.at) || 0
        if (at > bestAnyAt) { bestAnyAt = at; bestAny = f }
        if (e.key && (!playedMap || playedMap[historyKey(e.key, feed)] === undefined)
            && at > bestUnplayedAt) { bestUnplayedAt = at; bestUnplayed = f }
    }
    return bestUnplayed !== "" ? bestUnplayed : bestAny
}

// Storage auto-care: which downloaded files may be deleted. Two rules,
// both deliberately timid: a PLAYED episode older than maxAgeDays goes;
// past keepPerShow files in one show, the oldest PLAYED ones go. An
// unplayed download is never touched — a binge queued for a flight must
// survive every cleanup.
function cleanCandidates(ledger, playedMap, nowMs, keepPerShow, maxAgeDays) {
    var keep = keepPerShow > 0 ? keepPerShow : 10
    var maxAge = (maxAgeDays > 0 ? maxAgeDays : 3) * 24 * 3600 * 1000
    // The newest file of every show is untouchable, played or not: the
    // podcast alarm's "everything heard -> the newest plays again" promise
    // rests on it, and a weekly show would otherwise have NOTHING on disk
    // by Thursday for a Friday alarm.
    var newestOf = Object.create(null)
    for (var nf in (ledger || {})) {
        var ne = ledger[nf]
        if (!ne) continue
        const nshow = feedKey(ne.feed)
        if (newestOf[nshow] === undefined
            || (Number(ne.at) || 0) > (Number(ledger[newestOf[nshow]].at) || 0))
            newestOf[nshow] = nf
    }
    var byShow = Object.create(null)
    var out = []
    for (var f in (ledger || {})) {
        var e = ledger[f]
        if (!e) continue
        const show = feedKey(e.feed)
        if (!show || newestOf[show] === f) continue
        const mark = e.key && playedMap && playedMap[historyKey(e.key, e.feed)]
        const played = typeof mark === "number" && mark > 0
        if (played && (Number(e.at) || 0) < nowMs - maxAge) { out.push(f); continue }
        if (!byShow[show]) byShow[show] = []
        byShow[show].push({ f: f, at: Number(e.at) || 0, played: played })
    }
    for (var s in byShow) {
        var rows = byShow[s]
        if (rows.length <= keep) continue
        rows.sort(function(a, b) { return b.at - a.at })   // newest first
        for (var i = keep; i < rows.length; i++)
            if (rows[i].played) out.push(rows[i].f)
    }
    return out
}

// One canonical key per feed ADDRESS: scheme dropped (http and https twins
// are the same show), host lowercased, default ports and trailing slashes
// shed. Directories disagree about all three; the dedupe must not.
function feedKey(url) {
    var u = String(url || "").trim()
    var m = /^https?:\/\/([^\/?#]+)([^?#]*)(\?[^#]*)?/i.exec(u)
    if (!m) return u.toLowerCase()
    var host = m[1].toLowerCase().replace(/:(80|443)$/, "")
    var path = (m[2] || "").replace(/\/+$/, "")
    return host + path + (m[3] || "")
}

// The address a show has moved to, out of a directory's search results for
// its title, or "" when the results do not single one out.
//
// A title is not an identity. Asked for "Tech Talk", iTunes names three
// shows exactly that, each with its own feed, and "the morning show
// podcast" comes twice. So one feed, and only one, has to carry the exact
// title. A result still pointing at deadFeed means the directory knows of
// no move, and then whatever else shares the title is another show.
// Results with no feed, or with one the widget would not fetch, are passed
// over. deadFeed itself is never the answer.
function pickHealedFeed(results, title, deadFeed) {
    if (!Array.isArray(results)) return ""
    var want = _showName(title)
    if (want === "") return ""
    var deadKey = feedKey(deadFeed)
    var pick = ""
    for (var i = 0; i < results.length; i++) {
        var r = results[i]
        if (!r || typeof r !== "object") continue
        var cand = String(r.feedUrl || "").trim()
        if (cand === "") continue
        if (feedKey(cand) === deadKey) return ""
        if (!urlAllowed(cand) || _showName(r.collectionName) !== want) continue
        if (pick === "") pick = cand
        else if (feedKey(cand) !== feedKey(pick)) return ""
    }
    return pick
}

// A show's name as two directories would have to agree on it: case and
// spacing aside, nothing else.
function _showName(s) {
    return String(s === undefined || s === null ? "" : s).replace(/\s+/g, " ").trim().toLowerCase()
}

// Whether a feed's bad answer says the address itself is gone. Only then
// may a subscription be moved for good. A 403, or a 200 that turns out to
// be a web page, is what a paywall, a bot filter or a maintenance page
// answers for a show that is still there.
function feedGoneForGood(status) {
    return status === 404 || status === 410
}

// ffprobe -show_chapters json → [[startSec, title], …]. Untrusted process
// output: bad json yields [], titles are stripped to one plain line and
// capped, times must be finite and ascending-ish (duplicates dropped).
function parseChapters(text, cap) {
    var lim = cap > 0 ? cap : 100
    var out = []
    var seen = {}
    try {
        var arr = (JSON.parse(String(text || "")) || {}).chapters || []
        for (var i = 0; i < arr.length && out.length < lim; i++) {
            var c = arr[i] || {}
            var t = parseFloat(c.start_time)
            if (!isFinite(t) || t < 0) continue
            var sec = Math.floor(t)
            if (seen[sec]) continue
            seen[sec] = true
            var title = String((c.tags || {}).title || "")
                .replace(/[\u0000-\u001F\u007F\u200E\u200F\u202A-\u202E\u2066-\u2069]/g, " ")
                .replace(/\s+/g, " ").trim().substring(0, 80)
            out.push([sec, title])
        }
    } catch (e) {
        return []
    }
    out.sort(function(a, b) { return a[0] - b[0] })
    return out
}

// The Up-next queue's pure halves: find by key, add-with-cap (a full queue
// sheds its OLDEST pick — the listener's newest word wins).
function upNextIndex(list, key, feed) {
    var a = list || []
    for (var i = 0; i < a.length; i++)
        if (a[i] && a[i].key === key && feedKey(a[i].feed) === feedKey(feed)) return i
    return -1
}

function upNextAdd(list, entry, cap) {
    var a = (list || []).slice()
    var lim = cap > 0 ? cap : 50
    if (!entry || !entry.key || upNextIndex(a, entry.key, entry.feed) >= 0) return a
    a.push(entry)
    while (a.length > lim) a.shift()
    return a
}

// What a run that heard nothing took off the head, back ahead of what is
// left, under the queue's own rules: one of each, and at most fifty.
function upNextPutBack(taken, queue) {
    var all = (taken || []).concat(queue || []), a = []
    for (var i = 0; i < all.length; i++) a = upNextAdd(a, all[i], 50)
    return a
}

// What one podcast directory said to a search: its rows (field names the
// list inside the JSON body, "" when the body is the list), or null when
// the directory said nothing that counts as an answer.
// A search that nobody answered used to end on "No shows found", which tells
// the listener the show does not exist. Nothing counts that is not a 2xx
// with a JSON body: no network and the timeout's abort arrive as status 0,
// a rate limit as 403 or 429, and a captive portal as 200 with its own page.
// An empty list is an answer, and so is a reply that simply has no list.
function directoryAnswer(status, text, field) {
    if (!(status >= 200 && status < 300)) return null
    var body
    try { body = JSON.parse(String(text === undefined || text === null ? "" : text)) }
    catch (e) { return null }
    var list = field ? (body && typeof body === "object" ? body[field] : undefined) : body
    return Array.isArray(list) ? list : []
}
