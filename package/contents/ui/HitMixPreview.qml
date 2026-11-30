// SPDX-FileCopyrightText: 2026 Egon Greenberg
// SPDX-License-Identifier: LGPL-2.0-or-later
import QtQuick
import QtMultimedia
import org.kde.plasma.plasma5support as P5Support
import "PodcastLogic.js" as PodcastLogic

P5Support.DataSource {
    id: clock
    required property var player
    property var requestOffset: function(command) { connectSource(command) }
    property string request: ""
    property string station: ""
    property int offset: 0
    property int sequence: 0
    property double expires: 0
    engine: "executable"
    connectedSources: []

    function cancel() {
        const old = request;
        request = "";
        station = "";
        offset = 0;
        if (old) disconnectSource(old);
    }

    function open(url) {
        cancel();
        if (String(url) !== "https://aud-stream-hitmix.nm-elemental.nelonenmedia.fi/playlist-256000.m3u8") return;
        station = String(url);
        expires = Date.now() + 3000;
        const script = Qt.resolvedUrl("hlsanchor.py").toString().substring(7);
        request = "python3 " + PodcastLogic.shQuote(decodeURIComponent(script))
                  + " --preview-offset # " + (++sequence) + "-" + Date.now();
        requestOffset(request);
    }

    function accept(command, output) {
        if (!request || command !== request) return;
        request = "";
        disconnectSource(command);
        const ms = Number(String(output).trim());
        offset = Number.isInteger(ms) && ms > 0 && ms <= 150000 ? ms : 0;
        align();
    }

    function align() {
        if (!station || !offset || Date.now() > expires || String(player.source) !== station
                || player.mediaStatus !== MediaPlayer.BufferedMedia || player.playbackState !== MediaPlayer.PlayingState
                || !player.seekable || player.duration !== 0 || player.position !== 0) return;
        const ms = offset;
        cancel();
        player.position = ms;
    }

    onNewData: function(command, data) { accept(command, data.stdout) }
    property Connections watchPlayer: Connections {
        target: clock.player
        function onMediaStatusChanged() { clock.align() }
        function onPlaybackStateChanged() {
            if (clock.player.playbackState === MediaPlayer.StoppedState) clock.cancel();
            else clock.align();
        }
        function onSourceChanged() { if (String(clock.player.source) !== clock.station) clock.cancel(); }
    }
}
