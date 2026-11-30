// SPDX-FileCopyrightText: 2026 Egon Greenberg
// SPDX-License-Identifier: LGPL-2.0-or-later
.pragma library
.import "SearchLogic.js" as SearchLogic

var maxAgeMs = 120000;

// A query or a broadcast title as bare words with one space between them.
// Not \p{L}: Qt's V4 does not know it (on Qt 6.12.1 /\p{L}/u.test("a") is
// false), so nothing was replaced and "Mr. Brightside" kept its full stop:
// "mr brightside" did not find it, nor "ac dc" AC/DC. The class is the one
// SearchLogic._nameTokens splits on. Apostrophes go out first, so "Don't"
// and "dont" are one word.
function words(value) {
    return SearchLogic.fold(value).replace(/['\u2019]/g, "")
        .replace(/[^a-z0-9\u00c0-\u1fff\u2c00-\uffff]+/g, " ").trim();
}

function text(value, max) {
    if (typeof value !== "string" || value.length > max) return "";
    for (let i = 0; i < value.length; ++i) {
        const code = value.charCodeAt(i);
        if (code < 32 || code === 127) return "";
    }
    return value.trim();
}

function matchRow(raw, now) {
    if (!raw || raw.classification !== "song" || raw.is_stale || !raw.station) return null;
    var confirmed = Date.parse(text(raw.confirmed_at, 48));
    if (!Number.isFinite(confirmed) || confirmed > now + 5000 || now - confirmed >= maxAgeMs) return null;
    var st = raw.station;
    var name = text(st.name, 300), url = text(st.stream_url, 2048), id = text(st.id, 36);
    var artist = text(raw.artist, 300), title = text(raw.title, 500);
    if (!name || !artist || !title || !/^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i.test(id)) return null;
    if (!/^https?:\/\/[^\s\\/@?#]+(?:[/?#][^\s\\]*)?$/i.test(url) || !SearchLogic.isProbeSafeHost(url)) return null;
    var codec = text(st.codec, 24).toUpperCase(), cc = text(st.country, 2).toUpperCase();
    var reported = { name: name, url: url, codec: codec, bitrate: st.bitrate };
    var rate = SearchLogic.stationSaysFlac(reported, codec) ? SearchLogic.kbps(st.bitrate) : SearchLogic.soundRate(reported);
    return {artist: artist, title: title, expires: confirmed + maxAgeMs,
            station: {name:name, url:url, countrycode:/^[A-Z]{2}$/.test(cc) ? cc : "", bitrate:rate,
                      codec:codec, stationuuid:id.toLowerCase(), recordability:text(st.recordability, 32),
                      directMp3:codec === "MP3" && st.is_hls === false && !/\.m3u8?(?:[?#]|$)/i.test(url)}};
}

function results(body, query, now) {
    var sought = words(query);
    if (!sought || !body || !Array.isArray(body.data)) return [];
    var matches = [], tokens = sought.split(" ");
    for (let i = 0; i < Math.min(100, body.data.length); ++i) {
        const row = matchRow(body.data[i], now);
        if (!row) continue;
        const artist = words(row.artist), title = words(row.title), both = " " + artist + " " + title + " ";
        if (!tokens.every(function(word) { return both.indexOf(" " + word + " ") !== -1; })) continue;
        row.rank = artist === sought ? 0 : title === sought ? 1 : 2;
        matches.push(row);
    }
    matches.sort(function(a,b) {
        return a.rank - b.rank || b.station.bitrate - a.station.bitrate || b.expires - a.expires
               || a.station.name.localeCompare(b.station.name);
    });
    var seen = Object.create(null);
    return matches.filter(function(row) {
        var key = SearchLogic.urlKey(row.station.url);
        if (seen[key]) return false;
        seen[key] = true;
        return true;
    });
}

function sameSong(before, after) {
    return !!after && before.station.stationuuid === after.station.stationuuid
        && words(before.artist) === words(after.artist) && words(before.title) === words(after.title);
}

// When the directory may be asked again after a 429 or 503: its Retry-After,
// in seconds or as a date, and a minute when it sent none that can be read.
// Never more than a day ahead. The service's daily quota is the longest
// wait it can mean, and 999999999 seconds locked the search until the next
// login, because the stamp lives as long as the panel does.
function retryTime(value, now) {
    var header = String(value || "").trim();
    var when = /^\d+$/.test(header) ? now + Number(header) * 1000 : Date.parse(header);
    return when > now ? Math.min(when, now + 86400000) : now + 60000;
}
