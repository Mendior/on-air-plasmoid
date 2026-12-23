/*
 *  SPDX-FileCopyrightText: 2026 Egon Greenberg
 *
 *  SPDX-License-Identifier: LGPL-2.0-or-later
 */
// Pure logic for station logos: the one http(s)-or-empty gate every road
// that persists a favicon must pass, the rule for whose logo a name search
// may lend a saved station (the runtime backfill and the settings page both
// ask it), how a homepage names its icons, and the monogram (initials +
// deterministic hue) that stands in when no logo can be obtained at all.
// No QML types, no I/O — everything here runs under qmltestrunner
// (tests/qml/).
.pragma library
.import "HostGuard.js" as HostGuard
.import "StreamLogic.js" as StreamLogic
.import "HealLogic.js" as HealLogic
.import "PodcastLogic.js" as PodcastLogic
.import "CoverLogic.js" as CoverLogic

// An address that answered with an error rests for ten minutes: a list
// scrolled back and forth asked a dead host again for every row, every time.
var LOGO_REST_MS = 10 * 60 * 1000;
var LOGO_BOOK_LIMIT = 256;

// The address to draw from, "" while it rests.
// Contract: logoToAsk({"http://a/x": 0}, "http://a/x", 1000) = "";
//   the same at LOGO_REST_MS = "http://a/x".
function logoToAsk(book, url, nowMs) {
    return CoverLogic.failedRecently(book, url, nowMs, LOGO_REST_MS) ? "" : url;
}

// The book with these failures written in. Only a network address is worth
// resting; a broken cache file has its own road (faviconCacheBroken).
function logoFailures(book, urls, nowMs) {
    var out = book;
    for (var i = 0; i < urls.length; i++)
        if (/^https?:/i.test(urls[i])) out = CoverLogic.marked(out, urls[i], nowMs, LOGO_REST_MS, LOGO_BOOK_LIMIT);
    return out;
}

// The book without this address, for a listener who asks for it again.
function logoForgiven(book, url) {
    var out = {};
    for (var key in book)
        if (key !== url) out[key] = book[key];
    return out;
}

// The single gate between untrusted favicon strings (publicly writable
// catalog rows, hand edits, .arp imports) and Image.source / the shell:
// only plain web URLs pass; file://, data:, "null", scheme-less and
// garbage all become "" — which the UI renders as a monogram and the
// backfill treats as "please find one".
//
// The host is judged too, by the same gate the liveness probe uses. A
// scheme test alone let a crafted catalogue row aim an Image.source (and
// syncFavicons' curl, at every widget start) at http://192.168.1.1 — a
// blind GET into the user's LAN with no click. Nothing is readable back,
// but reachability is not ours to hand out.
function webUrlOrEmpty(v) {
    var s = (v === undefined || v === null) ? "" : String(v).trim();
    if (s === "null") return "";
    if (!/^https?:\/\//i.test(s)) return "";
    var host = HostGuard.hostOf(s);
    return (host !== "" && !HostGuard.isPrivateHost(host)) ? s : "";
}

// The broadcaster's square station artwork in Radioplayer Estonia. Pleier's
// site icons and transparent wordmarks also turn up in the radio directory.
var ELMAR_LOGOS = {
    "elmar.aac": "233125/600/600/mbklofvr.png",
    "elmaritantsuohtu.aac": "233130/600/600/mbklu3yz.png",
    "elmarikuld.aac": "233134/600/600/mbklfmyd.png",
    "EB_elmariballaadid.aac": "233208/600/600/mdhdt9u3.png"
};

// The old Greatest Hits stream and the current Duo Hitmix player carry
// the same programme. Their directory entries still use different names.
var DUO_LOGOS = {
    "kuld.aac": "233132/600/600/mbhluvhd.png",
    "hitmix.aac": "233133/600/600/mbhlw4al.png",
    "DHM_hitmix.aac": "233133/600/600/mbhlw4al.png"
};

// The broadcaster lists one MP3 and one square logo for each channel in
// https://radioclub80.cl/api.php?resource=stations. Its Icecast servers
// advertise further mounts in /status-json.xsl. Only the mounts identified
// with the channel by its player or stream metadata belong here.
var RADIO_CLUB_CHANNELS = {
    8002: {logo: "845bc719e443830d977395dcc3e1d5e6", mounts: ["clasicos80.mp3", "clasicos80.flac", "clasicos80.flac24.bits",
        "clasicos80.acc", "clasicos80.acc+", "clasicos80.ogg", "clasicos80.opus"]},
    8012: {logo: "70b1965f474e8639c14454cf43137754", mounts: ["live.mp3", "espanol80.flac", "espanol80.acc",
        "espanol80.ogg", "espanol80.opus"]},
    8022: {logo: "1e1f06f04347a27c3f7b7b5e347fb6b1", former: "143a67d9a64de62032bdb8f06b0e665f82a62d4a-1080x1080.jpg?w=384&q=75",
        mounts: ["retro80.mp3", "retro80.flac", "retro80.flac24", "retro80.acc", "retro80.ogg"]},
    8032: {logo: "960d0e85c6f674e11ffd8d3b1bcd5f28", former: "f405bba66bb12f0cae678fcbce8ea97212db8bb2-540x540.jpg?w=128&q=75",
        mounts: ["stream.euro80mp3", "stream.euro80flac", "stream.euro24bit"]},
    8042: {logo: "e6ae7c2480f253f0c6187e6669aa70d1", mounts: ["baladas80.mp3", "baladas80.flac", "baladas80.acc",
        "baladas80.ogg", "baladas80.opus"]},
    8052: {logo: "f9df0300d4b72ceb4343d4732e8265a6", mounts: ["trancelive80.mp3", "trance80.flac", "trance80.flac24bits",
        "trance80.acc", "trance80.ogg", "trance80.opus"]},
    8072: {logo: "72f8ba67b3474e25217b4fb2c8e5dc01", mounts: ["live.mp3", "peliculas80.flac24"]},
    9042: {logo: "36912904ef63bc6851b2e659a9a48581", mounts: ["live.mp3", "live.flac", "live.flac24bits"]}
};

function _radioClubLogo(address, icon) {
    const stream = /^(https?):\/\/stream\.radioclub80\.cl:(\d{4})\/([^/?#]+)$/i.exec(address);
    if (!stream) return "";
    // The directory publishes HTTPS. Icecast lists plain HTTP two ports below.
    const port = Number(stream[2]) + (stream[1].toLowerCase() === "http" ? 2 : 0);
    const channel = RADIO_CLUB_CHANNELS[port];
    if (!channel?.mounts.includes(stream[3])) return "";
    if (icon && !/^https?:\/\/(?:www\.)?radioclub80\.cl\/brand\/radioclub80-(?:icon|logo)\.png$/.test(icon)
            && icon !== "https://streaminghires.cl/foto.jpg") {
        // Older channel artwork still carried by Radio Browser.
        if (!channel.former) return "";
        const old = `https://cdn.sanity.io/images/orhkaa59/production/${channel.former}`;
        if (icon !== old && icon !== old.split("?")[0]) return "";
    }
    return `https://radioclub80.cl/logo.php?file=${channel.logo}.jpg`;
}

// Supla component 3000 publishes the station artwork under each radio EPG
// entry. Jouluradio's own receiver list identifies its eight numbered feeds.
var SUPLA_LOGOS = {
    suomipop: "2024/Suomipop_2560x2560.jpg",
    radiorock: "2024/RadioRock_2560x2560.jpg",
    hitmix: "2026/HitMix_2560x2560_2026.jpg",
    loop: "2024/Loop_2560x2560.jpg",
    groove: "2024/Groove_2560x2560.jpg",
    easyhits: "2024/EasyHits_2560x2560.jpg",
    classichits: "2024/ClassicHits_2560x2560.jpg",
    kantriradio: "2024/Kantriradio_2560x2560.jpg",
    aitoiskelma: "2024/AitoIskelma_2560x2560.jpg",
    jouluradio01: "2024/Jouluradio_neliotaustalla_tooni.jpg",
    jouluradio02: "2024/Julradion_neliotaustalla_tooni.jpg",
    jouluradio03: "2026/KauneimmatJoululaulut_v26.png",
    jouluradio04: "2024/LastenJouluradio_neliotaustalla_tooni.jpg",
    jouluradio05: "2024/Popjoulu_neliotaustalla_tooni.jpg",
    jouluradio06: "2024/RouheaJoulu_neliotaustalla_tooni.jpg",
    jouluradio07: "2024/Klassinen_neliotaustalla_tooni.jpg",
    jouluradio08: "2024/HappyHolidays_neliotaustalla_tooni.jpg"
};

function _suplaLogo(address, icon) {
    const stream = /^https?:\/\/aud-stream-([a-z0-9]+)\.nm-elemental\.nelonenmedia\.fi\/([a-z0-9.-]+)$/.exec(address);
    if (!stream) return "";
    const channel = stream[1], file = SUPLA_LOGOS[channel];
    if (typeof file !== "string") return "";
    const mounts = channel.startsWith("jouluradio") ? ["master.m3u8", "master-128000.m3u8"]
                                                   : ["playlist.m3u8", "playlist-256000.m3u8"];
    if (!mounts.includes(stream[2])) return "";
    if (icon && !/^https?:\/\/(?:www\.)?supla\.fi\/(?:favicon\.ico|supla\/icons\/\d+\/(?:\d+|apple-touch)\.png|_next\/static\/media\/favicon\.[\w-]+\.ico)$/.test(icon)) {
        const old = "https://static.novelist.nelonenmedia.fi/files/styles/1_360x360/s3/promo-items/square/2024/HitMix_2560x2560.jpg";
        if (channel !== "hitmix" || icon.replace(/\?itok=[\w-]{8}$/, "") !== old) return "";
    }
    const source = encodeURIComponent(`/files/promo-items/square/${file}`);
    return `https://img.nm-ovp.nelonenmedia.fi/v1/novelist?src=${source}&width=640&height=640`;
}

// Direct Commons thumbnail requests accept only Wikimedia's common widths.
// Keep the file, hash directories and encoding exactly as the directory supplied them.
// https://www.mediawiki.org/wiki/Common_thumbnail_sizes
function _commonsThumbnail(icon) {
    const match = /^https:\/\/upload\.wikimedia\.org\/wikipedia\/commons\/thumb\/([0-9a-f])\/([0-9a-f]{2})\/([^/?#\\]+)\/([1-9]\d*)px-([^/?#\\]+)$/.exec(icon);
    if (!match || match[2][0] !== match[1]) return "";
    const file = match[3], thumbnail = match[5];
    if (!/\.(svg|png|jpe?g|webp)$/i.test(file)
            || thumbnail !== (/\.svg$/i.test(file) ? `${file}.png` : file)) return "";
    const standard = [20, 40, 60, 120, 250, 330, 500, 960, 1280, 1920, 3840];
    if (standard.includes(Number(match[4]))) return "";
    return `${icon.slice(0, icon.lastIndexOf("/") + 1)}250px-${thumbnail}`;
}

function _replacementLogo(name, address, icon) {
    const thumb = _commonsThumbnail(icon);
    if (thumb) return thumb;
    if (typeof address !== "string") return "";
    if (address === "https://listen.reyfm.de/original_192kbps.mp3"
        && (!icon || /^https:\/\/(?:www\.reyfm\.de|rey\.fm)\/_nuxt\/icons\/icon_64x64\.88ab9f\.png$/.test(icon)))
        return "https://rey.fm/icons/apple-touch-icon.png";
    // The country stream advertises HitsRadio. The directory's Retro FM icon
    // belongs to the app store, not to the broadcaster.
    if (!icon && address === "https://playerservices.streamtheworld.com/api/livestream-redirect/977_COUNTRY_SC")
        return "https://hitsradio.com/assets/public/images/open_logo.png";
    if (address === "http://retroserver.streamr.ru:8043/retro256.mp3"
        && (!icon || icon === "https://play.google.com/favicon.ico"))
        return "https://retrofm.ru/favicon.ico";
    if (!icon && address === "https://dfm-disc90.hostingradio.ru/disc9096.aacp")
        return "https://dfm.ru/icon.png";
    if (!icon && /^https?:\/\/atma\.fm\/channel[12]$/.test(address))
        return "https://atma.fm/static/img/logo-new.png";
    if (!icon || skyNetworkIcon(icon)) {
        // The channel pages publish these pictures alongside their live streams.
        // Bitflip also appends an _i tracking parameter to the Retro redirect.
        const stream = address.replace(/\?_i=[\w.-]+$/, "");
        const door = stream.includes("?") ? "" : HealLogic.operatorDoor(stream, name) || stream;
        if (door === "https://stream.skymedia.ee/live/RETRO" || door === "https://stream.skymedia.ee/live/RETRO_AAC")
            return "https://sky.ee/storage/radio-stations/2026/03/Station-Icon-1024x1024-1.png";
        if (door === "https://stream.relaxfm.ee/relax" || door === "https://stream.skymedia.ee/live/relax")
            return "https://sky.ee/storage/radio-stations/2025/12/Relax-FM-1.png";
    }
    const channel = _radioClubLogo(address, icon) || _suplaLogo(address, icon);
    if (channel) return channel;
    const label = HealLogic.normName(name);
    const mount = label === "elmari ballaadid" ? "EB_elmariballaadid.aac" : HealLogic.PLEIER_MOUNTS[label];
    const duo = DUO_LOGOS[mount];
    if (duo && icon && icon !== "https://raadioduo.pleier.ee/favicons/duo/apple-touch-icon.png"
            && icon !== "https://pleier.ee/favicons/pleier/favicon-32x32.png") return "";
    if (!duo && icon && icon !== "https://elmar.pleier.ee/favicons/elmar/apple-touch-icon.png"
            && icon !== "https://f303.pmo.ee/media/2025/08/elmari-tantsu-htu-outline-dark.svg"
            && icon !== "https://f303.pmo.ee/media/2025/08/elmari-kuld-outline-dark.svg") return "";
    const logo = duo || ELMAR_LOGOS[mount];
    if (!logo) return "";
    const router = address.replace(/^http:/, "https:") === HealLogic.PLEIER_ROUTER + mount;
    if (!router && HealLogic.pleierTicketMount(address) !== mount) return "";
    return `https://assets.radioplayer.org/233/${logo}`;
}

function stationLogo(name, address, current) {
    const icon = webUrlOrEmpty(current);
    return _replacementLogo(name, address, icon) || icon;
}

// Addresses to cache for the saved rows, including any old logo still in use.
function cacheLogoUrls(rows) {
    const urls = new Set();
    for (const row of rows) {
        if (!row) continue;
        const old = webUrlOrEmpty(row.favicon);
        const station = _replacementLogo(row.name, row.hostname, old);
        if (old) urls.add(old);
        if (station) urls.add(station);
    }
    return Array.from(urls);
}

// Replace a known old icon only after its new image reaches the cache.
function useCachedStationLogos(rows, available, broken, onFound) {
    let changed = false;
    for (const row of rows) {
        if (!row) continue;
        const candidate = _replacementLogo(row.name, row.hostname, webUrlOrEmpty(row.favicon));
        if (candidate && available[candidate] && !broken[candidate]) {
            if (onFound) onFound(row, candidate);
            row.favicon = candidate;
            changed = true;
        }
    }
    return changed;
}

// The rows of a name search that may speak for a saved station: lend it a
// logo, or a homepage to look for one on. Best first.
// A name is not an identity, and what is taken here is SAVED to the list.
// "Rock FM" answered with four exact-name rows in its ten most voted, from
// three countries (RU 58 976 votes, ES, EE, ES; measured 2026-09-21), and
// the first of them put the Russian station's logo on a Spanish listener's
// row for good. "Radio Nova" had five from four countries.
//   rows      the directory's answer, votes order, publicly writable
//   wantNorm  the saved name through normFn (HealLogic.normName)
//   savedUrl  the saved stream address, "" when there is none to compare
//   asked     the limit the question carried; 0 or nothing when unknown
// Three roads, in this order:
//   1. the station's own record: a row whose address IS the saved one. Its
//      name may differ, the listener can have renamed the station;
//   2. the exact name under the saved address's own base domain, unless
//      that domain is a landlord (HealLogic.sharedBase);
//   3. the exact name alone, and only while the name means one station in
//      this answer: a single row, or every row on one non-shared base
//      domain, or every row in one country. Rows WITHOUT a logo vote too:
//      "Kiss FM" had two Spanish rows with none and a Ukrainian row with
//      one, and counting logos alone would have called that unanimous. The
//      own record votes even under another name, and a row without a
//      country agrees with nobody.
// A full page closes the third road. The ten most voted "Kiss FM" rows held
// one exact name, the thirty most voted held four from three countries, so
// one row on a full page says nothing about how many there are.
// Anything else is no donor at all, and the row keeps its initials.
function donorRows(rows, wantNorm, normFn, savedUrl, asked) {
    var out = [];
    if (!rows || !rows.length || !wantNorm || !normFn) return out;
    var want = HealLogic.addrKey(savedUrl);
    var home = StreamLogic.baseDomain(StreamLogic.hostOf(want === "" ? "" : String(savedUrl).trim()));
    if (HealLogic.sharedBase(home)) home = "";
    var own = [], roof = [], named = [], votes = [];
    for (var i = 0; i < rows.length; i++) {
        var r = rows[i];
        if (!r) continue;
        var mine = want !== "" && (HealLogic.addrKey(r.url) === want || HealLogic.addrKey(r.url_resolved) === want);
        if (!mine && normFn((r.name || "").toString()) !== wantNorm) continue;
        var base = StreamLogic.baseDomain(StreamLogic.hostOf((r.url_resolved || r.url || "").toString()));
        var cc = (r.countrycode || "").toString().toUpperCase();
        votes.push({ base: HealLogic.sharedBase(base) ? "" : base,
                     cc: /^[A-Z]{2}$/.test(cc) ? cc : "" });
        if (mine) own.push(r);
        else if (home !== "" && base === home) roof.push(r);
        else named.push(r);
    }
    out = own.concat(roof);
    if (asked > 0 && rows.length >= asked) return out;
    var oneBase = true, oneCc = true;
    for (var v = 0; v < votes.length; v++) {
        if (votes[v].base === "" || votes[v].base !== votes[0].base) oneBase = false;
        if (votes[v].cc === "" || votes[v].cc !== votes[0].cc) oneCc = false;
    }
    return (votes.length === 1 || oneBase || oneCc) ? out.concat(named) : out;
}

// First usable favicon for a saved station from a radio-browser answer.
// With wantNorm given only donorRows may donate; without it (no caller in
// the widget asks that way) the first gated favicon of any row.
function pickFavicon(rows, wantNorm, normFn, savedUrl, asked) {
    if (!rows || !rows.length) return "";
    var from = wantNorm ? donorRows(rows, wantNorm, normFn, savedUrl, asked) : rows;
    for (var i = 0; i < from.length; i++) {
        var fav = webUrlOrEmpty((from[i] || {}).favicon);
        if (fav !== "") return fav;
    }
    return "";
}

// ── What a station's homepage says about its logo ───────────────────────
// The settings page's logo ladder reads a homepage and probes what it
// finds; the pure half of that lives here so the reading can be tested.

// "https://host:port" of an http(s) URL, "" for anything else.
function originOf(url) {
    const m = String(url).match(/^(https?:\/\/[^\/]+)/i);
    return m ? m[1] : "";
}

// A link from a page made absolute against the page's own address; ""
// for fragments, data: and javascript: links, and when the page address
// itself has no origin.
function resolveUrl(href, baseUrl) {
    if (!href)
        return "";
    href = String(href).trim();
    if (href === "" || href.charAt(0) === "#" || href.indexOf("data:") === 0
        || href.indexOf("javascript:") === 0)
        return "";
    if (href.indexOf("//") === 0)
        return "https:" + href;
    if (/^https?:\/\//i.test(href))
        return href;
    const origin = originOf(baseUrl);
    if (origin === "")
        return "";
    if (href.charAt(0) === "/")
        return origin + href;
    // relative path - resolve against base URL directory
    const baseNoQuery = baseUrl.split("?")[0].split("#")[0];
    const lastSlash = baseNoQuery.lastIndexOf("/");
    const baseDir = lastSlash > 8 ? baseNoQuery.substring(0, lastSlash + 1) : (origin + "/");
    return baseDir + href;
}

// The longest tag the icon reader looks into; a longer one is passed over.
var MAX_TAG = 2048;

// The value of one attribute of a tag.
// Contract: tagAttr(attrs, name) reads attrs, the text between a tag's name
// and its ">", one attribute after another and gives the value of the first
// one called name, letter case aside: "" when it has no value, null when
// the tag has no such attribute. A name counts only where an attribute
// starts, so data-href is not href and "href=" inside another value is no
// attribute. Reading stops at the first thing that cannot start an
// attribute, a value whose quote never closes among them. Text that is no
// string has no attributes.
function tagAttr(attrs, name) {
    var want = "", m = null;
    if (typeof attrs !== "string" || typeof name !== "string" || name === "") return null;
    want = name.toLowerCase();
    // One step is what stands before the first attribute, or one attribute
    // (a name, then a value in either quote or bare, if it has one) with
    // what stands after it, or one character that is neither. A step
    // always starts where the last one ended, so nothing is searched for
    // and a tag of MAX_TAG characters is read once. A bare value does not
    // open with a quote: one that never closes leaves its attribute empty
    // and ends the reading at the quote.
    var step = /([\s\/]+)|([^\s=\/>"']+)(?:\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s>"'][^\s>]*))?)?[\s\/]*|[\s\S]/g;
    for (m = step.exec(attrs); m !== null; m = step.exec(attrs)) {
        if (m[1] !== undefined) continue;
        if (m[2] === undefined) return null;
        if (m[2].toLowerCase() === want) return m[3] || m[4] || m[5] || "";
    }
    return null;
}

// An attribute value with its ampersands as a browser reads them: "&amp;"
// (and "&AMP;"), "&#38;" and "&#x26;" with any zeros before the digits each
// become "&", once, so "&amp;amp;" is "&amp;". Every other reference is
// left as written. Contract: a string; "" for what is no string.
function ampDecoded(s) {
    return typeof s === "string" ? s.replace(/&(?:amp|AMP|#0*38|#[xX]0*26);/g, "&") : "";
}

// Every <link> whose rel names an icon, then every og:image, resolved and
// without repeats, in page order, as {url, kind} candidates for
// probeOrder: "page" for an icon link, "share" for an og:image.
// Safari's mask-icon is left out: it is one flat colour on transparency
// that the browser tints itself, and as a logo it is a black shape.
function extractIconLinks(html, baseUrl) {
    const icons = [], shares = [];
    const seen = {};
    if (!html)
        return [];
    // An address is resolved as a browser would have it: "?x=1&amp;y=2"
    // saved as written asked the host for a parameter called "amp;y".
    const keep = function(list, href, kind) {
        const resolved = resolveUrl(ampDecoded(href), baseUrl);
        if (resolved !== "" && !seen[resolved]) {
            seen[resolved] = true;
            list.push({ url: resolved, kind: kind });
        }
    };
    // One tag at a time, never past the next "<" and never longer than
    // MAX_TAG: the page comes from a record anyone can file, and the popup
    // reads it with no click. The old patterns ran two lazy runs per tag
    // over a head of "<meta/name='og:image'" with no ">" for 139 s on Qt
    // 6.12 (measured 2026-11-03), and the shell froze with them.
    const tagRe = new RegExp("<(link|meta)\\b([^<>]{0," + MAX_TAG + "})>", "gi");
    let m;
    while ((m = tagRe.exec(html)) !== null) {
        const attrs = m[2].replace(/\/\s*$/, "");
        if (m[1].toLowerCase() === "meta") {
            const prop = tagAttr(attrs, "property") || tagAttr(attrs, "name") || "";
            const content = tagAttr(attrs, "content");
            if (prop.toLowerCase() === "og:image" && content)
                keep(shares, content, "share");
            continue;
        }
        const rel = (tagAttr(attrs, "rel") || "").toLowerCase();
        const isIcon = rel.indexOf("icon") !== -1 || rel.indexOf("apple-touch") !== -1
                    || rel.indexOf("shortcut") !== -1 || rel.indexOf("fluid-icon") !== -1;
        if (!isIcon || rel.indexOf("mask-icon") !== -1)
            continue;
        const href = tagAttr(attrs, "href");
        if (href)
            keep(icons, href, "page");
    }
    return icons.concat(shares);
}

// Whether the settings page saves the best picture a hunt found. Re-fetch
// all asks the row's own logo first (kind "current"), so a find that is
// that very logo changes nothing, and any other find beat it or found it
// dead: a 16 px favicon or a banner used to replace a 1024 px logo the
// listener set, and a tab-sized find a dead one. An upgrade, a row whose
// logo is tab-sized, looks only for something larger.
// Contract: false for no find and for the row's own logo (current); for an
// upgrade, false for a tab-sized find too.
function keepsFind(best, current, upgrade) {
    if (!best || webUrlOrEmpty(best.url) === "") return false;
    if (webUrlOrEmpty(current) !== "" && best.url === current) return false;
    return !(upgrade === true && logoRank(best.url, best.size) === 4);
}

// The services a directory names as a station's homepage when the station
// has only a page there. The page's icons are the service's own. Measured on
// tunein.com/radio/EROTICA-LOUNGE-s260655/: TuneIn's 180 px apple-touch-icon
// was asked second and saved, and the station's og:image stood fourth.
// The stream hosts' list knows only where streams are rented, so of all
// these it held none.
// Only TuneIn was measured. The last eight are here by kind alone, a
// profile on a social service or a page in a radio catalogue, where the
// icon is never the tenant's. Other site builders (wordpress.com and the
// like) are left out: an owner often sets the icon there.
var HOMEPAGE_PLATFORMS = {
    "facebook.com": true, "instagram.com": true, "tunein.com": true,
    "radio.net": true, "onlineradiobox.com": true, "streema.com": true,
    "mytuner-radio.com": true, "mixcloud.com": true, "wixsite.com": true,
    "weebly.com": true, "blogspot.com": true, "sites.google.com": true,
    "twitter.com": true, "x.com": true, "youtube.com": true, "tiktok.com": true,
    "vk.com": true, "soundcloud.com": true, "linktr.ee": true, "radio.de": true
};

// Whether a homepage is a landlord's page: a station's page on a service
// from HOMEPAGE_PLATFORMS, or on a host that rents streams to many
// (HealLogic.sharedBase: zeno.fm, laut.fm).
// Contract: true only for a web address whose host is such a name or lies
// under one, whole labels compared: myradio.net is not radio.net, and
// maps.google.com is not sites.google.com.
function landlordPage(u) {
    // webUrlOrEmpty reads a list holding one address as that address.
    if (typeof u !== "string") return false;
    var host = StreamLogic.hostOf(webUrlOrEmpty(u));
    if (host === "") return false;
    if (HealLogic.sharedBase(StreamLogic.baseDomain(host))) return true;
    var labels = host.split(".");
    for (var i = 0; i < labels.length; i++)
        if (HOMEPAGE_PLATFORMS[labels.slice(i).join(".")] === true) return true;
    return false;
}

// The Sky Media homepages use the same tab icon for different stations.
// Each channel page names its own artwork in the network's station directory.
function skyChannelPage(home, stationName) {
    const channel = /^https:\/\/(skyplus|retrofm|relaxfm)\.sky\.ee\/?$/i.exec(String(home || ""));
    const name = String(stationName || "").trim().toLowerCase().replace(/\s+(?:estonia|eesti)$/, "").replace(/\s+/g, "");
    return channel !== null && name === channel[1].toLowerCase();
}

function skyNetworkIcon(url) {
    if (url === "https://sky.ee/favicon.ico") return true;
    return /^https?:\/\/(?:(?:skyplus|retrofm|relaxfm)\.)?sky\.ee\/favicon-96x96\.png$/i.test(String(url || ""));
}

function skyStationImage(url) {
    return /^https:\/\/sky\.ee\/storage\/radio-stations\/[^?#]+\.(?:png|webp|jpe?g)$/i.test(url);
}

// A hosted station's social image belongs to its page. The host's own
// icons belong to every station on it. Independent homepages can also
// offer their icon links and standard icon paths.
function homepageCandidates(images, homepage, stationName) {
    var home = webUrlOrEmpty(homepage);
    var list = Array.isArray(images) ? images : [];
    if (landlordPage(home))
        return list.filter(function(c) { return c !== null && typeof c === "object" && c.kind === "share"; });
    if (skyChannelPage(home, stationName)) {
        list = list.map(c => {
            if (c?.kind === "share" && skyStationImage(c.url))
                return { url: c.url, kind: "station" };
            return c;
        });
    }
    return list.concat(wellKnownIcons(originOf(home)));
}

// The paths sites keep icons at without naming them, on one origin, as
// "guess" candidates. No origin, no guesses.
function wellKnownIcons(origin) {
    var out = [];
    if (origin) {
        out.push(
            origin + "/apple-touch-icon.png",
            origin + "/apple-touch-icon-precomposed.png",
            origin + "/favicon-194x194.png",
            origin + "/favicon-192x192.png",
            origin + "/favicon-96x96.png",
            origin + "/favicon-32x32.png",
            origin + "/favicon.ico"
        );
    }
    return out.map(function(u) { return { url: u, kind: "guess" }; });
}

// The candidates still worth asking once a station's page has answered
// nothing: whatever somebody named, and no guessed path on that server.
function offSilentHost(candidates, page) {
    var host = HostGuard.hostOf(page);
    return candidates.filter(function(c) {
        return (c.kind !== "guess" && c.kind !== "host") || HostGuard.hostOf(c.url) !== host;
    });
}

// Whether a reply's first bytes are a picture: PNG, JPEG, GIF, ICO/CUR,
// BMP, WebP or SVG. The first five are known by their opening bytes. A
// bitmap and an SVG open with plain text ("BM", "<"), so they are asked
// for more: an XHTML error page, an RSS feed, a page with a drawing in its
// body and a sentence starting "BM" all passed here once, and the hunt
// saved them as logos.
function looksLikeImageBytes(buf) {
    if (!buf || buf.length < 4)
        return false;
    // PNG: 89 50 4E 47
    if (buf[0] === 0x89 && buf[1] === 0x50 && buf[2] === 0x4E && buf[3] === 0x47)
        return true;
    // JPEG: FF D8 FF
    if (buf[0] === 0xFF && buf[1] === 0xD8 && buf[2] === 0xFF)
        return true;
    // GIF: 47 49 46 38
    if (buf[0] === 0x47 && buf[1] === 0x49 && buf[2] === 0x46 && buf[3] === 0x38)
        return true;
    // ICO: 00 00 01 00 (icon) or 00 00 02 00 (cursor)
    if (buf[0] === 0x00 && buf[1] === 0x00 && (buf[2] === 0x01 || buf[2] === 0x02) && buf[3] === 0x00)
        return true;
    // BMP: 42 4D, then a header whose fields agree
    if (buf[0] === 0x42 && buf[1] === 0x4D)
        return _bmpHeader(buf);
    // WebP: RIFF....WEBP
    if (buf.length >= 12
        && buf[0] === 0x52 && buf[1] === 0x49 && buf[2] === 0x46 && buf[3] === 0x46
        && buf[8] === 0x57 && buf[9] === 0x45 && buf[10] === 0x42 && buf[11] === 0x50)
        return true;
    // SVG: '<', and the document's root element is svg
    if (buf[0] === 0x3C)
        return _svgRoot(buf);
    return false;
}

// How much of a reply is read for an SVG's root element. What drawing
// programs write before it (a declaration, a generator comment, a doctype
// with its entities) is a few hundred bytes.
var SVG_HEAD = 4096;

// Whether an XML document's root element is svg: declarations and other
// processing instructions, comments and one doctype are passed over, with
// white space between them, and the next thing has to be "<svg" ended by
// white space, ">" or "/", all of it inside the first SVG_HEAD bytes.
// Every construct is passed over once by a plain search for its end, so a
// reply made of half a megabyte of openings costs one look at that head.
// A doctype's own declarations end at its first "]". A reply this reads
// wrongly is refused, never taken.
function _svgRoot(b) {
    var n = Math.min(b.length, SVG_HEAD), s = "", i = 0, end = 0, sub = 0, c = 0, doctypes = 0;
    for (i = 0; i < n; i++) s += String.fromCharCode(b[i]);
    i = 0;
    while (i < n) {
        c = s.charCodeAt(i);
        if (c === 0x20 || c === 0x09 || c === 0x0A || c === 0x0D) {
            i++;
        } else if (s.substr(i, 4) === "<!--") {
            end = s.indexOf("-->", i + 4);
            if (end === -1) return false;
            i = end + 3;
        } else if (s.substr(i, 2) === "<?") {
            end = s.indexOf("?>", i + 2);
            if (end === -1) return false;
            i = end + 2;
        } else if (s.substr(i, 9) === "<!DOCTYPE") {
            if (++doctypes > 1) return false;
            end = s.indexOf(">", i + 9);
            sub = s.indexOf("[", i + 9);
            if (sub !== -1 && sub < end) {
                end = s.indexOf("]", sub + 1);
                if (end !== -1) end = s.indexOf(">", end + 1);
            }
            if (end === -1) return false;
            i = end + 1;
        } else {
            c = s.charCodeAt(i + 4);
            return s.substr(i, 4) === "<svg"
                && (c === 0x3E || c === 0x2F || c === 0x20 || c === 0x09 || c === 0x0A || c === 0x0D);
        }
    }
    return false;
}

// Whether the bytes open a Windows or OS/2 bitmap: "BM", both reserved
// words zero, a header length the format has, the pixels placed after the
// headers, one plane, a bit depth the format has, a width above zero and a
// height that is not zero (below zero means the rows run top down). Text
// cannot pass: the reserved words are four zero bytes.
function _bmpHeader(b) {
    var pixels = 0, dib = 0, w = 0, h = 0, planes = 0, bpp = 0;
    if (!(b.length >= 26) || b[0] !== 0x42 || b[1] !== 0x4D) return false;
    if (b[6] !== 0 || b[7] !== 0 || b[8] !== 0 || b[9] !== 0) return false;
    pixels = _le32(b, 10);
    dib = _le32(b, 14);
    if (pixels < 14 + dib) return false;
    if (dib === 12) {
        w = b[18] + b[19] * 256;
        h = b[20] + b[21] * 256;
        planes = b[22] + b[23] * 256;
        bpp = b[24] + b[25] * 256;
    } else if (dib === 40 || dib === 52 || dib === 56 || dib === 64 || dib === 108 || dib === 124) {
        if (b.length < 30) return false;
        w = _le32(b, 18);
        h = _le32(b, 22);
        planes = b[26] + b[27] * 256;
        bpp = b[28] + b[29] * 256;
        // Signed in the file: a width with its top bit set is below zero.
        if (w >= 0x80000000) return false;
    } else {
        return false;
    }
    return planes === 1 && w > 0 && h !== 0
        && (bpp === 1 || bpp === 4 || bpp === 8 || bpp === 16 || bpp === 24 || bpp === 32);
}

// What the logo hunt makes of one reply.
// Contract: { image, size }. image says whether a logo may be made of the
// bytes, size is imageSize(buf) when it may and null when not. When the
// listener asked for the hunt (strict is not true) every picture
// looksLikeImageBytes knows will do. When nobody clicked (strict is true)
// the picture must also say its size, or be an SVG or a bitmap, the two
// formats imageSize does not read. Bytes that are no list give
// { image: false, size: null }.
function logoVerdict(buf, strict, requirePngEnd) {
    var size = null;
    if (!looksLikeImageBytes(buf) || (requirePngEnd && !hasPngEnd(buf))) return { image: false, size: null };
    size = imageSize(buf);
    // looksLikeImageBytes has vouched for the bytes, so "<" is an SVG and
    // "BM" a bitmap, each held to a check as tight as a size.
    if (strict === true && size === null && buf[0] !== 0x3C && !(buf[0] === 0x42 && buf[1] === 0x4D))
        return { image: false, size: null };
    return { image: true, size: size };
}

// The pixel size a picture's own header declares, { width, height }, or
// null when the bytes are none of the formats below or stop before the
// size. Nothing is decoded, only the header is read.
//   PNG   the IHDR chunk, which the format puts first.
//   GIF   the logical screen.
//   ICO   the FIRST entry of the directory (a 0 byte means 256), because
//         that is the one Qt paints: an icon holding 16 and 256 px
//         entries, 16 first, came out 16 px wide with sourceSize 64 and
//         with sourceSize 256 (Qt 6.12, measured 2026-11-02).
//   JPEG  the first SOF marker, found by walking the segments by their
//         lengths, so the thumbnail an EXIF block carries is never taken
//         for the picture. Raadio Kadi's 1200x1200 logo is progressive:
//         SOF2 at byte 213, behind JFIF, Ducky, Adobe and DQT segments.
//         EXIF orientation is not read, a turned picture keeps its shorter
//         side and its shape.
//   WebP  the VP8 (lossy), VP8L (lossless) and VP8X (extended) headers.
// BMP, SVG and anything else answer null.
function imageSize(buf) {
    var b = buf, chunk = "";
    if (!b || !(b.length >= 10)) return null;
    if (b[0] === 0x89 && b[1] === 0x50 && b[2] === 0x4E && b[3] === 0x47) {
        if (b.length < 24 || _tag(b, 12) !== "IHDR") return null;
        return _size(_be32(b, 16), _be32(b, 20));
    }
    if (b[0] === 0x47 && b[1] === 0x49 && b[2] === 0x46 && b[3] === 0x38)
        return _size(b[6] + b[7] * 256, b[8] + b[9] * 256);
    if (b[0] === 0 && b[1] === 0 && (b[2] === 1 || b[2] === 2) && b[3] === 0) {
        if (b.length < 22 || b[4] + b[5] * 256 < 1) return null;
        return _size(b[6] || 256, b[7] || 256);
    }
    if (b[0] === 0xFF && b[1] === 0xD8) return _jpegSize(b);
    if (b.length >= 16 && _tag(b, 0) === "RIFF" && _tag(b, 8) === "WEBP") {
        chunk = _tag(b, 12);
        if (chunk === "VP8 ") {
            if (b.length < 30 || b[23] !== 0x9D || b[24] !== 0x01 || b[25] !== 0x2A) return null;
            return _size((b[26] + b[27] * 256) & 0x3FFF, (b[28] + b[29] * 256) & 0x3FFF);
        }
        if (chunk === "VP8L") {
            if (b.length < 25 || b[20] !== 0x2F) return null;
            return _size(1 + (b[21] | ((b[22] & 0x3F) << 8)),
                         1 + ((b[22] >> 6) | (b[23] << 2) | ((b[24] & 0x0F) << 10)));
        }
        if (chunk === "VP8X") {
            if (b.length < 30) return null;
            return _size(1 + b[24] + b[25] * 256 + b[26] * 65536, 1 + b[27] + b[28] * 256 + b[29] * 65536);
        }
    }
    return null;
}

function _tag(b, i) {
    return String.fromCharCode(b[i], b[i + 1], b[i + 2], b[i + 3]);
}

function _be16(b, i) {
    return b[i] * 256 + b[i + 1];
}

// Multiplied, not shifted: a shift works in 32-bit signed integers and
// turns a width with its top bit set into a negative number.
function _be32(b, i) {
    return ((b[i] * 256 + b[i + 1]) * 256 + b[i + 2]) * 256 + b[i + 3];
}

// PNG signature followed by a file ending with the zero-length IEND and its CRC.
function hasPngEnd(b) {
    const end = b.length - 12;
    return end >= 33 && _be32(b, 0) === 0x89504e47 && _be32(b, 4) === 0x0d0a1a0a
        && _be32(b, end) === 0 && _tag(b, end + 4) === "IEND" && _be32(b, end + 8) === 0xae426082;
}

function _le32(b, i) {
    return ((b[i + 3] * 256 + b[i + 2]) * 256 + b[i + 1]) * 256 + b[i];
}

function _size(w, h) {
    return (w > 0 && h > 0) ? { width: w, height: h } : null;
}

// Segment by segment from the start of the file. Every segment but the
// few bare markers says how long it is, and its payload is skipped
// unread: an APP1 holding an EXIF thumbnail holds a frame header too.
function _jpegSize(b) {
    var i = 2, m = 0, len = 0;
    while (i + 3 < b.length) {
        if (b[i] !== 0xFF) return null;
        m = b[i + 1];
        if (m === 0xFF) {
            i += 1;                      // fill byte before the marker
        } else if (m === 0xD8 || m === 0x01 || (m >= 0xD0 && m <= 0xD7)) {
            i += 2;                      // markers with no length
        } else if (m === 0xD9 || m === 0xDA) {
            return null;                 // the image ended, or its scan began, with no frame header
        } else {
            len = _be16(b, i + 2);
            if (len < 2) return null;
            // C4, C8 and CC share the range and are tables, not frames.
            if (m >= 0xC0 && m <= 0xCF && m !== 0xC4 && m !== 0xC8 && m !== 0xCC)
                return (i + 8 < b.length) ? _size(_be16(b, i + 7), _be16(b, i + 5)) : null;
            i += 2 + len;
        }
    }
    return null;
}

// A logo source that is small by construction: bare /favicon.ico, an
// explicit 16/32-pixel variant, or the Google s2 service (64 px). Worth
// one upgrade attempt when the user asks for logos — a 16 px icon
// upscaled into the popup's cover panel reads as "broken logo".
function tinyLogoUrl(u) {
    return /(?:^|\/)favicon\.ico(?:$|\?)|favicon-(?:16|32)x(?:16|32)|google\.com\/s2\/favicons/i
           .test(String(u || ""));
}

// ── Which picture a logo hunt keeps ─────────────────────────────────────
// Sizes are the shorter side in pixels, as imageSize reads it.
//
// LARGE_SIDE 96: half again the 64 px every station row decodes its logo
// at (MediaListItem sourceSize), so a large logo is never upscaled in the
// list. The vinyl centre (256) and the cover panel (600) still upscale it.
// TINY_SIDE 32: the sizes browser tabs use, 16 to 32. A row upscales them
// two to four times; Raadio Kadi's favicon.ico is one of them, 16 px.
// Square enough: the longer side at most 5/4 of the shorter. Both views
// crop a logo to a square (PreserveAspectCrop), and at 5:4 the crop keeps
// 80% of the picture's width, where a 1200x630 sharing banner keeps 52%.
var LARGE_SIDE = 96;
var TINY_SIDE = 32;

// A saved logo the station's own homepage may better: a side under
// THIN_SIDE, the 64 px every station row decodes at, or one side more than
// twice the other, of which the square crop keeps less than half. What takes
// its place is BETTER_SIDE or more and square enough, as above.
var THIN_SIDE = 64;
var BETTER_SIDE = 128;

function isThin(size) {
    if (!size) return false;
    var side = Math.min(size.width, size.height);
    return side < THIN_SIDE || Math.max(size.width, size.height) > 2 * side;
}

function fillsSquare(size) {
    if (!size) return false;
    var side = Math.min(size.width, size.height);
    return side >= BETTER_SIDE && 4 * Math.max(size.width, size.height) <= 5 * side;
}

// How a probed picture would do as the station's logo, 0 best:
//   0  square enough and LARGE_SIDE or more
//   1  square enough, between the two sides
//   2  no size to read (an SVG paints at any size; a header nobody knows)
//   3  any other shape over TINY_SIDE, a sharing banner
//   4  tiny: TINY_SIDE or less whatever the shape (a 1x10000 strip too),
//      a tiny-class address whose size is unknown, and Google's icon
//      service whatever it answers, the old ladder's last resort and
//      somebody else's copy of the icon
// A bare favicon.ico with a known size is judged by the picture Qt paints.
function logoRank(url, size) {
    var side = 0, edge = 0;
    if (/google\.com\/s2\/favicons/i.test(String(url || ""))) return 4;
    if (!size) return tinyLogoUrl(url) ? 4 : 2;
    side = Math.min(size.width, size.height);
    edge = Math.max(size.width, size.height);
    if (side <= TINY_SIDE) return 4;
    if (4 * edge > 5 * side) return 3;
    return side >= LARGE_SIDE ? 0 : 1;
}

// The best of the pictures a hunt found, {url, size} entries in the order
// they were asked: the lowest rank, then the longer shorter side, then the
// first asked. null when nothing was found.
function bestLogo(found) {
    var best = null, bestRank = 5, bestSide = -1, rank = 0, side = 0;
    for (var i = 0; found && i < found.length; i++) {
        if (!found[i]) continue;
        rank = logoRank(found[i].url, found[i].size);
        side = found[i].size ? Math.min(found[i].size.width, found[i].size.height) : 0;
        if (rank < bestRank || (rank === bestRank && side > bestSide)) {
            best = found[i];
            bestRank = rank;
            bestSide = side;
        }
    }
    return best;
}

// The addresses a hunt asks, in the order it asks them, each once.
// Candidates are {url, kind}: "page" for a link the page names as its icon
// (or the directory's own logo field), "share" for its og:image, "guess"
// for a well-known path on the homepage nobody declared and for Google's
// icon service, "host" for one on the stream's own server.
//   1. what the page names, unless tiny by its address: that is the logo
//   2. a guessed /apple-touch-icon.png, the path iOS asks for unasked
//   3. the og:image, often the logo (Kadi's is) but sometimes a photo,
//      which is why the station's own icons go first
//   4. the other guesses on the homepage
//   5. the stream host's paths, after everything the homepage offers:
//      Kadi streams from a CDN, and a CDN's icon is the CDN's
//   6. everything tiny by its address
//   7. Google's icon service
function probeOrder(candidates) {
    var lanes = [[], [], [], [], [], [], [], []], seen = {}, out = [], c = null, u = "", lane = 0;
    const hasChannelLogo = (candidates || []).some(candidate => candidate?.kind === "station");
    for (var i = 0; candidates && i < candidates.length; i++) {
        c = candidates[i];
        if (!c || typeof c.url !== "string" || c.url === "") continue;
        u = c.url;
        // The logo the row already has goes first, whatever its address, so
        // it is weighed against every find and kept on a tie.
        if (c.kind === "current" && hasChannelLogo && skyNetworkIcon(u)) { lanes[1].push(u); continue; }
        if (c.kind === "current") { lanes[0].push(u); continue; }
        if (c.kind === "station") { lanes[0].push(u); continue; }
        if (/google\.com\/s2\/favicons/i.test(u)) lane = 7;
        else if (tinyLogoUrl(u)) lane = 6;
        else if (c.kind === "page") lane = 1;
        else if (c.kind === "share") lane = 3;
        else if (c.kind === "host") lane = 5;
        else if (/\/apple-touch-icon\.png$/i.test(u)) lane = 2;
        else lane = 4;
        lanes[lane].push(u);
    }
    for (var l = 0; l < lanes.length; l++) {
        for (var k = 0; k < lanes[l].length; k++) {
            if (seen[lanes[l][k]]) continue;
            seen[lanes[l][k]] = true;
            out.push(lanes[l][k]);
        }
    }
    return out;
}

// Whether a hunt has asked enough. It stops at the first large square:
// the order puts what the station names first, and a large picture there
// is the logo. Otherwise it asks at most PROBE_CAP addresses once a real
// picture is in hand: Kadi's logo is the second address asked (behind
// one 404), and six leaves room for a page's own icons and the guess
// behind them. With nothing real yet it goes on to PROBE_LIMIT, as the
// old ladder went on to its end: a station whose only icon is the bare
// /favicon.ico has it seventh in the popup's list, behind five guessed
// paths and favicon-32x32.png. A page naming forty dead icons gets twelve
// requests, not forty.
var PROBE_CAP = 6;
var PROBE_LIMIT = 12;

function huntSettled(found, asked) {
    var n = found ? found.length : 0;
    for (var i = 0; i < n; i++)
        if (found[i] && logoRank(found[i].url, found[i].size) === 0) return true;
    return asked >= PROBE_LIMIT || (asked >= PROBE_CAP && n > 0);
}

// The homepage a name search may lend a saved station to look for a logo
// on: the first public one among the same donorRows that may lend it a
// logo, so a namesake's page is never read for it.
function pickHomepage(rows, wantNorm, normFn, savedUrl, asked) {
    var from = donorRows(rows, wantNorm, normFn, savedUrl, asked), home = "";
    for (var i = 0; i < from.length; i++) {
        home = webUrlOrEmpty((from[i] || {}).homepage);
        if (home !== "") return home;
    }
    return "";
}

// Initials for the monogram avatar. Two words give one code point from
// each ("Raadio Elmar" -> RE); one word gives its first two ("Elmar" ->
// EL, "R2" -> R2). Code points via Array.from so astral characters
// cannot be split; no diacritic folding — Õ stays Õ, it IS the identity.
// Leading punctuation is stripped per word; a name with nothing usable
// returns "" and the caller keeps its old empty-state.
function monogramText(name) {
    var s = (name === undefined || name === null) ? "" : String(name).trim();
    if (s === "") return "";
    var toks = s.split(/\s+/);
    var cleaned = [];
    for (var i = 0; i < toks.length; i++) {
        // Letters of the scripts station names actually come in: Latin
        // (with its extensions), Cyrillic, Greek, Hebrew, Arabic, kana,
        // CJK, Hangul — a Greek or Japanese station deserves its initials
        // exactly as much as an Estonian one.
        var t = toks[i].replace(/^[^0-9A-Za-zÀ-ɏЀ-ӿͰ-Ͽ֐-׿؀-ۿ぀-ヿ一-鿿가-힯]+/, "");
        if (t !== "") cleaned.push(t);
    }
    if (cleaned.length === 0) return "";
    if (cleaned.length >= 2)
        return (Array.from(cleaned[0])[0] + Array.from(cleaned[1])[0]).toUpperCase();
    var cp = Array.from(cleaned[0]);
    return (cp.length >= 2 ? cp[0] + cp[1] : cp[0]).toUpperCase();
}

// Deterministic hue for the monogram tint: djb2 over the folded name,
// constrained to 90–230° — greens through blues, so the widget's emerald
// identity stays coherent and red (= danger/recording) is never handed
// out as a station color. Same name, same color, every session.
function monogramHue(name) {
    var s = ((name === undefined || name === null) ? "" : String(name)).trim().toLowerCase();
    var h = 5381;
    for (var i = 0; i < s.length; i++) h = ((h << 5) + h + s.charCodeAt(i)) | 0;
    return 90 + (Math.abs(h) % 141);
}

// The logo cache's shell commands, for {md5: address}: the first list only
// maps what is already on disk, the second downloads the missing ones. sh
// gets a command as one argument and Linux refuses one of 128 KB. From about
// 1300 stations the download command was longer and not one logo was saved,
// so each list is cut into commands of their own.
var _COMMAND_BYTES = 100000;
var _CACHE_DIR = 'd="${XDG_CACHE_HOME:-$HOME/.cache}/onair-favicons"; ';
var _BROWSER = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36";

function cacheCommands(hashToUrl) {
    const hashes = Object.keys(hashToUrl);
    // Phase 1, instant: map whatever is already on disk (milliseconds), so a
    // restart shows cached logos immediately, offline included.
    const listing = ': FAV_LIST; ' + _CACHE_DIR + 'echo "DIR $d"; for h in ';
    const listed = '; do [ -s "$d/$h" ] && echo "OK $h"; done; true';
    // Phase 2, background: download the missing ones sequentially with an
    // atomic tmp+mv write (safe against two widget instances) and a file(1)
    // mime check. The per-URL logic is ONE shell function, defined once and
    // called per URL, so the quoting surface stays small. Two deliberate
    // asymmetries in the failure handling:
    //   * curl exit 6/7/28/35 (DNS, connect, timeout, TLS connect) does NOT
    //     touch .fail. Those are the machine's network, not the host's
    //     answer, and a 24 h marker laid during an offline boot used to
    //     defeat the network-up resync written for exactly that.
    //   * the mime gate is a WHITELIST of formats Qt actually decodes:
    //     "image/*" happily cached AVIF/HEIC that every consumer then failed
    //     on, which read as "logo randomly missing".
    const fetching = ': FAV_SYNC; command -v curl >/dev/null 2>&1 || { echo __NO_CURL__; exit 0; }; '
        + 'command -v file >/dev/null 2>&1 || { echo __NO_FILE__; exit 0; }; '
        + _CACHE_DIR + 'mkdir -p "$d" || exit 0; echo "DIR $d"; '
        + 'find "$d" -type f -mtime +180 -delete 2>/dev/null; '
        + 'fetch() { f="$d/$1"; if [ -s "$f" ]; then echo "OK $1"; return; fi; '
        + '[ -n "$(find "$f.fail" -mmin -1440 2>/dev/null)" ] && return; '
        + 'if curl -sS --fail --proto \'=http,https\' -L --max-redirs 5 --connect-timeout 3 -m 10 --max-filesize 2097152 '
        + '-A \'' + _BROWSER + '\' -o "$f.tmp.$$" --url "$2"; then '
        + 'case "$(file -b --mime-type "$f.tmp.$$")" in '
        + 'image/png|image/jpeg|image/gif|image/webp|image/bmp|image/x-ms-bmp|image/vnd.microsoft.icon|image/x-icon|image/svg+xml) '
        + 'mv -f "$f.tmp.$$" "$f" && rm -f "$f.fail";; '
        + '*) rm -f "$f.tmp.$$"; touch "$f.fail";; esac; '
        + 'else rc=$?; rm -f "$f.tmp.$$"; case "$rc" in 6|7|28|35) ;; *) touch "$f.fail";; esac; fi; '
        + '[ -s "$f" ] && echo "OK $1"; }; ';
    return [
        _commands(listing, hashes.map(h => h + " "), listed),
        _commands(fetching, hashes.map(h => "fetch " + h + " " + PodcastLogic.shQuote(hashToUrl[h]) + "; "), "true")
    ];
}

// head + as many whole items as fit + tail, until every item has gone. One
// too long to fit even alone is left out: sh would refuse its command, and an
// address of that length is no logo.
function _commands(head, items, tail) {
    const room = _COMMAND_BYTES - _bytes(head + tail);
    const commands = [];
    let body = "", used = 0;
    for (const item of items) {
        const size = _bytes(item);
        if (size >= room) continue;
        if (used + size >= room) {
            commands.push(head + body + tail);
            body = "";
            used = 0;
        }
        body += item;
        used += size;
    }
    if (body !== "") commands.push(head + body + tail);
    return commands;
}

// What sh is handed is counted in UTF-8 bytes, and a Cyrillic letter is two.
function _bytes(text) {
    let total = 0;
    for (const c of text) {
        const code = c.codePointAt(0);
        total += code < 0x80 ? 1 : code < 0x800 ? 2 : code < 0x10000 ? 3 : 4;
    }
    return total;
}
