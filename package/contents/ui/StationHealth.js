// SPDX-FileCopyrightText: 2026 Egon Greenberg
// SPDX-License-Identifier: LGPL-2.0-or-later
.pragma library

var DAY = 86400000;
var DAYS = 30;
var WINDOW = DAYS * DAY;
var LIMIT = 128;

// Only opaque keys computed by the caller belong in the local settings.
function digest(key) {
    return typeof key === "string" && /^[0-9a-f]{32}$/.test(key);
}

function read(raw) {
    if (typeof raw !== "string" || !raw || raw.length > 80 * 1024) return {};
    try {
        const rows = JSON.parse(raw);
        if (rows && typeof rows === "object" && !Array.isArray(rows)) return rows;
    } catch (_error) {
        return {};
    }
    return {};
}

// Keep the earliest observation in each 24-hour interval. Repeated retries
// must never push the next eligible observation further into the future.
function observations(row, nowMs) {
    if (!Array.isArray(row)) return [];
    const times = [];
    for (const t of row) {
        if (!Number.isSafeInteger(t) || t <= 0) continue;
        if (nowMs && (t > nowMs || nowMs - t >= WINDOW)) continue;
        if (!times.length || t - times[times.length - 1] >= DAY) times.push(t);
    }
    return times.slice(-DAYS);
}

function write(rows, nowMs) {
    const clean = Object.create(null);
    for (const key of Object.keys(rows)) {
        if (!digest(key)) continue;
        const times = observations(rows[key], nowMs);
        if (times.length) clean[key] = times;
    }
    const keys = Object.keys(clean);
    if (keys.length > LIMIT) {
        const last = key => clean[key][clean[key].length - 1];
        keys.sort((a, b) => last(a) - last(b));
        for (const key of keys.slice(0, -LIMIT)) delete clean[key];
    }
    return JSON.stringify(clean);
}

// Each unsuccessful search for a saved station supplies one observation.
function record(raw, key, nowMs) {
    const rows = read(raw);
    if (!Number.isSafeInteger(nowMs) || nowMs <= 0) return write(rows);
    if (digest(key)) {
        if (!Array.isArray(rows[key])) rows[key] = [];
        rows[key].push(nowMs);
    }
    return write(rows, nowMs);
}

// A successful play clears this station's previous failures.
function clear(raw, key) {
    const rows = read(raw);
    if (digest(key)) delete rows[key];
    return write(rows);
}

// Two failures at least a day apart within the last thirty days.
function recurring(raw, key, nowMs) {
    if (!digest(key) || !Number.isSafeInteger(nowMs) || nowMs <= 0) return false;
    if (typeof raw !== "string" || !raw.includes(key)) return false;
    return observations(read(raw)[key], nowMs).length >= 2;
}
