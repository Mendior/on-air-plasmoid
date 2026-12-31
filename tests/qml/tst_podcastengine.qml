// SPDX-FileCopyrightText: 2026 Egon Greenberg
// SPDX-License-Identifier: LGPL-2.0-or-later
// The podcast engine's downloads ledger, driven end to end through a mock
// app and a plain cfg object — the whole point of the app/cfg facade. Every
// shell round-trip is asserted on the command STRING the engine emits and
// answered by calling handleExec back, the way the real dispatcher does.
import QtQuick
import QtTest
import "../../package/contents/ui"
import "../../package/contents/ui/PodcastLogic.js" as PL

TestCase {
    id: tc
    name: "PodcastEngine"

    property var execLog: []
    property var notified: []
    property int seq: 0

    // Engine notifications call i18n(); qmltestrunner has no KLocalizedContext,
    // so the scope chain finds this stand-in (production resolves the real one
    // from the plasmoid context — main.qml defines no such function).
    function i18n(s) {
        var out = s;
        for (var i = 1; i < arguments.length; i++)
            out = out.replace("%" + i, arguments[i]);
        return out;
    }
    // The import summary counts feeds with i18np(singular, plural, n).
    function i18np(s1, sn, n) {
        return (n === 1 ? s1 : sn).replace("%1", n);
    }

    Component {
        id: engineComp
        PodcastEngine {}
    }

    function makeEngine(cfgOverrides) {
        tc.execLog = [];
        tc.notified = [];
        tc.seq = 0;
        var cfg = { podcastDownloads: "{}" };
        for (var k in (cfgOverrides || {})) cfg[k] = cfgOverrides[k];
        var app = {
            exec: function(cmd) { tc.execLog.push(cmd); },
            nextSeq: function() { return ++tc.seq; },
            notify: function(t, x, i) { tc.notified.push(t + "|" + (x || "")); },
            downloadDirPath: "/home/x/Music/OnAir",
            _sanitizeDeviceName: function(s) { return s; },
            _hostOf: function(u) { return u; }
        };
        return engineComp.createObject(tc, { app: app, cfg: cfg });
    }

    // A search is four answers: iTunes, fyyd and gpodder for shows, iTunes
    // again for episodes. Each XHR handler hands its verdict to the settle;
    // these drive the settle directly, the way the handlers do, with no
    // network in the test.
    function settleAll(e, seq, shows, episodes) {
        for (var i = 0; i < 3; i++) e._podSearchSettle(seq, shows[i], false)
        e._podSearchSettle(seq, episodes, true)
    }

    // ── The refresh nobody watches ────────────────────────────────────────

    readonly property string feedXml: '<rss><channel><title>Show</title>'
        + '<item><title>Ep 1</title><guid>g1</guid>'
        + '<enclosure url="https://cdn.example/e1.mp3" type="audio/mpeg"/></item>'
        + '</channel></rss>'

    // An engine whose quiet refresh asks a stand-in request, and the
    // request: what was asked of it, and step(state, text, landed) to
    // answer the way Qt does.
    function quietEngine() {
        var e = makeEngine();
        var req = {
            readyState: 0, responseText: "", responseURL: "", onreadystatechange: null,
            opened: [], sent: 0, aborts: 0, armed: [], cleared: [],
            open: function(m, u) { req.opened.push(m + " " + u); },
            setRequestHeader: function() {},
            send: function() { req.sent++; },
            abort: function() { req.aborts++; },
            step: function(state, text, landed) {
                req.readyState = state;
                req.responseText = text;
                req.responseURL = landed || "";
                req.onreadystatechange();
            }
        };
        e.app._armXhrTimeout = function(x, ms) { req.armed.push(ms); return "guard"; };
        e.app._clearXhrTimeout = function(g) { req.cleared.push(g); };
        e.makeRequest = function() { return req; };
        return { e: e, req: req };
    }

    function test_the_quiet_refresh_reads_a_feed_and_puts_its_timer_away() {
        var q = quietEngine(), got = [];
        q.e._podFetchFeedSilent("https://feeds.example/show.rss", function(f) { got.push(f); });
        compare(q.req.opened.join(), "GET https://feeds.example/show.rss");
        compare(q.req.sent, 1);
        compare(q.req.armed.join(), "15000");
        q.req.step(4, tc.feedXml, "https://feeds.example/show.rss");
        compare(got.length, 1);
        compare(got[0].title, "Show");
        compare(got[0].episodes.length, 1);
        compare(q.req.cleared.join(), "guard");
        // Qt can say DONE twice around an abort. One answer is one answer.
        q.req.step(4, tc.feedXml, "https://feeds.example/show.rss");
        compare(got.length, 1);
        q.e.destroy();
    }

    function test_the_quiet_refresh_does_not_ask_a_private_address() {
        var q = quietEngine(), got = [];
        q.e._podFetchFeedSilent("http://192.168.1.5/feed.rss", function(f) { got.push(f); });
        compare(q.req.opened.length, 0);
        compare(got.length, 1);
        compare(got[0], null);
        q.e.destroy();
    }

    function test_a_feed_that_ends_inside_the_home_network_tells_the_refresh_nothing() {
        var q = quietEngine(), got = [];
        q.e._podFetchFeedSilent("https://feeds.example/show.rss", function(f) { got.push(f); });
        q.req.step(4, tc.feedXml, "http://192.168.1.5/feed.rss");
        compare(got.length, 1);
        compare(got[0], null);
        compare(q.req.cleared.join(), "guard");
        q.e.destroy();
    }

    function test_a_request_cut_by_the_timer_ends_the_refresh_without_a_feed() {
        // The timer aborts the request, and Qt answers an abort with DONE
        // and nothing in it.
        var q = quietEngine(), got = [];
        q.e._podFetchFeedSilent("https://feeds.example/show.rss", function(f) { got.push(f); });
        q.req.step(4, "", "");
        compare(got.length, 1);
        verify(!got[0].ok);
        compare(got[0].episodes.length, 0);
        q.e.destroy();
    }

    function test_an_endless_feed_is_cut_a_turn_later_and_read_as_far_as_it_came() {
        var q = quietEngine(), got = [];
        q.e._podFetchFeedSilent("https://feeds.example/show.rss", function(f) { got.push(f); });
        var big = tc.feedXml + new Array(4 * 1024 * 1024 + 2).join(" ");
        q.req.step(3, big, "https://feeds.example/show.rss");
        // Not from inside the handler: that takes the shell down (Qt 6.11).
        compare(q.req.aborts, 0);
        tryCompare(q.req, "aborts", 1);
        q.req.step(3, big + " ", "https://feeds.example/show.rss");
        wait(0);
        compare(q.req.aborts, 1);
        // The abort empties the text. What had arrived is still a feed.
        q.req.step(4, "", "https://feeds.example/show.rss");
        compare(got.length, 1);
        compare(got[0].episodes.length, 1);
        q.e.destroy();
    }

    function test_a_search_nobody_answered_is_not_no_shows_found() {
        // Measured on the bench with the directories unreachable: the page
        // said "No shows found", which tells the listener the show does not
        // exist, and offered no way to ask again.
        var e = makeEngine()
        var seq = e._podSearchBegin()
        verify(e.podcastSearchBusy)
        settleAll(e, seq, [false, false, false], false)
        verify(!e.podcastSearchBusy)
        verify(e.podcastSearchUnreached, "nobody answered and the shows view does not know")
        verify(e.podcastEpSearchUnreached, "the episode directory did not answer")
        e.destroy()
    }

    function test_one_directory_answering_empty_is_a_real_no_shows_found() {
        var e = makeEngine()
        var seq = e._podSearchBegin()
        settleAll(e, seq, [false, true, false], true)
        verify(!e.podcastSearchUnreached, "fyyd answered: the show is not there")
        verify(!e.podcastEpSearchUnreached)
        e.destroy()
    }

    function test_shows_and_episodes_are_judged_apart() {
        // The episode search rides iTunes alone: iTunes refusing while
        // gpodder answers leaves the shows answered and the episodes not.
        var e = makeEngine()
        var seq = e._podSearchBegin()
        settleAll(e, seq, [false, false, true], false)
        verify(!e.podcastSearchUnreached)
        verify(e.podcastEpSearchUnreached)
        e.destroy()
    }

    function test_the_verdict_waits_for_the_last_answer() {
        var e = makeEngine()
        var seq = e._podSearchBegin()
        e._podSearchSettle(seq, false, false)
        e._podSearchSettle(seq, false, false)
        e._podSearchSettle(seq, false, true)
        verify(!e.podcastSearchUnreached, "judged before gpodder was in")
        e._podSearchSettle(seq, true, false)
        verify(!e.podcastSearchUnreached)
        verify(e.podcastEpSearchUnreached)
        e.destroy()
    }

    function test_asking_again_clears_the_old_verdict_and_a_stale_answer_is_ignored() {
        var e = makeEngine()
        var old = e._podSearchBegin()
        settleAll(e, old, [false, false, false], false)
        verify(e.podcastSearchUnreached)
        // "Try again": a new search starts with no verdict at all.
        var seq = e._podSearchBegin()
        verify(!e.podcastSearchUnreached, "the retry still says unreachable while it asks")
        verify(!e.podcastEpSearchUnreached)
        // A late answer of the first search changes nothing.
        e._podSearchSettle(old, false, false)
        compare(e._podSearchPending, 4)
        settleAll(e, seq, [true, false, false], true)
        verify(!e.podcastSearchUnreached)
        e.destroy()
    }

    function test_the_ledger_survives_a_save_load_roundtrip() {
        var e = makeEngine();
        e.downloads["a.mp3"] = { key: "k1", title: "Ep 1", at: 111 };
        e.saveDownloads();
        var e2 = makeEngine({ podcastDownloads: e.cfg.podcastDownloads });
        e2.loadDownloads();
        compare(e2.downloadMeta("a.mp3").key, "k1");
        e.destroy(); e2.destroy();
    }

    function test_garbage_in_the_config_loads_as_an_empty_ledger() {
        var e = makeEngine({ podcastDownloads: "not json at all" });
        e.loadDownloads();
        compare(e.downloadMeta("a.mp3"), null);
        var e2 = makeEngine({ podcastDownloads: "[1,2,3]" });   // array, not map
        e2.loadDownloads();
        compare(e2.fileForKey("k"), "");
        e.destroy(); e2.destroy();
    }

    function test_an_episode_is_found_by_its_key_not_its_name() {
        // The feed can move and the recomputed name with it; the key never
        // does. This is the lookup that keeps "Downloaded" true after a
        // feed rescue.
        var e = makeEngine();
        e.downloads["old-tag-ep.mp3"] = { key: "stable-key", title: "Ep" };
        e.loadDownloads ? void 0 : void 0;
        compare(e.fileForKey("stable-key"), "old-tag-ep.mp3");
        compare(e.fileForKey("unknown"), "");
        compare(e.fileForKey(""), "");
        e.destroy();
    }

    function test_delete_refuses_a_name_with_path_parts() {
        // The rm runs in a shell against the Podcasts folder; a name that
        // climbs out of it must never reach the command line.
        var e = makeEngine();
        e.deleteDownload("../../etc/passwd");
        e.deleteDownload("/abs/path.mp3");
        e.deleteDownload(".hidden");
        e.deleteDownload("");
        compare(tc.execLog.length, 0);
        e.destroy();
    }

    function test_delete_emits_a_tokened_rm_and_the_ok_ack_drops_the_row() {
        var e = makeEngine();
        e.downloads["ep.mp3"] = { key: "k", title: "Ep" };
        e.deleteDownload("ep.mp3");
        compare(tc.execLog.length, 1);
        verify(tc.execLog[0].indexOf(": POD_RM 1;") === 0);
        // The file name rides only inside quoted paths, never the sentinel.
        verify(tc.execLog[0].indexOf("'/home/x/Music/OnAir/Podcasts/ep.mp3'") !== -1);
        verify(e.handleExec(": POD_RM 1;", "__POD_RM_OK__"));
        compare(e.downloadMeta("ep.mp3"), null);
        e.destroy();
    }

    function test_a_failed_rm_keeps_the_ledger_row() {
        // A read-only mount fails the rm; dropping the metadata anyway once
        // turned that into a bare-name row with no cover and no resume.
        var e = makeEngine();
        e.downloads["ep.mp3"] = { key: "k", title: "Ep" };
        e.deleteDownload("ep.mp3");
        verify(e.handleExec(": POD_RM 1;", ""));   // no OK marker
        compare(e.downloadMeta("ep.mp3").key, "k");
        e.destroy();
    }

    function test_gone_drops_the_row_only_on_proof_of_absence() {
        var e = makeEngine();
        e.downloads["dead.mp3"] = { key: "k", title: "Ep" };
        e.requestGoneCheck("dead.mp3");
        compare(tc.execLog.length, 1);
        verify(tc.execLog[0].indexOf(": POD_GONE 1;") === 0);
        // Decode hiccup, file still there: the row and its resume point stay.
        verify(e.handleExec(": POD_GONE 1;", ""));
        compare(e.downloadMeta("dead.mp3").key, "k");
        // Second check, file truly gone: now the row falls.
        e.requestGoneCheck("dead.mp3");
        verify(e.handleExec(": POD_GONE 2;", "__POD_GONE__"));
        compare(e.downloadMeta("dead.mp3"), null);
        e.destroy();
    }

    function test_a_stale_token_changes_nothing() {
        var e = makeEngine();
        e.downloads["ep.mp3"] = { key: "k" };
        verify(e.handleExec(": POD_RM 99;", "__POD_RM_OK__"));
        compare(e.downloadMeta("ep.mp3").key, "k");
        e.destroy();
    }

    // ── A key leaves a table ──────────────────────────────────────────────
    // The engine's tables live as long as the widget, so a key leaves in a
    // new table and never by delete (TableLogic.js says why): whatever was
    // held from before still has it.

    function test_a_dropped_row_leaves_the_ledger_in_a_new_table() {
        var e = makeEngine();
        e.downloads["ep.mp3"] = { key: "k1" };
        e.downloads["dead.mp3"] = { key: "k2" };
        e.downloads["keep.mp3"] = { key: "k3" };
        var before = e.downloads;
        e.deleteDownload("ep.mp3");
        verify(e.handleExec(": POD_RM 1;", "__POD_RM_OK__"));
        compare(Object.keys(e.downloads).sort().join(), "dead.mp3,keep.mp3");
        verify(before["ep.mp3"] !== undefined);
        before = e.downloads;
        e.requestGoneCheck("dead.mp3");
        verify(e.handleExec(": POD_GONE 2;", "__POD_GONE__"));
        compare(Object.keys(e.downloads).join(), "keep.mp3");
        verify(before["dead.mp3"] !== undefined);
        e.destroy();
    }

    function test_a_moved_feed_takes_its_seen_mark_in_a_new_table() {
        var e = subscribedEngine();
        e.seen["https://other.example/rss"] = "other-key";
        var before = e.seen;
        e._podFeedAdopt(deadFeed, freshFeed, 410);
        compare(e.seen[freshFeed], "seen-key");
        compare(e.seen[deadFeed], undefined);
        compare(e.seen["https://other.example/rss"], "other-key");
        compare(before[deadFeed], "seen-key");
        e.destroy();
    }

    function test_a_first_read_that_fails_leaves_no_mark_and_keeps_the_others() {
        var q = twoShowsDue(), e = q.e;
        e.seen = {};                                    // neither show was read yet
        Object.defineProperty(e.cfg, "podcastAutoDownload", {
            configurable: true,
            get: function() { throw new Error("broken answer"); }
        });
        e._podRefreshMaybe();
        var asked = q.req.opened[0].substring(4);
        var other = "https://feeds.example/other.rss";
        e.seen[other] = "kept";
        var before = e.seen;
        answerTheAsked(q);
        compare(e.seen[asked], undefined);
        compare(e.seen[other], "kept");
        verify(before[asked] !== undefined);            // written, then left out
        e.destroy();
    }

    function test_an_unsubscribed_show_leaves_the_seen_map_in_a_new_table() {
        var e = makeEngine({ podcastSubs: JSON.stringify([
            { title: "Kept", author: "", art: "", feedUrl: "https://kept.example/rss" }]) });
        e.loadSubs();
        e.seen["https://kept.example/rss"] = "a";
        e.seen["https://gone.example/rss"] = "b";
        var before = e.seen;
        e._podRefreshOkCount = 1;
        e._podRefreshFinish();
        compare(Object.keys(e.seen).join(), "https://kept.example/rss");
        compare(before["https://gone.example/rss"], "b");
        e.destroy();
    }

    function test_a_file_that_sounds_leaves_the_broken_list_and_the_others_stay() {
        var e = makeEngine(), feed = "https://a.example/f";
        e.markBroken("k1", feed);
        e.markBroken("k2", feed);
        e._podPlayingKey = "k1";
        e._currentEpisodeFeed = feed;
        e._podPlayingUrl = "file:///x/k1.mp3";
        var before = e._broken;
        e.upNextHeard("file:///x/k1.mp3");
        compare(e._broken[PL.historyKey("k1", feed)], undefined);
        compare(e._broken[PL.historyKey("k2", feed)], true);
        compare(before[PL.historyKey("k1", feed)], true);
        e.destroy();
    }

    function test_marking_played_drops_only_those_bookmarks() {
        var e = makeEngine(), feed = "https://a.example/f";
        e.rememberPosition("1", feed, 10, 100);
        e.rememberPosition("2", feed, 20, 100);
        e.rememberPosition("3", feed, 30, 100);
        var before = e._podPositions;
        e.markEpisodesPlayed(["1", "2"], feed);
        compare(e.podcastPositionSec("1", feed), 0);
        compare(e.podcastPositionSec("2", feed), 0);
        compare(e.podcastPositionSec("3", feed), 30);
        verify(before[PL.historyKey("1", feed)] !== undefined);
        verify(before[PL.historyKey("2", feed)] !== undefined);
        e._loadPodPositions();
        compare(e.podcastPositionSec("1", feed), 0);
        compare(e.podcastPositionSec("3", feed), 30);
        e.destroy();
    }

    function test_unmarking_drops_only_that_mark() {
        var e = makeEngine(), feed = "https://a.example/f";
        e.markEpisodesPlayed(["1", "2"], feed);
        var before = e._podPlayed;
        e.markEpisodeUnplayed("1", feed);
        verify(!e.isEpisodePlayed("1", feed));
        verify(e.isEpisodePlayed("2", feed));
        verify(before[PL.historyKey("1", feed)] !== undefined);
        e._loadPodPlayed();
        verify(!e.isEpisodePlayed("1", feed));
        e.destroy();
    }

    function test_a_feed_move_files_history_in_new_tables() {
        var e = makeEngine(), a = "https://a.example/f", b = "https://new.example/f";
        e.rememberPosition("1", a, 37, 220);
        e.markEpisodePlayed("2", a);
        var positions = e._podPositions, played = e._podPlayed;
        var revs = [e._podPosRev, e._podPlayedRev];
        e._podFeedAdopt(a, b, 410);
        compare(e.podcastPositionSec("1", b), 37);
        compare(e.podcastPositionSec("1", a), 0);
        verify(e.isEpisodePlayed("2", b));
        verify(!e.isEpisodePlayed("2", a));
        verify(positions[PL.historyKey("1", a)] !== undefined);
        verify(played[PL.historyKey("2", a)] !== undefined);
        verify(e._podPosRev > revs[0]);
        verify(e._podPlayedRev > revs[1]);
        e._loadPodPositions();
        e._loadPodPlayed();
        compare(e.podcastPositionSec("1", b), 37);
        verify(e.isEpisodePlayed("2", b));
        e.destroy();
    }

    function test_old_bookmarks_are_filed_in_new_tables() {
        var a = "https://a.example/f";
        var e = makeEngine({ podcastPlayed: '{"1":11}', podcastPositions: '{"1":{"sec":18}}' });
        e.downloads = { "one.mp3": { feed: a, key: "1", at: 1 } };
        e._loadPodPositions();
        e._loadPodPlayed();
        var positions = e._podPositions, played = e._podPlayed;
        e.restoreEpisodeHistory();
        compare(e.podcastPositionSec("1", a), 18);
        verify(e.isEpisodePlayed("1", a));
        verify(positions["1"] !== undefined);
        verify(played["1"] !== undefined);
        verify(JSON.parse(e.cfg.podcastPositions)[PL.historyKey("1", a)] !== undefined);
        verify(JSON.parse(e.cfg.podcastPlayed)[PL.historyKey("1", a)] !== undefined);
        e.destroy();
    }

    function test_commands_that_are_not_ours_are_declined() {
        var e = makeEngine();
        compare(e.handleExec(": PW_PROBE;", "x"), false);
        compare(e.handleExec("plain command", ""), false);
        e.destroy();
    }

    // ── Slice 2: subscriptions and OPML, driven through the same mock ────

    function test_a_subscription_twin_over_https_is_one_show() {
        // http/https, a default port, a trailing slash — the same feed spelled
        // three ways used to be three subscriptions refreshing three times.
        var e = makeEngine();
        verify(e.addPodcastSub("Show A", "Author", "", "http://a.example/feed"));
        verify(e.isPodcastSubscribed("https://a.example/feed/"));
        verify(e.isPodcastSubscribed("HTTP://A.EXAMPLE:80/feed"));
        compare(e.addPodcastSub("Show A again", "", "", "https://a.example/feed/"), false);
        compare(JSON.parse(e.cfg.podcastSubs).length, 1);
        e.destroy();
    }

    function test_a_twin_spelling_can_also_unsubscribe() {
        // The star reads isPodcastSubscribed and its click hands the SAME url
        // to removePodcastSub. While the first matched feed keys and the second
        // raw strings, a show found under its other spelling showed a lit star
        // whose click did nothing — no row matched, and nothing said so.
        var e = makeEngine();
        verify(e.addPodcastSub("Show A", "Author", "", "http://a.example/feed"));
        verify(e.isPodcastSubscribed("https://a.example/feed/"));
        e.removePodcastSub("https://a.example/feed/");
        compare(e.isPodcastSubscribed("http://a.example/feed"), false);
        compare(e.subsModel.count, 0);
        e.destroy();
    }

    function test_subscriptions_survive_a_save_load_roundtrip() {
        var e = makeEngine({ podcastSubs: "[]" });
        verify(e.addPodcastSub("Show A", "Author", "", "https://a.example/feed"));
        compare(e.subsModel.count, 1);
        var e2 = makeEngine({ podcastSubs: e.cfg.podcastSubs });
        e2.loadSubs();
        compare(e2.subsModel.count, 1);
        compare(e2.subsModel.get(0).feedUrl, "https://a.example/feed");
        verify(e2.isPodcastSubscribed("https://a.example/feed"));
        e2.removePodcastSub("https://a.example/feed");
        compare(e2.subsModel.count, 0);
        e.destroy(); e2.destroy();
    }

    function test_separate_shows_at_one_feed_endpoint() {
        var e = makeEngine({ podcastSubs: "[]" });
        var history = "https://feeds.example.org/rss?show=history";
        var science = "https://feeds.example.org/rss?show=science";
        e._podAppendSearchRow("History", "", "", history);
        e._podAppendSearchRow("Science", "", "", science);
        compare(e.searchModel.count, 2);
        verify(e.addPodcastSub("History", "", "", history));
        verify(e.addPodcastSub("Science", "", "", science));
        var restored = makeEngine({ podcastSubs: e.cfg.podcastSubs });
        restored.loadSubs();
        restored.removePodcastSub("http://FEEDS.EXAMPLE.ORG/rss/?show=science#episodes");
        compare(restored.subsModel.count, 1);
        compare(JSON.parse(restored.cfg.podcastSubs)[0].feedUrl, history);
        e.destroy(); restored.destroy();
    }

    function test_existing_query_feed_download_keeps_its_filename() {
        var history = "https://feeds.example.org/rss?show=history";
        var url = "https://shows.example.org/e.mp3";
        var old = "Trailer [a95ac2a5].mp3";
        var entries = {};
        entries[old] = { feed: history, key: "g1" };
        var e = makeEngine({ podcastDownloads: JSON.stringify(entries) });
        e.loadDownloads();
        compare(e.podcastFileName("Trailer", url, history, "g1"), old);
        verify(e.podcastFileName("Trailer", url, "https://feeds.example.org/rss?show=science", "g1") !== old);
        e.destroy();
    }

    function test_a_disallowed_feed_url_never_becomes_a_subscription() {
        var e = makeEngine({ podcastSubs: "[]" });
        compare(e.addPodcastSub("Evil", "", "", "file:///etc/passwd"), false);
        compare(e.addPodcastSub("Evil", "", "", "javascript:x"), false);
        compare(e.subsModel.count, 0);
        e.destroy();
    }

    function test_download_fallback_only_finds_this_shows_episode() {
        var e = makeEngine();
        var history = "https://feeds.example.org/rss?show=history";
        var science = "https://feeds.example.org/rss?show=science";
        var endpoint = "https://feeds.example.org/rss";
        var url = "https://shows.example.org/e.mp3";
        var old = "Trailer [a95ac2a5].mp3";
        e.downloads[old] = { feed: history, key: "g1" };
        compare(e.fileForKey("g1", science), "");
        compare(e.fileForKey("g1", history), old);
        var endpointName = e.podcastFileName("Trailer", url, endpoint, "g1");
        verify(endpointName !== old);
        e.downloads[endpointName] = { feed: endpoint, key: "g1" };
        compare(e.fileForKey("g1", endpoint), endpointName);
        e.downloads["Trailer.mp3"] = { feed: history, key: "g1" };
        verify(!e.podcastLegacyIsOurs("Trailer.mp3", science, "g1", url));
        verify(e.podcastLegacyIsOurs("Trailer.mp3", history, "g1", url));
        verify(e.podcastLegacyIsOurs("No old ledger.mp3", history, "g1", url));
        delete e.downloads[old];
        compare(e.podcastFileName("Trailer", url, endpoint, "g1"), endpointName);
        e.destroy();
    }

    function test_same_guid_downloads_from_two_shows_run_once_each() {
        var e = makeEngine();
        e.app._podUrlFile = "/run/x/url";
        var feeds = ["https://feeds.example.org/rss?show=history", "https://feeds.example.org/rss?show=science"];
        for (var n = 0; n < 2; n++) {
            e.podcastEpisodesFor = feeds[n];
            e.downloadEpisode("Trailer", "https://shows.example.org/e.mp3", "g1");
            e.downloadEpisode("Trailer", "https://shows.example.org/e.mp3", "g1");
        }
        compare(e._podDlQueue.length, 1);
        for (var i = 0; i < 2; i++) {
            verify(e.isDownloading("g1", feeds[i]));
            verify(!e.isDownloading("g1", feeds[1-i]));
            verify(e.handleExec(": POD_URL;", "__POD_URL_OK__"));
            verify(e.handleExec(": POD_DL;", "__POD_OK__"));
        }
        compare(Object.keys(e.downloads).length, 2);
        verify(e.fileForKey("g1", feeds[0]) !== e.fileForKey("g1", feeds[1]));
        e.destroy();
    }

    function test_the_hundredth_subscription_is_the_last() {
        var e = makeEngine({ podcastSubs: "[]" });
        for (var i = 0; i < 105; i++)
            e.addPodcastSub("S" + i, "", "", "https://h" + i + ".example/f");
        compare(e.subsModel.count, 100);
        e.destroy();
    }

    function test_opml_import_subscribes_each_gated_feed() {
        var e = makeEngine({ podcastSubs: "[]" });
        var opml = '<?xml version="1.0"?><opml version="2.0"><body>'
                 + '<outline text="One" xmlUrl="https://one.example/rss"/>'
                 + '<outline text="Bad" xmlUrl="ftp://nope.example/x"/>'
                 + '</body></opml>';
        verify(e.handleExec(": OPML_IMPORT;", opml));
        compare(e.subsModel.count, 1);
        compare(e.subsModel.get(0).feedUrl, "https://one.example/rss");
        e.destroy();
    }

    function test_opml_export_ack_speaks_once_with_the_path() {
        var e = makeEngine({ podcastSubs: "[]" });
        var told = [];
        e.app.notify = function(t, x, i) { told.push(t + "|" + x); };
        e._opmlExportPath = "/home/x/subs.opml";
        verify(e.handleExec(": OPML_EXPORT;", "__OPML_OK__"));
        compare(told.length, 1);
        verify(told[0].indexOf("/home/x/subs.opml") !== -1);
        verify(e.handleExec(": OPML_EXPORT;", ""));   // kirjutus ebaõnnestus
        compare(told.length, 2);
        e.destroy();
    }

    // ── Slice 3a: the download pipeline through the same mock ────────────

    function test_a_failed_download_frees_the_slot_and_names_the_reason() {
        // A curl that came back without __POD_OK__ used to throw on the
        // failure branch (it read a stderr nothing declared) before the slot
        // was cleared — one 404 and no episode downloaded again until the
        // widget restarted. The handler must finish, free the slot and tell.
        var e = makeEngine();
        e.app._podUrlFile = "/run/x/url";
        e.app._sanitizeDeviceName = function(s) { return s; };
        e.podcastEpisodesTitle = "Show"; e.podcastEpisodesFor = "https://f.example/rss";
        e.downloadEpisode("Ep 1", "https://h.example/e1.mp3", "g1");
        verify(e.handleExec(": POD_URL;", "__POD_URL_OK__"));
        verify(e._podDownloadKey !== "");
        verify(e.handleExec(": POD_DL;", "", "curl: (22) The requested URL returned error: 404"));
        compare(e._podDownloadKey, "");
        compare(e._podDownloadTitle, "");
        verify(e._podDownloadMeta === null);
        verify(tc.notified.some(function(n) { return n.indexOf("Episode download failed") === 0; }));
        e.destroy();
    }

    function test_a_download_stages_url_then_curl_then_writes_the_ledger() {
        var e = makeEngine();
        e.app._podUrlFile = "/run/x/url";
        e.app._sanitizeDeviceName = function(s) { return s; };
        e.podcastEpisodesTitle = "Show"; e.podcastEpisodesFor = "https://f.example/rss";
        e.podcastEpisodesArt = "https://h.example/show.jpg";
        e.downloadEpisode("Ep 1", "https://h.example/e1.mp3", "g1", "https://h.example/first.jpg");
        compare(tc.execLog.length, 1);
        verify(tc.execLog[0].indexOf(": POD_URL;") === 0);
        verify(e.handleExec(": POD_URL;", "__POD_URL_OK__"));
        compare(tc.execLog.length, 2);
        verify(tc.execLog[1].indexOf(": POD_DL;") === 0);
        verify(tc.execLog[1].indexOf("curl") !== -1);
        verify(e.handleExec(": POD_DL;", "__POD_OK__"));
        var fn = e.fileForKey(e.podcastFileName ? "" : "");  // ledger via key:
        verify(e.downloadMeta(Object.keys(e.downloads)[0]).show === "Show");
        compare(e.downloadMeta(Object.keys(e.downloads)[0]).art, "https://h.example/first.jpg");
        compare(e._podDownloadKey, "");
        // The landed file's silence scan is the engine's OWN call. Asserted on
        // the command the engine emits, not on a stand-in hung off the mock:
        // the mock used to carry a _podScanStart of its own, which is exactly
        // what let `app._podScanStart` — a name app never had — pass here.
        verify(tc.execLog[2].indexOf(": POD_SCAN;") === 0);
        verify(tc.execLog[2].indexOf("Podcasts/") !== -1);
        e.destroy();
    }

    function test_a_finished_download_lets_the_next_one_start() {
        // The scan call sits between the finished download and the queue, so a
        // throw there stopped the line: one episode landed and nothing after it
        // moved until the widget restarted, with nothing on screen to say so.
        var e = makeEngine();
        e.app._podUrlFile = "/run/x/url";
        e.podcastEpisodesTitle = "Show"; e.podcastEpisodesFor = "https://f.example/rss";
        e.downloadEpisode("Ep 1", "https://h.example/e1.mp3", "g1");
        e.downloadEpisode("Ep 2", "https://h.example/e2.mp3", "g2");
        compare(e._podDlQueue.length, 1);           // second one waits its turn
        verify(e.handleExec(": POD_URL;", "__POD_URL_OK__"));
        verify(e.handleExec(": POD_DL;", "__POD_OK__"));
        compare(e._podDlQueue.length, 0);           // …and the line moved
        compare(e._podDownloadTitle, "Ep 2");       // …onto the waiting episode
        e.destroy();
    }

    function test_a_failed_url_stage_frees_the_slot_and_tells_once() {
        var e = makeEngine();
        e.app._podUrlFile = "/run/x/url";
        e.app._sanitizeDeviceName = function(s) { return s; };
        e.downloadEpisode("Ep", "https://h.example/e.mp3", "g");
        verify(e.handleExec(": POD_URL;", "__POD_URL_FAIL__"));
        compare(e._podDownloadKey, "");
        compare(tc.notified.length, 1);
        e.destroy();
    }

    function test_the_same_episode_is_never_queued_twice() {
        var e = makeEngine();
        e.app._podUrlFile = "/run/x/url";
        e.app._sanitizeDeviceName = function(s) { return s; };
        e.downloadEpisode("A", "https://h.example/a.mp3", "ga");   // slot
        e.downloadEpisode("B", "https://h.example/b.mp3", "gb");   // queue
        e.downloadEpisode("B", "https://h.example/b.mp3", "gb");   // duplikaat
        compare(e._podDlQueue.length, 1);
        e.destroy();
    }

    // ── Slice 3b: the per-episode memories and the scan round-trip ───────

    function test_a_feed_move_reaches_the_download_in_progress_and_the_next_one() {
        var e = makeEngine();
        var old = "https://a.example/rss", fresh = "https://b.example/rss";
        for (var guid of ["a", "b"])
            e._podEnqueueDownload({ title: guid, guid: guid, feed: old, url: "https://cdn.example/" + guid + ".mp3" });
        e._podFeedAdopt(old, fresh, 403);
        compare(e._podDownloadMeta.feed, old);
        compare(e._podDlQueue[0].feed, old);
        e._podFeedAdopt(old, fresh, 404);
        compare(e._podDownloadMeta.feed, fresh);
        compare(e._podDlQueue[0].feed, fresh);
        e.destroy();
    }

    function test_the_queued_show_plays_only_its_own_download() {
        var e = makeEngine();
        var pick = { key: "42", feed: "https://b.example/f", url: "https://files.example/b.mp3" };
        e.downloads["a.mp3"] = { key: "42", feed: "https://a.example/f" };
        e.downloads["unknown.mp3"] = { key: "42" };
        compare(e.queuedSource(pick), pick.url);
        e.downloads["b.mp3"] = { key: "42", feed: "http://B.example/f/" };
        compare(e.queuedSource(pick), e._podFileUrl("b.mp3"));
        e.destroy();
    }

    function test_the_same_guid_in_two_feeds_has_two_queue_slots() {
        var e = makeEngine();
        var a = { key: "42", feed: "https://a.example/f", url: "https://files.example/a.mp3" };
        var b = { key: "42", feed: "https://b.example/f", url: "https://files.example/b.mp3" };
        e.podcastQueueToggle(a);
        verify(!e.podcastQueueHas("42", b.feed));
        e.podcastQueueToggle(b);
        e._loadPodUpNext();
        compare(e._podUpNext.length, 2);
        e.podcastQueueToggle({ key: "42", feed: "http://A.example/f/" });
        compare(e._podUpNext.length, 1);
        compare(e._podUpNext[0].feed, b.feed);
        e.destroy();
    }

    function test_another_show_cannot_finish_or_remove_my_download() {
        var e = makeEngine({ podcastAutoClean: true });
        e.app._podPlayingUrl = "";
        var a = "https://shows.example/rss?show=a";
        var b = "https://shows.example/rss?show=b";
        e.downloads["old.mp3"] = { feed: b, key: "42", at: Date.now() - 4 * 86400000 };
        e.downloads["new.mp3"] = { feed: b, key: "43", at: Date.now() };
        e.markEpisodePlayed("42", a);
        e._podRefreshFinish();
        verify(!execLog.some(c => c.indexOf(": POD_RM") === 0));
        compare(e.episodeState("42", b), "unplayed");
        e.markEpisodesPlayed(["42", "43"], b);
        e._podRefreshFinish();
        verify(execLog.some(c => c.indexOf(": POD_RM") === 0 && c.includes("old.mp3")));
        e.toggleEpisodePlayed("42", b);
        verify(e.isEpisodePlayed("42", a));
        verify(!e.isEpisodePlayed("42", b));
        e.destroy();
    }

    function test_history_and_queue_follow_a_permanent_feed_move() {
        var e = makeEngine();
        var a = "https://a.example/f", b = "https://b.example/f";
        e.rememberPosition("1", a, 37, 220);
        e.rememberPosition("1", b, 61, 110);
        e.markEpisodePlayed("1", b);
        e.markEpisodePlayed("2", a);
        e.podcastQueueToggle({ key: "1", feed: a, url: "https://files.example/a.mp3" });
        compare(e.podcastPositionSec("1", "http://A.example/f/"), 37);
        compare(e.podcastPositionSec("1", b), 0);
        var moved = "https://new.example/f";
        e._podFeedAdopt(a, moved, 410);
        e._loadPodPlayed();
        e._loadPodPositions();
        e._loadPodUpNext();
        compare(e.podcastPositionSec("1", moved), 37);
        compare(e.episodeState("1", moved), "in-progress");
        verify(e.isEpisodePlayed("2", moved));
        verify(!e.isEpisodePlayed("2", a));
        verify(e.podcastQueueHas("1", moved));
        verify(!e.podcastQueueHas("1", a));
        e.destroy();
    }

    function test_old_bookmarks_need_one_owner_and_old_marks_cannot_delete_audio() {
        var a = "https://a.example/f", b = "https://b.example/f";
        var e = makeEngine({ podcastAutoClean: true, podcastPlayed: '{"1":11,"2":12}',
                             podcastPositions: '{"3":{"sec":18},"4":{"sec":47}}' });
        e.app._podPlayingUrl = "";
        e.downloads = {
            "first.mp3": { feed: a, key: "1", at: 1 },
            "next.mp3": { feed: a, key: "2", at: 2 },
            "third.mp3": { feed: a, key: "3", at: 3 },
            "same.mp3": { feed: b, key: "2", at: 1 },
            "four.mp3": { feed: a, key: "4", at: 4 },
            "other.mp3": { feed: b, key: "4", at: 4 }
        };
        e._loadPodPositions();
        e._loadPodPlayed();
        e.restoreEpisodeHistory();
        e._loadPodPositions();
        e._loadPodPlayed();
        compare(e.podcastPositionSec("3", a), 18);
        compare(e.podcastPositionSec("3", b), 0);
        compare(e.podcastPositionSec("4", a), 0);
        compare(e.podcastPositionSec("4", b), 0);
        verify(e.isEpisodePlayed("1", a));
        verify(!e.isEpisodePlayed("2", a));
        verify(!e.isEpisodePlayed("2", b));
        e._podRefreshFinish();
        verify(!execLog.some(c => c.indexOf(": POD_RM") === 0));
        // Removing the other copy next week tells us nothing about who
        // owned last week's bookmark. A later unmark must also stick.
        e.markEpisodePlayed("2", b);
        e.markEpisodeUnplayed("2", b);
        delete e.downloads["next.mp3"];
        delete e.downloads["four.mp3"];
        e._loadPodPositions();
        e._loadPodPlayed();
        e.restoreEpisodeHistory();
        compare(e.podcastPositionSec("4", b), 0);
        verify(!e.isEpisodePlayed("2", b));
        e.destroy();
    }

    function test_the_up_next_queue_toggles_and_survives_a_reload() {
        var e = makeEngine({ podcastUpNext: "[]" });
        e._loadPodUpNext();
        // Adding needs a gated url; toggle returns nothing, so assert on state.
        e.podcastQueueToggle({ key: "k1", title: "Ep", show: "S", url: "https://h.example/e.mp3" });
        verify(e.podcastQueueHas("k1"));
        var e2 = makeEngine({ podcastUpNext: e.cfg.podcastUpNext });
        e2._loadPodUpNext();
        verify(e2.podcastQueueHas("k1"));
        e2.podcastQueueToggle({ key: "k1" });
        compare(e2.podcastQueueHas("k1"), false);
        e.destroy(); e2.destroy();
    }

    function test_played_marks_roundtrip_and_tick_the_rev() {
        var e = makeEngine({ podcastPlayed: "{}" });
        e._loadPodPlayed();
        var r0 = e._podPlayedRev;
        e.markEpisodePlayed("kA");
        verify(e.isEpisodePlayed("kA"));
        verify(e._podPlayedRev > r0);
        e.toggleEpisodePlayed("kA");
        compare(e.isEpisodePlayed("kA"), false);
        e.destroy();
    }

    function test_the_scan_ack_writes_the_ledger_and_hands_midplay_to_the_app() {
        var e = makeEngine();
        var handed = [];
        e.app.applyFreshScan = function(sf, sil, chs) { handed.push(sf); };
        e.downloads["ep.mp3"] = { key: "k", title: "Ep" };
        e._podScanStart("ep.mp3");
        compare(tc.execLog.length, 1);
        verify(tc.execLog[0].indexOf(": POD_SCAN;") === 0);
        var out = "[silencedetect @ x] silence_start: 10.5\n"
                + "[silencedetect @ x] silence_end: 12.7 | silence_duration: 2.2\n"
                + "__CHAPTERS__{}";
        verify(e.handleExec(": POD_SCAN;", out));
        verify(e.downloads["ep.mp3"].sil !== undefined);
        compare(handed.length, 1);
        compare(handed[0], "ep.mp3");
        e.destroy();
    }

    // A subscribed show with everything that is filed under its feed: the
    // last episode seen, its speed and a downloaded file.
    readonly property string deadFeed: "https://dead.example/rss"
    readonly property string freshFeed: "https://new.example/rss"
    property var movedFeeds: []

    function subscribedEngine() {
        var e = makeEngine({ podcastSubs: JSON.stringify([
            { title: "Tech Talk", author: "A", art: "", feedUrl: deadFeed }]) });
        e.loadSubs();
        e.seen[deadFeed] = "seen-key";
        e._podSpeeds = { "https://dead.example/rss": 1.5 };
        e.downloads["Ep [0badf00d].mp3"] = { key: "k", feed: deadFeed };
        tc.movedFeeds = [];
        e.feedMoved.connect(function(from, to) { tc.movedFeeds.push(from + " -> " + to); });
        return e;
    }

    function test_a_refused_feed_does_not_rewrite_the_subscription_data() {
        return [
            { tag: "403", status: 403 },
            { tag: "401", status: 401 },
            { tag: "a web page", status: 200 },
            { tag: "400", status: 400 }
        ];
    }

    function test_a_refused_feed_does_not_rewrite_the_subscription(data) {
        // One 403 from a show's host, and iTunes knowing one show of that
        // name elsewhere, used to move the subscription there for good.
        var e = subscribedEngine();
        var subsBefore = e.cfg.podcastSubs;
        e._podFeedAdopt(deadFeed, freshFeed, data.status);
        compare(e.subsModel.get(0).feedUrl, deadFeed);
        compare(e.cfg.podcastSubs, subsBefore);
        compare(e.seen[deadFeed], "seen-key");
        compare(e.seen[freshFeed], undefined);
        compare(e._podSpeeds[deadFeed], 1.5);
        compare(e._podSpeeds[freshFeed], undefined);
        compare(e.downloads["Ep [0badf00d].mp3"].feed, deadFeed);
        compare(tc.movedFeeds.length, 0);
        e.destroy();
    }

    function test_a_feed_that_is_gone_takes_the_subscription_with_it_data() {
        return [{ tag: "404", status: 404 }, { tag: "410", status: 410 }];
    }

    function test_a_feed_that_is_gone_takes_the_subscription_with_it(data) {
        var e = subscribedEngine();
        e._podFeedAdopt(deadFeed, freshFeed, data.status);
        compare(e.subsModel.get(0).feedUrl, freshFeed);
        compare(JSON.parse(e.cfg.podcastSubs)[0].feedUrl, freshFeed);
        compare(e.seen[freshFeed], "seen-key");
        compare(e.seen[deadFeed], undefined);
        compare(e._podSpeeds[freshFeed], 1.5);
        compare(e._podSpeeds[deadFeed], undefined);
        compare(e.downloads["Ep [0badf00d].mp3"].feed, freshFeed);
        compare(e.fileForKey("k", freshFeed), "Ep [0badf00d].mp3");
        compare(tc.movedFeeds, [deadFeed + " -> " + freshFeed]);
        e.destroy();
    }

    property url asThePlayerHoldsIt

    function test_the_engine_spells_a_ledger_file_like_the_folder_model() {
        // Every download is called "Title [8hex].ext". The folder model
        // writes the brackets as %5B and %5D and the engine left them bare,
        // so an episode the widget started by itself (the next one in a
        // show, Up next, a podcast alarm) was not the one its own row and
        // its own Play button were looking at.
        var e = makeEngine();
        var want = "file:///home/x/Music/OnAir/Podcasts/Episode 12 %5B3f1c9a7e%5D.mp3";
        compare(e._podFileUrl("Episode 12 [3f1c9a7e].mp3"), want);
        // The player hands the same string back.
        asThePlayerHoldsIt = e._podFileUrl("Episode 12 [3f1c9a7e].mp3");
        compare(asThePlayerHoldsIt.toString(), want);
        compare(e._podFileUrl("100% #7 {a}^b [00c0ffee].mp3"),
                "file:///home/x/Music/OnAir/Podcasts/100%25 %237 %7Ba%7D%5Eb %5B00c0ffee%5D.mp3");
        e.destroy();
    }

    function test_a_playing_url_in_either_spelling_finds_its_ledger_row() {
        var names = ["Episode 12 [3f1c9a7e].mp3", "100% #7 {a}^b [00c0ffee].mp3"];
        var e = makeEngine();
        for (var i = 0; i < names.length; i++) e.downloads[names[i]] = { key: "k" + i };
        for (var j = 0; j < names.length; j++)
            compare(e._podFileOfUrl(e._podFileUrl(names[j])), names[j]);
        // A URL written before this, brackets bare, is still that file.
        compare(e._podFileOfUrl("file:///home/x/Music/OnAir/Podcasts/Episode 12 [3f1c9a7e].mp3"),
                "Episode 12 [3f1c9a7e].mp3");
        e.destroy();
    }

    function test_clearplaying_retires_the_whole_identity_as_one_unit() {
        // Four player-death sites used to spell these seven by hand; one
        // of them once drifted and the stale raw URL turned an episode
        // row into a stop button. One clear, one unit, forever.
        var e = makeEngine();
        e._podPlayingKey = "k1";
        e._podPlayingUrl = "https://a.example/ep.mp3";
        e._podPlayingRawUrl = "https://a.example/EP.mp3";
        e._podPlayingArt = "art.png";
        e._podPlayingShow = "Show";
        e._podSilCur = [[1, 2]];
        e._podChaptersCur = [[0, "Intro"]];
        e.clearPlaying();
        compare(e._podPlayingKey, "");
        compare(e._podPlayingUrl, "");
        compare(e._podPlayingRawUrl, "");
        compare(e._podPlayingArt, "");
        compare(e._podPlayingShow, "");
        compare(e._podSilCur.length, 0);
        compare(e._podChaptersCur.length, 0);
        e.destroy();
    }

    readonly property string autoFeed: "https://feeds.example/auto.rss"

    function refreshShow(q, xml) {
        q.e.cfg.podcastLastRefresh = "0";
        q.e._podRefreshMaybe();
        q.req.step(4, xml, autoFeed);
    }

    function failedAutoDownload() {
        var q = quietEngine();
        var e = q.e;
        e.cfg.podcastAutoDownload = true;
        e.app._podUrlFile = "/run/x/url";
        verify(e.addPodcastSub("Show", "", "", autoFeed));
        e.seen[autoFeed] = "g0";
        refreshShow(q, feedXml);
        compare(e._podDownloadKey, "g1");
        e.handleExec(": POD_URL;", "__POD_URL_OK__");
        e.handleExec(": POD_DL;", "__POD_FAIL__", "curl: (28) Timed out");
        compare(e._podDownloadKey, "");
        compare(Object.keys(e.downloads).length, 0);
        return q;
    }

    function test_the_next_refresh_retries_with_the_current_address_once() {
        var q = failedAutoDownload();
        var e = q.e;
        e.seen = {};
        e.loadSeen();
        refreshShow(q, feedXml.replace("e1.mp3", "new.mp3"));
        compare(e._podDownloadKey, "g1");
        verify(tc.execLog[tc.execLog.length - 1].includes("new.mp3"));
        compare(tc.notified.filter(n => n.startsWith("New podcast episodes")).length, 1);
        e.handleExec(": POD_URL;", "__POD_URL_OK__");
        e.handleExec(": POD_DL;", "__POD_FAIL__", "curl: (28) Timed out");
        verify(tc.notified.some(n => n.startsWith("Episode download failed") && n.includes("Ep 1")));
        refreshShow(q, feedXml);
        compare(e._podDownloadKey, "");
        e.destroy();
    }

    function test_a_retry_waits_for_a_readable_feed_and_follows_a_new_arrival() {
        var q = failedAutoDownload();
        var e = q.e;
        refreshShow(q, "");
        compare(e._podDownloadKey, "");
        var extra = '<item><title>Ep 2</title><guid>g2</guid>'
            + '<enclosure url="https://cdn.example/e2.mp3" type="audio/mpeg"/></item>';
        refreshShow(q, feedXml.replace("<item>", extra + "<item>"));
        compare(e._podDownloadKey, "g2");
        e.handleExec(": POD_URL;", "__POD_URL_OK__");
        e.handleExec(": POD_DL;", "__POD_OK__");
        compare(e._podDownloadKey, "g1");
        e.handleExec(": POD_URL;", "__POD_URL_OK__");
        e.handleExec(": POD_DL;", "__POD_OK__");
        compare(Object.keys(e.downloads).length, 2);
        e.destroy();
    }

    function test_a_retry_respects_a_played_mark_and_the_download_switch() {
        for (var option of ["heard", "disabled"]) {
            var q = failedAutoDownload();
            if (option === "heard") q.e.markEpisodePlayed("g1", autoFeed);
            else q.e.cfg.podcastAutoDownload = false;
            refreshShow(q, feedXml);
            compare(q.e._podDownloadKey, "");
            q.e.destroy();
        }
    }

    function test_a_failed_retry_staging_the_address_also_notifies() {
        var q = failedAutoDownload();
        refreshShow(q, feedXml);
        q.e.handleExec(": POD_URL;", "__POD_URL_FAIL__");
        verify(tc.notified.some(n => n.startsWith("Episode download failed") && n.includes("Ep 1")));
        compare(q.e._podDownloadKey, "");
        q.e.destroy();
    }

    function test_a_saved_episode_stays_saved_when_its_title_changes_before_a_retry() {
        var q = failedAutoDownload();
        var e = q.e;
        e.podcastEpisodesFor = autoFeed;
        e.downloadEpisode("Ep 1", "https://cdn.example/e1.mp3", "g1");
        e.handleExec(": POD_URL;", "__POD_URL_OK__");
        e.handleExec(": POD_DL;", "__POD_OK__");
        refreshShow(q, feedXml.replace("Ep 1", "Introduction"));
        compare(e._podDownloadKey, "");
        e.destroy();
    }

    function test_a_show_waits_until_the_next_refresh_if_the_download_queue_is_full() {
        var q = quietEngine();
        var e = q.e;
        e.cfg.podcastAutoDownload = true;
        e.app._podUrlFile = "/run/x/url";
        verify(e.addPodcastSub("Show", "", "", autoFeed));
        e.seen[autoFeed] = "g0";
        for (var i = 0; i < 21; i++)
            e.downloadEpisode("Busy", "https://cdn.example/other.mp3", "busy" + i);
        refreshShow(q, feedXml);
        compare(e._podDlQueue.length, 20);
        for (var j = 0; j < 21; j++)
            e.handleExec(": POD_URL;", "__POD_URL_FAIL__");
        compare(e._podDownloadKey, "");
        refreshShow(q, feedXml);
        compare(e._podDownloadKey, "g1");
        e.destroy();
    }

    // ── A metered connection ─────────────────────────────────────────────

    function subscribedShow() {
        var q = quietEngine();
        q.e.cfg.podcastAutoDownload = true;
        q.e.app._podUrlFile = "/run/x/url";
        verify(q.e.addPodcastSub("Show", "", "", autoFeed));
        q.e.seen[autoFeed] = "g0";
        return q;
    }

    function twoEpisodes() {
        var second = '<item><title>Ep 2</title><guid>g2</guid>'
            + '<enclosure url="https://cdn.example/e2.mp3" type="audio/mpeg"/></item>';
        return feedXml.replace("<item>", second + "<item>");
    }

    function finishDownload(e) {
        e.handleExec(": POD_URL;", "__POD_URL_OK__");
        e.handleExec(": POD_DL;", "__POD_OK__");
    }

    function test_a_metered_line_fetches_no_episode_until_it_is_an_ordinary_one_again() {
        var q = subscribedShow(), e = q.e;
        e.metered = true;
        refreshShow(q, feedXml);
        compare(e._podDownloadKey, "");
        compare(tc.execLog.filter(c => c.startsWith(": POD_URL;")).length, 0);
        compare(tc.notified.join(), "New podcast episodes|Show");
        // Held over a restart.
        e.seen = {};
        e.loadSeen();
        refreshShow(q, feedXml);
        compare(e._podDownloadKey, "");
        e.metered = false;
        refreshShow(q, feedXml);
        compare(e._podDownloadKey, "g1");
        // An episode held back earns its one retry like any arrival.
        e.handleExec(": POD_URL;", "__POD_URL_OK__");
        e.handleExec(": POD_DL;", "__POD_FAIL__", "curl: (28) Timed out");
        compare(tc.notified.filter(n => n.startsWith("Episode download failed")).length, 0);
        refreshShow(q, feedXml);
        compare(e._podDownloadKey, "g1");
        finishDownload(e);
        refreshShow(q, feedXml);
        compare(e._podDownloadKey, "");
        e.destroy();
    }

    function test_a_queued_episode_waits_when_the_line_turns_metered() {
        var q = subscribedShow(), e = q.e;
        refreshShow(q, twoEpisodes());
        compare(e._podDownloadKey, "g2");
        compare(e._podDlQueue.length, 1);
        e.metered = true;
        finishDownload(e);
        compare(e._podDownloadKey, "");
        compare(e._podDlQueue.length, 0);
        e.metered = false;
        refreshShow(q, twoEpisodes());
        compare(e._podDownloadKey, "g1");
        e.destroy();
    }

    function test_the_listeners_click_downloads_on_a_metered_line() {
        var q = subscribedShow(), e = q.e;
        e.metered = true;
        e.podcastEpisodesFor = autoFeed;
        e.downloadEpisode("Ep 1", "https://cdn.example/e1.mp3", "g1");
        compare(e._podDownloadKey, "g1");
        e.destroy();
    }

    function test_a_click_on_a_waiting_episode_takes_it_past_the_metered_line() {
        var q = subscribedShow(), e = q.e;
        refreshShow(q, twoEpisodes());
        compare(e._podDownloadKey, "g2");
        e.metered = true;
        e.podcastEpisodesFor = autoFeed;
        e.downloadEpisode("Ep 1", "https://cdn.example/e1.mp3", "g1");
        finishDownload(e);
        compare(e._podDownloadKey, "g1");
        finishDownload(e);
        compare(Object.keys(e.downloads).length, 2);
        compare(tc.notified.filter(n => n.startsWith("Episode downloaded")).length, 1);
        e.destroy();
    }

    // ── A refresh that runs into trouble ─────────────────────────────────

    function twoShowsDue() {
        var q = quietEngine(), e = q.e;
        ["one", "two"].forEach(function(name) {
            var feed = "https://feeds.example/" + name + ".rss";
            verify(e.addPodcastSub(name, "", "", feed));
            e.seen[feed] = "g0";
        });
        e.cfg.podcastLastRefresh = "0";
        return q;
    }

    // The shell's event loop swallows what a handler throws, and the refresh
    // is then only as far as it came.
    function swallow(f) {
        try { f(); } catch (e) {}
    }

    function answerTheAsked(q) {
        swallow(function() { q.req.step(4, feedXml, q.req.opened[q.req.opened.length - 1].substring(4)); });
    }

    function refreshGoesOn(q) {
        compare(q.req.opened.length, 2);
        answerTheAsked(q);
        verify(!q.e._podRefreshBusy);
        q.e.cfg.podcastLastRefresh = "0";
        q.e._podRefreshMaybe();
        compare(q.req.opened.length, 3);
        q.e.destroy();
    }

    function test_an_answer_that_cannot_be_handled_does_not_hold_up_the_refresh() {
        var q = twoShowsDue(), calls = 0;
        q.e.app._sanitizeDeviceName = function(s) {
            if (calls++ === 0) throw new Error("broken answer");
            return s;
        };
        q.e._podRefreshMaybe();
        answerTheAsked(q);
        // What could not be handled is still news the next time.
        compare(q.e.seen[q.req.opened[0].substring(4)], "g0");
        refreshGoesOn(q);
    }

    function test_an_answer_that_cannot_be_read_does_not_hold_up_the_refresh() {
        var q = twoShowsDue(), reads = 0;
        Object.defineProperty(q.req, "responseText", {
            configurable: true,
            get: function() { if (reads++ === 0) throw new Error("unreadable"); return tc.feedXml; },
            set: function() {}
        });
        q.e._podRefreshMaybe();
        answerTheAsked(q);
        refreshGoesOn(q);
    }

    function test_a_request_that_cannot_be_made_does_not_hold_up_the_refresh() {
        var q = twoShowsDue(), calls = 0, open = q.req.open;
        q.req.open = function(m, u) {
            if (calls++ === 0) throw new Error("no request");
            open(m, u);
        };
        swallow(function() { q.e._podRefreshMaybe(); });
        compare(q.req.opened.length, 1);
        answerTheAsked(q);
        verify(!q.e._podRefreshBusy);
        q.e.destroy();
    }

    // ── Opening a show claims its old marks ───────────────────────────────

    readonly property string showFeed: "https://feeds.example/show.rss"

    function itemsFor(guids) {
        return '<rss><channel><title>Show</title>' + guids.map(g =>
            '<item><title>' + g + '</title><guid>' + g + '</guid>'
            + '<enclosure url="https://cdn.example/' + g + '.mp3" type="audio/mpeg"/></item>').join("")
            + '</channel></rss>'
    }

    function openShow(q, guids) {
        q.e.addPodcastSub("Show", "", "", showFeed)
        q.e.loadPodcastFeed(showFeed, "Show", "")
        q.req.step(XMLHttpRequest.DONE, itemsFor(guids || ["g2", "g1"]))
    }

    // What 46 left behind: a heard episode and a half-heard one, set aside.
    function engineWithSetAside() {
        var q = quietEngine()
        q.e.cfg.podcastPlayed = JSON.stringify({ "\u001f?g1": { at: 100 } })
        q.e.cfg.podcastPositions = JSON.stringify({ "\u001f?g2": { sec: 30, dur: 100, at: 90 } })
        q.e._loadPodPlayed()
        q.e._loadPodPositions()
        return q
    }

    function test_opening_a_show_claims_what_was_set_aside_at_the_upgrade() {
        var q = engineWithSetAside(), e = q.e, atFirstRow = []
        var revs = [e._podPlayedRev, e._podPosRev]
        // The list filters itself as rows arrive, so the marks must be there first.
        e.episodesModel.countChanged.connect(function() {
            if (e.episodesModel.count === 1) atFirstRow.push(e.episodeState("g1", showFeed))
        })
        openShow(q)
        compare(e.episodesModel.count, 2)
        verify(e.isEpisodePlayed("g1", showFeed))
        compare(e.podcastPositionSec("g2", showFeed), 30)
        compare(atFirstRow.join(), "played")
        verify(e._podPlayedRev > revs[0])
        verify(e._podPosRev > revs[1])
        e._loadPodPlayed()
        e._loadPodPositions()
        verify(e.isEpisodePlayed("g1", showFeed))
        compare(e.podcastPositionSec("g2", showFeed), 30)
        e.destroy()
    }

    function test_claimed_history_is_filed_in_new_tables() {
        var q = engineWithSetAside(), e = q.e
        var positions = e._podPositions, played = e._podPlayed
        openShow(q)
        verify(e.isEpisodePlayed("g1", showFeed))
        compare(e.podcastPositionSec("g2", showFeed), 30)
        verify(positions["\u001f?g2"] !== undefined)
        verify(played["\u001f?g1"] !== undefined)
        compare(e._podPositions["\u001f?g2"], undefined)
        compare(e._podPlayed["\u001f?g1"], undefined)
        e.destroy()
    }

    function test_a_listener_from_before_the_show_was_stored_gets_the_marks_back() {
        var q = quietEngine(), e = q.e
        e.cfg.podcastPlayed = '{"g1":11}'
        e.cfg.podcastPositions = '{"g2":{"sec":30,"dur":100,"at":90}}'
        e._loadPodPlayed()
        e._loadPodPositions()
        e.restoreEpisodeHistory()
        verify(!e.isEpisodePlayed("g1", showFeed))
        openShow(q)
        verify(e.isEpisodePlayed("g1", showFeed))
        compare(e.podcastPositionSec("g2", showFeed), 30)
        e.destroy()
    }

    function test_opening_a_show_writes_only_what_it_changed() {
        var q = quietEngine(), e = q.e
        var played = '{"\\u001f?zz":{"at":1}  }', positions = '{"\\u001f?g2":{"sec":3}  }'
        e.cfg.podcastPlayed = played
        e.cfg.podcastPositions = '{ }'
        e._loadPodPlayed()
        e._loadPodPositions()
        openShow(q)
        compare(e.cfg.podcastPlayed, played)
        compare(e.cfg.podcastPositions, '{ }')
        e.cfg.podcastPositions = positions
        e._loadPodPositions()
        openShow(q)
        compare(e.cfg.podcastPlayed, played)
        verify(e.cfg.podcastPositions !== positions)
        e.cfg.podcastPlayed = '{"\\u001f?g1":{"at":1}}'
        e.cfg.podcastPositions = '{ }'
        e._loadPodPlayed()
        e._loadPodPositions()
        openShow(q)
        compare(e.cfg.podcastPositions, '{ }')
        verify(e.isEpisodePlayed("g1", showFeed))
        e.destroy()
    }

    // The saved address answers with `status` and the directory names showFeed
    // as the show's home now.
    function openThroughRescue(q, status) {
        q.e.addPodcastSub("Show", "", "", "https://old.example/rss")
        q.req.status = status
        q.e.loadPodcastFeed("https://old.example/rss", "Show", "")
        q.req.step(XMLHttpRequest.DONE, "<html></html>")
        q.req.step(XMLHttpRequest.DONE,
                   JSON.stringify({ results: [{ collectionName: "Show", feedUrl: showFeed }] }))
        q.req.status = 200
        q.req.step(XMLHttpRequest.DONE, itemsFor(["g2", "g1"]))
        compare(q.e.episodesModel.count, 2)
    }

    // A rescued address may serve one view and nothing is saved for it, so
    // nothing old is filed under it either, from the player card included.
    function test_an_address_used_for_one_view_claims_nothing() {
        var q = engineWithSetAside(), e = q.e
        openThroughRescue(q, 403)
        verify(!e.isEpisodePlayed("g1", showFeed))
        e.loadPodcastFeed(showFeed, "Show", "")
        q.req.step(XMLHttpRequest.DONE, itemsFor(["g2", "g1"]))
        verify(!e.isEpisodePlayed("g1", showFeed))
        compare(e.podcastPositionSec("g2", showFeed), 0)
        verify(e._podPlayed["\u001f?g1"] !== undefined)
        e.destroy()
    }

    // Directories list one show under several addresses, with the same episode IDs.
    function test_another_address_of_a_subscribed_show_claims_nothing() {
        var q = engineWithSetAside(), e = q.e
        e.addPodcastSub("Show", "", "", showFeed)
        e.loadPodcastFeed("https://twin.example/rss", "Show", "")
        q.req.step(XMLHttpRequest.DONE, itemsFor(["g2", "g1"]))
        verify(!e.isEpisodePlayed("g1", "https://twin.example/rss"))
        openShow(q)
        verify(e.isEpisodePlayed("g1", showFeed))
        compare(e.podcastPositionSec("g2", showFeed), 30)
        e.destroy()
    }

    function test_a_show_that_moved_for_good_claims_at_its_new_address() {
        var q = engineWithSetAside(), e = q.e
        openThroughRescue(q, 410)
        verify(e.isEpisodePlayed("g1", showFeed))
        compare(e.podcastPositionSec("g2", showFeed), 30)
        e.destroy()
    }

    function test_a_mark_another_known_show_answers_to_stays_set_aside() {
        var other = "https://other.example/rss"
        var names = ["downloaded", "queued", "seen", "filed", "searched", "waiting", "loading", "playing", "free"]
        var q = quietEngine(), e = q.e, marks = {}
        for (var n of names) marks["\u001f?" + n] = { at: 1 }
        marks[PL.historyKey("filed", other)] = { at: 1 }
        e.cfg.podcastPlayed = JSON.stringify(marks)
        e._loadPodPlayed()
        e.downloads = { "d.mp3": { key: "downloaded", feed: other, at: 1 } }
        e._podUpNext = [{ key: "queued", feed: other }]
        var seen = {}
        seen[other] = "seen"
        e.seen = seen
        e.epSearchModel.append({ "title": "t", "url": "https://x.example/s.mp3", "guid": "searched", "feed": other })
        e._podDlQueue = [{ url: "https://x.example/w.mp3", guid: "waiting", feed: other }]
        e._podDownloadMeta = { key: "loading", feed: other }
        e._podPlayingKey = "playing"
        e._currentEpisodeFeed = other
        openShow(q, names)
        for (var k of names) {
            compare(e.isEpisodePlayed(k, showFeed), k === "free", k)
            compare(e._podPlayed["\u001f?" + k] !== undefined, k !== "free", k)
        }
        e.destroy()
    }

    // A claimed mark is a guess about which show was heard, and a guess never
    // gets a file deleted. The same file goes once the episode is heard.
    function test_a_claimed_mark_never_lets_the_cleanup_take_a_file() {
        var q = engineWithSetAside(), e = q.e
        e.cfg.podcastAutoClean = true
        e.app._podPlayingUrl = ""
        e.downloads = { "one.mp3": { key: "g1", feed: showFeed, at: 1 },
                        "newer.mp3": { key: "g9", feed: showFeed, at: 2 } }
        openShow(q)
        verify(e.isEpisodePlayed("g1", showFeed))
        e._podRefreshOkCount = 1
        e._podRefreshFinish()
        verify(!execLog.some(c => c.indexOf(": POD_RM") === 0))
        e.markEpisodesPlayed(["g1"], showFeed)
        e._podRefreshOkCount = 1
        e._podRefreshFinish()
        verify(execLog.some(c => c.indexOf(": POD_RM") === 0))
        e.destroy()
    }
}
