/*
 *  SPDX-FileCopyrightText: 2022-2023 Yuri Saurov <dr@i-glu4it.ru>
 *  SPDX-FileCopyrightText: 2026 Egon Greenberg
 *
 *  SPDX-License-Identifier: LGPL-2.0-or-later
 */

import Qt.labs.folderlistmodel
import Qt.labs.platform as Labs
import QtMultimedia
import QtQuick
import QtQuick.Controls as QQC2
import QtQuick.Effects
import QtQuick.Layouts
import org.kde.kirigami as Kirigami
import org.kde.plasma.components as PlasmaComponents3
import org.kde.plasma.core as PlasmaCore
import org.kde.plasma.extras as PlasmaExtras
import org.kde.plasma.plasmoid

import "ColorLogic.js" as ColorLogic
import "CoverLogic.js" as CoverLogic
import "EpisodeState.js" as EpisodeState
import "FaviconLogic.js" as FaviconLogic
import "PathLogic.js" as PathLogic
import "PodcastLogic.js" as PodcastLogic
import "RecLogic.js" as RecLogic
import "ReorderLogic.js" as ReorderLogic
import "RetryLogic.js" as RetryLogic
import "SearchLogic.js" as SearchLogic
import "StreamLogic.js" as StreamLogic
import "TrackLogic.js" as TrackLogic
import "TransportLogic.js" as TransportLogic
import "ViewLogic.js" as ViewLogic

PlasmaExtras.Representation {
    id: fullRepresentation
    readonly property bool outputMenuOpen: castMenu.opened
    function revealFile(path: string): void { librarySelection.selectFile(path); }

    // How many tabs are actually on screen. Everything that shares the
    // bar's width — the buttons themselves and the popup's floor — counts
    // from this, never from the five that exist in the source.
    readonly property int _visibleTabCount: {
        var n = 0
        for (var i = 0; i <= 4; i++) if (root.viewVisible(i)) n++
        return Math.max(1, n)
    }
    // The room the tabs need once their names have given way to the icons
    // (navTabs.tabDisplay): the bar hands every tab an equal slice of itself.
    // Asked of the tabs, the floor counted the names whenever those happened
    // to be on screen: 312 px at one start and 380 at the next.
    readonly property real _navTabsNeed: _visibleTabCount * (Kirigami.Units.iconSizes.smallMedium + Kirigami.Units.smallSpacing + 1)

    // ...and never narrower than the row of station buttons on the Playing page
    Layout.minimumWidth: Math.max(Kirigami.Units.gridUnit * 16, _navTabsNeed, actionsRow.implicitWidth + Kirigami.Units.smallSpacing * 2)
    Layout.minimumHeight: Kirigami.Units.gridUnit * 20
    // No Layout.maximum*: a hard cap makes user resizing snap back (issue #1) —
    // AppletPopup already clamps popups to 95% of the screen on its own.
    Layout.preferredWidth: Kirigami.Units.gridUnit * 21
    // The default popup must be tall enough for the FULL Now Playing page
    // (art + title + controls + action row) — at the 20 gu minimum the button
    // rows would be clipped on a fresh install until the user resizes.
    Layout.preferredHeight: Kirigami.Units.gridUnit * 32
    collapseMarginsHint: true

    // The desktop form's attention signal. With a popup, expanded meant
    // "someone is looking"; inline on a desktop it is pinned true, so the
    // pointer is the closest honest read. Feeds the pollers that price
    // themselves by attention (master-volume, BT heartbeat).
    HoverHandler {
        onHoveredChanged: root.faceHovered = hovered
        // A face torn down mid-hover (squeezed below the switch sizes)
        // must not leave the fast poll rate latched on.
        Component.onDestruction: root.faceHovered = false
    }

    // Skip recently failed pictures (404, broken file) until retry or station change.
    property var _brokenArtUrls: ({})

    // Appearance can hide the picture to leave more room for the track text.
    // MPRIS and cast devices still receive the cover.
    readonly property string _bestArtUrl: {
        if (Plasmoid.configuration.showCoverArt === false) return ""
        // Two songs can share a sleeve. A new song gets a fresh look at
        // an expired failure even when the picture addresses stayed put.
        void root.trackArtist
        void root.trackTitle
        var now = Date.now()
        var broken = _brokenArtUrls
        // A playing podcast episode: its show cover comes first (the file
        // carries no embedded art). Gated on the SOURCE-EXACT _podcastPlaying,
        // not bare truthiness — an alarm firing over an episode, or a stop
        // that left the tracking fields to the fade, must show its own art,
        // never yesterday's show cover.
        if (_podcastPlaying && root._podPlayingArt && !CoverLogic.failedRecently(broken, root._podPlayingArt, now))
            return root._podPlayingArt
        if (root.trackArtUrl && !CoverLogic.failedRecently(broken, root.trackArtUrl, now)) return root.trackArtUrl
        if (root.albumArtUrl && !CoverLogic.failedRecently(broken, root.albumArtUrl, now)) return root.albumArtUrl
        if (root.imageurl && !CoverLogic.failedRecently(broken, root.imageurl, now)) return root.imageurl
        return _logoUrl
    }
    // The station's logo is the last resort, and it is drawn whole where everything else fills the frame.
    // One that failed rests in the logo book: the network coming back or a press on the station ends that.
    readonly property string _logoUrl: {
        void root.trackTitle
        return root.currentStationFavicon ? root.faviconSrc(root.currentStationFavicon) : ""
    }
    readonly property bool _artIsLogo: _logoUrl !== "" && _bestArtUrl === _logoUrl
    // A broken cached copy goes through _favBroken, and faviconSrc then serves the remote; that one rests.
    function restLogo(url) {
        if (url.startsWith("file://")) root.faviconCacheBroken(root.currentStationFavicon)
        else logoBook.failed(url)
    }

    Connections {
        target: root
        function onCurrentStationChanged() { fullRepresentation._brokenArtUrls = {} }
        function onIsConnectedChanged() { if (root.isConnected) fullRepresentation._brokenArtUrls = {} }
        // The next opening starts on the header: no frame on the list before a key
        function onFaceShownChanged() { if (!root.faceShown && swipeView.focus && scrollView.focus) headerArea.forceActiveFocus() }
        // The preview ladder's honest give-up doubles as a probe verdict:
        // the row the listener just heard fail gets its offline tag, so
        // the list learns what the ear already knows. The tag stays with
        // THIS list only — the ladder never saw an HTTP status (QtMultimedia
        // reports a dead WiFi and a dead mount identically), so writing the
        // 15-min verdict cache here condemned live stations for as long as
        // the listener's own connection blinked. The cache takes verdicts
        // only from the probe, which read a real status line.
        function onPreviewFailed(url) {
            fullRepresentation._webSetAlive(url, 0)
        }
    }

    readonly property bool _streamActive: root._casting
                                          || (isPlaying()
                                              && (playMusic.mediaStatus === MediaPlayer.BufferedMedia
                                                  || playMusic.mediaStatus === MediaPlayer.BufferingMedia
                                                  || (playMusic.mediaStatus === MediaPlayer.LoadedMedia && streamProgress.advancing)))
    // A shifted station keeps its radio controls even when read from disk.
    readonly property bool _localPlayback: (playMusic.source.toString().indexOf("file://") === 0
                                            && !root.tsShifted)
                                           || (root._podPlayingKey !== ""
                                               && playMusic.source.toString() === root._podPlayingUrl)
    readonly property bool _podcastPlaying: root._podPlayingUrl !== ""
                                            && playMusic.source.toString() === root._podPlayingUrl
    // The wake-up tone is a file, but a sleeper only needs to stop it: its name and the big button, nothing else
    readonly property bool _tonePlaying: playMusic.source.toString() === root._alarmToneUrl.toString()
    StreamProgress {
        id: streamProgress
        player: playMusic
        running: root.faceShown && isPlaying() && !root._casting
        onTriggered: if (root.bufferRate.path) root.bufferRate.refreshIfDue()
    }
    // Qt pins position at the duration seen on opening a sliding pause list.
    // The buffer's clock tracks the later segments that are still playable.
    readonly property bool _sounds: _localPlayback || streamProgress.advancing
                                    || (root.tsListHasAudioAhead && playMusic.mediaStatus === MediaPlayer.BufferedMedia
                                        && playMusic.duration > 0 && playMusic.position >= playMusic.duration)
    readonly property bool _awaitingStation: !_localPlayback && root._friendlyError === "" && (root._wantsPlaying || root._previewComing)

    readonly property int _reportedBitrate: {
        if (!_streamActive) return 0
        var br = playMusic.metaData.value(MediaMetaData.AudioBitRate)
        if (br && br > 0) return Math.round(br / 1000)
        if (_localPlayback) return 0
        return StreamLogic.nelonenRenditionKbps(root.upstreamSourceString())
    }
    // A FLAC station can list the uncompressed rate while the stream varies with the music.
    readonly property int _catalogBitrate: _streamActive && !_localPlayback && !_reportedBitrate
                                           ? Math.max(0, root._playingStationBitrate) : 0
    readonly property int _measuredBitrate: _streamActive && !_localPlayback && !root.tsShifted && !root._casting
                                            ? root.bufferRate.kbps : 0
    readonly property int _nowBitrate: _measuredBitrate || _reportedBitrate || _catalogBitrate
    readonly property string _catalogBitrateText: _catalogBitrate ? i18n("%1 kb/s (catalog)", _catalogBitrate) : ""
    readonly property string _bitrateSourceText: _measuredBitrate ? i18n("%1 kb/s (average)", _measuredBitrate) : _catalogBitrateText

    // ── Global search: radio-browser.info catalog (62,726 stations on 2026-08-20) ─
    // Type a country name ("Finland") → the country's most popular stations;
    // any other text → search by name. Results appear at the end of the list.
    property bool webSearching: false
    property int _webSearchSeq: 0
    // Every directory mirror failed on the last search — a network problem
    // is not "no matching stations", and the empty-state must say which of
    // the two it is telling the user about.
    property bool webSearchFailed: false

    // ── Search 2.0 state ──────────────────────────────────────────────────
    // What the query MEANS: matched against names, genre tags, countries or
    // languages — the directory indexes all four, the field is one.
    property string webSearchMode: "all"
    property bool extraDirectories: false
    readonly property bool directoriesAvailable: Plasmoid.configuration.showExtraDirectories !== false
    onDirectoriesAvailableChanged: {
        if (!directoriesAvailable && extraDirectories) useDirectory(false)
    }
    property bool directoryPartial: false
    property var _directorySpec: null
    readonly property bool _directoryVisible: root.faceShown && root.view === 0
    on_DirectoryVisibleChanged: {
        if (_directoryVisible && _directorySpec && !webSearching && !webSearchFailed)
            _probeKick(_webSearchSeq)
    }
    DirectorySearch { id: extraDirectory; generation: fullRepresentation._webSearchSeq }
    readonly property bool songSearchAvailable: Plasmoid.configuration.showLiveSongSearch === true && Plasmoid.configuration.simpleView !== true
    onSongSearchAvailableChanged: if (!songSearchAvailable) songSearch.close()
    LiveSongSearch {
        id: songSearch
        parent: fullRepresentation
        musicDir: root.downloadDirPath
        onListen: (station, artist, title) => {
            const url = String(station.url_resolved || station.url || "")
            if (!fullRepresentation.songSearchAvailable || !/^https?:\/\//i.test(url)) return
            if (root.bigFace !== "play" && root._isAuditionedStation(station.name, url, station.stationuuid)) {
                if (root.tsShifted) root.timeshiftBackToLive()
                return
            }
            root.previewStation(station.name, url, station.favicon || "", station.stationuuid || "",
                                station.url && station.url !== url ? station.url : "", station.codec || "", station.bitrate || 0,
                                station.country || station.countrycode || "")
        }
    }
    // votes = the directory's quality signal, clicktrend = what the world
    // plays right now, bitrate = audiophile ordering.
    property string webSearchOrder: "votes"
    property var _webAudio: null
    property string _webFlacPage: ""
    // The pinned country scope — set by an "in <country>" query (or the
    // home shortcut), shown as a flag chip, applied to every plain query until
    // the chip's ✕ releases it. Session-only by design: a scope is a
    // browsing gesture, not a setting.
    property string webScopeCc: ""
    property string webScopeName: ""
    property var _savedSearch: null
    property string _webEntered: ""   // a short word Enter asked the web about
    on_SavedSearchChanged: rebuildFilteredModel()
    // The listener's home country for the local chips: the timezone-derived
    // answer wins (main.qml's TZ_CC probe — the machine's zone says where it
    // SITS), the locale territory fills in until it lands. The locale alone
    // claimed United States to a listener under Europe/Helsinki, because
    // en_US.UTF-8 is simply the default LANG.
    readonly property string webHomeCc: {
        if (root.homeCountryCode !== "") return root.homeCountryCode
        // The territory is the LAST two-letter part: plain "fi_FI" has it
        // second, script-tagged locales ("sr_Cyrl_RS") third.
        var parts = Qt.locale().name.split("_")
        for (var i = parts.length - 1; i >= 1; i--)
            if (/^[A-Z]{2}$/.test(parts[i])) return parts[i]
        return ""
    }
    readonly property string webHomeName: SearchLogic.countryDisplayName(webHomeCc, Qt.locale().name)
    // The last query as TYPED (with its "in <country>" tail) — what the
    // history should remember whichever pass ends up succeeding.
    property string _webLastTyped: ""
    // Rows the list will show — "Show more" raises it page by page.
    property int webResultCap: 30
    // The most rows the list shows, where "Show more" stops for good: a result
    // this deep is noise, and every page still knocks on up to thirty stream hosts.
    readonly property int webResultCapMax: 300
    // The last query string sent, offset-free — "Show more" re-issues it.
    property string _webLastQs: ""
    // Rows the last parsed directory page carried, and the raw rows the last
    // append walked before the cap cut it off: how far into the SOURCE list
    // it got. Appended rows undercount that (dedup), the whole parsed page
    // overcounts it (the cap break).
    property int _webLastParsed: 0
    property int _webLastConsumed: 0
    // Where "Show more" stands in the list it pages, { at, more }: counted in
    // the directory's own rows, never in what the dedup left of them.
    property var _webPage: SearchLogic.pageAfter()
    // The listener's own stations this text's answers held. The results leave
    // them out as already saved, so the list shows them whatever their names
    // say (ReorderLogic.buildFilteredRows).
    property var _webHeld: []
    on_WebHeldChanged: rebuildFilteredModel()
    // The typed string whose derived country scope the user released with
    // the chip's ✕ — a mode or order chip re-running the same text must
    // not pin that scope right back. Any new text clears it: new intent.
    property string _webScopeReleasedFor: ""
    // Recent successful searches, newest first, persisted in the config.
    property var webHistory: []

    StationAvailability {
        id: stationChecks
        model: webResultsModel
        timerOwner: root
        makeRequest: root.headerRequest
        addressRole: "url"
        fallbackRole: "rawUrl"
        active: fullRepresentation._directoryVisible
    }

    function _probeKick(seq) {
        if (seq === fullRepresentation._webSearchSeq) stationChecks.check()
    }

    // Two stations can share a stream. Only the failed preview sinks.
    function _webSetAlive(url, verdict) {
        SearchLogic.markAlive(webResultsModel, [{ "url": url, "v": verdict }], root._previewUuid)
    }

    // Rows the probe condemned stay below the living (SearchLogic.sinkDead).
    // Re-run after every page append too, or the fresh page's live rows
    // would land underneath yesterday's dead.
    function _webSinkDead() {
        SearchLogic.sinkDead(webResultsModel)
    }

    // Every search road ends here. A directory that answered but left the
    // list empty gets one more question: a genre inside a place ("techno
    // berlin"), a glued number spelled apart ("raadio2" as "raadio 2"), then
    // the stems for an inflection ("Elmari" hunting "Elmar") or for every hit
    // already sitting in the user's own list.
    function _webFinish(q, seq, tail, gotAnswer, askedInCountry) {
        if (seq !== fullRepresentation._webSearchSeq) return
        if (gotAnswer && fullRepresentation._webAudio && fullRepresentation._webPage.more
                && !webResultsModel.count && !fullRepresentation._webHeld.length) {
            fullRepresentation.webSearching = false
            Qt.callLater(() => { if (seq === fullRepresentation._webSearchSeq) loadMoreWeb() })
            return
        }
        var stems = SearchLogic.spellings(q).concat(SearchLogic.stems(q))
        // A name typed with its country ("retro fm eesti") has a second reading,
        // the name inside the country. Once per search, and only without a fence.
        var inCc = (askedInCountry || tail.indexOf("&countrycode=") !== -1)
                   ? null : SearchLogic.nameInCountry(q, _countryCodeOf)
        // A saved station can match the country even when the directory has no record for it.
        const saved = Math.max(fullRepresentation._webHeld.length,
                               fullRepresentation._savedSearch?.country ? filteredStationsModel.count : 0)
        var next = SearchLogic.emptyNext({
            count: webResultsModel.count, own: saved, gotAnswer: gotAnswer,
            mode: fullRepresentation.webSearchMode,
            inheritedScope: fullRepresentation._webScopeInherited, bareScope: fullRepresentation._webScopeBare,
            inCountry: inCc !== null, countryQuery: _countryCodeOf(q) !== "", stemCount: stems.length })
        if (next === "incountry") {
            // The word pass froze the cap at what it found, and this answer
            // needs the page: it goes in under the row or two already there.
            fullRepresentation.webResultCap = 30
            var inQs = "/json/stations/search?name=" + encodeURIComponent(inCc.text) + "&countrycode=" + inCc.cc
            var had = webResultsModel.count
            root._rbFetch(inQs + tail, 4000, function(xhr) {
                if (seq !== fullRepresentation._webSearchSeq) return
                _webAppendResults(xhr)
                if (webResultsModel.count > had) {
                    _webRememberQuery(fullRepresentation._webLastTyped || q)
                    _webMark(0, inQs + tail)
                    _probeKick(seq)
                }
                // Still empty goes on to the stems; dead mirrors over an empty list say so.
                _webFinish(q, seq, tail, xhr !== null || webResultsModel.count > 0, true)
            })
            return
        }
        if (next === "unscope" || next === "astyped") {
            // The fence found nothing inside it: an earlier search's chip, or
            // ("astyped") a guess read out of the text itself, "new jersey" as
            // "new" in Jersey. The chip goes and the text runs again without it.
            fullRepresentation.webScopeCc = ""
            fullRepresentation.webScopeName = ""
            runWebSearch(root.searchFilter, false, next === "astyped")
            return
        }
        if (next === "stems") {
            // The word pass froze the cap at count+1, being a pass with no
            // next page of its own. With ZERO rows found that freeze is 1,
            // and the stem retry about to run would append exactly one
            // row and stop: 'raadio elmari' showed a single result
            // where the directory had thirty. An empty pass has nothing
            // to protect — the stems start with the full page again.
            fullRepresentation.webResultCap = 30
            // Asked only now that the cap is back: under the word pass's
            // freeze the seventeen Berlin techno stations showed as one.
            var gp = SearchLogic.genrePlace(q)
            if (gp !== null) {
                var gpQs = "/json/stations/search?tag=" + encodeURIComponent(gp.tag)
                           + "&state=" + encodeURIComponent(gp.state)
                root._rbFetch(gpQs + tail, 4000, function(xhr) {
                    if (seq !== fullRepresentation._webSearchSeq) return
                    _webAppendResults(xhr)
                    if (webResultsModel.count > 0) {
                        _webRememberQuery(fullRepresentation._webLastTyped || q)
                        _webMark(0, gpQs + tail)
                        _probeKick(seq)
                    }
                    // No mirror answered at all: the stems would only walk the
                    // same dead chain. An empty answer goes on to them.
                    if (webResultsModel.count > 0 || xhr === null) {
                        fullRepresentation.webSearchFailed = webResultsModel.count === 0
                        fullRepresentation.webSearching = false
                        return
                    }
                    _webStemChain(q, stems, 0, seq, tail)
                })
                return
            }
            _webStemChain(q, stems, 0, seq, tail)
            return
        }
        fullRepresentation.webSearchFailed = !gotAnswer
        fullRepresentation.webSearching = false
    }

    function _webStemChain(q, stems, idx, seq, tail) {
        if (seq !== fullRepresentation._webSearchSeq) return
        if (idx >= stems.length) {
            fullRepresentation.webSearchFailed = false
            fullRepresentation.webSearching = false
            return
        }
        // A shaved stem can itself be an exact country key — "Soomet"/"Soomee"
        // stem to "Soome", which means Finland, not a station name. Route it
        // the way the full query would have gone — UNLESS the tail already
        // carries a country scope: two countrycode params in one request
        // contradict each other, and inside a scope the country role is
        // taken, so the stem stays a name.
        var stem = stems[idx]
        var cc = tail.indexOf("&countrycode=") !== -1 ? "" : _countryCodeOf(stem)
        var qs = cc !== "" ? "/json/stations/search?countrycode=" + cc
                           : "/json/stations/search?name=" + encodeURIComponent(stem)
        root._rbFetch(qs + tail, 4000, function(xhr) {
            if (seq !== fullRepresentation._webSearchSeq) return
            _webAppendResults(xhr)
            if (webResultsModel.count > 0) {
                _webRememberQuery(fullRepresentation._webLastTyped || q)
                if (cc === "" && !SearchLogic.asksBitrate(tail)) _webBoostRelevance(stem)
                // "Show more" must page the query that actually filled the
                // list, not the original name query that returned nothing —
                // and from the position this answer really consumed, or the
                // rows the dedup ate would push the offset past unseen ones.
                _webMark(0, qs + tail)
                _probeKick(seq)
                fullRepresentation.webSearchFailed = false
                fullRepresentation.webSearching = false
                return
            }
            // Every mirror died under this stem — the next stem would only
            // re-walk the same dead chain, ~12 s of spinner a rung, and the
            // exhaustion line would then claim "no results" about a network
            // that never answered. Say what actually happened instead.
            if (xhr === null) {
                fullRepresentation.webSearchFailed = webResultsModel.count === 0
                fullRepresentation.webSearching = false
                return
            }
            _webStemChain(q, stems, idx + 1, seq, tail)
        })
    }

    // Stable two-pass float: exact (fold-blind) name matches keep their
    // vote order among themselves and rise first, then prefix matches —
    // the directory only ranks by fame, and fame buries the exact station
    // the user just typed out in full. Never under the Bitrate chip: measured
    // on name=nova, it lifted nine "Nova ..." rows at 256 and under over two at 320.
    function _webBoostRelevance(q) {
        var target = 0
        for (var cls = 0; cls <= 1; cls++)
            for (var i = target; i < webResultsModel.count; i++) {
                if (SearchLogic.relevance(webResultsModel.get(i).name, q) !== cls)
                    continue
                if (i > target)
                    webResultsModel.move(i, target, 1)
                target++
            }
    }

    // The hand-written country words live in SearchLogic.js, under tests:
    // the Estonian names, and the everyday ones the directory files under
    // something longer ("united states", "england", "south korea").
    readonly property var _countryMap: SearchLogic.countryAliases()

    // The map re-keyed through the same fold every name comparison uses:
    // the table spells "türgi" and "šveits", but a searcher without the
    // accents on their keyboard types "turgi" — and everywhere else in the
    // search that already finds them.
    readonly property var _countryMapFolded: {
        var m = Object.create(null)
        for (var k in _countryMap) m[SearchLogic.fold(k)] = _countryMap[k]
        return m
    }

    // The directory's own country list, folded name → code, fetched once
    // per session the first time a search runs. The hand map above stays
    // the first word (it carries the Estonian names the directory has
    // never heard of); this map is the other 200-odd countries — before
    // it, "salsa in mexico" scoped nothing because mexico was simply not
    // in the hand-written thirty.
    property var _countryMapApiFolded: SearchLogic.countryMapFromApi([])
    property bool _webScopeInherited: false
    property bool _webScopeBare: false
    property bool _countryListAsked: false

    function _ensureCountryList() {
        if (fullRepresentation._countryListAsked) return
        fullRepresentation._countryListAsked = true
        root._rbFetch("/json/countries", 5000, function(xhr) {
            if (!xhr || xhr.status !== 200) {
                // One honest retry on the NEXT search — a mirror hiccup at
                // the first keystroke must not cost the whole session its
                // country vocabulary.
                fullRepresentation._countryListAsked = false
                return
            }
            // The search that asked for the list went out without it. If the
            // list reads the text in the field another way ("portugal" as a
            // country) and nothing newer is being typed, that search runs again.
            var key = () => SearchLogic.readingKey(root.searchFilter, fullRepresentation.webSearchMode, _countryCodeOf)
            var was = key()
            try {
                fullRepresentation._countryMapApiFolded =
                    SearchLogic.countryMapFromApi(JSON.parse(xhr.responseText))
            } catch (e) {
                // A 200 with a broken body retries like a failed fetch.
                fullRepresentation._countryListAsked = false
                console.log("[ARP] country list parse: " + e)
            }
            if (!webSearchDebounce.running && key() !== was) runWebSearch(root.searchFilter)
            else if (fullRepresentation._savedSearch?.country) rebuildFilteredModel()
        })
    }

    // The hand-written words first, then the directory's list. Only a map's
    // own entry is a country (SearchLogic.countryCode): "constructor" is not.
    function _countryCodeOf(q) {
        return SearchLogic.countryCode(q, _countryMapFolded, fullRepresentation._countryMapApiFolded)
    }

    // Open-and-type: a printable key anywhere in the lists lands in the
    // search field, cursor at the end — the field itself is one focus jump
    // away and nobody should have to know that. Modifier chords (Ctrl+Up
    // reorder, Ctrl+Return star) pass through untouched.
    function typeToSearch(event) {
        var ch = ViewLogic.typedChar(listPage.searchShown,
                                     event.modifiers & (Qt.ControlModifier | Qt.AltModifier), event.text)
        if (ch === "") return false
        filterField.forceActiveFocus()
        filterField.text = filterField.text + ch
        filterField.cursorPosition = filterField.text.length
        return true
    }

    // Similar stations are a search, never an automatic replacement.
    function findSimilarStations() {
        const issue = root.care.problem
        const query = issue?.query
        if (!query || !root.answerStationProblem(false)) return
        fullRepresentation.webScopeCc = ""
        fullRepresentation.webScopeName = ""
        fullRepresentation.webSearchMode = "all"
        listPage.recoverySearch = true
        listPage.unavailableUrl = issue.url || ""
        filterField.text = query
        if (listPage.searchShown) {
            filterField.forceActiveFocus()
            filterField.selectAll()
        }
        fullRepresentation.runWebSearch(query)
        stationView.positionViewAtBeginning()
    }

    function useDirectory(extra) {
        fullRepresentation.extraDirectories = extra && fullRepresentation.directoriesAvailable
        if (fullRepresentation.extraDirectories && fullRepresentation.webSearchMode === "language") fullRepresentation.webSearchMode = "all"
        runWebSearch(root.searchFilter)
    }

    // Both the saved list and the directory use the same country and the same remaining words.
    function _readStationQuery(typed, releaseScope, plain) {
        const audio = SearchLogic.audioQuery(typed, _countryCodeOf)
        const q = audio ? audio.text : typed
        const mode = fullRepresentation.webSearchMode
        const read = SearchLogic.reading(q, mode, _countryCodeOf, plain)
        const ccActive = read.cc !== "" && (mode === "all" || mode === "country")
        const scoped = read.scoped
        const released = releaseScope || (scoped !== null && fullRepresentation._webScopeReleasedFor === typed)
        const scopeCc = SearchLogic.scopeFor({
            released: released, textCc: scoped ? scoped.cc : "",
            countryRole: ccActive || mode === "country", pinnedCc: fullRepresentation.webScopeCc,
            railShown: Plasmoid.configuration.showDiscoveryRow !== false })
        return {typed: typed, audio: audio, read: read, ccActive: ccActive, released: released, scopeCc: scopeCc,
                country: ccActive ? read.cc : scopeCc, text: ccActive ? "" : (scoped ? scoped.text : q)}
    }

    function runWebSearch(q, releaseScope, plain) {
        const typed = (q || "").trim()
        const search = _readStationQuery(typed, releaseScope, plain)
        fullRepresentation._webAudio = search.audio
        fullRepresentation._webFlacPage = ""
        fullRepresentation._directorySpec = null
        fullRepresentation.directoryPartial = false
        q = fullRepresentation._webAudio ? fullRepresentation._webAudio.text : typed
        // Fetch the country vocabulary only when someone searches.
        if (typed !== "") _ensureCountryList()
        // A chip runs the pending search immediately.
        webSearchDebounce.stop()
        webResultsModel.clear()
        fullRepresentation._webPage = SearchLogic.pageAfter()
        fullRepresentation._webHeld = []
        const seq = ++fullRepresentation._webSearchSeq
        fullRepresentation.webSearchFailed = false
        // A plain retry drops a country guessed from the text.
        const read = search.read
        // Short queries are noise — EXCEPT exact country-map keys ("uk").
        const cc = read.cc, scoped = read.scoped
        if (q.length < 3 && cc === "" && SearchLogic.decadeTag(q) === "" && !fullRepresentation._webAudio
            && !SearchLogic.shortWordGoes(q, typed === fullRepresentation._webEntered)) {
            fullRepresentation._savedSearch = null
            fullRepresentation.webSearching = false
            return
        }
        fullRepresentation.webSearching = true
        fullRepresentation.webResultCap = 30
        // A dismissed country chip stays dismissed when an order or mode
        // change reruns the same text. Typing a new query releases the mark.
        if (releaseScope && scoped)
            fullRepresentation._webScopeReleasedFor = typed
        const released = search.released
        // History replays the original country and audio filters. Dismissing
        // the country must not create a history entry that pins it again.
        const qTyped = (released && scoped) ? (fullRepresentation._webAudio ? "" : scoped.text) : typed
        fullRepresentation._webLastTyped = qTyped
        // In genre and language mode a country word belongs to that field.
        const mode = fullRepresentation.webSearchMode
        const ccActive = search.ccActive
        if (scoped) {
            if (!released) {
                fullRepresentation.webScopeCc = scoped.cc
                fullRepresentation.webScopeName = scoped.country
            }
            q = scoped.text
        } else if (ccActive || mode === "country") {
            // The country being searched replaces the previous country's chip.
            fullRepresentation.webScopeCc = ""
            fullRepresentation.webScopeName = ""
        }
        const scopeCc = search.scopeCc
        fullRepresentation._savedSearch = search
        // Inherited = the fence came from the chip, not from this text.
        fullRepresentation._webScopeInherited = scopeCc !== "" && scoped === null
        fullRepresentation._webScopeBare = scopeCc !== "" && read.bareScope
        if (fullRepresentation.extraDirectories) {
            fullRepresentation._directorySpec = {
                query: search.text, mode: mode, country: search.country,
                audio: fullRepresentation._webAudio,
                order: fullRepresentation.webSearchOrder === "bitrate" ? "bitrate" : "relevance"
            }
            fullRepresentation._webLastQs = ""
            _directoryPage(seq, 0)
            return
        }
        const ccTail = scopeCc !== "" ? "&countrycode=" + scopeCc : ""
        const stationName = mode === "all" && !cc ? q : ""
        const tail = ccTail + SearchLogic.audioParams(fullRepresentation._webAudio, stationName ? scopeCc : "", stationName) + "&hidebroken=true&order=" + fullRepresentation.webSearchOrder
                     + "&reverse=true&limit=50"
        // What is left once the country is out, read as tags: "rock 80" is
        // two of them, and no station carries the single tag "rock 80".
        const facet = (mode === "all" || mode === "genre")
                      ? SearchLogic.facetQuery(q, function() { return "" }) : null
        const tagQs = "/json/stations/search?" + (facet !== null
                      ? "tagList=" + facet.tags.map(encodeURIComponent).join(",")
                      : "tag=" + encodeURIComponent(q.toLowerCase()))
        // A genre word alone ("rock", "80s") asks for the genre: of the name
        // answer only the stations NAMED after it lead, the tag list follows.
        const lead = (mode === "all" && cc === "") ? SearchLogic.leadRows(q) : null
        // Inside a guessed fence the rows that hold every typed word go first ("bbc wales").
        const own = (mode === "all" && lead === null && fullRepresentation._webScopeBare) ? SearchLogic.fenceLead(qTyped) : null
        var qs
        if (mode === "genre")
            qs = tagQs
        else if (mode === "language")
            qs = "/json/stations/search?language=" + encodeURIComponent(q.toLowerCase())
        else if (mode === "country" || cc !== "")
            // The name fallback goes out capitalized: the directory's
            // country filter is a case-sensitive substring (measured —
            // country=mexico answers nothing, country=Mexico plenty).
            qs = cc !== "" ? "/json/stations/search?countrycode=" + cc
                           : "/json/stations/search?country="
                             + encodeURIComponent(SearchLogic.countryQueryForm(q))
        else
            qs = "/json/stations/search?name=" + encodeURIComponent(q)
        const firstQs = qs + tail
        // Some FLAC stations are filed as Ogg. Page those named streams
        // after the dedicated codec list, starting at their own offset.
        if (q === "" && fullRepresentation._webAudio && tail.includes("&codec=FLAC&")) {
            fullRepresentation._webFlacPage = "/json/stations/search?name=FLAC" + tail.replace("&codec=FLAC&", "&codec=OGG&")
        }
        fullRepresentation._webLastQs = firstQs
        // Mirror failover lives in main.qml's _rbFetch — the same chain every
        // other radio-browser call uses.
        root._rbFetch(firstQs, 4000, function(xhr) {
            if (seq !== fullRepresentation._webSearchSeq) return // stale request
            var gotAnswer = _webAppendResults(xhr, lead || own)
            // The rest of that answer follows its leads at once, and "Show more" goes on where the last walk stopped.
            if (gotAnswer && own) _webAppendResults(xhr)
            if (gotAnswer) _webMark(0)
            if (gotAnswer && (webResultsModel.count > 0 || fullRepresentation._webHeld.length > 0))
                _webRememberQuery(qTyped)
            if (gotAnswer && mode === "all" && cc === "" && !SearchLogic.asksBitrate(tail))
                _webBoostRelevance(q)
            _probeKick(seq)
            if (fullRepresentation._webAudio && q === "") {
                _webFinish(q, seq, tail, gotAnswer)
                return
            }
            // Genre pass: a short query is as likely a genre as a name — the
            // search field itself suggests "jazz". Tag matches fill in after
            // the name matches, deduped, same 30-row cap; under a genre word
            // the name matches were only the leads and this pass IS the list.
            // Up to three words, because tags are multiword ("smooth jazz" is
            // a real tag with real stations — measured). A scoped query ("70s
            // in UK") takes the pass at any length: there the genre is the point.
            if (gotAnswer && mode === "all" && cc === ""
                && webResultsModel.count < fullRepresentation.webResultCap
                && (SearchLogic.words(q).length <= 3 || scoped !== null || scopeCc !== ""
                    || facet !== null)) {
                root._rbFetch(tagQs + tail, 4000, function(xhr2) {
                    if (seq !== fullRepresentation._webSearchSeq) return
                    // The tag answer's own place, read before the name rows the lead filter
                    // held back come in below the genre's own and leave their walk's numbers.
                    var tagOk = _webAppendResults(xhr2), tagRows = fullRepresentation._webLastParsed
                    var tagPage = SearchLogic.pageAfter(tagQs + tail, 0, tagRows, fullRepresentation._webLastConsumed)
                    if (lead && _webAppendResults(xhr)) _webMark(0)
                    // Which of the two lists "Show more" pages is read from the two answers,
                    // not from the rows the dedup left of them (SearchLogic.tagListPaged).
                    if (tagOk && SearchLogic.tagListPaged(lead !== null, fullRepresentation._webPage.more, tagRows, tagPage.more))
                        _webMark(0, tagQs + tail, tagPage)
                    // "jazz" can be a genre with zero NAME matches — a query
                    // that only produced tag hits is still a successful
                    // query, and history exists for successful queries.
                    if (webResultsModel.count > 0)
                        _webRememberQuery(qTyped)
                    _probeKick(seq)
                    // A scoped multiword query that the tag reading didn't
                    // satisfy still deserves the word pass — "nova radio in
                    // uk" must find Radio Nova inside GB like it would
                    // outside. Returning here without it lost that.
                    // gotAnswer is earned, not assumed: a tag pass whose
                    // mirrors all died, over an empty list, is a network
                    // failure and must say so — rows on screen out-vote it.
                    if (!_webWordPass(q, qTyped, seq, tail))
                        _webFinish(q, seq, tail,
                                   xhr2 !== null || webResultsModel.count > 0)
                })
                return
            }
            if (gotAnswer && mode === "all" && cc === ""
                && _webWordPass(q, qTyped, seq, tail))
                return
            _webFinish(q, seq, tail, gotAnswer)
        })
    }

    // Word pass: the directory only ever matches SUBSTRINGS — "nova radio"
    // never finds "Radio Nova". Ask it for one word alone, the longest that
    // is no station word (SearchLogic.askWord), and keep the rows containing
    // every word, any order, fold-blind ("jarvi" finds "Järviradio"). Fires
    // only for multiword queries with room left; returns whether it took over.
    function _webWordPass(q, qTyped, seq, tail) {
        if (webResultsModel.count >= fullRepresentation.webResultCap) return false
        const ws = SearchLogic.words(q)
        if (ws.length < 2) return false
        // "Show more" can't re-run a client-side word filter, and the
        // one-word query alone would page in unrelated stations — so the
        // word pass is a one-shot: it never becomes the list that is paged,
        // and the cap freezes at what it found.
        root._rbFetch("/json/stations/search?name="
                      + encodeURIComponent(SearchLogic.askWord(q)) + tail,
                      4000, function(xhr2) {
            if (seq !== fullRepresentation._webSearchSeq) return
            _webAppendResults(xhr2, function(r) {
                return SearchLogic.matchesAllWords((r.name || "").toString(), ws)
            })
            if (webResultsModel.count > 0)
                _webRememberQuery(qTyped)
            // This pass has no honest next page to offer and marks none:
            // "Show more" goes by the name or tag list marked before it.
            fullRepresentation.webResultCap = webResultsModel.count + 1
            _probeKick(seq)
            // Same honesty as the tag pass: dead mirrors over an empty
            // list are a network answer, not "no results".
            _webFinish(q, seq, tail, xhr2 !== null || webResultsModel.count > 0)
        })
        return true
    }

    function _beginDiscovery() {
        fullRepresentation._savedSearch = null
        fullRepresentation._directorySpec = null
        fullRepresentation.directoryPartial = false
        fullRepresentation._webAudio = null
        fullRepresentation._webFlacPage = ""
        // A pending text search would otherwise replace the selected list.
        webSearchDebounce.stop()
        webResultsModel.clear()
        const seq = ++fullRepresentation._webSearchSeq
        fullRepresentation.webSearchFailed = false
        fullRepresentation.webResultCap = 30
        fullRepresentation._webPage = SearchLogic.pageAfter()
        fullRepresentation.webSearching = true
        return seq
    }

    function runWebTrending() {
        const seq = _beginDiscovery()
        // Trending is deliberately GLOBAL — release the country chip so it
        // can't sit over a worldwide list claiming the results are local.
        fullRepresentation.webScopeCc = ""
        fullRepresentation.webScopeName = ""
        const qs = "/json/stations/search?hidebroken=true&order=clicktrend&reverse=true&limit=50"
        fullRepresentation._webLastQs = qs
        // With the field empty every saved station is on the list and the
        // answer goes in under them: seven seconds after the tap the screen
        // still showed only the saved list (2026-09-23). Both rails go to it.
        ViewLogic.revealFooter(stationView)
        root._rbFetch(qs, 4000, function(xhr) {
            if (seq !== fullRepresentation._webSearchSeq) return
            fullRepresentation.webSearchFailed = !_webAppendResults(xhr)
            if (!fullRepresentation.webSearchFailed) _webMark(0)
            _probeKick(seq)
            fullRepresentation.webSearching = false
            ViewLogic.revealFooter(stationView)
        })
    }

    // One country's best stations — the road the scope chip and the home
    // shortcut share. Pins the chip so follow-up typed queries stay inside
    // the country until its ✕ releases them. It hands back a LIST and starts
    // nothing: every sound in this widget comes from a row the listener
    // pointed at.
    function runWebCountry(cc, label) {
        // Every caller hands a code from a validated source, but the URL is
        // built here — so the gate lives here too.
        cc = String(cc || "").toUpperCase()
        if (!/^[A-Z]{2}$/.test(cc)) return
        const seq = _beginDiscovery()
        fullRepresentation.webScopeCc = cc
        // The label reaches a styled-text-capable sink (the chip button) —
        // plain characters only.
        fullRepresentation.webScopeName = SearchLogic.cleanLabel(label || cc) || cc
        // Always the country's TOP list: this road wears a "Popular in X"
        // label, but it used to inherit whatever order chip the last typed
        // search left behind — a Bitrate leftover quietly turned "popular"
        // into "loudest encoder wins".
        const qs = "/json/stations/search?countrycode=" + cc
                   + "&hidebroken=true&order=votes&reverse=true&limit=50"
        fullRepresentation._webLastQs = qs
        ViewLogic.revealFooter(stationView)
        root._rbFetch(qs, 4000, function(xhr) {
            if (seq !== fullRepresentation._webSearchSeq) return
            fullRepresentation.webSearchFailed = !_webAppendResults(xhr)
            if (!fullRepresentation.webSearchFailed) _webMark(0)
            _probeKick(seq)
            fullRepresentation.webSearching = false
            ViewLogic.revealFooter(stationView)
        })
    }

    // The directory's biggest genre tags, for the idle rail's chips. Never
    // more than eight: the rail must not push the station list below the fold.
    // A late chip pushes every row down, so a new answer waits until nobody can
    // see that: the popup shut, a new search, or a list with no rows.
    property var _rbTags: []
    function _showGenres() { fullRepresentation._rbTags = SearchLogic.savedGenres(Plasmoid.configuration.searchGenres) }
    function _webFetchTags() {
        root._rbFetch("/json/tags?order=stationcount&reverse=true&limit=120&hidebroken=true",
                      5000, function(xhr) {
            var out = xhr?.status === 200 ? SearchLogic.topGenres(xhr.responseText) : []
            if (out.length) Plasmoid.configuration.searchGenres = JSON.stringify(out)
            if (!root.faceShown || stationView.count + webResultsModel.count === 0) fullRepresentation._showGenres()
        })
    }

    // The answer just walked is the list "Show more" pages, asked from row
    // `from`, and qs its query where another list was paged until now.
    // SearchLogic.pageAfter says where its next page starts and whether the
    // directory may hold one; page is that answer where it was read earlier.
    function _webMark(from, qs, page) {
        if (qs) fullRepresentation._webLastQs = qs
        fullRepresentation._webPage = page || SearchLogic.pageAfter(fullRepresentation._webLastQs, from, fullRepresentation._webLastParsed, fullRepresentation._webLastConsumed)
        if (!fullRepresentation._webPage.more && fullRepresentation._webFlacPage) {
            fullRepresentation._webLastQs = fullRepresentation._webFlacPage
            fullRepresentation._webFlacPage = ""
            fullRepresentation._webPage = {at: 0, more: true}
        }
    }

    // The next page of whatever is showing — same query, same generation.
    function loadMoreWeb(userAction) {
        if (fullRepresentation._directorySpec && !fullRepresentation.webSearching
                && SearchLogic.pageOpen(fullRepresentation._webPage, webResultsModel.count, fullRepresentation.webResultCapMax)) {
            fullRepresentation.webResultCap = Math.min(fullRepresentation.webResultCapMax, webResultsModel.count + 30)
            _directoryPage(fullRepresentation._webSearchSeq, fullRepresentation._webPage.at,
                           userAction === true && fullRepresentation.webSearchFailed)
            return
        }
        if (fullRepresentation._webLastQs === "" || fullRepresentation.webSearching) return
        if (!SearchLogic.pageOpen(fullRepresentation._webPage, webResultsModel.count, fullRepresentation.webResultCapMax)) return
        const seq = fullRepresentation._webSearchSeq
        const from = fullRepresentation._webPage.at
        // Thirty more than are on screen: rows an earlier page lost to the
        // dedup do not come off this one.
        fullRepresentation.webResultCap = Math.min(fullRepresentation.webResultCapMax, webResultsModel.count + 30)
        fullRepresentation.webSearching = true
        root._rbFetch(fullRepresentation._webLastQs + "&offset=" + from, 4000, function(xhr) {
            if (seq !== fullRepresentation._webSearchSeq) return
            var firstAudioMatch = fullRepresentation._webAudio && !webResultsModel.count && !fullRepresentation._webHeld.length
            // A failed page gives the cap back and leaves the place alone:
            // the button returns and asks for that same page again.
            if (!_webAppendResults(xhr)) {
                fullRepresentation.webResultCap = Math.max(30, fullRepresentation.webResultCap - 30)
                // The button coming back is not enough: without a word the
                // screen is identical to before the click and the dead page
                // reads as "there is no more". The failure notice under the
                // list says what happened; the next successful page clears it.
                fullRepresentation.webSearchFailed = true
            } else {
                fullRepresentation.webSearchFailed = false
                if (firstAudioMatch && (webResultsModel.count || fullRepresentation._webHeld.length))
                    _webRememberQuery(fullRepresentation._webLastTyped)
                // The fresh page appends after previously sunk dead rows —
                // re-sink so the living stay on top.
                _webSinkDead()
                // The next page starts behind the last row this walk passed,
                // shown or dropped: a page the dedup ate, whole or in part, is
                // asked PAST, and a short or an empty one ends the list.
                _webMark(from)
            }
            _probeKick(seq)
            fullRepresentation.webSearching = false
        })
    }

    function _directoryPage(seq, from, retryFailed) {
        fullRepresentation.webSearching = true
        const room = fullRepresentation.webResultCap - webResultsModel.count
        extraDirectory.request(fullRepresentation._directorySpec, from, room, function(reply) {
            if (seq !== fullRepresentation._webSearchSeq) return
            fullRepresentation.webSearching = false
            fullRepresentation.webSearchFailed = reply.error
            fullRepresentation.directoryPartial = reply.partial
            if (reply.error) {
                fullRepresentation._webPage = {at: from, more: true}
                return
            }
            _webAppendResults({status: 200, responseText: JSON.stringify(reply.rows)})
            _webSinkDead()
            _probeKick(seq)
            fullRepresentation._webPage = {at: from + reply.rows.length, more: reply.more}
            if (webResultsModel.count || fullRepresentation._webHeld.length)
                _webRememberQuery(fullRepresentation._webLastTyped)
        }, retryFailed === true)
    }

    function _webRememberQuery(q) {
        if (q.length < 3) return
        var ql = q.toLowerCase()
        // Prefix-collapse must stay inside one scope: "jazz" half-typed on
        // the way to "jazz in uk" is the same search, but a plain "jazz"
        // typed LATER is a different one and must not eat the scoped chip.
        var scopeOf = function(s) {
            var p = SearchLogic.scopedQuery(s, _countryCodeOf)
                    || SearchLogic.facetQuery(s, _countryCodeOf)
            return p ? p.cc : ""
        }
        var qScope = scopeOf(q)
        var h = fullRepresentation.webHistory.filter(function(e) {
            var el = e.toLowerCase()
            // A stored entry that is a prefix of the new query is the same
            // search half-typed (the debounce saved "eston" on the way to
            // "estonia", "jazz" on the way to "jazz in uk") — it collapses
            // into the finished one unconditionally. The OTHER direction is
            // scope-guarded: typing backwards must not respawn fragments,
            // but a plain "jazz" typed later is a different search from a
            // stored "jazz in uk" and must not eat its chip.
            if (el === ql) return false
            if (ql.indexOf(el) === 0) return false
            if (el.indexOf(ql) === 0) return scopeOf(e) !== qScope
            return true
        })
        h.unshift(q)
        fullRepresentation.webHistory = h.slice(0, 8)
        Plasmoid.configuration.searchHistory = JSON.stringify(fullRepresentation.webHistory)
    }

    function _webForgetQuery(q) {
        fullRepresentation.webHistory = fullRepresentation.webHistory.filter(
            function(e) { return e !== q })
        Plasmoid.configuration.searchHistory = JSON.stringify(fullRepresentation.webHistory)
    }

    function _webClearHistory() {
        fullRepresentation.webHistory = []
        Plasmoid.configuration.searchHistory = "[]"
    }

    // Appends one directory answer to the results model (deduped against the
    // user's list AND rows already shown). Returns true when the answer was
    // usable — null/non-200 means the whole mirror chain failed. keepRow,
    // when given, decides per directory row (the word pass keeps only names
    // containing every query word).
    function _webAppendResults(xhr, keepRow) {
        if (!xhr || xhr.status !== 200) return false
        try {
            // Asked by bitrate, the rows this page will show are first put in
            // the honest number's order (SearchLogic.pageOrder has the measurement).
            const results = SearchLogic.pageOrder(JSON.parse(xhr.responseText) || [], fullRepresentation._webLastQs,
                                                  fullRepresentation.webResultCap - webResultsModel.count).map(SearchLogic.stationRendition)
            fullRepresentation._webLastParsed = results.length
            // The listener's own rows, for SearchLogic.knownStation: a station
            // is known by its address, by where a heal moved it from and by its
            // directory uuid. named takes the ones this answer holds.
            const saved = [], named = fullRepresentation._webHeld.slice()
            for (var i = 0; i < stationsModel.count; i++) saved.push(stationsModel.get(i))
            // Directory addresses are untrusted keys. Keep the entries for
            // each mount across pages, including their original playlists.
            const seen = Object.create(null)
            for (var j = 0; j < webResultsModel.count; j++) {
                const prior = webResultsModel.get(j)
                SearchLogic.firstStationResult(seen, prior.url, prior.rawUrl, prior.rbUuid, prior.name)
            }
            var consumed = 0
            for (const r of results) {
                if (webResultsModel.count >= fullRepresentation.webResultCap) break
                consumed++
                // One rotten row must not void a 200 answer with 29 good
                // rows — the API types these fields as strings, but the
                // mirrors are only semi-trusted and every read below
                // assumes string methods exist.
                try {
                if (!SearchLogic.audioMatches(r, fullRepresentation._webAudio) || (keepRow && !keepRow(r))) continue
                const u = (r.url_resolved || r.url || "").toString()
                // http(s) only — catalogue data is untrusted and these URLs
                // reach playMusic.source, the config and ffmpeg (same rule
                // as _favUrls in main.qml).
                if (!u || !/^https?:\/\//i.test(u)) continue
                const rawU = (r.url || "").toString()
                if (!SearchLogic.firstStationResult(seen, u, rawU, r.stationuuid, r.name)) continue
                if (SearchLogic.knownStation(saved, r, named)) continue
                // The favicon lands in an Image.source — through the same
                // gate every persisted favicon passes (scheme AND host), or
                // a crafted catalogue row would probe local files, or aim a
                // clickless GET at the listener's own LAN, behind the row.
                var fav = FaviconLogic.stationLogo(r.name, u, r.favicon)
                // Length caps: these strings reach the text shaper, the
                // accessibility layer and — after a ⭐ — the config file,
                // and a hostile mirror can put megabytes into one "name".
                webResultsModel.append({
                    "name": String(r.name || "").replace(/\s+/g, " ").trim().substring(0, 300) || u,
                    "url": u,
                    "rawUrl": (/^https?:\/\//i.test(rawU) && rawU !== u) ? rawU : "",
                    "favicon": fav,
                    "country": String(r.country || "").substring(0, 80),
                    // The ISO code rides along for the flag — countryFlag
                    // validates it, so a garbage catalogue value renders as
                    // nothing, never as a broken glyph pair.
                    "cc": String(r.countrycode || "").toUpperCase(),
                    "bitrate": SearchLogic.kbps(r.bitrate),
                    "rate": SearchLogic.soundRate(r),
                    "codec": String(r.codec || "").toUpperCase().substring(0, 16),
                    "votes": parseInt(r.votes) || 0,
                    "rbUuid": String(r.stationuuid || ""),
                    "alive": -1
                })
                } catch (rowErr) { continue }
            }
            if (named.length > fullRepresentation._webHeld.length) fullRepresentation._webHeld = named
            // Every pass lands here, and under Bitrate they are one list, not blocks.
            if (SearchLogic.asksBitrate(fullRepresentation._webLastQs)) SearchLogic.rateSort(webResultsModel)
            fullRepresentation._webLastConsumed = consumed
            return true
        } catch (e) {
            console.log("[ARP] webSearch parse: " + e)
            return false
        }
    }

    Timer {
        id: webSearchDebounce
        interval: 600
        repeat: false
        onTriggered: runWebSearch(root.searchFilter)
    }

    ListModel {
        id: webResultsModel
    }

    PlayerBackdrop {
        anchors.fill: parent
        plain: root._accentMode === 2
        motionAllowed: root.faceShown && !root.thrifty && fullRepresentation._streamActive
        streamActive: fullRepresentation._streamActive
        playingPage: root.view === 1
        accent: root.accent
        accentTeal: root.accentTeal
        artwork: Plasmoid.configuration.blurBackdrop && artImage.status === Image.Ready ? artImage.displaySource.toString() : ""
        largeDrawing: artImage.largeDrawing
    }

    PlasmaComponents3.SwipeView {
        id: swipeView; activeFocusOnTab: false // Tab goes to what is in it

        clip: true

        // Two-way sync with root.view — a declarative binding would break permanently
        // on the first user swipe (imperative currentIndex write).
        Component.onCompleted: currentIndex = root.view
        onCurrentIndexChanged: {
            if (root.view !== currentIndex) root.view = currentIndex
        }
        Connections {
            target: root
            function onViewChanged() {
                if (swipeView.currentIndex !== root.view) swipeView.currentIndex = root.view
            }
        }
        PageKeeper { pages: swipeView }

        // ── PAGE 1: station list ─────────────────────────────────────────
        ColumnLayout {
            id: listPage; enabled: ViewLogic.pageLive(listPage, swipeView) || stationView.dragActive
            spacing: 0
            readonly property bool simpleView: Plasmoid.configuration.simpleView === true
            property bool recoverySearch: false
            property string unavailableUrl: ""
            readonly property bool shortNotice: recovery.requested && height < Kirigami.Units.gridUnit * 13
            readonly property bool searchShown: recoverySearch || (!shortNotice && !simpleView && Plasmoid.configuration.showSearchRow !== false)

            StationRecovery {
                id: recovery
                Layout.fillWidth: true
                Layout.margins: Kirigami.Units.smallSpacing
                readonly property bool requested: root.care.index >= 0 && !root._casting && !root._alarmStandingOrder && !isPlaying()
                visible: requested
                station: root.care.problem?.name || ""
                detail: root.care.problem ? root.failureText(root.care.problem.reason) : ""
                canSearch: !!root.care.problem?.query
                onRetry: root.answerStationProblem(true)
                onKeep: root.answerStationProblem(false)
                onSimilar: fullRepresentation.findSimilarStations()
            }

            PlasmaComponents3.CheckBox {
                objectName: "simpleFavorites"
                // Removing the last star must still leave a way back to all stations.
                visible: listPage.simpleView && !listPage.shortNotice && (root.favoritesOnly || root.favoriteNames.length > 0)
                Layout.fillWidth: true
                Layout.topMargin: Kirigami.Units.smallSpacing
                Layout.bottomMargin: Kirigami.Units.smallSpacing
                Layout.leftMargin: Kirigami.Units.smallSpacing * 2
                Layout.rightMargin: Kirigami.Units.smallSpacing * 2
                text: i18n("Show only favorites")
                checked: root.favoritesOnly
                onClicked: root.favoritesOnly = !root.favoritesOnly
            }

            RowLayout {
                Layout.fillWidth: true
                Layout.topMargin: Kirigami.Units.smallSpacing
                Layout.leftMargin: Kirigami.Units.smallSpacing
                Layout.rightMargin: Kirigami.Units.smallSpacing
                spacing: Kirigami.Units.smallSpacing
                visible: listPage.searchShown
                enabled: visible
                Layout.preferredHeight: visible ? implicitHeight : 0

                PageSearchField {
                    id: filterField
                    Layout.fillWidth: true
                    autoAccept: true
                    inFront: root.view === 0
                    onTextEdited: {
                        if (!listPage.recoverySearch || !listPage.unavailableUrl) return
                        listPage.unavailableUrl = ""
                        if (!listPage.simpleView && Plasmoid.configuration.showSearchRow !== false)
                            listPage.recoverySearch = false
                        fullRepresentation.rebuildFilteredModel()
                    }
                    onTextChanged: {
                        if (!text) {
                            listPage.unavailableUrl = ""
                            listPage.recoverySearch = false
                        }
                        root.searchFilter = text
                    }
                    placeholderText: i18n("Search stations… (e.g. Finland, jazz, 320 kb/s)")
                    // Both Return AND the numpad Enter (same pattern as CircleButton)
                    // A query with no local matches used to dead-end here: the
                    // web rows were on screen and Enter did literally nothing —
                    // they are the results, land on them.
                    function jumpToList() {
                        if (stationView.count > 0) {
                            stationView.currentIndex = 0
                            stationView.forceActiveFocus()
                        } else if (stationView.webRows && stationView.webRows.count > 0) {
                            stationView.webRows.itemAt(0).forceActiveFocus()
                        }
                    }
                    // Shell-style recall: Up in an empty field brings the last
                    // search back — the history chips only render when the
                    // field is empty, so re-running one otherwise meant
                    // clearing the field first and losing the cursor. The walk
                    // runs over a SNAPSHOT: a recalled search that succeeds
                    // reorders webHistory underneath, and comparing against
                    // the live list went dead one step into the walk.
                    property var _histWalk: []
                    property int _histAt: -1
                    Keys.onUpPressed: (event) => {
                        if (text === "") {
                            _histWalk = fullRepresentation.webHistory.slice()
                            _histAt = 0
                        } else if (_histAt >= 0 && text === _histWalk[_histAt]) {
                            _histAt = Math.min(_histAt + 1, _histWalk.length - 1)
                        } else {
                            event.accepted = false
                            return
                        }
                        if (_histWalk.length === 0) { event.accepted = false; return }
                        text = _histWalk[_histAt]
                        cursorPosition = text.length
                    }
                    Keys.onDownPressed: jumpToList()
                    Keys.onReturnPressed: if (!ViewLogic.askShortWord(fullRepresentation, text, stationView)) jumpToList()
                    Keys.onEnterPressed: if (!ViewLogic.askShortWord(fullRepresentation, text, stationView)) jumpToList()
                }

                StationSearchControls {
                    directoriesAvailable: !listPage.simpleView && fullRepresentation.directoriesAvailable
                    extraDirectories: fullRepresentation.extraDirectories
                    songSearchAvailable: fullRepresentation.songSearchAvailable
                    onSelectDirectory: extra => fullRepresentation.useDirectory(extra)
                    onSearchSongs: songSearch.openFor(root.searchFilter)
                }
                CircleButton {
                    Layout.alignment: Qt.AlignVCenter
                    implicitWidth: Kirigami.Units.gridUnit * 2.4
                    implicitHeight: implicitWidth
                    iconName: root.favoritesOnly ? "favorite" : "non-starred-symbolic"
                    iconScale: 0.55
                    checkable: true
                    checked: root.favoritesOnly
                    tooltipText: root.favoritesOnly ? i18n("Show all stations") : i18n("Show only favorites")
                    onClicked: root.favoritesOnly = !root.favoritesOnly
                }
            }

            // ── Search 2.0 rail ──────────────────────────────────────────
            Kirigami.InlineMessage {
                Layout.fillWidth: true
                visible: fullRepresentation.directoryPartial && !fullRepresentation.webSearchFailed
                text: i18n("Some station directories could not be refreshed.")
            }
            // While typing: what the query MEANS (name/genre/country/language)
            // and how to rank it. While idle: the recent searches and a
            // trending shortcut — discovery one tap away.
            DiscoveryPane {
                pageHeight: listPage.height
                Layout.leftMargin: Kirigami.Units.smallSpacing
                Layout.rightMargin: Kirigami.Units.smallSpacing
                // Always present: the discovery row (Trending, Popular-in-…,
                // the genres) is the first-run door to the world catalog —
                // gating it on history hid it from exactly the people who
                // hadn't searched yet. The one thing that may take it away
                // is the listener saying so in Appearance, on its OWN
                // switch: pairing it with the search field was my idea of
                // tidiness and the listener's answer was immediate — they
                // are two rows to the person looking at them, and someone
                // who searches by typing still wants the chips gone.
                visible: !recovery.requested && !listPage.recoverySearch
                         && Plasmoid.configuration.simpleView !== true && Plasmoid.configuration.showDiscoveryRow !== false

                // The pinned country scope — a flag chip every query runs
                // inside; the ✕ releases it back to the whole world.
                PlasmaComponents3.ToolButton {
                    visible: fullRepresentation.webScopeCc !== ""
                    text: SearchLogic.countryFlag(fullRepresentation.webScopeCc)
                          + " " + fullRepresentation.webScopeName + "  ✕"
                    font.pointSize: Kirigami.Theme.smallFont.pointSize
                    checkable: false
                    // The chip reads as active state, not an action.
                    down: true
                    Accessible.name: i18n("Searching only in %1 — tap to search everywhere",
                                          fullRepresentation.webScopeName)
                    PlasmaComponents3.ToolTip {
                        text: i18n("Results are limited to %1 — tap to search everywhere again", fullRepresentation.webScopeName)
                    }
                    onClicked: {
                        fullRepresentation.webScopeCc = ""
                        fullRepresentation.webScopeName = ""
                        // With text in the field the same search re-runs
                        // worldwide; with none (the chip came from the
                        // Popular-in chip) there is nothing to re-run —
                        // clear the country list instead of leaving it to
                        // masquerade as a global one. The second argument
                        // matters: without it a scope that came from the
                        // typed text ("70s in UK") re-derives itself and the
                        // chip snaps right back.
                        if (root.searchFilter !== "") {
                            runWebSearch(root.searchFilter, true)
                        } else {
                            // The bump is load-bearing: a country fetch still
                            // in mirror failover would otherwise pass its seq
                            // gate, refill the just-cleared list with rows no
                            // chip explains. Every other invalidation bumps;
                            // this one must too.
                            ++fullRepresentation._webSearchSeq
                            fullRepresentation.webSearching = false
                            webResultsModel.clear()
                            fullRepresentation._webPage = SearchLogic.pageAfter()
                        }
                    }
                }

                Repeater {
                    model: root.searchFilter !== "" ? [
                        { "key": "all",      "label": i18n("All") },
                        { "key": "genre",    "label": i18n("Genre") },
                        { "key": "country",  "label": i18n("Country") },
                        { "key": "language", "label": i18n("Language") }
                    ] : []
                    delegate: PlasmaComponents3.ToolButton {
                        required property var modelData
                        visible: !fullRepresentation.extraDirectories || modelData.key !== "language"
                        text: modelData.label
                        font.pointSize: Kirigami.Theme.smallFont.pointSize
                        checkable: true
                        checked: fullRepresentation.webSearchMode === modelData.key
                        onClicked: {
                            fullRepresentation.webSearchMode = modelData.key
                            runWebSearch(root.searchFilter)
                            // Clicking the chip that is already on toggles it
                            // off by itself, and writing the same mode back
                            // signals nothing, so the binding never gets to
                            // put it right — leaving no chip lit at all.
                            checked = Qt.binding(() => fullRepresentation.webSearchMode === modelData.key)
                        }
                    }
                }
                Repeater {
                    model: root.searchFilter !== "" ? [
                        { "key": "votes",      "label": i18n("Top voted"),  "icon": "starred-symbolic" },
                        { "key": "clicktrend", "label": i18n("Trending"),   "icon": "office-chart-line" },
                        { "key": "bitrate",    "label": i18n("Bitrate"),    "icon": "audio-volume-high" }
                    ] : []
                    delegate: PlasmaComponents3.ToolButton {
                        required property var modelData
                        visible: !fullRepresentation.extraDirectories || modelData.key === "bitrate"
                        text: modelData.label
                        icon.name: modelData.icon
                        font.pointSize: Kirigami.Theme.smallFont.pointSize
                        checkable: true
                        checked: fullRepresentation.webSearchOrder === modelData.key
                        onClicked: {
                            fullRepresentation.webSearchOrder = fullRepresentation.extraDirectories && !checked ? "votes" : modelData.key
                            runWebSearch(root.searchFilter)
                            // Same restore as the mode chips above.
                            checked = Qt.binding(() => fullRepresentation.webSearchOrder === modelData.key)
                        }
                    }
                }
                PlasmaComponents3.ToolButton {
                    visible: root.searchFilter === "" && !fullRepresentation.extraDirectories
                    text: i18n("Trending now")
                    icon.name: "office-chart-line"
                    font.pointSize: Kirigami.Theme.smallFont.pointSize
                    onClicked: runWebTrending()
                }
                // The listener's own country — timezone first, locale as the
                // fallback (webHomeCc). Zero setup, zero permissions, nothing
                // leaves the machine.
                PlasmaComponents3.ToolButton {
                    visible: root.searchFilter === "" && fullRepresentation.webHomeCc !== "" && !fullRepresentation.extraDirectories
                    text: SearchLogic.countryFlag(fullRepresentation.webHomeCc) + " "
                          + i18n("Popular in %1", fullRepresentation.webHomeName)
                    font.pointSize: Kirigami.Theme.smallFont.pointSize
                    onClicked: runWebCountry(fullRepresentation.webHomeCc,
                                             fullRepresentation.webHomeName)
                }
                // Shortcuts use the same field as a typed format, bitrate or genre.
                Repeater {
                    model: root.searchFilter === "" ? ["320 kb/s", "FLAC"].concat(fullRepresentation._rbTags) : []
                    delegate: PlasmaComponents3.ToolButton {
                        required property string modelData
                        text: ViewLogic.chipLabel(modelData)
                        Accessible.name: modelData
                        font.pointSize: Kirigami.Theme.smallFont.pointSize
                        onClicked: filterField.text = modelData
                    }
                }
                Repeater {
                    model: root.searchFilter === "" ? fullRepresentation.webHistory : []
                    delegate: PlasmaComponents3.ToolButton {
                        id: historyChip
                        required property string modelData
                        text: ViewLogic.chipLabel(modelData)
                        Accessible.name: modelData
                        icon.name: "view-history"
                        font.pointSize: Kirigami.Theme.smallFont.pointSize
                        onClicked: filterField.text = modelData

                        PlasmaComponents3.ToolTip {
                            text: i18n("Search again — right-click removes this entry")
                        }
                        TapHandler {
                            acceptedButtons: Qt.RightButton
                            onTapped: fullRepresentation._webForgetQuery(historyChip.modelData)
                        }
                    }
                }
                PlasmaComponents3.ToolButton {
                    visible: root.searchFilter === "" && fullRepresentation.webHistory.length > 0
                    icon.name: "edit-clear-history"
                    font.pointSize: Kirigami.Theme.smallFont.pointSize
                    onClicked: fullRepresentation._webClearHistory()
                    Accessible.name: i18n("Clear search history")
                    PlasmaComponents3.ToolTip { text: i18n("Clear search history") }
                }
            }

            PlasmaComponents3.ScrollView {
                id: scrollView
                Layout.fillWidth: true
                Layout.fillHeight: true; Layout.preferredHeight: 0 // unsized it is as tall as all its rows: 1000 built at once took 10 s
                topPadding: Kirigami.Units.smallSpacing
                bottomPadding: Kirigami.Units.smallSpacing
                PlasmaComponents3.ScrollBar.horizontal.policy: PlasmaComponents3.ScrollBar.AlwaysOff
                PlasmaComponents3.ScrollBar.vertical.policy: Plasmoid.userBackgroundHints !== PlasmaCore.Types.ShadowBackground
                                                             || Plasmoid.formFactor !== PlasmaCore.Types.Planar
                                                             ? PlasmaComponents3.ScrollBar.AsNeeded
                                                             : PlasmaComponents3.ScrollBar.AlwaysOff

                contentItem: ListView {
                    id: stationView
                    // The Repeater registers here because its id is local to the footer.
                    property Item webRows: null
                    // A live drag is in progress (a row handle owns the
                    // pointer and moves the row through the model as it
                    // travels) — the keyboard reorder stands aside for it.
                    property bool dragActive: false
                    onDragActiveChanged: if (!dragActive) Qt.callLater(rebuildFilteredModel)
                    property bool spaceIsPlay: false   // entered from the header (ViewLogic.enterList)
                    onActiveFocusChanged: if (!activeFocus) spaceIsPlay = false

                    leftMargin: Kirigami.Units.smallSpacing
                    rightMargin: Kirigami.Units.smallSpacing
                    // An empty ListView jumps to the top when its footer resizes.
                    // The bottom margin gives web-only results room to scroll.
                    bottomMargin: model && model.count === 0 && footerItem && footerItem.visible ? footerItem.implicitHeight : 0
                    model: filteredStationsModel
                    // Not gated on connectivity: a click while offline just
                    // runs the normal error path, and the red "Check internet
                    // connection…" status line is the hint — a greyed-out list
                    // on a possibly-stale Disconnected report only looks broken.
                    focus: true
                    currentIndex: 0
                    boundsBehavior: Flickable.StopAtBounds
                    clip: true
                    spacing: 2
                    keyNavigationEnabled: true
                    highlightMoveDuration: 150
                    highlightMoveVelocity: -1

                    // Both Return AND the numpad Enter (same pattern as CircleButton)
                    function activateCurrent() {
                        if (currentIndex >= 0 && currentItem) {
                            isError = false
                            errorTimer.stop()
                            lastPlay = currentItem.targetIndex
                            refreshServer(currentItem.targetIndex)
                        }
                    }
                    Keys.onReturnPressed: activateCurrent()
                    Keys.onEnterPressed: activateCurrent()
                    Keys.onPressed: (event) => {
                        if (event.key === Qt.Key_Slash && listPage.searchShown) {
                            filterField.forceActiveFocus()
                            event.accepted = true
                            return
                        }
                        // Down off the list's last row continues into the web
                        // results — one column of arrows over what reads as
                        // one list on screen.
                        if (event.key === Qt.Key_Down && !(event.modifiers & Qt.ControlModifier)
                            && currentIndex === count - 1 && webRows && webRows.count > 0) {
                            webRows.itemAt(0).forceActiveFocus()
                            event.accepted = true
                            return
                        }
                        // Ctrl+Up/Down = move the current row (same as the
                        // hover arrows, reachable without a mouse). UI
                        // first, like the arrows: the view moves, the
                        // engine persists, a refused persist walks back.
                        if (!listPage.simpleView && (event.modifiers & Qt.ControlModifier)
                            && (event.key === Qt.Key_Up || event.key === Qt.Key_Down)
                            && currentIndex >= 0 && currentItem
                            && root.searchFilter === "" && !dragActive) {
                            const delta = event.key === Qt.Key_Up ? -1 : 1
                            const next = currentIndex + delta
                            if (next >= 0 && next < count) {
                                const it = filteredStationsModel.get(currentIndex)
                                const nm = it.name, hn = it.hostname
                                const ti = currentItem.targetIndex
                                const cur = currentIndex
                                filteredStationsModel.move(cur, next, 1)
                                const ok = root.favoritesOnly
                                           ? root.moveFavorite(nm, delta)
                                           : root.moveStation(ti, nm, hn, delta)
                                if (ok)
                                    currentIndex = next
                                else
                                    filteredStationsModel.move(next, cur, 1)
                            }
                            event.accepted = true
                        }
                    }

                    // 2026: rows entering in a cascade. Filter rebuilds
                    // replace the whole model on every keystroke — replaying
                    // the stagger there turns typing into a light show.
                    populate: Transition {
                        id: popTrans
                        enabled: root.searchFilter === ""
                        SequentialAnimation {
                            PropertyAction { property: "opacity"; value: 0 }
                            PauseAnimation { duration: Math.min(popTrans.ViewTransition.index, 14) * 26 }
                            ParallelAnimation {
                                NumberAnimation { property: "opacity"; from: 0; to: 1; duration: 260; easing.type: Easing.OutCubic }
                                NumberAnimation { property: "y"; from: popTrans.ViewTransition.destination.y + Kirigami.Units.gridUnit; to: popTrans.ViewTransition.destination.y; duration: 260; easing.type: Easing.OutCubic }
                            }
                        }
                    }
                    add: Transition {
                        id: addTrans
                        enabled: root.searchFilter === ""
                        SequentialAnimation {
                            PropertyAction { property: "opacity"; value: 0 }
                            PauseAnimation { duration: Math.min(addTrans.ViewTransition.index, 10) * 20 }
                            ParallelAnimation {
                                NumberAnimation { property: "opacity"; from: 0; to: 1; duration: 200; easing.type: Easing.OutCubic }
                                NumberAnimation { property: "y"; from: addTrans.ViewTransition.destination.y + Kirigami.Units.smallSpacing * 2; to: addTrans.ViewTransition.destination.y; duration: 200; easing.type: Easing.OutCubic }
                            }
                        }
                    }
                    displaced: Transition {
                        NumberAnimation { properties: "y"; duration: Kirigami.Units.shortDuration }
                        NumberAnimation { properties: "opacity"; to: 1; duration: Kirigami.Units.shortDuration }
                    }

                    // (A stream error used to reset currentIndex to -1 here,
                    // throwing away the keyboard position — the playing-row
                    // highlight is driven by lastPlay, not currentIndex, so
                    // there is nothing to clear.)

                    delegate: MediaListItem {
                    }

                    // ── Global search results at the end of the list ─────────
                    footer: Column {
                        // Bind to the ScrollView, not the ListView: the footer's height feeds
                        // contentHeight -> scrollbar -> ListView width, which would loop. For
                        // the same reason the bar's width comes off whether it shows or not.
                        width: scrollView.width - stationView.leftMargin - stationView.rightMargin
                               - (scrollView as PlasmaComponents3.ScrollView).PlasmaComponents3.ScrollBar.vertical.width
                        spacing: 2
                        // The failure notice keeps the footer alive on its own:
                        // with local rows matching, the big empty state never
                        // shows, and an offline search used to read as "the
                        // catalogue has nothing" with no word about the network.
                        // A first page of nothing but saved stations keeps it too, for "Show more".
                        visible: webResultsModel.count > 0 || fullRepresentation.webSearching || fullRepresentation._webPage.more
                                 || (fullRepresentation.webSearchFailed && stationView.count > 0)
                        height: visible && stationView.count > 0 ? implicitHeight : 0

                        Item { width: 1; height: Kirigami.Units.smallSpacing }

                        Row {
                            visible: webResultsModel.count > 0 || fullRepresentation.webSearching
                            spacing: Kirigami.Units.smallSpacing
                            leftPadding: Kirigami.Units.smallSpacing

                            Kirigami.Icon {
                                source: "globe"
                                width: Kirigami.Units.iconSizes.small
                                height: width
                                color: root.accent
                                anchors.verticalCenter: parent.verticalCenter
                            }
                            PlasmaComponents3.Label {
                                anchors.verticalCenter: parent.verticalCenter
                                text: fullRepresentation.webSearching
                                      ? i18n("Searching the web…")
                                      : i18n("%1 (%2)", fullRepresentation._directorySpec ? i18n("More directories") : i18n("From the web"), webResultsModel.count)
                                font.weight: Font.DemiBold
                                font.pointSize: Kirigami.Theme.smallFont.pointSize
                                color: root.accentText
                                opacity: 0.9
                            }
                            PlasmaComponents3.BusyIndicator {
                                anchors.verticalCenter: parent.verticalCenter
                                width: Kirigami.Units.iconSizes.small
                                height: width
                                running: fullRepresentation.webSearching
                                visible: running
                            }
                        }

                        Repeater {
                            id: webRepeater
                            model: webResultsModel
                            Component.onCompleted: stationView.webRows = webRepeater
                            Component.onDestruction: if (stationView.webRows === webRepeater) stationView.webRows = null

                            delegate: Item {
                                id: webItem
                                required property var model
                                required property int index
                                // The transport can stop an opening playlist before the player makes a sound.
                                readonly property bool isPreviewing: root.bigFace !== "play" && root._isAuditionedStation(model.name, model.url, model.rbUuid)
                                function togglePreview() {
                                    if (webItem.isPreviewing) root.stopWithFade()
                                    else root.previewStation(model.name, model.url, model.favicon, model.rbUuid, model.rawUrl,
                                                             model.codec, model.bitrate, model.country || model.cc)
                                }
                                // One list, one density: these rows sit in the
                                // saved stations' own footer. Two lines need more in a large font.
                                readonly property bool compactRow: Plasmoid.configuration.compactRows === true
                                width: parent.width
                                height: Math.max(Kirigami.Units.gridUnit * (compactRow ? 2.25 : 3), webWords.implicitHeight)

                                // Keyboard + screen-reader access — the row is otherwise
                                // reachable only with a pointer (TapHandler).
                                activeFocusOnTab: true
                                Accessible.role: Accessible.Button
                                Accessible.name: webItem.isPreviewing
                                                 ? i18n("Stop preview: %1", model.name)
                                                 : i18n("Preview: %1", model.name)
                                Accessible.onPressAction: webItem.togglePreview()
                                Keys.onPressed: (event) => {
                                    // Ctrl+Return = the star, from the keyboard: the hover-only
                                    // button was the single way to KEEP a found station, and it
                                    // needed a pointer. Return alone stays the preview toggle.
                                    if ((event.key === Qt.Key_Return || event.key === Qt.Key_Enter)
                                        && (event.modifiers & Qt.ControlModifier)) {
                                        webItem.starThisRow()
                                        event.accepted = true
                                    } else if (event.key === Qt.Key_Return || event.key === Qt.Key_Enter || event.key === Qt.Key_Space) {
                                        webItem.togglePreview()
                                        event.accepted = true
                                    } else if (event.key === Qt.Key_Down) {
                                        var next = webRepeater.itemAt(webItem.index + 1)
                                        if (next) next.forceActiveFocus()
                                        event.accepted = true
                                    } else if (event.key === Qt.Key_Up) {
                                        if (webItem.index > 0) {
                                            webRepeater.itemAt(webItem.index - 1).forceActiveFocus()
                                        } else if (stationView.count > 0) {
                                            stationView.currentIndex = stationView.count - 1
                                            stationView.forceActiveFocus()
                                        } else if (listPage.searchShown) {
                                            filterField.forceActiveFocus()
                                        }
                                        event.accepted = true
                                    }
                                }

                                // One exit for both the pointer star and Ctrl+Return: add and
                                // drop the row. The ceiling counts the rows on screen, so on a
                                // list at its 300 that alone makes room for one more.
                                function starThisRow() {
                                    var wasIndex = webItem.index
                                    // remove() destroys this delegate and the scope these names live
                                    // in, so hold them first. Measured 2026-09-18: the star threw on
                                    // the line after it, and nothing that stood below ran.
                                    var rep = fullRepresentation
                                    var rows = webRepeater
                                    var rowModel = webResultsModel
                                    rep._webHeld = rep._webHeld.concat([{ "url_resolved": webItem.model.url, "url": webItem.model.rawUrl, "stationuuid": webItem.model.rbUuid }])
                                    root.addStationToList(webItem.model.name, webItem.model.url, webItem.model.favicon, true, webItem.model.rbUuid, webItem.model.codec, webItem.model.bitrate, webItem.model.country || webItem.model.cc)
                                    rowModel.remove(wasIndex)
                                    // Keyboard flow: the focused row just vanished — land on
                                    // the row that took its place, or the last one left.
                                    var land = rows.itemAt(Math.min(wasIndex, rowModel.count - 1))
                                    if (land) land.forceActiveFocus()
                                }

                                Rectangle {
                                    id: webBg
                                    anchors.fill: parent
                                    anchors.margins: Kirigami.Units.smallSpacing / 2
                                    radius: Kirigami.Units.smallSpacing * 1.5
                                    color: webHover.hovered
                                           ? Qt.alpha(root.accent, 0.09)
                                           : Qt.alpha(Kirigami.Theme.textColor, 0.03)
                                    border.width: webItem.activeFocus ? 2 : 1
                                    border.color: webItem.activeFocus
                                                  ? root.accent
                                                  : (webHover.hovered
                                                     ? Qt.alpha(root.accent, 0.35)
                                                     : Qt.alpha(Kirigami.Theme.textColor, 0.05))

                                    Behavior on color { ColorAnimation { duration: Kirigami.Units.shortDuration } }
                                    Behavior on border.color { ColorAnimation { duration: Kirigami.Units.shortDuration } }

                                    Row {
                                        anchors.fill: parent
                                        anchors.leftMargin: Kirigami.Units.smallSpacing * 1.5
                                        anchors.rightMargin: Kirigami.Units.smallSpacing * 1.5
                                        spacing: Kirigami.Units.smallSpacing * 1.5
                                        // A probed-dead row steps back visually but
                                        // stays clickable — the preview ladder's name
                                        // rescue can still find the living twin.
                                        opacity: webItem.model.alive === 0 ? 0.45 : 1.0

                                        Rectangle {
                                            anchors.verticalCenter: parent.verticalCenter
                                            width: Kirigami.Units.gridUnit * (webItem.compactRow ? 1.7 : 2)
                                            height: width
                                            radius: width * 0.32
                                            color: webInk.plate || Qt.alpha(root.accentTeal, 0.15)
                                            border.width: 1
                                            border.color: Qt.alpha(root.accentTeal, 0.3)
                                            clip: true

                                            LogoImage {
                                                id: webLogo
                                                anchors.fill: parent
                                                anchors.margins: 1
                                                // Decode at display size — catalogue favicons are
                                                // untrusted (same pixel-flood cap as the backdrop).
                                                sourceSize.width: 128
                                                sourceSize.height: 128
                                                source: logoBook.usable(webItem.model.favicon)
                                                onStatusChanged: if (status === Image.Error) logoBook.failed(webItem.model.favicon)
                                                onGaveUp: logoBook.failed(webItem.model.favicon)
                                                fillMode: Image.PreserveAspectFit
                                                smooth: true
                                                visible: status === Image.Ready
                                            }
                                            Kirigami.Icon {
                                                anchors.centerIn: parent
                                                width: parent.width * 0.5
                                                height: width
                                                source: "globe"
                                                color: root.accentTeal
                                                visible: !parent.children[0].visible
                                            }
                                            LogoInk { id: webInk; picture: webLogo; surface: ColorLogic.washed(Kirigami.Theme.backgroundColor, root.accentTeal, 0.15) }
                                        }

                                        Column {
                                            id: webWords
                                            anchors.verticalCenter: parent.verticalCenter
                                            width: parent.width - Kirigami.Units.gridUnit * 6.5
                                            spacing: 1

                                            PlasmaComponents3.Label {
                                                width: parent.width
                                                text: webItem.model.name
                                                // Untrusted catalogue data — never interpret as HTML
                                                textFormat: Text.PlainText
                                                elide: Text.ElideRight
                                                maximumLineCount: 1
                                            }
                                            PlasmaComponents3.Label {
                                                width: parent.width
                                                text: {
                                                    var bits = []
                                                    if (webItem.model.alive === 0) bits.push(i18n("not answering"))
                                                    // Votes ride early in the line: they are the
                                                    // number "Top voted" sorts by, and the elide
                                                    // must eat the long country name first.
                                                    var vb = SearchLogic.formatVotes(webItem.model.votes)
                                                    if (vb !== "") bits.push("▲ " + vb)
                                                    if (webItem.model.country) {
                                                        // Flag + name — the flag is an emoji built
                                                        // from the ISO code, no image assets.
                                                        var flag = SearchLogic.countryFlag(webItem.model.cc)
                                                        var land = SearchLogic.countryLabel(webItem.model.cc,
                                                            webItem.model.country, Qt.locale().name)
                                                        bits.push(flag !== "" ? flag + " " + land : land)
                                                    }
                                                    if (webItem.model.bitrate > 0) bits.push(i18n("%1 kb/s", webItem.model.bitrate))
                                                    if (webItem.model.codec) bits.push(webItem.model.codec)
                                                    return bits.join(" · ")
                                                }
                                                textFormat: Text.PlainText
                                                visible: text !== ""
                                                elide: Text.ElideRight
                                                maximumLineCount: 1
                                                color: webItem.model.alive === 0
                                                       ? Kirigami.Theme.negativeTextColor
                                                       : Kirigami.Theme.textColor
                                                opacity: webItem.model.alive === 0 ? 0.9 : 0.55
                                                font.pointSize: Kirigami.Theme.smallFont.pointSize
                                            }
                                        }

                                        EqBars {
                                            anchors.verticalCenter: parent.verticalCenter
                                            visible: webItem.isPreviewing
                                            animating: visible && root.faceShown && !root.thrifty
                                            bars: 3
                                            barWidth: 3
                                            minHeight: 4
                                            maxHeight: Kirigami.Units.gridUnit
                                            barColor: root.accentBright
                                        }

                                        Kirigami.Icon {
                                            anchors.verticalCenter: parent.verticalCenter
                                            width: Kirigami.Units.iconSizes.smallMedium
                                            height: width
                                            source: webItem.isPreviewing ? "media-playback-stop" : "media-playback-start"
                                            color: webHover.hovered ? root.accentBright : Kirigami.Theme.textColor
                                            opacity: webHover.hovered || webItem.isPreviewing ? 1.0 : 0.45
                                            visible: !webItem.isPreviewing || webHover.hovered
                                        }
                                    }
                                }

                                // ⭐ = add PERMANENTLY to my stations + favorites
                                CircleButton {
                                    id: webStar
                                    anchors.right: parent.right
                                    anchors.rightMargin: Kirigami.Units.smallSpacing * 1.5
                                    anchors.verticalCenter: parent.verticalCenter
                                    implicitWidth: Kirigami.Units.gridUnit * 1.8
                                    implicitHeight: implicitWidth
                                    iconName: "non-starred-symbolic"
                                    iconScale: 0.55
                                    opacity: webHover.hovered ? 1.0 : 0.55
                                    tooltipText: i18n("Add to my stations + favorites")
                                    onClicked: webItem.starThisRow()
                                }

                                HoverHandler { id: webHover }
                                TapHandler {
                                    onTapped: webItem.togglePreview()
                                }

                                PlasmaComponents3.ToolTip {
                                    visible: webHover.hovered && !webStar.pointed
                                    text: webItem.isPreviewing ? i18n("Click = stop preview") : i18n("Click = preview · ⭐ = add to my stations")
                                }
                            }
                        }

                        PlasmaComponents3.ToolButton {
                            anchors.horizontalCenter: parent.horizontalCenter; width: Math.min(implicitWidth, parent.width)
                            visible: SearchLogic.pageOpen(fullRepresentation._webPage, webResultsModel.count, fullRepresentation.webResultCapMax)
                            objectName: "moreWebResults"
                            enabled: !fullRepresentation.webSearching
                            text: fullRepresentation._directorySpec && fullRepresentation.webSearchFailed
                                  ? i18n("Try again") : i18n("Show more results")
                            icon.name: "arrow-down"
                            onClicked: loadMoreWeb(true)
                        }

                        // A failed fetch with rows still on screen (a dead
                        // "Show more" page, or an offline search over local
                        // matches) has no empty state to speak through —
                        // this line is its only voice. Same wording the
                        // empty state uses, so the catalogs already carry it.
                        Row {
                            anchors.horizontalCenter: parent.horizontalCenter
                            spacing: Kirigami.Units.smallSpacing
                            visible: fullRepresentation.webSearchFailed
                                     && !fullRepresentation.webSearching
                                     && (stationView.count > 0 || webResultsModel.count > 0)
                            Kirigami.Icon {
                                anchors.verticalCenter: parent.verticalCenter
                                source: "network-disconnect"
                                width: Kirigami.Units.iconSizes.small
                                height: width
                                opacity: 0.7
                            }
                            PlasmaComponents3.Label {
                                anchors.verticalCenter: parent.verticalCenter
                                text: i18n("The station directory is not reachable")
                                font.pointSize: Kirigami.Theme.smallFont.pointSize
                                opacity: 0.7
                            }
                        }

                        Item { width: 1; height: Kirigami.Units.smallSpacing }
                    }

                    Column {
                        id: emptyList
                        // Which of the four an empty list says. "No favorite stations yet"
                        // was also the answer to a search that matched none of them.
                        readonly property string kind: ViewLogic.emptyList(root.favoritesOnly, root.favoriteNames.length,
                                                                           root.searchFilter, fullRepresentation.webSearchFailed)
                        // Too short a word for the web: it was not asked, and saying nothing matches would be wrong
                        readonly property bool unasked: kind === "nomatch" && !fullRepresentation._savedSearch && root.searchFilter.trim().length < 3
                        // Taller than its place it loses the picture, never the words below it
                        anchors.centerIn: parent; anchors.verticalCenterOffset: Math.min(0, (parent.height - height) / 2)
                        width: parent.width - Kirigami.Units.largeSpacing * 2
                        visible: stationView.count === 0 && webResultsModel.count === 0 && !fullRepresentation.webSearching
                                 && (!fullRepresentation._webPage.more || fullRepresentation.webSearchFailed)
                                 && (!webSearchDebounce.running || root.searchFilter.trim() === "")
                        spacing: Kirigami.Units.smallSpacing

                        Kirigami.Icon {
                            anchors.horizontalCenter: parent.horizontalCenter
                            source: emptyList.kind === "favorites" ? "favorite"
                                    : (emptyList.kind === "unreachable" ? "network-disconnect" : "search")
                            width: Kirigami.Units.iconSizes.huge
                            height: width
                            opacity: parent.y < 0 ? 0 : 0.4
                        }
                        PlasmaComponents3.Label {
                            anchors.horizontalCenter: parent.horizontalCenter
                            horizontalAlignment: Text.AlignHCenter; width: parent.width; wrapMode: Text.Wrap
                            text: emptyList.kind === "favorites" ? i18n("No favorite stations yet") : emptyList.unasked ? i18n("Nothing in your list matches")
                                  : (emptyList.kind === "unreachable" ? i18n("The station directory is not reachable")
                                     : (emptyList.kind === "nomatch" ? i18n("No matching stations") : i18n("No stations")))
                            font.weight: Font.DemiBold
                            opacity: 0.7
                        }
                        PlasmaComponents3.ToolButton {
                            anchors.horizontalCenter: parent.horizontalCenter
                            objectName: "extraDirectoryShortcut"
                            visible: fullRepresentation.directoriesAvailable && !fullRepresentation.extraDirectories && root.searchFilter.trim().length >= 3
                            text: i18n("More directories")
                            icon.name: "system-search"
                            onClicked: fullRepresentation.useDirectory(true)
                        }
                        PlasmaComponents3.Label {
                            anchors.horizontalCenter: parent.horizontalCenter
                            horizontalAlignment: Text.AlignHCenter
                            width: parent.width
                            wrapMode: Text.Wrap
                            font.pointSize: Kirigami.Theme.smallFont.pointSize
                            opacity: 0.55
                            visible: text !== ""
                            text: emptyList.kind === "favorites" ? i18n("Tap the star on a station to add it here")
                                  : emptyList.unasked ? i18n("Type three letters or press Enter to search the web")
                                  : (emptyList.kind === "unreachable" ? i18n("Check the connection and type to search again")
                                     : (emptyList.kind === "nomatch" ? i18n("Try a different search term") : ""))
                        }
                    }
                }
            }
        }

        // ── PAGE 2: now playing ──────────────────────────────────────────
        // Wrapped in a Flickable so the controls stay reachable when the
        // popup is resized below the page's natural height (min is 20 gu).
        Flickable {
            id: nowPlayingFlick; enabled: ViewLogic.pageLive(nowPlayingFlick, swipeView)
            clip: true
            contentWidth: width
            contentHeight: nowPlayingPage.implicitHeight
            interactive: contentHeight > height
            flickableDirection: Flickable.VerticalFlick
            boundsBehavior: Flickable.StopAtBounds

            ColumnLayout {
                id: nowPlayingPage
                width: nowPlayingFlick.width
                height: Math.max(implicitHeight, nowPlayingFlick.height)
                spacing: Kirigami.Units.smallSpacing

                // Top breather — a fillHeight twin sits below the controls, so
                // the whole page stays vertically centred at any popup size.
                Item { Layout.fillHeight: true; Layout.fillWidth: true }

                Item {
                    id: artContainer
                    Layout.alignment: Qt.AlignHCenter
                    // The cover takes what the rows below leave and gives way when they
                    // need the room (ViewLogic.coverSide). Read from implicitHeight,
                    // which keeps this free of a layout feedback loop.
                    readonly property var _rows: [pillsRow, labelsCol, transportRow, seekRow, episodeControls, actionsRow, podcastActionsRow]
                    readonly property real _reservedBelow: ViewLogic.rowsHeight(0, _rows) + Kirigami.Units.gridUnit * 2.5   // and the gaps
                    readonly property real _side: ViewLogic.coverSide(
                        nowPlayingFlick.height - ViewLogic.rowsHeight(nowPlayingPage.spacing, _rows)
                        - nowPlayingPage.spacing * (pillsRow.visible ? 2.5 : 1.5),   // their top margins
                        Math.min(fullRepresentation.width - Kirigami.Units.largeSpacing * 4,
                                 Kirigami.Units.gridUnit * 18, nowPlayingFlick.height - _reservedBelow),
                        // An episode has two rows more; at 7 they fell below the default popup
                        Kirigami.Units.gridUnit * (fullRepresentation._podcastPlaying ? 3 : 7),
                        Kirigami.Units.gridUnit * 3)
                    Layout.preferredWidth: _side
                    Layout.preferredHeight: _side
                    visible: _side > 0

                    // Soft emerald glow behind the cover art
                    Rectangle {
                        id: artGlowSrc
                        anchors.fill: parent
                        anchors.margins: -Kirigami.Units.smallSpacing
                        radius: Kirigami.Units.smallSpacing * 3
                        color: Qt.alpha(root.accent, 0.45)
                        visible: false
                    }
                    MultiEffect {
                        anchors.fill: artGlowSrc
                        source: artGlowSrc
                        blurEnabled: true
                        blur: 1.0
                        blurMax: 48
                        opacity: fullRepresentation._streamActive ? 0.6 : 0.0
                        Behavior on opacity { NumberAnimation { duration: 900; easing.type: Easing.InOutQuad } }
                    }

                    Rectangle {
                        id: artFrame
                        anchors.fill: parent
                        radius: Kirigami.Units.smallSpacing * 2
                        color: Qt.alpha(Kirigami.Theme.textColor, 0.06)
                        border.width: 1
                        border.color: Qt.alpha(Kirigami.Theme.textColor, 0.1)
                        clip: true
                        // Breathing while playing. Already behind
                        // _streamActive, so an idle desktop face holds
                        // still on its own; thrifty stills it on battery.
                        // A logo shown in its own ground keeps still: it is sharp.
                        property real breath: 1
                        scale: artImage.framed ? 1 : breath
                        SequentialAnimation on breath {
                            loops: Animation.Infinite
                            running: fullRepresentation._streamActive && root.view === 1 && root.faceShown && !root.thrifty && !artImage.framed
                            NumberAnimation { from: 1.0; to: 1.011; duration: 2600; easing.type: Easing.InOutSine }
                            NumberAnimation { from: 1.011; to: 1.0; duration: 2600; easing.type: Easing.InOutSine }
                        }

                        // How the picture is read, capped and kept in shape is CoverImage's business.
                        CoverImage {
                            id: artImage
                            anchors.fill: parent
                            anchors.margins: 1
                            source: fullRepresentation._bestArtUrl
                            visible: status === Image.Ready
                            logo: fullRepresentation._artIsLogo
                            accent: root.accent

                            // Choosing a fallback changes source and therefore status.
                            // Wait until Qt has finished reporting the failed image.
                            onStatusChanged: {
                                if (status === Image.Error && source.toString() !== "")
                                    Qt.callLater(skipFailedCover, source.toString())
                            }
                            onGaveUp: skipCover(source.toString())
                            function skipFailedCover(failed) {
                                if (status !== Image.Error || source.toString() !== failed) return
                                skipCover(failed)
                            }
                            function skipCover(failed) {
                                fullRepresentation._brokenArtUrls = CoverLogic.marked(fullRepresentation._brokenArtUrls, failed)
                                // A missing local album cover must never evict a healthy station logo.
                                if (failed === fullRepresentation._logoUrl) fullRepresentation.restLogo(failed)
                            }
                        }

                        // 2026: spinning vinyl when there's no cover art
                        Item {
                            id: vinyl
                            anchors.centerIn: parent
                            width: parent.width * 0.78
                            height: width
                            visible: artImage.status !== Image.Ready && root.currentStation !== ""

                            RotationAnimator on rotation {
                                from: 0
                                to: 360
                                duration: 9000
                                loops: Animation.Infinite
                                running: vinyl.visible && fullRepresentation._streamActive && root.view === 1 && root.faceShown && !root.thrifty
                            }

                            VinylDisc {
                                anchors.fill: parent
                                tintA: root.accent
                                tintB: root.accentTeal
                            }

                            Rectangle {
                                anchors.centerIn: parent
                                width: parent.width * 0.56
                                height: width
                                radius: width / 2
                                color: "transparent"
                                clip: true
                                VinylLabel {
                                    id: vinylCenterLogo
                                    anchors.fill: parent
                                    // The cover's copy while the cover is this logo.
                                    source: fullRepresentation._artIsLogo ? artImage.displaySource : fullRepresentation._logoUrl
                                    prepared: fullRepresentation._artIsLogo
                                    preparedDrawing: artImage.largeDrawing
                                    visible: status === Image.Ready
                                    onStatusChanged: if (status === Image.Error && !prepared) fullRepresentation.restLogo(source.toString())
                                    onGaveUp: if (!prepared) fullRepresentation.restLogo(source.toString())
                                }

                                // Record-label monogram: a station with no
                                // obtainable logo still gets a face in the most
                                // looked-at spot. The vinyl center is always
                                // dark (#1f1f1f), so the ink uses the dark-side
                                // pair regardless of the desktop theme.
                                PlasmaComponents3.Label {
                                    anchors.centerIn: parent
                                    readonly property string mono: root.monogramText(root.currentStation)
                                    text: mono
                                    visible: mono !== "" && vinylCenterLogo.status !== Image.Ready
                                    color: Qt.hsla(root.monogramHue(root.currentStation) / 360,
                                                   0.55, 0.82, 1)
                                    font.weight: Font.DemiBold
                                    font.letterSpacing: 1
                                    font.pixelSize: parent.width * (mono.length > 1 ? 0.30 : 0.38)
                                }
                            }
                        }

                        Kirigami.Icon {
                            anchors.centerIn: parent
                            width: parent.width * 0.4
                            height: parent.height * 0.4
                            source: "radio"
                            opacity: 0.45
                            visible: artImage.status !== Image.Ready && !vinyl.visible
                        }

                        Rectangle {
                            anchors.left: parent.left
                            anchors.right: parent.right
                            anchors.bottom: parent.bottom
                            height: Kirigami.Units.gridUnit * 3.5
                            gradient: Gradient {
                                GradientStop { position: 0.0; color: "transparent" }
                                GradientStop { position: 1.0; color: Qt.alpha("black", 0.7) }
                            }
                            visible: artImage.status === Image.Ready && playingEq.visible && !artImage.framed
                        }

                        EqBars {
                            id: playingEq
                            anchors.right: parent.right
                            anchors.bottom: parent.bottom
                            anchors.margins: Kirigami.Units.smallSpacing * 1.5
                            visible: fullRepresentation._streamActive
                            animating: visible && root.faceShown && !root.thrifty
                            bars: 4
                            barWidth: 4
                            minHeight: 6
                            maxHeight: Kirigami.Units.gridUnit
                            barColor: artImage.framed ? root.accentBrightText : artImage.status === Image.Ready ? "white" : root.accentBright
                        }
                    }

                    // The cover answers a click and carries the artist's links.
                    CoverTouch {
                        anchors.fill: parent
                        face: fullRepresentation
                        accent: root.accent
                        art: artImage.status === Image.Ready ? artImage.displaySource : ""
                        largeDrawing: artImage.largeDrawing
                        natural: artImage.natural
                        whole: fullRepresentation._artIsLogo
                        kind: fullRepresentation._bestArtUrl === root.albumArtUrl ? root.albumArtKind : ""
                        corner: playingEq.visible ? playingEq.width + Kirigami.Units.smallSpacing * 3 : 0
                        trackArtist: fullRepresentation._podcastPlaying ? "" : root.trackArtist
                        station: root.currentStation
                        zoomDuration: root.thrifty ? 0 : Kirigami.Units.longDuration
                        loadingArt: fullRepresentation._bestArtUrl !== "" && artImage.status !== Image.Ready && artImage.status !== Image.Error
                    }
                }

                // LIVE + bitrate pills
                RowLayout {
                    id: pillsRow
                    Layout.alignment: Qt.AlignHCenter
                    Layout.topMargin: Kirigami.Units.smallSpacing
                    spacing: Kirigami.Units.smallSpacing
                    // The shift states must keep the row alive on their own:
                    // a parked pause leaves playbackState at Stopped, so
                    // _streamActive is false exactly when the timeshift pill
                    // is the one thing worth showing.
                    visible: (fullRepresentation._streamActive
                              && (!fullRepresentation._localPlayback
                                  || fullRepresentation._nowBitrate > 0 && !fullRepresentation._tonePlaying))
                             || root.tsShifted || root._tsPaused

                    Rectangle {
                        // Behind the broadcast is not LIVE — the timeshift
                        // pill below carries that state instead.
                        visible: !fullRepresentation._localPlayback
                                 && !root.tsShifted && !root._tsPaused
                        implicitHeight: liveRow.implicitHeight + Kirigami.Units.smallSpacing
                        implicitWidth: liveRow.implicitWidth + Kirigami.Units.largeSpacing
                        radius: height / 2
                        // Theme red, never a fixed one (#e0463c left #ff8a80
                        // text at ~1.9:1 on a light popup). Opaque, so the
                        // letters are measured against what they sit on: see-
                        // through, the same red read 3.03:1 light, 2.83:1 dark.
                        color: ColorLogic.pillSurface(Kirigami.Theme.negativeTextColor, Kirigami.Theme.backgroundColor)
                        border.width: 1
                        border.color: Qt.alpha(Kirigami.Theme.negativeTextColor, 0.4)

                        RowLayout {
                            id: liveRow
                            anchors.centerIn: parent
                            spacing: Kirigami.Units.smallSpacing / 1.5

                            Rectangle {
                                id: liveDot
                                width: 7
                                height: 7
                                radius: 3.5
                                color: Kirigami.Theme.negativeTextColor
                                SequentialAnimation on opacity {
                                    loops: Animation.Infinite
                                    running: fullRepresentation._streamActive && root.view === 1 && root.faceShown && !root.thrifty
                                    NumberAnimation { from: 1.0; to: 0.25; duration: 800; easing.type: Easing.InOutSine }
                                    NumberAnimation { from: 0.25; to: 1.0; duration: 800; easing.type: Easing.InOutSine }
                                }
                            }
                            PlasmaComponents3.Label {
                                text: i18n("LIVE")
                                font.pointSize: Kirigami.Theme.smallFont.pointSize
                                font.weight: Font.Bold
                                font.letterSpacing: 1.2
                                color: ColorLogic.pillText(Kirigami.Theme.negativeTextColor, Kirigami.Theme.backgroundColor)
                            }
                        }
                    }

                    // The timeshift pill takes the LIVE pill's place while
                    // the listener is behind the broadcast (the buffer is a
                    // file, so _localPlayback hides LIVE on its own), with
                    // a step of thirty seconds on either side of it where
                    // the buffer slides (ShiftPill.qml).
                    ShiftPill {
                        shifted: root.tsShifted
                        parked: root._tsPaused
                        stepReady: root.tsStepReady
                        open: root.faceShown
                        accent: root.accent
                        accentText: root.accentText
                        behindOf: function() { return root.tsBehindText(playMusic.position) }
                        onLive: root.timeshiftBackToLive()
                        onStep: (ms) => root.timeshiftStep(ms)
                    }

                    Rectangle {
                        visible: fullRepresentation._nowBitrate > 0
                                 && Plasmoid.configuration.showBitrateBadge !== false
                        implicitHeight: brLabel.implicitHeight + Kirigami.Units.smallSpacing
                        implicitWidth: brLabel.implicitWidth + Kirigami.Units.largeSpacing
                        radius: height / 2
                        // Opaque on a light theme, like LIVE: a blurred cover showing through dimmed the number
                        color: Kirigami.Theme.backgroundColor.hslLightness < 0.5 ? Qt.alpha(root.accent, 0.12)
                               : ColorLogic.washed(Kirigami.Theme.backgroundColor, root.accent, 0.12)
                        border.width: 1
                        border.color: Qt.alpha(root.accent, 0.4)

                        PlasmaComponents3.Label {
                            id: brLabel
                            anchors.centerIn: parent
                            text: fullRepresentation._bitrateSourceText || i18n("%1 kb/s", fullRepresentation._nowBitrate)
                            font.pointSize: Kirigami.Theme.smallFont.pointSize
                            color: root.accentText
                        }
                    }
                }

                ColumnLayout {
                    id: labelsCol
                    Layout.alignment: Qt.AlignHCenter
                    Layout.fillWidth: true
                    Layout.leftMargin: Kirigami.Units.largeSpacing
                    Layout.rightMargin: Kirigami.Units.largeSpacing
                    Layout.topMargin: Kirigami.Units.smallSpacing / 2
                    spacing: Kirigami.Units.smallSpacing / 2

                    PlasmaComponents3.Label {
                        Layout.alignment: Qt.AlignHCenter
                        Layout.fillWidth: true
                        horizontalAlignment: Text.AlignHCenter
                        // For a podcast the heading below carries the episode
                        // title, so this line frames it with the SHOW name
                        // ("Show › Episode") instead of repeating the title.
                        // A show with no name shows NOTHING here — falling
                        // back to currentStation would print the episode
                        // title twice, stacked.
                        text: fullRepresentation._podcastPlaying
                              ? root._podPlayingShow : root.currentStation
                        // Untrusted (station/feed-controlled) — never interpret as HTML
                        textFormat: Text.PlainText
                        visible: text !== ""
                        // At 0.6 a light theme stops at 4.13:1, even on plain white
                        opacity: Kirigami.Theme.backgroundColor.hslLightness < 0.5 ? 0.6 : 0.75
                        font.pointSize: Kirigami.Theme.smallFont.pointSize
                        font.capitalization: Font.AllUppercase
                        font.letterSpacing: 1.1
                        elide: Text.ElideRight
                        maximumLineCount: 1
                    }

                    Kirigami.Heading {
                        id: titleHeading
                        Layout.alignment: Qt.AlignHCenter
                        Layout.fillWidth: true
                        horizontalAlignment: Text.AlignHCenter
                        level: 2
                        elide: Text.ElideRight
                        maximumLineCount: ViewLogic.titleLines(nowPlayingFlick.height, titleMetrics.height)
                        wrapMode: Text.Wrap
                        FontMetrics { id: titleMetrics; font: titleHeading.font }
                        // Untrusted (ICY title / station name) — never interpret as HTML
                        textFormat: Text.PlainText
                        text: {
                            if (root.trackTitle) return root.trackTitle
                            if (root.currentStation) return root.currentStation
                            return ""
                        }
                        transform: Translate { id: titleShift; y: 0 }
                        onTextChanged: titleReveal.restart()

                        ParallelAnimation {
                            id: titleReveal
                            NumberAnimation { target: titleHeading; property: "opacity"; from: 0; to: 1; duration: 380; easing.type: Easing.OutCubic }
                            NumberAnimation { target: titleShift; property: "y"; from: Kirigami.Units.smallSpacing * 1.5; to: 0; duration: 380; easing.type: Easing.OutCubic }
                        }
                    }

                    PlasmaComponents3.Label {
                        id: artistLabel
                        Layout.alignment: Qt.AlignHCenter
                        Layout.fillWidth: true
                        horizontalAlignment: Text.AlignHCenter
                        opacity: 0.8
                        elide: Text.ElideRight
                        maximumLineCount: 1
                        text: root.trackArtist
                        // Untrusted (ICY title) — never interpret as HTML
                        textFormat: Text.PlainText
                        visible: text !== ""
                        transform: Translate { id: artistShift; y: 0 }
                        onTextChanged: artistReveal.restart()

                        ParallelAnimation {
                            id: artistReveal
                            NumberAnimation { target: artistLabel; property: "opacity"; from: 0; to: 0.8; duration: 420; easing.type: Easing.OutCubic }
                            NumberAnimation { target: artistShift; property: "y"; from: Kirigami.Units.smallSpacing; to: 0; duration: 420; easing.type: Easing.OutCubic }
                        }
                    }

                    PlasmaComponents3.Label {
                        Layout.alignment: Qt.AlignHCenter
                        horizontalAlignment: Text.AlignHCenter
                        opacity: 0.55
                        font.pointSize: Kirigami.Theme.smallFont.pointSize
                        font.italic: true
                        text: i18n("Nothing playing")
                        visible: !isPlaying() && root.currentStation === ""
                    }
                }

                RowLayout {
                    id: transportRow
                    Layout.alignment: Qt.AlignHCenter
                    Layout.topMargin: Kirigami.Units.smallSpacing
                    spacing: Kirigami.Units.largeSpacing * 1.5

                    CircleButton {
                        Layout.alignment: Qt.AlignVCenter
                        implicitWidth: Kirigami.Units.gridUnit * 3
                        implicitHeight: implicitWidth
                        iconName: "media-skip-backward"
                        iconScale: 0.5
                        // A podcast episode is a file, not a dial position —
                        // "previous station" here would yank the listener onto
                        // the radio. The ±skip row below owns episode movement.
                        visible: !fullRepresentation._podcastPlaying && !fullRepresentation._tonePlaying
                        enabledState: stationsModel.count > 1
                        tooltipText: i18n("Previous station")
                        onClicked: {
                            let idx = lastPlay - 1
                            if (idx < 0) idx = stationsModel.count - 1
                            lastPlay = idx
                            refreshServer(idx)
                        }
                    }

                    CircleButton {
                        Layout.alignment: Qt.AlignVCenter
                        implicitWidth: Kirigami.Units.gridUnit * 4.5
                        implicitHeight: implicitWidth
                        // The face is what a press does (TransportLogic.face,
                        // asked of the facts the press itself is answered
                        // from): a Pause where something is set down for
                        // later, a Stop on live radio and on a cast.
                        iconName: root.bigFace === "pause" ? "media-playback-pause" : (root.bigFace === "stop" ? "media-playback-stop" : "media-playback-start")
                        iconScale: 0.45
                        primary: true
                        glowPulse: fullRepresentation._streamActive && root.view === 1 && root.faceShown && !root.thrifty
                        enabledState: root.canPlay
                        tooltipText: root.bigFace === "pause" ? i18n("Pause") : (root.bigFace === "stop" ? i18n("Stop") : i18n("Play"))
                        // While audible: pause into the timeshift buffer
                        // when one is ready, stop otherwise (preview and
                        // cast included), and an episode or a file is kept
                        // for the next press. Silent: resume the parked
                        // shift, or whatever was heard last.
                        onClicked: root.transport("PlayPause")
                    }

                    CircleButton {
                        Layout.alignment: Qt.AlignVCenter
                        implicitWidth: Kirigami.Units.gridUnit * 3
                        implicitHeight: implicitWidth
                        iconName: "media-skip-forward"
                        iconScale: 0.5
                        visible: !fullRepresentation._podcastPlaying && !fullRepresentation._tonePlaying
                        enabledState: stationsModel.count > 1
                        tooltipText: i18n("Next station")
                        onClicked: {
                            let idx = lastPlay + 1
                            if (idx >= stationsModel.count) idx = 0
                            lastPlay = idx
                            refreshServer(idx)
                        }
                    }

                    CircleButton {
                        Layout.alignment: Qt.AlignVCenter
                        implicitWidth: Kirigami.Units.gridUnit * 3
                        implicitHeight: implicitWidth
                        iconName: "media-playback-stop"
                        iconScale: 0.5
                        // The big button is a Pause on any station with a
                        // buffer behind it, and a Play while a quiet one waits
                        // for its next knock. In both states nothing on this
                        // tab meant "off", and a pause is not off: it holds the
                        // connection and keeps the capture running.
                        // It sits after the skip pair rather than inside it so
                        // the three controls a listener already knows stay put.
                        visible: TransportLogic.stopOffered(isPlaying(), root._casting,
                                                            root._wantsPlaying, root._tsPaused, root.tsShifted,
                                                            root.bigFace === "pause", root._pausedFile !== null)
                        tooltipText: i18n("Stop")
                        onClicked: stopWithFade()
                    }
                }

                // Seek row — local playback only (podcast episodes, My Music
                // tracks). A radio stream has no position to hold; the LIVE
                // pill already owns that story.
                RowLayout {
                    id: seekRow
                    Layout.fillWidth: true
                    Layout.leftMargin: Kirigami.Units.largeSpacing * 2
                    Layout.rightMargin: Kirigami.Units.largeSpacing * 2
                    visible: fullRepresentation._localPlayback && !fullRepresentation._tonePlaying && playMusic.duration > 0
                    spacing: Kirigami.Units.smallSpacing

                    PlasmaComponents3.Label {
                        text: PodcastLogic.fmtTime(playMusic.position / 1000)
                        font.pointSize: Kirigami.Theme.smallFont.pointSize
                        opacity: 0.75
                    }
                    QQC2.Slider {
                        id: seekSlider
                        Layout.fillWidth: true
                        from: 0
                        to: Math.max(1, playMusic.duration)
                        stepSize: 5000
                        // Plasma's style draws a tick for each step, 720 on an hour's episode. Its own
                        // switch for them is too new to name: an older Kirigami would not load the popup.
                        Component.onCompleted: if (background && "activeControl" in background) background["activeControl"] = ""
                        Accessible.name: i18n("Seek")
                        // While the hand is on the slider, the hand leads;
                        // the player follows only on release. Keyboard steps
                        // arrive as onMoved without a press and apply at once.
                        Binding on value {
                            when: !seekSlider.pressed
                            value: playMusic.position
                        }
                        onPressedChanged: if (!pressed) playMusic.position = value
                        onMoved: if (!pressed) playMusic.position = value
                    }
                    PlasmaComponents3.Label {
                        text: PodcastLogic.fmtTime(playMusic.duration / 1000)
                        font.pointSize: Kirigami.Theme.smallFont.pointSize
                        opacity: 0.75
                    }
                }

                // Episode controls — skip within the track and set the speed.
                // Local playback only (episodes, My Music files): a radio
                // stream has no position to skip and always plays at 1x.
                RowLayout {
                    id: episodeControls
                    Layout.alignment: Qt.AlignHCenter
                    Layout.fillWidth: false; Layout.maximumWidth: fullRepresentation.width   // never cut at the sides
                    visible: fullRepresentation._localPlayback && !fullRepresentation._tonePlaying && playMusic.duration > 0
                    spacing: Kirigami.Units.largeSpacing

                    CircleButton {
                        Layout.alignment: Qt.AlignVCenter
                        implicitWidth: Kirigami.Units.gridUnit * 2.2
                        implicitHeight: implicitWidth
                        iconName: "media-seek-backward"
                        iconScale: 0.5
                        tooltipText: i18n("Skip back 15 seconds")
                        onClicked: root.podcastSkip(-15)
                    }

                    // Speed chip — cycles 0.8 → 1 → 1.25 → 1.5 → 1.75 → 2 → 0.8.
                    // Remembered per show; pitch-preserved where the backend can.
                    QQC2.Button {
                        Layout.alignment: Qt.AlignVCenter
                        implicitHeight: Kirigami.Units.gridUnit * 1.9
                        flat: true
                        text: PodcastLogic.fmtRate(root.podcastRate)
                        font.weight: root.podcastRate !== 1.0 ? Font.Bold : Font.Normal
                        Accessible.name: i18n("Playback speed")
                        PlasmaComponents3.ToolTip { text: i18n("Playback speed — tap to change") }
                        onClicked: root.cyclePodcastRate()
                        contentItem: PlasmaComponents3.Label {
                            text: parent.text
                            font: parent.font
                            horizontalAlignment: Text.AlignHCenter
                            verticalAlignment: Text.AlignVCenter
                            color: root.podcastRate !== 1.0 ? root.accentBrightText
                                                            : Kirigami.Theme.textColor
                        }
                    }

                    CircleButton {
                        Layout.alignment: Qt.AlignVCenter
                        implicitWidth: Kirigami.Units.gridUnit * 2.2
                        implicitHeight: implicitWidth
                        iconName: "media-seek-forward"
                        iconScale: 0.5
                        tooltipText: i18n("Skip forward 30 seconds")
                        onClicked: root.podcastSkip(30)
                    }

                    // Chapters — the episode's own table of contents, read
                    // from the file at download time. A compact menu: pick a
                    // chapter, the needle jumps there.
                    QQC2.ComboBox {
                        visible: root._podPlayingKey !== "" && root._podChaptersCur.length > 0
                        Layout.alignment: Qt.AlignVCenter
                        Layout.fillWidth: true; Layout.minimumWidth: Kirigami.Units.gridUnit * 2   // gives way first
                        Layout.maximumWidth: Kirigami.Units.gridUnit * 11
                        displayText: i18n("Chapters")
                        Accessible.name: i18n("Chapters")
                        model: {
                            var rows = []
                            for (var i = 0; i < root._podChaptersCur.length; i++) {
                                var c = root._podChaptersCur[i]
                                rows.push(PodcastLogic.fmtTime(c[0])
                                          + (c[1] !== "" ? "  " + c[1] : ""))
                            }
                            return rows
                        }
                        onActivated: (idx) => {
                            var c = root._podChaptersCur[idx]
                            if (!c) return
                            // Clamped: a bogus mark past the end must not
                            // slam the needle into EndOfMedia and "finish"
                            // the episode.
                            var t = c[0] * 1000
                            if (playMusic.duration > 0)
                                t = Math.min(t, Math.max(0, playMusic.duration - 2000))
                            playMusic.position = t
                        }
                    }

                    // Skip-silence toggle: dead air under the needle is
                    // jumped, not sat through. Precomputed per file at
                    // download time (ffmpeg), applied by seeking — no
                    // resampling, no pitch games. Only shown for episodes
                    // whose map exists (no ffmpeg → no chip, honestly).
                    CircleButton {
                        Layout.alignment: Qt.AlignVCenter
                        visible: root._podPlayingKey !== "" && root._podSilCur.length > 0
                        implicitWidth: Kirigami.Units.gridUnit * 2.2
                        implicitHeight: implicitWidth
                        iconName: "media-playback-paused-symbolic"
                        iconScale: 0.5
                        checkable: true
                        checked: Plasmoid.configuration.podcastSkipSilence === true
                        opacity: checked ? 1.0 : 0.6
                        tooltipText: checked
                                     ? i18n("Skipping silences — tap to keep them")
                                     : i18n("Skip silences in this episode")
                        onClicked: Plasmoid.configuration.podcastSkipSilence =
                                       !(Plasmoid.configuration.podcastSkipSilence === true)
                    }
                }

                RowLayout {
                    id: actionsRow
                    Layout.alignment: Qt.AlignHCenter
                    // Station/track actions — favourite, vote, YouTube, record.
                    // None of them fit a podcast episode (you don't "favourite" or
                    // "record" a downloaded file), so an episode shows its own row.
                    // A recording left running keeps the row: its button ends it.
                    visible: (root.currentStation !== "" || root.recording && !root._recScheduled)
                             && !fullRepresentation._podcastPlaying && !fullRepresentation._tonePlaying
                    spacing: Kirigami.Units.largeSpacing

                    // Search the currently playing track on YouTube
                    CircleButton {
                        visible: !listPage.simpleView
                        Layout.alignment: Qt.AlignVCenter
                        implicitWidth: Kirigami.Units.gridUnit * 2.4
                        implicitHeight: implicitWidth
                        iconName: "globe"
                        iconScale: 0.55
                        enabledState: root.trackTitle !== "" || (root.title !== Plasmoid.title && root.title !== "")
                        tooltipText: i18n("Search this track on YouTube")
                        onClicked: root.youtubeOpenSearch()
                    }

                    CircleButton {
                        readonly property bool previewing: root._previewUrl !== ""
                        Layout.alignment: Qt.AlignVCenter
                        implicitWidth: Kirigami.Units.gridUnit * 2.4
                        implicitHeight: implicitWidth
                        iconName: !previewing && root.isFavorite(root.currentStation) ? "favorite" : "non-starred-symbolic"
                        iconScale: 0.55
                        checkable: true
                        checked: !previewing && root.isFavorite(root.currentStation)
                        // A My Music file's name is no station: starring it made a favourite nothing carries.
                        enabledState: !fullRepresentation._localPlayback && (!previewing || root._previewSaveUrl !== "") && root.currentStation !== ""
                        tooltipText: {
                            if (previewing) return i18n("Add to my stations + favorites")
                            return root.isFavorite(root.currentStation) ? i18n("Remove from favorites") : i18n("Add to favorites")
                        }
                        onClicked: {
                            if (previewing) {
                                // The uuid rides along: a station saved
                                // without its directory identity can only
                                // ever be healed by name-guessing. And the
                                // LIVE address is what gets saved — after a
                                // rescue rung the row's own url is the dead
                                // one, and starring it used to persist a
                                // corpse that errored seconds after a
                                // perfectly good listen.
                                const station = root._lastAudition
                                if (!station || root._previewSaveUrl === "") return
                                root.addStationToList(station.name || station.url, root._previewSaveUrl,
                                                      root.currentStationFavicon || station.favicon, true,
                                                      station.uuid, station.codec, station.bitrate, station.country)
                            } else {
                                root.toggleFavorite(root.currentStation)
                            }
                        }
                    }

                    // ❤️ — like the current song (local list on the My Music page)
                    CircleButton {
                        readonly property bool liked: root.isCurrentTrackLiked()
                        visible: !listPage.simpleView
                        Layout.alignment: Qt.AlignVCenter
                        implicitWidth: Kirigami.Units.gridUnit * 2.4
                        implicitHeight: implicitWidth
                        iconName: "love"
                        iconScale: 0.55
                        checkable: true
                        checked: liked
                        enabledState: root.trackTitle !== ""
                        tooltipText: liked ? i18n("Remove from liked songs")
                                           : i18n("Like this song (saved to My Music)")
                        onClicked: root.toggleLikeCurrent()
                    }

                    // 👍 — vote for the station on radio-browser.info: raises
                    // its ranking in the worldwide catalog every app searches.
                    CircleButton {
                        readonly property bool voted: root._voteStatus === "voted"
                        visible: !listPage.simpleView
                        Layout.alignment: Qt.AlignVCenter
                        implicitWidth: Kirigami.Units.gridUnit * 2.4
                        implicitHeight: implicitWidth
                        iconName: "arrow-up-double"
                        iconScale: 0.55
                        // Not checkable: one-shot action button (same rule as
                        // download); checked only drives the "voted" visual.
                        checked: voted
                        // An audition votes through the identity its search
                        // row carried; a saved station through its entry.
                        enabledState: root.currentStation !== "" && root._voteStatus === ""
                                      && (root._previewUrl !== ""
                                          ? root._previewUuid !== ""
                                          : root._currentOrigUrl !== "")
                        tooltipText: {
                            if (voted) return i18n("Vote sent — thank you for supporting the station!")
                            if (root._voteStatus === "busy") return i18n("Sending the vote…")
                            return i18n("Vote for this station in the worldwide catalog")
                        }
                        onClicked: root.voteCurrentStation()
                    }

                    // Download the currently playing track (yt-dlp, format from settings)
                    CircleButton {
                        visible: !listPage.simpleView
                        Layout.alignment: Qt.AlignVCenter
                        implicitWidth: Kirigami.Units.gridUnit * 2.4
                        implicitHeight: implicitWidth
                        iconName: root.downloading ? "view-refresh" : "download"
                        iconScale: 0.55
                        // Not checkable: one-shot action button; checked only drives the
                        // "downloading" visual, it is not a user-togglable state.
                        checked: root.downloading
                        // && faceShown: the infinite pulse ring must not tick in a hidden popup
                        glowPulse: root.downloading && root.faceShown && !root.thrifty
                        enabledState: !root.downloading && (root.trackTitle !== "" || (root.title !== Plasmoid.title && root.title !== ""))
                        tooltipText: root.downloading
                                     ? i18n("Downloading…")
                                     : i18n("Find and download this track (for offline listening)")
                        onClicked: root.downloadCurrentTrack()
                    }

                    // ● REC — capture the live stream to ~/Music/OnAir (bit-exact copy)
                    CircleButton {
                        visible: !listPage.simpleView || root.recording
                        // !fadeOutAnimation.running: during a stop fade the stream is
                        // still "playing" — starting a REC there would outlive the stop
                        readonly property bool canRec: isPlaying() && !fadeOutAnimation.running
                                                       && root.canRecordUrl(root.upstreamSourceString())
                        Layout.alignment: Qt.AlignVCenter
                        implicitWidth: Kirigami.Units.gridUnit * 2.4
                        implicitHeight: implicitWidth
                        iconName: "media-record"
                        iconScale: 0.55
                        checkable: true
                        checked: root.recording
                        checkedColor: "#E0463C"
                        checkedIconColor: "#FFFFFF"
                        // && faceShown: recordings run for hours — the pulse ring must
                        // not keep plasmashell's animation timer alive popup-closed
                        glowPulse: root.recording && root.faceShown && !root.thrifty
                        enabledState: root.recording ? !root._recScheduled : canRec
                        tooltipText: {
                            if (root.recording && root._recScheduled)
                                return i18n("A scheduled recording is running (%1)", root._recStationName)
                            if (root.recording)
                                return root.recOnDisk ? i18n("Recording %1 — click to stop", root.recCounterText()) : i18n("%1 — connecting…", i18n("Recording"))
                            if (!canRec && isPlaying())
                                return i18n("This source cannot be recorded")
                            return i18n("Record this station (personal use only)")
                        }
                        onClicked: root.recording ? root.recStop() : root.recStartCurrent()
                    }
                }

                // Episode actions — shown in place of the station row when a
                // podcast plays: mark heard, and jump to the show it belongs to.
                RowLayout {
                    id: podcastActionsRow
                    Layout.alignment: Qt.AlignHCenter
                    visible: fullRepresentation._podcastPlaying
                    spacing: Kirigami.Units.largeSpacing

                    CircleButton {
                        readonly property bool heard: {
                            root._podPlayedRev
                            return root._podPlayingKey !== ""
                                   && root.isEpisodePlayed(root._podPlayingKey, root._currentEpisodeFeed)
                        }
                        Layout.alignment: Qt.AlignVCenter
                        implicitWidth: Kirigami.Units.gridUnit * 2.4
                        implicitHeight: implicitWidth
                        iconName: heard ? "edit-undo" : "checkmark"
                        iconScale: 0.55
                        enabledState: root._podPlayingKey !== ""
                        tooltipText: heard ? i18n("Mark as unplayed")
                                           : i18n("Mark as played")
                        onClicked: root.toggleEpisodePlayed(root._podPlayingKey, root._currentEpisodeFeed)
                    }

                    CircleButton {
                        Layout.alignment: Qt.AlignVCenter
                        implicitWidth: Kirigami.Units.gridUnit * 2.4
                        implicitHeight: implicitWidth
                        iconName: "application-rss+xml"
                        iconScale: 0.55
                        enabledState: root._currentEpisodeFeed !== ""
                        tooltipText: i18n("Go to this show")
                        // With the Podcasts tab switched off this jump has
                        // nowhere to land — the hidden-page guard would walk
                        // the click on to Timers, a page nobody asked for,
                        // with the feed fetch already fired for nothing.
                        visible: root.viewVisible(3)
                        onClicked: {
                            // Open the Podcasts tab; load the show if it is not
                            // already the one on screen. The playing episode
                            // already KNOWS its show name and cover — hand them
                            // over, so the header doesn't regress to
                            // placeholders while the feed reloads.
                            if (root._currentEpisodeFeed !== ""
                                && root.podcastEpisodesFor !== root._currentEpisodeFeed)
                                root.loadPodcastFeed(root._currentEpisodeFeed,
                                                     root._podPlayingShow, root._podPlayingArt)
                            root.view = 3
                        }
                    }
                }

                // Bottom breather — twin of the top one, so the content stays
                // centred and any leftover height splits evenly above/below.
                Item { Layout.fillHeight: true; Layout.fillWidth: true }
            }
        }

        // ── PAGE 3: My Music — downloaded tracks for offline use ────────
        ColumnLayout {
            id: libraryPage; enabled: ViewLogic.pageLive(libraryPage, swipeView) || histGrip.pressed
            // History header shows either the play history or the liked songs
            property bool showLiked: false
            spacing: 0

            // The Recently-played / Liked list shares the page with the
            // downloaded-files list below it, split by a drag divider. Its
            // height is user-set (0 = auto, the first few rows), clamped so
            // the files section below always keeps room. Remembered per config.
            // Two lines of text to a row, also where the font is a large one
            readonly property real _histRowH: Math.max(Kirigami.Units.gridUnit * 2.3, histLine.height * 2 + Kirigami.Units.smallSpacing)
            FontMetrics { id: histLine; font: Kirigami.Theme.smallFont }
            readonly property int _histCount: showLiked ? likedModel.count : historyModel.count
            property real _userHistH: 0
            Component.onCompleted: _userHistH = Plasmoid.configuration.historyPanelHeight
            readonly property real _histMaxH: Math.max(_histRowH,
                libraryPage.height - Kirigami.Units.gridUnit * 11)
            readonly property real _histH: _histCount === 0 ? 0
                : Math.min(_histMaxH, _userHistH > 0
                    ? Math.max(_histRowH, _userHistH)
                    : Math.min(_histCount, 4) * _histRowH)

            // The bridge to the podcast downloads: episodes land in their
            // own Podcasts/ folder, which this page's file list deliberately
            // does not walk — without this row a fresh download looked like
            // it went nowhere. One tap opens the Downloaded view over there.
            PlasmaComponents3.ItemDelegate {
                Layout.fillWidth: true
                Layout.leftMargin: Kirigami.Units.smallSpacing
                Layout.rightMargin: Kirigami.Units.smallSpacing
                Layout.topMargin: Kirigami.Units.smallSpacing
                // ...and only while the Podcasts tab is on: with it hidden
                // the guard would walk this tap on to Timers, and the
                // downloadsMode flag it sets would linger for a later
                // re-enable to trip over.
                visible: podcastFolder.count > 0 && root.viewVisible(3)
                implicitHeight: Kirigami.Units.gridUnit * 2.2
                hoverEnabled: true
                Accessible.name: i18n("Podcast downloads (%1)", podcastFolder.count)
                Accessible.role: Accessible.Button
                background: Rectangle {
                    anchors.fill: parent
                    radius: Kirigami.Units.smallSpacing * 1.5
                    color: parent.hovered ? Qt.alpha(root.accent, 0.10)
                                          : Qt.alpha(Kirigami.Theme.textColor, 0.045)
                    border.width: 1
                    border.color: Qt.alpha(Kirigami.Theme.textColor, 0.06)
                }
                contentItem: RowLayout {
                    spacing: Kirigami.Units.smallSpacing * 1.5
                    Kirigami.Icon {
                        Layout.leftMargin: Kirigami.Units.smallSpacing * 1.5
                        Layout.preferredWidth: Kirigami.Units.iconSizes.smallMedium
                        Layout.preferredHeight: Kirigami.Units.iconSizes.smallMedium
                        source: "folder-download"
                        opacity: 0.8
                    }
                    PlasmaComponents3.Label {
                        Layout.fillWidth: true
                        text: i18n("Podcast downloads (%1)", podcastFolder.count)
                        elide: Text.ElideRight
                    }
                    Kirigami.Icon {
                        Layout.rightMargin: Kirigami.Units.smallSpacing
                        Layout.preferredWidth: Kirigami.Units.iconSizes.small
                        Layout.preferredHeight: Kirigami.Units.iconSizes.small
                        source: "go-next"
                        opacity: 0.6
                    }
                }
                onClicked: {
                    podcastPage.downloadsMode = true
                    podcastPage.trendingMode = false
                    // An open show or a typed search would cover the downloads
                    root.podcastEpisodesFor = ""
                    root.podcastFeedError = ""
                    podSearchField.clear()
                    root.view = 3
                }
            }

            FolderListModel {
                id: musicFolder
                // NOT bound to downloadDirPath directly: FolderListModel
                // silently falls back to the working directory (the user's
                // HOME under plasmashell) when its folder doesn't exist — or
                // isn't set — so on a fresh install My Music listed the whole
                // home directory (issue #3). The folder is applied only after
                // main.qml's mkdir -p confirms it exists; until then the
                // match-nothing filter keeps the model empty.
                // .aac/.mka are what stream recordings produce (-c copy keeps
                // the original codec; unknown codecs land in a Matroska file)
                readonly property var libraryFilters: ["*.mp3", "*.opus", "*.m4a", "*.ogg", "*.flac", "*.aac", "*.mka", "*.wav", "*.mp4", "*.webm"]
                nameFilters: ["#pending#"]
                showDirs: false
                sortField: FolderListModel.Time
                sortReversed: false

                function pointAtLibrary() {
                    nameFilters = libraryFilters;
                    folder = PathLogic.folderModelUrl(root.downloadDirPath);
                }

                // The popup (and this model) is created lazily on first open —
                // the ready signal may have fired long before, hence the latch.
                Component.onCompleted: if (root._musicDirEnsured) pointAtLibrary()
            }

            // Sibling, not a child: FolderListModel has no default property,
            // so nesting anything inside it fails to load at parse time.
            Connections {
                target: root
                function onMusicDirReady() { musicFolder.pointAtLibrary() }
                function onViewChanged() { if (root.view !== 2) librarySelection.selectFile(""); }
            }

            LibraryReveal {
                id: librarySelection
                folderModel: musicFolder
                onLocated: index => {
                    libraryView.currentIndex = index;
                    libraryView.positionViewAtIndex(index, ListView.Contain);
                    if (libraryView.currentItem) libraryView.currentItem.forceActiveFocus();
                }
            }

            // In-progress download bar
            Rectangle {
                Layout.fillWidth: true
                Layout.margins: Kirigami.Units.smallSpacing
                visible: root.downloading
                implicitHeight: dlRow.implicitHeight + Kirigami.Units.smallSpacing * 2
                radius: Kirigami.Units.smallSpacing * 1.5
                color: Qt.alpha(root.accent, 0.1)
                border.width: 1
                border.color: Qt.alpha(root.accent, 0.4)

                RowLayout {
                    id: dlRow
                    anchors.fill: parent
                    anchors.margins: Kirigami.Units.smallSpacing
                    spacing: Kirigami.Units.smallSpacing

                    EqBars {
                        Layout.alignment: Qt.AlignVCenter
                        visible: root.downloading
                        animating: visible && root.faceShown && !root.thrifty
                        bars: 3
                        barWidth: 3
                        minHeight: 4
                        maxHeight: Kirigami.Units.gridUnit * 0.9
                        barColor: root.accentBright
                    }
                    PlasmaComponents3.Label {
                        Layout.fillWidth: true
                        text: i18n("Downloading: %1", root._dlCurrentQuery || "…")
                        // Untrusted (derived from the ICY title) — never interpret as HTML
                        textFormat: Text.PlainText
                        elide: Text.ElideRight
                        maximumLineCount: 1
                        color: root.accentText
                        font.pointSize: Kirigami.Theme.smallFont.pointSize
                    }
                }
            }

            // In-progress recording bar — same pattern as the download bar,
            // in the signature REC red
            Rectangle {
                Layout.fillWidth: true
                Layout.margins: Kirigami.Units.smallSpacing
                visible: root.recording
                implicitHeight: recRow.implicitHeight + Kirigami.Units.smallSpacing * 2
                radius: Kirigami.Units.smallSpacing * 1.5
                color: Qt.alpha("#E0463C", 0.1)
                border.width: 1
                border.color: Qt.alpha("#E0463C", 0.45)

                RowLayout {
                    id: recRow
                    anchors.fill: parent
                    anchors.margins: Kirigami.Units.smallSpacing
                    spacing: Kirigami.Units.smallSpacing

                    EqBars {
                        Layout.alignment: Qt.AlignVCenter
                        visible: root.recording
                        animating: visible && root.faceShown && !root.thrifty
                        bars: 3
                        barWidth: 3
                        minHeight: 4
                        maxHeight: Kirigami.Units.gridUnit * 0.9
                        barColor: "#E0463C"
                    }
                    PlasmaComponents3.Label {
                        Layout.fillWidth: true
                        text: "● REC " + root.recCounterText() + " · " + root._recStationName
                        textFormat: Text.PlainText
                        elide: Text.ElideRight
                        maximumLineCount: 1
                        color: root.recordRedText
                        font.pointSize: Kirigami.Theme.smallFont.pointSize
                    }
                    CircleButton {
                        implicitWidth: Kirigami.Units.gridUnit * 1.7
                        implicitHeight: implicitWidth
                        iconName: "media-playback-stop"
                        iconScale: 0.5
                        tooltipText: i18n("Stop recording")
                        onClicked: root.recStop()
                    }
                }
            }

            // Recently played tracks — can be downloaded AFTER THE FACT
            RowLayout {
                Layout.fillWidth: true
                Layout.leftMargin: Kirigami.Units.smallSpacing
                Layout.rightMargin: Kirigami.Units.smallSpacing
                Layout.topMargin: Kirigami.Units.smallSpacing
                spacing: Kirigami.Units.smallSpacing
                visible: historyModel.count > 0 || likedModel.count > 0

                Kirigami.Icon {
                    source: libraryPage.showLiked ? "love" : "view-history"
                    Layout.preferredWidth: Kirigami.Units.iconSizes.medium
                    Layout.preferredHeight: Kirigami.Units.iconSizes.medium
                    color: root.accent
                }
                PlasmaComponents3.Label {
                    Layout.fillWidth: true; elide: Text.ElideRight
                    text: i18n("%1 (%2)",
                               libraryPage.showLiked ? i18n("Liked songs") : i18n("Recently played"),
                               libraryPage.showLiked ? likedModel.count : historyModel.count)
                    font.weight: Font.DemiBold
                    font.pointSize: Kirigami.Theme.smallFont.pointSize
                    color: root.accentText
                }
                // ❤️/🕐 — flip between the play history and the liked songs
                CircleButton {
                    implicitWidth: Kirigami.Units.gridUnit * 1.8
                    implicitHeight: implicitWidth
                    iconName: libraryPage.showLiked ? "view-history" : "love"
                    iconScale: 0.55
                    checkable: true
                    checked: libraryPage.showLiked
                    opacity: 0.7
                    tooltipText: libraryPage.showLiked ? i18n("Show play history")
                                                       : i18n("Show liked songs")
                    onClicked: libraryPage.showLiked = !libraryPage.showLiked
                }
                CircleButton {
                    implicitWidth: Kirigami.Units.gridUnit * 1.8
                    implicitHeight: implicitWidth
                    visible: !libraryPage.showLiked
                    iconName: "edit-clear-history"
                    iconScale: 0.55
                    opacity: 0.6
                    tooltipText: i18n("Clear history")
                    onClicked: root.clearHistory()
                }
            }

            PlasmaComponents3.ScrollView {
                Layout.fillWidth: true
                Layout.preferredHeight: libraryPage._histH
                visible: libraryPage._histCount > 0
                PlasmaComponents3.ScrollBar.horizontal.policy: PlasmaComponents3.ScrollBar.AlwaysOff

                contentItem: ListView {
                    id: historyView
                    leftMargin: Kirigami.Units.smallSpacing
                    rightMargin: Kirigami.Units.smallSpacing
                    model: libraryPage.showLiked ? likedModel : historyModel
                    boundsBehavior: Flickable.StopAtBounds
                    clip: true
                    spacing: 2

                    delegate: Item {
                        id: histItem
                        required property var model
                        width: historyView.width - historyView.leftMargin - historyView.rightMargin
                        height: libraryPage._histRowH - historyView.spacing

                        // Keyboard + screen-reader access — the row is otherwise
                        // reachable only with a pointer (same pattern as web rows)
                        activeFocusOnTab: true
                        Accessible.role: Accessible.Button
                        Accessible.name: i18n("Search YouTube for %1", (histItem.model.artist ? histItem.model.artist + " " : "") + histItem.model.trackName)
                        Accessible.onPressAction: root.youtubeSearchFor((histItem.model.artist ? histItem.model.artist + " " : "") + histItem.model.trackName)
                        Keys.onPressed: (event) => {
                            if (event.key === Qt.Key_Return || event.key === Qt.Key_Enter || event.key === Qt.Key_Space) {
                                root.youtubeSearchFor((histItem.model.artist ? histItem.model.artist + " " : "") + histItem.model.trackName)
                                event.accepted = true
                            }
                        }

                        Rectangle {
                            anchors.fill: parent
                            anchors.margins: 1
                            radius: Kirigami.Units.smallSpacing
                            color: histHover.hovered ? Qt.alpha(root.accent, 0.07) : Qt.alpha(Kirigami.Theme.textColor, 0.03)
                            border.width: histItem.activeFocus ? 2 : 0
                            border.color: histItem.activeFocus ? root.accent : "transparent"
                            Behavior on color { ColorAnimation { duration: Kirigami.Units.shortDuration } }

                            RowLayout {
                                anchors.fill: parent
                                anchors.leftMargin: Kirigami.Units.smallSpacing
                                anchors.rightMargin: Kirigami.Units.smallSpacing
                                spacing: Kirigami.Units.smallSpacing

                                PlasmaComponents3.Label {
                                    // Newer history entries carry a ms-epoch "ts"; a bare
                                    // "14:05" on yesterday's play reads as today's. Fixed
                                    // English months, like the UI's fixed day names. Old
                                    // entries (and liked rows) have no ts and keep the
                                    // plain time.
                                    text: {
                                        var ts = histItem.model.ts
                                        if (ts) {
                                            var d = new Date(ts)
                                            var now = new Date()
                                            if (d.getFullYear() !== now.getFullYear()
                                                || d.getMonth() !== now.getMonth()
                                                || d.getDate() !== now.getDate()) {
                                                return Qt.formatDate(d, Qt.locale(), Locale.ShortFormat)
                                                       + " " + histItem.model.when
                                            }
                                        }
                                        return histItem.model.when
                                    }
                                    opacity: 0.5
                                    font.pointSize: Kirigami.Theme.smallFont.pointSize
                                }
                                ColumnLayout {
                                    Layout.fillWidth: true
                                    spacing: 0
                                    PlasmaComponents3.Label {
                                        Layout.fillWidth: true
                                        text: (histItem.model.artist ? histItem.model.artist + " — " : "") + histItem.model.trackName
                                        // Untrusted (ICY title) — never interpret as HTML
                                        textFormat: Text.PlainText
                                        elide: Text.ElideRight
                                        maximumLineCount: 1
                                        font.pointSize: Kirigami.Theme.smallFont.pointSize
                                    }
                                    PlasmaComponents3.Label {
                                        Layout.fillWidth: true
                                        text: histItem.model.station
                                        textFormat: Text.PlainText
                                        visible: text !== ""
                                        elide: Text.ElideRight
                                        maximumLineCount: 1
                                        opacity: 0.45
                                        font.pointSize: Kirigami.Theme.smallFont.pointSize - 1
                                    }
                                }
                                CircleButton {
                                    id: histGet
                                    implicitWidth: Kirigami.Units.gridUnit * 1.7
                                    implicitHeight: implicitWidth
                                    iconName: "download"
                                    iconScale: 0.55
                                    enabledState: !root.downloading
                                    opacity: histHover.hovered ? 1.0 : 0.5
                                    tooltipText: i18n("Download this track")
                                    onClicked: root.downloadTrack(TrackLogic.preCleanTrack(
                                                   (histItem.model.artist ? histItem.model.artist + " - " : "") + histItem.model.trackName, histItem.model.station))
                                }
                                // Un-like straight from the list (liked view only)
                                CircleButton {
                                    id: histDrop
                                    implicitWidth: Kirigami.Units.gridUnit * 1.7
                                    implicitHeight: implicitWidth
                                    visible: libraryPage.showLiked
                                    iconName: "edit-delete-remove"
                                    iconScale: 0.55
                                    opacity: histHover.hovered ? 1.0 : 0.5
                                    tooltipText: i18n("Remove from liked songs")
                                    onClicked: root.removeLiked(histItem.model.index)
                                }
                            }
                        }

                        HoverHandler { id: histHover }
                        TapHandler {
                            onTapped: root.youtubeSearchFor((histItem.model.artist ? histItem.model.artist + " " : "") + histItem.model.trackName)
                        }

                        PlasmaComponents3.ToolTip {
                            visible: histHover.hovered && !histGet.pointed && !histDrop.pointed
                            text: i18n("Click = search on YouTube · ⬇ = download")
                        }
                    }
                }
            }

            // Drag divider: pull DOWN to see more recently-played rows, UP to
            // give the downloaded files more room. Double-click resets to the
            // default few rows. Only present when there is history to size.
            // The cursor is tracked in SCREEN space (the grip moves as the
            // list grows under it, so a local coordinate would feed back and
            // the size would jump).
            Item {
                Layout.fillWidth: true
                Layout.preferredHeight: Kirigami.Units.gridUnit
                visible: libraryPage._histCount > 0
                Rectangle {
                    anchors.centerIn: parent
                    width: Kirigami.Units.gridUnit * 2.5
                    height: 4
                    radius: 2
                    color: Qt.alpha(Kirigami.Theme.textColor,
                        histGrip.pressed || histGrip.containsMouse ? 0.5 : 0.22)
                }
                MouseArea {
                    id: histGrip
                    anchors.fill: parent
                    hoverEnabled: true
                    cursorShape: Qt.SizeVerCursor
                    // The page lives inside a SwipeView — without this it
                    // grabbed the vertical drag partway and the divider
                    // "stuck". preventStealing keeps the gesture here.
                    preventStealing: true
                    property real _startY: 0
                    property real _startH: 0
                    onPressed: (m) => {
                        _startY = mapToGlobal(m.x, m.y).y
                        _startH = libraryPage._histH
                    }
                    onPositionChanged: (m) => {
                        if (!pressed) return
                        var dy = mapToGlobal(m.x, m.y).y - _startY   // down = positive
                        libraryPage._userHistH = Math.max(libraryPage._histRowH,
                            Math.min(libraryPage._histMaxH, _startH + dy))
                    }
                    onReleased: Plasmoid.configuration.historyPanelHeight = Math.round(libraryPage._userHistH)
                    onDoubleClicked: {
                        libraryPage._userHistH = 0
                        Plasmoid.configuration.historyPanelHeight = 0
                    }
                }
            }

            RowLayout {
                Layout.fillWidth: true
                Layout.margins: Kirigami.Units.smallSpacing
                spacing: Kirigami.Units.smallSpacing

                Kirigami.Icon {
                    source: "folder-music"
                    Layout.preferredWidth: Kirigami.Units.iconSizes.medium
                    Layout.preferredHeight: Kirigami.Units.iconSizes.medium
                    color: root.accent
                }
                PlasmaComponents3.Label {
                    Layout.fillWidth: true
                    text: i18n("%1 (%2)", i18n("My Music"), musicFolder.count)
                    font.weight: Font.DemiBold
                    color: root.accentText
                }
                CircleButton {
                    implicitWidth: Kirigami.Units.gridUnit * 2
                    implicitHeight: implicitWidth
                    iconName: "folder-open"
                    iconScale: 0.55
                    tooltipText: i18n("Open folder in file manager")
                    onClicked: executable.exec("xdg-open '" + root.downloadDirPath.replace(/'/g, "'\\''") + "'")
                }
            }

            PlasmaComponents3.Label {
                Layout.fillWidth: true
                Layout.leftMargin: Kirigami.Units.smallSpacing
                visible: librarySelection.filePath !== "" && librarySelection.row < 0
                    && musicFolder.status === FolderListModel.Ready
                text: i18n("File no longer in My Music: %1", librarySelection.filePath.split("/").pop())
                textFormat: Text.PlainText
                wrapMode: Text.Wrap
            }

            PlasmaComponents3.ScrollView {
                Layout.fillWidth: true
                Layout.fillHeight: true
                PlasmaComponents3.ScrollBar.horizontal.policy: PlasmaComponents3.ScrollBar.AlwaysOff

                contentItem: ListView {
                    id: libraryView
                    leftMargin: Kirigami.Units.smallSpacing
                    rightMargin: Kirigami.Units.smallSpacing
                    model: musicFolder
                    boundsBehavior: Flickable.StopAtBounds
                    clip: true
                    spacing: 2

                    delegate: Item {
                        id: fileItem
                        required property int index
                        required property string fileName
                        required property string filePath
                        // FolderListModel's fileUrl is already percent-encoded — a raw
                        // "file://" + filePath breaks on '#' or '?' in the file name.
                        required property url fileUrl
                        readonly property string localUrl: fileUrl.toString()
                        // completeBaseName behaviour: strip only the LAST suffix —
                        // fileBaseName would cut "Mr. Brightside.mp3" down to "Mr".
                        readonly property string displayName: {
                            const i = fileName.lastIndexOf(".")
                            return i > 0 ? fileName.substring(0, i) : fileName
                        }
                        readonly property bool isThisPlaying: (isPlaying() || root._pausedFile !== null) && playMusic.source.toString() === localUrl
                        readonly property bool isVideo: fileName.endsWith(".mp4") || fileName.endsWith(".webm")
                        width: libraryView.width - libraryView.leftMargin - libraryView.rightMargin
                        height: Kirigami.Units.gridUnit * 3

                        // Keyboard + screen-reader access — the row is otherwise
                        // reachable only with a pointer (same pattern as web rows)
                        activeFocusOnTab: true
                        Accessible.role: Accessible.Button
                        Accessible.name: fileItem.isThisPlaying && isPlaying() ? i18n("Pause: %1", displayName) : i18n("Play: %1", displayName)
                        Accessible.onPressAction: root.playLocalFile(fileItem.localUrl, fileItem.displayName)
                        Keys.onPressed: (event) => {
                            if (event.key === Qt.Key_Return || event.key === Qt.Key_Enter || event.key === Qt.Key_Space) {
                                if (!event.isAutoRepeat) root.playLocalFile(fileItem.localUrl, fileItem.displayName)
                                event.accepted = true
                            }
                        }

                        Rectangle {
                            anchors.fill: parent
                            anchors.margins: Kirigami.Units.smallSpacing / 2
                            radius: Kirigami.Units.smallSpacing * 1.5
                            color: {
                                if (fileItem.isThisPlaying) return Qt.alpha(root.accent, 0.15)
                                if (fileHover.hovered) return Qt.alpha(root.accent, 0.07)
                                return Qt.alpha(Kirigami.Theme.textColor, 0.045)
                            }
                            border.width: fileItem.activeFocus || librarySelection.row === fileItem.index ? 2 : 1
                            border.color: {
                                if (fileItem.activeFocus || librarySelection.row === fileItem.index) return root.accent
                                if (fileItem.isThisPlaying) return Qt.alpha(root.accent, 0.55)
                                return fileHover.hovered ? Qt.alpha(root.accent, 0.25) : Qt.alpha(Kirigami.Theme.textColor, 0.06)
                            }

                            Behavior on color { ColorAnimation { duration: Kirigami.Units.shortDuration } }

                            RowLayout {
                                anchors.fill: parent
                                anchors.leftMargin: Kirigami.Units.smallSpacing * 1.5
                                anchors.rightMargin: Kirigami.Units.smallSpacing
                                spacing: Kirigami.Units.smallSpacing * 1.5

                                Rectangle {
                                    Layout.preferredWidth: Kirigami.Units.gridUnit * 2
                                    Layout.preferredHeight: Kirigami.Units.gridUnit * 2
                                    radius: width * 0.32
                                    color: fileItem.isThisPlaying ? root.accent : Qt.alpha(Kirigami.Theme.textColor, 0.1)

                                    EqBars {
                                        anchors.centerIn: parent
                                        visible: fileItem.isThisPlaying
                                        paused: root._pausedFile !== null
                                        animating: visible && root.faceShown && !root.thrifty
                                        bars: 3
                                        barWidth: 3
                                        minHeight: 4
                                        maxHeight: parent.height * 0.55
                                        barColor: root.accentTextOn
                                    }
                                    Kirigami.Icon {
                                        anchors.centerIn: parent
                                        width: parent.width * 0.55
                                        height: width
                                        source: fileItem.isVideo ? "video-x-generic" : "audio-x-generic"
                                        visible: !fileItem.isThisPlaying
                                    }
                                }

                                PlasmaComponents3.Label {
                                    Layout.fillWidth: true
                                    text: fileItem.displayName
                                    textFormat: Text.PlainText
                                    elide: Text.ElideRight
                                    maximumLineCount: 1
                                    color: fileItem.isThisPlaying ? root.accentText : Kirigami.Theme.textColor
                                    font.weight: fileItem.isThisPlaying ? Font.DemiBold : Font.Normal
                                }

                                ConfirmButton {
                                    id: fileRemoveBtn
                                    Layout.preferredWidth: Kirigami.Units.gridUnit * 1.8
                                    Layout.preferredHeight: Kirigami.Units.gridUnit * 1.8
                                    // Row focus reveals the button so Tab can reach it;
                                    // its own focus keeps it revealed once tabbed into
                                    // (fileItem is no FocusScope — both terms needed).
                                    // Faint at rest, for a finger that has no pointer to bring it up.
                                    opacity: armed ? 1.0 : ((fileHover.hovered || fileItem.activeFocus || fileRemoveBtn.activeFocus) ? 0.6 : 0.35)
                                    about: fileItem.filePath
                                    restingTip: PathLogic.recordingTrackList(fileItem.filePath)
                                                ? i18n("Delete recording and track list") : i18n("Delete file")
                                    onConfirmed: {
                                        if (fileItem.isThisPlaying) stopWithFade()
                                        var command = PathLogic.deleteLibraryFile(fileItem.filePath, PodcastLogic.shQuote)
                                        if (command) executable.exec(command)
                                    }
                                    Behavior on opacity { NumberAnimation { duration: Kirigami.Units.shortDuration } }
                                }
                            }
                        }

                        HoverHandler { id: fileHover }
                        TapHandler {
                            onTapped: root.playLocalFile(fileItem.localUrl, fileItem.displayName)
                        }
                    }

                    Column {
                        anchors.centerIn: parent; anchors.verticalCenterOffset: Math.min(0, (parent.height - height) / 2)
                        width: parent.width - Kirigami.Units.largeSpacing * 2
                        visible: musicFolder.count === 0
                        spacing: Kirigami.Units.smallSpacing

                        Kirigami.Icon {
                            anchors.horizontalCenter: parent.horizontalCenter
                            source: "folder-music"
                            width: Kirigami.Units.iconSizes.huge
                            height: width
                            opacity: parent.y < 0 ? 0 : 0.4
                        }
                        PlasmaComponents3.Label {
                            anchors.horizontalCenter: parent.horizontalCenter
                            horizontalAlignment: Text.AlignHCenter
                            width: parent.width
                            wrapMode: Text.Wrap
                            text: i18n("Nothing here yet")
                            font.weight: Font.DemiBold
                            opacity: 0.7
                        }
                        PlasmaComponents3.Label {
                            anchors.horizontalCenter: parent.horizontalCenter
                            horizontalAlignment: Text.AlignHCenter
                            width: parent.width
                            wrapMode: Text.Wrap
                            font.pointSize: Kirigami.Theme.smallFont.pointSize
                            opacity: 0.55
                            text: i18n("When a good song plays on the radio, press ⬇ — it will be saved here for offline listening")
                        }
                    }
                }
            }
        }


        // ── PAGE 4: Podcasts — search, subscribe, download, resume ──────
        // Download-first: an episode is a file in Music/OnAir/Podcasts and
        // plays through the local road (seek, resume, no live-stream
        // machinery). The show search is the keyless iTunes directory; the
        // feed itself is fetched and parsed by the gated PodcastLogic.
        ColumnLayout {
            id: podcastPage; enabled: ViewLogic.pageLive(podcastPage, swipeView)
            spacing: 0

            readonly property bool showingEpisodes: root.podcastEpisodesFor !== ""
            readonly property bool searching: podSearchField.text.trim() !== ""
            // The query is a feed URL, not directory text: the directories are
            // skipped and the shows view offers to open the feed directly — so
            // any podcast reachable by its RSS address works, not just
            // directory hits.
            readonly property bool searchIsUrl: /^https?:\/\//i.test(podSearchField.text.trim())
            // Charts mode: the shows view lists the worldwide hot list
            // instead of the subscriptions. Typing a search overrides it.
            property bool trendingMode: false
            // Downloaded mode: the cross-show collection of every episode
            // file on disk — the answer to "where did my download go".
            // Exclusive with the charts; typing a search overrides both.
            property bool downloadsMode: false
            // While a query is live the search has TWO answers — shows,
            // and single episodes across every show. This picks the pane.
            property bool epSearchMode: false
            // Episode filter: 0 = all, 1 = unplayed (fresh + in-progress).
            // Applied at feed-load and on an explicit filter change, NOT on
            // every played-mark, so a row never vanishes under a mid-scroll.
            property int episodeFilter: 0
            // Which episode's notes are expanded — one at a time.
            property string expandedEpisodeKey: ""

            // The filtered episodes the list shows. Rebuilt from the parsed
            // model through the tested EpisodeState.matchesFilter.
            ListModel { id: podEpisodesFiltered }
            function rebuildEpisodes() {
                podEpisodesFiltered.clear()
                for (var i = 0; i < podcastEpisodesModel.count; i++) {
                    var e = podcastEpisodesModel.get(i)
                    var st = root.episodeState(PodcastLogic.episodeKey(e.guid, e.url), root.podcastEpisodesFor)
                    if (EpisodeState.matchesFilter(st, podcastPage.episodeFilter))
                        podEpisodesFiltered.append(e)
                }
            }
            Connections {
                target: podcastEpisodesModel
                function onCountChanged() { podcastPage.rebuildEpisodes() }
            }
            onEpisodeFilterChanged: rebuildEpisodes()
            // The source model lives on the root and outlives this page; if
            // the popup is reopened on an already-loaded show (no count
            // change), rebuild so the list is never blank.
            onShowingEpisodesChanged: if (showingEpisodes) rebuildEpisodes()
            Component.onCompleted: if (podcastEpisodesModel.count > 0) rebuildEpisodes()

            // The downloaded-episodes ledger. Gated on the same latch as
            // My Music: a FolderListModel pointed at a missing folder
            // silently lists $HOME (issue #3's lesson).
            FolderListModel {
                id: podcastFolder
                readonly property var podFilters: ["*.mp3", "*.m4a", "*.aac", "*.ogg",
                                                   "*.opus", "*.oga", "*.flac", "*.wav"]
                nameFilters: ["#pending#"]
                showDirs: false

                function pointAtPodcasts() {
                    nameFilters = podFilters;
                    folder = PathLogic.folderModelUrl(root.downloadDirPath + "/Podcasts");
                }

                Component.onCompleted: if (root._musicDirEnsured) pointAtPodcasts()
                // With the last file gone the downloads button hides, and an
                // empty downloads list would leave no way back to the shows
                onCountChanged: if (count === 0) podcastPage.downloadsMode = false
            }
            Connections {
                target: root
                function onMusicDirReady() { podcastFolder.pointAtPodcasts() }
            }

            // The exact filename an episode would carry, matched against
            // the folder — this is how a row knows it is downloaded. The
            // count reference makes every binding re-check when a download
            // lands or a file is deleted.
            // Two names are accepted: the tagged one every new download
            // carries, and the pre-tag name of files already on disk. The
            // tagged one wins when both exist — it is the one that belongs
            // to THIS show, and the bare name may be another show's episode
            // that happens to share a title.
            function localEpisodeUrl(title, url, guid) {
                var t = title !== "" ? title : i18n("Episode")
                var want = root.podcastFileName(t, url, root.podcastEpisodesFor, guid)
                var legacy = root.podcastFileNameLegacy(t, url)
                var fallback = ""
                for (var i = 0; i < podcastFolder.count; i++) {
                    var fn = podcastFolder.get(i, "fileName")
                    if (fn === want) return podcastFolder.get(i, "fileUrl").toString()
                    // The bare name is only accepted when the ledger does not
                    // say it belongs to another show — otherwise the very
                    // collision the tag ended would come back for every file
                    // downloaded before the tag existed: the right title on
                    // screen, the other show's audio out of the speaker.
                    if (fn === legacy
                        && root.podcastLegacyIsOurs(legacy, root.podcastEpisodesFor, guid, url))
                        fallback = podcastFolder.get(i, "fileUrl").toString()
                }
                if (fallback !== "") return fallback
                // Neither name matched. Before believing "not downloaded",
                // ask the ledger by the episode's own key: a show that moved
                // host has a new feed, so every name computed from it misses
                // while the file is right there on disk under the old tag.
                var byKey = root.podcastFileForKey(PodcastLogic.episodeKey(guid, url), root.podcastEpisodesFor)
                if (byKey !== "") {
                    for (var j = 0; j < podcastFolder.count; j++)
                        if (podcastFolder.get(j, "fileName") === byKey)
                            return podcastFolder.get(j, "fileUrl").toString()
                }
                return ""
            }

            RowLayout {
                Layout.fillWidth: true
                Layout.topMargin: Kirigami.Units.smallSpacing
                Layout.leftMargin: Kirigami.Units.smallSpacing
                Layout.rightMargin: Kirigami.Units.smallSpacing
                spacing: Kirigami.Units.smallSpacing

                CircleButton {
                    visible: podcastPage.showingEpisodes
                    implicitWidth: Kirigami.Units.gridUnit * 2.4
                    implicitHeight: implicitWidth
                    iconName: "go-previous"
                    iconScale: 0.55
                    tooltipText: i18n("Back to shows")
                    onClicked: {
                        root.podcastEpisodesFor = ""
                        root.podcastFeedError = ""
                    }
                }
                PageSearchField {
                    id: podSearchField
                    visible: !podcastPage.showingEpisodes
                    Layout.fillWidth: true
                    autoAccept: true
                    inFront: visible && root.view === 3
                    hiddenByPage: podcastPage.showingEpisodes && root.view === 3
                    onWanted: { root.podcastEpisodesFor = ""; root.podcastFeedError = "" }
                    placeholderText: i18n("Search podcasts, or paste a feed URL…")
                    onTextChanged: {
                        // A new query retires the previous attempt's error —
                        // it was about an address no longer in the field.
                        root.podcastFeedError = ""
                        podSearchDebounce.restart()
                    }
                }
                // Popular now — the worldwide hot list, one tap of discovery
                // next to the search field. Star a chart row to subscribe.
                CircleButton {
                    visible: !podcastPage.showingEpisodes && !podcastPage.searching
                    implicitWidth: Kirigami.Units.gridUnit * 2.4
                    implicitHeight: implicitWidth
                    iconName: "view-statistics"
                    iconScale: 0.55
                    checkable: true
                    checked: podcastPage.trendingMode
                    opacity: checked ? 1.0 : 0.7
                    tooltipText: podcastPage.trendingMode
                                 ? i18n("Back to my shows")
                                 : i18n("Popular now — the top charts")
                    onClicked: {
                        podcastPage.trendingMode = !podcastPage.trendingMode
                        podcastPage.downloadsMode = false
                        if (podcastPage.trendingMode) root.podcastLoadTrending(false)
                    }
                }
                // Up next — the queue's heartbeat: how many picks wait,
                // who is next, and one tap starts the head right now.
                CircleButton {
                    visible: !podcastPage.showingEpisodes && !podcastPage.searching
                             && root._podUpNext.length > 0
                    implicitWidth: Kirigami.Units.gridUnit * 2.4
                    implicitHeight: implicitWidth
                    iconName: "media-playlist-play"
                    iconScale: 0.55
                    opacity: 0.85
                    tooltipText: {
                        void root._podUpNextRev
                        var names = []
                        for (var i = 0; i < Math.min(3, root._podUpNext.length); i++)
                            names.push(root._podUpNext[i].title || "")
                        return i18n("Up next (%1) — tap to play: %2",
                                    root._podUpNext.length, names.join(" · "))
                    }
                    onClicked: root._podPlayUpNextHead()
                }

                // Downloaded — every episode file on disk, across all shows.
                CircleButton {
                    visible: !podcastPage.showingEpisodes && !podcastPage.searching
                             && podcastFolder.count > 0
                    implicitWidth: Kirigami.Units.gridUnit * 2.4
                    implicitHeight: implicitWidth
                    iconName: "folder-download"
                    iconScale: 0.55
                    checkable: true
                    checked: podcastPage.downloadsMode
                    opacity: checked ? 1.0 : 0.7
                    tooltipText: podcastPage.downloadsMode
                                 ? i18n("Back to my shows")
                                 : i18n("Downloaded episodes (%1)", podcastFolder.count)
                    onClicked: {
                        podcastPage.downloadsMode = !podcastPage.downloadsMode
                        podcastPage.trendingMode = false
                    }
                }
                // OPML backup / migration — a real podcatcher, not a walled
                // garden. Shown on the shows view, when not searching.
                CircleButton {
                    visible: !podcastPage.showingEpisodes && !podcastPage.searching
                    implicitWidth: Kirigami.Units.gridUnit * 2.4
                    implicitHeight: implicitWidth
                    iconName: "document-import"
                    iconScale: 0.55
                    opacity: 0.7
                    tooltipText: i18n("Import subscriptions (OPML)")
                    onClicked: opmlImportDialog.open()
                }
                CircleButton {
                    visible: !podcastPage.showingEpisodes && !podcastPage.searching
                             && podcastSubsModel.count > 0
                    implicitWidth: Kirigami.Units.gridUnit * 2.4
                    implicitHeight: implicitWidth
                    iconName: "document-export"
                    iconScale: 0.55
                    opacity: 0.7
                    tooltipText: i18n("Export subscriptions (OPML)")
                    onClicked: root.exportSubscriptions()
                }
                Labs.FileDialog {
                    id: opmlImportDialog
                    title: i18n("Import subscriptions")
                    nameFilters: [i18n("OPML files (*.opml *.xml)"), i18n("All files (*)")]
                    onAccepted: root.importSubscriptionsFromPath(file)
                }
                PlasmaComponents3.Label {
                    visible: podcastPage.showingEpisodes
                    Layout.fillWidth: true
                    text: root.podcastEpisodesTitle !== "" ? root.podcastEpisodesTitle : i18n("Episodes")
                    // Untrusted (feed/directory content) — never HTML
                    textFormat: Text.PlainText
                    font.weight: Font.DemiBold
                    color: root.accentText
                    elide: Text.ElideRight
                    maximumLineCount: 1
                }
                // ⏰ Wake with this show: a daily alarm that plays the
                // newest unheard DOWNLOADED episode — fully offline, the
                // wake-up no dead WiFi can silence. Toggling off removes it.
                ConfirmButton {
                    id: podAlarmBtn
                    visible: podcastPage.showingEpisodes
                    readonly property int alarmIdx: {
                        for (var i = 0; i < root.alarms.length; i++)
                            if (root.alarms[i].url === "podcast:" + root.podcastEpisodesFor)
                                return i
                        return -1
                    }
                    implicitWidth: Kirigami.Units.gridUnit * 2.4
                    implicitHeight: implicitWidth
                    iconName: "clock"
                    checkable: true
                    // Setting one is a single click; taking it away asks first.
                    lit: alarmIdx >= 0
                    asks: lit
                    opacity: checked ? 1.0 : 0.7
                    restingTip: alarmIdx >= 0
                                ? i18n("Waking up with this show at %1 — tap to remove",
                                       ("0" + root.alarms[alarmIdx].hh).slice(-2) + ":"
                                       + ("0" + root.alarms[alarmIdx].mm).slice(-2))
                                : i18n("Wake up with this show")
                    onAlarmIdxChanged: armed = false
                    onConfirmed: {
                        if (alarmIdx >= 0) root.removeAlarm(alarmIdx)
                        else podAlarmPopup.open()
                    }
                }

                QQC2.Popup {
                    id: podAlarmPopup
                    parent: podAlarmBtn
                    y: podAlarmBtn.height + Kirigami.Units.smallSpacing
                    x: -width + podAlarmBtn.width
                    // Wider than the room to its left: the edge sat at -38 px, at 16 gu -128.
                    margins: Kirigami.Units.smallSpacing
                    width: Math.min(implicitWidth, fullRepresentation.width - 2 * Kirigami.Units.smallSpacing)
                    padding: Kirigami.Units.largeSpacing
                    contentItem: ColumnLayout {
                        spacing: Kirigami.Units.smallSpacing
                        PlasmaComponents3.Label {
                            text: i18n("Wake up with this show, daily"); Layout.fillWidth: true; wrapMode: Text.WordWrap
                            font.weight: Font.DemiBold
                        }
                        RowLayout {
                            spacing: Kirigami.Units.smallSpacing
                            ClockBox {
                                id: podAlarmHH
                                from: 0; to: 23; value: 7; Layout.fillWidth: true; Layout.maximumWidth: implicitWidth
                                Accessible.name: i18n("Hour")
                            }
                            PlasmaComponents3.Label { text: ":" }
                            ClockBox {
                                id: podAlarmMM
                                from: 0; to: 59; value: 0; stepSize: 5; Layout.fillWidth: true; Layout.maximumWidth: implicitWidth
                                Accessible.name: i18n("Minute")
                            }
                            QQC2.Button {
                                text: i18n("Set")
                                onClicked: {
                                    root.addAlarm(root.podcastEpisodesTitle || i18n("Podcast"),
                                                  "podcast:" + root.podcastEpisodesFor,
                                                  root.podcastEpisodesArt,
                                                  podAlarmHH.value, podAlarmMM.value,
                                                  "daily", 0, 40, false, "")
                                    podAlarmPopup.close()
                                }
                            }
                        }
                        PlasmaComponents3.Label {
                            Layout.maximumWidth: Kirigami.Units.gridUnit * 14
                            text: i18n("Plays the newest unheard downloaded episode — works with no network at all.")
                            wrapMode: Text.WordWrap
                            opacity: 0.7
                            font.pointSize: Kirigami.Theme.smallFont.pointSize
                        }
                    }
                }

                // Filter: All ⇄ Unplayed — hide what you have heard.
                CircleButton {
                    visible: podcastPage.showingEpisodes
                    implicitWidth: Kirigami.Units.gridUnit * 2.4
                    implicitHeight: implicitWidth
                    iconName: "view-filter"
                    iconScale: 0.55
                    checkable: true
                    checked: podcastPage.episodeFilter === 1
                    opacity: checked ? 1.0 : 0.7
                    tooltipText: podcastPage.episodeFilter === 1
                                 ? i18n("Showing unplayed — tap for all")
                                 : i18n("Show only unplayed")
                    onClicked: podcastPage.episodeFilter = podcastPage.episodeFilter === 1 ? 0 : 1
                }
                // Mark every listed episode played — "I've caught up".
                // The header carries five buttons; on a narrow popup this one
                // steps aside first (its job survives via per-row marks), so
                // the show title never gets crushed to a few characters.
                CircleButton {
                    visible: podcastPage.showingEpisodes
                             && fullRepresentation.width >= Kirigami.Units.gridUnit * 22
                    implicitWidth: Kirigami.Units.gridUnit * 2.4
                    implicitHeight: implicitWidth
                    iconName: "checkmark"
                    iconScale: 0.55
                    opacity: 0.7
                    tooltipText: i18n("Mark all as played")
                    onClicked: {
                        var keys = []
                        for (var i = 0; i < podcastEpisodesModel.count; i++) {
                            var e = podcastEpisodesModel.get(i)
                            keys.push(PodcastLogic.episodeKey(e.guid, e.url))
                        }
                        root.markEpisodesPlayed(keys, root.podcastEpisodesFor)
                        podcastPage.rebuildEpisodes()
                    }
                }
                // Subscribe / unsubscribe to the open show — works however it
                // was reached (an iTunes hit OR a pasted feed URL), so a
                // hand-typed feed is a first-class subscription too.
                CircleButton {
                    readonly property bool subd: {
                        podcastSubsModel.count   // re-check on subscribe/unsubscribe
                        return root.isPodcastSubscribed(root.podcastEpisodesFor)
                    }
                    visible: podcastPage.showingEpisodes && root.podcastEpisodesFor !== ""
                    implicitWidth: Kirigami.Units.gridUnit * 2.4
                    implicitHeight: implicitWidth
                    iconName: subd ? "favorite" : "non-starred-symbolic"
                    iconScale: 0.55
                    checkable: true
                    checked: subd
                    // While the feed still loads the title/art are ""; a star
                    // tapped in that window would persist a nameless
                    // subscription. Unsubscribing needs no metadata.
                    enabledState: subd || !root.podcastFeedLoading
                    tooltipText: subd ? i18n("Unsubscribe from this show")
                                      : i18n("Subscribe to this show")
                    onClicked: {
                        if (subd) root.removePodcastSub(root.podcastEpisodesFor)
                        else root.addPodcastSub(
                                 // A feed with no channel title still gets a
                                 // readable row: its address names it.
                                 root.podcastEpisodesTitle !== ""
                                 ? root.podcastEpisodesTitle : root.podcastEpisodesFor,
                                 "", root.podcastEpisodesArt, root.podcastEpisodesFor)
                    }
                }
                CircleButton {
                    visible: podcastPage.showingEpisodes
                    implicitWidth: Kirigami.Units.gridUnit * 2.4
                    implicitHeight: implicitWidth
                    iconName: "view-refresh"
                    iconScale: 0.55
                    tooltipText: i18n("Refresh episodes")
                    onClicked: root.loadPodcastFeed(root.podcastEpisodesFor, root.podcastEpisodesTitle, root.podcastEpisodesArt)
                }
            }

            // Paste-a-feed-URL affordance: shown on the shows view the moment
            // the query looks like an address. One tap opens it — any podcast
            // with a public RSS feed works, iTunes-listed or not.
            PlasmaComponents3.ItemDelegate {
                Layout.fillWidth: true
                Layout.leftMargin: Kirigami.Units.smallSpacing
                Layout.rightMargin: Kirigami.Units.smallSpacing
                Layout.topMargin: Kirigami.Units.smallSpacing
                visible: !podcastPage.showingEpisodes && podcastPage.searchIsUrl
                // The label lives inside a custom contentItem — the delegate's
                // own text stays empty, so the screen reader needs this name.
                Accessible.name: i18n("Open this feed")
                contentItem: RowLayout {
                    spacing: Kirigami.Units.smallSpacing
                    Kirigami.Icon {
                        Layout.preferredWidth: Kirigami.Units.iconSizes.smallMedium
                        Layout.preferredHeight: Kirigami.Units.iconSizes.smallMedium
                        source: "application-rss+xml"
                        color: root.accent
                    }
                    PlasmaComponents3.Label {
                        Layout.fillWidth: true
                        text: i18n("Open this feed")
                        color: root.accentText
                        font.weight: Font.DemiBold
                        elide: Text.ElideRight
                    }
                }
                onClicked: root.loadPodcastFeed(podSearchField.text.trim(), "", "")
            }

            Timer {
                id: podSearchDebounce
                interval: 600
                repeat: false
                onTriggered: root.podcastSearch(podSearchField.text)
            }

            // Shows or episodes — the query's two answers. Episodes is
            // where a topic or a guest's name finds what no show title
            // can; the tab pattern is navTabs', imperative both ways.
            PlasmaComponents3.TabBar {
                id: podSearchScope
                Layout.fillWidth: true
                Layout.leftMargin: Kirigami.Units.smallSpacing
                Layout.rightMargin: Kirigami.Units.smallSpacing
                visible: !podcastPage.showingEpisodes && podcastPage.searching
                         && !podcastPage.searchIsUrl
                Component.onCompleted: currentIndex = podcastPage.epSearchMode ? 1 : 0
                onCurrentIndexChanged: podcastPage.epSearchMode = currentIndex === 1
                PlasmaComponents3.TabButton {
                    text: i18n("Shows")
                    focusPolicy: Qt.TabFocus
                }
                PlasmaComponents3.TabButton {
                    text: i18n("Episodes")
                    focusPolicy: Qt.TabFocus
                }
            }

            // One honest status line: searching, loading, or the error.
            RowLayout {
                Layout.fillWidth: true
                Layout.leftMargin: Kirigami.Units.smallSpacing * 2
                Layout.rightMargin: Kirigami.Units.smallSpacing * 2
                // The error shows WHEREVER it happened — a rejected "Open this
                // feed" (blocked address) errors on the shows view, and a
                // silent no would read as a dead button.
                visible: root.podcastSearchBusy || root.podcastFeedLoading
                         || root.podcastTrendingBusy
                         || root.podcastFeedError !== ""
                spacing: Kirigami.Units.smallSpacing

                PlasmaComponents3.BusyIndicator {
                    Layout.preferredWidth: Kirigami.Units.gridUnit * 1.2
                    Layout.preferredHeight: Kirigami.Units.gridUnit * 1.2
                    running: visible
                    visible: root.podcastSearchBusy || root.podcastFeedLoading
                             || root.podcastTrendingBusy
                }
                PlasmaComponents3.Label {
                    Layout.fillWidth: true
                    text: root.podcastFeedLoading ? i18n("Loading episodes…")
                        : root.podcastSearchBusy ? i18n("Searching…")
                        : root.podcastTrendingBusy ? i18n("Loading the charts…")
                        : root.podcastFeedError
                    color: root.podcastFeedError !== "" && !root.podcastFeedLoading
                           ? root.recordRedText : Kirigami.Theme.textColor
                    opacity: 0.85
                    font.pointSize: Kirigami.Theme.smallFont.pointSize
                    elide: Text.ElideRight
                }
            }

            // ── Downloaded episodes — the cross-show collection ──────────
            // The folder is the truth (a file is a download), the ledger is
            // the memory (which episode that file was): rows join the two,
            // so a file the ledger never met still lists — by its name.
            PlasmaComponents3.ScrollView {
                Layout.fillWidth: true
                Layout.fillHeight: true; implicitHeight: 0 // hidden it gets no size from the layout, and built every download
                visible: !podcastPage.showingEpisodes && podcastPage.downloadsMode
                         && !podcastPage.searching
                PlasmaComponents3.ScrollBar.horizontal.policy: PlasmaComponents3.ScrollBar.AlwaysOff

                contentItem: ListView {
                    id: podDownloadsView
                    leftMargin: Kirigami.Units.smallSpacing
                    rightMargin: Kirigami.Units.smallSpacing
                    model: podcastFolder
                    boundsBehavior: Flickable.StopAtBounds
                    clip: true
                    spacing: 2

                    delegate: PlasmaComponents3.ItemDelegate {
                        id: podDlRow

                        required property int index
                        required property string fileName
                        required property url fileUrl
                        required property double fileSize

                        // The ledger row, if the download was made by us —
                        // re-read when downloads land or rows are deleted.
                        readonly property var meta: {
                            void root._podDlRev
                            return root.podcastDownloadMeta(fileName)
                        }
                        readonly property string epTitle: meta && meta.title ? meta.title : fileName
                        readonly property int resumeSec: meta && meta.key
                                                         ? root.podcastPositionSec(meta.key, meta.feed) : 0
                        readonly property bool isThisPlaying: (isPlaying() || root._pausedFile !== null)
                                    && playMusic.source.toString() === fileUrl.toString()

                        width: podDownloadsView.width - podDownloadsView.leftMargin
                               - podDownloadsView.rightMargin
                        height: Kirigami.Units.gridUnit * 3
                        padding: 0
                        hoverEnabled: true
                        Accessible.name: epTitle
                        Accessible.role: Accessible.Button

                        function _activate() {
                            if (meta && meta.key)
                                root.playPodcastEpisode(fileUrl, epTitle, meta.key,
                                                        meta.show || "", meta.art || "",
                                                        meta.feed || "")
                            else
                                root.playLocalFile(fileUrl, epTitle)
                        }
                        Keys.onPressed: (event) => {
                            if (event.key === Qt.Key_Return || event.key === Qt.Key_Enter
                                || event.key === Qt.Key_Space) {
                                if (!event.isAutoRepeat) podDlRow._activate()
                                event.accepted = true
                            }
                        }
                        Accessible.onPressAction: podDlRow._activate()

                        background: Rectangle {
                            anchors.fill: parent
                            anchors.margins: Kirigami.Units.smallSpacing / 2
                            radius: Kirigami.Units.smallSpacing * 1.5
                            color: podDlRow.isThisPlaying
                                   ? Qt.alpha(root.accent, 0.15)
                                   : podDlRow.hovered ? Qt.alpha(root.accent, 0.07)
                                                   : Qt.alpha(Kirigami.Theme.textColor, 0.045)
                            border.width: 1
                            border.color: podDlRow.isThisPlaying
                                          ? Qt.alpha(root.accent, 0.55)
                                          : Qt.alpha(Kirigami.Theme.textColor, 0.06)
                        }

                        contentItem: RowLayout {
                            spacing: Kirigami.Units.smallSpacing * 1.5
                            anchors.fill: parent
                            anchors.leftMargin: Kirigami.Units.smallSpacing * 1.5
                            anchors.rightMargin: Kirigami.Units.smallSpacing

                            Rectangle {
                                Layout.preferredWidth: Kirigami.Units.gridUnit * 2
                                Layout.preferredHeight: Kirigami.Units.gridUnit * 2
                                Layout.alignment: Qt.AlignVCenter
                                radius: width * 0.32
                                color: dlInk.plate || Qt.alpha(Kirigami.Theme.textColor, 0.1)
                                clip: true
                                Image {
                                    id: dlArt
                                    anchors.fill: parent
                                    anchors.margins: 1
                                    sourceSize.width: 64 * Math.max(1, Screen.devicePixelRatio / 2)
                                    sourceSize.height: 64 * Math.max(1, Screen.devicePixelRatio / 2)
                                    // Second gate at the render: the ledger
                                    // is write-gated already, but an Image
                                    // source is exactly where a hand-edited
                                    // config would land — cheap to re-check.
                                    source: podDlRow.meta && /^https?:\/\//i.test(podDlRow.meta.art || "")
                                            ? podDlRow.meta.art : ""
                                    fillMode: Image.PreserveAspectCrop
                                    asynchronous: true
                                    visible: status === Image.Ready
                                }
                                LogoInk { id: dlInk; picture: dlArt }
                                Kirigami.Icon {
                                    anchors.centerIn: parent
                                    width: parent.width * 0.6
                                    height: width
                                    source: "audio-x-generic"
                                    opacity: 0.5
                                    visible: !(podDlRow.meta && podDlRow.meta.art)
                                }
                            }

                            ColumnLayout {
                                Layout.fillWidth: true
                                spacing: 0
                                PlasmaComponents3.Label {
                                    Layout.fillWidth: true
                                    text: podDlRow.epTitle
                                    textFormat: Text.PlainText
                                    elide: Text.ElideRight
                                    maximumLineCount: 1
                                    font.weight: podDlRow.isThisPlaying ? Font.DemiBold : Font.Normal
                                }
                                PlasmaComponents3.Label {
                                    Layout.fillWidth: true
                                    textFormat: Text.PlainText
                                    text: {
                                        var bits = []
                                        if (podDlRow.isThisPlaying && root._pausedFile !== null) bits.push(i18n("Paused"))
                                        if (podDlRow.meta && podDlRow.meta.show) bits.push(podDlRow.meta.show)
                                        bits.push(PodcastLogic.fmtSize(podDlRow.fileSize))
                                        if (podDlRow.resumeSec > 0)
                                            bits.push(i18n("resume at %1", PodcastLogic.fmtTime(podDlRow.resumeSec)))
                                        return bits.join(" · ")
                                    }
                                    opacity: 0.7
                                    font.pointSize: Kirigami.Theme.smallFont.pointSize
                                    elide: Text.ElideRight
                                    maximumLineCount: 1
                                }
                            }

                            // Removes the file and its ledger entry
                            ConfirmButton {
                                id: podDlRemoveBtn
                                Layout.preferredWidth: Kirigami.Units.gridUnit * 1.8
                                Layout.preferredHeight: Kirigami.Units.gridUnit * 1.8
                                Layout.alignment: Qt.AlignVCenter
                                // Always faintly there — hover-only read as "no way to delete" (2026-08-09).
                                opacity: armed ? 1.0 : (podDlRow.hovered ? 0.85 : 0.35)
                                about: podDlRow.fileName
                                restingTip: i18n("Delete the downloaded file")
                                onConfirmed: root.deletePodcastDownload(podDlRow.fileName)
                            }
                        }

                        TapHandler { onTapped: podDlRow._activate() }
                    }
                }
            }

            // ── Shows (subscriptions, or search results while typing) ────
            PlasmaComponents3.ScrollView {
                Layout.fillWidth: true
                Layout.fillHeight: true
                visible: !podcastPage.showingEpisodes
                         && !(podcastPage.downloadsMode && !podcastPage.searching)
                         && !(podcastPage.searching && !podcastPage.searchIsUrl
                              && podcastPage.epSearchMode)
                PlasmaComponents3.ScrollBar.horizontal.policy: PlasmaComponents3.ScrollBar.AlwaysOff

                contentItem: ListView {
                    id: showsView
                    leftMargin: Kirigami.Units.smallSpacing
                    rightMargin: Kirigami.Units.smallSpacing
                    // A pasted URL shows the subscriptions (the "Open this
                    // feed" row above is the answer) — never a previous text
                    // query's leftover directory hits. Otherwise: search
                    // results while typing, the charts in trending mode, the
                    // subscriptions at rest.
                    model: podcastPage.searching && !podcastPage.searchIsUrl
                           ? podcastSearchModel
                           : (podcastPage.trendingMode ? podcastTrendingModel
                                                       : podcastSubsModel)
                    boundsBehavior: Flickable.StopAtBounds
                    clip: true
                    spacing: 2

                    delegate: PlasmaComponents3.ItemDelegate {
                        id: showRow

                        required property int index
                        required property string title
                        required property string author
                        required property string art
                        required property string feedUrl

                        readonly property bool subscribed: {
                            podcastSubsModel.count   // re-check on change
                            return root.isPodcastSubscribed(feedUrl)
                        }

                        width: showsView.width - showsView.leftMargin - showsView.rightMargin
                        height: Kirigami.Units.gridUnit * 3
                        padding: 0
                        hoverEnabled: true
                        Accessible.name: title
                        Accessible.role: Accessible.Button
                        // An item delegate takes no focus unless told to: Tab went from star to star.
                        focusPolicy: Qt.TabFocus
                        onClicked: root.loadPodcastFeed(showRow.feedUrl, showRow.title, showRow.art)
                        Keys.onPressed: (event) => ViewLogic.pressRow(event, showRow)

                        background: Item {
                            anchors.fill: parent
                            anchors.margins: Kirigami.Units.smallSpacing / 2
                            Rectangle {
                                anchors.fill: parent
                                radius: Kirigami.Units.smallSpacing * 1.5
                                color: showRow.hovered ? Qt.alpha(root.accent, 0.07)
                                                       : Qt.alpha(Kirigami.Theme.textColor, 0.045)
                                border.width: showRow.activeFocus ? 2 : 1
                                border.color: showRow.activeFocus ? root.accent : showRow.hovered
                                              ? Qt.alpha(root.accent, 0.25) : Qt.alpha(Kirigami.Theme.textColor, 0.06)
                            }
                        }

                        contentItem: RowLayout {
                            spacing: Kirigami.Units.smallSpacing * 1.5
                            anchors.fill: parent
                            anchors.leftMargin: Kirigami.Units.smallSpacing * 1.5
                            anchors.rightMargin: Kirigami.Units.smallSpacing

                            Rectangle {
                                id: showAvatar
                                Layout.preferredWidth: Kirigami.Units.gridUnit * 2
                                Layout.preferredHeight: Kirigami.Units.gridUnit * 2
                                Layout.alignment: Qt.AlignVCenter
                                radius: width * 0.2
                                // The monogram floor: art that is missing OR
                                // refuses to load (a hotlink-blocked CDN
                                // serves 403s — a grey square either way)
                                // gets the show's initials on its own tint,
                                // same treatment the station rows earned.
                                readonly property bool darkTheme: Kirigami.Theme.backgroundColor.hslLightness < 0.5
                                readonly property string mono: root.monogramText(showRow.title)
                                readonly property bool monogrammed: mono !== ""
                                                                    && showArtImg.status !== Image.Ready
                                color: showInk.plate ? showInk.plate : monogrammed
                                       ? Qt.hsla(root.monogramHue(showRow.title) / 360, 0.45,
                                                 darkTheme ? 0.28 : 0.85, 1)
                                       : Qt.alpha(Kirigami.Theme.textColor, 0.1)
                                clip: true

                                Image {
                                    id: showArtImg
                                    anchors.fill: parent
                                    source: showRow.art
                                    sourceSize.width: 96
                                    sourceSize.height: 96
                                    fillMode: Image.PreserveAspectCrop
                                    asynchronous: true
                                    visible: status === Image.Ready
                                }
                                LogoInk { id: showInk; picture: showArtImg }
                                PlasmaComponents3.Label {
                                    anchors.centerIn: parent
                                    visible: showAvatar.monogrammed
                                    text: showAvatar.mono
                                    font.weight: Font.DemiBold
                                    font.pixelSize: parent.height * 0.38
                                    color: showAvatar.darkTheme ? Qt.alpha("#ffffff", 0.85)
                                                                : Qt.alpha("#000000", 0.7)
                                }
                                Kirigami.Icon {
                                    anchors.centerIn: parent
                                    width: parent.width * 0.6
                                    height: width
                                    source: "application-rss+xml"
                                    opacity: 0.5
                                    visible: !showAvatar.monogrammed
                                             && showArtImg.status !== Image.Ready
                                }
                            }

                            ColumnLayout {
                                Layout.fillWidth: true
                                spacing: 0
                                PlasmaComponents3.Label {
                                    Layout.fillWidth: true
                                    text: showRow.title
                                    textFormat: Text.PlainText
                                    elide: Text.ElideRight
                                    maximumLineCount: 1
                                }
                                PlasmaComponents3.Label {
                                    Layout.fillWidth: true
                                    text: showRow.author
                                    textFormat: Text.PlainText
                                    visible: text !== ""
                                    opacity: 0.6
                                    font.pointSize: Kirigami.Theme.smallFont.pointSize
                                    elide: Text.ElideRight
                                    maximumLineCount: 1
                                }
                            }

                            CircleButton {
                                Layout.preferredWidth: Kirigami.Units.gridUnit * 1.8
                                Layout.preferredHeight: Kirigami.Units.gridUnit * 1.8
                                Layout.alignment: Qt.AlignVCenter
                                iconName: showRow.subscribed ? "favorite" : "non-starred-symbolic"
                                iconScale: 0.55
                                checkable: true
                                checked: showRow.subscribed
                                opacity: showRow.subscribed ? 1.0
                                         : (showRow.hovered || activeFocus
                                            || Kirigami.Settings.tabletMode) ? 0.85 : 0.35
                                tooltipText: showRow.subscribed ? i18n("Unsubscribe")
                                                                : i18n("Subscribe")
                                onClicked: {
                                    if (showRow.subscribed)
                                        root.removePodcastSub(showRow.feedUrl)
                                    else
                                        root.addPodcastSub(showRow.title, showRow.author,
                                                           showRow.art, showRow.feedUrl)
                                }
                            }
                        }
                    }

                    // Empty states, honest per mode. Suppressed while a feed
                    // URL is typed — the "Open this feed" row above is the
                    // answer, not "no shows found".
                    Column {
                        anchors.centerIn: parent; anchors.verticalCenterOffset: Math.min(0, (parent.height - height) / 2)
                        width: parent.width - Kirigami.Units.largeSpacing * 2
                        visible: showsView.count === 0 && !root.podcastSearchBusy
                                 && !root.podcastTrendingBusy
                                 && !podcastPage.searchIsUrl
                        spacing: Kirigami.Units.smallSpacing

                        Kirigami.Icon {
                            anchors.horizontalCenter: parent.horizontalCenter
                            source: podcastPage.searching && root.podcastSearchUnreached
                                    ? "network-disconnect" : "application-rss+xml"
                            width: Kirigami.Units.iconSizes.huge
                            height: width
                            opacity: parent.y < 0 ? 0 : 0.4
                        }
                        // Nobody answered is not "No shows found", which says
                        // the show does not exist (PodcastEngine keeps the two apart).
                        PlasmaComponents3.Label {
                            anchors.horizontalCenter: parent.horizontalCenter
                            horizontalAlignment: Text.AlignHCenter
                            width: parent.width
                            wrapMode: Text.Wrap
                            text: podcastPage.searching && root.podcastSearchUnreached
                                  ? i18n("The podcast directories could not be reached")
                                : podcastPage.searching ? i18n("No shows found")
                                : podcastPage.trendingMode ? i18n("The charts did not answer — try again in a moment")
                                : i18n("No subscriptions yet")
                            font.weight: Font.DemiBold
                            opacity: 0.7
                        }
                        PlasmaComponents3.Button {
                            anchors.horizontalCenter: parent.horizontalCenter
                            visible: podcastPage.searching && root.podcastSearchUnreached
                            icon.name: "view-refresh"
                            text: i18n("Try again")
                            onClicked: root.podcastSearch(podSearchField.text)
                        }
                        PlasmaComponents3.Label {
                            anchors.horizontalCenter: parent.horizontalCenter
                            horizontalAlignment: Text.AlignHCenter
                            width: parent.width
                            wrapMode: Text.Wrap
                            visible: !podcastPage.searching && !podcastPage.trendingMode
                            font.pointSize: Kirigami.Theme.smallFont.pointSize
                            opacity: 0.55
                            text: i18n("Search for a show above, star it, and its episodes download here for offline listening")
                        }
                    }
                }
            }

            // ── Episode hits across every show — the search's second answer
            PlasmaComponents3.ScrollView {
                Layout.fillWidth: true
                Layout.fillHeight: true; implicitHeight: 0 // hidden like the downloads, so its own height has to be none
                visible: !podcastPage.showingEpisodes && podcastPage.searching
                         && !podcastPage.searchIsUrl && podcastPage.epSearchMode
                PlasmaComponents3.ScrollBar.horizontal.policy: PlasmaComponents3.ScrollBar.AlwaysOff

                contentItem: ListView {
                    id: epSearchView
                    leftMargin: Kirigami.Units.smallSpacing
                    rightMargin: Kirigami.Units.smallSpacing
                    model: podcastEpSearchModel
                    boundsBehavior: Flickable.StopAtBounds
                    clip: true
                    spacing: 2

                    delegate: PlasmaComponents3.ItemDelegate {
                        id: epsRow

                        required property int index
                        required property string title
                        required property string show
                        required property string art
                        required property string url
                        required property string guid
                        required property string feed
                        required property double dateMs
                        required property double durationMs

                        readonly property bool isThisPlaying: (isPlaying() || root._pausedFile !== null)
                                    && (playMusic.source.toString() === url
                                        || (root._podPlayingRawUrl !== "" && root._podPlayingRawUrl === url))
                        readonly property string sub: {
                            var parts = [];
                            if (show !== "") parts.push(show);
                            if (dateMs > 0)
                                parts.push(Qt.formatDate(new Date(dateMs), Qt.locale(), Locale.ShortFormat));
                            if (durationMs > 0)
                                parts.push(i18n("%1 min", Math.max(1, Math.round(durationMs / 60000))));
                            return parts.join(" · ");
                        }

                        width: epSearchView.width - epSearchView.leftMargin - epSearchView.rightMargin
                        height: Kirigami.Units.gridUnit * 3
                        padding: 0
                        hoverEnabled: true
                        Accessible.name: title
                        Accessible.role: Accessible.Button
                        // Reached by Tab and pressed by key, the way the show rows are.
                        focusPolicy: Qt.TabFocus
                        onClicked: root.playPodcastEpisode(epsRow.url, epsRow.title,
                                       PodcastLogic.episodeKey(epsRow.guid, epsRow.url),
                                       epsRow.show, epsRow.art, epsRow.feed)
                        Keys.onPressed: (event) => ViewLogic.pressRow(event, epsRow)

                        background: Item {
                            anchors.fill: parent
                            anchors.margins: Kirigami.Units.smallSpacing / 2
                            Rectangle {
                                anchors.fill: parent
                                radius: Kirigami.Units.smallSpacing * 1.5
                                color: epsRow.hovered ? Qt.alpha(root.accent, 0.07)
                                                      : Qt.alpha(Kirigami.Theme.textColor, 0.045)
                                border.width: epsRow.activeFocus ? 2 : 1
                                border.color: epsRow.activeFocus ? root.accent : epsRow.hovered
                                              ? Qt.alpha(root.accent, 0.25) : Qt.alpha(Kirigami.Theme.textColor, 0.06)
                            }
                        }

                        contentItem: RowLayout {
                            spacing: Kirigami.Units.smallSpacing * 1.5
                            anchors.fill: parent
                            anchors.leftMargin: Kirigami.Units.smallSpacing * 1.5
                            anchors.rightMargin: Kirigami.Units.smallSpacing

                            Rectangle {
                                id: epsAvatar
                                Layout.preferredWidth: Kirigami.Units.gridUnit * 2
                                Layout.preferredHeight: Kirigami.Units.gridUnit * 2
                                Layout.alignment: Qt.AlignVCenter
                                radius: width * 0.2
                                readonly property bool darkTheme: Kirigami.Theme.backgroundColor.hslLightness < 0.5
                                readonly property string mono: root.monogramText(epsRow.show || epsRow.title)
                                readonly property bool monogrammed: mono !== ""
                                                                    && epsArtImg.status !== Image.Ready
                                color: epsInk.plate ? epsInk.plate : monogrammed
                                       ? Qt.hsla(root.monogramHue(epsRow.show || epsRow.title) / 360, 0.45,
                                                 darkTheme ? 0.28 : 0.85, 1)
                                       : Qt.alpha(Kirigami.Theme.textColor, 0.1)
                                clip: true

                                Image {
                                    id: epsArtImg
                                    anchors.fill: parent
                                    source: epsRow.art
                                    sourceSize.width: 96
                                    sourceSize.height: 96
                                    fillMode: Image.PreserveAspectCrop
                                    asynchronous: true
                                    visible: status === Image.Ready
                                }
                                LogoInk { id: epsInk; picture: epsArtImg }
                                PlasmaComponents3.Label {
                                    anchors.centerIn: parent
                                    visible: epsAvatar.monogrammed
                                    text: epsAvatar.mono
                                    font.weight: Font.DemiBold
                                    font.pixelSize: parent.height * 0.38
                                    color: epsAvatar.darkTheme ? Qt.alpha("#ffffff", 0.85)
                                                               : Qt.alpha("#000000", 0.7)
                                }
                                EqBars {
                                    anchors.centerIn: parent
                                    visible: epsRow.isThisPlaying
                                    paused: root._pausedFile !== null
                                    animating: visible && root.faceShown && !root.thrifty
                                    bars: 3
                                    barWidth: 3
                                    minHeight: 4
                                    maxHeight: parent.height * 0.45
                                    barColor: root.accentBright
                                }
                            }

                            ColumnLayout {
                                Layout.fillWidth: true
                                spacing: 0
                                PlasmaComponents3.Label {
                                    Layout.fillWidth: true
                                    text: epsRow.title
                                    textFormat: Text.PlainText
                                    elide: Text.ElideRight
                                    font.weight: Font.DemiBold
                                }
                                PlasmaComponents3.Label {
                                    Layout.fillWidth: true
                                    text: epsRow.sub
                                    textFormat: Text.PlainText
                                    elide: Text.ElideRight
                                    font.pointSize: Kirigami.Theme.smallFont.pointSize
                                    opacity: 0.7
                                    visible: text !== ""
                                }
                            }

                            // The row plays; this one door leads to the SHOW —
                            // its full archive, and the star to subscribe.
                            CircleButton {
                                visible: epsRow.feed !== ""
                                Layout.alignment: Qt.AlignVCenter
                                implicitWidth: Kirigami.Units.gridUnit * 2
                                implicitHeight: implicitWidth
                                iconName: "application-rss+xml"
                                iconScale: 0.5
                                opacity: 0.7
                                tooltipText: i18n("Open the show")
                                onClicked: root.loadPodcastFeed(epsRow.feed, epsRow.show, epsRow.art)
                            }
                        }
                    }

                    Column {
                        anchors.centerIn: parent; anchors.verticalCenterOffset: Math.min(0, (parent.height - height) / 2)
                        width: parent.width - Kirigami.Units.largeSpacing * 2
                        visible: epSearchView.count === 0 && !root.podcastSearchBusy
                        spacing: Kirigami.Units.smallSpacing

                        Kirigami.Icon {
                            anchors.horizontalCenter: parent.horizontalCenter
                            source: root.podcastEpSearchUnreached ? "network-disconnect" : "view-media-lyrics"
                            width: Kirigami.Units.iconSizes.huge
                            height: width
                            opacity: parent.y < 0 ? 0 : 0.4
                        }
                        PlasmaComponents3.Label {
                            anchors.horizontalCenter: parent.horizontalCenter
                            horizontalAlignment: Text.AlignHCenter
                            width: parent.width
                            wrapMode: Text.Wrap
                            text: root.podcastEpSearchUnreached ? i18n("The episode directory could not be reached")
                                                                : i18n("No episodes found")
                            font.weight: Font.DemiBold
                            opacity: 0.7
                        }
                        PlasmaComponents3.Button {
                            anchors.horizontalCenter: parent.horizontalCenter
                            visible: root.podcastEpSearchUnreached
                            icon.name: "view-refresh"
                            text: i18n("Try again")
                            onClicked: root.podcastSearch(podSearchField.text)
                        }
                    }
                }
            }

            // ── Episodes of the open show ────────────────────────────────
            PlasmaComponents3.ScrollView {
                Layout.fillWidth: true
                Layout.fillHeight: true
                visible: podcastPage.showingEpisodes
                PlasmaComponents3.ScrollBar.horizontal.policy: PlasmaComponents3.ScrollBar.AlwaysOff

                contentItem: ListView {
                    id: episodesView
                    leftMargin: Kirigami.Units.smallSpacing
                    rightMargin: Kirigami.Units.smallSpacing
                    model: podEpisodesFiltered
                    boundsBehavior: Flickable.StopAtBounds
                    clip: true
                    spacing: 2

                    delegate: EpisodeListItem {
                        localUrl: {
                            podcastFolder.count   // re-check when files change
                            return podcastPage.localEpisodeUrl(title, url, guid)
                        }
                        showArt: root.podcastEpisodesArt
                        expanded: podcastPage.expandedEpisodeKey === epKey
                        onDetailsToggled: podcastPage.expandedEpisodeKey =
                            (podcastPage.expandedEpisodeKey === epKey ? "" : epKey)
                    }

                    // Nothing matches the filter (all heard).
                    PlasmaComponents3.Label {
                        anchors.centerIn: parent
                        width: parent.width - Kirigami.Units.largeSpacing * 2
                        horizontalAlignment: Text.AlignHCenter
                        wrapMode: Text.Wrap
                        visible: episodesView.count === 0 && podcastEpisodesModel.count > 0
                        text: i18n("All caught up — no unplayed episodes")
                        opacity: 0.6
                        font.pointSize: Kirigami.Theme.smallFont.pointSize
                    }
                }
            }
        }
        // ── PAGE 5: Timers — every clock in one place ───────────────────
        // Sleep timer, wake-up alarms and scheduled recordings share one
        // labeled tab. They used to live behind three near-identical
        // clock icons on two different pages; a user hunting the radio
        // alarm reliably found the sleep timer first.
        Flickable {
            id: timersPage; enabled: ViewLogic.pageLive(timersPage, swipeView)
            // Scrolling this page should leave both timer drafts as entered.
            component TimerSpinBox: NumberBox { wheelEnabled: false }
            component TimerClockBox: ClockBox { wheelEnabled: false }
            component TimerComboBox: QQC2.ComboBox { wheelEnabled: false; width: Math.min(implicitWidth, parent?.width ?? implicitWidth) }
            clip: true
            contentHeight: timersCol.implicitHeight + Kirigami.Units.smallSpacing * 2
            boundsBehavior: Flickable.StopAtBounds
            PlasmaComponents3.ScrollBar.vertical: PlasmaComponents3.ScrollBar {}

            ColumnLayout {
                id: timersCol
                width: timersPage.width - timersPage.PlasmaComponents3.ScrollBar.vertical.width
                spacing: 0

                // ── Sleep timer ──────────────────────────────────────────
                Rectangle {
                    Layout.fillWidth: true
                    Layout.margins: Kirigami.Units.smallSpacing
                    implicitHeight: sleepCol.implicitHeight + Kirigami.Units.smallSpacing * 3
                    radius: Kirigami.Units.smallSpacing * 1.5
                    color: Qt.alpha(Kirigami.Theme.textColor, 0.03)
                    border.width: 1
                    border.color: Qt.alpha(root.accent, 0.25)

                    ColumnLayout {
                        id: sleepCol
                        anchors.fill: parent
                        anchors.margins: Kirigami.Units.smallSpacing * 1.5
                        spacing: Kirigami.Units.smallSpacing

                        GridLayout {
                            Layout.fillWidth: true
                            columnSpacing: Kirigami.Units.smallSpacing; rowSpacing: 0
                            // Where the two do not fit side by side, the time left goes below the title
                            readonly property bool apart: sleepTitle.implicitWidth + sleepLeft.implicitWidth > width - Kirigami.Units.gridUnit * 3
                            Kirigami.Icon {
                                source: "chronometer"
                                Layout.preferredWidth: Kirigami.Units.iconSizes.medium
                                Layout.preferredHeight: Kirigami.Units.iconSizes.medium
                                color: root.accent
                            }
                            PlasmaComponents3.Label {
                                id: sleepTitle; Layout.fillWidth: true; wrapMode: Text.WordWrap
                                text: i18n("Sleep timer")
                                font.weight: Font.DemiBold
                                color: root.accentText
                            }
                            PlasmaComponents3.Label {
                                id: sleepLeft; visible: root.sleepRemainingSec > 0
                                Layout.row: parent.apart ? 1 : 0; Layout.column: parent.apart ? 1 : 2; Layout.fillWidth: parent.apart; wrapMode: Text.WordWrap
                                text: i18n("Sleeping in %1", sleepFormatted())
                                font.pointSize: Kirigami.Theme.smallFont.pointSize
                                opacity: 0.8
                            }
                        }

                        Flow {
                            Layout.fillWidth: true
                            spacing: Kirigami.Units.smallSpacing

                            Repeater {
                                model: [15, 30, 60, 90]
                                QQC2.Button {
                                    required property int modelData
                                    text: i18n("%1 min", modelData)
                                    onClicked: root.startSleepTimer(modelData * 60)
                                }
                            }
                            QQC2.Button {
                                icon.name: "dialog-cancel"
                                text: i18n("Cancel")
                                enabled: root.sleepRemainingSec > 0
                                onClicked: root.cancelSleepTimer()
                            }
                        }

                        PlasmaComponents3.Label {
                            Layout.fillWidth: true
                            text: i18n("Playback fades out and stops when the timer ends.")
                            wrapMode: Text.Wrap
                            opacity: 0.55
                            font.pointSize: Kirigami.Theme.smallFont.pointSize
                        }
                    }
                }

            // ── Wake-up alarms panel ─────────────────────────────────────
            Rectangle {
                Layout.fillWidth: true
                Layout.margins: Kirigami.Units.smallSpacing
                implicitHeight: alarmCol.implicitHeight + Kirigami.Units.smallSpacing * 3
                radius: Kirigami.Units.smallSpacing * 1.5
                color: Qt.alpha(Kirigami.Theme.textColor, 0.03)
                border.width: 1
                border.color: Qt.alpha(root.accent, 0.25)

                ColumnLayout {
                    id: alarmCol
                    anchors.fill: parent
                    anchors.margins: Kirigami.Units.smallSpacing * 1.5
                    spacing: Kirigami.Units.smallSpacing

                    RowLayout {
                        Layout.fillWidth: true
                        spacing: Kirigami.Units.smallSpacing
                        Kirigami.Icon {
                            source: "clock"
                            Layout.preferredWidth: Kirigami.Units.iconSizes.medium
                            Layout.preferredHeight: Kirigami.Units.iconSizes.medium
                            color: root.accent
                        }
                        PlasmaComponents3.Label {
                            Layout.fillWidth: true; wrapMode: Text.WordWrap
                            text: i18n("Wake-up alarms")
                            font.weight: Font.DemiBold
                            color: root.accentText
                        }
                    }

                    // Existing alarms
                    Repeater {
                        model: root.alarms

                        RowLayout {
                            id: alarmItem
                            required property var modelData
                            required property int index
                            Layout.fillWidth: true
                            spacing: Kirigami.Units.smallSpacing

                            PlasmaComponents3.Label {
                                Layout.fillWidth: true
                                text: {
                                    var a = alarmItem.modelData
                                    var when = root._pad2(a.hh) + ":" + root._pad2(a.mm)
                                    // Day names via i18n, NOT Qt.locale(): the catalog
                                    // keeps them in the widget's language, while the
                                    // system locale may be something else entirely.
                                    var days = [i18n("Sun"), i18n("Mon"), i18n("Tue"), i18n("Wed"),
                                                i18n("Thu"), i18n("Fri"), i18n("Sat")]
                                    var d = new Date(a.nextRun)
                                    var rep = a.repeat === "daily" ? i18n("Daily")
                                            : a.repeat === "weekly" ? i18n("Every %1", days[a.weekday])
                                            : days[d.getDay()] + " " + Qt.formatDate(d, Qt.locale(), Locale.ShortFormat)
                                    return "⏰ " + rep + " " + when + " · " + a.volumePct + "% · " + a.station
                                }
                                textFormat: Text.PlainText
                                elide: Text.ElideRight
                                maximumLineCount: 1
                                font.pointSize: Kirigami.Theme.smallFont.pointSize
                            }
                            ConfirmButton {
                                implicitWidth: Kirigami.Units.gridUnit * 1.6
                                implicitHeight: implicitWidth
                                iconScale: 0.5
                                opacity: armed ? 1.0 : 0.7
                                restingTip: i18n("Remove this alarm")
                                onConfirmed: root.removeAlarm(alarmItem.index)
                            }
                        }
                    }

                    PlasmaComponents3.Label {
                        visible: root.alarms.length === 0
                        text: i18n("No alarms yet — add one below."); Layout.fillWidth: true; wrapMode: Text.WordWrap
                        opacity: 0.55
                        font.pointSize: Kirigami.Theme.smallFont.pointSize
                    }

                    Kirigami.Separator { Layout.fillWidth: true; opacity: 0.4 }

                    // Add form: station · time · repeat · volume · [+]
                    GridLayout {
                        Layout.fillWidth: true
                        columns: 2
                        columnSpacing: Kirigami.Units.smallSpacing
                        rowSpacing: Kirigami.Units.smallSpacing

                        PlasmaComponents3.Label {
                            text: i18n("Station:")
                            font.pointSize: Kirigami.Theme.smallFont.pointSize
                        }
                        StationPicker {
                            id: alarmStation
                            Layout.fillWidth: true
                            model: stationsModel
                            enabled: !alarmToneOnly.checked
                            Accessible.name: i18n("Station")
                        }

                        // The chime as a CHOICE, not only a failure net: a plain ringer
                        // was asked for on 2026-08-10. Both columns and no spacer: in the
                        // control column the label was cut ("...built-in tone (no").
                        QQC2.CheckBox {
                            id: alarmToneOnly
                            Layout.columnSpan: 2
                            Layout.fillWidth: true
                            text: i18n("Wake with the built-in tone (no station)")
                            font.pointSize: Kirigami.Theme.smallFont.pointSize
                        }

                        PlasmaComponents3.Label {
                            text: i18n("Start:")
                            font.pointSize: Kirigami.Theme.smallFont.pointSize
                        }
                        RowLayout {
                            spacing: Kirigami.Units.smallSpacing
                            TimerClockBox {
                                id: alarmHH
                                from: 0; to: 23
                                value: 7
                                wrap: true
                                Accessible.name: i18n("Start hour")
                            }
                            PlasmaComponents3.Label { text: ":" }
                            TimerClockBox {
                                id: alarmMM
                                from: 0; to: 59
                                stepSize: 5
                                value: 0
                                wrap: true
                                Accessible.name: i18n("Start minute")
                            }
                        }

                        PlasmaComponents3.Label {
                            text: i18n("Repeat:")
                            font.pointSize: Kirigami.Theme.smallFont.pointSize
                        }
                        Flow {
                            Layout.fillWidth: true; spacing: Kirigami.Units.smallSpacing
                            TimerComboBox {
                                id: alarmRepeat
                                model: [i18n("Once"), i18n("Daily"), i18n("Weekly")]
                                currentIndex: 1
                                Accessible.name: i18n("Repeat")
                            }
                            TimerComboBox {
                                id: alarmWeekday
                                visible: alarmRepeat.currentIndex === 2
                                // Day names via i18n — same language as the rest of the UI
                                model: [i18n("Sun"), i18n("Mon"), i18n("Tue"), i18n("Wed"),
                                        i18n("Thu"), i18n("Fri"), i18n("Sat")]
                                currentIndex: new Date().getDay()
                                Accessible.name: i18n("Weekday")
                            }
                        }

                        PlasmaComponents3.Label {
                            text: i18n("Volume:"); elide: Text.ElideRight; Layout.maximumWidth: parent.width / 2 - Kirigami.Units.smallSpacing
                            font.pointSize: Kirigami.Theme.smallFont.pointSize
                        }
                        TimerSpinBox {
                            id: alarmVolume
                            // The floor is 15%: an alarm must never be silent.
                            from: 15; to: 100
                            stepSize: 5
                            value: 40
                            textFromValue: function(v) { return v + "%" }
                            valueFromText: function(t) { return parseInt(t) || 40 }
                            Accessible.name: i18n("Volume")
                        }
                    }

                    RowLayout {
                        Layout.fillWidth: true
                        spacing: Kirigami.Units.smallSpacing

                        QQC2.CheckBox {
                            id: alarmAwake
                            Layout.fillWidth: true
                            text: i18n("Keep the computer awake until the alarm")
                            checked: true
                            font.pointSize: Kirigami.Theme.smallFont.pointSize
                        }
                        QQC2.Button {
                            icon.name: "list-add"
                            text: i18n("Add")
                            enabled: alarmToneOnly.checked
                                     || (alarmStation.currentIndex >= 0
                                         && alarmStation.currentIndex < stationsModel.count)
                            onClicked: {
                                var repeats = ["once", "daily", "weekly"]
                                if (alarmToneOnly.checked) {
                                    root.addAlarm(i18n("Wake-up tone"), "chime:", "",
                                                  alarmHH.value, alarmMM.value,
                                                  repeats[alarmRepeat.currentIndex],
                                                  alarmWeekday.currentIndex,
                                                  alarmVolume.value, alarmAwake.checked, "")
                                    return
                                }
                                var st = stationsModel.get(alarmStation.currentIndex)
                                if (!st || !st.hostname) return
                                root.addAlarm(st.name, st.hostname, st.favicon || "",
                                              alarmHH.value, alarmMM.value,
                                              repeats[alarmRepeat.currentIndex],
                                              alarmWeekday.currentIndex,
                                              alarmVolume.value, alarmAwake.checked,
                                              st.uuid || "")
                            }
                        }
                    }
                }
            }

            // ── Scheduled recordings panel ───────────────────────────────
            Rectangle {
                Layout.fillWidth: true
                Layout.margins: Kirigami.Units.smallSpacing
                implicitHeight: schedCol.implicitHeight + Kirigami.Units.smallSpacing * 3
                radius: Kirigami.Units.smallSpacing * 1.5
                color: Qt.alpha(Kirigami.Theme.textColor, 0.03)
                border.width: 1
                border.color: Qt.alpha(root.accent, 0.25)

                ColumnLayout {
                    id: schedCol
                    anchors.fill: parent
                    anchors.margins: Kirigami.Units.smallSpacing * 1.5
                    spacing: Kirigami.Units.smallSpacing

                    RowLayout {
                        Layout.fillWidth: true
                        spacing: Kirigami.Units.smallSpacing
                        Kirigami.Icon {
                            source: "media-record"
                            Layout.preferredWidth: Kirigami.Units.iconSizes.medium
                            Layout.preferredHeight: Kirigami.Units.iconSizes.medium
                            color: "#E0463C"
                        }
                        PlasmaComponents3.Label {
                            Layout.fillWidth: true; wrapMode: Text.WordWrap
                            text: i18n("Scheduled recordings")
                            font.weight: Font.DemiBold
                            color: root.accentText
                        }
                    }

                    // Existing schedules
                    Repeater {
                        model: root.recSchedules

                        RowLayout {
                            id: schedItem
                            required property var modelData
                            required property int index
                            Layout.fillWidth: true
                            spacing: Kirigami.Units.smallSpacing

                            PlasmaComponents3.Label {
                                Layout.fillWidth: true
                                text: {
                                    var s = schedItem.modelData
                                    var when = root._pad2(s.hh) + ":" + root._pad2(s.mm)
                                    // Day names via i18n, NOT Qt.locale(): the catalog
                                    // keeps them in the widget's language, while the
                                    // system locale may be something else entirely.
                                    var days = [i18n("Sun"), i18n("Mon"), i18n("Tue"), i18n("Wed"),
                                                i18n("Thu"), i18n("Fri"), i18n("Sat")]
                                    var d = new Date(s.nextRun)
                                    var rep = s.repeat === "daily" ? i18n("Daily")
                                            : s.repeat === "weekly" ? i18n("Every %1", days[s.weekday])
                                            : days[d.getDay()] + " " + Qt.formatDate(d, Qt.locale(), Locale.ShortFormat)
                                    return "⏺ " + rep + " " + when + " · " + i18n("%1 min", s.durationMin) + " · " + s.station
                                }
                                textFormat: Text.PlainText
                                elide: Text.ElideRight
                                maximumLineCount: 1
                                font.pointSize: Kirigami.Theme.smallFont.pointSize
                            }
                            ConfirmButton {
                                implicitWidth: Kirigami.Units.gridUnit * 1.6
                                implicitHeight: implicitWidth
                                iconScale: 0.5
                                opacity: armed ? 1.0 : 0.7
                                restingTip: i18n("Remove this schedule")
                                onConfirmed: root.removeRecSchedule(schedItem.index)
                            }
                        }
                    }

                    PlasmaComponents3.Label {
                        visible: root.recSchedules.length === 0
                        text: i18n("No scheduled recordings yet — add one below."); Layout.fillWidth: true; wrapMode: Text.WordWrap
                        opacity: 0.55
                        font.pointSize: Kirigami.Theme.smallFont.pointSize
                    }

                    Kirigami.Separator { Layout.fillWidth: true; opacity: 0.4 }

                    // Add form: station · time · duration · repeat · [+]
                    GridLayout {
                        Layout.fillWidth: true
                        columns: 2
                        columnSpacing: Kirigami.Units.smallSpacing
                        rowSpacing: Kirigami.Units.smallSpacing

                        PlasmaComponents3.Label {
                            text: i18n("Station:")
                            font.pointSize: Kirigami.Theme.smallFont.pointSize
                        }
                        StationPicker {
                            id: schedStation
                            Layout.fillWidth: true
                            model: stationsModel
                            Accessible.name: i18n("Station")
                        }

                        PlasmaComponents3.Label {
                            text: i18n("Start:")
                            font.pointSize: Kirigami.Theme.smallFont.pointSize
                        }
                        RowLayout {
                            spacing: Kirigami.Units.smallSpacing
                            TimerClockBox {
                                id: schedHH
                                from: 0; to: 23
                                value: 20
                                wrap: true
                                Accessible.name: i18n("Start hour")
                            }
                            PlasmaComponents3.Label { text: ":" }
                            TimerClockBox {
                                id: schedMM
                                from: 0; to: 59
                                stepSize: 5
                                value: 0
                                wrap: true
                                Accessible.name: i18n("Start minute")
                            }
                        }

                        PlasmaComponents3.Label {
                            text: i18n("Duration:")
                            font.pointSize: Kirigami.Theme.smallFont.pointSize
                        }
                        TimerSpinBox {
                            id: schedDuration
                            from: 5; to: 600; stepSize: 5; value: 60
                            textFromValue: function(v) { return i18n("%1 min", v) }
                            valueFromText: function(t) { return RecLogic.typedMinutes(t, 60) }
                            Accessible.name: i18n("Duration in minutes")
                        }

                        PlasmaComponents3.Label {
                            text: i18n("Repeat:")
                            font.pointSize: Kirigami.Theme.smallFont.pointSize
                        }
                        Flow {
                            Layout.fillWidth: true; spacing: Kirigami.Units.smallSpacing
                            TimerComboBox {
                                id: schedRepeat
                                model: [i18n("Once"), i18n("Daily"), i18n("Weekly")]
                                Accessible.name: i18n("Repeat")
                            }
                            TimerComboBox {
                                id: schedWeekday
                                visible: schedRepeat.currentIndex === 2
                                // Day names via i18n — same language as the rest of the UI
                                model: [i18n("Sun"), i18n("Mon"), i18n("Tue"), i18n("Wed"),
                                        i18n("Thu"), i18n("Fri"), i18n("Sat")]
                                currentIndex: new Date().getDay()
                                Accessible.name: i18n("Weekday")
                            }
                        }
                    }

                    RowLayout {
                        Layout.fillWidth: true
                        spacing: Kirigami.Units.smallSpacing

                        PlasmaComponents3.Label {
                            Layout.fillWidth: true
                            text: i18n("Recordings are for personal use only.")
                            visible: addSchedButton.selRecordable || schedStation.currentIndex < 0
                            opacity: 0.5
                            font.pointSize: Kirigami.Theme.smallFont.pointSize - 1
                            font.italic: true
                            elide: Text.ElideRight
                        }
                        // Shown instead of the hint when the selected station's
                        // stream type can't be captured (station lists and local files) —
                        // a disabled button alone would be a silent no-op.
                        PlasmaComponents3.Label {
                            Layout.fillWidth: true
                            visible: !addSchedButton.selRecordable && schedStation.currentIndex >= 0 && stationsModel.count > 0
                            text: i18n("This source cannot be recorded")
                            opacity: 0.7
                            font.pointSize: Kirigami.Theme.smallFont.pointSize
                            elide: Text.ElideRight
                        }
                        QQC2.Button {
                            id: addSchedButton
                            readonly property bool selRecordable:
                                schedStation.currentIndex >= 0
                                && schedStation.currentIndex < stationsModel.count
                                && root.canRecordUrl(stationsModel.get(schedStation.currentIndex).hostname || "")
                            icon.name: "list-add"
                            text: i18n("Add")
                            enabled: selRecordable
                            onClicked: {
                                var st = stationsModel.get(schedStation.currentIndex)
                                if (!st || !st.hostname) return
                                var repeats = ["once", "daily", "weekly"]
                                root.addRecSchedule(st.name, st.hostname,
                                                    schedHH.value, schedMM.value,
                                                    schedDuration.value,
                                                    repeats[schedRepeat.currentIndex],
                                                    schedWeekday.currentIndex)
                            }
                        }
                    }
                }
            }

            }
        }
    }

    ListModel {
        id: filteredStationsModel
    }
    property string _listed: ""   // what that list was last asked for

    function rebuildFilteredModel() {
        // A logo saved mid-drag took the row out of the listener's hand. The
        // list takes in what came meanwhile once they let go.
        if (stationView.dragActive) return
        // What SHOULD be on screen (fold-blind filter, favorites order,
        // duplicate-name and hidden-favorite rules) is decided by the
        // tested logic in ReorderLogic.js. If the station sequence already
        // matches — a reorder the view performed live before persisting,
        // or a favicon that just backfilled — the roles are patched in
        // place and no delegate is recreated: the hover survives for the
        // next arrow click and the entry cascade stays quiet.
        const stations = []
        for (var i = 0; i < stationsModel.count; i++)
            stations.push(stationsModel.get(i))
        const typed = root.searchFilter.trim()
        const last = fullRepresentation._savedSearch
        // A click is possible during the typing delay, before the next directory request.
        const search = last?.typed === typed ? last : (typed ? _readStationQuery(typed) : null)
        const results = ReorderLogic.buildFilteredRows(
            stations, root.favoriteNames, root.searchFilter, root.favoritesOnly, fullRepresentation._webHeld,
            search, _countryCodeOf)
        const rows = listPage.unavailableUrl ? results.filter(row => row.hostname !== listPage.unavailableUrl) : results
        ViewLogic.showRows(fullRepresentation, stationView, filteredStationsModel, rows,
                           [root.favoritesOnly, root.searchFilter, search?.text, search?.country, search?.audio])
    }

    Connections {
        target: stationsModel
        // clear()+append() is how the model reloads (main.qml
        // reloadStationsModel), including when a recovered logo is saved.
        // Qt.callLater coalesces the burst: a 200-station reload used to run
        // the full rebuild once per append — O(n²) on every list load.
        function onCountChanged() { Qt.callLater(rebuildFilteredModel) }
    }

    Connections {
        target: root
        function onSearchFilterChanged() {
            // New text, new intent: a scope released for the OLD string
            // must not leak onto a query the user is typing now.
            if (root.searchFilter !== fullRepresentation._webScopeReleasedFor)
                fullRepresentation._webScopeReleasedFor = ""
            // During the typing delay a click must already refer to the new text.
            ++fullRepresentation._webSearchSeq
            webResultsModel.clear()
            fullRepresentation._webPage = SearchLogic.pageAfter()
            fullRepresentation.webSearching = false
            fullRepresentation.webSearchFailed = false
            fullRepresentation.directoryPartial = false
            fullRepresentation._directorySpec = null
            fullRepresentation._webHeld = []
            rebuildFilteredModel()
            webSearchDebounce.restart()
            fullRepresentation._showGenres()
        }
        function onFavoritesOnlyChanged() { rebuildFilteredModel() }
        // A reorder the view already performed live arrives here as an
        // identical sequence and no-ops inside rebuildFilteredModel — the
        // old _favMovedFrom/_favMovedTo index handshake this replaces is
        // gone with all of its bounds-guard edge cases.
        function onFavoriteNamesChanged() { rebuildFilteredModel() }
        function onFaceShownChanged() { if (!root.faceShown) fullRepresentation._showGenres() }
    }

    Connections {
        target: listPage
        function onSimpleViewChanged() {
            if (listPage.simpleView) {
                // Trending and country lists can be open even with an empty field.
                filterField.clear()
                fullRepresentation.webScopeCc = ""
                fullRepresentation.webScopeName = ""
                fullRepresentation.runWebSearch("")
                if (root.faceShown) stationView.forceActiveFocus()
            } else if (!fullRepresentation._rbTags.length) {
                fullRepresentation._webFetchTags()
            }
        }
    }

    Component.onCompleted: {
        try {
            var h = JSON.parse(Plasmoid.configuration.searchHistory || "[]")
            if (Array.isArray(h))
                webHistory = h.filter(function(e) { return typeof e === "string" }).slice(0, 8)
        } catch (e) {}
        rebuildFilteredModel()
        // The search text lives on the root (main.qml) and OUTLIVES this
        // representation; the results model lives HERE and does not. A fresh
        // representation reopened over inherited text used to show the old
        // query above an empty list — "the search broke" — until the text
        // was edited. Re-run it ourselves — and put the text back into the
        // field, or the list arrives filtered by a string the user cannot
        // see and Esc has nothing visible to clear.
        if (root.searchFilter !== "") {
            if (!listPage.searchShown) listPage.recoverySearch = true
            filterField.text = root.searchFilter
            webSearchDebounce.restart()
        }
        _showGenres()
        if (Plasmoid.configuration.simpleView !== true) _webFetchTags()
    }

    // True when any text/form input (search field, scheduler SpinBoxes /
    // ComboBoxes, volume slider) owns keyboard focus — the global Space/M
    // shortcuts must stay inert then. Walks up from the focus item so a
    // control's internal TextInput contentItem is caught too.
    function _inputFocused() {
        var it = fullRepresentation.Window.activeFocusItem
        while (it && it !== fullRepresentation) {
            if (it.hasOwnProperty("stepSize")      // SpinBox / Slider
                || it.hasOwnProperty("editText")   // ComboBox
                || it.hasOwnProperty("echoMode"))  // TextInput / TextField
                return true
            it = it.parent
        }
        return false
    }

    Keys.onPressed: (event) => {
        if (event.key === Qt.Key_Escape) {
            // Esc on any other page returns to the first one that has a tab,
            // the station list unless it is switched off; only from there may
            // it close the popup. An open podcast feed steps back to the shows first.
            var home = ViewLogic.firstVisibleView(root.shownViews())
            if (root.view === 3 && root.podcastEpisodesFor !== "") {
                root.podcastEpisodesFor = ""
                root.podcastFeedError = ""
                event.accepted = true
            } else if (root.view !== home) {
                root.view = home
                event.accepted = true
            } else if (root.view === 0 && filterField.text !== "") {
                filterField.text = ""
                event.accepted = true
            }
        } else if (event.key === Qt.Key_Space && !_inputFocused() && !event.isAutoRepeat) {
            // A true play/stop toggle: anything audible right now — a station,
            // a preview, a local file, a cast session — stops. Without the
            // stop branch, Space during a preview (lastPlay === -1) started
            // station 0 over it instead of stopping. Timeshift takes the
            // same roads here as the play button and the panel click.
            root.transport("PlayPause")
            event.accepted = true
        } else if (event.key === Qt.Key_M && !_inputFocused() && root.view !== 0) {
            if (!event.isAutoRepeat) root.setUserVolume(playMusicOutput.volume > 0 ? 0 : root.targetVolume())
            event.accepted = true
        } else if (root.view === 0 && !_inputFocused() && typeToSearch(event)) {
            // Open-and-type: any letter nobody above claimed lands in the search
            // field, from anywhere on the list page. BELOW Space, so the transport
            // toggle keeps working; M mutes on the other pages only: here it is the
            // first letter of "metal", and typing it muted the radio and searched "etal".
            event.accepted = true
        } else if (root.view === 0 && !stationView.activeFocus && !_inputFocused()) {
            ViewLogic.enterList(event, stationView, isPlaying() || root._casting ? lastPlay : -1, ListView.Contain)
        }
    }

    header: PlasmaExtras.PlasmoidHeading {
        id: headerArea

        focus: true
        height: headingRow.height + navTabs.implicitHeight
        background.visible: Plasmoid.userBackgroundHints !== PlasmaCore.Types.ShadowBackground

        Heading {
            id: headingRow
            anchors.top: parent.top
            anchors.left: parent.left
            anchors.right: parent.right
            // In a low popup the pages need the room more: below 24 units the heading gives
            // up what the popup loses, down to the title alone, and for a recovery at once.
            height: Kirigami.Units.gridUnit
                    * ((recovery.requested || listPage.recoverySearch) && fullRepresentation.height < Kirigami.Units.gridUnit * 24
                       ? 2.5 : Math.max(2.5, Math.min(4.5, fullRepresentation.height / Kirigami.Units.gridUnit - 19.5)))
            anchors.leftMargin: Kirigami.Units.smallSpacing * 1.5
            // The heading text stays clear of the corner's buttons.
            anchors.rightMargin: Kirigami.Units.smallSpacing * 1.5 + seatButtons.width
        }

        // The pin, and the way to a window of its own and back (SeatButtons.qml).
        SeatButtons {
            id: seatButtons
            anchors.top: parent.top
            anchors.right: parent.right
            anchors.topMargin: Kirigami.Units.smallSpacing
            anchors.rightMargin: Kirigami.Units.smallSpacing
            planar: root.planar
            inWindow: playerWindow.seat === "window"
            pinned: Plasmoid.configuration.pin
            onPinToggled: (on) => Plasmoid.configuration.pin = on
            onMoveAsked: playerWindow.detached = !playerWindow.detached
        }

        // The popup's map, finally on the surface: four labeled tabs.
        // Before this bar the pages hid behind an unlabeled folder icon,
        // a post-first-play header button and an undiscoverable swipe —
        // and the alarms sat three clicks deep on the downloads page.
        PlasmaComponents3.TabBar {
            id: navTabs
            // Width comes from the heading. The buttons already depend on it.
            implicitWidth: fullRepresentation._navTabsNeed
            // Icons alone where the names do not fit, and in the lowest popups once a large font needs their line for the stop button
            readonly property int tabDisplay: availableWidth / fullRepresentation._visibleTabCount < Kirigami.Units.gridUnit * 3.5
                                              || (fullRepresentation.height < Kirigami.Units.gridUnit * 22 && tabWords.height >= Kirigami.Units.gridUnit)
                                              ? QQC2.AbstractButton.IconOnly : QQC2.AbstractButton.TextUnderIcon
            FontMetrics { id: tabWords; font.pointSize: Kirigami.Theme.smallFont.pointSize - 1 }
            readonly property real labelSize: ViewLogic.labelSize(Array.from(contentChildren, tab => tab.visible ? tab.text : ""), word => tabWords.advanceWidth(word),
                                                                  availableWidth / fullRepresentation._visibleTabCount - Kirigami.Units.smallSpacing * 1.5, tabWords.font.pointSize)
            anchors.top: headingRow.bottom
            anchors.left: parent.left
            anchors.right: parent.right

            // Two-way sync with root.view, imperative like the SwipeView's:
            // a declarative binding would break on the first click.
            Component.onCompleted: currentIndex = root.view
            onCurrentIndexChanged: {
                if (root.view !== currentIndex) root.view = currentIndex
            }
            Connections {
                target: root
                function onViewChanged() {
                    if (navTabs.currentIndex !== root.view) navTabs.currentIndex = root.view
                }
            }

            // Icon above label: four side-by-side labels wrap into
            // hyphen soup at popup width; stacked they stay whole in
            // every language the catalog carries.
            PlasmaComponents3.TabButton {
                visible: root.viewVisible(0)
                // Same equal-share workaround the other tabs carry.
                // The bar hands every tab an equal slice of ITSELF, so a
                // hidden one keeping its slice left the remaining tabs
                // huddled at the left with a hole beside them (seen on the
                // 5K desk the day the switches shipped). Share between what
                // is actually on screen instead.
                width: visible
                       ? navTabs.availableWidth / fullRepresentation._visibleTabCount
                       : 0
                icon.name: "radio"
                text: i18n("Stations")
                display: visible ? navTabs.tabDisplay : QQC2.AbstractButton.IconOnly
                PlasmaComponents3.ToolTip { text: i18n("Stations") }
                font.pointSize: navTabs.labelSize
                leftPadding: Kirigami.Units.smallSpacing / 2
                rightPadding: Kirigami.Units.smallSpacing / 2
                // Reachable by Tab, but a MOUSE click must not leave keyboard
                // focus on the tab — otherwise the focused button swallows the
                // global Space play/stop shortcut (the old CircleButton nav did
                // not grab click-focus, so Space kept working after navigating).
                focusPolicy: Qt.TabFocus
            }
            PlasmaComponents3.TabButton {
                visible: root.viewVisible(1)
                // The bar hands every tab an equal slice of ITSELF, so a
                // hidden one keeping its slice left the remaining tabs
                // huddled at the left with a hole beside them (seen on the
                // 5K desk the day the switches shipped). Share between what
                // is actually on screen instead.
                width: visible
                       ? navTabs.availableWidth / fullRepresentation._visibleTabCount
                       : 0
                icon.name: "view-media-lyrics"
                text: i18n("Playing")
                display: visible ? navTabs.tabDisplay : QQC2.AbstractButton.IconOnly
                PlasmaComponents3.ToolTip { text: i18n("Playing") }
                font.pointSize: navTabs.labelSize
                leftPadding: Kirigami.Units.smallSpacing / 2
                rightPadding: Kirigami.Units.smallSpacing / 2
                // Reachable by Tab, but a MOUSE click must not leave keyboard
                // focus on the tab — otherwise the focused button swallows the
                // global Space play/stop shortcut (the old CircleButton nav did
                // not grab click-focus, so Space kept working after navigating).
                focusPolicy: Qt.TabFocus
            }
            PlasmaComponents3.TabButton {
                visible: root.viewVisible(2)
                // An invisible button keeps its equal-share slot on this
                // Qt (measured: a hidden tab held its 100px in a 500px
                // bar, leaving a hole) — undefined resets to auto-share.
                // The bar hands every tab an equal slice of ITSELF, so a
                // hidden one keeping its slice left the remaining tabs
                // huddled at the left with a hole beside them (seen on the
                // 5K desk the day the switches shipped). Share between what
                // is actually on screen instead.
                width: visible
                       ? navTabs.availableWidth / fullRepresentation._visibleTabCount
                       : 0
                icon.name: "folder-music"
                text: i18n("My Music")
                display: visible ? navTabs.tabDisplay : QQC2.AbstractButton.IconOnly
                PlasmaComponents3.ToolTip { text: i18n("My Music") }
                font.pointSize: navTabs.labelSize
                leftPadding: Kirigami.Units.smallSpacing / 2
                rightPadding: Kirigami.Units.smallSpacing / 2
                // Reachable by Tab, but a MOUSE click must not leave keyboard
                // focus on the tab — otherwise the focused button swallows the
                // global Space play/stop shortcut (the old CircleButton nav did
                // not grab click-focus, so Space kept working after navigating).
                focusPolicy: Qt.TabFocus
            }
            PlasmaComponents3.TabButton {
                visible: root.viewVisible(3)
                // An invisible button keeps its equal-share slot on this
                // Qt (measured: a hidden tab held its 100px in a 500px
                // bar, leaving a hole) — undefined resets to auto-share.
                // The bar hands every tab an equal slice of ITSELF, so a
                // hidden one keeping its slice left the remaining tabs
                // huddled at the left with a hole beside them (seen on the
                // 5K desk the day the switches shipped). Share between what
                // is actually on screen instead.
                width: visible
                       ? navTabs.availableWidth / fullRepresentation._visibleTabCount
                       : 0
                icon.name: "application-rss+xml"
                text: i18n("Podcasts")
                display: visible ? navTabs.tabDisplay : QQC2.AbstractButton.IconOnly
                PlasmaComponents3.ToolTip { text: i18n("Podcasts") }
                font.pointSize: navTabs.labelSize
                leftPadding: Kirigami.Units.smallSpacing / 2
                rightPadding: Kirigami.Units.smallSpacing / 2
                // Reachable by Tab, but a MOUSE click must not leave keyboard
                // focus on the tab — otherwise the focused button swallows the
                // global Space play/stop shortcut (the old CircleButton nav did
                // not grab click-focus, so Space kept working after navigating).
                focusPolicy: Qt.TabFocus
            }
            PlasmaComponents3.TabButton {
                visible: root.viewVisible(4)
                // An invisible button keeps its equal-share slot on this
                // Qt (measured: a hidden tab held its 100px in a 500px
                // bar, leaving a hole) — undefined resets to auto-share.
                // The bar hands every tab an equal slice of ITSELF, so a
                // hidden one keeping its slice left the remaining tabs
                // huddled at the left with a hole beside them (seen on the
                // 5K desk the day the switches shipped). Share between what
                // is actually on screen instead.
                width: visible
                       ? navTabs.availableWidth / fullRepresentation._visibleTabCount
                       : 0
                icon.name: "clock"
                text: i18n("Timers")
                display: visible ? navTabs.tabDisplay : QQC2.AbstractButton.IconOnly
                PlasmaComponents3.ToolTip { text: i18n("Timers") }
                font.pointSize: navTabs.labelSize
                leftPadding: Kirigami.Units.smallSpacing / 2
                rightPadding: Kirigami.Units.smallSpacing / 2
                // Reachable by Tab, but a MOUSE click must not leave keyboard
                // focus on the tab — otherwise the focused button swallows the
                // global Space play/stop shortcut (the old CircleButton nav did
                // not grab click-focus, so Space kept working after navigating).
                focusPolicy: Qt.TabFocus
            }
        }
    }

    footer: PlasmaExtras.PlasmoidHeading {
        background.visible: Plasmoid.userBackgroundHints !== PlasmaCore.Types.ShadowBackground

        RowLayout {
            anchors.fill: parent
            anchors.leftMargin: Kirigami.Units.smallSpacing
            anchors.rightMargin: Kirigami.Units.smallSpacing
            spacing: Kirigami.Units.smallSpacing

            // (The footer's sleep-timer button retired: the sleep timer
            // now lives on the Timers tab with the alarms and schedules, so
            // one clock served two homes. The running countdown still shows
            // in the status label below — "Sleeping in mm:ss".)

            PlasmaComponents3.Label {
                id: subtext

                Layout.fillWidth: true
                Layout.alignment: Qt.AlignVCenter
                horizontalAlignment: Text.AlignHCenter
                font.pointSize: Kirigami.Theme.smallFont.pointSize
                wrapMode: Text.Wrap
                maximumLineCount: 2
                elide: Text.ElideRight
                clip: true
                color: {
                    if (root.recording)
                        return root.recordRedText
                    if ((isError && !fullRepresentation._awaitingStation) || ViewLogic.offlineWord(isConnected, fullRepresentation._localPlayback, fullRepresentation._streamActive))
                        return Kirigami.Theme.negativeTextColor
                    else if (fullRepresentation._streamActive)
                        return root.accentText
                    else if (Plasmoid.userBackgroundHints === PlasmaCore.Types.ShadowBackground)
                        return Kirigami.Theme.highlightedTextColor
                    else
                        return Kirigami.Theme.textColor
                }
                text: {
                    if (root.recording) {
                        return "● REC " + root.recCounterText()
                               + (root._recScheduled ? " · " + root._recStationName : "")
                    }
                    if (root.sleepRemainingSec > 0) {
                        return i18n("Sleeping in %1", sleepFormatted())
                    }
                    if (root.downloading) {
                        return "⬇ " + i18n("Downloading…")
                    }
                    if (root._casting || (root._castFailedName !== "" && !isPlaying())) {
                        return root._casting ? i18n("Casting to %1", root._castName)
                             : root._castFailedRefused ? i18n("%1 cannot play this station", root._castFailedName)
                             : i18n("Could not cast to %1", root._castFailedName)
                    }
                    if (root._tsPaused || root._pausedFile !== null)
                        // Without this the paused footer read "Connecting…" —
                        // the loading-state branch below catches a stopped
                        // player — which looks like a hang, not a pause.
                        return root.tsBuffering ? i18n("Paused — still buffering live radio") : i18n("Paused")
                    if (ViewLogic.offlineWord(isConnected, fullRepresentation._localPlayback, fullRepresentation._streamActive))
                        return i18n("Check internet connection…")
                    else if (root.checkingDirectory)
                        return i18n("Checking the station directory…")
                    else if (recovery.requested)
                        return root._wantsPlaying ? i18n("Reconnecting…") : i18n("Station unavailable")
                    else if (root.isError && !fullRepresentation._awaitingStation)
                        return root._friendlyError !== "" ? root._friendlyError
                             : playMusic.errorString !== "" ? i18n("Error: %1", playMusic.errorString)
                             : i18n("The stream stopped sending data")
                    else if (fullRepresentation._streamActive) {
                        if (fullRepresentation._sounds && fullRepresentation._nowBitrate > 0)
                            return fullRepresentation._bitrateSourceText || i18n("Bitrate: %1 kb/s", fullRepresentation._nowBitrate)
                        else
                            return fullRepresentation._sounds ? "♪ " + i18n("Playing") : i18n("Connecting…")
                    } else if (ViewLogic.startingUp(playMusic.mediaStatus === MediaPlayer.LoadingMedia
                               || playMusic.mediaStatus === MediaPlayer.LoadedMedia, isPlaying(), fullRepresentation._awaitingStation))
                        // Qt reports LoadingMedia again on every retry.
                        return root._wantsPlaying && root._orderQuietSince > 0
                             ? i18n("Reconnecting…") : i18n("Connecting…")
                    else if (RetryLogic.betweenKnocks(root._wantsPlaying, root._healRetryAttempts))
                        return i18n("Reconnecting…")
                    else if (fullRepresentation._awaitingStation)
                        return i18n("Connecting…")
                    else if (root._friendlyError !== "")
                        return root._friendlyError  // a dead preview's word, until the next play or stop
                    else
                        return i18n("Choose a station to start listening")
                }
            }

            // Cast button — DLNA renderers (TVs, soundbars, network speakers) work with no extra packages;
            // Google Cast devices additionally appear when pychromecast is installed.
            CircleButton {
                id: castBtn
                Layout.alignment: Qt.AlignVCenter
                implicitWidth: Kirigami.Units.gridUnit * 2.2
                implicitHeight: implicitWidth
                // Always shown: this is the audio hub now (master volume +
                // output picker), and those need no python3. The cast, sync
                // and Bluetooth sections inside stay gated on _castAvailable,
                // so a machine without python3 still gets volume and output.
                visible: true
                // media-playback-cast was a guess and it exists in no icon
                // theme at all — not even Breeze, which ships everything else
                // this widget asks for. So the button lost its glyph in the
                // one state where feedback matters most: while casting. The
                // checked state already says "active", so the same
                // video-display carries both.
                iconName: (root._casting || root._castAvailable) ? "video-display" : "audio-volume-high"
                iconScale: 0.55
                checkable: true
                checked: root._casting
                keepIconColors: true
                tooltipText: root._casting
                             ? i18n("Casting to %1 — click to choose or stop", root._castName)
                             : root._castAvailable
                               ? i18n("Volume, output and devices (Chromecast, TV, speaker)")
                               : i18n("Volume and audio output")
                onClicked: {
                    if (!castMenu.opened) {
                        // Device discovery, Bluetooth and sync all need
                        // python3/pactl — skip the probes entirely without
                        // it (the menu still opens for volume and output).
                        if (root._castAvailable) {
                            root.castDiscover()
                            // Re-probe too: an adapter that came up after login
                            // (module reload, rfkill) should be noticed here,
                            // not only at the next plasmashell restart.
                            root.btProbe()
                            root.btList()
                        }
                        castMenu.open()
                    } else {
                        castMenu.close()
                    }
                }

                // A speaker powered off (or walking back in) while the menu
                // is OPEN: nothing else refreshes the Connected ticks, and a
                // stale tick turns the user's "reconnect" click into a
                // disconnect of a corpse. BT_LIST is serialized and seq'd —
                // a 5 s heartbeat costs nothing and only runs while looking.
                Timer {
                    // ...and only while the popup is actually on screen. The
                    // menu can stay "opened" inside a hidden popup (a click on
                    // the desktop hides the applet without closing the menu),
                    // and an unguarded heartbeat then spawned a bluetoothctl
                    // pipeline every 5 s forever — the same !faceShown pause
                    // every other timer here honours. A desktop face and a
                    // window never close, so a menu left open there slows the
                    // beat to 15 s until somebody is back at the face.
                    running: castMenu.opened && root.faceShown
                    interval: playerWindow.faceWatched ? 5000 : 15000
                    repeat: true
                    onTriggered: root.btList()
                }

                QQC2.Popup {
                    id: castMenu
                    y: -height - Kirigami.Units.smallSpacing
                    x: -width + parent.width
                    padding: Kirigami.Units.smallSpacing
                    modal: false
                    // 21 gu — the full-representation's own width. At 18 the
                    // balance row (checkbox + a full speaker name + slider +
                    // % + channel button) starved the slider to a sliver.
                    implicitWidth: Math.min(Kirigami.Units.gridUnit * 21, fullRepresentation.width - 2 * Kirigami.Units.smallSpacing)
                    // CloseOnPressOutsideParent (not ...Outside): the default
                    // policy closed the popup on the toggle button's own
                    // press, so the click's release always saw opened=false
                    // and REOPENED it — the close branch was dead code.
                    closePolicy: QQC2.Popup.CloseOnEscape | QQC2.Popup.CloseOnPressOutsideParent
                    // Keyboard: focus the list so arrow keys reach the rows
                    // and Esc closes the menu instead of leaking to the
                    // page-switch handler.
                    focus: true

                    // The most this menu may be tall: it opens UPWARD from the
                    // footer button, so it has to fit between the popup's top
                    // and the button — never clipping the header, on any popup
                    // height.
                    readonly property real _maxMenuH: Math.max(Kirigami.Units.gridUnit * 10,
                        fullRepresentation.height - Kirigami.Units.gridUnit * 5)
                    // The user's dragged height (0 = auto-fit the content,
                    // capped so it opens compact and scrolls rather than
                    // swallowing a tall popup). Always clamped to the available
                    // range, so it can never overflow. Remembered per config.
                    property real _userMenuH: 0
                    Component.onCompleted: _userMenuH = Plasmoid.configuration.castMenuHeight
                    readonly property real _menuH: Math.min(_maxMenuH,
                        _userMenuH > 0 ? Math.max(Kirigami.Units.gridUnit * 10, _userMenuH)
                                       : Math.min(castMenuColumn.implicitHeight,
                                                  Kirigami.Units.gridUnit * 24))

                    // A scroll container so the content (headers, pairing,
                    // sync controls, three device lists) never clips on a
                    // small popup — a QQC2 Popup cannot extend beyond its
                    // window — with a drag grip on top to resize it.
                    contentItem: ColumnLayout {
                        spacing: 0

                        // Resize grip — drag up to grow the menu, down to
                        // shrink it (it opens upward); double-click resets to
                        // auto-fit. The chosen height is remembered.
                        Item {
                            Layout.fillWidth: true
                            Layout.preferredHeight: Kirigami.Units.gridUnit
                            Rectangle {
                                anchors.centerIn: parent
                                width: Kirigami.Units.gridUnit * 2.5
                                height: 4
                                radius: 2
                                color: Qt.alpha(Kirigami.Theme.textColor,
                                    gripArea.pressed || gripArea.containsMouse ? 0.5 : 0.22)
                            }
                            MouseArea {
                                id: gripArea
                                anchors.fill: parent
                                hoverEnabled: true
                                cursorShape: Qt.SizeVerCursor
                                // Keep the drag here — a Flickable ancestor
                                // (the scroll view, the swipe pages) must not
                                // grab it partway and stall the resize.
                                preventStealing: true
                                // The grip sits at the TOP of a menu that
                                // grows UPWARD — so resizing moves the grip
                                // itself, and a local mouse.y feeds back into
                                // its own coordinate and the drag oscillates.
                                // Track the cursor in SCREEN space instead: it
                                // is where the finger physically is, unaffected
                                // by the menu resizing under it.
                                property real _startY: 0
                                property real _startH: 0
                                onPressed: (m) => {
                                    _startY = mapToGlobal(m.x, m.y).y
                                    _startH = castMenu._menuH
                                }
                                onPositionChanged: (m) => {
                                    if (!pressed) return
                                    var dy = mapToGlobal(m.x, m.y).y - _startY  // up = negative
                                    castMenu._userMenuH = Math.max(Kirigami.Units.gridUnit * 10,
                                        Math.min(castMenu._maxMenuH, _startH - dy))
                                }
                                onReleased: Plasmoid.configuration.castMenuHeight = Math.round(castMenu._userMenuH)
                                onDoubleClicked: {
                                    castMenu._userMenuH = 0
                                    Plasmoid.configuration.castMenuHeight = 0
                                }
                            }
                        }

                        PlasmaComponents3.ScrollView {
                        id: castMenuScroll
                        Layout.fillWidth: true
                        Layout.preferredHeight: castMenu._menuH
                        contentWidth: availableWidth
                        // The content is fitted to the width by design — an
                        // AsNeeded horizontal bar only feeds the padding<->
                        // visibility binding loop Plasma's ScrollView logs
                        // on every popup open.
                        PlasmaComponents3.ScrollBar.horizontal.policy: PlasmaComponents3.ScrollBar.AlwaysOff

                        ColumnLayout {
                        id: castMenuColumn
                        // The bar's width comes off whether it shows or not. The words wrapped beside it, the menu
                        // grew, the bar went and they fitted again, without end inside one layout: the desktop hung.
                        width: castMenuScroll.width - castMenuScroll.PlasmaComponents3.ScrollBar.vertical.width
                        spacing: Kirigami.Units.smallSpacing

                        // Title row — the menu is the one place everything
                        // audio-out lives, so it gets a proper header.
                        RowLayout {
                            Layout.fillWidth: true
                            Layout.margins: Kirigami.Units.smallSpacing
                            spacing: Kirigami.Units.smallSpacing
                            Kirigami.Icon {
                                source: "video-display"
                                color: root.accent
                                Layout.preferredWidth: Kirigami.Units.iconSizes.smallMedium
                                Layout.preferredHeight: Kirigami.Units.iconSizes.smallMedium
                            }
                            PlasmaComponents3.Label {
                                Layout.fillWidth: true
                                text: i18n("Play on")
                                font.weight: Font.DemiBold
                            }
                        }

                        Kirigami.Separator { Layout.fillWidth: true; opacity: 0.4 }

                        // Master volume, the one the per-speaker balances all follow (the panel
                        // icon's wheel nudges it without opening anything), under its name: on
                        // the default output it is the system's, and moves every application.
                        PlasmaComponents3.Label {
                            id: volumeCaption
                            Layout.leftMargin: Kirigami.Units.smallSpacing
                            readonly property string word: TransportLogic.volumeName(root.masterRoadOf(""), root._casting, root._castLocalPlay)
                            text: word === "system" ? i18n("System volume") : (word === "device" ? i18n("Device volume") : i18n("On Air volume"))
                            font.pointSize: Kirigami.Theme.smallFont.pointSize
                            opacity: 0.7
                        }
                        RowLayout {
                            Layout.fillWidth: true
                            Layout.leftMargin: Kirigami.Units.smallSpacing
                            Layout.rightMargin: Kirigami.Units.smallSpacing
                            spacing: Kirigami.Units.smallSpacing

                            // ONE knob per room: on the default sink (sync on, or follow-default
                            // routing) this row IS the system volume, the one the keyboard's keys
                            // turn. A pinned output and a device that plays alone keep the widget's
                            // own volume; the reasons are with TransportLogic.volumeRoad.
                            readonly property bool roomMode: root.masterRoadOf(masterVolumeSlider.dragRoad) === "sink"
                            // One answer for both gestures: which knob, and what a device that plays along is told.
                            function gesture(kind, level) {
                                var to = TransportLogic.masterGesture(kind, roomMode ? "sink" : "player", root._casting, root._castLocalPlay,
                                                                      level, playMusicOutput.volume, root.targetVolume(), root._ownMuted)
                                if (to.sink >= 0) root.setSinkMaster(to.sink)
                                if (to.sinkMute) root.toggleSinkMasterMute(to.castFollows)
                                if (to.player >= 0) root.setUserVolume(to.player)
                                if (to.cast >= 0) root._castSetVolume(to.cast)
                            }
                            readonly property real shownVol:
                                roomMode && root._sinkMasterPct >= 0
                                ? Math.min(1, root._sinkMasterPct / 100.0)
                                : playMusicOutput.volume
                            readonly property bool shownMuted: (roomMode && root._sinkMasterMuted) || shownVol <= 0

                            CircleButton {
                                implicitWidth: Kirigami.Units.gridUnit * 2
                                implicitHeight: implicitWidth
                                iconName: {
                                    if (parent.shownMuted) return "audio-volume-muted"
                                    if (parent.shownVol <= 0.33) return "audio-volume-low"
                                    if (parent.shownVol <= 0.66) return "audio-volume-medium"
                                    return "audio-volume-high"
                                }
                                iconScale: 0.5
                                tooltipText: parent.shownMuted ? i18n("Unmute") : i18n("Mute")
                                // Absolute gesture (mute/unmute names its level)
                                // — no step flag, so the auto-care park folds it
                                // as spoken rather than as a delta.
                                onClicked: parent.gesture("mute", 0)
                            }
                            PlasmaComponents3.Slider {
                                id: masterVolumeSlider
                                Layout.fillWidth: true
                                from: 0
                                to: 1
                                stepSize: 0.05
                                value: parent.shownVol
                                // A drag keeps the knob it began on, also when a cast ends or begins under it.
                                property string dragRoad: ""
                                onPressedChanged: dragRoad = pressed ? (parent.roomMode ? "sink" : "player") : ""
                                onMoved: parent.gesture("move", value)
                                Accessible.name: volumeCaption.text
                            }
                            PlasmaComponents3.Label {
                                text: Math.round(parent.shownVol * 100) + "%"
                                opacity: 0.7
                                Layout.minimumWidth: Kirigami.Units.gridUnit * 2
                                horizontalAlignment: Text.AlignRight
                            }
                        }

                        Kirigami.Separator { Layout.fillWidth: true; opacity: 0.4 }

                        // This computer. While casting it becomes a checkbox:
                        // tick it to ALSO play locally (multi-room), untick to
                        // silence the local output. With no devices selected
                        // it is simply the (checked) only output.
                        PlasmaComponents3.CheckDelegate {
                            Layout.fillWidth: true
                            text: i18n("This computer")
                            icon.name: "computer"
                            checked: root._castTargets.length === 0 || root._castLocalPlay
                            enabled: root._castTargets.length > 0 && (root._casting || isPlaying())
                            onToggled: {
                                root.castToggleLocal()
                                // Toggling breaks the declared checked binding
                                // — restore it, or after casting ends the sole
                                // playing output would read as unchecked.
                                checked = Qt.binding(function() {
                                    return root._castTargets.length === 0 || root._castLocalPlay
                                })
                            }
                        }

                        // Local output picker (Bluetooth speakers, HDMI,
                        // headphones…). Only shown when there is a choice.
                        // Which row shows over a list that changes under it
                        // is OutputBox.qml's to keep right.
                        OutputBox {
                            id: outputCombo
                            Layout.fillWidth: true
                            Layout.leftMargin: Kirigami.Units.gridUnit * 1.5
                            Layout.rightMargin: Kirigami.Units.smallSpacing
                            visible: mediaDevices.audioOutputs.length > 1
                            firstRow: i18n("System default output")
                            outs: mediaDevices.audioOutputs
                            wanted: Plasmoid.configuration.audioOutputDevice || ""
                            onChosen: (id) => root.setAudioOutputDevice(id)
                        }

                        // Every local output at once, in sync: a PipeWire
                        // combined sink with latency compensation delays the
                        // wired outputs to match Bluetooth, so multiple
                        // speakers play together instead of echoing.
                        PlasmaComponents3.CheckDelegate {
                            Layout.fillWidth: true
                            Layout.leftMargin: Kirigami.Units.gridUnit * 1.5
                            text: i18n("All local outputs, in sync")
                            icon.name: "speaker"
                            // The persisted wish keeps this row on screen even
                            // when the room is down to one output. The wish
                            // rebuilds the group by itself the moment a second
                            // sink appears — a headset connecting for a call is
                            // enough — and a switch that hides while its
                            // setting is armed leaves nowhere to turn that off.
                            // Measured on a machine left exactly so: one USB
                            // sink, combineWanted stuck true, and every
                            // Bluetooth connect brought the whole group back.
                            // The caretaker counts as a reason to show the row
                            // too: it can park the music and click into the
                            // room, and its own switch used to live only in
                            // the settings dialog. Anything that can make
                            // sound by itself must be switchable off from the
                            // place the sound comes from.
                            visible: root.sync._combineAvailable
                                     && (root.sync._combineWantActive
                                         || Plasmoid.configuration.combineWanted === true
                                         || Plasmoid.configuration.syncAutoCare === true
                                         || mediaDevices.audioOutputs.length >= 2)
                            // Bound to the intent flag OR the persisted wish,
                            // not the async pactl ack — and re-bound after
                            // every toggle, because the click itself severs a
                            // declarative binding. A failed fresh load sets
                            // neither and the box unchecks itself. Parked, or
                            // waiting for hardware to return, still reads as
                            // ON: the graph only sleeps and the next play or
                            // device event wakes it — an unchecked box would
                            // contradict what the user just looked at.
                            // Unchecking genuinely turns it off: the disable
                            // clears the wish and the resurrect knocks before
                            // its not-active early return.
                            checked: root.sync._combineWantActive
                                     || Plasmoid.configuration.combineWanted === true
                            onToggled: {
                                // fromUser: only this click may sweep stale
                                // per-speaker exclusions; the automatic
                                // rebuild roads must not.
                                if (checked) root.sync.combineOutputsEnable(true)
                                else root.sync.combineOutputsDisable()
                                checked = Qt.binding(function() {
                                    return root.sync._combineWantActive
                                           || Plasmoid.configuration.combineWanted === true
                                })
                            }

                            PlasmaComponents3.ToolTip {
                                text: i18n("Plays on every connected speaker at the same time — wired outputs are delayed to stay in step with Bluetooth.")
                            }
                        }

                        // The caretaker's own switch, beside the sync it tends: the
                        // listener who hears it work wants it off HERE, not after
                        // finding a dialog. This one stands in while the group is
                        // down; once the group is up the same setting is offered
                        // further down with its heartbeat, and the two used to show
                        // together under two names. Tuning by ear ignores the setting,
                        // so there it is not offered at all instead of ticking a lie.
                        PlasmaComponents3.CheckBox {
                            Layout.fillWidth: true
                            Layout.leftMargin: Kirigami.Units.gridUnit * 1.5
                            text: i18n("Keep it in tune by itself")
                            font.pointSize: Kirigami.Theme.smallFont.pointSize
                            visible: root.sync._combineAvailable
                                     && Plasmoid.configuration.syncManualOnly !== true
                                     && !root.sync._combineWantActive
                                     && !(root.sync._combineIdleParked && Plasmoid.configuration.combineWanted === true)
                                     && (Plasmoid.configuration.combineWanted === true
                                         || Plasmoid.configuration.syncAutoCare === true)
                            checked: Plasmoid.configuration.syncAutoCare === true
                            onToggled: {
                                Plasmoid.configuration.syncAutoCare = checked
                                checked = Qt.binding(function() {
                                    return Plasmoid.configuration.syncAutoCare === true
                                })
                            }

                            PlasmaComponents3.ToolTip {
                                text: i18n("Listens now and then while music plays and puts the speakers back in step on its own. Most people hear nothing, and the music is never interrupted — if it ever cannot fix the drift on its own, it says so and leaves the measuring to you.")
                            }
                        }

                        // Bluetooth speakers buffer more than they admit —
                        // this nudges the wired outputs back until they match.
                        RowLayout {
                            Layout.fillWidth: true
                            Layout.leftMargin: Kirigami.Units.gridUnit * 1.5
                            Layout.rightMargin: Kirigami.Units.smallSpacing
                            spacing: Kirigami.Units.smallSpacing
                            visible: root.sync._combineWantActive
                                     || (root.sync._combineIdleParked
                                         && Plasmoid.configuration.combineWanted === true)

                            PlasmaComponents3.Label {
                                text: i18n("Sync fine-tune"); wrapMode: Text.Wrap
                                Layout.fillWidth: true; Layout.maximumWidth: Math.ceil(implicitWidth)
                                font: Kirigami.Theme.smallFont
                                opacity: 0.7

                                // Named out loud because the automatic check
                                // prints a number in the same unit two lines
                                // below, and the two answer different
                                // questions: this is the delay being applied,
                                // that is the error still left over.
                                PlasmaComponents3.ToolTip {
                                    text: i18n("How far behind the Bluetooth speaker runs — the other outputs are held back by this much to match it. The automatic check below reports something else: how far apart they still land.")
                                }
                                HoverHandler { id: syncTuneHover }
                            }
                            PlasmaComponents3.Slider {
                                id: syncSlider
                                Layout.fillWidth: true; Layout.minimumWidth: Kirigami.Units.gridUnit * 3.5; Layout.preferredWidth: Layout.minimumWidth
                                Accessible.name: i18n("Sync fine-tune")
                                from: 0
                                // Matches the calibration's sanity ceiling —
                                // slow televisions really sit past 500 ms.
                                to: 900
                                stepSize: 10
                                value: Plasmoid.configuration.syncOffsetMs || 0
                                // Applied on RELEASE, not per step: each apply
                                // swaps the loopbacks — quiet since the 2026-08-10
                                // crossfade, but a drag once stuttered per notch.
                                // The WHEEL has no press cycle at all (the
                                // PC3 slider scrolls via its own internal
                                // MouseArea), so wheel moves settle through
                                // a short debounce instead — one flurry of
                                // notches, one apply.
                                onPressedChanged: {
                                    if (!pressed) {
                                        syncWheelSettle.stop()
                                        root.sync.setSyncOffset(value)
                                    }
                                }
                                onMoved: {
                                    if (!pressed) syncWheelSettle.restart()
                                }
                                Timer {
                                    id: syncWheelSettle
                                    interval: 600
                                    repeat: false
                                    onTriggered: root.sync.setSyncOffset(syncSlider.value)
                                }

                                PlasmaComponents3.ToolTip {
                                    text: i18n("If the Bluetooth speaker still trails the wired ones, raise this until they play together.")
                                }
                            }
                            // Typing beats nudging: the slider steps by 10
                            // (coarse and fast), but an ear that knows it
                            // wants exactly 154 gets to say 154.
                            PlasmaComponents3.TextField {
                                id: syncMsField
                                Layout.preferredWidth: Kirigami.Units.gridUnit * 3
                                horizontalAlignment: Text.AlignRight
                                font: Kirigami.Theme.smallFont
                                validator: IntValidator { bottom: 0; top: 900 }
                                Accessible.name: i18n("Sync delay in milliseconds")
                                text: Math.round(syncSlider.value).toString()
                                onEditingFinished: {
                                    var v = parseInt(text, 10);
                                    if (isFinite(v)) {
                                        v = Math.max(0, Math.min(900, v));
                                        // setSyncOffset writes the config; the
                                        // slider's declared value binding pulls
                                        // it along. Assigning syncSlider.value
                                        // directly would DESTROY that binding,
                                        // and a later calibration result would
                                        // then never move the slider again.
                                        root.sync.setSyncOffset(v);
                                    }
                                    // Hand the display back to the slider —
                                    // an edit must not freeze the field for
                                    // the rest of the session.
                                    text = Qt.binding(function() {
                                        return Math.round(syncSlider.value).toString();
                                    });
                                }
                                PlasmaComponents3.ToolTip {
                                    text: i18n("Type an exact delay in milliseconds — the slider moves in steps of ten.")
                                }
                            }
                            PlasmaComponents3.Label {
                                text: i18n("ms")
                                font: Kirigami.Theme.smallFont
                                opacity: 0.7
                            }
                        }

                        // One button instead of ears: clicks through each
                        // speaker, the microphone times the arrivals, the
                        // slider sets itself.
                        PlasmaComponents3.ItemDelegate {
                            Layout.fillWidth: true
                            Layout.leftMargin: Kirigami.Units.gridUnit * 1.5
                            visible: root.sync._combineWantActive && root.sync.calibPhase === ""
                                     && Plasmoid.configuration.syncManualOnly !== true
                            enabled: root.sync.calibPairReady()
                            text: i18n("Calibrate with the microphone")
                            icon.name: "audio-input-microphone"
                            onClicked: root.sync.calibrateSync()

                            PlasmaComponents3.ToolTip {
                                // The tooltip has to say which sound this
                                // button will actually make: with the
                                // inaudible setting on it measures the delay
                                // with the sweep and leaves the balance
                                // alone, because matching loudness needs a
                                // sound the microphone can weigh.
                                text: Plasmoid.configuration.syncUltrasonic !== false
                                      ? i18n("Measures with a tone too high to hear how far the Bluetooth speaker trails, and sets the delay automatically. Speaker balance is left as it is — matching loudness needs a sound you would hear.")
                                      : i18n("Plays a few loud clicks through each speaker and measures with the microphone how far the Bluetooth speaker trails — the delay is set automatically.")
                            }
                        }

                        // The whole ride, both rounds: the quiet gap between
                        // the calibration clicks and the check clicks reads
                        // as "done" — this row stays up until it really is.
                        RowLayout {
                            Layout.fillWidth: true
                            Layout.leftMargin: Kirigami.Units.gridUnit * 1.5
                            Layout.margins: Kirigami.Units.smallSpacing
                            spacing: Kirigami.Units.smallSpacing
                            visible: root.sync.calibPhase !== ""
                            PlasmaComponents3.BusyIndicator {
                                implicitWidth: Kirigami.Units.iconSizes.small
                                implicitHeight: implicitWidth
                            }
                            PlasmaComponents3.Label {
                                Layout.fillWidth: true
                                text: root.sync.calibPhase !== "clicks" ? i18n("Round 2 of 2 — quiet, checking the result…")
                                      : Plasmoid.configuration.syncUltrasonic !== false ? i18n("Round 1 of 2 — measuring with a tone too high to hear…")
                                      : i18n("Round 1 of 2 — clicks through every speaker…")
                                font.pointSize: Kirigami.Theme.smallFont.pointSize
                                font.weight: Font.DemiBold
                                // The full sentence must be readable, not
                                // clipped at the popup's edge — it wraps.
                                wrapMode: Text.WordWrap
                                // Red on purpose: this is the one line that
                                // must catch the eye before someone decides
                                // the quiet gap means "done" and walks off
                                // mid-measurement. Theme red, both schemes.
                                color: Kirigami.Theme.negativeTextColor
                            }
                            // The way OUT. A measurement the user did not
                            // ask for this minute (the caretaker's verify)
                            // used to play its clicks with no control in
                            // sight — the row is visible whenever a run is
                            // on, even if the sync box was unticked mid-run.
                            PlasmaComponents3.Button {
                                icon.name: "process-stop"
                                text: i18n("Stop")
                                onClicked: root.sync.calibrateCancel()
                                PlasmaComponents3.ToolTip {
                                    text: i18n("Stops the measurement and restores the music volume.")
                                }
                            }
                        }

                        // A grey button with no word is a riddle: when the
                        // pair is not there, say WHY the room cannot be
                        // measured instead of leaving a dead control.
                        PlasmaComponents3.Label {
                            Layout.fillWidth: true
                            Layout.leftMargin: Kirigami.Units.gridUnit * 2.2
                            visible: root.sync._combineWantActive
                                     && root.sync.calibPhase === ""
                                     && !root.sync.calibPairReady()
                            text: i18n("Calibration needs a Bluetooth speaker in the group — connect one and the button wakes up.")
                            font: Kirigami.Theme.smallFont
                            opacity: 0.6
                            wrapMode: Text.WordWrap
                        }

                        // The opt-in caretaker: a sweep through each speaker
                        // every few minutes, pitched above what most adults
                        // hear, and one automatic re-verify when it confirms
                        // a drift.
                        PlasmaComponents3.CheckBox {
                            Layout.fillWidth: true
                            Layout.leftMargin: Kirigami.Units.gridUnit * 1.5
                            visible: (root.sync._combineWantActive
                                      || (root.sync._combineIdleParked
                                          && Plasmoid.configuration.combineWanted === true))
                                     && Plasmoid.configuration.syncManualOnly !== true
                            checked: Plasmoid.configuration.syncAutoCare === true
                            onToggled: {
                                Plasmoid.configuration.syncAutoCare = checked;
                                // Tick it and the first check starts now,
                                // not at the next tick of a six-minute
                                // timer — the answer belongs to the moment
                                // the box was clicked.
                                if (checked) root.sync.noteAutoCareEnabled();
                            }
                            text: i18n("Keep sync tuned automatically")

                            PlasmaComponents3.ToolTip {
                                text: i18n("Plays a short tone too high to hear through each speaker every few minutes and re-checks the sync when they drift apart. Audio is processed on this computer only: a short recording is kept for the check and deleted after it, and nothing is sent anywhere.")
                            }
                        }

                        // The caretaker's heartbeat: the last check's verdict
                        // and time, so "is it even running?" has an answer.
                        PlasmaComponents3.Label {
                            Layout.fillWidth: true
                            Layout.leftMargin: Kirigami.Units.gridUnit * 2.2
                            visible: Plasmoid.configuration.syncAutoCare === true
                                     && root.sync.driftLastText !== ""
                                     && (root.sync._combineWantActive
                                         || (root.sync._combineIdleParked
                                             && Plasmoid.configuration.combineWanted === true))
                            text: root.sync.driftLastText
                            font: Kirigami.Theme.smallFont
                            opacity: 0.6
                            wrapMode: Text.WordWrap
                        }

                        // The number the automatic checks actually settled
                        // on. The slider above shows the seed the user set;
                        // corrections land in the per-device map, so a
                        // speaker that has been quietly retuned for a week
                        // was playing at a delay nothing on screen admitted.
                        PlasmaComponents3.Label {
                            Layout.fillWidth: true
                            Layout.leftMargin: Kirigami.Units.gridUnit * 2.2
                            // The map and the seed are named so the binding
                            // re-runs when a correction lands — a bare
                            // function call would show the startup value
                            // forever.
                            readonly property string tuned: {
                                var mapDep = Plasmoid.configuration.syncOffsetMap;
                                var seedDep = Plasmoid.configuration.syncOffsetMs;
                                return root.sync.autoTunedSummary();
                            }
                            visible: tuned !== ""
                                     && (root.sync._combineWantActive
                                         || (root.sync._combineIdleParked
                                             && Plasmoid.configuration.combineWanted === true))
                            text: i18n("Tuned automatically — %1", tuned)
                            font: Kirigami.Theme.smallFont
                            opacity: 0.6
                            wrapMode: Text.WordWrap
                        }

                        // The whole microphone road, refused in one place.
                        // Some people would simply rather set it by ear than
                        // have a widget listen to their room, and that is a
                        // complete answer — the slider alone does the job.
                        PlasmaComponents3.CheckBox {
                            Layout.fillWidth: true
                            Layout.leftMargin: Kirigami.Units.gridUnit * 1.5
                            visible: root.sync._combineWantActive
                                     || (root.sync._combineIdleParked
                                         && Plasmoid.configuration.combineWanted === true)
                            checked: Plasmoid.configuration.syncManualOnly === true
                            onToggled: {
                                Plasmoid.configuration.syncManualOnly = checked;
                                // Turning it on has to stop what is already
                                // running, not just hide the switch for it —
                                // an armed caretaker would otherwise keep
                                // measuring behind a hidden checkbox.
                                if (checked) Plasmoid.configuration.syncAutoCare = false;
                            }
                            text: i18n("Set the delay by ear (no microphone)")

                            PlasmaComponents3.ToolTip {
                                text: i18n("Hides the microphone measurement and the automatic checks, and never listens to the room. Use the fine-tune slider above until the speakers sound together.")
                            }
                        }

                        // The sweep is inaudible to people, not to pets.
                        // Off means every measurement uses the audible
                        // click and wants a quiet room, which is exactly
                        // how this worked before the sweep existed.
                        PlasmaComponents3.CheckBox {
                            Layout.fillWidth: true
                            Layout.leftMargin: Kirigami.Units.gridUnit * 1.5
                            visible: root.sync._combineWantActive
                                     || (root.sync._combineIdleParked
                                         && Plasmoid.configuration.combineWanted === true)
                            checked: Plasmoid.configuration.syncUltrasonic !== false
                            onToggled: Plasmoid.configuration.syncUltrasonic = checked
                            text: i18n("Measure with a tone too high to hear")

                            PlasmaComponents3.ToolTip {
                                text: i18n("Measures with an 18–19 kHz sweep, which most adults cannot hear and music does not reach, so the room can stay noisy. Younger ears often can hear it, and dogs and cats certainly do — turn it off and measurement uses a short audible click instead, which needs a quiet room.")
                            }
                        }

                        // A remembered sync member whose sink is gone right
                        // now (speaker asleep or powered off) used to just
                        // VANISH from the rows above — which read as "the
                        // widget forgot my speaker". Say what is true.
                        Repeater {
                            model: btDevicesModel
                            delegate: PlasmaComponents3.Label {
                                required property string mac
                                required property string name
                                required property bool connected
                                Layout.fillWidth: true
                                Layout.leftMargin: Kirigami.Units.gridUnit * 2.2
                                visible: !connected
                                         && root._syncRemembersMac(mac)
                                         && (root.sync._combineWantActive
                                             || (root.sync._combineIdleParked
                                                 && Plasmoid.configuration.combineWanted === true))
                                // The balance rides along as a bare number:
                                // the slider cannot be shown for a speaker
                                // with no sink to bind to, and its VALUE was
                                // the part worth knowing — the row said
                                // "remembered" while withholding at what
                                // level. A percentage needs no translation,
                                // so the sentence itself stays as it is in
                                // all twelve catalogs.
                                text: i18n("%1 is remembered for the sync — connect it and it rejoins automatically.", name)
                                      + (root._syncTrimTextFor(mac) !== ""
                                         ? "  " + root._syncTrimTextFor(mac) : "")
                                font: Kirigami.Theme.smallFont
                                opacity: 0.6
                                wrapMode: Text.WordWrap
                            }
                        }

                        // Per-speaker balance while the combined output runs:
                        // the volume slider stays the master for the room,
                        // each speaker keeps its share of it. Applied to our
                        // own loopback only — other applications' audio and
                        // the speaker's own buttons are left alone.
                        Repeater {
                            // The FULL sink list, not the group: an excluded
                            // speaker must keep its row or there would be no
                            // way to bring it back in.
                            model: root.sync._combineWantActive ? root.sync._combineAllSinks() : []
                            delegate: RowLayout {
                                id: balanceRow
                                required property string modelData
                                readonly property string trimKey: root.sync._trimKeyForSink(modelData)
                                readonly property bool inGroup: { void root.sync._exclRev; return root.sync.syncDeviceIncluded(trimKey) }
                                Layout.fillWidth: true
                                Layout.leftMargin: Kirigami.Units.gridUnit * 1.5
                                Layout.rightMargin: Kirigami.Units.smallSpacing
                                spacing: Kirigami.Units.smallSpacing

                                // A speaker can sit an evening out without
                                // being disconnected — "everything except
                                // the bedroom" is one click.
                                PlasmaComponents3.CheckBox {
                                    Accessible.name: i18n("%1 plays in the group", root.sync.outputDescription(balanceRow.modelData))
                                    checked: balanceRow.inGroup
                                    onToggled: {
                                        root.sync.setSyncDeviceIncluded(balanceRow.trimKey, checked)
                                        // The click broke the declarative
                                        // binding — put it back so an
                                        // enable-time exclusion reset (or a
                                        // second widget instance) still
                                        // reaches this box.
                                        checked = Qt.binding(function() { return balanceRow.inGroup })
                                    }

                                    PlasmaComponents3.ToolTip {
                                        text: i18n("Whether this speaker plays in the group — untick to leave it out without disconnecting it. Remembered for the device.")
                                    }
                                }
                                PlasmaComponents3.Label {
                                    // Wide enough that "JBL Xtreme 3" and "USB Audio Front…"
                                    // read whole. In a narrow popup the name gives way first.
                                    Layout.fillWidth: true; Layout.preferredWidth: Kirigami.Units.gridUnit * 8; Layout.maximumWidth: Layout.preferredWidth
                                    text: root.sync.portUnplugged(balanceRow.modelData)
                                          ? i18n("%1 (nothing plugged in)",
                                                 root.sync.outputDescription(balanceRow.modelData))
                                          : root.sync.outputDescription(balanceRow.modelData)
                                    font: Kirigami.Theme.smallFont
                                    opacity: balanceRow.inGroup ? 0.7 : 0.35
                                    elide: Text.ElideRight
                                }
                                PlasmaComponents3.Slider {
                                    id: balanceSlider
                                    Layout.fillWidth: true
                                    // Never collapse to a sliver, whatever the
                                    // name label claims — a balance slider you
                                    // cannot grab is not a control.
                                    Layout.minimumWidth: Kirigami.Units.gridUnit * 3.5; Layout.preferredWidth: Layout.minimumWidth
                                    Accessible.name: i18n("Balance of %1", root.sync.outputDescription(balanceRow.modelData))
                                    from: 5
                                    to: 100
                                    stepSize: 1
                                    enabled: balanceRow.inGroup
                                    value: { void root.sync._trimRev; return Math.round(root.sync.trimOf(balanceRow.trimKey) * 100) }
                                    onMoved: root.sync.setDeviceTrim(balanceRow.trimKey, value / 100)

                                    PlasmaComponents3.ToolTip {
                                        text: i18n("This speaker's share of the volume — the balance follows every master move and is remembered for the device. It scales only what this widget plays; the per-device volume in the system's audio settings is a separate, untouched layer — which is why those numbers differ from these sliders.")
                                    }
                                }
                                PlasmaComponents3.Label {
                                    text: Math.round(balanceSlider.value) + "%"
                                    font: Kirigami.Theme.smallFont
                                    opacity: 0.7
                                }
                                // Stereo pair, one click at a time: ST → L →
                                // R → M. Two speakers set to L and R make a
                                // true pair; M is the mono mix for a speaker
                                // standing alone in another room.
                                PlasmaComponents3.ToolButton {
                                    id: channelButton
                                    readonly property string chMode: { void root.sync._chanRev; return root.sync.channelOf(balanceRow.trimKey) }
                                    enabled: balanceRow.inGroup
                                    Layout.preferredWidth: Kirigami.Units.gridUnit * 2
                                    text: chMode === "L" ? i18nc("compact: speaker plays the left channel", "L")
                                        : chMode === "R" ? i18nc("compact: speaker plays the right channel", "R")
                                        : chMode === "M" ? i18nc("compact: speaker plays a mono mix", "M")
                                        : i18nc("compact: speaker plays plain stereo", "ST")
                                    font.bold: chMode !== "S"
                                    onClicked: root.sync.cycleDeviceChannel(balanceRow.trimKey)

                                    PlasmaComponents3.ToolTip {
                                        text: i18n("Which channels this speaker plays: stereo, left only, right only, or a mono mix of both. Set one speaker to L and another to R for a true stereo pair — remembered for the device.")
                                    }
                                }
                            }
                        }

                        // Paired Bluetooth speakers/headphones that are not
                        // connected yet — one click connects and, once the
                        // sink appears, playback is routed onto it. Connected
                        // ones can be dropped the same way. Pairing happens
                        // either right below ("Pair a new speaker…") or in
                        // System Settings — BlueZ remembers it, not us.
                        Kirigami.Separator {
                            Layout.fillWidth: true
                            visible: root._btAvailable
                            opacity: 0.4
                        }

                        RowLayout {
                            Layout.fillWidth: true
                            Layout.margins: Kirigami.Units.smallSpacing
                            spacing: Kirigami.Units.smallSpacing
                            visible: root._btAvailable
                            Kirigami.Icon {
                                source: "network-bluetooth"
                                Layout.preferredWidth: Kirigami.Units.iconSizes.small
                                Layout.preferredHeight: Kirigami.Units.iconSizes.small
                                opacity: 0.7
                            }
                            PlasmaComponents3.Label {
                                Layout.fillWidth: true
                                text: i18n("Bluetooth")
                                font.weight: Font.DemiBold
                                opacity: 0.7
                            }
                        }

                        // An empty device list is ambiguous — say WHY. A dead
                        // adapter (firmware, rfkill, no hardware) and "nothing
                        // paired yet" look identical otherwise, and users
                        // blame the widget for the system's Bluetooth being
                        // down.
                        PlasmaComponents3.Label {
                            Layout.fillWidth: true
                            Layout.margins: Kirigami.Units.smallSpacing
                            visible: root._btAvailable && !root._btControllerUp
                            text: i18n("Bluetooth is off or no adapter is available — check System Settings.")
                            font: Kirigami.Theme.smallFont
                            opacity: 0.6
                            wrapMode: Text.WordWrap
                        }

                        PlasmaComponents3.Label {
                            Layout.fillWidth: true
                            Layout.margins: Kirigami.Units.smallSpacing
                            visible: root._btAvailable && root._btControllerUp
                                     && btDevicesModel.count === 0 && !root._btListing
                            text: i18n("No paired Bluetooth audio devices — use \"Pair a new speaker…\" below, or pair once in System Settings.")
                            font: Kirigami.Theme.smallFont
                            opacity: 0.6
                            wrapMode: Text.WordWrap
                        }

                        Repeater {
                            model: btDevicesModel
                            delegate: RowLayout {
                                id: btRow
                                required property string mac
                                required property string name
                                required property bool connected
                                Layout.fillWidth: true
                                spacing: Kirigami.Units.smallSpacing
                                // The tick first, so Tab meets the speaker and then its Forget;
                                // laid out from the right, Forget still stands at the far left.
                                layoutDirection: Qt.RightToLeft

                                // One hover for the WHOLE row, gaps included: per-child hover made
                                // the trash blink while the pointer crossed the seam to the tick.
                                HoverHandler { id: btRowHover }

                                PlasmaComponents3.CheckDelegate {
                                    id: btRowDelegate
                                    Layout.fillWidth: true
                                    focusPolicy: Qt.TabFocus
                                    // Connected is not the same as audible, and
                                    // the tick used to claim it was: a JBL that
                                    // links up without its A2DP profile answers
                                    // "Connected: yes" while no sink of its own
                                    // ever appears — the speaker chirps, the row
                                    // ticks, and the music keeps coming out of
                                    // the computer with nothing on screen to
                                    // explain it. The audio node is the honest
                                    // witness, so the row says which of the two
                                    // it has.
                                    readonly property bool audioReady: {
                                        var m = btRow.mac.replace(/:/g, "_").toUpperCase()
                                        var outs = mediaDevices.audioOutputs
                                        for (var i = 0; i < outs.length; i++)
                                            if (String(outs[i].id).toUpperCase().indexOf(m) !== -1)
                                                return true
                                        return false
                                    }
                                    text: root._btConnectingMac === btRow.mac
                                          ? i18n("%1 — connecting…", btRow.name)
                                          : (btRow.connected && !audioReady
                                             ? i18n("%1 — linked, no sound yet", btRow.name)
                                             : btRow.name)
                                    icon.name: btRow.connected && !audioReady
                                               ? "dialog-warning" : "network-bluetooth"
                                    checked: btRow.connected && audioReady
                                    enabled: root._btConnectingMac === "" && root._btPairingMac === ""
                                    onToggled: {
                                        // The click itself severed the binding
                                        // (the CheckDelegate wrote checked) —
                                        // restore it FIRST, or the tick would
                                        // flicker against every later model
                                        // refresh instead of tracking it.
                                        var wasConnected = btRow.connected
                                        checked = Qt.binding(function() {
                                            return btRow.connected && btRowDelegate.audioReady
                                        })
                                        if (wasConnected) root.btDisconnect(btRow.mac)
                                        else root.btConnect(btRow.mac, btRow.name)
                                    }
                                }

                                // Forget at the FAR LEFT, a full row away from the tick: nobody should guess
                                // which of two neighbours a click lands on. Two taps, because the road back
                                // is a fresh pairing, and the first is dropped when the button goes (Escape).
                                ConfirmButton {
                                    id: btForgetBtn
                                    Layout.preferredWidth: Kirigami.Units.gridUnit * 1.8
                                    Layout.preferredHeight: Kirigami.Units.gridUnit * 1.8
                                    Layout.alignment: Qt.AlignVCenter
                                    iconName: "user-trash"
                                    iconScale: 0.5
                                    opacity: armed ? 1.0 : ((btRowHover.hovered || activeFocus || btRowDelegate.activeFocus) ? 0.75 : 0.0)
                                    visible: (opacity > 0.0 || activeFocus || btRowDelegate.activeFocus) && root._btConnectingMac === ""
                                             && root._btPairingMac === ""
                                    Behavior on opacity { NumberAnimation { duration: Kirigami.Units.shortDuration } }
                                    restingTip: i18n("Forget this device (unpair)")
                                    onConfirmed: root.btForget(btRow.mac)
                                }
                            }
                        }

                        // Freshly discovered, not yet paired — one click
                        // pairs, trusts and connects, and the music follows.
                        Repeater {
                            model: btFoundModel
                            delegate: PlasmaComponents3.ItemDelegate {
                                required property string mac
                                required property string name
                                Layout.fillWidth: true
                                text: root._btPairingMac === mac
                                      ? i18n("%1 — pairing…", name)
                                      : i18n("%1 — new, click to pair", name)
                                icon.name: "list-add"
                                enabled: root._btPairingMac === ""
                                onClicked: root.btPairNew(mac, name)
                            }
                        }

                        PlasmaComponents3.ItemDelegate {
                            Layout.fillWidth: true
                            visible: root._btAvailable && !root._btScanning
                            text: i18n("Pair a new speaker…")
                            icon.name: "edit-find"
                            onClicked: root.btScan()
                        }

                        RowLayout {
                            Layout.fillWidth: true
                            Layout.margins: Kirigami.Units.smallSpacing
                            visible: root._btScanning
                            spacing: Kirigami.Units.smallSpacing
                            PlasmaComponents3.BusyIndicator {
                                implicitWidth: Kirigami.Units.iconSizes.small
                                implicitHeight: implicitWidth
                            }
                            PlasmaComponents3.Label {
                                Layout.fillWidth: true
                                text: i18n("Searching — put the speaker in pairing mode…")
                                font: Kirigami.Theme.smallFont
                                opacity: 0.7
                                wrapMode: Text.WordWrap
                            }
                        }

                        Kirigami.Separator { Layout.fillWidth: true; opacity: 0.4; visible: root._castAvailable }

                        RowLayout {
                            // No cast bridge, no search: the heading stood over a verdict nobody reached.
                            visible: root._castAvailable
                            Layout.fillWidth: true
                            Layout.margins: Kirigami.Units.smallSpacing
                            spacing: Kirigami.Units.smallSpacing
                            Kirigami.Icon {
                                source: "network-wireless"
                                Layout.preferredWidth: Kirigami.Units.iconSizes.small
                                Layout.preferredHeight: Kirigami.Units.iconSizes.small
                                opacity: 0.7
                            }
                            PlasmaComponents3.Label {
                                Layout.fillWidth: true
                                text: i18n("WiFi & network")
                                font.weight: Font.DemiBold
                                opacity: 0.7
                            }
                        }

                        Repeater {
                            model: castDevicesModel
                            // Per-role required properties, NOT `required property var model`: a role named "model"
                            // shadowed the delegate's model object and left every row blank (2026.8).
                            delegate: ColumnLayout {
                                id: castRow
                                required property string kind
                                required property string uuid
                                required property string name
                                required property string host
                                required property int port
                                required property string deviceModel
                                required property string location
                                // Speaker groups made in the Google Home app are one mDNS entry with this model name.
                                // Google keeps the members sample-synced — the only true whole-home sync we can offer.
                                readonly property bool isGroup: deviceModel === "Google Cast Group"
                                readonly property bool isTarget: root.castTargetIndex(uuid) >= 0
                                // Ticked and asked, and it turned this station's address down. The tick stays, so the row has to
                                // say it: a Ruark that refused sat beside a television that played with nothing to tell them apart.
                                readonly property bool refused: root.castRefused(uuid)
                                Layout.fillWidth: true
                                spacing: 0

                                PlasmaComponents3.CheckDelegate {
                                    Layout.fillWidth: true
                                    text: castRow.isGroup ? i18n("%1 (speaker group)", castRow.name) : castRow.name
                                    // The icon answers "how is this connected?" — WiFi fan vs Bluetooth rune vs the group glyph —
                                    // so the menu reads at a glance which radio a device is on (asked for explicitly: everything
                                    // connectable from one place). A device that refused the station wears a warning in its place.
                                    icon.name: castRow.refused ? "dialog-warning" : castRow.isGroup ? "audio-speakers-symbolic" : "network-wireless"
                                    checked: castRow.isTarget
                                    PlasmaComponents3.ToolTip { text: castRow.refused ? i18n("Cannot play this station") : "" }
                                    onToggled: root.castToggleDevice({
                                        "kind": castRow.kind, "uuid": castRow.uuid, "name": castRow.name,
                                        "host": castRow.host, "port": castRow.port,
                                        "deviceModel": castRow.deviceModel, "location": castRow.location
                                    })
                                }

                                // Balance for a picked device — its share of
                                // the master volume, so one slider drives all
                                // rooms without flattening their levels. A
                                // freshly joined device adopts the loudness
                                // it already had.
                                RowLayout {
                                    Layout.fillWidth: true
                                    Layout.leftMargin: Kirigami.Units.gridUnit * 2
                                    Layout.rightMargin: Kirigami.Units.smallSpacing
                                    spacing: Kirigami.Units.smallSpacing
                                    visible: castRow.isTarget

                                    PlasmaComponents3.Label {
                                        text: i18n("Balance")
                                        font: Kirigami.Theme.smallFont
                                        opacity: 0.7
                                    }
                                    PlasmaComponents3.Slider {
                                        id: castBalanceSlider
                                        Layout.fillWidth: true
                                        from: 5
                                        to: 100
                                        stepSize: 1
                                        value: { void root.sync._trimRev; return Math.round(root.sync.trimOf(castRow.uuid) * 100) }
                                        onMoved: root.sync.setDeviceTrim(castRow.uuid, value / 100)

                                        PlasmaComponents3.ToolTip {
                                            text: i18n("This device's share of the volume — the balance follows every master move and is remembered for the device.")
                                        }
                                    }
                                    PlasmaComponents3.Label {
                                        text: Math.round(castBalanceSlider.value) + "%"
                                        font: Kirigami.Theme.smallFont
                                        opacity: 0.7
                                    }
                                }
                            }
                        }

                        // Honesty about multi-room: every target buffers the
                        // stream on its own, so separately-picked devices sit
                        // seconds apart and there is no protocol-level way to
                        // line them up. Only a Cast speaker group (made in
                        // Google Home, clock-synced by Google, one entry
                        // here) plays in true sync — point the user there.
                        PlasmaComponents3.Label {
                            Layout.fillWidth: true
                            Layout.margins: Kirigami.Units.smallSpacing
                            visible: root._castTargets.length > 1
                            text: i18n("Each device buffers on its own, so rooms may play a few seconds apart. For perfectly synced speakers, group them in the Google Home app — the group appears here as a single device.")
                            wrapMode: Text.Wrap
                            opacity: 0.6
                            font.pointSize: Kirigami.Theme.smallFont.pointSize
                        }

                        // One-click way out: stop every device, back to local.
                        PlasmaComponents3.ItemDelegate {
                            Layout.fillWidth: true
                            visible: root._castTargets.length > 0
                            text: i18n("Stop casting everywhere")
                            icon.name: "media-playback-stop"
                            onClicked: {
                                root.castDisconnect()
                                castMenu.close()
                            }
                        }

                        RowLayout {
                            Layout.fillWidth: true
                            Layout.margins: Kirigami.Units.smallSpacing
                            visible: root._castDiscovering
                            PlasmaComponents3.BusyIndicator {
                                implicitWidth: Kirigami.Units.iconSizes.small
                                implicitHeight: Kirigami.Units.iconSizes.small
                                running: parent.visible
                            }
                            PlasmaComponents3.Label {
                                text: i18n("Searching for devices…")
                                opacity: 0.7
                            }
                        }

                        PlasmaComponents3.Label {
                            Layout.fillWidth: true
                            Layout.margins: Kirigami.Units.smallSpacing
                            visible: root._castAvailable && !root._castDiscovering && castDevicesModel.count === 0
                            text: i18n("No devices found on your network")
                            wrapMode: Text.Wrap
                            opacity: 0.6
                            font.pointSize: Kirigami.Theme.smallFont.pointSize
                        }
                        }
                        }
                    }
                }
            }

            // (The footer's volume button retired: master volume moved into
            // the output hub with the routing, sync and per-speaker balance
            // it governs. Quick nudges still ride the panel icon's scroll
            // wheel and the keyboard, no menu needed.)
        }
    }

    function sleepFormatted() {
        const total = root.sleepRemainingSec
        if (total <= 0) return ""
        const m = Math.floor(total / 60)
        const s = total % 60
        return (m < 10 ? "0" + m : m) + ":" + (s < 10 ? "0" + s : s)
    }
}
