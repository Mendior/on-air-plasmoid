

/*
 *  SPDX-FileCopyrightText: 2022-2023 Yuri Saurov <dr@i-glu4it.ru>
 *  SPDX-FileCopyrightText: 2023 ivan tkachenko <me@ratijas.tk>
 *  SPDX-FileCopyrightText: 2026 Egon Greenberg
 *
 *  SPDX-License-Identifier: LGPL-2.0-or-later
 */
import QtQuick
import QtQuick.Layouts
import QtQuick.Controls as QQC2
import org.kde.kirigami as Kirigami
import QtMultimedia
import org.kde.plasma.plasmoid
import org.kde.kcmutils as KCM
import ".." as ARP
import "../DoorLogic.js" as DoorLogic
import "../FaviconLogic.js" as FaviconLogic
import "../OpenRequests.js" as OpenRequests
import "../ReorderLogic.js" as ReorderLogic
import "../SearchLogic.js" as SearchLogic
import "../StandLogic.js" as StandLogic
import "../StreamLogic.js" as StreamLogic

KCM.ScrollViewKCM {
    id: root

    // Mirror rungs the retry walk climbs. Seeded with the mirrors that
    // answer today plus "all" — the directory's own round-robin — as the
    // last resort, so a day when /json/servers lists a single dead name
    // (it has listed exactly one server before) cannot strand all three
    // retries on it. discoverServers MERGES into this, never replaces.
    property var items: ["de2", "de1", "all"]
    property string server: "de1"
    // The list as this page would save it, and not a cfg_ property for the
    // reason configGeneral gives: a dialog that marks a page changed on every
    // cfg_ change signal (plasmoidviewer's does) read a list taken over from
    // the popup as an edit. An added station says so with
    // configurationChanged(); saveConfig() writes it.
    property string _servers: ""
    signal configurationChanged()
    function _edited() {
        const s = JSON.stringify(getServersArray())
        if (s === _servers)
            return
        _servers = s
        configurationChanged()
    }
    function saveConfig() {
        if (_servers === _lastSynced || _servers === plasmoid.configuration.servers)
            return
        plasmoid.configuration.servers = _servers
        _lastSynced = _servers
        plasmoid.configuration.writeConfig()
    }

    // One page of the list. The scroll trigger asks for the next one two
    // screens before the end, so a page has to be taller than any window.
    property int limit: 100
    // Rows already on screen, by uuid. A list ordered by votes moves while it
    // is paged: one vote between two requests carries a row over the page edge
    // and the next page would open with a station already listed.
    property var _seen: ({})
    property int offset: 0
    property string currentUrl
    property var _audioQuery: null
    property string _audioTail: ""
    property bool _triedNameInCountry: false
    property bool _audioMore: false
    property bool _oggFirst: false
    property int stat: 1
    // true = the DEFAULT list (or nothing yet) is on screen. Starting
    // false left "Clear Results" enabled in the window before the first
    // load, promising a clear with nothing to clear.
    property bool isNoSearch: true
    property int _retryCount: 0
    // Room under the last row for the timed line, so it covers no row. It only
    // grows: taking room away at the end of the list would move the rows.
    property real _lineRoom: Kirigami.Units.gridUnit * 3
    // Counts every request for a first page; a retry that waited a turn runs
    // only if this has not moved meanwhile.
    property int _asked: 0
    property int _maxRetries: 3
    property var _activeXhr: null
    property var _activeLoadMoreXhr: null
    property int _httpTimeout: 15000

    // The catalog is publicly writable, so a row's favicon and stream URL are
    // untrusted: a file:// or data: favicon would probe local files behind
    // the Icon, and a file:// url_resolved would point the preview player (or
    // a saved station) at a local path. Every row is gated to http(s) as it
    // enters the model — the same rule the popup's own search enforces.
    function _webUrlOrEmpty(v) {
        const s = v && v !== "null" ? String(v).trim() : ""
        return /^https?:\/\//i.test(s) ? s : ""
    }

    // The directory's codec field as a chip shows it. The field is untrusted
    // and Chip has no textFormat, so the value itself is reduced to the codec
    // charset: an <img>/markup in a station's codec cannot survive to be
    // interpreted as rich text.
    function _codecText(raw) {
        return String(raw === undefined || raw === null ? "" : raw).replace(/[^A-Za-z0-9+.\/-]/g, "")
    }

    // A row's chip is a label. Kirigami.Chip has had "interactive" for that
    // since Frameworks 6.16; bound in the delegate, it kept this whole page
    // from loading on anything older ("Cannot assign to non-existent
    // property"). So the chip is told here, and an older one is disabled,
    // which is how both looked up to 2026.44.
    function _stillChip(chip) {
        if ("interactive" in chip)
            chip.interactive = false
        else
            chip.enabled = false
    }

    function _appendRow(srv) {
        srv = SearchLogic.stationRendition(srv)
        if (!srv || (_audioQuery && !SearchLogic.audioMatches(srv, _audioQuery))
                || !SearchLogic.firstSight(_seen, srv.stationuuid))
            return
        // Tabs, line breaks and runs of spaces fold to one line and the
        // length is capped: this is the name the station list will keep.
        srv.name = SearchLogic.rowName(srv.name)
        // The logo goes through the shared gate, which judges the HOST as
        // well as the scheme: an Image.source fetches by itself, with no
        // click, so a crafted catalogue row pointed one at the user's own
        // network — and it stayed on the station if the row was added. The
        // stream and homepage keep the scheme test alone on purpose: those
        // are opened by a deliberate tap, and a LAN stream is somebody's
        // legitimate home server.
        srv.url_resolved = _webUrlOrEmpty(srv.url_resolved || srv.url)
        srv.favicon = FaviconLogic.stationLogo(srv.name, srv.url_resolved, srv.favicon)
        srv.homepage = _webUrlOrEmpty(srv.homepage)
        // These fields are optional; the info sheet reads them as text,
        // including splitting the tag list when the row is selected.
        srv.country = typeof srv.country === "string" ? srv.country : ""
        srv.language = typeof srv.language === "string" ? srv.language : ""
        srv.tags = typeof srv.tags === "string" ? srv.tags : ""
        srv.bitrate = Math.max(0, SearchLogic.kbps(srv.bitrate))
        // A row that brings no health check has not failed one. IPRD,
        // Icecast and laut.fm send none, and their rows could never be
        // previewed. Every row gets the field, as a number: the list's rows
        // learn their fields from the first row drawn, and after a page
        // without it Radio Browser's own rows were greyed out as well.
        srv.lastcheckok = srv.lastcheckok === 0 || srv.lastcheckok === "0" || srv.lastcheckok === false ? 0 : 1
        srv.alive = -1
        srv.added = false
        searchModel.append(srv)
    }

    ListModel {
        id: searchModel
        dynamicRoles: true
        onCountChanged: Qt.callLater(stationChecks.check)
    }

    ARP.HeaderAsk { id: headerAsk }
    // The checks' requests, which end at the headers. Tests stand in here.
    property var makeCheckRequest: headerAsk.request
    ARP.StationAvailability {
        id: stationChecks
        model: searchModel
        timerOwner: root
        makeRequest: root.makeCheckRequest
        addressRole: "url_resolved"
        fallbackRole: "url"
        active: root.visible && !root.isNoSearch
        first: Math.max(0, mainList.indexAt(1, mainList.contentY + 1))
        // indexAt returns -1 below a short page; all its visible rows
        // still need a check. Avoid probing a whole directory page on open.
        limit: Math.max(12, mainList.indexAt(1, mainList.contentY + mainList.height - 1) - first + 1)
        onFirstChanged: Qt.callLater(check)
        onLimitChanged: Qt.callLater(check)
        onEmptied: {
            gettext.text = i18n("Nothing found\nTry changing your query")
            gettext.visible = !root._audioMore && !busy.running
        }
    }

    ARP.StationsModel {
        id: stationsModel
    }

    property int _serverIdx: -1

    // The first pick lands on a random mirror (the directory asks clients
    // to spread load); every retry then WALKS the list instead of drawing
    // again — the same dead mirror could be drawn twice in a row and eat
    // two of the three retries.
    function getServer() {
        _serverIdx = _serverIdx < 0
            ? Math.floor(Math.random() * items.length)
            : (_serverIdx + 1) % items.length
        server = items[_serverIdx]
    }

    // QML XHR's xhr.timeout/ontimeout are silently ignored by Qt — every
    // "timeout" on this page was dead code and a hung connection meant
    // "Please wait…" forever. A Timer that calls abort() is the real thing:
    // abort drives readyState to DONE with status 0, which lands in the same
    // error/retry paths a failed request takes.
    Component {
        id: xhrTimeoutGuard
        Timer { repeat: false }
    }

    // Every request out, so that closing the page can give them up.
    property var _openRequests: []

    function _armXhrTimeout(xhr, ms) {
        const t = xhrTimeoutGuard.createObject(root, { "interval": ms })
        t.triggered.connect(() => {
            try { xhr.abort() } catch(e) {}
            try { t.destroy() } catch(e) {}
        })
        t.start()
        OpenRequests.add(_openRequests, xhr, t)
        return t
    }

    function _clearXhrTimeout(t) {
        if (!t) return
        OpenRequests.drop(_openRequests, t)
        try { t.stop(); t.destroy() } catch(e) {}
    }

    property var makeRequest: function() { return new XMLHttpRequest }
    ARP.DirectorySearch { id: extraDirectory; generation: root._asked }
    property var requestDirectory: extraDirectory.request
    property var _directorySpec: null
    property bool directoryPartial: false
    readonly property bool directoriesAvailable: plasmoid.configuration.showExtraDirectories !== false
    onDirectoriesAvailableChanged: {
        if (directoriesAvailable) return
        searchDirectory.currentIndex = 0
        if (_directorySpec) {
            _endAudition()
            searchModel.clear()
            getStations(_directorySpec.by, _directorySpec.typed)
        }
    }
    function discoverServers() {
        const xhr = makeRequest()
        var guard = null
        xhr.open("GET", "https://all.api.radio-browser.info/json/servers")
        setHeaders(xhr)
        xhr.onreadystatechange = () => {
            if (xhr.readyState !== xhr.DONE)
                return
            _clearXhrTimeout(guard)
            var finish = () => {
                if (items.length === 0)
                    items = ["de2", "de1", "all"]
                getServer()
                // This look-up can take five seconds. A search made meanwhile
                // has its answer on screen or on its way, and the default
                // list must not come in over it.
                if (isNoSearch)
                    getStations()
            }
            if (xhr.status === 200) {
                try {
                    // Discovered names lead, the seeds follow, "all" closes
                    // the walk — the same rungs the widget's own walk climbs
                    // (SearchLogic.mirrorRungs carries the incident).
                    items = SearchLogic.mirrorRungs(JSON.parse(xhr.responseText),
                                                    ["de2", "de1"]).names
                } catch(e) {}
            }
            finish()
        }
        guard = _armXhrTimeout(xhr, 5000)
        xhr.send()
    }

    function setHeaders(xhr) {
        xhr.setRequestHeader("User-Agent", "OnAir/2026.47")
    }

    function getStations(by, val, extra) {
        isNoSearch = !(typeof by !== "undefined" && by !== null)
        _audioQuery = isNoSearch ? null : SearchLogic.audioQuery(val)
        _triedNameInCountry = false
        _directorySpec = null
        directoryPartial = false
        if (extra === true && directoriesAvailable && !isNoSearch) {
            const query = _audioQuery ? _audioQuery.text : String(val).trim()
            const mode = {bycountry: "country", bylanguage: "language", bytag: "genre"}[by] || "name"
            const country = mode === "country" || (mode === "name" && _audioQuery)
                ? SearchLogic.countryCode(query, SearchLogic.countryAliases(), null) : ""
            _directorySpec = {query: country ? "" : query, mode: mode, country: country, audio: _audioQuery,
                              by: by, typed: val}
        }
        if (_audioQuery && _audioQuery.text) {
            const term = _audioQuery.text
            const cc = by === "byname" || by === "bycountry"
                ? SearchLogic.countryCode(term, SearchLogic.countryAliases(), null) : ""
            const field = {bycountry: "country", bylanguage: "language", bytag: "tag"}[by] || "name"
            _audioTail = SearchLogic.audioParams(_audioQuery, "", !cc && field === "name" ? term : "")
                         + (cc ? "&countrycode=" + cc : "&" + field + "=" + SearchLogic.uriPart(term))
        } else _audioTail = SearchLogic.audioParams(_audioQuery)
        _audioMore = false
        _oggFirst = false
        currentUrl = ""
        offset = 0
        _retryCount = 0
        // The last list's page retry must not land in this one.
        pageRetryTimer.stop()
        _pageFailures = 0
        _doGetStations(by, val)
    }

    function _tryNameInCountry(by, val) {
        if (by !== "byname" || _triedNameInCountry) return false
        const term = _audioQuery ? _audioQuery.text : val
        const country = text => SearchLogic.countryCode(text, SearchLogic.countryAliases(), null)
        const scope = SearchLogic.reading(term, "all", country).scoped || SearchLogic.nameInCountry(term, country)
        if (!scope) return false
        // "Radio Finland" can be the station's name. Try the country only
        // after the directory answered that it has no such name.
        _triedNameInCountry = true
        if (_directorySpec) {
            _directorySpec = Object.assign({}, _directorySpec, {query: scope.text, country: scope.cc})
        } else {
            _audioTail = SearchLogic.audioParams(_audioQuery, scope.cc)
                         + "&name=" + SearchLogic.uriPart(scope.text) + "&countrycode=" + scope.cc
        }
        const asked = _asked
        Qt.callLater(function() { if (asked === _asked) _doGetStations(by, val) })
        return true
    }

    function _doGetStations(by, val) {
        _asked++
        busy.running = true
        busy.visible = true
        gettext.visible = true
        gettext.text = i18n("Loading stations…")
        view.enabled = false

        if (!server || server === "")
            server = "de1"

        // Clear the "active" slot BEFORE aborting: abort() dispatches the old
        // request's readystatechange synchronously, and without this order a
        // superseded request would enter the retry chain and double-query.
        if (_activeXhr) {
            const old = _activeXhr
            _activeXhr = null
            try { old.abort() } catch(e) {}
        }
        if (_activeLoadMoreXhr) {
            const oldLm = _activeLoadMoreXhr
            _activeLoadMoreXhr = null
            try { oldLm.abort() } catch(e) {}
        }

        if (_directorySpec) {
            _loadDirectoryPage(0)
            return
        }
        // Order and page size are SearchLogic's to say, for this request and
        // for loadMore alike: by votes, most first. Unordered, the directory
        // answers by raw name and the list opened on names that start with a
        // tab or a space, the stations people know hundreds of rows down.
        const base = _audioQuery || _triedNameInCountry ? SearchLogic.directoryBase(server) + "/search"
                                 : SearchLogic.directoryBase(server, isNoSearch ? null : by, val)
        const url = SearchLogic.directoryPage(base, limit, offset) + _audioTail

        const xhr = makeRequest()
        var guard = null
        xhr.open("GET", url)
        setHeaders(xhr)
        _activeXhr = xhr
        xhr.onreadystatechange = () => {
            if (xhr.readyState !== xhr.DONE)
                return
            _clearXhrTimeout(guard)
            if (_activeXhr !== xhr)
                return // superseded by a newer search
            _activeXhr = null
            // A 200 whose body is no list (a captive portal's page, "null",
            // an error object) is a failed try like any other status. Parsed
            // first and counted after, "null" set the counter back to 0 and
            // then threw on .length: the page asked again without end, and
            // an error object read as an empty result.
            var servers = SearchLogic.directoryRows(xhr.status, xhr.responseText)
            if (servers === null) {
                _retryCount++
                if (_retryCount < _maxRetries) {
                    // A turn later, and only if nobody has searched since: a
                    // request started inside another's handler takes the
                    // shell down the way an abort from in there does.
                    var asked = _asked
                    Qt.callLater(function() {
                        if (asked !== _asked) return
                        getServer()
                        _doGetStations(by, val)
                    })
                } else {
                    busy.running = false
                    busy.visible = false
                    gettext.visible = true
                    gettext.text = i18n("Error: Could not connect to API servers")
                    view.enabled = true
                }
                return
            }
            _retryCount = 0
            if (!servers.length && _tryNameInCountry(by, val)) return
            currentUrl = base
            searchModel.clear()
            _seen = ({})
            for (var i = 0; i < servers.length; i++)
                _appendRow(servers[i])
            busy.running = false
            busy.visible = false
            _finishSearchPage(servers.length)
            view.enabled = true
            stat = 1
        }
        guard = _armXhrTimeout(xhr, _httpTimeout)
        xhr.send()
    }

    function _finishSearchPage(rawCount) {
        // Some FLAC streams are listed under their Ogg container. Once the
        // dedicated codec list ends, its named Ogg counterpart starts at zero.
        _oggFirst = rawCount < limit && _audioTail.includes("&codec=FLAC")
        _audioMore = !!_audioQuery && (rawCount >= limit || _oggFirst)
        const empty = searchModel.count === 0 && !_audioMore
        gettext.visible = empty
        gettext.text = empty ? i18n("Nothing found\nTry changing your query") : i18n("Loading stations…")
        if (_oggFirst) {
            const asked = _asked
            Qt.callLater(function() {
                if (asked === _asked && _oggFirst && !_activeLoadMoreXhr)
                    loadMore()
            })
        }
    }

    function loadMore(userAction) {
        if (_directorySpec) {
            if (_audioMore && stat === 1 && (_pageFailures === 0 || userAction === true))
                _loadDirectoryPage(offset, userAction === true && _pageFailures > 0)
            return
        }
        if (!currentUrl || (_audioQuery && !_audioMore))
            return
        stat = 0
        if (_activeLoadMoreXhr) {
            const oldLm = _activeLoadMoreXhr
            _activeLoadMoreXhr = null
            try { oldLm.abort() } catch(e) {}
        }
        const xhr = makeRequest()
        var guard = null
        // The cursor advances only on a successfully parsed page — the old
        // scroll-time increment skipped a failed page forever: one timeout
        // and rows 500-999 simply never existed for that session.
        const nextOffset = _oggFirst ? 0 : offset + limit
        const tail = _oggFirst ? _audioTail.replace("&codec=FLAC", "&name=FLAC&codec=OGG") : _audioTail
        const url = SearchLogic.directoryPage(currentUrl, limit, nextOffset) + tail
        xhr.open("GET", url)
        setHeaders(xhr)
        _activeLoadMoreXhr = xhr
        xhr.onreadystatechange = () => {
            if (xhr.readyState !== xhr.DONE)
                return
            _clearXhrTimeout(guard)
            if (_activeLoadMoreXhr !== xhr)
                return // superseded
            _activeLoadMoreXhr = null
            var servers = SearchLogic.directoryRows(xhr.status, xhr.responseText)
            if (servers === null) {
                _pageFailed()
                return
            }
            // The cursor moves only over a page that was a list. A body of
            // "null" used to move it and clear the failure count before it
            // threw, so that page was skipped and asked for without end.
            offset = nextOffset
            _audioTail = tail
            _pageFailures = 0
            if (servers.length > 0) {
                for (var srv of servers)
                    _appendRow(srv)
                stat = 1
            }
            if (_audioQuery)
                _finishSearchPage(servers.length)
        }
        guard = _armXhrTimeout(xhr, _httpTimeout)
        xhr.send()
    }

    function _loadDirectoryPage(from, retryFailed) {
        const generation = _asked
        stat = 0
        requestDirectory(_directorySpec, from, limit, function(reply) {
            if (generation !== _asked) return
            if (!from && !reply.rows.length && !reply.more && !reply.error && !reply.partial
                    && _tryNameInCountry(_directorySpec.by, _directorySpec.typed)) return
            busy.running = false
            busy.visible = false
            view.enabled = true
            directoryPartial = reply.partial
            _audioMore = reply.more || reply.error
            if (reply.error) {
                _pageFailures = 1
                gettext.visible = false
            } else {
                _pageFailures = 0
                if (from === 0) {
                    searchModel.clear()
                    _seen = ({})
                }
                for (var row of reply.rows) {
                    if (!row) continue
                    var url = _webUrlOrEmpty(row.url_resolved || row.url)
                    if (url && SearchLogic.firstSight(_seen, SearchLogic.urlKey(url))) _appendRow(row)
                }
                offset = from + reply.rows.length
                gettext.visible = searchModel.count === 0 && !_audioMore
                gettext.text = i18n("Nothing found\nTry changing your query")
            }
            stat = 1
        }, retryFailed === true)
    }

    // A later page that failed (no answer, a timeout, an error page) is asked
    // again by itself, at the next mirror. Scrolling was its only trigger,
    // and a list that already sits at its end does not scroll.
    property int _pageFailures: 0
    Timer {
        id: pageRetryTimer
        repeat: false
        onTriggered: if (root.stat === 1) root.loadMore()
    }
    function _pageFailed() {
        stat = 1
        _pageFailures++
        const wait = SearchLogic.pageRetryDelay(_pageFailures)
        if (wait < 0)
            return
        getServer()
        currentUrl = SearchLogic.rehost(currentUrl, server)
        pageRetryTimer.interval = wait
        pageRetryTimer.restart()
    }

    // Snapshot of the last state synced with plasmoid.configuration.servers —
    // see configGeneral.qml for the rationale (⭐ from the popup while the
    // settings window is open must not be lost on Apply).
    property string _lastSynced: ""

    Component.onCompleted: {
        stationsModel.clear()
        // A stored list that does not parse must not abort the page's own
        // setup below it: the discovery walk and the counters still run, and
        // the list reads as empty rather than the page as dead.
        _servers = plasmoid.configuration.servers
        var servers = []
        try { servers = JSON.parse(_servers) || [] }
        catch (e) { console.warn("[ARP] settings: stored station list is not valid JSON —", e) }
        if (!Array.isArray(servers)) servers = []
        stationFill.fill(servers, function(srv) {
            // The model's role set locks on the FIRST append: a list whose
            // first station predates saved codecs would drop the codec,
            // bitrate and uuid of every station added from this page.
            if (srv.codec === undefined) srv.codec = ""
            if (srv.bitrate === undefined) srv.bitrate = 0
            if (srv.uuid === undefined) srv.uuid = ""
            stationsModel.append(DoorLogic.normalize(srv))
        })
        _lastSynced = _servers
        stat = 0
        discoverServers()
    }

    // The settings window can be torn down with a preview still sounding, or
    // with answers still on the way.
    Component.onDestruction: {
        _endAudition()
        OpenRequests.close(_openRequests)
    }

    Connections {
        target: plasmoid.configuration
        function onServersChanged() {
            const external = plasmoid.configuration.servers
            if (external === root._servers) {
                root._lastSynced = external
                return
            }
            // Rows still to come in would land after the popup's list.
            stationFill.finish()
            if (root._servers === root._lastSynced) {
                // Nothing edited here: take it over without announcing it.
                try {
                    const servers = JSON.parse(external)
                    stationsModel.clear()
                    for (const srv of servers) stationsModel.append(DoorLogic.normalize(srv))
                    root._servers = external
                    root._lastSynced = external
                } catch (e) {}
            } else {
                // Unsaved local edits — the same three-way merge as
                // configGeneral, against the _lastSynced base, so Apply
                // loses neither side: rows this page never touched follow
                // the external outcome (a deletion stays deleted, a healed
                // hostname moves instead of duplicating), rows edited here
                // win their conflicts, and externally added stations still
                // come along. The append-only version that used to sit here
                // resurrected deletions and duplicated healed rows.
                try {
                    const ext = JSON.parse(external)
                    let base = []
                    try { base = JSON.parse(root._lastSynced) || [] } catch (e2) {}
                    // Key-order-stable serialization. The JSON round-trip
                    // flattens ListModel rows to plain objects (for..in over
                    // a model row drags wrapper internals along with the
                    // roles) and the wrapper's objectName is not an edit.
                    const norm = (o) => {
                        var plain = DoorLogic.normalize(JSON.parse(JSON.stringify(o)))
                        delete plain.objectName
                        // Both sides get the shape the model rows were given
                        // on load. A station stored before codecs were saved
                        // carries none of these three, its model row carries
                        // all three, and comparing those two shapes made every
                        // such row read as locally edited — so an external
                        // deletion came back and a healed hostname was refused.
                        if (plain.codec === undefined) plain.codec = ""
                        if (plain.bitrate === undefined) plain.bitrate = 0
                        if (plain.uuid === undefined) plain.uuid = ""
                        var keys = []
                        for (var k in plain)
                            if (plain[k] !== undefined) keys.push(k)
                        keys.sort()
                        var flat = {}
                        for (var k of keys) flat[k] = plain[k]
                        return JSON.stringify(flat)
                    }
                    const merged = ReorderLogic.mergeExternal(base, ReorderLogic.savedRows(stationsModel), ext, norm)
                    const changed = merged.changed
                    if (changed) {
                        stationsModel.clear()
                        for (const row of merged.rows) stationsModel.append(DoorLogic.normalize(row))
                    }
                    // The page already has edits of its own and has said so.
                    if (changed) root._servers = JSON.stringify(getServersArray())
                    // The base advances to the state just merged — otherwise
                    // an adopted row reads as a local edit next time and a
                    // later external deletion would resurrect it.
                    root._lastSynced = external
                } catch (e) {}
            }
        }
    }

    Kirigami.Dialog {
        id: searchDrawer

        title: i18n("Search stations")
        padding: Kirigami.Units.largeSpacing
        standardButtons: Kirigami.Dialog.NoButton

        ColumnLayout {
            QQC2.ComboBox {
                id: searchDirectory
                objectName: "searchDirectory"
                visible: root.directoriesAvailable
                Accessible.name: i18n("Station directory")
                model: ["Radio Browser", i18n("%1 (%2)", i18n("More directories"), "IPRD, Icecast, laut.fm")]
                onActivated: by.currentIndex = 0
            }
            RowLayout {
                QQC2.Label {
                    text: i18n("Search by")
                }
                QQC2.ComboBox {
                    id: by
                    objectName: "stationSearchBy"
                    Accessible.name: i18n("Search by")
                    textRole: "label"
                    valueRole: "value"
                    model: [
                        { label: i18n("name"), value: "byname" },
                        { label: i18n("country"), value: "bycountry" },
                        { label: i18n("language"), value: "bylanguage" },
                        { label: i18n("tags"), value: "bytag" }
                    ].filter(field => searchDirectory.currentIndex === 0 || field.value !== "bylanguage")
                }
                Kirigami.SearchField {
                    id: search
                    placeholderText: by.currentValue === "byname" ? "FLAC, >=320 kb/s, 6000+ kb/s" : by.currentText

                    Layout.fillWidth: true

                    autoAccept: false

                    onAccepted: {
                        const cleaned = text.trim()
                        if (cleaned !== "") {
                            const filter = by.currentValue || "byname"
                            root._endAudition()
                            searchModel.clear()
                            root.currentUrl = ""
                            root.getStations(filter, cleaned, searchDirectory.currentIndex === 1)
                            searchDrawer.close()
                        } else {
                            if (!root.isNoSearch) {
                                // Same order as the non-empty branch: the row
                                // being auditioned is about to vanish with the
                                // reload, and audio without a visible stop
                                // control kept sounding until the dialog closed.
                                root._endAudition()
                                searchModel.clear()
                                root.currentUrl = ""
                                root.getStations()
                                searchDrawer.close()
                            }
                        }
                    }
                }

                QQC2.Button {
                    icon.name: "search"
                    Accessible.name: i18n("Search")
                    enabled: search.text !== ""
                    onClicked: {
                        search.accepted()
                    }
                }
            }
        }

        onOpened: search.forceActiveFocus(Qt.MouseFocusReason)
    }

    Component {
        id: delegateComponent
        Item {
            id: listItem
            required property int index
            required property var model
            required property string name
            width: ListView.view.width - ListView.view.leftMargin - ListView.view.rightMargin
            height: swipeListItem.height
            Kirigami.SwipeListItem {
                id: swipeListItem
                down: false
                Kirigami.Theme.inherit: false
                Kirigami.Theme.colorSet: Kirigami.Theme.View
                alternatingBackground: true

                contentItem: RowLayout {
                    spacing: Kirigami.Units.smallSpacing

                    Kirigami.Icon {
                        z: 2
                        source: listItem.model.favicon ? listItem.model.favicon : "view-media-track"
                        placeholder: "view-media-track"
                        fallback: "view-media-track"
                    }

                    Item {
                        id: trackRect

                        Layout.fillWidth: true
                        Layout.fillHeight: true

                        clip: true

                        QQC2.Label {
                            id: trackName

                            text: listItem.name.trim().replace(/\n/g, " ")
                            textFormat: Text.PlainText
                            anchors.verticalCenter: parent.verticalCenter
                            color: swipeListItem.textColor

                            XAnimator {
                                target: trackName
                                from: 0
                                to: -trackName.paintedWidth
                                duration: Math.round(
                                              Math.abs(
                                                  to - from) / Kirigami.Units.gridUnit * 300
                                              * plasmoid.configuration.speedfactor)
                                running: swipeListItem.containsMouse
                                         && trackName.width > trackRect.width
                                loops: 1
                                onFinished: {
                                    from = trackRect.width
                                    if (swipeListItem.containsMouse) {
                                        start()
                                    }
                                }
                                onStopped: {
                                    from = 0
                                    trackName.x = 0
                                }
                            }
                        }
                    }

                    Kirigami.Chip {
                        id: codecChip

                        text: root._codecText(listItem.model.codec)
                        closable: false
                        Component.onCompleted: root._stillChip(codecChip)
                        Layout.maximumWidth: Kirigami.Units.gridUnit * 6
                        visible: text !== "" && text !== "UNKNOWN"
                    }

                    Kirigami.Chip {
                        id: bitrate

                        text: listItem.model.bitrate ? i18n("%1 kBit/s", listItem.model.bitrate) : ""
                        closable: false
                        Component.onCompleted: root._stillChip(bitrate)
                        visible: text !== ""
                    }

                    // Inline buttons instead of SwipeListItem "actions": the
                    // actions overlay is painted ON TOP of the row's right edge
                    // and collided with the codec/bitrate chips.
                    QQC2.ToolButton {
                        display: QQC2.AbstractButton.IconOnly
                        icon.name: "documentinfo"
                        Accessible.name: i18n("Info")
                        QQC2.ToolTip.text: i18n("Info")
                        QQC2.ToolTip.visible: hovered
                        QQC2.ToolTip.delay: Kirigami.Units.toolTipDelay
                        onClicked: {
                            listItem.ListView.view.currentIndex = listItem.index
                            if (testPlay.source != listItem.model.url_resolved) {
                                root._endAudition()
                            }
                            message.visible = false
                            infoSheet.open()
                        }
                    }

                    QQC2.ToolButton {
                        objectName: "addStationButton"
                        display: QQC2.AbstractButton.IconOnly
                        icon.name: listItem.model.added ? "checkbox" : "list-add"
                        Accessible.name: i18n("Add Station")
                        // A row whose stream URL failed the http(s) gate has
                        // an empty url_resolved — there is nothing to add.
                        enabled: !listItem.model.added && listItem.model.url_resolved !== ""
                        QQC2.ToolTip.text: i18n("Add Station")
                        QQC2.ToolTip.visible: hovered
                        QQC2.ToolTip.delay: Kirigami.Units.toolTipDelay
                        onClicked: {
                            listItem.ListView.view.currentIndex = listItem.index
                            if (testPlay.source != listItem.model.url_resolved) {
                                root._endAudition()
                            }
                            searchModel.setProperty(listItem.index,
                                                    "added", true)
                            const src = searchModel.get(listItem.index)
                            // The popup's star refuses a station the list already
                            // holds and keeps the directory's codec, bitrate and
                            // uuid; this road appended a bare twin instead. Both
                            // ask SearchLogic.knownStationAt now: either address
                            // of the record, where a heal moved the row from,
                            // and the uuid.
                            const held = []
                            stationFill.finish()
                            for (var di = 0; di < stationsModel.count; di++) held.push(stationsModel.get(di))
                            const dupAt = SearchLogic.knownStationAt(held, src)
                            const hidden = dupAt >= 0 && stationsModel.get(dupAt).active === false
                            if (dupAt < 0) {
                                // favicon and url_resolved were gated to http(s)
                                // as the row entered the model (_appendRow).
                                stationsModel.append(DoorLogic.normalize({
                                    "name": src.name,
                                    "hostname": src.url_resolved,
                                    "favicon": src.favicon || "",
                                    "country": src.country || "",
                                    "codec": String(src.codec || "").toLowerCase().substring(0, 16),
                                    "bitrate": parseInt(src.bitrate) || 0,
                                    "uuid": src.stationuuid || "",
                                    "active": true
                                }))
                            } else if (hidden) {
                                stationsModel.setProperty(dupAt, "active", true)
                            }
                            if (dupAt < 0 || hidden)
                                _edited()
                            if (!message.visible) {
                                message.positive = true
                                message.text = dupAt < 0 || hidden
                                    ? i18n("Station added. Click Apply to save your changes.")
                                    : i18n("Station is already in the list.")
                                message.visible = true
                                closetimer.restart()
                            }
                        }
                    }

                    QQC2.ToolButton {
                        objectName: "previewStationButton"
                        readonly property bool playingThis: root.isPlaying()
                                                            && testPlay.source == listItem.model.url_resolved
                        display: QQC2.AbstractButton.IconOnly
                        icon.name: playingThis ? "media-playback-stop" : "media-playback-start"
                        Accessible.name: playingThis ? i18n("Stop") : i18n("Play")
                        // Per-ROW check — the old binding looked at the SELECTED
                        // row's lastcheckok, so buttons enabled/disabled wrongly.
                        // An empty url_resolved (failed the http(s) gate) is
                        // not playable.
                        enabled: listItem.model.lastcheckok == 1 && listItem.model.url_resolved !== ""
                        QQC2.ToolTip.text: playingThis ? i18n("Stop") : i18n("Play")
                        QQC2.ToolTip.visible: hovered
                        QQC2.ToolTip.delay: Kirigami.Units.toolTipDelay
                        onClicked: {
                            listItem.ListView.view.currentIndex = listItem.index
                            message.visible = false
                            const currentUrl = listItem.model.url_resolved
                            if (root.isPlaying()
                                && testPlay.source == currentUrl) {
                                testPlay.stop()
                                testPlay.source = ""
                            } else {
                                // The widget goes quiet before this is heard.
                                if (root._gate) root._gate.trigger()
                                root._endAudition()
                                testPlay.source = currentUrl
                                previewClock.open(currentUrl)
                                root._released = false
                                testPlay.play()
                            }
                        }
                    }
                }
            }
        }
    }

    view: ListView {
        id: mainList

        model: searchModel
        moveDisplaced: Transition {
            YAnimator {
                duration: Kirigami.Units.longDuration
                easing.type: Easing.InOutQuad
            }
        }
        onContentYChanged: {
            if (contentY > contentHeight - height * 2 && root.stat == 1) {
                loadMore()
            }
        }
        reuseItems: true
        delegate: delegateComponent
        footer: Item { height: root._lineRoom }

        // Over the list and not under it in the page's footer, where the list
        // shrank and grew with it and its rows moved under the pointer.
        Kirigami.InlineMessage {
            id: message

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

        ColumnLayout {
            Layout.fillWidth: true
            anchors.centerIn: parent
            spacing: 0

            QQC2.BusyIndicator {
                id: busy
                running: false
                // It takes its room even while hidden by not running, and the
                // line below it would sit under the middle.
                visible: false
                enabled: true
                implicitWidth: Kirigami.Units.iconSizes.enormous
                implicitHeight: Kirigami.Units.iconSizes.enormous
                Layout.alignment: Qt.AlignHCenter
            }

            QQC2.Label {
                id: gettext
                text: i18n("Loading stations…")
                visible: false
                enabled: true
                horizontalAlignment: Text.AlignHCenter
                Layout.alignment: Qt.AlignHCenter
            }

            // Until the popular stations arrive the page would be blank.
            QQC2.Label {
                visible: root.isNoSearch && searchModel.count === 0 && (busy.running || !gettext.visible)
                text: i18n("Search radio stations from around the world by name, country, language or tags.")
                opacity: 0.7
                wrapMode: Text.WordWrap
                horizontalAlignment: Text.AlignHCenter
                Layout.alignment: Qt.AlignHCenter
                Layout.maximumWidth: mainList.width - Kirigami.Units.gridUnit * 4
            }
        }
    }

    // }
    Kirigami.Separator {
        Layout.fillWidth: true
    }

    Timer {
        id: closetimer

        running: false
        repeat: false
        interval: 10000
        onTriggered: {
            message.visible = false
        }
    }

    footer: ColumnLayout {
        QQC2.Label {
            visible: root._directorySpec !== null
            Layout.leftMargin: Kirigami.Units.largeSpacing
            text: "IPRD · Icecast · laut.fm"
        }
        Kirigami.InlineMessage {
            Layout.fillWidth: true
            visible: root.directoryPartial && root._pageFailures === 0
            text: i18n("Some station directories could not be refreshed.")
        }
        Kirigami.InlineMessage {
            id: pageError
            objectName: "audioPageError"
            Layout.fillWidth: true
            visible: root._audioMore && root._pageFailures > 0 && (root._directorySpec !== null || SearchLogic.pageRetryDelay(root._pageFailures) < 0)
            type: Kirigami.MessageType.Error
            text: i18n("Error: Could not connect to API servers")
        }
        RowLayout {
            Layout.leftMargin: Kirigami.Units.smallSpacing
            Layout.rightMargin: Kirigami.Units.smallSpacing
            Layout.topMargin: Kirigami.Units.smallSpacing

            spacing: Kirigami.Units.smallSpacing

            QQC2.Button {
                text: i18n("Search…")
                icon.name: "search"
                onClicked: searchDrawer.open()
            }

            QQC2.Button {
                objectName: "moreAudioResults"
                text: root._directorySpec && root._pageFailures ? i18n("Try again") : i18n("Show more results")
                // The room kept for the timed line is no reason to scroll for more.
                visible: root._audioMore && (mainList.contentHeight - root._lineRoom <= mainList.height || pageError.visible)
                enabled: !root._activeXhr && !root._activeLoadMoreXhr && (!root._directorySpec || root.stat === 1)
                onClicked: root.loadMore(true)
            }

            Item {
                Layout.fillWidth: true
            }

            QQC2.Button {
                text: i18n("Clear Results")
                icon.name: "edit-clear-all"
                // The LIST's state decides, not the dialog field: clearing
                // the field by hand (no Enter) left results showing with
                // this button greyed out — no road back to the default list.
                enabled: search.text !== "" || !root.isNoSearch
                onClicked: {
                    // The row being auditioned is about to vanish from the
                    // list — a preview nobody can see (or stop) must not
                    // keep playing.
                    root._endAudition()
                    // Reload the default list DIRECTLY — routing through
                    // search.accepted() is a no-op when no search had been run
                    // (isNoSearch still true) and left the page blank forever.
                    search.text = ""
                    searchModel.clear()
                    root.getStations()
                }
            }
        }
    }

    Kirigami.Dialog {
        id: infoSheet
        padding: Kirigami.Units.largeSpacing
        title: i18n("Station Info")
        standardButtons: Kirigami.Dialog.NoButton
        contentItem: Kirigami.FormLayout {
            id: formLayout
            wideMode: true
            Kirigami.Heading {
                Kirigami.FormData.label: i18n("Name:")

                textFormat: Text.PlainText
                Layout.maximumWidth: root.width - Kirigami.Units.smallSpacing
                Layout.preferredWidth: root.width - Kirigami.Units.smallSpacing
                text: mainList.currentIndex !== -1 ? searchModel.get(
                                                         mainList.currentIndex).name : ""
                wrapMode: Text.Wrap
                verticalAlignment: Text.AlignVCenter
            }

            Kirigami.Icon {
                Kirigami.FormData.label: i18n("Favicon:")

                // Layout.preferredWidth: Kirigami.Units.iconSizes.huge
                // Layout.preferredHeight: Kirigami.Units.iconSizes.huge
                source: mainList.currentIndex !== -1 && searchModel.get(
                            mainList.currentIndex).favicon
                        != "" ? searchModel.get(
                                    mainList.currentIndex).favicon : "view-media-track"
                placeholder: "view-media-track"
                fallback: "view-media-track"
            }
            Kirigami.UrlButton {
                Kirigami.FormData.label: i18n("Homepage:")
                Layout.maximumWidth: root.width

                url: mainList.currentIndex !== -1 ? searchModel.get(
                                                        mainList.currentIndex).homepage : ""
                wrapMode: Text.WrapAnywhere
                horizontalAlignment: Text.AlignLeft
            }

            Kirigami.UrlButton {
                Kirigami.FormData.label: i18n("Stream URL:")
                Layout.maximumWidth: root.width

                url: mainList.currentIndex !== -1 ? searchModel.get(
                                                        mainList.currentIndex).url_resolved : ""
                wrapMode: Text.WrapAnywhere
                horizontalAlignment: Text.AlignLeft
            }

            QQC2.Label {
                objectName: "stationCheckStatus"
                readonly property var station: mainList.currentIndex < 0 ? null : searchModel.get(mainList.currentIndex)
                visible: !!(station && station.lastchecktime && (station.lastcheckok === 1 || station.lastcheckok === 0))
                property string status: {
                    if (mainList.currentIndex !== -1) {
                        if (searchModel.get(
                                    mainList.currentIndex).lastcheckok == 1) {
                            return i18n("OK")
                        } else {
                            return i18n("Error")
                        }
                    } else {
                        return ""
                    }
                }

                Kirigami.FormData.label: i18n("Server status:")
                Layout.maximumWidth: root.width

                text: {
                    if (visible && station) {
                        const timeModel = searchModel.get(
                                            mainList.currentIndex).lastchecktime
                        const timeString = Date.fromLocaleString(
                                             Qt.locale(), timeModel,
                                             "yyyy-MM-dd hh:mm:ss").toLocaleString(
                                             Qt.locale(), Locale.ShortFormat)
                        return i18n("%1 (last check: %2)", status, timeString)
                    } else {
                        return ""
                    }
                }

                color: {
                    if (mainList.currentIndex !== -1) {
                        if (searchModel.get(
                                    mainList.currentIndex).lastcheckok == 1) {
                            return Kirigami.Theme.positiveTextColor
                        } else {
                            return Kirigami.Theme.negativeTextColor
                        }
                    } else {
                        return Kirigami.Theme.textColor
                    }
                }
            }

            Kirigami.Chip {
                Kirigami.FormData.label: i18n("Codec:")

                text: mainList.currentIndex !== -1 ? root._codecText(searchModel.get(mainList.currentIndex).codec) : ""
                closable: false
                checkable: false
                visible: mainList.currentIndex !== -1 && searchModel.get(
                             mainList.currentIndex).codec != "UNKNOWN"
            }

            Kirigami.Chip {
                Kirigami.FormData.label: i18n("Bitrate:")

                text: {
                    if (mainList.currentIndex !== -1) {
                        const bitrate = searchModel.get(
                                          mainList.currentIndex).bitrate
                        return i18n("%1 kBit/s", bitrate)
                    } else {
                        return ""
                    }
                }
                closable: false
                checkable: false
                visible: mainList.currentIndex !== -1 && searchModel.get(
                             mainList.currentIndex).bitrate != 0
            }

            QQC2.Label {
                Kirigami.FormData.label: i18n("Country:")

                textFormat: Text.PlainText
                visible: text !== ""
                text: mainList.currentIndex !== -1 ? searchModel.get(
                                                         mainList.currentIndex).country : ""
            }

            QQC2.Label {
                Kirigami.FormData.label: i18n("Language:")

                textFormat: Text.PlainText
                visible: text !== ""
                text: mainList.currentIndex !== -1 ? searchModel.get(
                                                         mainList.currentIndex).language : ""
            }

            Flow {
                Kirigami.FormData.label: i18n("Tags:")

                Layout.maximumWidth: root.width
                Layout.preferredWidth: root.width

                spacing: Kirigami.Units.smallSpacing
                visible: mainList.currentIndex !== -1 && searchModel.get(
                             mainList.currentIndex).tags.length > 0

                Repeater {
                    model: mainList.currentIndex !== -1 ? searchModel.get(
                                                              mainList.currentIndex).tags.split(
                                                              ",") : []

                    delegate: Kirigami.Chip {
                        closable: false
                        checkable: false
                        // Untrusted tag string — Chip has no textFormat, so
                        // strip anything that could read as markup rather
                        // than let it be interpreted as rich text.
                        text: (modelData || "").replace(/[<>&]/g, "")
                    }
                }
            }
        }
        //   }
    }

    // }
    ARP.HitMixPreview { id: previewClock; player: testPlay }

    // PreviewGate.qml, on the applet's internal actions. Play pressed in the
    // widget during an audition ends the audition.
    readonly property var _gate: plasmoid.internalAction ? plasmoid.internalAction("onair-audition") : null
    Connections {
        target: root._gate
        ignoreUnknownSignals: true
        function onSoundingChanged() {
            if (!root._gate.sounding) return
            testPlay.stop()
            testPlay.source = ""
        }
    }

    // Qt holds a live HLS audition in silence (StandLogic.heldAtStart), so its
    // position is set to zero once per Play. HitMix has a place of its own to
    // be set to, from its preview clock.
    property bool _released: false
    function _releaseHeld() {
        if (_released || previewClock.station !== "" || !isPlaying()
                || !StandLogic.heldAtStart(StreamLogic.streamFormat(testPlay.source, true) === "hls",
                                           testPlay.mediaStatus === MediaPlayer.BufferedMedia, testPlay.seekable,
                                           testPlay.position, testPlay.duration))
            return
        _released = true
        testPlay.setPosition(0)
    }

    MediaPlayer {
        id: testPlay
        objectName: "auditionPlayer"
        // Once the status change has run its course, as StandWatch does.
        onMediaStatusChanged: Qt.callLater(root._releaseHeld)
        audioOutput: AudioOutput {
            // The preview obeys the widget's configured volume — the
            // default is full blast.
            volume: Math.max(0, Math.min(1, (plasmoid.configuration.defaultVolume === undefined
                                             ? 75 : plasmoid.configuration.defaultVolume) / 100))
        }
        onErrorOccurred: {
            message.positive = false
            message.text = i18n("Error: %1", testPlay.errorString)
            message.visible = true
            closetimer.restart()
        }
    }

    function isPlaying() {
        return testPlay.playbackState === MediaPlayer.PlayingState
    }

    // A player that is only stopped keeps its connection: one that has gone silent holds this window,
    // and Plasma behind it, until the read gives up. And the row it came from could not be played
    // again, the same address being no change to the player. One still opening keeps its address:
    // stop() does not wait for it, but clearing it waits for the name lookup it cuts short.
    function _endAudition() {
        testPlay.stop()
        if (testPlay.mediaStatus !== MediaPlayer.LoadingMedia) testPlay.source = ""
    }

    // The whole saved list: what is still filling in goes in first.
    function getServersArray() {
        stationFill.finish()
        return ReorderLogic.savedRows(stationsModel)
    }

    ARP.RowFill { id: stationFill }
}
