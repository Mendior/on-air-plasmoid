// SPDX-FileCopyrightText: 2026 Egon Greenberg
// SPDX-License-Identifier: LGPL-2.0-or-later
import QtQuick
import QtTest
import "../../package/contents/ui" as Ui
import "../../package/contents/ui/PodcastLogic.js" as PodcastLogic

TestCase {
    id: root
    name: "EpisodeBookmark"

    property var _podPositions: ({})
    property int _podPosRev: 0
    property int _podPlayedRev: 0
    property int _podUpNextRev: 0
    property string _podPlayingRawUrl: ""
    property string podcastEpisodesFor: ""
    property string podcastEpisodesTitle: "Show"
    property string podcastEpisodesArt: "https://shows.example/show.jpg"
    property var lastPlayed: []
    property bool faceShown: false
    property color accent: "green"
    property color accentText: "black"
    property color accentTextOn: "white"
    property color accentBright: "green"
    property color accentBrightText: "black"

    function i18n(message, arg) { return arg === undefined ? message : message.arg(arg) }
    function isEpisodePlayed(key) { return false }
    function podcastQueueHas(key) { return false }
    function podcastIsDownloading(key, feed) { return false }
    function playPodcastEpisode(url, title, key, show, art, feed) {
        lastPlayed = [url, title, key, show, art, feed]
    }

    Ui.EpisodeListItem {
        id: row
        index: 0
        guid: "first"
        title: "Episode"
        url: "https://show.example/first.mp3"
        pubMs: 0
        durationSec: -1
        sizeBytes: 0
        notes: ""
        image: ""
    }

    function setBookmark(sec, dur) {
        root._podPositions[PodcastLogic.historyKey(row.epKey, podcastEpisodesFor)] = { sec: sec, dur: dur }
        root._podPosRev++
    }

    function test_a_change_of_show_does_not_carry_over_the_resume_label() {
        podcastEpisodesFor = "https://a.example/f"
        setBookmark(41, 100)
        compare(row.resumeSec, 41)
        podcastEpisodesFor = "https://b.example/f"
        compare(row.resumeSec, 0)
        podcastEpisodesFor = ""
    }

    function test_episode_time_data() {
        return [
            { tag: "download longer than feed", feed: 1916, sec: 781, dur: 2035, label: "33:55 · 20:54 left" },
            { tag: "missing feed duration", feed: -1, sec: 45, dur: 120, label: "2:00 · 1:15 left" },
            { tag: "feed duration only", feed: 150, sec: 45, dur: 0, label: "2:30 · 1:45 left" },
            { tag: "duration unknown", feed: -1, sec: 45, dur: 0, label: "resume at 0:45" },
            { tag: "unplayed episode", feed: 120, sec: 0, dur: 0, label: "2:00" }
        ]
    }

    function test_episode_art_follows_the_episode_into_playback() {
        row.showArt = podcastEpisodesArt
        var episode = "https://shows.example/episode.jpg"
        for (var local of ["", "file:///Podcasts/Episode.mp3"]) {
            row.localUrl = local
            for (var art of [episode, ""]) {
                row.image = art
                row.primaryAction()
                compare(lastPlayed[0], local || row.url)
                compare(lastPlayed[4], art || podcastEpisodesArt)
            }
        }
        row.localUrl = ""
        row.image = ""
    }

    function test_episode_time(data) {
        row.durationSec = data.feed
        setBookmark(data.sec, data.dur)
        compare(row.metaLine, data.label)
    }
}
