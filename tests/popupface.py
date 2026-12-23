# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""The popup's real face in a test window, with a stand-in shell around it.

PlayerWindow builds the face and PopupFace seats it, as main.qml does. The
shell answers what the face reads from main.qml; a test sets a property and
the face follows. Plasmoid itself is a stand-in too, so a test can set the
listener's settings.
"""

from pathlib import Path

from qmlblocks import run_qml

PLASMOID = """
pragma Singleton
import QtQuick

QtObject {
    property string title: "On Air"
    property int formFactor: 0
    property int userBackgroundHints: 0
    property QtObject configuration: QtObject {
        property bool pin: false
        property bool simpleView: false
        property bool showSearchRow: true
        property bool showDiscoveryRow: true
        property bool showReorderHandles: true
        property bool showLiveSongSearch: false
        property bool showExtraDirectories: false
        property bool showCoverArt: true
        property bool showBitrateBadge: true
        property bool blurBackdrop: false
        property bool compactRows: false
        property bool combineWanted: false
        property bool syncAutoCare: false
        property bool syncManualOnly: false
        property bool syncUltrasonic: true
        property bool podcastSkipSilence: false
        property int historyPanelHeight: 0
        property int castMenuHeight: 0
        property int syncOffsetMs: 0
        property string syncOffsetMap: "{}"
        property real speedfactor: 1.0
        property string audioOutputDevice: ""
        property string searchHistory: "[]"
        property string searchGenres: "[]"
    }
}
"""

SHELL = """
import QtQuick
import QtQuick.Layouts
import QtTest
import org.kde.kirigami as Kirigami
import org.kde.plasma.plasmoid
import "ui"

TestCase {
    id: tc
    name: "Popup"
    width: 900; height: 900
    visible: true
    when: windowShown

    // What the face takes from the shell it is built in, main.qml.
    property bool isError: false
    property bool isConnected: true
    property int lastPlay: -1
    property bool playing: false
    property string queuedKey: ""
    property var asked: []
    function note(what) { asked = asked.concat([what]) }
    function i18n(s) {
        var args = arguments
        return String(s).replace(/%([0-9])/g, (all, n) => args[n] === undefined ? all : args[n])
    }
    function i18nc(c, s) { return i18n.apply(this, Array.prototype.slice.call(arguments, 1)) }
    function i18np(s, p, n) { return String(n === 1 ? s : p).replace("%1", n) }
    function i18ncp(c, s, p, n) { return i18np(s, p, n) }
    function isPlaying() { return playing }
    function refreshServer(i) { note("station:" + i); lastPlay = i; playing = true }

    Item {
        id: root
        property bool faceShown: true
        property bool faceHovered: false
        property int view: 0
        property var views: [true, true, true, true, true]
        function viewVisible(i) { return views[i] === true }
        function shownViews() { return views.slice() }
        property string searchFilter: ""
        property bool favoritesOnly: false
        property var favoriteNames: []
        property bool planar: false
        property bool thrifty: false
        property int _accentMode: 0
        property color accent: "#1D9A6C"
        property color accentTeal: "#1BA39C"
        property color accentBright: "#3FBF8F"
        property color accentText: "#0E7A55"
        property color accentTextOn: "#FFFFFF"
        property color accentBrightText: "#04140B"
        property color recordRedText: "#C0392B"

        property string title: Plasmoid.title
        property string currentStation: ""
        property string currentStationFavicon: ""
        property string trackTitle: ""
        property string trackArtist: ""
        property string trackArtUrl: ""
        property string albumArtUrl: ""
        property string albumArtKind: ""
        property string imageurl: ""
        property int _playingStationBitrate: 0
        property string _currentOrigUrl: ""
        property var _lastAudition: null
        property string bigFace: "play"
        property var _pausedFile: null
        property bool _wantsPlaying: false
        property bool isError: tc.isError
        property string _friendlyError: ""
        property var headerRequest: null
        property bool checkingDirectory: false
        property real targetVolumeValue: 0.75
        function targetVolume() { return targetVolumeValue }
        function setUserVolume(v) { targetVolumeValue = v }
        property bool _ownMuted: false
        property bool fadeStopInProgress: false
        property int sleepRemainingSec: 0
        property int _healRetryAttempts: 0

        property bool _casting: false
        property string _castName: ""
        property string _castFailedName: ""
        property bool _castFailedRefused: false
        property bool _castAvailable: false
        property var _castTargets: []
        property bool _castDiscovering: false
        property bool _castLocalPlay: false
        property bool _btAvailable: false
        property bool _btControllerUp: false
        property bool _btScanning: false
        property string _btPairingMac: ""
        property string _btConnectingMac: ""
        property bool _sinkMasterMuted: false
        function btList() { return [] }
        function _btListing() {}
        function _sinkMasterPct() { return 100 }
        function castTargetIndex() { return -1 }

        property bool tsShifted: false
        property bool _tsPaused: false
        property bool tsStepReady: false
        property bool tsBuffering: false
        property bool tsListHasAudioAhead: false
        property bool tsPauseAvailable: false
        function tsBehindText() { return "" }

        property bool recording: false
        property bool _recScheduled: false
        property string _recStationName: ""
        property var recOnDisk: ({})
        property var recSchedules: []
        function recCounterText() { return "" }
        function canRecordUrl() { return true }
        property bool downloading: false
        property string _dlCurrentQuery: ""
        property string _voteStatus: ""
        property var alarms: []
        property bool _alarmStandingOrder: false
        property url _alarmToneUrl: Qt.resolvedUrl("ui/../sounds/alarm-fallback.ogg")

        property var bufferRate: ({ "path": "", "kbps": 0, "refreshIfDue": function() {} })
        property var care: ({ "index": -1, "problem": null, "recurring": function() { return false } })
        property var sync: ({
            "calibPhase": "", "calibPairReady": function() { return false }, "driftLastText": "",
            "_combineWantActive": false, "_combineAvailable": false, "_combineIdleParked": false,
            "_combineAllSinks": function() { return [] }, "_chanRev": 0, "_exclRev": 0, "_trimRev": 0,
            "autoTunedSummary": function() { return "" }, "channelOf": function() { return "" },
            "trimOf": function() { return 1 }, "outputDescription": function() { return "" },
            "portUnplugged": function() { return false }, "syncDeviceIncluded": function() { return true },
            "_trimKeyForSink": function() { return "" }, "noteAutoCareEnabled": function() {},
        })

        property string downloadDirPath: MUSIC_DIR
        property bool _musicDirEnsured: true
        signal musicDirReady()
        property bool _previewComing: false
        property string _previewUrl: ""
        property string _previewUuid: ""
        property string _previewSaveUrl: ""

        property string podcastEpisodesFor: ""
        property string podcastEpisodesTitle: ""
        property string podcastEpisodesArt: ""
        property string podcastFeedError: ""
        property bool podcastFeedLoading: false
        property bool podcastSearchBusy: false
        property bool podcastSearchUnreached: false
        property bool podcastTrendingBusy: false
        property bool podcastEpSearchUnreached: false
        property string _currentEpisodeFeed: ""
        property string _podPlayingKey: ""
        property string _podPlayingArt: ""
        property string _podPlayingUrl: ""
        property string _podPlayingRawUrl: ""
        property string _podPlayingShow: ""
        property var _podChaptersCur: []
        property var _podSilCur: []
        property var _podUpNext: []
        property var _podPositions: ({})
        property int _podPosRev: 0
        property int _podPlayedRev: 0
        property int _podDlRev: 0
        property int _podUpNextRev: 0
        property real podcastRate: 1
        function podcastSkip(seconds) { tc.note("skip:" + seconds) }
        function cyclePodcastRate() { tc.note("rate") }
        function episodeState() { return "" }
        function isEpisodePlayed() { return false }
        function isPodcastSubscribed() { return false }
        function podcastQueueHas(key) { return key === tc.queuedKey }
        function podcastIsDownloading() { return false }
        function podcastPositionSec() { return 0 }
        function podcastFileForKey() { return "" }
        function podcastFileName() { return "" }
        function podcastFileNameLegacy() { return "" }
        function podcastLegacyIsOurs() { return false }
        function podcastDownloadMeta() { return null }
        function podcastLoadTrending() {}

        property var rbRequests: []
        function _rbFetch(path, ms, done) { rbRequests = rbRequests.concat([{ "path": path, "done": done }]) }
        function _pad2(n) { return (n < 10 ? "0" : "") + n }
        function monogramText(name) { return String(name || "?").slice(0, 1) }
        function monogramHue() { return 0.4 }
        function isFavorite(name) { return favoriteNames.indexOf(name) >= 0 }
        function faviconSrc(url) { return url || "" }
        function faviconCacheBroken() { return false }
        function faviconSelfHeal() {}
        property string homeCountryCode: ""
        function failureText() { return "" }
        function isCurrentTrackLiked() { return false }
        function _isAuditionedStation() { return false }
        function _syncTrimTextFor() { return "" }
        function _syncRemembersMac() { return false }
        function masterRoadOf() { return "" }
        function canPlay() { return true }
        function castRefused() { return false }
        function upstreamSourceString() { return "" }
        function onOrKept() { return false }
        function transport(verb) { tc.note("transport:" + verb) }
        // Adding and removing write the saved list, and the shell reloads it.
        function addStationToList(name, url) { tc.reload(tc.savedNames().concat([name])) }
        function removeStation(index, name) { tc.reload(tc.savedNames().filter(n => n !== name)) }
        // The drop, as main.qml takes it: the row goes in before `slot`.
        function moveStationTo(index, name, hostname, slot) {
            var rows = tc.savedRows()
            if (rows[index].name !== name) return false
            rows.splice(slot > index ? slot - 1 : slot, 0, rows.splice(index, 1)[0])
            tc.reloadRows(rows)
            return true
        }
        function moveFavoriteTo(name, slot) {
            var at = favoriteNames.indexOf(name), out = favoriteNames.slice()
            if (at < 0) return false
            out.splice(slot > at ? slot - 1 : slot, 0, out.splice(at, 1)[0])
            favoriteNames = out
            return true
        }
        function stopWithFade() { tc.note("stopWithFade"); tc.playing = false }
    }

    ListModel { id: stationsModel; dynamicRoles: true }
    ListModel { id: podcastEpisodesModel }
    ListModel { id: podcastSearchModel }
    ListModel { id: podcastTrendingModel }
    ListModel { id: podcastSubsModel }
    ListModel { id: podcastEpSearchModel }
    ListModel { id: historyModel }
    ListModel { id: likedModel }
    ListModel { id: btDevicesModel }
    ListModel { id: btFoundModel }
    ListModel { id: castDevicesModel }
    QtObject { id: playMusicOutput; property real volume: 0.75; property bool muted: false }
    QtObject { id: mediaDevices; property var audioOutputs: []; property var defaultAudioOutput: null }
    QtObject { id: errorTimer; function stop() {} }
    QtObject {
        id: playMusic
        property int mediaStatus: 0
        property int playbackState: 0
        property url source: ""
        property real position: 0
        property real duration: 0
        property var metaData: null
        property string errorString: ""
        property real playbackRate: 1
        property bool seekable: true
    }

    // The same pieces main.qml puts together.
    Component { id: faceComponent; FullRepresentation { anchors.fill: parent; focus: true } }
    Component { id: houseComponent; PlayerWindow { face: faceComponent } }
    Component { id: popupComponent; PopupFace {} }

    property var house: null
    property var popup: null
    property var face: null
    property var playerWindow: house ?? ({ "seat": "popup", "detached": false, "faceWatched": true })

    // A popup of this size, seated as main.qml seats it.
    function openPopup(w, h) {
        house = createTemporaryObject(houseComponent, tc)
        popup = createTemporaryObject(popupComponent, tc, { "house": house,
                                                            "width": w || 378, "height": h || 576 })
        face = house.faceItem
        verify(face !== null, "no face was built")
        waitForRendering(popup)
        return face
    }

    function station(name, extra) {
        var row = { "name": name, "hostname": "http://127.0.0.1/" + encodeURIComponent(name),
                    "favicon": "", "active": true, "codec": "", "bitrate": 0 }
        for (var k in (extra || {})) row[k] = extra[k]
        return row
    }
    function stations(n) {
        reload(Array.from({ "length": n }, (_, i) => "Station " + (10000 + i)))
    }
    // As main.qml reloads the saved list: emptied, then filled in one step.
    function reload(names, extra) { reloadRows(names.map(name => station(name, extra))) }
    function reloadRows(rows) {
        stationsModel.clear()
        if (rows.length) stationsModel.append(rows)
    }
    function savedRows() {
        var out = []
        for (var i = 0; i < stationsModel.count; i++) out.push(JSON.parse(JSON.stringify(stationsModel.get(i))))
        return out
    }
    function savedNames() {
        var out = []
        for (var i = 0; i < stationsModel.count; i++) out.push(stationsModel.get(i).name)
        return out
    }

    function find(item, wanted) {
        if (wanted(item)) return item
        var kids = item.children || []
        for (var i = 0; i < kids.length; i++) {
            var found = find(kids[i], wanted)
            if (found) return found
        }
        return null
    }
    function findAll(item, wanted, out) {
        out = out || []
        if (wanted(item)) out.push(item)
        var kids = item.children || []
        for (var i = 0; i < kids.length; i++) findAll(kids[i], wanted, out)
        return out
    }
    function need(item, wanted, what) {
        var found = find(item, wanted)
        verify(found !== null, "nothing like " + what + " on the face")
        return found
    }
    // The pieces the tests reach for.
    function swipe() {
        return need(face, v => v.orientation !== undefined && v.interactive !== undefined
                               && v.addItem !== undefined, "the pages")
    }
    function stationView() { return need(face, v => v.dragActive !== undefined, "the station list") }
    // Visible on screen, through every parent.
    function onScreen(item) {
        for (var at = item; at; at = at.parent)
            if (!at.visible || at.opacity === 0) return false
        return true
    }

    function init() {
        tc.playing = false
        tc.lastPlay = -1
        tc.asked = []
    }
    function cleanup() {
        // Rows still being built when their model is cleared crash the runner
        // inside KSvg (QObject::disconnect from QQmlIncubator::clear).
        wait(200)
        root.views = [true, true, true, true, true]
        root.view = 0
        root.searchFilter = ""
        root.favoritesOnly = false
        root.favoriteNames = []
        stationsModel.clear()
    }

//TESTS
}
"""


def run_face(tmp_path: Path, tests: str, **env: str) -> None:
    """Run test functions against the popup's face; `tests` is their QML."""
    plasmoid = tmp_path / "stand" / "org" / "kde" / "plasma" / "plasmoid"
    plasmoid.mkdir(parents=True, exist_ok=True)
    (plasmoid / "Plasmoid.qml").write_text(PLASMOID)
    (plasmoid / "qmldir").write_text(
        "module org.kde.plasma.plasmoid\nsingleton Plasmoid 1.0 Plasmoid.qml\n")
    music = tmp_path / "music"
    (music / "Podcasts").mkdir(parents=True, exist_ok=True)
    # The threaded render loop takes twice as long to lay a change out.
    run_qml(tmp_path, SHELL.replace("MUSIC_DIR", f'"{music}"').replace("//TESTS", tests),
            QML_IMPORT_PATH=str(tmp_path / "stand"), QSG_RENDER_LOOP="basic", **env)
