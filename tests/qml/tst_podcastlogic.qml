// SPDX-FileCopyrightText: 2026 Egon Greenberg
// SPDX-License-Identifier: LGPL-2.0-or-later
// The podcast feed parser against the wild: CDATA soup, entity salad,
// hostile enclosure URLs, three duration spellings and filenames that
// try to be shell commands. A feed is untrusted input end to end.
import QtQuick
import QtTest

import "../../package/contents/ui/PodcastLogic.js" as PL

TestCase {
    name: "PodcastLogic"

    readonly property string realisticFeed: '<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:itunes="http://www.itunes.com/dtds/podcast-1.0.dtd">
<channel>
  <title><![CDATA[Ajalugu &amp; T&#228;na]]></title>
  <item>
    <title><![CDATA[Episode 12 — R&amp;D lugu]]></title>
    <guid isPermaLink="false">ep-12-guid</guid>
    <pubDate>Mon, 13 Jul 2026 06:00:00 GMT</pubDate>
    <itunes:duration>1:02:03</itunes:duration>
    <enclosure type="audio/mpeg" length="55123456" url="https://cdn.example.com/ep12.mp3?tk=1"/>
  </item>
  <item>
    <title>Plain title</title>
    <enclosure url=\'https://cdn.example.com/ep11.m4a\' type=\'audio/x-m4a\' length=\'1\'/>
    <itunes:duration>62:03</itunes:duration>
  </item>
  <item>
    <title>Video bonus — must be skipped</title>
    <enclosure url="https://cdn.example.com/bonus.mp4" type="video/mp4"/>
  </item>
  <item>
    <title>LAN honeypot — must be skipped</title>
    <enclosure url="http://192.168.1.10/steal.mp3" type="audio/mpeg"/>
  </item>
  <item>
    <title>No enclosure — not an episode</title>
  </item>
  <item>
    <duration>45</duration>
    <enclosure url="https://cdn.example.com/untitled.ogg" type="audio/ogg"/>
  </item>
</channel>
</rss>'

    function test_realistic_feed_parses_the_survivors() {
        var f = PL.parseFeed(realisticFeed, 50)
        verify(f.ok)
        compare(f.title, "Ajalugu & Täna")
        compare(f.episodes.length, 3)

        compare(f.episodes[0].title, "Episode 12 — R&D lugu")
        compare(f.episodes[0].guid, "ep-12-guid")
        compare(f.episodes[0].url, "https://cdn.example.com/ep12.mp3?tk=1")
        compare(f.episodes[0].durationSec, 3723)
        compare(f.episodes[0].sizeBytes, 55123456)
        verify(f.episodes[0].pubMs > 0)

        // Single-quoted attributes in any order parse the same.
        compare(f.episodes[1].url, "https://cdn.example.com/ep11.m4a")
        compare(f.episodes[1].durationSec, 3723)

        // Untitled episode: title stays "" (the delegate names it), the guid
        // stays EMPTY because the feed gave none, namespaceless duration
        // matches. This line used to expect the enclosure URL here — that
        // substitution is what made every feed look guid-bearing, so the
        // rotating-token road could never be recognised.
        compare(f.episodes[2].title, "")
        compare(f.episodes[2].guid, "")
        compare(PL.episodeKey(f.episodes[2].guid, f.episodes[2].url),
                "https://cdn.example.com/untitled.ogg",
                "the stored identity is unchanged: episodeKey still falls back")
        compare(f.episodes[2].durationSec, 45)
    }

    function test_the_channel_title_cannot_be_shadowed_by_an_episode() {
        var f = PL.parseFeed('<rss><channel><item><title>EP</title>'
            + '<enclosure url="https://x.example/a.mp3"/></item>'
            + '<title>Late Channel</title></channel></rss>', 10)
        // Title taken from before the first item only — here there is none.
        compare(f.title, "")
        compare(f.episodes[0].title, "EP")
    }

    function test_channel_image_itunes_and_rss_and_gated() {
        // itunes:image href (self-closing) — the common case.
        var a = PL.parseFeed('<rss><channel><title>T</title>'
            + '<itunes:image href="https://cdn.example.com/show.jpg"/>'
            + '<item><title>E</title><enclosure url="https://x.example/a.mp3"/></item>'
            + '</channel></rss>', 10)
        compare(a.image, "https://cdn.example.com/show.jpg")

        // Plain RSS <image><url> — used when there is no itunes:image.
        var b = PL.parseFeed('<rss><channel><title>T</title>'
            + '<image><url>https://cdn.example.com/rss.png</url><title>T</title></image>'
            + '<item><title>E</title><enclosure url="https://x.example/a.mp3"/></item>'
            + '</channel></rss>', 10)
        compare(b.image, "https://cdn.example.com/rss.png")

        // A private/LAN image URL is rejected like any other fetched URL.
        var c = PL.parseFeed('<rss><channel><title>T</title>'
            + '<itunes:image href="http://192.168.1.5/logo.png"/>'
            + '<item><title>E</title><enclosure url="https://x.example/a.mp3"/></item>'
            + '</channel></rss>', 10)
        compare(c.image, "")

        // XML-escaped hrefs decode exactly once — &amp; in a legal
        // attribute must reach the fetcher as a bare &.
        var e = PL.parseFeed('<rss><channel><title>T</title>'
            + '<itunes:image href="https://cdn.example.com/a.jpg?x=1&amp;y=2"/>'
            + '<item><title>E</title>'
            + '<itunes:image href="https://x.example/ep.jpg?a=1&amp;b=2"/>'
            + '<enclosure url="https://x.example/a.mp3"/></item>'
            + '</channel></rss>', 10)
        compare(e.image, "https://cdn.example.com/a.jpg?x=1&y=2")
        compare(e.episodes[0].image, "https://x.example/ep.jpg?a=1&b=2")

        // The channel image comes from BEFORE the first item — an episode's
        // own itunes:image can never masquerade as the show cover.
        var d = PL.parseFeed('<rss><channel><title>T</title>'
            + '<item><title>E</title><itunes:image href="https://x.example/ep.jpg"/>'
            + '<enclosure url="https://x.example/a.mp3"/></item>'
            + '</channel></rss>', 10)
        compare(d.image, "")
        // ...but the episode still keeps its own art.
        compare(d.episodes[0].image, "https://x.example/ep.jpg")
    }

    function test_not_a_feed_says_so() {
        verify(!PL.parseFeed("<html><body><h1>404</h1></body></html>", 10).ok)
        verify(!PL.parseFeed('{"error": "nope"}', 10).ok)
        verify(!PL.parseFeed("", 10).ok)
        // A real but empty feed IS a feed — the UI says "no episodes",
        // not "this is not a podcast".
        verify(PL.parseFeed("<rss><channel><title>T</title></channel></rss>", 10).ok)
    }

    function test_the_item_cap_holds() {
        var xml = "<rss><channel>"
        for (var i = 0; i < 80; i++)
            xml += '<item><title>E' + i + '</title>'
                 + '<enclosure url="https://x.example/' + i + '.mp3"/></item>'
        xml += "</channel></rss>"
        compare(PL.parseFeed(xml, 50).episodes.length, 50)
    }

    function test_duration_wears_three_coats() {
        compare(PL.parseDuration("45"), 45)
        compare(PL.parseDuration("62:03"), 3723)
        compare(PL.parseDuration("1:02:03"), 3723)
        compare(PL.parseDuration("00:00"), 0)
        compare(PL.parseDuration(""), -1)
        compare(PL.parseDuration("about an hour"), -1)
        compare(PL.parseDuration("1:2:3:4"), -1)
    }

    function test_entities_decode_once_and_only_once() {
        compare(PL.decodeEntities("R&amp;B &lt;live&gt; &#x2013; &#228;"), "R&B <live> – ä")
        // Double-encoded text must NOT over-decode: &amp;lt; is the TEXT
        // "&lt;", not a "<".
        compare(PL.decodeEntities("&amp;lt;script&amp;gt;"), "&lt;script&gt;")
        compare(PL.decodeEntities("&#0;&#xFFFFFFFF;x"), "x")
    }

    // ── a dead feed and the directory's idea of where the show went ───────

    function hit(name, feed) {
        return { collectionName: name, feedUrl: feed }
    }

    function test_a_title_shared_by_three_shows_heals_nothing() {
        // What iTunes answers for "Tech Talk": three shows of exactly that
        // name, three feeds. The first one used to be taken.
        var res = [hit("Tech Talk", "https://one.example/rss"),
                   hit("tech talk", "https://two.example/rss"),
                   hit("TECH  TALK", "https://three.example/feed")]
        compare(PL.pickHealedFeed(res, "Tech Talk", "https://dead.example/rss"), "")
        // Two are already one too many.
        compare(PL.pickHealedFeed(res.slice(0, 2), "Tech Talk", "https://dead.example/rss"), "")
    }

    function test_one_exact_match_heals() {
        var res = [hit("Tech Talk Daily", "https://daily.example/rss"),
                   hit("Tech Talk", "https://new.example/rss"),
                   hit("Talk Tech", "https://other.example/rss")]
        compare(PL.pickHealedFeed(res, "Tech Talk", "https://dead.example/rss"),
                "https://new.example/rss")
        // Case and spacing are not part of a name.
        compare(PL.pickHealedFeed(res, "  tech   TALK ", "https://dead.example/rss"),
                "https://new.example/rss")
        compare(PL.pickHealedFeed([hit(" Tech  Talk ", " https://new.example/rss ")],
                                  "Tech Talk", "https://dead.example/rss"),
                "https://new.example/rss")
        // One show listed twice, under two spellings of one address, is one show.
        compare(PL.pickHealedFeed([hit("Tech Talk", "https://new.example/rss"),
                                   hit("Tech Talk", "http://NEW.example:80/rss/")],
                                  "Tech Talk", "https://dead.example/rss"),
                "https://new.example/rss")
    }

    function test_a_name_that_only_resembles_the_title_heals_nothing() {
        var res = [hit("Tech Talk Daily", "https://daily.example/rss"),
                   hit("The Tech Talk", "https://the.example/rss")]
        compare(PL.pickHealedFeed(res, "Tech Talk", "https://dead.example/rss"), "")
    }

    function test_the_dead_feed_itself_is_never_the_answer() {
        var dead = "https://dead.example/rss"
        compare(PL.pickHealedFeed([hit("Tech Talk", dead)], "Tech Talk", dead), "")
        compare(PL.pickHealedFeed([hit("Tech Talk", "http://DEAD.example:80/rss/")], "Tech Talk", dead), "")
        // The directory still has the show where it was, so it knows of no
        // move. The other "Tech Talk" is somebody else's.
        compare(PL.pickHealedFeed([hit("Tech Talk", dead), hit("Tech Talk", "https://two.example/rss")],
                                  "Tech Talk", dead), "")
        compare(PL.pickHealedFeed([hit("Tech Talk", "https://two.example/rss"), hit("Tech Talk", dead)],
                                  "Tech Talk", dead), "")
        // Also when the show has since been renamed there.
        compare(PL.pickHealedFeed([hit("Tech Talk Weekly", dead), hit("Tech Talk", "https://two.example/rss")],
                                  "Tech Talk", dead), "")
    }

    function test_results_without_a_usable_feed_are_passed_over() {
        var dead = "https://dead.example/rss"
        var res = [{ collectionName: "Tech Talk" },
                   hit("Tech Talk", ""),
                   hit("Tech Talk", "http://192.168.1.5/rss"),
                   hit("Tech Talk", "file:///etc/passwd"),
                   hit("Tech Talk", "https://new.example/rss")]
        compare(PL.pickHealedFeed(res, "Tech Talk", dead), "https://new.example/rss")
        compare(PL.pickHealedFeed(res.slice(0, 4), "Tech Talk", dead), "")
    }

    function test_an_answer_that_is_no_list_heals_nothing() {
        var dead = "https://dead.example/rss"
        compare(PL.pickHealedFeed(null, "Tech Talk", dead), "")
        compare(PL.pickHealedFeed(undefined, "Tech Talk", dead), "")
        compare(PL.pickHealedFeed("Tech Talk", "Tech Talk", dead), "")
        compare(PL.pickHealedFeed({ collectionName: "Tech Talk", feedUrl: "https://new.example/rss" },
                                  "Tech Talk", dead), "")
        compare(PL.pickHealedFeed(42, "Tech Talk", dead), "")
        compare(PL.pickHealedFeed([], "Tech Talk", dead), "")
        compare(PL.pickHealedFeed([null, 7, "x", {}, []], "Tech Talk", dead), "")
        // Junk around the one good row does not hide it.
        compare(PL.pickHealedFeed([null, 7, hit("Tech Talk", "https://new.example/rss"), "x"],
                                  "Tech Talk", dead), "https://new.example/rss")
        // No title asks for nothing, even from a result with no name.
        compare(PL.pickHealedFeed([hit("", "https://new.example/rss")], "", dead), "")
        compare(PL.pickHealedFeed([hit("", "https://new.example/rss")], "   ", dead), "")
        compare(PL.pickHealedFeed([hit(undefined, "https://new.example/rss")], undefined, dead), "")
    }

    function test_a_long_answer_is_read_to_its_end() {
        var dead = "https://dead.example/rss"
        var res = []
        for (var i = 0; i < 1000; i++) res.push(hit("Tech Talk " + i, "https://n" + i + ".example/rss"))
        res.push(hit("Tech Talk", "https://new.example/rss"))
        compare(PL.pickHealedFeed(res, "Tech Talk", dead), "https://new.example/rss")
        // A namesake at the very end still makes it ambiguous.
        res.push(hit("Tech Talk", "https://late.example/rss"))
        compare(PL.pickHealedFeed(res, "Tech Talk", dead), "")
    }

    function test_only_gone_answers_move_a_subscription_for_good() {
        compare(PL.feedGoneForGood(404), true)
        compare(PL.feedGoneForGood(410), true)
        compare(PL.feedGoneForGood(403), false)
        compare(PL.feedGoneForGood(401), false)
        compare(PL.feedGoneForGood(400), false)
        compare(PL.feedGoneForGood(200), false)   // a web page where the feed was
        compare(PL.feedGoneForGood(0), false)
        compare(PL.feedGoneForGood(429), false)
        compare(PL.feedGoneForGood(500), false)
        compare(PL.feedGoneForGood(undefined), false)
        compare(PL.feedGoneForGood(NaN), false)
    }

    // ── which end of the feed is the new one ──────────────────────────────

    // Episode n of a show that publishes daily, starting 1 January 2026.
    // dated=false leaves the pubDate out.
    function feedItem(n, dated) {
        var d = new Date(Date.UTC(2026, 0, n, 8, 0, 0))
        var months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun",
                      "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
        var date = d.getUTCDate() + " " + months[d.getUTCMonth()] + " " + d.getUTCFullYear()
                   + " 08:00:00 GMT"
        return "<item><title>Ep " + n + "</title><guid>g" + n + "</guid>"
               + (dated === false ? "" : "<pubDate>" + date + "</pubDate>")
               + '<enclosure url="https://a.fm/' + n + '.mp3" type="audio/mpeg"/></item>'
    }

    function feedOf(items) {
        return "<rss><channel><title>Show</title>" + items.join("") + "</channel></rss>"
    }

    function titles(feed) {
        var out = []
        for (var i = 0; i < feed.episodes.length; i++) out.push(feed.episodes[i].title)
        return out
    }

    function test_a_feed_that_lists_oldest_first_shows_its_newest_episodes() {
        // Sixty episodes, the first in the file the oldest. The first fifty
        // in file order were Ep 1 to Ep 50, and Ep 51 to 60 never showed.
        var items = []
        for (var n = 1; n <= 60; n++) items.push(feedItem(n))
        var f = PL.parseFeed(feedOf(items), 50)
        compare(f.episodes.length, 50)
        compare(f.episodes[0].title, "Ep 60")
        compare(f.episodes[1].title, "Ep 59")
        compare(f.episodes[49].title, "Ep 11")
        // The row is whole, not only its title.
        compare(f.episodes[0].guid, "g60")
        compare(f.episodes[0].url, "https://a.fm/60.mp3")
        compare(f.episodes[0].pubMs, Date.UTC(2026, 0, 60, 8, 0, 0))
    }

    function test_a_short_oldest_first_feed_is_turned_round_too() {
        compare(titles(PL.parseFeed(feedOf([feedItem(1), feedItem(2), feedItem(3)]), 50)),
                ["Ep 3", "Ep 2", "Ep 1"])
        compare(titles(PL.parseFeed(feedOf([feedItem(1), feedItem(2)]), 50)), ["Ep 2", "Ep 1"])
        // Two episodes out on the same day do not break the run.
        compare(titles(PL.parseFeed(feedOf([feedItem(1), feedItem(2), feedItem(2), feedItem(4)]), 3)),
                ["Ep 4", "Ep 2", "Ep 2"])
        // Exactly as many as the cap.
        compare(titles(PL.parseFeed(feedOf([feedItem(1), feedItem(2), feedItem(3)]), 3)),
                ["Ep 3", "Ep 2", "Ep 1"])
    }

    function test_a_newest_first_feed_is_returned_as_it_is() {
        var items = []
        for (var n = 60; n >= 1; n--) items.push(feedItem(n))
        var f = PL.parseFeed(feedOf(items), 50)
        compare(f.episodes.length, 50)
        compare(f.episodes[0].title, "Ep 60")
        compare(f.episodes[49].title, "Ep 11")
        compare(titles(PL.parseFeed(feedOf([feedItem(3), feedItem(2), feedItem(1)]), 50)),
                ["Ep 3", "Ep 2", "Ep 1"])
    }

    function test_a_feed_whose_order_cannot_be_told_stays_in_file_order() {
        // One episode without a date, anywhere: nothing is turned.
        var items = []
        for (var n = 1; n <= 60; n++) items.push(feedItem(n, n !== 57))
        var f = PL.parseFeed(feedOf(items), 50)
        compare(f.episodes.length, 50)
        compare(f.episodes[0].title, "Ep 1")
        compare(f.episodes[49].title, "Ep 50")
        // No dates at all.
        compare(titles(PL.parseFeed(feedOf([feedItem(1, false), feedItem(2, false)]), 50)),
                ["Ep 1", "Ep 2"])
        // One out of place past the fiftieth is enough to leave it alone.
        items = []
        for (n = 1; n <= 60; n++) items.push(feedItem(n === 55 ? 3 : n))
        f = PL.parseFeed(feedOf(items), 50)
        compare(f.episodes[0].title, "Ep 1")
        compare(f.episodes[49].title, "Ep 50")
        // Neither up nor down.
        compare(titles(PL.parseFeed(feedOf([feedItem(2), feedItem(3), feedItem(1)]), 50)),
                ["Ep 2", "Ep 3", "Ep 1"])
        // All on one day: no end is newer.
        compare(titles(PL.parseFeed(feedOf([feedItem(5), feedItem(5), feedItem(5)]), 2)),
                ["Ep 5", "Ep 5"])
        compare(titles(PL.parseFeed(feedOf([feedItem(7)]), 50)), ["Ep 7"])
        compare(PL.parseFeed(feedOf([]), 50).episodes.length, 0)
    }

    function test_items_that_are_not_episodes_do_not_count_for_the_order() {
        // A trailer with no audio and a LAN address carry no date here.
        // They are not episodes, so they say nothing about the order.
        var noAudio = "<item><title>Trailer page</title></item>"
        var lan = '<item><title>LAN</title><enclosure url="http://192.168.1.10/x.mp3" type="audio/mpeg"/></item>'
        compare(titles(PL.parseFeed(feedOf([noAudio, feedItem(1), lan, feedItem(2), feedItem(3)]), 2)),
                ["Ep 3", "Ep 2"])
    }

    function test_a_very_long_oldest_first_feed_still_ends_with_its_newest() {
        var items = []
        for (var n = 1; n <= 5000; n++) items.push(feedItem(n))
        var f = PL.parseFeed(feedOf(items), 50)
        compare(f.episodes.length, 50)
        compare(f.episodes[0].title, "Ep 5000")
        compare(f.episodes[49].title, "Ep 4951")
    }

    // ── pubDate ───────────────────────────────────────────────────────────
    // 2026-11-03T08:00:00Z is 1793692800000; the other values are that
    // instant moved by the zone's offset (python3 datetime, not this code).

    function test_pubdate_reads_the_rfc_822_zone_names() {
        var at = "Tue, 03 Nov 2026 08:00:00 "
        compare(PL.parseRfc822(at + "UT"), 1793692800000)
        compare(PL.parseRfc822(at + "GMT"), 1793692800000)
        compare(PL.parseRfc822(at + "Z"), 1793692800000)
        compare(PL.parseRfc822(at + "EST"), 1793710800000)
        compare(PL.parseRfc822(at + "EDT"), 1793707200000)
        compare(PL.parseRfc822(at + "CST"), 1793714400000)
        compare(PL.parseRfc822(at + "CDT"), 1793710800000)
        compare(PL.parseRfc822(at + "MST"), 1793718000000)
        compare(PL.parseRfc822(at + "MDT"), 1793714400000)
        compare(PL.parseRfc822(at + "PST"), 1793721600000)
        compare(PL.parseRfc822(at + "PDT"), 1793718000000)
        compare(PL.parseRfc822(at + "pdt"), 1793718000000)
    }

    function test_pubdate_reads_numeric_offsets() {
        var at = "Tue, 03 Nov 2026 08:00:00 "
        compare(PL.parseRfc822(at + "+0000"), 1793692800000)
        compare(PL.parseRfc822(at + "+0200"), 1793685600000)
        compare(PL.parseRfc822(at + "-0800"), 1793721600000)
        compare(PL.parseRfc822(at + "+0530"), 1793673000000)
        compare(PL.parseRfc822(at + "+02:00"), 1793685600000)
        // No zone at all counts as UTC.
        compare(PL.parseRfc822("Tue, 03 Nov 2026 08:00:00"), 1793692800000)
    }

    function test_pubdate_does_not_depend_on_the_day_name() {
        compare(PL.parseRfc822("Tues, 03 Nov 2026 08:00:00 GMT"), 1793692800000)
        compare(PL.parseRfc822("Tuesday, 03 Nov 2026 08:00:00 GMT"), 1793692800000)
        // 3 November 2026 is a Tuesday; the date is what counts.
        compare(PL.parseRfc822("Mon, 03 Nov 2026 08:00:00 GMT"), 1793692800000)
        compare(PL.parseRfc822("03 Nov 2026 08:00:00 GMT"), 1793692800000)
        compare(PL.parseRfc822("tue, 03 nov 2026 08:00:00 gmt"), 1793692800000)
        compare(PL.parseRfc822("Tue,03 Nov 2026 08:00:00 GMT"), 1793692800000)
    }

    function test_pubdate_edges_of_the_format() {
        compare(PL.parseRfc822("Tue, 3 Nov 2026 08:00:00 GMT"), 1793692800000)
        compare(PL.parseRfc822("Tue, 03 Nov 2026 08:00 GMT"), 1793692800000)
        compare(PL.parseRfc822("Tue, 03 November 2026 08:00:00 GMT"), 1793692800000)
        // Two-digit years: RFC 2822 reads 00-49 as 20xx and 50-99 as 19xx.
        compare(PL.parseRfc822("Tue, 03 Nov 26 08:00:00 GMT"), 1793692800000)
        compare(PL.parseRfc822("Wed, 03 Nov 99 08:00:00 GMT"), 941616000000)
        // The zone can carry the date into the next year.
        compare(PL.parseRfc822("Thu, 31 Dec 2026 23:59:59 PST"), 1798790399000)
        compare(PL.parseRfc822("Tue, 29 Feb 2028 08:00:00 GMT"), 1835424000000)
        compare(PL.parseRfc822("  Tue,  03   Nov 2026\n08:00:00   GMT "), 1793692800000)
    }

    function test_pubdate_that_is_no_date_is_zero() {
        compare(PL.parseRfc822(""), 0)
        compare(PL.parseRfc822(null), 0)
        compare(PL.parseRfc822(undefined), 0)
        compare(PL.parseRfc822("garbage"), 0)
        compare(PL.parseRfc822("Tue, 31 Feb 2026 08:00:00 GMT"), 0)
        compare(PL.parseRfc822("Tue, 03 Foo 2026 08:00:00 GMT"), 0)
        compare(PL.parseRfc822("Tue, 03 Nov 2026 25:00:00 GMT"), 0)
        compare(PL.parseRfc822("Tue, 03 Nov 2026 08:61:00 GMT"), 0)
        compare(PL.parseRfc822("Tue, 00 Nov 2026 08:00:00 GMT"), 0)
    }

    function test_pubdate_of_any_length_answers() {
        // Nothing this long is a date.
        var junk = ""
        for (var i = 0; i < 5000; i++) junk += "x "
        compare(PL.parseRfc822("Tue, 03 Nov 2026 08:00:00 GMT " + junk), 0)
        // A megabyte of padding inside a date is still that date.
        var pad = new Array(1000001).join(" ")
        compare(PL.parseRfc822("Tue," + pad + "03 Nov 2026 08:00:00" + pad + "GMT"), 1793692800000)
    }

    function test_pubdate_in_another_shape_is_left_to_the_engine() {
        compare(PL.parseRfc822("2026-11-03T08:00:00Z"), 1793692800000)
        compare(PL.parseRfc822("2026-11-03T08:00:00+02:00"), 1793685600000)
    }

    function test_feed_episode_keeps_its_date_when_the_feed_names_its_zone() {
        var f = PL.parseFeed('<rss><channel><title>S</title><item><title>E</title>'
            + '<pubDate>Tue, 03 Nov 2026 08:00:00 PDT</pubDate>'
            + '<enclosure url="https://a.fm/e.mp3" type="audio/mpeg"/></item>'
            + '<item><title>F</title><pubDate>soon</pubDate>'
            + '<enclosure url="https://a.fm/f.mp3" type="audio/mpeg"/></item></channel></rss>', 50)
        compare(f.episodes.length, 2)
        compare(f.episodes[0].pubMs, 1793718000000)
        compare(f.episodes[1].pubMs, 0)
        // The feed at the top of this file, read as before.
        compare(PL.parseFeed(realisticFeed, 50).episodes[0].pubMs, 1783922400000)
    }

    function test_filenames_cannot_leave_the_folder_or_talk_to_the_shell() {
        compare(PL.safeFileName("../../etc/passwd", "ep"), "etc passwd")
        compare(PL.safeFileName("rm -rf `$(x)` '\"| ;", "ep"), "rm -rf (x) ;")
        compare(PL.safeFileName(".hidden", "ep"), "hidden")
        compare(PL.safeFileName("   ", "ep"), "ep")
        compare(PL.safeFileName("", ""), "episode")
        verify(PL.safeFileName(new Array(40).join("pikk pealkiri "), "ep").length <= 120)
    }

    function test_extension_is_whitelisted() {
        compare(PL.fileExt("https://x/e.MP3?a=1"), "mp3")
        compare(PL.fileExt("https://x/e.opus"), "opus")
        compare(PL.fileExt("https://x/e.php?f=x.exe"), "mp3")
        compare(PL.fileExt("https://x/audio"), "mp3")
    }

    function test_url_gate_refuses_every_wrong_road() {
        verify(PL.urlAllowed("https://feeds.example.com/show.rss"))
        verify(PL.urlAllowed("http://cdn.example.com/e.mp3"))
        verify(!PL.urlAllowed("ftp://example.com/e.mp3"))
        verify(!PL.urlAllowed("file:///etc/passwd"))
        verify(!PL.urlAllowed("http://127.0.0.1/e.mp3"))
        verify(!PL.urlAllowed("http://[::ffff:10.0.0.5]/e.mp3"))
        verify(!PL.urlAllowed("http://2130706433/e.mp3"))
        verify(!PL.urlAllowed(""))
    }

    function test_positions_prune_keeps_the_newest() {
        var map = {}
        for (var i = 0; i < 10; i++)
            map["k" + i] = { sec: i, dur: 100, at: i }
        var out = PL.prunePositions(map, 3)
        compare(Object.keys(out).length, 3)
        verify(out.k9 !== undefined)
        verify(out.k7 !== undefined)
        verify(out.k0 === undefined)
        // Under the cap nothing is touched.
        compare(Object.keys(PL.prunePositions(map, 50)).length, 10)
    }

    function test_podspeeds_prune_bounds_and_keeps_global() {
        var map = { "": 1.5 }
        for (var i = 0; i < 20; i++) map["feed" + i] = 1.25
        var out = PL.prunePodSpeeds(map, 5)
        // Capped to exactly the limit, global default always kept.
        compare(Object.keys(out).length, 5)
        compare(out[""], 1.5)
        // The most-recently-inserted feeds survive; the oldest are dropped.
        verify(out.feed19 !== undefined)
        verify(out.feed0 === undefined)
        // Under the cap the map is returned untouched.
        compare(Object.keys(PL.prunePodSpeeds({ "": 1, "a": 2 }, 300)).length, 2)
        // A corrupt (non-object) config never throws.
        compare(Object.keys(PL.prunePodSpeeds(null, 5)).length, 0)
        compare(Object.keys(PL.prunePodSpeeds([1, 2, 3], 5)).length, 0)
    }

    function test_silences_parse_only_closed_sane_pairs() {
        var log = "[silencedetect] silence_start: 12.5\n"
                + "[silencedetect] silence_end: 14.2 | silence_duration: 1.7\n"
                + "silence_start: 20.0\nsilence_end: 20.4\n"   // too short
                + "silence_end: 99.0\n"                        // end with no start
                + "silence_start: 30.0\nsilence_end: 33.0\n"
        var s = PL.parseSilences(log, 0.9)
        compare(s.length, 2)
        compare(s[0][0], 12.5); compare(s[0][1], 14.2)
        compare(s[1][0], 30.0)
        // hostile garbage never throws, never yields
        compare(PL.parseSilences("<html>lol</html>", 0.9).length, 0)
    }

    function test_silence_at_respects_pads() {
        var sil = [[10, 13]]
        verify(PL.silenceAt(sil, 11.0, 0.25) !== null)
        verify(PL.silenceAt(sil, 10.1, 0.25) === null)   // before entry pad
        verify(PL.silenceAt(sil, 12.9, 0.25) === null)   // inside exit pad
        verify(PL.silenceAt(null, 11.0, 0.25) === null)
    }

    function test_the_alarm_and_continuous_play_only_skip_episodes_heard_in_this_show() {
        var led = { "first": { feed: "F", key: "1", at: 1 },
                    "second": { feed: "F", key: "2", at: 2 } }
        var heard = {}
        heard[PL.historyKey("1", "G")] = 5
        heard[PL.historyKey("2", "F")] = 6
        compare(PL.nextUnplayed(led, "F", heard, ""), "first")
        compare(PL.newestForAlarm(led, "F", heard), "first")
        compare(PL.cleanCandidates(led, { "1": 10 }, Date.now(), 10, 3).length, 0)
    }

    function test_next_unplayed_plays_the_serial_forward() {
        var led = {
            "a.mp3": { key: "k1", feed: "F", at: 100 },
            "b.mp3": { key: "k2", feed: "F", at: 200 },
            "c.mp3": { key: "k3", feed: "F", at: 300 },
            "x.mp3": { key: "k9", feed: "OTHER", at: 50 }
        }
        var played = {}
        played[PL.historyKey("k1", "F")] = 1
        // oldest unplayed of the SAME show, never the one that just ended
        compare(PL.nextUnplayed(led, "F", played, "k2"), "c.mp3")
        compare(PL.nextUnplayed(led, "F", played, "k3"), "b.mp3")
        played[PL.historyKey("k2", "F")] = 1
        played[PL.historyKey("k3", "F")] = 1
        compare(PL.nextUnplayed(led, "F", played, ""), "")
    }

    function test_next_unplayed_passes_a_file_that_failed_to_play() {
        var led = {
            "a.mp3": { key: "k1", feed: "F", at: 100 },
            "b.mp3": { key: "k2", feed: "F", at: 200 }
        }
        var broken = {}
        broken[PL.historyKey("k1", "G")] = true     // another show's, same guid
        compare(PL.nextUnplayed(led, "F", {}, "", broken), "a.mp3")
        broken[PL.historyKey("k1", "F")] = true
        compare(PL.nextUnplayed(led, "F", {}, "", broken), "b.mp3")
        compare(PL.nextUnplayed(led, "F", {}, "k2", broken), "")
    }

    function test_alarm_prefers_unplayed_then_newest() {
        var led = {
            "old.mp3": { key: "k1", feed: "F", at: 100 },
            "new.mp3": { key: "k2", feed: "F", at: 200 }
        }
        compare(PL.newestForAlarm(led, "F", {}), "new.mp3")
        var heard = {}
        heard[PL.historyKey("k2", "F")] = 1
        compare(PL.newestForAlarm(led, "F", heard), "old.mp3")
        // everything heard -> newest anyway (re-listen beats a chime)
        heard[PL.historyKey("k1", "F")] = 1
        compare(PL.newestForAlarm(led, "F", heard), "new.mp3")
        compare(PL.newestForAlarm(led, "G", {}), "")
    }

    function test_cleanup_never_touches_the_unplayed() {
        var now = 1000 * 24 * 3600 * 1000
        var led = {}, played = {}
        // 12 downloads in one show, the 11 oldest played long ago
        for (var i = 0; i < 12; i++) {
            led["e" + i + ".mp3"] = { key: "k" + i, feed: "F", at: now - (12 - i) * 5 * 24 * 3600 * 1000 }
            if (i < 11) played[PL.historyKey("k" + i, "F")] = 1
        }
        var out = PL.cleanCandidates(led, played, now, 10, 3)
        // the unplayed newest survives every rule
        verify(out.indexOf("e11.mp3") === -1)
        // an old played one goes
        verify(out.indexOf("e0.mp3") !== -1)
        // fresh played stays under both rules
        var led2 = { "f.mp3": { key: "kf", feed: "F", at: now - 1000 } }
        played[PL.historyKey("kf", "F")] = 1
        compare(PL.cleanCandidates(led2, played, now, 10, 3).length, 0)
        // The newest file of a show is untouchable even when played and
        // ancient — the podcast alarm's re-listen fallback stands on it.
        var led3 = { "only.mp3": { key: "ko", feed: "W", at: now - 30 * 24 * 3600 * 1000 } }
        played[PL.historyKey("ko", "W")] = 1
        compare(PL.cleanCandidates(led3, played, now, 10, 3).length, 0)
    }

    function test_feed_key_sees_through_the_coats() {
        // http vs https, trailing slash, shouting host, default ports —
        // one show, one key, across every directory's spelling.
        var k = PL.feedKey("https://Feeds.Example.com/show/rss/")
        compare(PL.feedKey("http://feeds.example.com/show/rss"), k)
        compare(PL.feedKey("https://feeds.example.com:443/show/rss"), k)
        verify(PL.feedKey("https://feeds.example.com/other") !== k)
        // Garbage stays distinct, never throws.
        compare(PL.feedKey(""), "")
        compare(PL.feedKey("not a url"), "not a url")
    }

    function test_chapters_parse_the_probe_and_refuse_garbage() {
        var probe = JSON.stringify({ chapters: [
            { start_time: "0.000000", end_time: "10", tags: { title: "Intro" } },
            { start_time: "125.5", tags: { title: "  Teema\n  kaks\t " } },
            { start_time: "125.9", tags: { title: "duplikaat-sekund" } },
            { start_time: "-5", tags: { title: "negatiivne" } },
            { start_time: "abc", tags: { title: "praak" } }
        ]})
        var ch = PL.parseChapters(probe, 100)
        compare(ch.length, 2)
        compare(ch[0][0], 0); compare(ch[0][1], "Intro")
        compare(ch[1][0], 125); compare(ch[1][1], "Teema kaks")
        compare(PL.parseChapters("<html>ei ole json</html>", 100).length, 0)
        compare(PL.parseChapters("", 100).length, 0)
    }

    function test_up_next_keeps_the_newest_word() {
        var q = []
        q = PL.upNextAdd(q, { key: "a", title: "A" }, 3)
        q = PL.upNextAdd(q, { key: "b" }, 3)
        q = PL.upNextAdd(q, { key: "a" }, 3)          // dupe: no-op
        compare(q.length, 2)
        q = PL.upNextAdd(q, { key: "c" }, 3)
        q = PL.upNextAdd(q, { key: "d" }, 3)          // cap: oldest sheds
        compare(q.length, 3)
        compare(q[0].key, "b")
        compare(PL.upNextIndex(q, "d"), 2)
        compare(PL.upNextIndex(q, "a"), -1)
        compare(PL.upNextIndex(null, "x"), -1)
    }

    function test_prune_survives_a_corrupted_null_entry() {
        // A hand-edited config can hold {"key": null} — the comparator must
        // not throw the whole save away over it.
        var map = { good: { sec: 5, at: 9 } }
        map.bad = null
        map.odd = 7            // not an object either
        for (var i = 0; i < 4; i++) map["k" + i] = { sec: 1, at: i }
        var out = PL.prunePositions(map, 2)
        compare(Object.keys(out).length, 2)
        verify(out.good !== undefined)  // highest at survives
    }

    function test_episode_key_prefers_the_guid() {
        compare(PL.episodeKey("g1", "u1"), "g1")
        compare(PL.episodeKey("", "u1"), "u1")
    }

    // A feed that gives no <guid> must SAY so, because the seen-key road
    // asks. parseFeed used to substitute the url, and then nothing was ever
    // guid-less: the branch meant to catch a rotating address could not run,
    // and a token feed announced the same episode as new on every poll.
    // episodeKey still falls back to the url, so stored keys are unchanged —
    // that equivalence is asserted here so the compatibility cannot be lost.
    function test_a_feed_without_guids_says_so() {
        var withGuid = PL.parseFeed('<rss><channel><title>T</title>'
            + '<item><title>EP</title><guid>g-7</guid>'
            + '<enclosure url="http://x/a.mp3"/></item></channel></rss>', 50)
        compare(withGuid.episodes[0].guid, "g-7")

        var noGuid = PL.parseFeed('<rss><channel><title>T</title>'
            + '<item><title>EP</title>'
            + '<enclosure url="http://x/a.mp3?token=AAA"/></item></channel></rss>', 50)
        compare(noGuid.episodes[0].guid, "",
                "a guid-less episode must carry an empty guid, not the url")

        // Stored identities survive: the key is the url either way.
        compare(PL.episodeKey(noGuid.episodes[0].guid, noGuid.episodes[0].url),
                PL.episodeKey(noGuid.episodes[0].url, noGuid.episodes[0].url))
    }

    // The fallback identity for such a feed must not move when the address
    // does — that is the whole point of having one.
    function test_a_rotating_token_keeps_one_identity() {
        var a = PL.legacyEpisodeFileName("My Episode", "http://x/a.mp3?token=AAA")
        var b = PL.legacyEpisodeFileName("My Episode", "http://x/a.mp3?token=BBB")
        compare(a, b, "the legacy name must depend on the title, not the token")
        verify(a.indexOf("token") === -1)
    }

    // A faithful POSIX single-quote reader: outside quotes it stops at the
    // first shell metacharacter (so an escape break is caught as "the word
    // ended early"), inside quotes everything is literal until the closing
    // quote. Whatever it returns is what the shell would treat as ONE word.
    function _shReadWord(s) {
        var out = "", inq = false, i = 0
        while (i < s.length) {
            var c = s[i]
            if (inq) {
                if (c === "'") { inq = false; i++; continue }
                out += c; i++
            } else {
                if (c === "'") { inq = true; i++; continue }
                // An unquoted backslash escapes the next char literally —
                // this is the '\'' idiom's own mechanism, not a break.
                if (c === "\\" && i + 1 < s.length) { out += s[i + 1]; i += 2; continue }
                // Any other unquoted metacharacter => the word is over; a
                // correct escaper never lets one escape the quoting.
                if ("$`;|&<>(){}\n\t \"*?[]#~".indexOf(c) !== -1) break
                out += c; i++
            }
        }
        return { word: out, consumedAll: i >= s.length }
    }

    function test_shQuote_makes_every_hostile_url_one_inert_word() {
        var attacks = [
            "https://evil.example/x'$(touch /tmp/PWNED)'.mp3",
            "https://h/a';touch$IFS/tmp/pwned;'b.mp3",
            "https://h/`reboot`.mp3",
            "https://h/$(rm -rf ~).mp3",
            "https://h/a\"b|c&d.mp3",
            "plain-no-metachars",
            "'",
            "",
            "a'b'c'd"
        ]
        for (var k = 0; k < attacks.length; k++) {
            var q = PL.shQuote(attacks[k])
            var r = _shReadWord(q)
            // The shell consumes the ENTIRE quoted string as one word...
            verify(r.consumedAll)
            // ...and that word is exactly the original, byte for byte — no
            // metacharacter ever reached an unquoted position.
            compare(r.word, attacks[k])
        }
    }

    function test_shQuote_uses_the_four_char_posix_escape() {
        // The bug that shipped: "'\''" collapses to ''' and breaks out.
        // The correct value has the backslash — assert it literally.
        compare(PL.shQuote("a'b"), "'a'\\''b'")
        compare(PL.shQuote("plain"), "'plain'")
        compare(PL.shQuote(null), "''")
    }

    function test_size_reads_human() {
        compare(PL.fmtSize(0), "")
        compare(PL.fmtSize(512), "512 B")
        compare(PL.fmtSize(1536), "2 KB")            // 1.5 KB rounds
        compare(PL.fmtSize(5 * 1024 * 1024), "5 MB")
        compare(PL.fmtSize(55 * 1024 * 1024), "55 MB")
        compare(PL.fmtSize(1610612736), "1.5 GB")    // 1.5 GiB
    }

    function test_the_clock_reads_like_a_clock() {
        compare(PL.fmtTime(5), "0:05")
        compare(PL.fmtTime(65), "1:05")
        compare(PL.fmtTime(3723), "1:02:03")
        compare(PL.fmtTime(-3), "0:00")
    }

    function test_playback_rate_is_clamped_to_a_sane_band() {
        compare(PL.clampRate(1.5), 1.5)
        compare(PL.clampRate(0), 1.0)      // a frozen player is not a speed
        compare(PL.clampRate(-2), 1.0)     // nor a reversed one
        compare(PL.clampRate(99), 3.0)     // ceiling
        compare(PL.clampRate(0.1), 0.5)    // floor
        compare(PL.clampRate("abc"), 1.0)  // hand-edited garbage
        compare(PL.clampRate(undefined), 1.0)
    }

    function test_rate_cycles_through_the_ring_and_wraps() {
        compare(PL.nextRate(1.0), 1.25)
        compare(PL.nextRate(2.0), 0.8)     // wraps
        compare(PL.nextRate(0.8), 1.0)
        // An off-list rate snaps to the nearest step first.
        compare(PL.nextRate(1.3), 1.25)
        compare(PL.nextRate(1.6), 1.5)
    }

    function test_rate_reads_cleanly() {
        compare(PL.fmtRate(1.0), "1x")
        compare(PL.fmtRate(1.5), "1.5x")
        compare(PL.fmtRate(0.8), "0.8x")
        compare(PL.fmtRate(1.25), "1.25x")
    }

    function test_notes_become_safe_plain_text_with_links_inlined() {
        var html = "<p>Hello <b>world</b> &amp; welcome.</p>"
            + "<a href='https://ex.com/a'>the link</a> and "
            + "<a href=\"https://ex.com/bare\">https://ex.com/bare</a>"
            + "<script>alert(1)</script>"
        var p = PL.notesToPlain(html, 4000)
        // No tags survive — never markup for a rich sink.
        verify(p.indexOf("<") === -1)
        verify(p.indexOf(">") === -1)
        verify(p.indexOf("world") !== -1)
        verify(p.indexOf("&") !== -1)                 // entity decoded once
        verify(p.indexOf("the link (https://ex.com/a)") !== -1)  // href inlined
        verify(p.indexOf("https://ex.com/bare") !== -1)          // bare url kept once
        // The script tag's TEXT may remain as inert plain text, but never
        // as an executable/markup element.
        verify(p.indexOf("<script") === -1)
    }

    function test_notes_are_length_capped() {
        var big = ""
        for (var i = 0; i < 5000; i++) big += "x"
        verify(PL.notesToPlain(big, 4000).length <= 4001)  // +ellipsis
        compare(PL.notesToPlain("", 4000), "")
    }

    function test_xml_and_cdata_notes_keep_the_same_text_and_link() {
        var link = "https://show.example/notes";
        var html = '<p>3 &lt; 5 and 8 &gt; 4. <a href="' + link + '">Read more</a></p>';
        var xml = html.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
        var notes = function(body) {
            var rss = '<rss><channel><item><enclosure url="https://show.example/ep.mp3"/>'
                      + '<description>' + body + '</description></item></channel></rss>';
            return PL.parseFeed(rss, 1).episodes[0].notes;
        };
        var expected = "3 < 5 and 8 > 4. Read more (" + link + ")";
        compare(notes("<![CDATA[" + html + "]]>"), expected);
        compare(notes(xml), expected);
        compare(notes("3 &lt; 5 and 8 &gt; 4"), "3 < 5 and 8 > 4");
        compare(notes("<![CDATA[Next<!-- editor only --> week]]>"), "Next week");
        compare(notes('<![CDATA[This <span title="x < y">episode</span> is available.]]>'),
                "This episode is available.");
    }

    function test_a_huge_leading_tag_does_not_swallow_the_note() {
        // A note that opens with a big data-URI image (or any long tag) must
        // still show the real text after it — a blind byte cap once cut
        // inside the tag and left raw base64 as the whole "note".
        var b64 = ""
        for (var i = 0; i < 70000; i++) b64 += "A"
        var html = '<img src="data:image/png;base64,' + b64 + '">The real description.'
        var out = PL.notesToPlain(html, 4000)
        verify(out.indexOf("The real description.") !== -1)
        verify(out.indexOf("base64") === -1)   // the tag was stripped, not shown
    }

    function test_a_megabyte_of_unclosed_tags_does_not_hang() {
        // A hostile notes block (unclosed <a> tags scan quadratically) must
        // be bounded by the input cap, not run for minutes. If the cap
        // regressed this test would time the suite out, which is the point.
        var chunk = "<a href='http://x/i' class=y>text "
        var s = ""
        while (s.length < 3000000) s += chunk    // ~3 MB
        var out = PL.notesToPlain(s, 4000)
        verify(out.length <= 4001)
    }

    function test_a_feed_of_unclosed_tags_does_not_hang() {
        // The same quadratic shape as the notes test above, one layer up: the
        // feed parser, not the note formatter. Fixing it in notesToPlain left
        // _tagBody and the item scanner open, and the background refresh
        // reaches them without anyone clicking. Measured before the closing-tag
        // probe went in: a 4 MiB body of these took over eight minutes with
        // the panel frozen. A regression times the suite out, which is the point.
        // <title> and not some other tag: the channel header is scanned for
        // exactly this one, so a body of <description> would sail past the
        // parser without ever reaching the expensive path. Measured on the
        // unguarded parser, 600 KiB of these took 19.4 s.
        var body = ""
        while (body.length < 600000) body += "<title>"
        var out = PL.parseFeed(body, 50)
        compare(out.episodes.length, 0)
        compare(out.title, "")

        // A tail with no </item> must not restart the scan either — the whole
        // body still contains one, so a body-wide check would wave this through.
        var tail = ""
        while (tail.length < 1000000) tail += "<item>"
        var mixed = "<item><title>x</title>"
              + "<enclosure url=\"https://h/a.mp3\" type=\"audio/mpeg\"/></item>" + tail
        var out2 = PL.parseFeed(mixed, 50)
        compare(out2.episodes.length, 1)
    }

    function test_a_close_ahead_of_the_opens_does_not_hang_either() {
        // The first cut of the probe asked only "is a close present" — one
        // </title> in FRONT of the wall answered yes and the quadratic scan
        // ran anyway. Measured on that build: 19.2 s at 600 KiB, the same
        // freeze the probe was made against. The linear scan settles all of
        // these in one pass; a regression times the suite out.
        var body = "</title>"
        while (body.length < 600000) body += "<title>"
        var out = PL.parseFeed(body, 50)
        compare(out.episodes.length, 0)
        compare(out.title, "")

        // Attribute wall: the close exists, but every open is stuck inside
        // one giant attribute run — backtracking through it was the other
        // quadratic corner the presence probe left open.
        var attrs = ""
        while (attrs.length < 600000) attrs += "<title "
        var out2 = PL.parseFeed(attrs + "</title>", 50)
        compare(out2.title, "")

        // And a tail whose only close is a bare "</item" prefix must not
        // re-arm the item scanner: the probe has to demand the ">" the
        // scanner itself needs.
        var tail = ""
        while (tail.length < 600000) tail += "<item>"
        var mixed = "<item><title>x</title>"
              + "<enclosure url=\"https://h/a.mp3\" type=\"audio/mpeg\"/></item>"
              + tail + "</item"
        var out3 = PL.parseFeed(mixed, 50)
        compare(out3.episodes.length, 1)
    }

    function test_links_are_extracted_and_deduped() {
        var t = "See https://a.com/1, also https://a.com/1 and http://b.org/x."
        var l = PL.extractLinks(t)
        compare(l.length, 2)
        compare(l[0], "https://a.com/1")     // trailing comma trimmed, deduped
        compare(l[1], "http://b.org/x")      // trailing period trimmed
    }

    function test_timestamps_are_extracted_as_seconds() {
        var t = "Intro 00:00, topic at 12:30, deep dive 1:02:03. Price was 5:99 nope."
        var ts = PL.extractTimestamps(t)
        compare(ts.length, 3)
        compare(ts[0].sec, 0)
        compare(ts[1].sec, 750)          // 12:30
        compare(ts[2].sec, 3723)         // 1:02:03
        compare(ts[2].label, "1:02:03")
        // 5:99 has seconds >= 60 -> rejected as not a real time.
    }

    function test_skip_lands_inside_the_media() {
        compare(PL.skipTarget(60000, 30, 600000), 90000)   // +30s
        compare(PL.skipTarget(10000, -15, 600000), 0)      // back past start -> 0
        compare(PL.skipTarget(595000, 30, 600000), 600000) // fwd past end -> end
        compare(PL.skipTarget(0, -15, 0), 0)               // unknown duration, back
        compare(PL.skipTarget(50000, 15, 0), 65000)        // unknown duration, fwd ok
    }

    function test_episode_file_name_keeps_two_shows_apart() {
        // Two shows both publishing "Trailer" landed on one file: the badge,
        // the ledger and auto-clean all key off the name, so the second show
        // played the first one's audio and never fetched its own.
        var a = PL.episodeFileName("Trailer", "https://a.fm/e.mp3",
                                   "https://a.fm/feed", "guid-a")
        var b = PL.episodeFileName("Trailer", "https://b.fm/e.mp3",
                                   "https://b.fm/feed", "guid-b")
        verify(a !== b)
        verify(a.indexOf("Trailer") === 0)
        verify(/\.mp3$/.test(a))
        // Same episode, same name — every time.
        compare(PL.episodeFileName("Trailer", "https://a.fm/e.mp3",
                                   "https://a.fm/feed", "guid-a"), a)
        // The pre-tag name stays available for files already on disk.
        compare(PL.legacyEpisodeFileName("Trailer", "https://a.fm/e.mp3"),
                "Trailer.mp3")
    }

    // ── a file name is measured in bytes ──────────────────────────────────

    function repeated(piece, n) {
        var out = ""
        for (var i = 0; i < n; i++) out += piece
        return out
    }

    // UTF-8 length by the engine's own encoder, not by counting in a loop.
    function utf8Bytes(s) {
        return unescape(encodeURIComponent(s)).length
    }

    function test_a_long_cyrillic_or_cjk_title_can_still_be_downloaded() {
        // 118 Cyrillic letters made a 251-byte name, and ".part" behind it
        // was 256: one over NAME_MAX, so curl could never open the file.
        var feed = "https://a.fm/rss"
        var cyr = PL.episodeFileName(repeated("ж", 150), "https://a.fm/e.mp3", feed, "g1")
        verify(utf8Bytes(cyr) + 5 <= 255, "cyrillic name is " + utf8Bytes(cyr) + " bytes")
        var cjk = PL.episodeFileName(repeated("語", 100), "https://a.fm/e.mp3", feed, "g2")
        verify(utf8Bytes(cjk) + 5 <= 255, "cjk name is " + utf8Bytes(cjk) + " bytes")
        // A four-letter extension has to fit too.
        var flac = PL.episodeFileName(repeated("語", 100), "https://a.fm/e.flac", feed, "g3")
        verify(utf8Bytes(flac) + 5 <= 255, "flac name is " + utf8Bytes(flac) + " bytes")
        // Far past any limit, same answer.
        var huge = PL.episodeFileName(repeated("語", 10000), "https://a.fm/e.mp3", feed, "g4")
        verify(utf8Bytes(huge) + 5 <= 255, "huge name is " + utf8Bytes(huge) + " bytes")
        // Still the title in front and the tag and extension behind.
        verify(cyr.indexOf(repeated("ж", 50)) === 0)
        verify(/ \[[0-9a-f]{8}\]\.mp3$/.test(cyr))
        verify(/ \[[0-9a-f]{8}\]\.flac$/.test(flac))
    }

    function test_a_title_that_fit_before_keeps_its_name() {
        // The name is how a file already on disk is recognised, so nothing
        // that could be saved before may be spelled differently now.
        // 117 letters and a digit are 235 bytes: with " [8hex].mp3.part"
        // exactly 255, the longest name that ever worked.
        var feed = "https://a.fm/rss"
        var fits = repeated("ж", 117) + "7"
        var name = PL.episodeFileName(fits, "https://a.fm/e.mp3", feed, "g1")
        verify(name.indexOf(fits + " [") === 0)
        compare(utf8Bytes(name) + 5, 255)
        // One byte more never fitted, and loses its last letter.
        var over = repeated("ж", 118)
        var cut = PL.episodeFileName(over, "https://a.fm/e.mp3", feed, "g1")
        verify(cut.indexOf(repeated("ж", 117) + " [") === 0)
        // A plain Latin title is cut at 120 characters as it always was.
        var latin = PL.episodeFileName(repeated("a", 150), "https://a.fm/e.mp3", feed, "g1")
        verify(latin.indexOf(repeated("a", 120) + " [") === 0)
        // The pre-tag name is only ever matched against old files, and
        // those were named by the old 120-character rule.
        compare(PL.legacyEpisodeFileName(repeated("ж", 150), "https://a.fm/e.mp3"),
                repeated("ж", 120) + ".mp3")
    }

    function test_an_emoji_at_the_cut_is_kept_whole_or_dropped_whole() {
        var feed = "https://a.fm/rss"
        // 77 CJK characters are 231 bytes; the emoji's four make 235 and fit.
        var kept = PL.episodeFileName(repeated("語", 77) + "🎧", "https://a.fm/e.mp3", feed, "g")
        verify(kept.indexOf(repeated("語", 77) + "🎧 [") === 0)
        // Two letters first and the emoji would end at byte 237: it goes whole.
        var dropped = PL.episodeFileName(repeated("語", 77) + "ab🎧", "https://a.fm/e.mp3", feed, "g")
        verify(dropped.indexOf(repeated("語", 77) + "ab [") === 0)
        // The 120-character cut used to fall between the emoji's two halves.
        var latin = PL.episodeFileName(repeated("a", 119) + "🎧 tail", "https://a.fm/e.mp3", feed, "g")
        verify(latin.indexOf(repeated("a", 119) + " [") === 0)
        compare(PL.safeFileName(repeated("a", 118) + "🎧 tail", "ep"), repeated("a", 118) + "🎧")
    }

    function test_cap_text_edges() {
        compare(PL.capText("", 10, 10), "")
        compare(PL.capText("abc", 10, 0), "")
        compare(PL.capText("abc", 0, 10), "")
        compare(PL.capText("abc", 3, 3), "abc")
        compare(PL.capText("abcd", 3, 100), "abc")
        compare(PL.capText("ääää", 100, 5), "ää")     // two bytes each
        compare(PL.capText("語語", 100, 5), "語")      // three bytes each
        compare(PL.capText("🎧🎧", 100, 7), "🎧")      // four bytes, two units
        compare(PL.capText("🎧🎧", 3, 100), "🎧")
        // Half a pair is malformed text, and it reaches the disk as U+FFFD,
        // three bytes. It is counted as that and never thrown on.
        var lone = "\uD83C"
        compare(PL.capText(lone + lone + lone, 100, 7), lone + lone)
        compare(PL.capText("a" + lone, 100, 3), "a")
    }

    function test_one_show_keeps_one_tag_across_url_spellings() {
        // A directory can hand out http/https, a port or a trailing slash
        // for the same show. The raw string gave each spelling its own tag,
        // and every file downloaded under the other one read as missing.
        var a = PL.episodeFileName("Ep 12", "https://a.fm/e.mp3", "https://a.fm/rss", "g1")
        var b = PL.episodeFileName("Ep 12", "https://a.fm/e.mp3", "https://a.fm/rss/", "g1")
        var c = PL.episodeFileName("Ep 12", "https://a.fm/e.mp3", "http://A.FM:80/rss", "g1")
        compare(a, b); compare(a, c)
        // A genuinely different show still gets its own tag.
        verify(a !== PL.episodeFileName("Ep 12", "https://a.fm/e.mp3", "https://b.fm/rss", "g1"))
    }

    function test_a_long_guid_stays_its_own_episode() {
        // Ad-served feeds chain tracking hosts and put the episode id LAST,
        // so two guids can share their first 256 characters. A plain cut
        // made them one episode: one played mark, one file, one queue slot.
        var pre = ""
        for (var i = 0; i < 300; i++) pre += "x"
        var k1 = PL.episodeKey(pre + "AAA", "")
        var k2 = PL.episodeKey(pre + "BBB", "")
        verify(k1 !== k2)
        verify(k1.length <= 256 && k2.length <= 256)
        verify(PL.episodeFileName("T", "https://a.fm/e.mp3", "https://a.fm/rss", pre + "AAA")
               !== PL.episodeFileName("T", "https://a.fm/e.mp3", "https://a.fm/rss", pre + "BBB"))
    }

    function test_episode_key_is_capped() {
        // The key is persisted into the plasma config, which the shell
        // rewrites whole on every change; a feed's guid is publisher text.
        var overlong = ""
        for (var i = 0; i < 500; i++) overlong += "x"
        // 240 kept + "#" + an 8-char tag of the whole string: bounded,
        // and still an identity (see the long-guid test above).
        compare(PL.episodeKey(overlong, "").length, 249)
        compare(PL.episodeKey("", "https://a.fm/e.mp3"), "https://a.fm/e.mp3")
        compare(PL.episodeKey("g", "u"), "g")
    }

    function test_a_directory_that_said_nothing_is_no_answer() {
        // No network, a name that does not resolve, the ten-second guard's
        // abort: all of them arrive as status 0 with an empty body.
        compare(PL.directoryAnswer(0, "", "results"), null)
        // Refusals and outages.
        compare(PL.directoryAnswer(403, '{"errorMessage":"Rate limited"}', "results"), null)
        compare(PL.directoryAnswer(429, "", "results"), null)
        compare(PL.directoryAnswer(503, "<html>down</html>", "data"), null)
        // A captive portal answers 200 with its own login page.
        compare(PL.directoryAnswer(200, "<!DOCTYPE html><title>Log in</title>", "results"), null)
        compare(PL.directoryAnswer(200, "", "results"), null)
        compare(PL.directoryAnswer(undefined, undefined, "results"), null)
    }

    function test_an_empty_list_is_an_answer() {
        // The show really is not there: this is "No shows found".
        compare(PL.directoryAnswer(200, '{"resultCount":0,"results":[]}', "results"), [])
        compare(PL.directoryAnswer(200, '{"status":1,"msg":"ok","data":[]}', "data"), [])
        compare(PL.directoryAnswer(200, "[]", ""), [])
        // A well-formed reply without the list still came from the directory.
        compare(PL.directoryAnswer(200, '{"status":0,"msg":"nothing"}', "data"), [])
        compare(PL.directoryAnswer(200, '{"error":"x"}', ""), [])
    }

    // Up next after a run that heard nothing: what was taken off its head
    // goes back ahead of what is left, in the order it was in.
    function test_up_next_puts_back_what_was_taken() {
        var e = k => ({key: k, feed: "http://cast.example/rss"})
        var keys = list => list.map(x => x.key)
        compare(keys(PL.upNextPutBack([e("a"), e("b")], [e("c")])), ["a", "b", "c"])
        compare(keys(PL.upNextPutBack([e("a")], [])), ["a"])
        compare(keys(PL.upNextPutBack([], [e("c")])), ["c"])
        // Queued again while the run was failing: listed once.
        compare(keys(PL.upNextPutBack([e("a"), e("b")], [e("a"), e("d")])), ["a", "b", "d"])
        // The same key under another show is another episode.
        compare(PL.upNextPutBack([e("a")], [{key: "a", feed: "http://other.example/rss"}]).length, 2)
    }

    // A full queue sheds its oldest pick, as upNextAdd has it.
    function test_up_next_put_back_stays_inside_the_cap() {
        var list = n => Array.from({length: n}, (x, i) => ({key: "k" + i, feed: "f"}))
        var back = PL.upNextPutBack(list(50), [{key: "new", feed: "f"}])
        compare(back.length, 50)
        compare(back[0].key, "k1")
        compare(back[49].key, "new")
    }

    function test_an_answer_carries_its_rows() {
        var rows = PL.directoryAnswer(200,
            '{"resultCount":2,"results":[{"collectionName":"The History Hour"},{"collectionName":"History Extra"}]}',
            "results")
        compare(rows.length, 2)
        compare(rows[0].collectionName, "The History Hour")
        compare(PL.directoryAnswer(200, '[{"title":"A"}]', "")[0].title, "A")
        compare(PL.directoryAnswer(200, '{"data":[{"title":"B"}]}', "data")[0].title, "B")
        // A list where the list should be is the only shape rows come in.
        compare(PL.directoryAnswer(200, '{"results":"nope"}', "results"), [])
    }

    // ── History from before it named its show ──────────────────────────────

    function listed(keys) {
        return keys.map(k => ({ guid: k, url: "https://cdn.example/a.mp3" }))
    }

    function claim(positions, played, episodes) {
        return PL.claimHistory(positions, played, "https://a.example/f", episodes, Object.create(null))
    }

    function filedAs(key) { return PL.historyKey(key, "https://a.example/f") }

    function test_a_show_claims_the_history_set_aside_under_its_episodes() {
        var played = { "\u001f?g1": { at: 100 }, "\u001f?not-listed": { at: 5 } }
        var positions = { "\u001f?g2": { sec: 30, dur: 100, at: 90 } }
        var out = claim(positions, played, listed(["g1", "g2"]))
        verify(out.played !== played)
        verify(out.positions !== positions)
        compare(JSON.stringify(out.played[filedAs("g1")]), '{"at":100}')
        compare(JSON.stringify(out.positions[filedAs("g2")]), '{"sec":30,"dur":100,"at":90}')
        compare(Object.keys(out.played).sort().join("|"), [filedAs("g1"), "\u001f?not-listed"].sort().join("|"))
        compare(Object.keys(out.positions).join(), filedAs("g2"))
        // The tables handed in are left as they were.
        compare(Object.keys(played).sort().join("|"), "\u001f?g1|\u001f?not-listed")
        compare(Object.keys(positions).join(), "\u001f?g2")
    }

    // Keys from before the upgrade name no show at all. A claimed mark is an
    // {at} one, whatever it was, so the cleanup cannot act on it.
    function test_a_bare_key_is_claimed_and_its_mark_stays_inferred() {
        var played = { "g1": 11, "g3": { at: 13 } }
        var positions = { "g2": { sec: 5, dur: 9, at: 3 } }
        var out = claim(positions, played, listed(["g1", "g2", "g3"]))
        compare(JSON.stringify(out.played[filedAs("g1")]), '{"at":11}')
        compare(JSON.stringify(out.played[filedAs("g3")]), '{"at":13}')
        compare(out.positions[filedAs("g2")].sec, 5)
        compare(Object.keys(out.played).length, 2)
        compare(Object.keys(out.positions).join(), filedAs("g2"))
        verify(out.played !== played && out.positions !== positions)
    }

    function test_a_key_another_show_answers_to_is_taken() {
        var mine = "https://a.example/f", other = "https://b.example/f"
        var positions = {}, played = {}
        positions[PL.historyKey("filed", other)] = { sec: 1, at: 1 }
        played[PL.historyKey("heard", other)] = 7
        played[PL.historyKey("unnamed", "")] = 7
        played[PL.historyKey("own", "http://A.example/f/")] = 7
        played["\u001f?set-aside"] = { at: 1 }
        played["bare"] = 1
        var downloads = { "d.mp3": { key: "downloaded", feed: other },
                          "own.mp3": { key: "own-download", feed: "http://A.example/f/" },
                          "broken.mp3": null }
        var queue = [{ key: "queued", feed: other }]
        var seen = { "https://c.example/f": "newest-string" }
        seen[other] = { newest: "newest", retry: ["retried"], held: ["held"] }
        seen["https://d.example/f"] = null
        seen[mine] = { newest: "own-newest", retry: ["own-retry"] }
        var rows = [{ guid: "searched", url: "https://x.example/1.mp3", feed: other },
                    { guid: "", url: "https://x.example/2.mp3", feed: "https://e.example/f" },
                    { key: "waiting", feed: other },
                    { key: "nameless", feed: "" },
                    { key: "", feed: "" }]
        var taken = PL.keysOfOtherShows(mine, [positions, played], downloads, queue, seen, rows)
        var theirs = ["filed", "heard", "unnamed", "downloaded", "queued", "newest-string", "newest",
                      "retried", "held", "searched", "https://x.example/2.mp3", "waiting", "nameless"]
        for (var k of theirs) verify(taken[k], k)
        for (var free of ["own", "set-aside", "bare", "own-download", "own-newest", "own-retry", "constructor"])
            verify(!taken[free], free)
    }

    function test_a_taken_key_is_left_set_aside() {
        var played = { "\u001f?g1": { at: 1 }, "\u001f?g2": { at: 2 } }
        var taken = Object.create(null)
        taken["g1"] = true
        var out = PL.claimHistory({}, played, "https://a.example/f", listed(["g1", "g2"]), taken)
        verify(out.played["\u001f?g1"] !== undefined)
        verify(out.played[filedAs("g1")] === undefined)
        verify(out.played[filedAs("g2")] !== undefined)
    }

    function test_a_record_made_since_the_upgrade_outranks_the_old_one() {
        var positions = {}, played = {}
        positions[filedAs("p")] = { sec: 40, at: 200 }
        positions["\u001f?p"] = { sec: 5, at: 100 }
        played[filedAs("m")] = 300
        played["\u001f?m"] = { at: 100 }
        // Finished since the upgrade: the old bookmark stays gone.
        played[filedAs("done")] = 300
        positions["\u001f?done"] = { sec: 7, at: 100 }
        // Listening again to a heard episode: both stand, as they did before.
        positions[filedAs("again")] = { sec: 9, at: 300 }
        played["\u001f?again"] = { at: 100 }
        // A mark that was itself claimed says nothing about finishing.
        played[filedAs("half")] = { at: 100 }
        positions["\u001f?half"] = { sec: 3, at: 100 }
        var out = claim(positions, played, listed(["p", "m", "done", "again", "half"]))
        compare(JSON.stringify(out.positions[filedAs("p")]), '{"sec":40,"at":200}')
        compare(out.played[filedAs("m")], 300)
        verify(out.positions[filedAs("done")] === undefined)
        compare(JSON.stringify(out.played[filedAs("again")]), '{"at":100}')
        compare(JSON.stringify(out.positions[filedAs("half")]), '{"sec":3,"at":100}')
        compare(Object.keys(out.positions).sort().join("|"), [filedAs("again"), filedAs("half"), filedAs("p")].sort().join("|"))
        compare(Object.keys(out.played).sort().join("|"),
                [filedAs("again"), filedAs("done"), filedAs("half"), filedAs("m")].sort().join("|"))
    }

    // A guid is whatever the publisher wrote, the store's own spelling too.
    function test_claiming_takes_nothing_it_cannot_name() {
        var positions = {}, played = {}
        played[PL.historyKey("x", "https://b.example/f")] = { at: 1 }
        played["\u001f?y"] = { at: 2 }
        positions["\u001f?n"] = null
        positions["\u001f?s"] = 12
        played[""] = 1
        var before = JSON.stringify([positions, played])
        var out = claim(positions, played,
                        listed([PL.historyKey("x", "https://b.example/f"), "\u001f?y",
                                "constructor", "__proto__", "toString", "n", "s"])
                        .concat([{ guid: "", url: "" }, {}]))
        compare(JSON.stringify([positions, played]), before)
        // Nothing moved, so the very tables come back.
        verify(out.positions === positions && out.played === played)
        var none = {}
        verify(claim({}, none, []).played === none)
        var stored = JSON.parse('{"__proto__":7,"constructor":8}')
        var kept = claim({}, stored, listed(["__proto__", "constructor"])).played
        compare(JSON.stringify(kept[filedAs("__proto__")]), '{"at":7}')
        compare(JSON.stringify(kept[filedAs("constructor")]), '{"at":8}')
        compare(Object.keys(kept).length, 2)
    }

    function test_a_guid_too_long_to_keep_is_claimed_under_its_capped_key() {
        var guid = "g".repeat(400) + "-tail"
        var played = {}
        played["\u001f?" + PL.episodeKey(guid, "")] = { at: 4 }
        var out = claim({}, played, listed([guid]))
        compare(JSON.stringify(out.played[filedAs(PL.episodeKey(guid, ""))]), '{"at":4}')
    }

    function test_thousands_of_episodes_are_claimed() {
        var played = {}, keys = []
        for (var i = 0; i < 5000; i++) {
            keys.push("ep-" + i)
            if (i % 5 === 0) played["\u001f?ep-" + i] = { at: i }
        }
        var out = claim({}, played, listed(keys))
        compare(Object.keys(out.played).length, 1000)
        compare(JSON.stringify(out.played[filedAs("ep-4995")]), '{"at":4995}')
        verify(out.played["\u001f?ep-4995"] === undefined)
    }

    // ── A history map loses a key to a new map ─────────────────────────────
    // The engine keeps these maps as long as the widget lives, so nothing is
    // deleted from them (TableLogic.js says why).

    function test_a_move_files_the_records_into_a_new_map() {
        var a = "https://a.example/f", b = "https://b.example/f"
        var map = {}
        map[PL.historyKey("1", a)] = 1
        map[PL.historyKey("2", a)] = 2
        map[PL.historyKey("2", b)] = 3
        map[PL.historyKey("3", "https://c.example/f")] = 4
        var before = JSON.stringify(map)
        var moved = PL.moveHistory(map, a, b)
        verify(moved !== map)
        compare(moved[PL.historyKey("1", b)], 1)
        compare(moved[PL.historyKey("2", b)], 3)
        compare(moved[PL.historyKey("3", "https://c.example/f")], 4)
        compare(Object.keys(moved).sort().join("|"),
                [PL.historyKey("1", b), PL.historyKey("2", b),
                 PL.historyKey("3", "https://c.example/f")].sort().join("|"))
        compare(JSON.stringify(map), before)
        // Nothing to move, so the very map comes back.
        verify(PL.moveHistory(map, "https://x.example/f", b) === map)
        verify(PL.moveHistory(map, a, "http://A.example/f/") === map)
    }

    function test_bare_keys_are_filed_into_a_new_map() {
        var a = "https://a.example/f"
        var map = { "1": 11, "2": 12, "3": 99 }
        map[PL.historyKey("3", a)] = 13
        var before = JSON.stringify(map)
        var filed = PL.recoverHistory(map, { "one.mp3": { key: "1", feed: a },
                                             "three.mp3": { key: "3", feed: a } }, [], {}, true)
        verify(filed !== map)
        compare(JSON.stringify(filed[PL.historyKey("1", a)]), '{"at":11}')
        compare(JSON.stringify(filed["\u001f?2"]), '{"at":12}')
        // The record filed under its show since outranks the bare one.
        compare(filed[PL.historyKey("3", a)], 13)
        compare(Object.keys(filed).length, 3)
        compare(JSON.stringify(map), before)
        // Nothing bare, so the very map comes back.
        verify(PL.recoverHistory(filed, {}, [], {}, true) === filed)
    }
}
