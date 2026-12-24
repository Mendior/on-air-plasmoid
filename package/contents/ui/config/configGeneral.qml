import ".." as ARP
import "../DoorLogic.js" as DoorLogic
import "../FaviconLogic.js" as FaviconLogic
import "../LogoQueue.js" as LogoQueue
import "../HealLogic.js" as HealLogic
import "../HostGuard.js" as HostGuard
import "../OpenRequests.js" as OpenRequests
import "../ColorLogic.js" as ColorLogic
import "../PodcastLogic.js" as PodcastLogic
import "../ReorderLogic.js" as ReorderLogic
import "../StreamLogic.js" as StreamLogic
import "../ViewLogic.js" as ViewLogic
import Qt.labs.platform as Labs
/*
* SPDX-FileCopyrightText: 2022-2023 Yuri Saurov <dr@i-glu4it.ru>
* SPDX-FileCopyrightText: 2023 ivan tkachenko <me@ratijas.tk>
* SPDX-FileCopyrightText: 2026 Egon Greenberg
*
* SPDX-License-Identifier: LGPL-2.0-or-later
*/
import QtQuick
import QtQuick.Controls as QQC2
import QtQuick.Layouts
import org.kde.kcmutils as KCM
import org.kde.kirigami as Kirigami
import org.kde.plasma.core as PlasmaCore
import org.kde.plasma.plasmoid

KCM.ScrollViewKCM {
    id: root

    // The list as this page would save it. It is deliberately not a cfg_
    // property: plasmoidviewer's settings dialog marks a page changed on
    // every cfg_ change signal, whatever the value (the Plasma 6.7 desktop
    // dialog compares the values first), so taking over a list the popup had
    // just given logos lit Apply and asked "Apply Settings?" on the way out
    // with nothing changed here. An edit says so with configurationChanged(),
    // and saveConfig() does the writing, which both kinds of dialog call.
    property string _servers: ""
    signal configurationChanged()

    // Every edit on this page ends here.
    function _edited() {
        const s = JSON.stringify(getServersArray());
        if (s === _servers)
            return;
        _servers = s;
        configurationChanged();
    }

    // A page with no edits writes nothing: what it shows is what the popup
    // last wrote, and writing that back is at best nothing and at worst the
    // older copy.
    function saveConfig() {
        if (_servers === _lastSynced || _servers === plasmoid.configuration.servers)
            return;
        plasmoid.configuration.servers = _servers;
        _lastSynced = _servers;
        plasmoid.configuration.writeConfig();
    }

    property int dialogMode: -1
    // The Edit dialog's fields as it filled them, for DoorLogic.editedRow.
    property var _editOpened: ({})

    // "all" is the directory's own DNS round-robin over LIVE servers — every
    // fetch starts there deterministically; the named mirrors are only the
    // retry rotation's rungs (live set as of 2026-07 — most of the old
    // hardcoded ones are dead DNS by now, and a settings page should not
    // gamble on history).
    property var _apiServers: ["all", "de1", "de2"]
    property string _apiServer: "all"
    property var _logoQueue: []
    property int _logoTotal: 0
    property int _logoDone: 0
    property int _logoRunning: 0
    property int _logoFound: 0
    property int _logoUpgradeTotal: 0
    property int _logoUpgradeFound: 0
    property bool _logoFetching: false
    // The running lookup is the one an OK started for a station without a logo.
    property bool _logoAfterOk: false
    // Room under the last row for the timed line, so it covers no row. It only
    // grows: taking room away at the end of the list would move the rows.
    property real _lineRoom: Kirigami.Units.gridUnit * 3
    property var _activeLogoXhr: null
    // The export under way: the commands still to send, one at a time so that
    // a failed one stops the rest, and what the file must read back as.
    property var _export: null
    property int _exportRuns: 0
    // Tests stand in for the shell here.
    property var exportSend: function(cmd) { executable.exec(cmd) }

    function fileUtils(fileUrl, text, mode) {
        // toString() percent-encodes the path ("minu jaamad.arp" becomes
        // minu%20jaamad.arp) and the shell then reads a file that does not
        // exist — decode first. Malformed sequences stay literal.
        var raw = fileUrl.toString();
        try { raw = decodeURIComponent(raw); } catch (e) {}
        var file = raw.replace("file:///", "/");
        if (mode === 1) {
            // printf %s, NOT echo: a dash/busybox /bin/sh echo interprets the
            // backslash escapes JSON.stringify emits (\\, \n, \t) and corrupts
            // the exported file (same pattern as _mprisWriteState in main.qml).
            // Write to .tmp then mv: a full disk or a kill mid-write must not
            // leave a half-written file where the user's backup was.
            const left = DoorLogic.exportCommands(text, file, PodcastLogic.shQuote, ++_exportRuns);
            _export = { "run": _exportRuns, "left": left, "text": text, "tmp": file + ".tmp" };
            exportSend(left.shift());
        } else {
            // 2 MiB cap: a mispicked huge file just fails JSON.parse below
            // instead of being slurped whole into the shell and the heap.
            executable.exec("head -c 2097152 " + PodcastLogic.shQuote(file));
        }
    }

    function _webUrlOrEmpty(v) {
        const s = v && v !== "null" ? String(v).trim() : "";
        return /^https?:\/\//i.test(s) ? s : "";
    }

    // The same gate plus the HOST judgement, for strings that arrive from
    // somewhere the user did not type: a catalogue row, an imported file.
    // Those reach an Image.source, which fetches with no click at all, and
    // get saved with the station — a scheme test alone let a crafted entry
    // aim that silent GET at the user's own network. What the user types
    // into the logo field themselves keeps the plain gate: their machine,
    // their choice, and a self-hosted logo is a fair thing to want.
    function _extUrlOrEmpty(v) {
        const s = _webUrlOrEmpty(v);
        return (s !== "" && _privateHostUrl(s)) ? "" : s;
    }

    // Catalogue data must not point the fetcher (or a saved logo URL) at
    // localhost or the LAN. The address judgement lives in HostGuard.js,
    // shared with the search's liveness probe — one gate, every spelling.
    function _privateHostUrl(url) {
        var host = HostGuard.hostOf(String(url));
        return host !== "" && HostGuard.isPrivateHost(host);
    }

    function showMessage(positive, text) {
        importexportmessage.positive = positive;
        importexportmessage.text = text;
        importexportmessage.visible = true;
        closetimer.restart();
    }

    // The stations of a stored list. One written by hand can hold something
    // else besides, and Qt (6.12.1) takes the process down, the panel with it,
    // when a list it inserts has anything but objects in it.
    function _stations(json) {
        return JSON.parse(json).filter(row => row !== null && typeof row === "object");
    }

    // Put the list the popup wrote on the page. It writes one for every logo it
    // finds: a station that stays keeps its row, so nothing moves under the
    // pointer.
    function _show(rows) {
        const was = _selection();
        ViewLogic.keepPlace(mainList, (top, current) =>
            ReorderLogic.reconcileModel(stationsModel, rows.map(DoorLogic.normalize), top, current));
        _rebuilt(was);
    }

    // The selected station is found again after the popup wrote the list, moved
    // by a heal or not, and no other row takes its place.
    function _selection() {
        const row = mainList.currentIndex >= 0 ? stationsModel.get(mainList.currentIndex) : null;
        return row ? { "at": mainList.currentIndex, "name": row.name, "hostname": row.hostname } : null;
    }

    function _rebuilt(was) {
        mainList.forceLayout();
        mainList.currentIndex = was ? DoorLogic.editRowIndex(getServersArray(), was.at, was) : -1;
        if (serverDialog.visible) serverDialog.updateOkEnabled();
    }

    // The whole list: what is still filling in goes in first.
    function getServersArray() {
        stationFill.finish();
        return ReorderLogic.savedRows(stationsModel);
    }

    ARP.RowFill { id: stationFill }

    function addServer() {
        dialogMode = -1;
        serverName.text = "";
        serverHostname.text = "";
        serverFavicon.text = "";
        serverActive.checked = true;
        serverDialog.visible = true;
    }

    function editServer() {
        dialogMode = mainList.currentIndex;
        const item = stationsModel.get(dialogMode);
        serverName.text = item.name;
        serverHostname.text = item.hostname;
        serverFavicon.text = item.favicon ? item.favicon : "";
        serverActive.checked = item.active;
        _editOpened = { "name": serverName.text, "hostname": serverHostname.text,
                        "favicon": serverFavicon.text, "active": serverActive.checked };
        serverDialog.visible = true;
    }

    property int _apiServerIdx: 0

    // Every batch starts on "all" — say so to the WALK too, or a stale
    // index from the last batch desyncs it and the first retry can land
    // back on the very door that just timed out.
    function _apiServerReset() {
        _apiServerIdx = 0;
        _apiServer = _apiServers[0];
    }

    function _pickApiServer(failed) {
        // Walk the rungs, never draw with replacement: a draw could hand
        // the retry the very mirror it just timed out on and eat both
        // retries on one dead door (configSearch walks for the same
        // reason). Index 0 is "all", matching the deterministic start.
        // Lookups run side by side: one that failed on a mirror already
        // left takes the current one, or three would walk back to it.
        if (failed !== _apiServer) return;
        _apiServerIdx = (_apiServerIdx + 1) % _apiServers.length;
        _apiServer = _apiServers[_apiServerIdx];
    }

    // QML XHR ignores xhr.timeout/ontimeout entirely (Qt quirk) — the logo
    // fetcher could hang forever on one dead server. A Timer calling abort()
    // is the working replacement: abort lands in onreadystatechange with
    // status 0, i.e. the same path as any failed request.
    Component {
        id: xhrTimeoutGuard
        Timer { repeat: false }
    }

    // The network half of the logo hunt, shared with the popup's backfill.
    ARP.HeaderAsk { id: headerAsk }
    ARP.LogoHunt {
        id: logoHunt
        app: root
        headers: headerAsk
    }

    // Every request out, so that closing the page can give them up.
    property var _openRequests: []
    Component.onDestruction: OpenRequests.close(_openRequests)
    // The directory queries' requests. Tests stand in here.
    property var makeRequest: function() { return new XMLHttpRequest }

    function _armXhrTimeout(xhr, ms) {
        const t = xhrTimeoutGuard.createObject(root, { "interval": ms });
        t.triggered.connect(() => {
            try { xhr.abort() } catch(e) {}
            try { t.destroy() } catch(e) {}
        });
        t.start();
        OpenRequests.add(_openRequests, xhr, t);
        return t;
    }

    function _clearXhrTimeout(t) {
        if (!t) return;
        OpenRequests.drop(_openRequests, t);
        try { t.stop(); t.destroy() } catch(e) {}
    }

    // All five counters, because the summary at the end subtracts the upgrade
    // pair from the other two. Three roads start a fetch and two of them used
    // to leave the upgrade pair holding the previous run's numbers, which
    // skews "how many were missed" — and when the skew happens to land on
    // zero, the run reports itself as clean while stations that genuinely
    // failed go unmentioned.
    function _resetLogoCounters() {
        _logoTotal = _logoQueue.length;
        _logoDone = 0;
        _logoRunning = 0;
        _logoFound = 0;
        _logoUpgradeTotal = 0;
        _logoUpgradeFound = 0;
        _logoAfterOk = false;
    }

    function _logoJob(row, upgrade) {
        return { name: row.name, hostname: row.hostname, uuid: row.uuid || "",
                 oldFavicon: row.favicon || "", upgrade: upgrade === true };
    }

    function fetchMissingLogos() {
        if (_logoFetching)
            return;
        stationFill.finish();
        _logoQueue = [];
        for (var i = 0; i < stationsModel.count; i++) {
            const it = stationsModel.get(i);
            const fav = it.favicon ? String(it.favicon).trim() : "";
            if (fav === "" || fav === "null") {
                _logoQueue.push(_logoJob(it, false));
            } else if (FaviconLogic.tinyLogoUrl(fav)) {
                // Upgrade job: hunt for a bigger variant, but never replace
                // the working tiny logo with another tiny one or with itself
                // (_probeCandidates filters those), and keep it whole
                // when nothing better answers (_saveLogo only writes wins).
                // The uuid rides along so upgrades take the identity road.
                _logoQueue.push(_logoJob(it, true));
            }
        }
        _resetLogoCounters();
        // Counted after the reset, never before — the reset would wipe it.
        for (var q = 0; q < _logoQueue.length; q++)
            if (_logoQueue[q].upgrade === true) _logoUpgradeTotal++;
        if (_logoTotal === 0) {
            showMessage(true, i18n("All stations already have a logo."));
            return;
        }
        _logoFetching = true;
        _apiServerReset();
        _fetchNextLogo();
    }

    // Three stations at a time, as the popup: a dead homepage holds only its
    // own place. The last one out says how the run went.
    function _fetchNextLogo() {
        while (_logoRunning < LogoQueue.ROWS_AT_ONCE && _logoQueue.length > 0) {
            const job = _logoQueue.shift();
            const cleanName = (job.name || "").replace(/\s+/g, " ").trim();
            if (cleanName === "") {
                _logoDone++;
                continue;
            }
            _logoRunning++;
            if (job.uuid && /^[0-9a-fA-F-]{36}$/.test(job.uuid))
                _queryByUuid(job, cleanName, 0);
            else
                _queryRadioBrowser(job, cleanName, 0);
        }
        if (_logoRunning > 0) return;
        _logoFetching = false;
        _edited();
        // An upgrade job that found nothing better KEPT its working
        // logo — counting it "could not be found" would report a
        // healthy station as a failure.
        const missed = (_logoTotal - _logoUpgradeTotal)
                       - (_logoFound - _logoUpgradeFound);
        if (_logoAfterOk) {
            // Nobody asked for this lookup. It speaks when it found
            // something; "0 / 1" says nothing the row does not show.
            if (_logoFound > 0)
                showMessage(true, i18n("Found a logo for the station. Click Apply to save."));
        } else if (missed === 0) {
            showMessage(true, i18n("Logo fetch complete: %1 / %2 stations updated. Click Apply to save.", _logoFound, _logoTotal));
        } else {
            showMessage(true, i18n("Logo fetch complete: %1 / %2 stations updated (%3 could not be found automatically). Click Apply to save.",
                                   _logoFound, _logoTotal, missed));
        }
    }

    // The identity road: byuuid answers with THE station's row — its logo
    // and homepage are the right ones even when five broadcasters share the
    // name. Falls through to the name search only when the row has neither.
    function _queryByUuid(job, cleanName, retryCount) {
        const server = _apiServer;
        const url = "https://" + server + ".api.radio-browser.info/json/stations/byuuid/"
                  + encodeURIComponent(job.uuid);
        const xhr = makeRequest();
        var guard = null;
        xhr.open("GET", url);
        xhr.setRequestHeader("User-Agent", "OnAir/2026.47");
        _activeLogoXhr = xhr;
        xhr.onreadystatechange = () => {
            if (xhr.readyState !== xhr.DONE)
                return;
            _clearXhrTimeout(guard);
            if (_activeLogoXhr === xhr)
                _activeLogoXhr = null;
            var fav = "";
            var home = "";
            var ok = false;
            if (xhr.status === 200) {
                try {
                    var row = DoorLogic.logoRecord(JSON.parse(xhr.responseText), job.uuid);
                    ok = true;
                    if (row) {
                        fav = _extUrlOrEmpty(row.favicon);
                        home = _extUrlOrEmpty(row.homepage);
                    }
                } catch (e) { ok = false; }
            }
            if (!ok && retryCount < _apiServers.length - 1) {
                _pickApiServer(server);
                _queryByUuid(job, cleanName, retryCount + 1);
                return;
            }
            if (fav === "" && home === "") {
                _queryRadioBrowser(job, cleanName, 0);
                return;
            }
            if (home !== "") {
                _scrapeHomepageAndProbe(job, fav, home);
            } else {
                _probeCandidates(job, _ladder(job, fav, [], ""));
            }
        };
        guard = _armXhrTimeout(xhr, 8000);
        xhr.send();
    }

    function _queryRadioBrowser(job, cleanName, retryCount) {
        // search?name=... endpoint is robust against '/' and special chars (unlike byname/<path>)
        const server = _apiServer;
        const url = "https://" + server + ".api.radio-browser.info/json/stations/search"
                  + "?name=" + encodeURIComponent(cleanName)
                  + "&limit=30&order=votes&reverse=true";
        const xhr = makeRequest();
        var guard = null;
        xhr.open("GET", url);
        xhr.setRequestHeader("User-Agent", "OnAir/2026.47");
        _activeLogoXhr = xhr;
        xhr.onreadystatechange = () => {
            if (xhr.readyState !== xhr.DONE)
                return;
            _clearXhrTimeout(guard);
            if (_activeLogoXhr === xhr)
                _activeLogoXhr = null;
            var parseOk = false;
            var pickedFavicon = "";
            var pickedHomepage = "";
            if (xhr.status === 200) {
                var txt = xhr.responseText || "";
                if (txt.trim() !== "") {
                    try {
                        var results = JSON.parse(txt) || [];
                        parseOk = true;
                        // Whose logo, and whose homepage to look for one
                        // on, is FaviconLogic.donorRows' call (tests/qml).
                        // This loop used to settle for the first row with
                        // any icon at all, exact name or not, and the first
                        // homepage likewise. On the answer "Kiss FM" gave on
                        // 2026-09-21 that is a Ukrainian logo for a Spanish
                        // station.
                        var donors = FaviconLogic.donorRows(results, HealLogic.normName(cleanName),
                                                            HealLogic.normName, job.hostname, 30);
                        for (var d = 0; d < donors.length; d++) {
                            // Catalogue data is untrusted: only plain web
                            // URLs on public hosts may become a favicon
                            // source or a homepage to scrape, never a
                            // file:// or data: entry somebody typed in.
                            if (pickedFavicon === "")
                                pickedFavicon = _extUrlOrEmpty(donors[d].favicon);
                            if (pickedHomepage === "")
                                pickedHomepage = _extUrlOrEmpty(donors[d].homepage);
                        }
                    } catch (e) {
                        parseOk = false;
                    }
                }
            }
            if (!parseOk && retryCount < _apiServers.length - 1) {
                // server returned empty/error -> rotate to a different mirror
                _pickApiServer(server);
                _queryRadioBrowser(job, cleanName, retryCount + 1);
                return;
            }
            // The favicon and homepage found above go into _ladder, the
            // homepage read first when there is one.
            if (pickedHomepage !== "") {
                _scrapeHomepageAndProbe(job, pickedFavicon, pickedHomepage);
            } else {
                _probeCandidates(job, _ladder(job, pickedFavicon, [], ""));
            }
        };
        guard = _armXhrTimeout(xhr, 8000);
        xhr.send();
    }

    function _saveLogo(job, faviconUrl) {
        if (faviconUrl === "" || !job.hostname)
            return false;
        // LogoHunt asks no private host, so nothing from one can arrive
        // here; refused again all the same.
        if (_privateHostUrl(faviconUrl))
            return false;
        const key = DoorLogic.logoKey(job);
        for (let i = 0; i < stationsModel.count; i++) {
            const cur = stationsModel.get(i);
            if (DoorLogic.logoKey(cur) !== key || (cur.favicon || "") !== job.oldFavicon) continue;
            stationsModel.setProperty(i, "favicon", faviconUrl);
            _logoFound++;
            if (job.upgrade === true) _logoUpgradeFound++;
            // Said now, not when the run ends. Until the page calls a find
            // its own edit, a list the popup writes is taken over whole,
            // and the logos found so far went with it while the run's last
            // line still counted them.
            _edited();
            return true;
        }
        return false;
    }

    // The homepage's own icons and og:image join the ladder, read by the
    // same LogoHunt the popup's backfill uses.
    function _scrapeHomepageAndProbe(job, apiFavicon, homepage) {
        logoHunt.readPage(homepage, function(images, from, silent) {
            var ladder = _ladder(job, apiFavicon, images, from || homepage);
            // A homepage that answered nothing is asked for no icons either.
            _probeCandidates(job, silent ? FaviconLogic.offSilentHost(ladder, homepage) : ladder);
        });
    }

    // Everything the ladder may ask for one station, in the order the lists
    // come: the directory's own logo, what the homepage names, the
    // well-known paths on the homepage and on the stream's host, and
    // Google's icon service. FaviconLogic.probeOrder decides who is asked
    // first, and LogoHunt never asks one on a private host.
    function _ladder(job, apiFavicon, images, homepage) {
        var home = FaviconLogic.webUrlOrEmpty(homepage);
        var out = apiFavicon !== "" ? [{ "url": apiFavicon, "kind": "page" }] : [];
        var onHost = _hostnameStdCandidates(job.hostname);
        var google = _googleFaviconCandidates(job.hostname, home);
        out = out.concat(FaviconLogic.homepageCandidates(images, home, job.name));
        for (var i = 0; i < onHost.length; i++)
            out.push({ "url": onHost[i], "kind": "host" });
        for (var g = 0; g < google.length; g++)
            out.push({ "url": google[g], "kind": "guess" });
        return out;
    }

    // The best picture the ladder finds is saved, not the first: Raadio
    // Kadi's page names a 16x16 favicon.ico ahead of its 1200x1200 logo, and
    // the first real picture used to win. An upgrade job only looks for
    // something better than the tiny logo it has, and keeps that one when
    // the best it finds is tiny too, which no address tells of a 16 px
    // logo.png.
    function _probeCandidates(job, candidates) {
        if (job.upgrade === true)
            candidates = candidates.filter(c => !FaviconLogic.tinyLogoUrl(c.url) && c.url !== job.oldFavicon);
        const had = FaviconLogic.webUrlOrEmpty(job.oldFavicon);
        // The logo the row has is weighed with the finds and stays unless one
        // beats it; a dead one never loads, so the best picture that does wins.
        if (had !== "" && job.upgrade !== true)
            candidates = [{ "url": had, "kind": "current" }].concat(candidates);
        logoHunt.probe(candidates, function(best) {
            if (FaviconLogic.keepsFind(best, had, job.upgrade === true))
                _saveLogo(job, best.url);
            _logoRunning--;
            _logoDone++;
            _fetchNextLogo();
        });
    }

    function _hostnameStdCandidates(hostname) {
        const origin = FaviconLogic.originOf(hostname);
        if (origin === "")
            return [];
        // A landlord's own icon is nobody's logo: on a tenant's row zeno.fm's
        // favicon is as wrong as a namesake's (the icon service answers for
        // zeno.fm with a 746-byte image, measured 2026-09-21).
        if (HealLogic.sharedBase(_baseDomain(_hostDomainOnly(hostname))))
            return [];
        return [
            origin + "/apple-touch-icon.png",
            origin + "/favicon-192x192.png",
            origin + "/favicon-32x32.png",
            origin + "/favicon.ico"
        ];
    }

    function _hostDomainOnly(url) {
        // The player's parser, so userinfo and IPv6 brackets read the same
        // here as everywhere else.
        return StreamLogic.hostOf(url);
    }

    function _baseDomain(domain) {
        // The shared heuristic knows co.uk-style pairs and IP literals.
        // This page's own copy did not: it asked Google for the favicon
        // of "co.uk", and made "1.5" out of an IP-hosted stream.
        return StreamLogic.baseDomain(domain);
    }

    function _googleFaviconCandidates() {
        const seen = {};
        const out = [];
        const addDomain = (dom) => {
            if (!dom || seen[dom] || HealLogic.sharedBase(_baseDomain(dom)))
                return;
            seen[dom] = true;
            out.push("https://www.google.com/s2/favicons?domain=" + encodeURIComponent(dom) + "&sz=128");
        };
        for (let i = 0; i < arguments.length; i++) {
            const dom = _hostDomainOnly(arguments[i]);
            addDomain(dom);
            // Google often returns 404 for sub-domains; try base domain as well
            // (e.g. s5.radio.co -> radio.co)
            addDomain(_baseDomain(dom));
        }
        return out;
    }

    function refetchAllLogos() {
        if (_logoFetching)
            return;
        stationFill.finish();
        _logoQueue = [];
        for (var i = 0; i < stationsModel.count; i++) {
            const it = stationsModel.get(i);
            // Do NOT clear the current favicon up front: _saveLogo only writes
            // on a validated success, so a failed lookup keeps the previous
            // (possibly hand-entered) URL instead of wiping it from the config.
            _logoQueue.push(_logoJob(it, false));
        }
        _resetLogoCounters();
        if (_logoTotal === 0) {
            showMessage(true, i18n("No stations to refresh."));
            return;
        }
        _logoFetching = true;
        _apiServerReset();
        _fetchNextLogo();
    }

    // Snapshot of the last state synced with plasmoid.configuration.servers —
    // used to detect whether this page has unsaved local edits.
    property string _lastSynced: ""

    Component.onCompleted: {
        stationsModel.clear();
        // Same guard as configSearch: a stored list that does not parse
        // leaves the page empty and alive, not dead on its first line.
        _servers = plasmoid.configuration.servers;
        var servers = [];
        try { servers = JSON.parse(_servers) || []; }
        catch (e) { console.warn("[ARP] settings: stored station list is not valid JSON —", e); }
        if (!Array.isArray(servers)) servers = [];
        stationFill.fill(servers, function(server) {
            stationsModel.append(DoorLogic.normalize(server));
        });
        _lastSynced = _servers;
    }

    // The page's list is a SNAPSHOT: without this, adding a station from the
    // popup (⭐) while the settings window is open would be silently
    // overwritten by the next Apply.
    Connections {
        target: plasmoid.configuration
        function onServersChanged() {
            const external = plasmoid.configuration.servers;
            if (external === root._servers) {
                root._lastSynced = external;
                return;
            }
            // Rows still to come in would land after the popup's list.
            stationFill.finish();
            if (root._servers === root._lastSynced) {
                // No unsaved edits on this page — take the external state
                // over, quietly: nothing here changed, so nothing is announced.
                try {
                    _show(_stations(external));
                    root._servers = external;
                    root._lastSynced = external;
                } catch (e) {}
            } else {
                // Unsaved local edits — three-way merge against the
                // _lastSynced base so Apply loses neither side: rows this
                // page never touched follow the external outcome (a deletion
                // stays deleted, a healed hostname moves instead of
                // duplicating), rows edited here win their conflicts, and
                // externally added stations still come along.
                try {
                    const ext = _stations(external);
                    let base = [];
                    try { base = _stations(root._lastSynced); } catch (e2) {}
                    // Key-order-stable serialization. The JSON round-trip
                    // flattens ListModel rows to plain objects (for..in over
                    // a model row drags wrapper internals along with the
                    // roles) and the wrapper's objectName is not an edit.
                    const norm = (o) => {
                        var plain = DoorLogic.normalize(JSON.parse(JSON.stringify(o)));
                        delete plain.objectName;
                        var keys = [];
                        for (var k in plain)
                            if (plain[k] !== undefined) keys.push(k);
                        keys.sort();
                        var flat = {};
                        for (var k of keys) flat[k] = plain[k];
                        return JSON.stringify(flat);
                    };
                    const merged = ReorderLogic.mergeExternal(base, ReorderLogic.savedRows(stationsModel), ext, norm);
                    const changed = merged.changed;
                    if (changed) _show(merged.rows);
                    // The page already has edits of its own and has said so.
                    if (changed) root._servers = JSON.stringify(getServersArray());
                    // The base advances to the state just merged — otherwise
                    // an adopted row reads as a local edit next time and a
                    // later external deletion would resurrect it.
                    root._lastSynced = external;
                } catch (e) {}
            }
        }
    }

    Component {
        id: delegateComponent

        Item {
            id: listItem

            required property int index
            required property var model
            required property bool active
            required property string name
            // The buttons show icons only; their texts are what a screen
            // reader says, so each names its station.
            readonly property string spokenName: DoorLogic.inActionText(listItem.name)

            // Plasma's style picks an Alt key for every button out of its
            // text, so with the name in it Alt+J removed "Jazz FM". Icon
            // buttons show no key to press, so these take none.
            function _takeNoKeys(item: Item): void {
                // The style's buttons are no QtQuick.Controls types to "as",
                // and in a row only a button has an action.
                if (item.hasOwnProperty("action"))
                    item.Kirigami.MnemonicData.enabled = false;
                for (let i = 0; i < item.children.length; i++) _takeNoKeys(item.children[i]);
            }
            Component.onCompleted: _takeNoKeys(swipeListItem)

            width: mainList.width
            height: swipeListItem.height

            Kirigami.SwipeListItem {
                id: swipeListItem

                down: false
                highlighted: listItem.ListView.isCurrentItem
                alternatingBackground: true
                Kirigami.Theme.inherit: true
                Kirigami.Theme.colorSet: Kirigami.Theme.View
                hoverEnabled: true
                separatorVisible: true
                actions: [
                    Kirigami.Action {
                        icon.name: "edit-entry"
                        text: i18n("Edit %1", listItem.spokenName)
                        onTriggered: {
                            listItem.ListView.view.currentIndex = listItem.index;
                            editServer();
                        }
                    },
                    // Not a toggle: checked while the station showed, "Hide" was
                    // read as pressed, as if the station were already hidden.
                    Kirigami.Action {
                        icon.name: listItem.active ? "view-visible" : "view-hidden"
                        text: listItem.active ? i18n("Hide %1", listItem.spokenName)
                                              : i18n("Show %1", listItem.spokenName)
                        onTriggered: {
                            listItem.model.active = !listItem.active;
                            _edited();
                        }
                    },
                    Kirigami.Action {
                        icon.name: "delete"
                        text: i18n("Remove %1", listItem.spokenName)
                        onTriggered: {
                            stationsModel.remove(listItem.index);
                            _edited();
                        }
                    }
                ]

                contentItem: RowLayout {
                    spacing: Kirigami.Units.smallSpacing

                    QQC2.Label {
                        Layout.preferredWidth: listCounterMetrics.advanceWidth
                        horizontalAlignment: Text.AlignHCenter
                        LayoutMirroring.enabled: false
                        text: listItem.index + 1
                        color: swipeListItem.highlighted ? swipeListItem.activeTextColor : swipeListItem.textColor
                        Component.onCompleted: {
                            listCounterMetrics.font = font;
                        }
                    }

                    Kirigami.ListItemDragHandle {
                        listItem: swipeListItem
                        listView: listItem.ListView.view
                        onMoveRequested: {
                            stationsModel.move(oldIndex, newIndex, 1);
                            _edited();
                        }
                    }

                    Item {
                        id: faviconHolder

                        readonly property string faviconUrl: listItem.model.favicon ? listItem.model.favicon : ""

                        Layout.preferredWidth: Kirigami.Units.iconSizes.smallMedium
                        Layout.preferredHeight: Kirigami.Units.iconSizes.smallMedium
                        Layout.alignment: Qt.AlignVCenter

                        Kirigami.Icon {
                            id: faviconFallback

                            anchors.fill: parent
                            source: "view-media-track"
                            visible: faviconImage.status !== Image.Ready
                        }

                        Image {
                            id: faviconImage

                            anchors.fill: parent
                            // Decode at display size: a station's 512-pixel
                            // logo otherwise keeps a full-size texture per
                            // visible row (same cap as MediaListItem).
                            sourceSize.width: 64
                            sourceSize.height: 64
                            source: faviconHolder.faviconUrl
                            fillMode: Image.PreserveAspectFit
                            asynchronous: true
                            smooth: true
                            cache: true
                            visible: status === Image.Ready
                        }
                    }

                    Item {
                        id: trackRect

                        clip: true
                        Layout.fillWidth: true
                        Layout.fillHeight: true

                        QQC2.Label {
                            id: trackName

                            anchors.verticalCenter: parent.verticalCenter
                            text: listItem.name
                            textFormat: Text.PlainText
                            color: swipeListItem.highlighted ? swipeListItem.activeTextColor : swipeListItem.textColor

                            XAnimator {
                                target: trackName
                                from: 0
                                to: -trackName.paintedWidth
                                duration: Math.round(Math.abs(to - from) / Kirigami.Units.gridUnit * 300 * plasmoid.configuration.speedfactor)
                                running: swipeListItem.containsMouse && trackName.width > trackRect.width
                                loops: 1
                                onFinished: {
                                    from = trackRect.width;
                                    if (swipeListItem.containsMouse)
                                        start();

                                }
                                onStopped: {
                                    from = 0;
                                    trackName.x = 0;
                                }
                            }

                        }

                    }

                }

            }

        }

    }

    ARP.StationsModel {
        id: stationsModel
    }

    TextMetrics {
        id: listCounterMetrics

        text: ''.padStart(Math.max(0, mainList.count - 1).toString().length, '9')
    }

    Kirigami.Dialog {
        id: serverDialog

        title: dialogMode === -1 ? i18n("Add Station") : i18n("Edit station")
        padding: Kirigami.Units.largeSpacing
        standardButtons: QQC2.Dialog.Ok | QQC2.Dialog.Cancel
        readonly property string stationAddress: DoorLogic.stationAddress(serverHostname.text)
        onStationAddressChanged: updateOkEnabled()
        // "" while OK is offered, else why not (DoorLogic.formProblem).
        property string problem: ""
        function updateOkEnabled() {
            stationFill.finish();
            const rows = [];
            for (let i = 0; i < stationsModel.count; i++) rows.push(stationsModel.get(i));
            const adding = dialogMode === -1;
            problem = DoorLogic.formProblem(serverName.text, serverHostname.text, rows,
                adding ? -1 : DoorLogic.editRowIndex(rows, dialogMode, _editOpened),
                adding ? "" : _editOpened.hostname);
            const ok = standardButton(QQC2.Dialog.Ok);
            if (ok) ok.enabled = problem === "";
        }
        // Enter in a field is OK, when OK is offered.
        function confirm() {
            updateOkEnabled();
            if (problem === "") accept();
        }
        onOpened: {
            updateOkEnabled();
            serverName.forceActiveFocus(Qt.MouseFocusReason);
        }
        onAccepted: {
            const nameClean = serverName.text.trim();
            const hostClean = stationAddress;
            // Normalize the logo field: a scheme-less "host.tld/path" gets
            // the courtesy https://, then everything passes the same
            // http(s)-or-empty gate every other favicon road uses — file://,
            // data: and "null" persist as "" (which the runtime backfill
            // and the auto-lookup below then fill).
            let faviconClean = serverFavicon.text.trim();
            if (faviconClean !== "" && !/^[a-z][a-z0-9+.-]*:/i.test(faviconClean)
                && /^[^\/\s]+\.[^\s]+/.test(faviconClean))
                faviconClean = "https://" + faviconClean;
            faviconClean = _webUrlOrEmpty(faviconClean);
            updateOkEnabled();
            if (problem !== "") return;
            const clean = { "name": nameClean !== "" ? nameClean : hostClean, "hostname": hostClean,
                            "favicon": faviconClean, "active": serverActive.checked };
            let itemObject = clean;
            let rowAt = -1;
            if (dialogMode !== -1) {
                // The popup writes the list while the dialog is open, and this
                // page follows it: the row is found again by the address it
                // was opened on, and only what was changed here is written
                // (DoorLogic.editedRow). An OK used to write the dialog's
                // snapshot back, so a rename put a healed station back on its
                // dead address and lost the logo the popup had just found.
                // A row pointed at another station lets go of its uuid there:
                // the heal trusts a uuid for good.
                const rows = getServersArray();
                rowAt = DoorLogic.editRowIndex(rows, dialogMode, _editOpened);
                if (rowAt !== -1) {
                    const shown = { "name": serverName.text, "hostname": serverHostname.text,
                                    "favicon": serverFavicon.text, "active": serverActive.checked };
                    itemObject = DoorLogic.editedRow(rows[rowAt], _editOpened, shown, clean);
                    stationsModel.set(rowAt, DoorLogic.normalize(itemObject));
                }
            }
            // An Add, or an edit whose row was removed in the popup meanwhile:
            // what was typed here is the listener's last word.
            const added = rowAt === -1;
            if (added) {
                stationsModel.append(DoorLogic.normalize(itemObject));
                rowAt = stationsModel.count - 1;
            }
            _edited();
            // A new station goes to the end of the list, often out of sight:
            // it is brought into view and stays selected.
            mainList.forceLayout();
            mainList.currentIndex = rowAt;
            if (added) mainList.positionViewAtEnd();
            else mainList.positionViewAtIndex(rowAt, ListView.Contain);
            // A station saved without a logo gets one looked up right away —
            // the same ladder as "Fetch missing logos", one row only. The
            // user is present (they just pressed OK), so the deep road
            // including the homepage scrape is appropriate here.
            if (itemObject.favicon === "" && !_logoFetching) {
                _logoQueue = [_logoJob(stationsModel.get(rowAt), false)];
                _resetLogoCounters();
                _logoAfterOk = true;
                _logoFetching = true;
                _apiServerReset();
                _fetchNextLogo();
            }
        }

        ColumnLayout {
            Kirigami.FormLayout {
                QQC2.TextField {
                    id: serverName

                    Kirigami.FormData.label: i18n("Name:")
                    onTextChanged: serverDialog.updateOkEnabled()
                    onAccepted: serverDialog.confirm()
                }

                QQC2.Label {
                    visible: serverDialog.problem === "name"
                    text: i18n("Enter a name for the station.")
                    font: Kirigami.Theme.smallFont
                    opacity: 0.7
                }

                QQC2.TextField {
                    id: serverHostname

                    Kirigami.FormData.label: i18n("URL:")
                    onTextChanged: serverDialog.updateOkEnabled()
                    onAccepted: serverDialog.confirm()
                }

                QQC2.Label {
                    // Still missing is a hint; typed wrong is said in red.
                    readonly property bool wrong: serverDialog.problem === "badaddress"
                                                  || serverDialog.problem === "listed"

                    visible: text !== ""
                    text: serverDialog.problem === "noaddress" ? i18n("Enter the stream's address.")
                          : serverDialog.problem === "badaddress" ? i18n("This is not a valid stream address.")
                          : serverDialog.problem === "listed" ? i18n("Station is already in the list.") : ""
                    font: Kirigami.Theme.smallFont
                    color: wrong ? ColorLogic.readable(Kirigami.Theme.negativeTextColor,
                                                       Kirigami.Theme.backgroundColor, "")
                                 : Kirigami.Theme.textColor
                    opacity: wrong ? 1 : 0.7
                    wrapMode: Text.WordWrap
                    Layout.maximumWidth: Kirigami.Units.gridUnit * 22
                }

                QQC2.TextField {
                    id: serverFavicon

                    Kirigami.FormData.label: i18n("Logo URL:")
                    placeholderText: i18n("e.g. https://example.com/logo.png")
                    Layout.preferredWidth: Kirigami.Units.gridUnit * 22
                    onAccepted: serverDialog.confirm()
                }

                QQC2.CheckBox {
                    id: serverActive

                    checked: true
                    text: i18n("Active")
                    Keys.onReturnPressed: serverDialog.confirm()
                    Keys.onEnterPressed: serverDialog.confirm()
                }

            }

        }

    }

    Labs.FileDialog {
        id: openFileDialog

        // Any file may be opened, not only *.arp: backups made before the
        // suffix was enforced (and files a listener renamed by hand) are
        // still perfectly good JSON, and the import path validates the
        // content anyway — a filter that hides them helps nobody.
        nameFilters: [i18n("On Air stations backup (*.arp)"), i18n("All files (*)")]
        fileMode: Labs.FileDialog.OpenFile
        folder: Labs.StandardPaths.writableLocation(Labs.StandardPaths.HomeLocation)
        onAccepted: {
            fileUtils(currentFile, _servers, 0);
        }
    }

    Labs.FileDialog {
        id: saveFileDialog

        nameFilters: [i18n("On Air stations backup (*.arp)")]
        // A backup saved as "minu jaamad" — no extension, because the name
        // field is free text — was then INVISIBLE to the import dialog,
        // whose filter shows *.arp only: the file existed and the listener
        // could not find it. The suffix is added when the typed name has
        // none, which is exactly the case that went missing.
        defaultSuffix: "arp"
        folder: Labs.StandardPaths.writableLocation(Labs.StandardPaths.HomeLocation)
        fileMode: Labs.FileDialog.SaveFile
        onVisibleChanged: {
            if (visible) {
                // writableLocation returns a URL (file:///home/…), not a
                // bare path — prefixing another file:/// used to produce
                // file:///file:///home/… and a dialog with a broken default.
                const home = Labs.StandardPaths.writableLocation(Labs.StandardPaths.HomeLocation).toString();
                currentFile = (home.indexOf("file://") === 0 ? home : "file://" + home)
                              + "/stations.arp";
            }
        }
        onAccepted: fileUtils(currentFile, _servers, 1)
    }

    ARP.CommandRunner {
        id: executable

        signal exited(string cmd, int exitCode, int exitStatus, string stdout, string stderr)

        function exec(cmd) {
            if (cmd)
                connectSource(cmd);

        }

        onNewData: (sourceName, data) => {
            var exitCode = data["exit code"];
            var exitStatus = data["exit status"];
            var stdout = data["stdout"];
            var stderr = data["stderr"];
            exited(sourceName, exitCode, exitStatus, stdout, stderr);
        }
    }

    Connections {
        //   }

        function onExited(cmd, exitCode, exitStatus, stdout, stderr) {
            var formattedText = stdout.trim();
            if (cmd.startsWith("head")) {
                // An .arp is just a file the user picked, so the rows are
                // built and judged first (DoorLogic.importedRows) and the
                // list is replaced only by a file that has a station in it.
                // The list used to be emptied before the file was looked
                // at: an object, another program's array or "[]" left the
                // page empty, three of those under the word "loaded", and
                // the next Apply saved it.
                let rows = null, leftOut = 0;
                try {
                    const parsed = JSON.parse(formattedText);
                    rows = DoorLogic.importedRows(parsed);
                    leftOut = DoorLogic.importLeftOut(parsed, rows);
                } catch (e) {
                    // Not JSON: rows stays null and the listener is told below.
                }
                if (rows === null) {
                    showMessage(false, i18n("Error loading configuration. Try choosing a different file."));
                } else {
                    stationFill.finish();
                    stationsModel.clear();
                    for (const row of rows) stationsModel.append(DoorLogic.normalize(row));
                    _rebuilt(null);
                    _edited();
                    // A backup with a few broken rows in it looks whole in a
                    // long list. The count is the only place it shows.
                    showMessage(true, leftOut === 0
                        ? i18n("Configuration has been loaded. Click 'Apply' to save changes.")
                        : i18np("Configuration has been loaded, but one row of the file was left out. Click 'Apply' to save changes.",
                                "Configuration has been loaded, but %1 rows of the file were left out. Click 'Apply' to save changes.",
                                leftOut));
                }
            } else if (root._export && cmd.startsWith(": EXPORT " + root._export.run + ".")) {
                if (exitCode === 0 && root._export.left.length > 0) {
                    root.exportSend(root._export.left.shift());
                    return;
                }
                // The last command prints the file back.
                if (exitCode === 0 && stdout === root._export.text) {
                    showMessage(true, i18n("Your configuration was saved successfully."));
                } else {
                    root.exportSend(": EXPORT_CLEAN; rm -f -- " + PodcastLogic.shQuote(root._export.tmp));
                    showMessage(false, i18n("Error, make sure the selected directory is writable!"));
                }
                root._export = null;
            } else {
                return;
            }
            importexportmessage.visible = true;
            closetimer.restart();
        }

        target: executable
    }

    view: ListView {
        id: mainList

        focus: true
        model: stationsModel
        currentIndex: -1
        reuseItems: true
        delegate: delegateComponent
        footer: Item { height: root._lineRoom }

        moveDisplaced: Transition {
            YAnimator {
                duration: Kirigami.Units.longDuration
                easing.type: Easing.InOutQuad
            }

        }

        // Over the list and not under it in the page's footer, where the list
        // shrank and grew with it and its rows moved under the pointer.
        Kirigami.InlineMessage {
            id: importexportmessage

            property bool positive

            parent: mainList
            anchors {
                left: parent.left
                right: parent.right
                bottom: parent.bottom
                margins: Kirigami.Units.largeSpacing
            }
            z: 2
            visible: false
            showCloseButton: true
            type: positive ? Kirigami.MessageType.Positive : Kirigami.MessageType.Error
            onHeightChanged: {
                if (visible) root._lineRoom = Math.max(root._lineRoom, height + 2 * Kirigami.Units.largeSpacing)
            }
            ARP.PressStop {}
        }

    }

    footer: ColumnLayout {
        Timer {
            id: closetimer

            running: false
            repeat: false
            interval: 10000
            onTriggered: {
                importexportmessage.visible = false;
            }
        }

        // A Flow: a narrow window or a wordy translation takes buttons onto
        // further lines, where a single row pushed them out of the window.
        Flow {
            id: toolRow

            // The five buttons side by side, and the spinner while it turns.
            readonly property real lineWidth: addButton.implicitWidth + fetchLogosButton.implicitWidth
                + refetchAllLogosButton.implicitWidth + importButton.implicitWidth + exportButton.implicitWidth
                + 4 * spacing + (root._logoFetching ? logoBusy.width + spacing : 0)

            Layout.fillWidth: true
            Layout.preferredWidth: lineWidth
            Layout.leftMargin: Kirigami.Units.smallSpacing
            Layout.rightMargin: Kirigami.Units.smallSpacing
            Layout.topMargin: Kirigami.Units.smallSpacing
            spacing: Kirigami.Units.smallSpacing

            QQC2.Button {
                id: addButton

                text: i18n("Add…")
                icon.name: "list-add"
                onClicked: addServer()
            }

            QQC2.Button {
                id: fetchLogosButton

                text: root._logoFetching
                      ? i18n("Fetching… %1 / %2", root._logoDone, root._logoTotal)
                      : i18n("Fetch missing logos")
                icon.name: "download"
                enabled: !root._logoFetching
                onClicked: root.fetchMissingLogos()
            }

            QQC2.Button {
                id: refetchAllLogosButton

                text: i18n("Re-fetch all")
                icon.name: "view-refresh"
                enabled: !root._logoFetching
                onClicked: root.refetchAllLogos()
                QQC2.ToolTip.visible: hovered
                QQC2.ToolTip.text: i18n("Fetch fresh logos for all stations; existing logos are kept if nothing better is found")
            }

            // A Flow lines things up by their tops. As tall as the buttons,
            // the spinner draws itself level with their middle.
            QQC2.BusyIndicator {
                id: logoBusy

                running: root._logoFetching
                visible: root._logoFetching
                width: Kirigami.Units.iconSizes.small
                height: addButton.height
            }

            // The spare width of the line, so Import and Export stay at the
            // right edge. With none to spare it has no width, and the Flow
            // leaves it out.
            Item {
                width: Math.max(0, Math.floor(toolRow.width - toolRow.lineWidth - toolRow.spacing))
                height: 1
            }

            QQC2.Button {
                id: importButton

                text: i18n("Import…")
                icon.name: "document-import"
                onClicked: openFileDialog.open()
            }

            QQC2.Button {
                id: exportButton

                text: i18n("Export…")
                icon.name: "document-export"
                enabled: root._export === null
                onClicked: saveFileDialog.open()
            }

        }

        // Feedback doors: a user with a bug in hand should not have to go
        // hunting for the repository to say so. A Flow as well: a link cannot
        // be squeezed, and a row of two too long for the window set the width
        // of the line above.
        Flow {
            Layout.fillWidth: true
            Layout.leftMargin: Kirigami.Units.smallSpacing
            Layout.rightMargin: Kirigami.Units.smallSpacing
            Layout.topMargin: Kirigami.Units.smallSpacing
            spacing: Kirigami.Units.largeSpacing

            Kirigami.UrlButton {
                text: i18n("Report an issue")
                url: "https://github.com/Mendior/on-air-plasmoid/issues/new/choose"
                font: Kirigami.Theme.smallFont
            }

            Kirigami.UrlButton {
                text: i18n("Suggest a feature")
                url: "https://github.com/Mendior/on-air-plasmoid/discussions"
                font: Kirigami.Theme.smallFont
            }

        }

    }

}
