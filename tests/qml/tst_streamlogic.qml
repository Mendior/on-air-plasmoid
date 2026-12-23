// SPDX-FileCopyrightText: 2026 Egon Greenberg
// SPDX-License-Identifier: LGPL-2.0-or-later
// The bitrate upgrade is a list of reasons NOT to switch, and every one of
// them was paid for: a false "upgrade" plays the wrong mount, a codec
// switch breaks the recorder, a playlist wrapper kills the ICY titles.
import QtQuick
import QtTest

import "../../package/contents/ui/StreamLogic.js" as StreamLogic

TestCase {
    name: "StreamLogic"

    // A radio-browser row, shaped like the directory actually answers.
    function row(name, url, bitrate) {
        return { name: name, url: url, url_resolved: "", bitrate: bitrate }
    }

    function test_the_players_spelling_of_a_saved_address_comes_back_as_saved() {
        var bbc = "http://x.example/pool/bbc_6music-audio%3d128000.norewind.m3u8"
        var spaced = "http://x.example/live/Radio%20Metal"
        for (const saved of [bbc, spaced]) {
            var played = String(Qt.resolvedUrl(saved))
            verify(played !== saved, "Qt kept " + saved)
            compare(StreamLogic.savedSpelling(played, saved), saved)
            compare(StreamLogic.savedSpelling(Qt.resolvedUrl(saved), saved), saved)
        }
    }

    function test_another_address_stays_as_the_player_has_it() {
        var saved = "http://x.example/live%20one"
        compare(StreamLogic.savedSpelling("http://x.example/other", saved), "http://x.example/other")
        compare(StreamLogic.savedSpelling(saved, saved), saved)
        compare(StreamLogic.savedSpelling("", saved), "")
        compare(StreamLogic.savedSpelling("http://x.example/other", ""), "http://x.example/other")
    }

    function test_the_host_comes_out_clean() {
        compare(StreamLogic.hostOf("https://radio.example.com:8000/live"), "radio.example.com")
        compare(StreamLogic.hostOf("http://user:pw@radio.example.com/live"), "radio.example.com")
        compare(StreamLogic.hostOf("https://[::1]:8000/live"), "[::1]")
        compare(StreamLogic.hostOf("https://RADIO.Example.COM/x"), "radio.example.com")
        compare(StreamLogic.hostOf("not a url"), "")
    }

    function test_the_base_domain_knows_its_exceptions() {
        compare(StreamLogic.baseDomain("s5.radio.co"), "radio.co")
        compare(StreamLogic.baseDomain("stream.bbc.co.uk"), "bbc.co.uk")
        compare(StreamLogic.baseDomain("example.com"), "example.com")
        compare(StreamLogic.baseDomain("192.168.1.5"), "192.168.1.5")
        compare(StreamLogic.baseDomain("[::1]"), "[::1]")
        compare(StreamLogic.baseDomain(""), "")
    }

    function test_the_format_verdict_by_extension_and_by_guess() {
        compare(StreamLogic.streamFormat("http://x/a.m3u8"), "hls")
        compare(StreamLogic.streamFormat("http://x/a.m3u8#live"), "hls")
        compare(StreamLogic.streamFormat("http://x/live#station.aac", true), "unknown")
        compare(StreamLogic.streamFormat("http://x/a.pls"), "playlist")
        compare(StreamLogic.streamFormat("http://x/a.mp3?token=1"), "mp3")
        compare(StreamLogic.streamFormat("http://x/aacp-stream"), "aac")
        compare(StreamLogic.streamFormat("http://x/mp3-96"), "mp3")
        // strict refuses the substring guess — the recorder depends on it.
        compare(StreamLogic.streamFormat("http://x/mp3-96", true), "unknown")
        compare(StreamLogic.streamFormat("http://x/live", true), "unknown")
    }

    function test_only_a_fixed_nelonen_rendition_supplies_its_rate() {
        var hitmix = "https://aud-stream-hitmix.nm-elemental.nelonenmedia.fi/"
        compare(StreamLogic.nelonenRenditionKbps(hitmix + "playlist-256000.m3u8"), 256)
        compare(StreamLogic.nelonenRenditionKbps(hitmix + "playlist-256000.m3u8?from=player"), 256)
        compare(StreamLogic.nelonenRenditionKbps("https://aud-stream-jouluradio01.nm-elemental.nelonenmedia.fi/master-128000.m3u8"), 128)
        for (var url of [hitmix + "playlist.m3u8", hitmix + "playlist.m3u8?next=playlist-256000.m3u8",
                         hitmix + "other-256000.m3u8", "https://other.example/playlist-256000.m3u8",
                         "https://aud-stream-hitmix.nm-elemental.nelonenmedia.fi.example/playlist-256000.m3u8"])
            compare(StreamLogic.nelonenRenditionKbps(url), 0)
    }

    function test_a_better_bitrate_cannot_change_the_radio_paradise_program() {
        const host = "https://stream.radioparadise.com/"
        const saved = row("Radio Paradise", host + "mellow-64", 64)
        const right = row("Radio Paradise", host + "mellow-128", 128)
        const wrong = row("Radio Paradise", host + "global-320", 320)
        compare(StreamLogic.pickBitrateUpgrade([saved, wrong, right], saved.name, saved.url), right.url)
        compare(StreamLogic.pickBitrateUpgrade([saved, wrong], saved.name, saved.url), saved.url)
    }

    function test_a_real_upgrade_is_taken() {
        var orig = "http://s1.radio.ee/live.mp3"
        var picked = StreamLogic.pickBitrateUpgrade([
            row("Jazz FM", orig, 128),
            row("Jazz FM", "http://s2.radio.ee/hi.mp3", 320)
        ], "Jazz FM", orig)
        compare(picked, "http://s2.radio.ee/hi.mp3")
    }

    function test_high_rate_flac_is_an_audio_upgrade() {
        var low = row("Jazz FM", "https://radio.example/low.flac", 900)
        var high = row("Jazz FM", "https://radio.example/high.flac", 6144)
        low.codec = "FLAC"
        high.codec = "FLAC"
        compare(StreamLogic.pickBitrateUpgrade([low, high], low.name, low.url), high.url)
        high.bitrate = 6144000
        compare(StreamLogic.pickBitrateUpgrade([low, high], low.name, low.url), high.url)
        compare(StreamLogic.pickBitrateUpgrade([low, high], high.name, high.url), high.url)
        high.codec = "AAC"
        compare(StreamLogic.pickBitrateUpgrade([low, high], low.name, low.url), low.url)
    }

    function test_a_station_saved_at_its_own_address_still_finds_its_floor() {
        // A heal saves the address the station handed the directory (url)
        // when it is a stream of the same family, while the directory's
        // checker ended up on an edge (url_resolved). Matched on the edge
        // alone, the saved row had no floor and never got its upgrade.
        var own = "https://router.radio.ee/tok/live.aac"
        var low = { name: "Jazz FM", url: own, url_resolved: "https://le06.radio.ee/h/live.aac", bitrate: 64 }
        var high = { name: "Jazz FM", url: "https://router.radio.ee/tok/hq.aac",
                     url_resolved: "https://le06.radio.ee/h/hq.aac", bitrate: 128 }
        compare(StreamLogic.pickBitrateUpgrade([low, high], "Jazz FM", own), "https://le06.radio.ee/h/hq.aac")
        // The edge itself still finds it, as before.
        compare(StreamLogic.pickBitrateUpgrade([low, high], "Jazz FM", low.url_resolved),
                "https://le06.radio.ee/h/hq.aac")
        // Nothing saved finds nothing, even among rows with an empty field.
        var bare = { name: "Jazz FM", url: "", url_resolved: "", bitrate: 64 }
        compare(StreamLogic.pickBitrateUpgrade([bare, high], "Jazz FM", ""), "")
    }

    function test_directory_codecs_on_mounts_with_no_extension_data() {
        return [
            {tag:"an MP3 stays MP3", original:"MP3", offered:"FLAC", rate:6144, upgrade:false},
            {tag:"FLAC in an Ogg stream", original:"FLAC", offered:"FLAC", rate:6144, upgrade:true},
            {tag:"an Ogg label may cover FLAC", original:"OGG", offered:"FLAC", rate:6144, upgrade:true},
            {tag:"MP3 is outside the Ogg family", original:"MP3", offered:"OGG", rate:6144, upgrade:false},
            {tag:"known Opus and Vorbis differ", original:"OPUS", offered:"Vorbis", rate:320, upgrade:false},
            {tag:"an AAC profile is still AAC", original:" AAC+ ", offered:"aac", rate:320, upgrade:true},
            {tag:"unreported original", original:"UNKNOWN", offered:"MP3", rate:320, upgrade:true},
            {tag:"unreported candidate", original:"MP3", offered:"", rate:320, upgrade:true}
        ]
    }

    function test_directory_codecs_on_mounts_with_no_extension(data) {
        var low = row("Jazz FM", "https://radio.example/live", 128)
        var high = row("Jazz FM", "https://radio.example/high", data.rate)
        low.codec = data.original
        high.codec = data.offered
        compare(StreamLogic.pickBitrateUpgrade([low, high], low.name, low.url),
                data.upgrade ? high.url : low.url)
    }

    function test_no_baseline_means_no_switch() {
        var orig = "http://s1.radio.ee/live.mp3"
        // The playing URL is not in the answer at all.
        compare(StreamLogic.pickBitrateUpgrade([
            row("Jazz FM", "http://s2.radio.ee/hi.mp3", 320)
        ], "Jazz FM", orig), orig)
        // It is there, but the directory does not know its bitrate.
        compare(StreamLogic.pickBitrateUpgrade([
            row("Jazz FM", orig, 0),
            row("Jazz FM", "http://s2.radio.ee/hi.mp3", 96)
        ], "Jazz FM", orig), orig)
    }

    function test_the_refusals_hold() {
        var orig = "http://s1.radio.ee/live.mp3"
        var base = [row("Jazz FM", orig, 128)]
        // Another station's mount, even at the same host family.
        compare(StreamLogic.pickBitrateUpgrade(
            base.concat([row("Jazz FM Extra", "http://s2.radio.ee/x.mp3", 320)]),
            "Jazz FM", orig), orig)
        // A different base domain.
        compare(StreamLogic.pickBitrateUpgrade(
            base.concat([row("Jazz FM", "http://cdn.other.com/x.mp3", 320)]),
            "Jazz FM", orig), orig)
        // Playlist and HLS wrappers.
        compare(StreamLogic.pickBitrateUpgrade(
            base.concat([row("Jazz FM", "http://s2.radio.ee/x.m3u8", 320),
                         row("Jazz FM", "http://s2.radio.ee/x.pls", 320)]),
            "Jazz FM", orig), orig)
        // A silent codec switch.
        compare(StreamLogic.pickBitrateUpgrade(
            base.concat([row("Jazz FM", "http://s2.radio.ee/x.aac", 320)]),
            "Jazz FM", orig), orig)
        // Equal is not better, and absurd rates are directory noise.
        compare(StreamLogic.pickBitrateUpgrade(
            base.concat([row("Jazz FM", "http://s2.radio.ee/x.mp3", 128),
                         row("Jazz FM", "http://s3.radio.ee/x.mp3", 9999)]),
            "Jazz FM", orig), orig)
    }

    function test_bps_reports_are_read_as_kbps() {
        var orig = "http://s1.radio.ee/live.mp3"
        var picked = StreamLogic.pickBitrateUpgrade([
            row("Jazz FM", orig, 128000),
            row("Jazz FM", "http://s2.radio.ee/hi.mp3", 320000)
        ], "Jazz FM", orig)
        compare(picked, "http://s2.radio.ee/hi.mp3")
    }

    function test_the_orig_url_matches_loosely_but_honestly() {
        // Protocol and a trailing slash differ; it is still the same mount.
        var orig = "https://S1.radio.ee/live.mp3/"
        var r = row("Jazz FM", "http://s1.radio.ee/live.mp3", 128)
        var hi = row("Jazz FM", "http://s2.radio.ee/hi.mp3", 320)
        compare(StreamLogic.pickBitrateUpgrade([r, hi], "Jazz FM", orig),
                "http://s2.radio.ee/hi.mp3")
    }

    function test_url_resolved_outranks_url() {
        var orig = "http://s1.radio.ee/live.mp3"
        var picked = StreamLogic.pickBitrateUpgrade([
            row("Jazz FM", orig, 128),
            { name: "Jazz FM", url: "http://s2.radio.ee/wrapper.pls",
              url_resolved: "http://s2.radio.ee/hi.mp3", bitrate: 320 }
        ], "Jazz FM", orig)
        compare(picked, "http://s2.radio.ee/hi.mp3")
    }

    function test_station_names_compare_with_folded_spaces() {
        var orig = "http://s1.radio.ee/live.mp3"
        var picked = StreamLogic.pickBitrateUpgrade([
            row("Jazz  FM ", orig, 128),
            row(" Jazz FM", "http://s2.radio.ee/hi.mp3", 320)
        ], "Jazz FM", orig)
        compare(picked, "http://s2.radio.ee/hi.mp3")
    }

    function test_empty_answers_change_nothing() {
        var orig = "http://s1.radio.ee/live.mp3"
        compare(StreamLogic.pickBitrateUpgrade([], "Jazz FM", orig), orig)
        compare(StreamLogic.pickBitrateUpgrade([row("Jazz FM", "", 320)],
                                               "Jazz FM", orig), orig)
    }
}
