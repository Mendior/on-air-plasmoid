# On Air

On Air is an internet radio and podcast widget for the KDE Plasma 6 panel. It
finds stations around the world, shows what is playing with its cover, pauses
and records live radio, plays podcasts and sends the sound to the speakers you
choose.

| | |
|---|---|
| ![Playing a FLAC station](screenshots/playing.png) | ![Stations](screenshots/stations.png) |
| ![Search by bitrate](screenshots/search.png) | ![Pause and step back](screenshots/rewind.png) |
| ![Find a song on the radio](screenshots/song-search.png) | ![My Music](screenshots/my-music.png) |
| ![Podcasts](screenshots/podcasts.png) | ![Timers](screenshots/timers.png) |

<p align="center"><img src="screenshots/own-window.png" width="560" alt="The player in its own window"></p>

> **Recording and downloading are your responsibility.** On Air can record
> radio and download songs, and the copies stay on your computer. Whether you
> may make such a copy depends on the law of the country you are in and on
> the terms of the station or service. Check before you use these features,
> keep the copies to yourself, and read
> [Recording, downloads and the law](#recording-downloads-and-the-law).

## Features

### Stations

- **Simple view.** In Settings → Appearance, choose **Simple view** to keep
  just Stations and Playing. Star a station to bring up the favourites filter.
  Turn Simple view off to get your usual layout back.
- **Worldwide search.** Type a country ("Finland") or a genre ("jazz") to
  browse the radio-browser.info directory of more than 60 000 stations. Click
  a result to preview it, star it to keep it.
- **More directories.** IPRD, the Icecast directory and laut.fm can be
  searched from the same box.
- **Search by sound quality.** A search can name a bitrate or a codec:
  `jazz 320 kb/s`, `Finland 128 kb/s`, `6000+ kb/s` or `FLAC`.
- **Find a song on the radio.** In the regular view, turn on **Search for a
  song on the radio** in Settings → Appearance. Type an artist such as
  `Modern Talking` in the station search, click the magnifying glass and
  press **Search**. You can also type a song title directly in the dialog.
  Each result shows when the station last confirmed the song. Click a row
  to check again and listen. A song can end before the stream opens.
- **Stations that look after themselves.** When a saved stream moves to
  another server, the widget finds its current address in the directory. A
  move the directory can vouch for is saved to your list. Anything less plays
  as a backup for the session and your saved address stays as it was. A
  station that stops sending in the middle of a song is reconnected.
- **Logos.** A station saved without a logo gets one from the directory or
  from its own homepage, and a broken logo is replaced. A station with no
  logo to be found shows its initials on a colour of its own.
- **Your order.** Drag a row, use the arrows that appear on hover, or press
  Ctrl+Up and Ctrl+Down, in the main list and in favourites. Playback is not
  interrupted.
- **Thank the stations.** A vote button and optional anonymous listening
  clicks (the station id only, off by default) feed the radio-browser.info
  rankings. The heart saves a song to a local liked list.

### Playing

- **Titles and covers.** Artist and title come from the stream or, for a
  number of broadcasters, from the station's own playlist. Covers are looked
  up on iTunes and Deezer. Click the cover to see it larger, or search the
  artist on Last.fm or Discogs from the small menu on it.
- **Pause live radio and step back thirty seconds.** With "Pause live radio"
  on, the station you listen to is kept as a rolling copy on your computer.
  Pause holds your place and Play continues from it. On MP3 and AAC stations
  two buttons step thirty seconds back and forward. A pill above the controls
  shows how far behind live you are, and one click catches up. The copy is
  deleted when playback stops and never leaves the machine.
- **Lossless and HLS radio.** Ogg FLAC stations start quickly, keep playing
  when the station starts a new stream between songs, and show the bitrate
  measured from the audio. HLS stations play and can be recorded.
- **Stations at the same loudness.** Optional: the widget measures how loud
  each saved station is and turns the loud ones down.
- **Keep the computer awake during playback.** Turn this on in Settings →
  Appearance → Behavior. The screen can still lock. On Air checks whether
  your Cast or DLNA device is playing the stream even while you listen
  locally. If only the TV is playing, pausing it with the remote lets the
  computer sleep after the next check.
- **The player in its own window.** One button moves the player out of the
  popup into an ordinary window, and back. It is the same player, so the
  music does not skip.
- **Better quality when there is one.** Optional: the widget switches to a
  higher-bitrate stream of the same station when the directory lists one.

### Recording and downloads

- **Recording.** One click records the station you are listening to as an
  exact copy of the stream, with a list of the songs and their times beside
  it. The format can be the original stream, MP3 or WAV.
- **Scheduled recordings.** Record a programme once, daily or weekly, also
  while nothing is playing.
- **Record the next match.** In the song search, an MP3 station can be told
  to save the next matching song to My Music. The recording starts and ends
  where the station changes the title. An optional step makes a second copy
  with spoken introductions and endings trimmed.
- **Track downloads.** The download button fetches the song that is playing
  through `yt-dlp`: the original audio by default, or MP3, Opus or the music
  video as MP4.
- **My Music.** The page for downloaded tracks and recordings, with a history
  of the last 30 songs played, so a song you missed half an hour ago can
  still be downloaded. A notification about a finished recording or download
  opens the file there.

### Podcasts

- Search Apple Podcasts, fyyd and gpodder.net at once, browse the charts or
  paste an RSS address.
- Stream an episode or download it. Every episode remembers where you
  stopped. Chapters, show notes, playback speed, skipping of silence and an
  Up next queue.
- New episodes can be checked on a schedule, the newest one downloaded by
  itself and old played files removed. Each of these has its own switch in
  Settings → Automation.
- Subscriptions import and export as OPML.

### Timers

- **Sleep timer.** One tap, a countdown in the footer and a thirty-second
  fade-out.
- **Wake-up alarms.** Wake to a station, or to the newest downloaded episode
  of a show, once, daily or weekly, at your volume. A built-in chime takes
  over if nothing can start, and the widget can keep the computer awake until
  it is time.

### Speakers and devices

- **Cast to TVs, soundbars and network speakers.** Chromecast and Nest
  devices and DLNA renderers. The stream goes straight to the device, and
  volume and station switching stay in the widget. DLNA needs no extra
  packages. A Google Home speaker group appears as one device.
- **Bluetooth speakers.** Paired speakers are listed in the output menu.
  "Pair a new speaker…" finds nearby ones and pairs, trusts and connects
  them, and a Forget button removes a pairing that no longer works.
- **All local outputs together.** One switch plays through every local
  speaker at once: wired, USB and Bluetooth, each with its own delay, balance
  and stereo role. It works on PipeWire and on plain PulseAudio.
- **Calibration with the microphone.** One button measures each speaker
  through the microphone, sets the Bluetooth delay and matches the loudness
  at the place where you listen.
- **Keeping the speakers in step.** An optional check listens along every few
  minutes with a tone most people cannot hear and corrects the delay when the
  speakers have drifted apart. It is off by default and the audio never
  leaves the computer. The correction after a Bluetooth reconnect needs
  PipeWire.

### On the desktop

- To keep the station list or the Playing tab visible, place On Air on the
  Plasma desktop. If you see only the radio icon, enter **Edit Mode** and
  drag a corner to make the widget both wider and taller. The full player
  appears as you resize it. To use your existing panel player in a separate
  window, open it and choose **Open in its own window** in the header.
- Media keys and the Plasma media controls (MPRIS), and a right-click menu on
  the panel icon with Play/Pause, Next station, Mute and a 30-minute sleep
  timer.
- Keyboard navigation (`/`, arrows, Space, M, Esc), volume on the scroll
  wheel and a small equalizer on the panel icon.
- Podcast feeds, stream metadata, directory results and the names of devices
  on the network are treated as untrusted input, and the widget's own
  requests refuse private-network addresses.
- 14 languages: English, Finnish, Hindi, French, German, Italian, Dutch,
  Spanish, Brazilian Portuguese, Polish, Ukrainian, Swedish, Estonian and
  Catalan.

## Requirements

- **KDE Plasma 6** (any distribution: Kubuntu, Fedora KDE, openSUSE,
  Arch/CachyOS, Manjaro…)
- Qt 6 Multimedia with the FFmpeg backend (the default on most distributions)
- The `org.kde.plasma.plasma5support` QML module. It ships with Plasma on
  most distributions (package `plasma5support` on Arch). Without it the
  widget fails to load without saying why.

Optional. The widget works without them, minus the feature:

| Package | Enables |
|---|---|
| KGuiAddons from KDE Frameworks 6.23 or later | Optional sleep prevention during playback (Appearance → Behavior) |
| `python-requests` | Track titles on streams the Qt backend cannot read |
| `python-dbus`, `python-gobject` | Media keys and media controls (MPRIS) |
| `ffmpeg` | Recording, live and scheduled; skipping of silence and chapter menus in podcasts |
| `yt-dlp` + `ffmpeg` | Track downloads with metadata and album art when the source provides a usable picture |
| `curl` | Podcast episode downloads and station logo caching. Checking stations, `.pls`/`.m3u` addresses and moved stations needs curl 8.4 or newer |
| `python-pychromecast` | Casting to Chromecast and Nest devices (DLNA works without it) |
| `bluez-utils` | The Bluetooth speaker list, connecting and pairing |
| `claude` (Claude Code CLI) | Optional cleanup of messy radio titles before a download |

## Network behavior

Station search briefly contacts stream addresses from the results to check
availability. If an address returns HTTP 404 or 410, On Air tries the
directory's original address when one is available. It removes the result
when every supplied address is missing. Slow responses, access restrictions
and temporary server errors leave the result available to try.

Besides the streams you play, the widget talks to:

- On Air selects a **radio-browser.info** mirror at startup. It uses the
  directory to search for stations, look up missing logos and check for a
  new address when a saved stream stops working. The optional bitrate
  upgrade uses the same directory.
- **More directories** downloads station lists from IPRD, the Icecast directory and laut.fm when you search them. Your search runs on this computer. Each list is cached for a day. If a directory is unavailable, its last usable list stays searchable. [IPRD data and MIT license](https://github.com/iprd-org/iprd), [Icecast directory](https://dir.xiph.org/), [laut.fm API](https://docs.api.laut.fm/)
- **Search for a song on the radio** is off by default in Appearance. Only submitting the song search sends the text to Tuneping. Selecting a result checks the station again. Among playable results, exact artists come first. Recent confirmations and songs that just started take precedence over bitrate. [Tuneping API](https://tuneping.com/docs/)
- **Record next match**, the record button on a song result, waits on one selected MP3 station for up to an hour while the song search stays open. An exact artist search waits for the artist's next song. A title search waits for the selected artist and song. Recording starts and ends at title changes supplied by the stream. DJ speech, fades and late title changes can be audible in the saved file. Closing the search cancels the wait. Completed files appear in My Music.
- **Trim spoken intros and outros** keeps the broadcast MP3. Turn it on in the song search and select **Download speech tools** once to install the local classifier. It checks up to 24 seconds at either end after recording. When it finds a spoken passage next to music, it saves an additional FLAC listening copy. A DJ talking over the music may remain audible. An intentional spoken intro can sound like an announcement. Setup downloads YAMNet from Google and LiteRT with its Python dependencies from PyPI. Recordings stay on the computer. [Google's audio classifier](https://developers.google.com/edge/mediapipe/solutions/audio/audio_classifier)
- **Deezer and iTunes**: cover lookup for the playing track. It has its own switch in settings.
- **Broadcasters' playlists**: while a supported station is playing, the current artist and song are read from the broadcaster's own playlist. For the Finnish Supla stations the channel number is used for the lookup.
- **Apple Podcasts, fyyd.de and gpodder.net**: podcast search. Feeds, episodes and artwork come straight from each show's own servers.
- **Station homepages and Google's favicon service**: only from the logo finder on the settings page ("Fetch missing logos", "Re-fetch all", or saving a station that has no logo). The station's own homepage is checked for an icon first, and `google.com/s2/favicons` is the last resort for the few domains nothing else answered.
- **Station click reporting**: optional and off by default. It sends the station id only.
- **Title cleanup**: optional. It runs the local `claude` CLI, which talks to its own API.

Like any web server, these services see ordinary request metadata (your IP address, a user agent). Nothing else leaves your machine.

## Install

**From KDE Store (recommended):** right-click your desktop or panel → *Add Widgets* → *Get New Widgets* → search **On Air**, or get it from the [KDE Store page](https://store.kde.org/p/2364623).

**Arch Linux:** a `PKGBUILD` lives in [`packaging/aur`](packaging/aur/PKGBUILD).

```bash
cd packaging/aur && makepkg -si
```

**From the release file:**
```bash
kpackagetool6 --type Plasma/Applet --install on-air-2026.47.plasmoid
```

**From a clone:** build first, or you get an English-only widget. The
translations are `.po` sources in the repo and only the build step turns them
into the catalogs the package loads.

```bash
scripts/dev.sh build
kpackagetool6 --type Plasma/Applet --install on-air-2026.47.plasmoid
```

## Usage tips

- **Click** a search result to preview it. The **⭐** adds it to your stations and favourites.
- To look beyond Radio Browser, open **Station directory → More directories** beside the search box. You can preview and save these stations from the popup or find them under **Search stations** in Settings. Coverage of countries, genres and bitrates varies by directory.
- In Stations, search for `320 kb/s`, `128-320 kb/s` or `6000+ kb/s` to filter by the bitrate listed in the directory. Add a country, genre or codec, for example `Finland 128 kb/s`, `jazz <=128 kb/s` or `FLAC`. Stations with an unknown bitrate still appear in name and codec searches.
- During Ogg FLAC playback, a bitrate marked **average** is measured from recent audio in the live buffer. It can change with the music. A bitrate marked **catalog** is the station directory's figure.
- **Hover** a station row for the ⭐, 🗑, the drag handle and the ↑/↓ buttons. Removing a station asks twice. Ctrl+Up and Ctrl+Down move the focused row.
- In the **favourites view** the arrows reorder the favourites list itself, not the main list.
- **Scroll** on the panel icon to change the volume. In the popup, the volume slider is in the output menu, next to routing, sync and the balance of each speaker.
- The **⬇ button** on the **Playing** tab downloads the current track to `~/Music/OnAir`. The folder can be changed in Settings.
- The **My Music** tab is your offline library and play history. The **Timers** tab holds the sleep timer, wake-up alarms and scheduled recordings. The **Podcasts** tab searches, subscribes and downloads episodes.
- **Moving to another machine or distribution?** Station lists import and export as `.arp` files (Settings → Stations), the format Advanced Radio Player uses. Podcast subscriptions travel as OPML (Podcasts tab), which AntennaPod and gPodder read too. Tabs you do not use can be switched off in Settings → Appearance.

## Multi-room playback and sync

Ticking several devices in the output menu plays the same station on all of them, but each device pulls and buffers the stream on its own, so rooms picked separately are typically a few seconds apart. That offset comes from how Cast and DLNA handle live radio: neither protocol offers latency control for live streams, so no player can line them up exactly.

**For speakers that play as one**, create a speaker group in the **Google Home app** from your Cast devices. Google keeps the members of a group on one clock, and the group shows up in the output menu as a single device.

A Bluetooth speaker adds 100 to 300 ms of its own on top, so it cannot be in exact step with network devices either. For the outputs of this computer itself, see "All local outputs together" above.

*Roadmap:* whole-home sync across mixed devices (DLNA, Bluetooth and local) would need a timestamped-audio server in the manner of [Snapcast](https://github.com/badaix/snapcast). That is a separate project, noted here so it is not forgotten.

## Recording

- Press the **⏺ REC button** on the **Playing** tab to record the station you are listening to. Press again to stop. The recording is an exact copy of the stream in its original quality, saved to `~/Music/OnAir`, with a `.tracks.txt` file listing the songs and their times.
- **Scheduled recordings** are on the **Timers** tab: pick a station, a start time, a duration and *once*, *daily* or *weekly*. The widget records in the background, also when you are not listening. A red dot on the panel icon shows that a recording is running. Schedules run only while the widget is running: logged out, powered off or asleep means paused, and missed recordings are reported when you are back.
- One recording runs at a time, and every recording has a length limit (Settings → *Recording*, 3 hours by default) so that a forgotten REC cannot fill the disk.
- **Format** (Settings → *Recording*): *Original stream* is an exact copy and the recommended choice, because radio streams are already compressed and this is the best quality there is. *MP3* re-encodes for devices that need it. *WAV* is uncompressed audio for editing: very large files and no gain in quality.

## Recording, downloads and the law

Four features keep a copy of what you listen to: recording a station, by hand
or on a schedule; the buffer behind "Pause live radio"; "Record next match" in
the song search; and track downloads through `yt-dlp`. The copies are written
to your own computer and the widget does not upload or share them. A radio
recording is a copy of the stream as the station sends it.

What the law allows is different in every country. This is a summary, not
legal advice:

- Many European countries let a private person copy a lawfully broadcast
  programme for their own, non-commercial use. EU law leaves this to each
  member state (Directive 2001/29/EC, Article 5(2)(b)), so the conditions
  differ from country to country, and such an exception does not cover copies
  made from an unlawful source.
- Some countries allow less. In the United Kingdom, for example, the law
  permits recording a broadcast at home only to listen to it at a more
  convenient time, not to build a collection.
- In other countries the rules are different again, or unsettled.
- Passing recordings on is another matter everywhere. Do not share, upload,
  publish or sell them.
- Track downloads are done by `yt-dlp`, a separate program that searches
  YouTube. YouTube's terms of service restrict downloading, and whether a
  download is allowed where you live is for you to find out.

You are responsible for how you use these features. If you are not sure that
recording or downloading is allowed where you live, do not use them.

## Credits & License

**On Air** (2026 edition) by **Egon Greenberg**: new interface, bug fixes, worldwide search, downloads, offline library, MPRIS and metadata engine.

Based on **Advanced Radio Player** by **Yuri Saurov**, first published on the KDE Store.

Licensed under **LGPL-2.0-or-later**. See [LICENSE](LICENSE).
