# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""Exercise station queries and pagination with an untrusted directory page."""

import os
import re
import subprocess
from pathlib import Path

import pytest


def test_station_audio_search(tmp_path: Path) -> None:
    runner = os.environ.get("QMLTESTRUNNER", "/usr/lib/qt6/bin/qmltestrunner")
    if not os.access(runner, os.X_OK):
        pytest.skip(f"no Qt 6 qmltestrunner at {runner}")
    ui = Path(__file__).resolve().parents[1] / "package/contents/ui"
    (tmp_path / "ui").symlink_to(ui, target_is_directory=True)
    source = (ui / "FullRepresentation.qml").read_text()
    audition = re.search(r"^    function _isAuditionedStation\(.*?^    \}", (ui / "main.qml").read_text(), re.M | re.S)
    assert audition
    empty = source.split("id: emptyList", 1)[1].split("visible: ", 1)[1].split("\n                        spacing:", 1)[0]
    more_label = source.index('i18n("Show more results")')
    more_start = source.rindex("PlasmaComponents3.ToolButton {", 0, more_label)
    more_end = source.index("\n                        }", more_label)
    more_button = source[more_start:more_end] + "\n}"
    def control(marker: str, end_marker: str) -> str:
        at = source.index(marker)
        start = source.rindex("PlasmaComponents3.ToolButton {", 0, at)
        return source[start:source.index(end_marker, at)]

    start = source.index("                StationSearchControls {")
    directory_button = source[start:source.index("\n                CircleButton {", start)].replace(
        "StationSearchControls {", "ARP.StationSearchControls {")
    start = source.index("    LiveSongSearch {")
    song_dialog = source[start:source.index("\n    }", start) + 6]
    song_dialog = song_dialog.replace("LiveSongSearch {", "ARP.LiveSongSearch {")
    closed = next(line for line in source.splitlines() if line.strip().startswith("onSongSearchAvailableChanged:"))
    result_row = source.split("id: webItem", 1)[1]
    preview_mark = next(line.strip() for line in result_row.splitlines() if "readonly property bool isPreviewing:" in line)
    preview_press = next(line.strip() for line in result_row.splitlines() if "Accessible.onPressAction:" in line)
    toggle = re.search(r"^([ ]+)function togglePreview\(\) \{.*?^\1\}", result_row, re.M | re.S)
    assert toggle
    shortcut = control('objectName: "extraDirectoryShortcut"', "\n                        PlasmaComponents3.Label {")
    view = source.split("id: stationView", 1)[1]
    margins = view[view.index("leftMargin:"):view.index("model: filteredStationsModel")]
    footer = view.split("footer: Column {", 1)[1]
    footer_size = footer[footer.index("visible:"):footer.index("Item { width: 1;")]
    methods = []
    for name in ("_readStationQuery", "runWebSearch", "_webAppendResults", "_webMark", "_webFinish", "loadMoreWeb",
                 "_directoryPage", "_webSinkDead", "_probeKick", "useDirectory", "rebuildFilteredModel"):
        body = re.search(rf"^    function {name}\(.*?^    \}}", source, re.M | re.S)
        assert body, name
        methods.append(body[0].replace("Plasmoid.configuration", "options"))
    for changed in ("onDirectoriesAvailableChanged", "on_DirectoryVisibleChanged"):
        handler = re.search(rf"^    {changed}: \{{.*?^    \}}", source, re.M | re.S)
        assert handler
        methods.append(handler[0])
    qml = """
import QtQuick
import QtQuick.Controls as QQC2
import "ui" as ARP
import QtTest
import org.kde.plasma.components as PlasmaComponents3
import org.kde.kirigami as Kirigami
import "ui/SearchLogic.js" as SearchLogic
import "ui/ReorderLogic.js" as ReorderLogic
import "ui/FaviconLogic.js" as FaviconLogic
import "ui/ViewLogic.js" as ViewLogic
TestCase {
    id: fullRepresentation
    width: 400
    height: 240
    visible: true
    when: windowShown
    name: "StationAudioSearch"
    property string webSearchMode: "all"
    property bool extraDirectories: false
    property bool directoryPartial: false
    property bool directoriesAvailable: true
    property bool songSearchAvailable: false
    // Plasma can put a popup on an overlay whose own size is still zero.
    Item { width: 0; height: 0; SONG_DIALOG }
    SONG_CLOSED
    property bool _directoryVisible: true
    property var _directorySpec: null
    property var directoryCalls: []
    QtObject {
        id: extraDirectory
        function request(spec, offset, limit, receive, retry) {
            directoryCalls.push({spec:spec,offset:offset,limit:limit,receive:receive,retry:retry})
        }
    }
    property string webSearchOrder: "votes"
    property string webScopeCc: ""
    property var _savedSearch: null
    property string webScopeName: ""
    property string _webScopeReleasedFor: ""
    property string _webLastTyped: ""
    property string _webLastQs: ""
    property string _webFlacPage: ""
    property var _webAudio: null
    property var _webPage: ({})
    property var _webHeld: []
    property alias _probeVerdicts: stationChecks.verdicts
    property var knocks: []
    property int _webSearchSeq: 0
    property int _webLastParsed: 0
    property int _webLastConsumed: 0
    property int webResultCap: 30
    property int webResultCapMax: 300
    property bool webSearching: false
    property bool webSearchFailed: false
    property bool _webScopeInherited: false
    property bool _webScopeBare: false
    property string requestPath: ""
    property var reply
    property string history: ""
    property var options: ({showDiscoveryRow:true})
    Item {
        id: webItem
        property var model: ({name:"Slow FM",url:"https://example.org/slow.pls",country:"Finland",cc:"FI"})
        PREVIEW_MARK
        PREVIEW_PRESS
        PREVIEW_TOGGLE
    }
    ListModel { id: stationsModel }
    ListModel { id: filteredStationsModel }
    property string _listed: ""
    ListModel { id: webResultsModel }
    QtObject {
        id: listPage
        property bool simpleView: false
        property string unavailableUrl: ""
    }
    DIRECTORY_BUTTON
    DIRECTORY_SHORTCUT
    Timer { id: webSearchDebounce }
    QtObject {
        id: root
        property string searchFilter: "6000+ kb/s"
        property var favoriteNames: []
        property bool favoritesOnly: false
        property string downloadDirPath: "/music"
        property string _previewUrl: ""
        property string _previewSaveUrl: ""
        property var _lastAudition: null
        AUDITION_MATCH
        property bool _casting: false
        property string bigFace: _casting ? "stop" : "play"
        property bool tsShifted: false
        property int livePresses: 0
        function timeshiftBackToLive() { livePresses++; tsShifted = false }
        property var preview: []
        property int stops: 0
        function stopWithFade() { stops++; _previewUrl = "" }
        function previewStation(name, url, favicon, uuid, raw, codec, bitrate, country) {
            _lastAudition = {name:name,url:url,uuid:uuid}
            preview = [name,url,favicon,uuid,raw,codec,bitrate,country]
        }
        function _rbFetch(path, ms, receive) { requestPath = path; reply = receive }
    }
    function isPlaying() { return false }
    function i18n(s) { return s }
    ListView {
        id: stationView
        anchors.fill: parent
        LIST_MARGINS
        model: stationsModel
        delegate: Item { width: 400; height: 40 }
        footer: Column {
            width: stationView.width
            FOOTER_SIZE
            Repeater {
                model: webResultsModel
                Item { width: 400; height: 40 }
            }
            MORE_BUTTON
            Item { width: 400; height: 24; visible: fullRepresentation.webSearchFailed && !fullRepresentation.webSearching }
        }
    }
    readonly property bool emptyMessage: EMPTY_BINDING
    function _ensureCountryList() {}
    function _countryCodeOf(text) { return SearchLogic.countryCode(text, SearchLogic.countryAliases(), null) }
    ARP.StationAvailability {
        id: stationChecks
        model: webResultsModel
        timerOwner: fullRepresentation
        addressRole: "url"
        fallbackRole: "rawUrl"
        active: _directoryVisible
        makeRequest: () => ({DONE: 4, HEADERS_RECEIVED: 2, open: function(method, url) { this.url = url },
            setRequestHeader: function() {}, send: function() {
                knocks.push(this.url); this.readyState = 4; this.status = 0; this.onreadystatechange()
            }})
    }
    function _armXhrTimeout() { return null }
    function _clearXhrTimeout() {}
    function _webBoostRelevance(q) {}
    function _webWordPass(q, typed, seq, tail) { return false }
    function _webRememberQuery(q) { history = q }
    function row(n, codec, bitrate) {
        return {name:n, codec:codec, bitrate:bitrate, url:"https://example.org/"+n}
    }
    function test_second_press_cancels_the_preview_while_the_playlist_is_opening() {
        try {
            root.preview = []
            root.stops = 0
            webItem.Accessible.pressAction()
            compare(root.preview[1],webItem.model.url)
            compare(root.preview[7], "Finland")
            root._previewUrl = webItem.model.url
            root.bigFace = "stop"
            verify(webItem.isPreviewing,"An opening result must offer Stop")
            root.preview = []
            webItem.Accessible.pressAction()
            compare(root.stops,1)
            compare(root.preview.length,0)
            // A failed preview keeps its address so the user can star it and retry.
            root._previewUrl = webItem.model.url
            root.bigFace = "play"
            verify(!webItem.isPreviewing)
            webItem.Accessible.pressAction()
            compare(root.preview[1],webItem.model.url)
            compare(root.stops,1)
        } finally {
            root._previewUrl = ""
            root.bigFace = Qt.binding(() => root._casting ? "stop" : "play")
        }
    }
    function answer(rows) { reply({status:200,responseText:JSON.stringify(rows)}) }
    function test_one_stream_can_have_two_station_previews() {
        const keep = webItem.model
        try {
            root._previewUrl = keep.url
            root.bigFace = "stop"
            root.stops = 0
            root._lastAudition = {name:"Jazz Tokyo", uuid:"jp"}
            webItem.model = {name:"Jazz Bogota",url:keep.url,rbUuid:"co"}
            verify(!webItem.isPreviewing, "Another station on the same stream must offer Preview")
            webItem.Accessible.pressAction()
            compare(root.stops,0)
            compare(root.preview[3],"co")
            verify(webItem.isPreviewing)
            webItem.Accessible.pressAction()
            compare(root.stops,1)
        } finally {
            root._previewUrl = ""
            root._lastAudition = null
            webItem.model = keep
            root.bigFace = Qt.binding(() => root._casting ? "stop" : "play")
        }
    }
    function test_shared_stream_does_not_change_a_saved_stations_country() {
        const previous = root.searchFilter
        const url = "https://example.org/shared"
        const other = {name:"Abaco Libros",url:url,stationuuid:"co",country:"Colombia",countrycode:"CO"}
        try {
            stationsModel.append({name:"ALR Jazz Radio",hostname:url,uuid:"jp",country:"JP"})
            root.searchFilter = "Abaco Libros in Colombia"
            runWebSearch(root.searchFilter)
            answer([other])
            rebuildFilteredModel()
            compare(filteredStationsModel.count,0)
            compare(webResultsModel.count,1)
            compare(webResultsModel.get(0).rbUuid,"co")
        } finally {
            root.searchFilter = previous
            stationsModel.clear()
            _webHeld = []
            webScopeCc = ""
        }
    }
    function test_shared_stream_keeps_distinct_stations_but_skips_mirror_entries() {
        const url = "https://example.org/shared"
        const a = {name:"First Radio",url:url,stationuuid:"a"}
        const b = {name:"Second Radio",url:url,stationuuid:"b"}
        const twin = {name:"First Radio",url:"http://example.org/shared/",stationuuid:"other"}
        runWebSearch("radio")
        answer([a,b,twin])
        compare(webResultsModel.count,2)
        compare(webResultsModel.get(1).rbUuid,"b")
        _webAppendResults({status:200,responseText:JSON.stringify([a,b,twin])})
        compare(webResultsModel.count,2)
    }
    function test_a_country_suffix_is_not_part_of_the_saved_codec_name() {
        const previous = root.searchFilter
        try {
            stationsModel.append({name:"MP3 Hits",hostname:"https://example.org/hits",country:"FI",codec:"AAC"})
            stationsModel.append({name:"MP3 Hits UK",hostname:"https://example.org/uk",country:"GB",codec:"AAC"})
            root.searchFilter = "MP3 Hits in Finland"
            rebuildFilteredModel()
            compare(filteredStationsModel.count,1)
            runWebSearch(root.searchFilter)
            rebuildFilteredModel()
            compare(filteredStationsModel.count,1)
            compare(filteredStationsModel.get(0).name,"MP3 Hits")
        } finally {
            root.searchFilter = previous
            stationsModel.clear()
            webScopeCc = ""
        }
    }
    function test_directory_scroll_after_saved_rows_appear_and_clear_before_layout() {
        stationsModel.append(row("Temporary","MP3",128))
        runWebSearch("6000+ kb/s")
        answer([])
        stationsModel.clear()
        stationView.forceLayout()
        waitForRendering(stationView)
        runWebSearch("6000+ kb/s")
        answer(Array.from({length:14}, (_, i) => row("High"+i,"FLAC",6500)))
        waitForRendering(stationView)
        verify(stationView.footerItem.implicitHeight > stationView.height)
        compare(stationView.bottomMargin,stationView.footerItem.implicitHeight)
    }
    function test_open_song_search_with_the_station_query_without_sending_it() {
        const previous = root.searchFilter
        try {
            root.searchFilter = "  Modern Talking  "
            songSearchAvailable = true
            findChild(fullRepresentation, "liveSongSearchButton").clicked()
            tryCompare(songSearch, "opened", true)
            compare(findChild(songSearch.contentItem, "liveSongQuery").text, "Modern Talking")
            verify(!songSearch.busy)
        } finally {
            songSearchAvailable = false
            root.searchFilter = previous
            tryCompare(songSearch, "visible", false)
        }
    }
    function test_a_song_found_on_a_delayed_preview_goes_live() {
        const match = {name:"Disco",url:"https://example.org/disco",stationuuid:"disco-id"}
        try {
            songSearchAvailable = true
            root._previewUrl = match.url
            root._lastAudition = {name:match.name,url:match.url,uuid:match.stationuuid}
            root.bigFace = "pause"
            root.tsShifted = true
            songSearch.listen(match,"Modern Talking","Brother Louie")
            compare(root.livePresses, 1)
            songSearch.listen(match,"Modern Talking","Brother Louie")
            compare(root.livePresses, 1)
        } finally {
            root._previewUrl = ""
            root._lastAudition = null
            root.bigFace = Qt.binding(() => root._casting ? "stop" : "play")
            root.tsShifted = false
            songSearchAvailable = false
        }
    }
    function test_directory_controls_follow_the_appearance_preference() {
        const selector = findChild(fullRepresentation,"stationDirectoryButton")
        const shortcut = findChild(fullRepresentation,"extraDirectoryShortcut")
        const songs = findChild(fullRepresentation,"liveSongSearchButton")
        try {
            directoryCalls = []
            verify(selector.visible && shortcut.visible)
            shortcut.clicked()
            verify(extraDirectories)
            compare(directoryCalls.length,1)
            directoriesAvailable = false
            verify(!selector.visible && !shortcut.visible && !extraDirectories)
            verify(!songs.visible && !songSearch.visible)
            songSearchAvailable = true
            verify(songs.visible && !selector.visible && !songSearch.visible)
            songs.clicked()
            tryCompare(songSearch, "opened", true)
            verify(songSearch.width > 0 && songSearch.height > 0, "Song search opened at " + songSearch.width + "x" + songSearch.height)
            const match = {name:"Kadi",url:"https://example.org/playlist",url_resolved:"https://example.org/live",
                           stationuuid:"radio-browser-id",codec:"AAC",bitrate:128,countrycode:"EE"}
            songSearch.listen(match,"Artist","Song")
            compare(root.preview,["Kadi","https://example.org/live","","radio-browser-id","https://example.org/playlist","AAC",128,"EE"])
            root.preview = []
            root._previewUrl = match.url_resolved
            root._casting = true
            songSearch.listen(match,"Artist","Song")
            compare(root.preview.length,0,"Listen must keep an already playing preview")
            root._previewUrl = ""
            root._casting = false
            songSearchAvailable = false
            tryCompare(songSearch, "visible", false)
            songSearch.listen(match,"Artist","Song")
            compare(root.preview.length,0,"Disabling the option must ignore late confirmations")
            verify(requestPath.includes("bitrateMin=6000"),"Turning off the choice must re-run the typed search")
            const native = reply
            directoryCalls[0].receive({rows:[row("Late","FLAC",6550)],more:false,error:false,partial:false})
            compare(webResultsModel.count,0)
            native({status:200,responseText:"[]"})
            useDirectory(true)
            compare(directoryCalls.length,1)
            directoriesAvailable = true
            verify(selector.visible && shortcut.visible && !extraDirectories)
            compare(directoryCalls.length,1,"Showing the choice must not download its index")
        } finally {
            directoriesAvailable = true
            directoryCalls = []
        }
    }
    function test_more_directories_pages_and_replaced_query() {
        extraDirectories = true
        try {
            runWebSearch("Soome 128 kb/s")
            compare(directoryCalls.length,1,"The chosen station directory must receive the query")
            const first = directoryCalls[0]
            compare(first.spec.country,"FI")
            compare(first.spec.query,"")
            compare(first.spec.audio.max,128)
            compare(first.offset,0)
            first.receive({rows:[row("Extra", "MP3", 128)], more:true, error:false, partial:true})
            compare(webResultsModel.count,1)
            compare(webResultsModel.get(0).rbUuid,"")
            verify(directoryPartial)
            loadMoreWeb()
            compare(directoryCalls.length,2)
            compare(directoryCalls[1].offset,1)
            verify(!directoryCalls[1].retry)
            directoryCalls[1].receive({rows:[], more:false, error:true, partial:false})
            verify(webSearchFailed)
            verify(_webPage.more)
            const again = findChild(stationView.footerItem, "moreWebResults")
            compare(again.text, "Try again")
            again.clicked()
            compare(directoryCalls[2].offset,1)
            verify(directoryCalls[2].retry)
            runWebSearch("Other")
            directoryCalls[2].receive({rows:[row("Stale","MP3",128)], more:false, error:false, partial:false})
            compare(webResultsModel.count,0)
            verify(webSearching)
            directoryCalls[3].receive({rows:[row("Other","MP3",128)], more:false, error:false, partial:false})
            compare(webResultsModel.get(0).name,"Other")
            verify(!_webPage.more && !directoryPartial)
        } finally {
            extraDirectories = false
        }
    }
    function test_supplemental_pages_check_shown_streams_and_omit_missing_mounts() {
        directoryCalls = []
        knocks = []
        extraDirectories = true
        const dead = row("Offline","MP3",128), first = row("First","MP3",128), next = row("Next","AAC",192)
        const privateRow = {name:"Local", url:"http://127.0.0.1/live"}
        _probeVerdicts = {}
        _probeVerdicts[dead.url] = {v:0,t:Date.now()}
        try {
            runWebSearch("first")
            compare(knocks.length,0)
            directoryCalls[0].receive({rows:[dead,first,privateRow],more:true,error:false,partial:false})
            compare(knocks,[first.url],"The public stream must be checked when its page is shown")
            compare(webResultsModel.count,2,"A confirmed missing mount must leave the search results")
            loadMoreWeb()
            const second = directoryCalls[1]
            second.receive({rows:[next],more:true,error:false,partial:false})
            compare(knocks,[first.url,next.url])
            compare(webResultsModel.count,3,"Paging must keep a missing mount out")
            compare(webResultsModel.get(2).name,next.name)
            loadMoreWeb()
            directoryCalls[2].receive({rows:[row("Error","MP3",128)],more:false,error:true,partial:false})
            runWebSearch("third")
            second.receive({rows:[row("Stale","MP3",128)],more:false,error:false,partial:false})
            compare(knocks,[first.url,next.url],"Error pages and superseded answers must not contact stations")
            _directoryVisible = false
            directoryCalls[3].receive({rows:[row("Hidden","AAC",128)],more:false,error:false,partial:false})
            compare(knocks,[first.url,next.url],"A hidden Stations page must not start probes")
            _directoryVisible = true
            tryVerify(() => knocks[2] === "https://example.org/Hidden")
        } finally {
            extraDirectories = false
            _probeVerdicts = {}
        }
    }
    function test_reopening_checks_only_expired_positive_rows() {
        const old = "https://example.org/old", fresh = "https://example.org/fresh"
        const offscreen = "https://example.org/offscreen"
        _directoryVisible = true
        webResultsModel.clear()
        knocks = []
        _probeVerdicts = {}
        try {
            for (const url of [old, fresh, offscreen]) {
                _probeVerdicts[url] = {v:1,t:Date.now()}
                webResultsModel.append({url:url,alive:-1})
            }
            stationChecks.check()
            compare(webResultsModel.get(0).alive,1)
            compare(webResultsModel.get(1).alive,1)
            compare(webResultsModel.get(2).alive,1)
            stationChecks.limit = 2
            // A page left open does not start polling as its cached answers age.
            _probeVerdicts[old].t -= stationChecks.ttl + 1
            delete _probeVerdicts[offscreen]
            for (let i = 0; i < 4; ++i) stationChecks.check()
            compare(knocks,[])
            _directoryVisible = false
            stationChecks.check()
            compare(knocks,[])
            _directoryVisible = true
            tryVerify(() => knocks.length > 0)
            compare(knocks,[old])
            compare(webResultsModel.get(0).alive,-1,"timeout must retire the stale positive")
            compare(webResultsModel.get(1).alive,1)
            for (let j = 0; j < 4; ++j) stationChecks.check()
            compare(knocks,[old])
            stationChecks.first = 2
            stationChecks.check()
            compare(knocks,[old,offscreen],"the evicted verdict waits until that row comes into view")
        } finally {
            webResultsModel.clear()
            stationChecks.first = 0
            stationChecks.limit = 300
            _probeVerdicts = {}
            _directoryVisible = true
        }
    }
    function test_a_station_the_preview_gave_up_on_keeps_its_mark() {
        const quiet = "https://example.org/quiet", plays = "https://example.org/plays"
        function mark(url) {
            for (let i = 0; i < webResultsModel.count; ++i)
                if (webResultsModel.get(i).url === url) return webResultsModel.get(i).alive
            return "gone"
        }
        _directoryVisible = true
        webResultsModel.clear()
        knocks = []
        _probeVerdicts = {}
        try {
            // Both addresses answered the header check a moment ago.
            for (const url of [quiet, plays]) {
                _probeVerdicts[url] = {v:1,t:Date.now()}
                webResultsModel.append({url:url,alive:-1})
            }
            stationChecks.check()
            compare(mark(quiet),1)
            // The listener tried one and the preview gave up on it.
            SearchLogic.markAlive(webResultsModel,[{url:quiet,v:0}])
            for (let i = 0; i < 3; ++i) stationChecks.check()
            compare(mark(quiet),0,"the next check called a station that would not play alive again")
            _directoryVisible = false
            _directoryVisible = true
            wait(50)
            compare(mark(quiet),0,"coming back to the page lifted the mark")
            compare(mark(plays),1)
            compare(knocks,[])
        } finally {
            webResultsModel.clear()
            _probeVerdicts = {}
            _directoryVisible = true
        }
    }
    function test_reopening_uses_a_newer_verdict_for_an_earlier_row() {
        _directoryVisible = false
        webResultsModel.clear()
        _probeVerdicts = {}
        knocks = []
        try {
            for (const verdict of [0,-1]) {
                const url = "https://example.org/duplicate-" + verdict
                webResultsModel.append({url:url, alive:1})
                // Another directory row for this address was checked more recently.
                _probeVerdicts[url] = {v:verdict,t:Date.now()}
            }
            _directoryVisible = true
            tryCompare(webResultsModel,"count",1)
            compare(webResultsModel.get(0).alive,-1)
            compare(knocks,[])
        } finally {
            webResultsModel.clear()
            _probeVerdicts = {}
            _directoryVisible = true
        }
    }
    function test_reading_position_survives_more_results_data() {
        return [{tag:"directory only", saved:0}, {tag:"one saved", saved:1}, {tag:"three saved", saved:3}]
    }
    function test_reading_position_survives_more_results(data) {
        stationsModel.clear()
        for (let i=0; i<data.saved; ++i) stationsModel.append(row("Saved"+i, "MP3", 128))
        runWebSearch("Soome 128 kb/s")
        const first = []
        for (let i=0; i<50; ++i) first.push(row("Station"+i, "MP3", i<14 ? 128 : 320))
        answer(first)
        compare(webResultsModel.count,14)
        waitForRendering(stationView)
        stationView.contentY = stationView.contentHeight + stationView.bottomMargin - stationView.height
        const atButton = stationView.contentY
        verify(atButton > 240, "The list must start scrolled down")
        loadMoreWeb()
        waitForRendering(stationView)
        fuzzyCompare(stationView.contentY, atButton, 1, "Waiting for the directory moved the list")
        reply(null)
        waitForRendering(stationView)
        verify(webSearchFailed)
        fuzzyCompare(stationView.contentY, atButton, 1, "The failed request moved the list")
        loadMoreWeb()
        waitForRendering(stationView)
        stationView.contentY = atButton - 80
        const whileWaiting = stationView.contentY
        answer([row("Final", "MP3", 128)])
        waitForRendering(stationView)
        compare(webResultsModel.count,15)
        verify(!_webPage.more)
        fuzzyCompare(stationView.contentY, whileWaiting, 1, "Appending the last page moved the list")
        const rowsHeight = (data.saved + 15) * 40
        fuzzyCompare(stationView.contentHeight + stationView.bottomMargin, rowsHeight, 1, "Blank space below the last station")
        ViewLogic.revealFooter(stationView)
        fuzzyCompare(stationView.contentY, stationView.footerItem.y, 1, "Discovery must show the heading")
        runWebSearch("no match")
        answer([])
        waitForRendering(stationView)
        fuzzyCompare(stationView.contentHeight + stationView.bottomMargin, data.saved * 40, 1, "A new search kept the old rows' height")
        fuzzyCompare(stationView.contentY, stationView.originY, 1, "The new short list did not return to the start")
        stationsModel.clear()
    }
    function test_a_named_finnish_station_is_found_at_its_encoder_rate() {
        runWebSearch("HitMix Suomi AAC 256 kb/s")
        verify(requestPath.includes("name=HitMix") && requestPath.includes("countrycode=FI"), requestPath)
        verify(!requestPath.includes("bitrateMin=") && !requestPath.includes("codec="),
               "The directory has neither a rate nor a codec for this rendition: " + requestPath)
        const high = row("HitMix", "UNKNOWN", 0)
        high.url = "https://aud-stream-hitmix.nm-elemental.nelonenmedia.fi/playlist-256000.m3u8"
        const low = Object.assign({}, high, {url:high.url.replace("256000", "128000")})
        answer([low, row("Another station", "UNKNOWN", 0), high])
        compare(webResultsModel.count,1)
        compare(webResultsModel.get(0).url,high.url)
        compare(webResultsModel.get(0).bitrate,256)
        compare(webResultsModel.get(0).codec,"AAC")
    }
    function test_a_station_name_without_a_country_keeps_its_verified_encoder() {
        webScopeCc = ""
        webScopeName = ""
        runWebSearch("HitMix 256 kb/s")
        verify(requestPath.includes("name=HitMix") && !requestPath.includes("countrycode="), requestPath)
        verify(!requestPath.includes("bitrateMin="), requestPath)
        const fi = row("HitMix","UNKNOWN",0)
        fi.url = "https://aud-stream-hitmix.nm-elemental.nelonenmedia.fi/playlist-256000.m3u8"
        answer([row("Hitmix Estonia","MP3",320),row("HitMix","UNKNOWN",0),fi])
        compare(webResultsModel.count,1)
        compare(webResultsModel.get(0).url,fi.url)
    }
    function test_country_and_rate_survive_every_page() {
        runWebSearch("320 KBPS in Soome")
        verify(requestPath.includes("countrycode=FI"), "Country was sent as a station name: " + requestPath)
        verify(requestPath.includes("bitrateMin=320"), requestPath)
        const first = []
        for (let i=0; i<50; ++i) first.push(row("r"+i, "MP3", i%2 ? 320000 : 128))
        answer(first)
        compare(webResultsModel.count,25)
        compare(webResultsModel.get(0).bitrate,320)
        compare(history,"320 KBPS in Soome")
        verify(_webPage.more)
        loadMoreWeb()
        verify(requestPath.includes("countrycode=FI") && requestPath.includes("&offset=50"),requestPath)
        answer([row("unknown","MP3",0),row("next","MP3",320)])
        compare(webResultsModel.count,26)
        verify(!_webPage.more)
    }
    function test_similar_results_leave_out_the_failed_stream() {
        const before = root.searchFilter
        try {
            stationsModel.clear()
            stationsModel.append({name:"Deep House Lounge",hostname:"https://radio.example/gone"})
            stationsModel.append({name:"Deep House Radio",hostname:"https://radio.example/heard"})
            root.searchFilter = "deep house"
            listPage.unavailableUrl = "https://radio.example/gone"
            rebuildFilteredModel()
            compare(filteredStationsModel.count, 1)
            compare(filteredStationsModel.get(0).originalIndex, 1)
            listPage.unavailableUrl = ""
            rebuildFilteredModel()
            compare(filteredStationsModel.count, 2)
        } finally {
            listPage.unavailableUrl = ""
            stationsModel.clear()
            root.searchFilter = before
        }
    }

    function test_saved_stations_use_the_country_and_remaining_words_data() {
        return [
            {tag:"country", query:"Finland", names:["Helsinki Jazz","Turku Talk"], legacy:true},
            {tag:"name and country", query:"Jazz in Finland", names:["Helsinki Jazz"]},
            {tag:"rate and country", query:"320 kb/s in Finland", names:["Helsinki Jazz"]},
            {tag:"name, rate and country", query:"Jazz 320 kb/s in Finland", names:["Helsinki Jazz"]}
        ]
    }
    function test_saved_stations_use_the_country_and_remaining_words(data) {
        const previous = root.searchFilter
        try {
            _webHeld = []
            for (const [name, country, rate] of [["Finland Music","DE",320], ["Helsinki Jazz","Finland",320],
                                                 ["Turku Talk","fi",128], ["Berlin Jazz","DE",320], ["Legacy","",0]])
                stationsModel.append({name:name, hostname:"https://example.org/"+name, country:country, bitrate:rate})
            root.searchFilter = data.query
            const names = () => Array.from({length:filteredStationsModel.count}, (_, i) => filteredStationsModel.get(i).name)
            rebuildFilteredModel()
            compare(names(),data.names,"During the typing delay")
            runWebSearch(data.query)
            verify(requestPath.includes("countrycode=FI"), requestPath)
            rebuildFilteredModel()
            compare(names(),data.names)
            if (data.legacy) {
                answer([row("Legacy","MP3",320)])
                rebuildFilteredModel()
                compare(names(),data.names.concat(["Legacy"]))
            }
            if (data.query === "Jazz in Finland") {
                webScopeCc = ""
                runWebSearch(data.query,true)
                verify(!requestPath.includes("countrycode="), requestPath)
                rebuildFilteredModel()
                compare(names(),["Helsinki Jazz","Berlin Jazz"])
                root.searchFilter = "Turku"
                rebuildFilteredModel()
                compare(names(),["Turku Talk"])
            }
        } finally {
            stationsModel.clear()
            root.searchFilter = previous
            webScopeCc = ""
            _webHeld = []
            _webScopeReleasedFor = ""
        }
    }
    function test_pinned_country_applies_to_saved_bitrate_results() {
        const previous = root.searchFilter
        try {
            for (const [name, country, rate] of [["Helsinki", "Finland", 320], ["Turku", "fi", 320],
                                                  ["Berlin", "Germany", 320], ["Legacy", "", 0], ["Talk", "FI", 96]])
                stationsModel.append({name:name, hostname:"https://example.org/"+name, country:country, bitrate:rate})
            root.searchFilter = "320 kb/s"
            webScopeCc = "FI"
            runWebSearch(root.searchFilter)
            verify(requestPath.includes("countrycode=FI"))
            rebuildFilteredModel()
            compare(filteredStationsModel.count,2)
            compare(filteredStationsModel.get(0).name,"Helsinki")
            compare(filteredStationsModel.get(1).originalIndex,1)
            answer([])
            compare(webScopeCc, "FI", "Saved Finnish stations already match the pinned search")
            runWebSearch(root.searchFilter)
            answer([row("Legacy","MP3",320)])
            rebuildFilteredModel()
            compare(filteredStationsModel.count,3)
            compare(filteredStationsModel.get(2).name,"Legacy")
            root.favoriteNames = ["Berlin", "Turku"]
            root.favoritesOnly = true
            rebuildFilteredModel()
            compare(filteredStationsModel.count,1)
            compare(filteredStationsModel.get(0).name,"Turku")
            root.favoritesOnly = false
            options = {showDiscoveryRow:false}
            runWebSearch(root.searchFilter)
            verify(!requestPath.includes("countrycode="))
            rebuildFilteredModel()
            compare(filteredStationsModel.get(2).name,"Berlin")
            options = {showDiscoveryRow:true}
            webScopeCc = ""
            runWebSearch(root.searchFilter, true)
            verify(!requestPath.includes("countrycode="))
            rebuildFilteredModel()
            compare(filteredStationsModel.count,3)
            compare(filteredStationsModel.get(2).name,"Berlin")
            root.searchFilter = "640 kb/s"
            webScopeCc = "FI"
            runWebSearch(root.searchFilter)
            rebuildFilteredModel()
            compare(filteredStationsModel.count,0)
            answer([])
            compare(webScopeCc,"")
            verify(!requestPath.includes("countrycode="), requestPath)
        } finally {
            stationsModel.clear()
            root.searchFilter = previous
            root.favoriteNames = []
            root.favoritesOnly = false
            options = {showDiscoveryRow:true}
            webScopeCc = ""
        }
    }
    function test_high_rate_and_switch_back_to_a_name() {
        runWebSearch("6000+ kb/s")
        verify(requestPath.includes("bitrateMin=6000"), requestPath)
        answer([row("TV","AAC",6324),row("Soma","AAC",320000),row("Trance","OGG",6144)])
        compare(webResultsModel.count,1)
        compare(webResultsModel.get(0).name,"Trance")
        runWebSearch("HitMix")
        verify(!requestPath.includes("bitrateMin"), requestPath)
        answer([row("HitMix","UNKNOWN",0)])
        compare(webResultsModel.count,1)
    }
    function test_flac_codec_and_ogg_names_have_separate_pages() {
        runWebSearch("FLAC")
        verify(requestPath.includes("codec=FLAC"),requestPath)
        answer([row("Studio","FLAC",0)])
        compare(webResultsModel.count,1)
        verify(_webPage.more)
        loadMoreWeb()
        verify(requestPath.includes("name=FLAC") && requestPath.includes("codec=OGG")
               && requestPath.includes("offset=0"), requestPath)
        answer([row("Club 80 FLAC","OGG",6144),row("Vorbis","OGG",256)])
        compare(webResultsModel.count,2)
        verify(!_webPage.more)
    }
    function test_search_continues_past_a_page_of_video_bitrates() {
        runWebSearch("6000+ kb/s")
        const television = []
        for (let i=0; i<50; ++i) television.push(row("TV"+i, "AAC", 6400))
        answer(television)
        tryVerify(() => requestPath.includes("offset=50"))
        history = ""
        answer(television)
        verify(!emptyMessage,"A page is still available")
        loadMoreWeb()
        verify(requestPath.includes("offset=100"))
        const oldReply = reply
        answer([row("Trance","OGG",6144)])
        compare(webResultsModel.count,1)
        compare(history,"6000+ kb/s")
        runWebSearch("HitMix")
        oldReply({status:200,responseText:JSON.stringify([row("Trance","OGG",6144)])})
        compare(webResultsModel.count,0)
    }
}
"""
    qml = qml.replace("EMPTY_BINDING", empty).replace("MORE_BUTTON", more_button)
    qml = qml.replace("DIRECTORY_BUTTON", directory_button).replace("DIRECTORY_SHORTCUT", shortcut)
    qml = qml.replace("SONG_DIALOG", song_dialog).replace("SONG_CLOSED", closed)
    qml = qml.replace("AUDITION_MATCH", audition[0])
    qml = qml.replace("PREVIEW_MARK", preview_mark).replace("PREVIEW_PRESS", preview_press)
    qml = qml.replace("PREVIEW_TOGGLE", toggle[0])
    qml = qml.replace("LIST_MARGINS", margins).replace("FOOTER_SIZE", footer_size)
    (tmp_path / "tst_directory.qml").write_text(qml.rstrip()[:-1]
                                               + "\n".join(methods) + "\n}\n")
    result = subprocess.run([runner, "-input", str(tmp_path)], capture_output=True, text=True,
                            env={**os.environ, "QT_QPA_PLATFORM": "offscreen"}, check=False)
    assert result.returncode == 0, result.stdout + result.stderr
