/*
 *  SPDX-FileCopyrightText: 2026 Egon Greenberg
 *
 *  SPDX-License-Identifier: LGPL-2.0-or-later
 */
// What a stream URL can tell without touching the network: its host, the
// registrable domain behind that host, the container format the path
// implies, and — given a radio-browser answer — whether a safer, better
// mount of the same station exists. Pure functions; the XHR plumbing and
// caches stay with the engine.
.pragma library
.import "SearchLogic.js" as SearchLogic

// MediaPlayer.source is a url, and Qt writes it its own way: %3d reads back as
// %3D and %20 as a space. The BBC's stations are saved like that, and neither a
// click nor a failure matched them again. An address that is only the player's
// spelling of the saved one comes back as saved.
function savedSpelling(source, saved) {
    const text = String(source);
    return text && saved && text === String(Qt.resolvedUrl(saved)) ? saved : text;
}

function hostOf(url) {
    // Strip userinfo and keep IPv6 brackets whole — "user@host" or
    // "[::1]:8000" would otherwise yield the wrong host.
    const m = String(url).match(/^https?:\/\/(?:[^\/?#@]*@)?(\[[^\]]*\]|[^\/:?#]+)/i);
    return m ? m[1].toLowerCase() : "";
}

// Radio Paradise publishes several independent programs on the same servers.
// Its stream picker names the program in the mount and the encoding after it.
function radioParadiseMix(url) {
    const address = /^https?:\/\/stream(?:-[a-z]+\d+)?\.radioparadise\.com(?::(?:80|443))?\/([^/?#]+)(?:[?#].*)?$/i.exec(String(url));
    if (!address) return "";
    const mount = address[1];
    if (/^(?:flac(?:m|bg)?|(?:aac|mp3)-\d+|ogg-192m)$/.test(mount)) return "main";
    if (mount === "serenity" || mount === "sanctuary") return mount;
    const named = /^(mellow|rock|global|beyond|velvet|parasoul|serenity|kfat|radio2050|eclectic|world-etc)-(?:flac(?:m|bg)?|32|64|128|192|320)$/.exec(mount);
    return named ? named[1] : "";
}

function matchesRadioParadiseMix(saved, candidate) {
    const mix = radioParadiseMix(saved);
    return !mix || radioParadiseMix(candidate) === mix;
}

function nelonenRenditionKbps(url) {
    return SearchLogic.nelonenRenditionKbps(url);
}

// Groove FM reports Playing on a direct Qt HLS connection, but the audio
// stays silent, so a relay that cannot run is worth telling its listener
// about. HitMix plays directly.
function needsHlsRelay(url) {
    return /^https?:\/\/aud-stream-groove\.nm-elemental\.nelonenmedia\.fi\/playlist-256000\.m3u8(?:[?#].*)?$/i.test(String(url));
}

function baseDomain(domain) {
    if (!domain) return "";
    // An IP literal has no registrable "base" — exact match only.
    if (domain.charAt(0) === "[" || /^\d+(\.\d+){3}$/.test(domain)) return domain;
    const parts = domain.split(".");
    if (parts.length <= 2) return domain;
    // ccSLD heuristic (no bundled public-suffix list): under a
    // "co.uk"-style pair the registrable name is THREE labels — two
    // would make every *.co.uk host look like the same station.
    const n = /(^|\.)(co|com|net|org|gov|edu|ac|or|ne|go)\.[a-z]{2}$/.test(parts.slice(-2).join(".")) ? 3 : 2;
    return parts.slice(-n).join(".");
}

// strict: extension-only verdict, used by the RECORDER's container
// choice — a substring guess ("mp3" somewhere in the path) written with
// -c copy into .mp3 produces a broken file when the codec is anything
// else; "unknown" routes to mka, which holds any codec. Playback
// heuristics (canRecordUrl, auto-bitrate) keep the fuzzy match, where
// a wrong guess costs nothing.
function streamFormat(url, strict) {
    const lower = String(url).toLowerCase();
    const noQuery = lower.split(/[?#]/, 1)[0];
    if (noQuery.endsWith(".m3u8")) return "hls";
    if (noQuery.endsWith(".m3u")) return "playlist";
    if (noQuery.endsWith(".pls")) return "playlist";
    if (noQuery.endsWith(".aac") || noQuery.endsWith(".aacp")) return "aac";
    if (noQuery.endsWith(".ogg")) return "ogg";
    if (noQuery.endsWith(".opus")) return "opus";
    if (noQuery.endsWith(".flac")) return "flac";
    if (noQuery.endsWith(".mp3")) return "mp3";
    if (strict) return "unknown";
    if (noQuery.indexOf("aacp") !== -1 || noQuery.indexOf("aac") !== -1) return "aac";
    if (noQuery.indexOf("mp3") !== -1) return "mp3";
    return "unknown";
}

function _audioCodec(label, format) {
    const codec = String(label || "").trim().toLowerCase();
    if (/^(aacp?|aac\+|aac-lc|he-aac(?:v2)?)$/.test(codec)) return "aac";
    if (/^(mp3|flac|opus|vorbis)$/.test(codec)) return codec;
    if (codec === "ogg" && format !== "flac" && format !== "opus") return "ogg";
    return format;
}

function _compatibleCodecs(a, b) {
    if (a === b || a === "unknown" || b === "unknown") return true;
    // The directory also uses OGG for the container alone.
    const insideOgg = a === "ogg" ? b : (b === "ogg" ? a : "");
    return /^(flac|opus|vorbis)$/.test(insideOgg);
}

// The codec a directory's label names, "" when it says nothing known. "ogg"
// names the wrapper alone.
function namedCodec(label) {
    const codec = _audioCodec(label, "unknown");
    return codec === "unknown" ? "" : codec;
}

// Given a radio-browser search answer, the station's display name and the
// URL already playing, pick the best safe upgrade — or hand the original
// back. Every refusal in here is load-bearing; the tests hold the full
// list of reasons not to switch.
function pickBitrateUpgrade(results, stationName, origUrl) {
    const nameLower = (stationName || "").replace(/\s+/g, " ").trim().toLowerCase();
    const orig = (origUrl || "").toString();
    const origBase = baseDomain(hostOf(orig));
    const origFmt = streamFormat(orig);
    const origUrlNoProto = orig.replace(/^https?:\/\//i, "").replace(/\/$/, "").toLowerCase();

    // First pass: find the user's exact URL in the results so we
    // know its reported bitrate. Without this floor, the first
    // same-bitrate candidate would be picked as a false "upgrade".
    // Either of a row's addresses counts: a heal saves the one the
    // station handed in (url) when the checker's (url_resolved) is a
    // rotating edge of the same station.
    const fold = (u) => (u || "").toString().replace(/^https?:\/\//i, "").replace(/\/$/, "").toLowerCase();
    let origBr = 0;
    let origCodec = origFmt;
    let foundOrig = false;
    for (const r of results) {
        const rn = (r.name || "").replace(/\s+/g, " ").trim().toLowerCase();
        if (rn !== nameLower) continue;
        if (origUrlNoProto === "") break;
        if (fold(r.url_resolved) !== origUrlNoProto && fold(r.url) !== origUrlNoProto) continue;
        origBr = SearchLogic.soundRate(r);
        origCodec = _audioCodec(r.codec, origFmt);
        foundOrig = true;
        break;
    }
    // If we can't find the user's URL in radio-browser we can't
    // judge "higher bitrate" safely — skip the upgrade entirely.
    // Same when its reported bitrate is 0: that is the
    // directory's "unknown", not a floor, and treating it as
    // one let any low-rate sibling replace an unreported
    // main mount as an "upgrade". No baseline, no switch.
    if (!foundOrig || origBr === 0) return orig;

    // Second pass: pick the candidate with the highest bitrate
    // that's STRICTLY greater than what the user already has.
    let bestBr = origBr;
    let bestUrl = orig;
    for (const r of results) {
        const rn = (r.name || "").replace(/\s+/g, " ").trim().toLowerCase();
        if (rn !== nameLower) continue;
        const url = (r.url_resolved || r.url || "").toString();
        if (!url) continue;
        if (baseDomain(hostOf(url)) !== origBase) continue;
        if (!matchesRadioParadiseMix(orig, url)) continue;
        const urlFmt = streamFormat(url);
        // Reject playlist wrappers — Qt may follow them but our
        // ICY reader cannot, and HLS support differs by backend.
        if (urlFmt === "playlist" || urlFmt === "hls") continue;
        // Don't silently switch codecs (mp3→aac etc).
        if (origFmt !== "unknown" && urlFmt !== "unknown"
            && origFmt !== urlFmt) continue;
        if (!_compatibleCodecs(origCodec, _audioCodec(r.codec, urlFmt))) continue;
        const br = SearchLogic.soundRate(r);
        if (br > bestBr) {
            bestBr = br;
            bestUrl = url;
        }
    }
    return bestUrl;
}
