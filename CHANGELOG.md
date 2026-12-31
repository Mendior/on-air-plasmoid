# Changelog

## 2026.48

- **A crash of the panel** while a station plays, on Qt older than 6.11.2, is
  fixed. The cause is a bug in Qt, and the widget set it off by asking for the
  song title again and again. The same pattern is also gone from the other
  lists the widget keeps while it runs: the check of stations in search
  results, the cover and logo stores, reconnecting a saved station, the
  retries of a scheduled recording, podcast marks and downloads, and the
  speakers of the combined output. Thanks to ndrco for
  [finding it and sending the fix](https://github.com/Mendior/on-air-plasmoid/pull/17).

- **After a pause or a step back** with "Pause live radio" on, the header names
  the song you are hearing. On most stations it used to keep the one that was
  on when you pressed the button, until you went back to live. Step back from
  an ABBA song into the end of a Queen song, and the header now says Queen.
  The cover, the heart and the download button go by it too. The name goes
  away when the station stops naming a song, for example during talk, and when
  the song ends, if the station says when that is.

- **Recently played** also lists the songs you hear behind live. On most
  stations they used to be left out. The song list of a recording no longer
  misses what goes on air while you are paused or behind live, as long as the
  pause buffer has room. On HitMix the list has the songs you got to hear,
  unless you are about half an hour or more behind live; songs you skipped by
  going back to live, or that had not reached you when the recording stopped,
  are still missing.

- **A recording** no longer stops when the station you are recording is opened
  again from another address, for example a better bitrate or a reconnect, or
  when you press Play on it yourself after an outage. The song list goes on
  too.

- **When a station's clock jumps**, as it can at an ad break, a recording of an
  HLS station keeps all of the sound at its right length. A jump ahead used to
  leave a gap just as long, or nothing at all was recorded after it. After a
  jump back, the file said it was shorter than it really was. A set length was
  missed as well: a recording ended too early or ran on. A jump ahead of up to
  ten seconds still leaves a gap, and an FFmpeg too old for this records as
  before.

- **After a power cut**, a recording the widget saves for you shows its real
  length. Some used to say three hours, or whatever limit you had set, and
  others no length at all. A FLAC recording cut off by a logout or a Plasma
  restart now gets its length too, and after a power cut its broken last piece
  is left out.

- **If you took the widget off the panel** and added it again, a recording that
  was cut off before that is saved too. It used to stay in a hidden folder for
  good. The widget waits until nothing has been written to it for a day, and
  saves it the next time it starts.

- **The song list of a recording** no longer names the same song twice in a
  row. That could happen when a station cleared the name for a moment, or sent
  it again with a cover.

- **Song names** read normally when a station writes them with web page codes.
  `Simon &amp; Garfunkel` is now "Simon & Garfunkel" on screen, in the history
  and in the YouTube search. Codes for accented letters are read as well. They
  all used to stay in the name. When an apostrophe came as `&#39;`, as in
  `Guns N&#39; Roses`, the download button turned down the right video too.
  Ogg and HLS stations, and systems where Qt plays through GStreamer, are not
  covered yet.

- **Two artists joined by a slash** and named before the song are both shown as
  the artist, and the title is just the song. For "Queen / David Bowie - Under
  Pressure" the header used to name Queen as the artist and "David Bowie -
  Under Pressure" as the song. The download button in Recently played and Liked
  songs now searches for the song as well as the two names, except on rows that
  were listed before the update.

- **A song heard again** after an hour and a half shows up in Recently played,
  even when its earlier play is still on the list. If ABBA's "Waterloo" was the
  last song there yesterday and the first one you heard today, today's play
  used to be left out.

- **The sleep timer** no longer leaves the widget's volume turned down when a
  song or an episode ends during its fade-out, or the sound is handed to a
  device. The next turn of the wheel used to save that faded level. A file or
  an episode that is still opening when the time is up now stays stopped too.
  When a device and this computer play together, Stop and the timer now also
  stop a stream that was still reconnecting here. A station or search result
  still on its way when the time is up no longer starts afterwards.

## 2026.47

- **Downloading a song again** no longer silences it. If the song was playing
  from My Music, the new copy used to be written over the file in use and the
  sound broke off. A download is now made ready in a hidden folder and moved
  into your music folder when it is finished, so an unfinished file never
  shows up in My Music either. Two different songs with the same name are both
  kept, the second one as "Home (2)".

- **The right song** arrives when you press download. One shared word used to
  be enough for the search to settle for a video, and quite often another song
  came. Now the title has to match, and the artist too when the station names
  one, and a plain recording is chosen before a concert, a cover or an
  hour-long loop of it. When no result fits, the widget says so instead of
  saving something else. A station's own name or www address is not searched
  for.

- **The panel** keeps moving during a download or a song search on systems
  that limit how much memory Plasma may use. The programs that do the work were
  counted as part of Plasma, and the panel stood still for seconds at a time.
  Thanks to CGA11 for
  [the report and the patient testing](https://github.com/Mendior/on-air-plasmoid/issues/16).

- **Recordings** that were still running when Plasma restarted or crashed are
  saved under their names the next time the widget starts. They used to stay
  in a hidden folder. If earlier versions left some there,
  they appear as "REC Radio" with the date and time.

- **Podcasts** get back the heard marks and resume points that went missing
  after updating to 2026.46. They return when you open a show you are
  subscribed to, unless another of your shows uses the same episode ID.

- **Deleting a station that has gone silent** without closing the connection
  no longer freezes the panel for up to 20 seconds, and neither does clearing
  the search results while such a station is playing there.

- **Slow stations** in your list that take a little longer than 15 seconds to
  answer play again. Every attempt used to be cut off just before they did.
  This needs Qt 6.10.1 or newer, playing through FFmpeg.

- **A saved station that goes silent or is cut off** comes back by itself
  where Qt plays through GStreamer. The player used to stop without a word and
  stay that way. Ogg, FLAC and HLS stations, podcasts and stations played from
  the search results are not covered yet.

- **Picking another station** right after the one before it was cut off, or
  turned out to be full, sticks. If the new one's address was a playlist that
  took a few seconds to open, the old station came back in its place.

- **An alarm** on this computer wakes you even if its station is saved with a
  .pls address. The player used to run on the playlist itself without a sound,
  and since that counted as playing, the built-in tone did not ring either.

- **Starring a search result** you have listened to for a while no longer
  stops it. Play on a result that failed tries it again.

- **The song in the header** goes away when a station says "Unknown" between
  songs, as Boom Radio UK does. The previous song used to stay there, and that
  is what the download button then fetched.

- **Track downloads** in Opus work when you already have the song. The second
  one used to end with "Conversion failed". Songs with a very long title, as
  is common in Japanese and Chinese, are saved instead of failing, and one
  that begins with dots, such as "...And Justice for All", no longer goes
  missing from My Music. Your own yt-dlp settings, cookies and a proxy among
  them, are followed as before, but its archive of earlier downloads no longer
  keeps a song away, and a command set to run on finished files is skipped.
  Broadcasts that are still live are passed over.

- **A download that fails** says why. Running out of time, or a music folder
  that cannot be written to, used to be an "Unknown error".

- **Deleting a file** in My Music works on a touchscreen. The button only
  appeared under a mouse pointer.

- **Hidden leftovers** of a trim or a podcast download that was cut short,
  for example by logging out, are cleared from the music folder when the
  widget starts, once they are two days old.

## 2026.46

- **Simple view** keeps Stations and Playing on screen and hides the rest.
  Switch it on in Settings → Appearance. Switch it off to return to your
  usual layout.

- **Keep the computer awake during playback** is a new option in
  Appearance → Behavior, for local and cast playback. The screen can still
  lock. It needs KDE Frameworks 6.23 or later. Thanks to Andreas
  Bontozoglou (urban-1) for
  [the contribution](https://github.com/Mendior/on-air-plasmoid/pull/15).

- **The last station** is remembered when the widget or the computer starts
  again. Play, a middle click on the panel icon and the media keys used to
  begin with the first station in the list.

- **The panel** no longer gets slower the longer the radio plays. Every command
  the widget ran left its name behind in the panel for good, so the panel took
  more memory and answered later each day until it was restarted. Opening the
  menu of outputs no longer freezes the panel in some languages and sizes.

- **Live radio** comes back much sooner. When a station closes the connection
  the sound returns in about a second, where it used to take ten. A station
  that drops off the air is tried again 3, 8 and 16 seconds later, before the
  usual half-minute wait, and several breaks close together no longer leave
  the radio silent for minutes. A station that refuses the connection or
  sends nothing moves on to its backup address much sooner.
  Vorbis and Opus stations start sooner and no longer fall silent when the
  song changes. The first time such a station is played, one gap of up to half
  a minute can remain. A buffered Ogg stream that stalls or slows to a trickle
  is reconnected, and a FLAC or Ogg station no longer stays silent for good
  when the connection drops during a pause. A FLAC station that was unreachable
  for a moment keeps its buffered playback, and is no longer reported as a
  stream that could not be relayed.

- **Play, Stop and mute** do what you pressed last. Pressing Play twice, or
  while a dropped station is being reconnected, no longer turns it off. Play
  pressed while a station is fading out starts it again. Pausing in the last
  half minute of the sleep timer no longer leaves the next Play without sound.
  A radio you muted stays muted when it reconnects by itself, and an alarm
  still rings. A stopped radio no longer says that it is connecting.

- **Media keys** are carried out at once on every computer. Without the
  optional `inotify-tools` package each press used to wait for up to a second
  and a half, and the widget asked for new ones all day long. The package is
  no longer used. Keys pressed one after another are all carried out.

- **Station recovery** tells you when the directory could not finish a search,
  when it has no other address and when it found only unverified matches.
  Try again, keep the station or search for similar music from either layout.
  A partial reply no longer blocks the next lookup. Ordinary playback and
  previews no longer switch to another broadcaster on the strength of a name.
  A station that failed two checks at least a day apart within 30 days gets a
  small indicator, which goes away when it plays again. The dates are kept on
  this computer.

- **HLS stations** usually start within a second or two. The first one after
  you log in often used to take over six. Song names and covers show up
  when the station sends them, and the best of its qualities is played and
  recorded. Stopping or changing such a station could take the whole panel
  down with it, and that is now much less likely. A station that sends its
  sound in bunches no longer loses parts of a recording or a pause.

- **FLAC stations** above 3 Mbit/s build a little more audio at startup to ride
  out short network delays, so they can start about a second later. On Air
  recognises Ogg FLAC at stream addresses such as `/live` that give no hint of
  the format, and keeps playing when the song changes there.

- **Song titles and covers** arrive with the sound, where they used to take
  five seconds or more on many stations, and stay in place while the widget
  changes how it plays a station. On 192 kHz FLAC stations each song has its
  own name and cover, where the previous song's used to stay. Pausing a FLAC
  station near the end of a song no longer cuts off the rest of it.
  Watching for the next title takes far less processor time, and a cover is
  downloaded once instead of twice. Adverts and jingles sent as titles stay
  out of Recently played. Stations with an older TLS setup, and SHOUTcast ones
  that answer `ICY 200 OK`, show their songs. Letters garbled by a station
  that encodes them twice are repaired, and stray spaces are gone. A FLAC
  title keeps its artist when other tags come in between.
  Covers are found for "Pink" and "Kesha", and when a station writes "&"
  where the catalogue has "und", "och", "et" or "y". If a stream sends a web
  page as its cover, the player can show the station logo instead.

- **Pausing live radio** needs 500 MB of free disk space to begin with, and
  stops keeping sound before the disk gets fuller than that. The room is
  judged by what the station was seen to write, not by a guess. A pause
  behind live survives a dropped connection. Switched on while an HLS station
  plays, it starts that station over once.

- **Recordings** appear in the library once the file is closed. Two widgets
  can record the same station at the same time. A waiting programme starts
  as soon as the recorder is free, and Stop works when a stream goes quiet.
  Deleting a recording also removes its track list.
  FLAC stations that start a new stream for each song are joined into one
  file of the right length when the recording ends. The REC counter follows
  the clock, also after the computer has slept.
  A station saved as a `.pls` or `.m3u` list can be recorded, and so can one
  that sends AAC from an address ending in `.mp3`, as an `.mka` file. A
  scheduled recording reaches its station the way playback does, so an expired
  certificate on an old saved address no longer costs you the programme.
  Deleting a schedule while it records ends it on time.

- **Track downloads** find the song in about a second. The search used to open
  all five results before picking one. That took over ten seconds and could
  run out of time with "YouTube did not answer in time".

- **Podcasts** keep the queue, listening position and played marks separate
  for each show, even when two publishers use the same episode ID. A failed
  automatic download gets one more try on the next successful feed refresh.
  An empty reply or a sign-in page can no longer replace a saved episode.
  A short network outage no longer empties Up next, and one broken feed no
  longer stops the others from refreshing.
  New episodes are not downloaded by themselves on a metered connection.
  Your own click still downloads, and the held ones follow when the
  connection is an ordinary one again.
  When you delete the last downloaded episode you are back at your shows.
  Podcast downloads in My Music opens the downloads even if a show or a search
  is open. While an episode plays, its two buttons stay in view at the default
  size, and the seek bar no longer fills with tick marks.
  After a jump within an episode or a recording, the bottom line no longer
  stays on "Connecting…" while the sound plays.

- **Volume, alarms and timers.** The wheel turned down to zero stays muted, a
  mute holds while a station fades in or the sleep timer fades out, and Play
  after a mute brings the sound back. A podcast alarm rings even when that
  episode is playing already, and the notification has a Stop button. An
  output picked for On Air alone is unmuted for the alarm, the way the
  system's own output is. Any minute can be typed for an alarm or a recording.
  An hour of 25 is no longer turned into another time, and removing either
  asks for a second click.

- **Speaker sync** stops an active measurement when you switch to tuning
  by ear. Stopping a measurement preserves muted speakers. Changes to the
  speaker group take effect even if a recording interrupts the check.
  The group stays up while another app plays through it. Taking it down could
  make that app suddenly much louder.
  Switching it off no longer leaves the remaining speaker louder than the
  group was, and an output you picked while the group played stays picked.
  Deleting the station that plays on a cast device stops the device.

- **Searching for stations** no longer leaves their streams downloading in the
  background. Restart Plasma once after the update to end the ones an earlier
  version left behind. A pinned country or a search such as `Jazz in Finland`
  now filters saved stations as soon as you type, and a short search such as
  "u2" says how to search the web.
  A second click on a preview can cancel it while the playlist is opening.
  Adding or removing another station leaves a preview connected. When the
  stream of a station you are trying out ends, the widget looks for it again
  and no longer just goes quiet.
  Stations that share a server all get their check mark, and a check can no
  longer replace an address that works. Station checks now need curl 8.4 or
  newer. With an older curl no station is removed, marked or moved.

- **Find a song on air** picks up the words you typed in the station search.
  You can see how recently each song was confirmed. A newer title on the
  same stream takes precedence over an older listing at a higher bitrate.
  Choosing a song on a station playing behind live takes you back to live.
  A change in the spelling of an apostrophe no longer cuts a recording short.

- **Station addresses** with `%3d` or a space in them, several BBC ones among
  them, stop on the second click again. Their backup address and higher
  bitrate work as well. A `.pls` or `.m3u` address that turns out to be the
  stream itself starts at once, without the wait of four seconds. Stations
  sharing a stream can keep separate names, countries and controls.

- **Station logos** are shown whole and sharp, at no more than twice their
  own size. One that would vanish into a light or dark theme gets a backing.
  A missing logo appears as soon as it is found, several stations are looked
  up at a time, and a station you add is looked up right away. Tiny and
  strip-shaped logos give way to a square one from the station's own
  website. Logos and covers that failed while the network was down are asked
  for again when it returns.
  Editing or reordering stations during a logo search keeps each picture with
  its station, and a logo you chose yourself is kept.
  Retro FM, Relax FM, Duo Gold and Duo Hitmix can replace a shared network icon
  with their own artwork. REYFM, .977 Country, Ретро FM and DFM can load their
  logos directly from the broadcasters, and Atma FM from its player.

- **Long station lists** open without freezing the panel. Starring, moving or
  removing a station is quicker, and logos are saved again on lists of well
  over a thousand stations. Apply in the settings keeps the station you are
  listening to, unless you removed it, hid it or changed its address.

- **The popup** no longer deletes a station, a recording or a downloaded
  episode on a double click, and Enter held down on a trash can does nothing
  more than the first press. The icon on a red button can be seen again.
  Names have the whole row until you point at it: the drag handle is now at
  the right end of a station, and Up next beside the play button of an episode.
  The arrow keys move through your stations as soon as the popup is open, and
  Enter plays the chosen one. Ctrl+F goes to the search field of the page in
  front of you, and Tab and Space no longer reach the pages behind it.
  The station list stays where you were reading when a row goes or a logo
  arrives, and a station you are dragging stays in hand. Stretching the window
  no longer slides the pages sideways.
  In light themes the text on the Playing page can be read over any cover.
  Search results and timer cards stay clear of the scroll bar, the two lines
  of a found station no longer lie on top of the next one with large fonts, and
  a long name stands still once there is room for it. Long words, large fonts
  and small windows keep every button in reach. The panel tooltip no longer
  covers the open popup. The background light moves only while a station plays,
  and the recording dot blinks and is much easier on the processor.

- **Settings** pause the widget while you listen to a station on the Search
  page, or stop it if the station cannot be paused, and wait for you to press
  Play. A cast to another device carries on. What you type into a number box
  replaces the old number. 90 minutes used to come out as 9, and 55 typed into
  an alarm volume of 40% as 100%. An alarm or a recording lists every station
  under the name you see in your own list.
  Every control has a name for a screen reader. Enter confirms the station
  dialog, which says what is still missing. Rows no longer move under the
  pointer when a message appears or a logo is found, where a click on Remove
  could take another station. Lists of thousands of stations open at once, and
  an exported list is read back before it is called saved. The settings say
  when the folder for recordings cannot be written to.

## 2026.45

- **More places to find a station.** Station search in the popup and in
  Settings can also browse IPRD, the Icecast directory and laut.fm. The extra
  directories are cached on the first search. When two directories list the
  same stream, their station and audio details share one result. Appearance
  can hide the extra directories.

- **Search by bitrate or codec.** Searches such as `Finland 128 kb/s`,
  `6000+ kb/s` and `FLAC` use the directory's audio information. Settings
  shows the full codec and bitrate, and shows and saves bitrates in kb/s even
  when the directory reports bits per second. Settings search understands a
  station name followed by its country. Finnish stations with a known fixed
  AAC stream can be found by their bitrate even when the directory leaves it
  blank.

- **Search that keeps its place.** Station search accepts the words in either
  order. An exact station name comes first among saved search results, and a
  saved station is still found when two letters are swapped. Changing the
  query clears the previous directory results before they can be selected.
  Loading another page of results keeps the list at the station you were
  reading. Search history and genre suggestions scroll in a small window so
  the stations below them stay within reach. Adding a hidden station from the
  directory restores the matching entry.

- **Stations whose address went away.** Search tries a station's original
  address when a directory link has gone away, and results with confirmed
  missing addresses disappear. A saved station's country and audio format help
  identify a suitable replacement. Saved Sky Media and Pleier stations can use
  the broadcaster's current stream when an old server address expires, and
  returning to a station can reuse an alternative that already played.
  Relative links in redirected playlists use the final playlist address.
  Automatic quality selection can choose a high-bitrate FLAC stream and
  retries after a directory outage.

- **Find a song on the radio.** Appearance has a new option, off by default,
  for live song search. Search by artist or title, compare reported bitrates
  and listen to a current match. On eligible MP3 stations, listeners can save
  the next matching broadcast to My Music. Song recording can trim spoken
  introductions and endings on this computer: My Music keeps the broadcast
  and adds a separate listening copy when the spoken passage can be
  distinguished from the music.

- **FLAC radio.** FLAC playback uses the duration of complete audio packets
  to decide when enough sound is buffered. High-bitrate FLAC stations can
  build a short reserve of playable audio at startup, and the wait takes time
  already spent opening the stream into account. Stations that connect
  quickly can build a little more audio before playback to cover short gaps
  in delivery. When a station starts a new FLAC stream between songs, the
  player finishes the old stream and opens the next one on the same station
  connection. This also handles changes in sample rate, channel count and bit
  depth. A station previewed from search plays on across such a change, and a
  muted widget or a fading sleep timer keeps its volume there. When a FLAC
  server reports that all listener slots are taken, the player shows when it
  will retry the saved station. A full station stays
  available in search results, and choosing another station cancels the
  pending retry while the new playlist opens. A station's HTTP error page is
  kept out of the decoder when the connection is retried. The player and
  footer show the average encoded bitrate of buffered Ogg FLAC radio. When
  only the station catalog supplies a bitrate, both views label it. Switching
  time shift on while Intense Radio FLAC is playing keeps the audio going.
  A FLAC station whose address sends every listener on to another port of
  the same server is asked there directly from its second start on. Radio
  Club 80's 4.5 Mbit/s stream had its first half megabyte after 1.6 s
  instead of 2.2 s that way. If that port stops answering, the saved address
  is used again.

- **Radio Paradise.** Four Radio Paradise FLAC streams start through the
  relay immediately, as does Groove FM's 256 kb/s stream. Previously saved
  Radio Paradise FLAC addresses now show the title and cover from the
  matching mix. The audio still plays from the saved address. A replacement
  stream for Radio Paradise keeps the selected mix.

- **Ogg and Vorbis stations.** Ogg FLAC stations and TheRadio.CC's Vorbis
  stream start on the relay. TheRadio.CC starts as soon as the relay has
  enough Vorbis audio buffered. A jump in the station's timestamps no longer
  inserts silence after the first notes or cuts a timed recording short.
  Pausing an Ogg station on the local relay resumes at the same point.
  Resuming a paused Ogg stream keeps the listening position when the decoder
  briefly reports a length of zero. Going back to live from a paused FLAC
  station starts the broadcast again. While playback is behind live, the
  title on screen is no longer replaced by the song that is on air at that
  moment, and a mute or the sleep timer's fade holds while a FLAC or Ogg
  station plays from the pause buffer.

- **HLS stations.** HitMix and other HLS radio stations support live and
  scheduled recording. With time shift on, pausing HitMix keeps the next
  audio packet ready for Play. HitMix, Loop and Radio Suomipop can start as
  soon as their first audio is buffered. HitMix starts at the current
  broadcast when previewed from station settings, skipping the silence caused
  by the timestamps in its live playlist. Loudness matching can measure live
  HLS stations such as Finland's HitMix with time shift on or off. With time
  shift on it reads the buffered audio. HitMix's footer shows playback and
  the bitrate of its fixed AAC stream even when the decoder stays in the
  loaded state.

- **Songs and covers from the broadcaster.** Radio Nova, Iskelmä, FIP, ABC
  Jazz and triple j NSW can show the song and album cover from the
  broadcaster's playlist. Ten Finnish Supla stations can show the artist and
  song, including the version in the title. HitMix, Aito Iskelmä and Radio
  Rock use the song's published end time, and a temporary outage keeps the
  current song on screen until that deadline. Finland's HitMix checks the
  playing audio against the station's song times before showing its cover,
  and clears the previous song and its artwork when the broadcaster marks the
  song as finished. A song cover supplied by the station takes priority over
  a catalog artist photo.

- **Covers.** Cover lookup distinguishes concert and remix versions. Groove
  FM's spelling of Earth, Wind & Fire now finds artwork for the matching song
  in the music catalogs. Podcasts use the episode artwork in the player,
  playback queue and downloads when available. Switching from a local song to
  a station clears the local song's artwork. The album cover zooms from its
  place on the Playing page and stays open when the next cover loads. It
  changes size immediately in power-saving mode or when desktop animations
  are disabled. Switching between wide and tall covers avoids downloading the
  old image again.

- **Station logos.** Radio Club 80, Supla and Jouluradio stations show the
  broadcaster's individual channel logos in the station list. Raadio Elmar,
  Elmari Kuld, Elmari tantsuõhtu and Elmari ballaadid show their own orange
  station logos in the saved list and in search results. A manually chosen
  logo is kept. Logo refresh prefers the channel artwork for Sky Plus, Retro
  FM and Relax FM over their shared network icon. When a saved logo breaks
  and the directory has no replacement, the widget looks on the station's
  homepage. A newly recovered station logo now appears in the open player as
  soon as it appears in the station list. The station list fits wide logos
  and keeps the logo visible while a station plays. Station logos keep their
  proportions on Qt 6.12.1 when the picture address has no file extension,
  and logos from Wikimedia Commons use a supported thumbnail size.

- **Recordings and downloads.** Recording and track download notifications
  can take you directly to the saved file in My Music. The file is
  highlighted and ready to play. My Music shows new recordings at the top as
  they arrive, and playing a saved recording uses the file's own bitrate when
  available. YouTube downloads keep the mix named by the station. If the
  search only finds other versions, the player shows the closest result and
  skips the download. YouTube audio downloads can embed the cover in an Opus
  file on systems without Mutagen. If the picture is unavailable, My Music
  keeps the audio and the download notification tells you the cover is
  missing. A failed or timed-out YouTube search shows the reason in the
  download panel. Song-title cleanup runs Claude Code with its tools
  disabled.

- **Alarms and timers.** One-time alarms and recordings keep their scheduled
  day across a clock change. Waking during a recording captures the time
  left, also in the final minute of a scheduled programme. An alarm now sets
  a timer for its start time, alongside the regular wake-up check. Scrolling
  the Timers page keeps the selected station, time and repeat options. The
  arrow buttons and keyboard still change the selected value.

- **Podcasts.** Two podcast feeds can share an address and select different
  shows through the query string. Episode notes display escaped HTML as
  readable text. The episode list uses the duration reported by the player to
  show how much listening time remains. When the duration is unknown it shows
  where to resume.

- **The station list.** Editing a station keeps changes to the list order
  made in the popup. Removing another station that shares its stream address
  keeps the current station playing. Station backups preserve long addresses
  and report entries that exceed the import limit. The station list shows the
  connecting state until playback advances and while a station recovers. The
  Add and Edit dialogs take an address pasted without `http://` and keep OK
  disabled for text that is not an address.

- **Smaller fixes.** Pausing a live stream that has stopped sending audio
  keeps the panel responsive, and Play can still resume from the saved
  buffer. After resuming from a radio pause, the footer keeps showing
  playback and bitrate as the pause buffer grows past the duration first
  reported by the player. Opening the output menu reads the current system
  volume. Closing it stops the regular checks unless a connected device
  follows that volume. The plain colour theme pauses its hidden animations,
  and a minimized player does less background work. Failed cover requests
  expire, and a clock adjustment no longer leaves automatic speaker
  correction waiting on a timestamp in the future. A FLAC station that is
  still connecting when the network comes back is no longer stopped.

## 2026.44

- **Pause live radio, and step back thirty seconds.** With "Pause live
  radio" on (Automation page), an MP3 or AAC station is now kept as a buffer
  that slides along with the broadcast: the last minutes, up to the length
  you set, are always there. Play continues where you paused. Two new
  buttons beside the "behind live" pill step thirty seconds back and
  forward, and the step back works straight from live radio, so a sentence
  you missed is one press away. A pause that lasts longer than the buffer
  holds ends the buffering: Play still starts where you paused, plays what
  was kept and then returns to live, and a radio that was paused and
  forgotten no longer goes on downloading. A stream that stops sending for
  half a minute gets a fresh buffer when it comes back, instead of a place
  that has drifted. FLAC and Ogg stations keep the pause they had, and a
  short pause on one of them no longer ends in a jump back to live a few
  seconds after Play.

- **The player in a window of its own.** A button in the popup's header
  moves the player into an ordinary window that you can move, resize and
  leave open beside your work. The popup then says where the player went
  and offers to bring it back; closing the window does the same. It is the
  same player, not a second one: the list stays where you scrolled it, an
  open menu stays open and the music does not skip. The window remembers
  its size and comes back after a restart if it was open. Where it stands on
  the screen, and whether it stays above other windows, is up to your window
  manager: on Wayland a widget can set neither.

- **Stations at the same loudness.** A new option under Appearance, in the
  Audio section: "Even out loudness between stations". It is off unless you
  turn it on. With it on, the widget listens to a saved station for twenty
  seconds, at most once a day, and turns down the ones that are louder than
  the rest, by 15 dB at most; nothing is turned up. A change while you are
  listening takes eight seconds, and the volume slider stays where you put
  it. A cast device that plays along is left alone.

- **One volume for this computer and a cast device.** When a television or
  a speaker plays together with this computer, the volume slider and Mute
  move both, and the device's own row sets the balance between them.
  Ticking or unticking "This computer" no longer changes the device's level,
  and leaving a quiet room no longer turns a device up. The volume row in
  the output menu now says what it turns: System volume, On Air volume or
  Device volume.

- **A right-click menu on the panel icon.** Play, Pause or Stop, whichever
  the big button would do, then Next station, Mute and "Sleep in 30
  minutes".

- **Episodes and files pause.** The big button pauses a podcast episode or
  a file from My Music instead of stopping it. The page keeps showing what
  is paused, Play continues it, and Next and Previous on a keyboard or a
  headset step inside the paused episode instead of starting the radio. An
  episode dragged back to its start begins at the start.

- **FLAC stations start without the long silence.** The widget now reads
  what a stream is from its first bytes instead of from the look of its
  address. An Ogg FLAC station at a bare address used to begin with about
  six seconds of nothing; it starts in under half a second now, and a
  station the directory mislabels as FLAC or Ogg plays instead of staying
  silent.

- **A station that stops sending comes back by itself.** When a stream
  went quiet in the middle of a song, because the server closed the
  connection or simply sent nothing more, the widget could go on showing
  Playing over silence until you pressed Stop and Play. It now notices
  that the stream stands still and connects again: about ten seconds
  after a closed connection, about half a minute into one that hangs.
  An alarm is held to more than that: if its station falls silent in the
  first half hour and does not come back, the fallback tone rings
  instead of the silence going on.

- **Casting says what is true.** A device that refuses the stream is no
  longer shown as "Casting to …" over a silent room: the footer says it
  could not be cast to and the big button offers Play. Unticking the one
  device that played ends the cast even while another, refused one is still
  ticked. A television that was busy with something else is no longer taken
  for one that started the station: the widget now checks that the device
  really holds the stream it was sent. A device that turns down one
  station's address while it plays others, as some network radios do with
  HTTPS streams, is said to be unable to play this station, with a mark on
  its row in the output menu, instead of "Could not cast". With two
  devices ticked the footer names the ones that play, and the volume
  slider and Mute no longer reach a ticked device that is not playing the
  stream. And a device is sent the album cover when the station already
  playing has one, instead of the station's small list icon.

- **Scheduled recordings start on the minute.** A scheduled recording could
  begin up to half a minute late and came out that much shorter. It starts
  at its own time now.

- **Speaker sync.** Cancel pressed right after a calibration was started
  now cancels it; it used to miss a calibration that was still reading the
  speakers' volumes, which then ran anyway. A rebuild of the speaker group
  that answered late can no longer leave a speaker with two delays at once.
  The automatic check no longer mistakes a slow answer from the sound
  server for a speaker's delay. If the session's temporary folder is
  missing, the speakers still get their volume back after a measurement.
  And the output box shows the output in use again after the speaker group
  was switched off and on; it used to read "System default output". While
  a calibration runs, its Stop button stands where the Calibrate button
  was instead of further down the menu, and the first round is named
  after the sound it really plays.

- **The cover, larger, and links for the artist.** A click on the cover
  shows it at the size of the player; another click or Esc closes it. A
  small menu in the cover's corner searches for the artist on Last.fm or on
  Discogs in your browser, as asked for on the KDE Store. Nothing is looked
  up until you click. Switching online cover lookup off now also ends a
  lookup that was under way. A picture that is not the cover of the song
  on air says so: when no catalogue has the song, the artist's picture or
  the sleeve of another of their records is still shown, now with a small
  label, and the lock screen and a cast device get the station's logo
  instead. Every catalogue is asked for the song itself before such a
  picture is taken. A small station logo is no longer blown up into a
  blur by the larger view, which stops at twice a picture's own pixels as
  the screen counts them, and covers from iTunes are fetched at 600
  pixels, so they stay sharp on a high-resolution screen.

- **Languages.** A number of devices now takes each language's own plural
  form; Polish, Ukrainian and Finnish read wrongly before. A few texts said
  more than is true and were corrected: the automatic sync check is not
  inaudible to everyone, and it keeps a short recording for the length of a
  check before deleting it.

- **Smaller fixes.** A key held down is one press, so M no longer flickers
  between mute and sound. The footer no longer reads "Connecting…" over a
  station that is playing but sends no titles, or over one played back
  from its buffer. Stop is silence also while a search result is
  still on its way to sound. "Show more" runs on to the 300th result and
  goes on into a genre whose first page was all stations you already have.
  A station is moved to another address for silence only when the silence
  was unbroken. The settings search no longer asks again and again for an
  answer that is no list. A paired Bluetooth speaker and its Forget button
  can be reached with Tab, and a podcast show or a found episode opens from
  the keyboard. A recording started right after one was called off records
  its own station. Play on a keyboard is offered whenever it can do
  something, also with no station saved.

## 2026.43

- **The panel can show what is playing.** A new option under Appearance,
  in the Panel section, writes the artist and the title next to the panel
  icon: on two lines where the panel is tall enough, on one where it is not.
  You choose how wide the text may get. The text stays put through a
  reconnect instead of jumping in and out. The option is off unless you turn
  it on, and with it off the widget takes exactly the room it always took.
  Contributed by DarthRidar on GitHub. Thank you!

- **A stream that moved to another server is found where it went.** Some
  networks move a station's stream between their own servers. The saved
  address then answers "not found" while the station plays on next door,
  and the directory does not know yet. The widget now looks for the same
  stream on the station's own network before it gives up. Retro FM and the
  other Sky Media stations that went quiet for this reason play again
  without anything being changed by hand.

- **One failure no longer moves a station.** A saved address that fails is
  tried once more before anybody is asked where the station went: an encoder
  restarting looks like a dead stream for a few seconds. When another
  address has to stand in, the list is rewritten only once the old address
  is proven gone, which means its server says so five minutes on, or nobody
  has answered there for fifteen. An address that answers again keeps its
  place. Alarms and scheduled recordings follow a station that really moved,
  and a recording that is running when it moves keeps its schedule.

- **Search keeps to what you asked.** "rock in the uk" stays inside the UK,
  and "uk" and "usa" are understood in the settings search too. A station
  whose name holds a country word is found when the country itself has
  nothing. The first search after a start reads a country the way every
  later one does. A station you already have is recognised by its directory
  record, not only by its address, so it is not offered a second time after
  it moved. A saved station that the directory finds by its country or its
  genre now stays on the list; it used to drop out of the results and out
  of sight. "Show more" no longer goes missing when part of a page was
  stations you already have. Typing a query again dims the stations already
  found dead. A
  search among the favourites that finds nothing says "No matching
  stations" instead of "No favorite stations yet", a chip for "r&b" reads
  r&b, and with the search field switched off, typed letters no longer
  filter the list where you cannot see it.

- **Covers arrive sooner and miss less.** A new song's cover no longer
  waits out a pause that was only meant for titles that flicker; on the
  station it was measured on, the cover now follows the title by about half
  a second where it took close to two. A lookup that timed out is asked once
  more while the song plays. A one-word artist no longer takes a longer
  namesake's sleeve, "feat." on the air and "&" in the catalogue count as the
  same performers, and a year or a mix in brackets no longer hides the
  record. Opening the popup asks for the title at once. Ogg and FLAC
  stations that spell their title fields in lower case, or name the album's
  artist too, show the right title and artist.

- **Alarms on the night the clocks change.** An alarm set for a time inside
  the hour that spring skips rings that day, an hour later by the clock,
  instead of the next day. A weekly alarm just after midnight keeps its day
  in countries that change their clocks at midnight. A podcast alarm with no
  episode on disk rings the chime, also over something that is playing.

- **Recording.** A scheduled recording the machine slept through is stopped
  at the end of its window and reported as interrupted, not left running
  and called saved. One that was slow to connect still runs its full
  length. A recording stopped in the first moment of starting up no longer
  begins anyway, and one whose time ran out with only a fraction of the
  audio is reported as interrupted, with the length it really has. A late
  answer from a recording you cancelled is no longer taken for the next
  one's. The length box steps in half hours again and takes a typed value.

- **Podcasts.** Episodes with long Cyrillic or CJK titles can be downloaded.
  Episodes keep their date when the feed names its time zone, and a feed
  that lists oldest first shows its newest episodes. One bad answer from a
  feed no longer moves the subscription to a show of the same name. The
  wake-up popup of a show opens inside the window on a narrow widget.

- **Playback.** Starring a search result or removing a station no longer
  stops a My Music file or a podcast episode that is playing. A station
  playing through the local relay that was stopped by a change to the list
  no longer starts again by itself. A connection cut while a title was being
  fetched no longer switches that station's titles off. A playlist station
  on the home network plays. A wheel step during the sleep timer's fade no
  longer saves the faded level as your volume. A seek sent by the desktop's
  media controls for an episode that has just ended no longer moves the
  next one, and a DLNA speaker that refuses to stop is reported instead of
  being called stopped.

- **The station list and its logos.** Importing a file that is not a station
  list no longer empties the list, and an import that had to leave rows out
  says how many. A station's page on TuneIn or Facebook no longer gives it
  that service's icon, and an error page is no longer saved as a logo. Logos
  found by "Fetch missing logos" survive a change the popup makes to the
  list meanwhile.

- **Small things in the popup.** Escape closes the popup also with the
  Stations tab switched off. A station name too long for its row passes
  whole under the pointer. A dragged station shows the place it has reached.
  A station's name is shown in a notification exactly as written, "<" and
  "&" included. A file playing from disk no longer shows the red "Check
  internet connection…".

- **Translations.** All thirteen languages are complete again. Some of the
  retry settings and two notices had been in English since 2026.42.

## 2026.42

- **Song titles and covers are back where a certificate ran out.** The
  Estonian stations of Raadio Elmar, Kuku and Duo play from servers whose
  certificate expired in October. The player never checked it and kept
  playing, but the title reader refused those servers, so their songs had no
  titles and no covers. The reader now lets a certificate past its date
  through when everything else about it is right: who issued it and which
  server it is for. On a system whose urllib3 is older than version 2 the
  reader still checks the dates, and these stations stay without titles
  there.

- **A station that moves is followed to its own address.** When a saved
  station's address dies and the widget finds the station again in the
  directory, it now prefers the address the station gave the directory, when
  that is a stream on the station's own domain, over the short-lived server
  the directory last checked, so the station does not go quiet again when
  that server is replaced. A station that only came back on the address it
  already had is no longer reported as moved.

- **A station without a logo gets the one on its homepage.** When the
  directory has no logo for a saved station but knows its homepage, the
  widget looks there once a session, never on a metered connection or a
  local network address, and keeps the best picture it finds, a square one
  before a banner. On a page of a service that hosts many stations it takes
  only the station's own picture, not the service's icon. Raadio Kadi shows
  its own logo now instead of its initials. Fetch missing logos in the
  settings also keeps the best picture a homepage has rather than the first,
  and Re-fetch all keeps a logo unless it finds a better one, or the old one
  no longer loads.

- **More songs find their cover, and fewer find the wrong one.** Stations
  that send the title before the artist (the walmradio stations, Virgin
  Radio Classic Rock) are read the right way round, and a song sent title
  first elsewhere still finds its cover. A stray backtick or a missing full
  stop no longer costs a cover. Kaaosradio's own name is no longer taken for
  the artist, and a line that names no artist asks nobody for a cover. A
  picture of the artist is only shown when it carries the artist's own name.
  A song no catalogue knows can show a sleeve of the same artist instead of
  the station logo.

- **The settings and the popup no longer undo each other.** With the
  settings open, a station removed there came back as soon as the popup
  changed the list, a station the widget moved to a new address dropped to
  the bottom of the list or showed up twice, and OK in the Edit dialog
  wrote back what the dialog had first shown, undoing a move or a logo
  found in the meantime. The settings now keep what you changed and take
  the rest from the popup. Their search also knows a station you already
  have by any of its addresses, so it is not added twice.

- **Search results that play are no longer marked as not answering.** The
  widget checks each result before you click it, and some servers (SomaFM's
  among them) refused that check while playing fine, so working stations
  were dimmed and sunk to the bottom of the list.

- **Search understands a little more.** Country names in Finnish, Swedish
  and German (Viro, Estland, Finnland) and the Estonian names for Greece,
  Mexico and Czechia list that country's stations. "raadio2" finds Raadio 2,
  "Raadio 2" no longer lists Vikerraadio and Raadio 4 for the 2 in their
  "128 kbps", and "techno berlin" asks for techno stations in Berlin.

- **A station that does not answer says so until you move on.** When a
  search result does not play, the explanation now stays under the player
  until the next play or stop, on two lines if it needs them, instead of
  vanishing after five seconds half cut off.

- **A station saved as a playlist file keeps its name.** If the station
  list changed while a .pls or .m3u station was starting, it could play
  with no name, and a click on its row started it again instead of
  stopping it. Deleted while a retry was starting it, it no longer starts.

- **The bundled stations.** Deep House Lounge stopped answering and is
  replaced by SomaFM Beat Blender, and REYFM and Dance Wave use the
  addresses the directory lists for them today. Every bundled station now carries
  its directory identity, so it can be found again if it moves.

- **Plasma 6.8.** The chapter and output pickers no longer trip a layout
  loop in Plasma 6.8's combo box.

## 2026.41

- **A radio left on overnight stays off, this time on every road.** 2026.40
  said a night asleep would not bring the station back, but only one of the
  ways back checked. If the stream was found dead only after the machine woke,
  the station lookup, the bitrate fallback or the FLAC and Ogg relay could
  still start it again. Each of them now asks how long ago the station was last
  heard. The widget also notices by itself that it has been asleep, and after
  more than about twelve minutes it ends the play order within seconds of
  waking.

- **The About page credits Yuri Saurov for what he wrote.** On Air grew out of
  his Advanced Radio Player, and the About page listed him as a second author
  of this edition. It now says "original: Advanced Radio Player", and the
  licence reads LGPL-2.0-or-later.

## 2026.40

- **A stop you can reach.** On a station the widget is able to pause, the big
  button was a Pause and nothing on the Playing tab meant off — and a pause is
  not off: it holds the connection open and keeps filling the buffer. There is
  a Stop beside the skip buttons now, and it appears whenever there is
  something to stop, including while a quiet station waits for its next try
  and the footer says "Reconnecting…".

- **A radio left playing overnight does not come back on by itself.** If the
  machine went to sleep while a station was on and the network returned in the
  morning, the widget could start it again hours later. How long a quiet
  station may be retried is now measured against the last moment the widget was
  awake with sound running, so a minute with the lid shut still comes back and
  a night does not.

- **A media key does one thing.** One press of Next could walk through five or
  six stations, and Play/Pause could stop and start the radio three times over
  before it settled on stopped. Every press is obeyed once now, also when the
  connection to the media keys has just been started again.

- **A stopped radio sends no blank title to the media controls.** With nothing
  playing, the desktop's media controls were handed a single space as the
  title and the album. They get no title at all now.

- **Play brings back the search result you just stopped.** Try a station from
  the search, stop it, press Play, and the first station of your list came on
  instead. The Play button, Space, the panel's middle click and the media keys
  all bring back what you were listening to now.

- **The footer says "Reconnecting…" while a station waits for its next try.**
  Between two retries it went back to "Choose station and enjoy…" under the
  station's name, which looks like a widget that has given up. Once the retries
  are spent you get the usual line again.

- **A widget that dies does not leave the stream downloading.** If the widget
  was killed or crashed, the buffer behind timeshift and the relay went on
  fetching the station for up to an hour, a FLAC one at about 128 KB a
  second. It stops within a few seconds now, and the next start clears
  whatever an older session left.

- **A station that says its own name keeps its own logo.** When a station sent
  its name or a web address in place of a song title, the widget looked it up
  as a song and could put a stranger's album cover over it.

- **The history keeps the songs.** A station that takes turns between two
  slogans filled all thirty rows with them in a few minutes. A line the station
  already sent in its last ten rows is not added again, and neither is its own
  name or a web address.

- **The REC counter starts when the recording does.** It counted from the
  click while the recorder was still connecting, so a recording could say 1:18
  and hold 54 seconds. It says "Connecting…" until the file is there.

- **The podcast search says when nobody answered.** With the connection down
  or the directories out of reach it said "No shows found", as if the show did
  not exist. It says the directories could not be reached now and offers Try
  again, and the episode list does the same.

- **The Bitrate chip sorts the whole list.** A search of more than one word
  came back as two blocks, each sorted on its own. It is one list from the
  highest bitrate down now, the rows "Show more" brings included, and stations
  that turned out dead stay at the bottom.

- **Trending now and Popular in… show what they found.** The results landed
  below all your saved stations and the view did not move, so the tap seemed to
  do nothing. The view goes to them now.

- **The empty favourites view points at the star.** It asked you to tap a
  heart, but the heart on the Playing tab likes the song and keeps it in My
  Music. A station becomes a favourite with its star.

- **The station settings are not marked as changed when nothing changed.** With
  the settings open, the Apply button could light up as soon as the popup
  fetched a few station logos, and closing the dialog asked about unsaved
  changes.

- **A page of the settings' station list that failed is asked for again,** after
  2, 4 and 8 seconds and from another mirror each time, instead of waiting for
  a scroll that might never come.

- **LIVE can be read on Breeze and Breeze Dark.** The red on its tinted pill
  came out around 3:1; the pill is solid now and the red clears 4.5:1 on both.

- **The Tries box keeps one width.** It grew and shrank with its number, so the
  arrows moved under the pointer and seven clicks up from 0 ended at 1.

- **The download folder hint names the real folder.** It always said
  ~/Music/OnAir, also where the music folder is called something else.

## 2026.39

- **A podcast speed you choose now survives a restart.** Tapping 1.25x worked
  and kept working for the rest of the session, so nothing looked wrong — but
  the setting was never written down, and every show was back at 1x the next
  time you logged in.

- **A tab you switch off stays off.** Hiding the Stations tab still handed you
  the Stations page at every login, with nothing highlighted in the tab bar
  because the button it would have highlighted was hidden. Hiding Stations or
  Playing while you were standing on that page did nothing at all.

- **The fix in 2026.38 reached only half the road.** Giving up on a station that
  has gone away was meant to end the play order as well, so that nothing could
  put the station back on hours later. It did — but only once the retries had
  actually been running. If you had turned the retries off, the widget bailed
  out one step earlier and left the order standing. That is the out-of-the-box
  setup, since following a station to its new address is on by default, so the
  very setting offered as the cure could still let a station that died in the
  night start again at the next flicker of the connection. Both roads end the
  order now.

- **The settings text no longer promises more than it delivers.** It said that a
  connection dropping and coming back resumes either way. Once the widget has
  given up on a station that is no longer true — and it should not be, because
  staying quiet afterwards is the entire point.

## 2026.38

- **A station that has gone away is left alone.** The last version added a
  switch for the retries, and on-or-off turned out to be the wrong shape for
  the question. The widget cannot tell a stream that dropped from a station
  that has shut down for good — most stream deaths arrive with no error at
  all, the sound simply ends — but it does not have to. Something that really
  dropped answers again within a minute or two; something that has gone never
  answers. So the retries now have a limit: three tries over roughly three and
  a half minutes, and after that the station is left in peace. If you preferred
  it knocking indefinitely, set `autoRetryKnocks` to 0 in the widget's
  configuration.

- **Giving up also drops the play order, and that is the half that mattered.**
  The resume that follows your connection coming back reads that order and
  nothing else, so an order outliving its retries could put a station that died
  at three in the morning back on at seven, the moment the network flickered.
  That was the original report behind all of this, and it was still there with
  the retries switched off.

- **An alarm is bound by none of it.** A wake-up whose station has died
  overnight keeps trying, because a missed alarm is a worse failure than a
  song nobody asked for.

- **"Station seems to be off the air" tells the truth now.** It promised
  retries in the background whatever your settings said, including when you
  had turned them off.

## 2026.37

- **You can tell the widget to stop knocking.** When a station goes quiet, the
  widget has always kept trying to bring it back — half a minute later, then a
  minute, then longer, for as long as the session lasts. That is right for a
  train tunnel and wrong for a station that simply died, and until now there
  was no way to say which you wanted. Settings → Automation → Live radio now
  has a switch for it. Left on, nothing changes. Turned off, a dead stream
  simply stops, the way most players behave.

  A connection that drops and comes back is a separate road and still resumes
  on its own, on systems that report the change. Alarms and scheduled
  recordings are not affected either: an alarm that cannot reach its station
  still rings its own chime, and a recording runs its own capture.

  Asked for on GitHub, and it was a fair thing to ask for.

## 2026.36

- **A paused station stays paused.** 2026.35 stopped the buffer behind Ogg and
  FLAC stations from waking the room when its recording window filled, but the
  same window death could still reach the player as an error — and the road that
  looks up a station's new address treated that as a dead stream worth chasing.
  It looked at whether sound was coming out rather than at whether you had asked
  for any, and a parked station answers no to the first question. Pause before
  lunch and the music could come back minutes or an hour later, again and again.
  Every automatic recovery road now asks the one question that matters: do you
  still want this playing. Thank you to the listener on GitHub who kept saying it
  was a bug after the first fix went out — it was, and the second half of it is
  closed now.

- **Podcast shows with rotating addresses stop re-downloading the same episode.**
  Some feeds put a changing token in every media link. Episodes from those shows
  carry no stable id of their own, and the widget was quietly using the link as
  one — so each poll saw a new address, called it a new episode, and fetched it
  again. Such a show is now recognised for what it is and tracked by its episode
  titles instead.

- **Microphone choice during speaker calibration is measured honestly.** The
  noise floor each microphone is judged against was being read from a window
  that included the test click itself, so a room with a noisy moment right after
  the click could hand the job to the worse ear.

Why the first attempt was not enough, for anyone curious: pressing Stop had
always shut down every clock the widget keeps waiting on a station — the retry
backoff, the address lookup, the stall recovery. Pausing shut down three of
them and left the rest running, and each one left running was its own way back
to sound. Pause and Stop now put the same things to rest.

## 2026.35

- **The widget stops starting on its own.** Four separate roads could put sound
  in an empty room, and these are closed (a fifth was found afterwards and is
  fixed in 2026.36): a plasmashell restart replayed the last
  media-key press from before it, so a fresh session came up playing; a station
  paused on the Ogg/FLAC road woke about an hour later when its local buffer
  reached the end of its window, and a late failure there did the same; a pause
  made with the widget's own button could be mistaken for a Bluetooth speaker's
  power-off farewell and undone; and Stop in an episode's last seconds started
  the next one. Reported on GitHub, thank you.
- **Track titles return on Ogg and FLAC stations.** The widget remembers a
  station that answers six polls with nothing as one that sends no titles — but
  it filed that memory under the address the audio arrives on, and those
  stations play through a small local relay, so it never lifted. It belongs to
  the station now, and it expires. An artist is also read from the same block as
  its own title, so a title-only track stops borrowing the previous name.
- **Podcasts.** One finished download used to stall the queue until a restart,
  and the landed episode never got the scan behind skip-silence and chapters. A
  show met again under its other spelling — http against https, a trailing slash
  — showed a lit star whose click did nothing, so it could not be unsubscribed.
  An episode handed back from a cast device came home named after the widget,
  without its show, its speed or its place in the queue.
- **Casting reports a receiver that never started** instead of believing it.
- **The station list keeps what other windows do to it.** With the settings
  window open, a station stored before the widget kept codecs read as freshly
  edited, so a star from the popup, a healed address or a deletion elsewhere was
  discarded on Apply. Deleting a dead row while another station is recovering
  now leaves that recovery alone; an edit made while the music plays still ends
  the session it stopped.
- **Speaker calibration measures at the level its own check was heard at** — a
  desk it had just admitted used to fail a moment later anyway.
- **"Back to live" works again** on a station whose relay had failed once; the
  ten-minute pause on rebuilding it never expired on that road. The optional
  title cleanup hands back to the built-in cleaner whenever the helper answers
  with an explanation rather than a title, in any language.
- Thirteen translations carry the new strings.

## 2026.31

- **High-bitrate FLAC stations start clean now.** The first seconds used
  to stutter on streams around 1.5 Mbps: the local relay began serving
  the moment it had anything, leaving the player on the live edge with
  no cushion. It now hands the player a head start before the first
  byte — the same trick Icecast plays on its own listeners — capped by
  a short clock so ordinary stations don't wait for a cushion they
  never needed. Reported on GitHub with measurements exact enough to
  find it, thank you.
- **Tabs you don't use can step aside.** Settings → Appearance now has
  switches for the My Music, Podcasts and Timers tabs; the remaining
  tabs take the freed space. Hiding a page puts nothing away — alarms
  still ring, downloads still land, and everything returns the moment
  the switch comes back. Asked for on GitHub, thank you.
- A note on moving between machines joined the README: stations travel
  as .arp files, podcast subscriptions as OPML.

## 2026.30

- **Podcast search finds episodes now, not just shows.** A Shows/Episodes
  switch appears while you type: the Episodes side searches across every
  show out there — a topic, a guest's name, that one interview — and the
  hit plays directly. The feed button on a row opens the whole show.
- **The podcast charts are your country's.** "Popular now" lists the top
  podcasts for your own country; the old worldwide list had nothing local
  on it for smaller countries, and it remains only as the fallback.
- **Headset buttons understand episodes.** Next and Previous skip forward
  and back inside a playing episode instead of yanking you to a radio
  station. Desktop media controls can seek in an episode and show its real
  position, length and playback speed.
- A show that posts several episodes between checks gets them all
  announced and auto-downloaded — only the newest used to count.
- Track titles update on FLAC and Ogg stations while they play, and the
  track download button works there too.
- Search previews can pause (FLAC included) and vote — pausing a preview
  used to plain stop it, and the vote button demanded a saved station.
- Pausing keeps the cover and track title on screen; the footer notes the
  station keeps recording while paused.
- Country search understands every country's name in any spelling —
  "mexico" finds Mexican stations now — and two-word music styles like
  "smooth jazz" work as genre searches.
- FLAC and Ogg playback stands steadier: the local relay picks its port
  collision-free, gets a second chance when it stumbles, and says so
  honestly when the disk is too full for a FLAC buffer.
- **The widget is at home on the desktop now.** Placed there, an idle face
  costs next to nothing; squeezed below its minimum it folds into the
  icon-and-popup form instead of crushing its layout. A pin in the popup's
  header keeps the popup open while you work elsewhere, and its size is
  remembered when you drag its edges.
- Podcast feed errors tell the truth on a flaky network — a timeout is not
  "not a podcast feed", and it can no longer quietly rewrite where a
  subscription points. Episode downloads keep to http(s) and a bounded
  redirect chain.
- The Catalan translation was reviewed and corrected by a native speaker —
  thank you, Joan Josep.

## 2026.29

- **FLAC and Ogg stations play properly now.** The 2026.27 fix helped one
  station and stumbled on the rest: playback ran a few seconds, went
  quiet, and started again. These streams now pour through a small local
  relay the player can actually drink from, and they keep playing — also
  in search previews, which never reached the relay at all before.
- Most FLAC radios don't reveal the format in their address. The station
  directory knows it, and that knowledge now rides along with search
  results and saved stations, so those stations are recognized too. A
  stream that still slips through and freezes in the first seconds gets
  caught and routed onto the relay by itself.
- Stations whose servers drop the connection every now and then (radio
  hosters do this) recover on their own instead of leaving silence.
- The footer shows the bitrate for FLAC stations — the player itself
  reports none for them, so the directory's number steps in.

## 2026.28

- The panel icon no longer depends on your icon theme. Both names it asked
  for are Breeze's own, so switching to another icon theme left the panel
  empty — reported on GitHub, thank you. The widget now carries its own
  icon and falls back to it; on Breeze nothing changes.
- **The panel icon can be chosen in Settings → Appearance**, with a Reset,
  and it says so when your icon theme does not have the one selected.
- The cast button asked for an icon name that exists in no theme at all,
  Breeze included, so it drew a placeholder while casting.
- Text in the accent colour is readable on light colour schemes now. The
  emerald was drawn for a dark panel and sat far under the contrast
  minimum on a light one — the "behind live" pill among the twelve places
  it was used. Fills, icons and the backdrop keep the full colour.
- **Catalan**, contributed by Joan Josep — fourteen languages.

## 2026.27

- Pause live radio. An opt-in timeshift keeps a rolling copy of the playing
  station on your computer: pause parks the broadcast, play resumes exactly
  where you left off, and a pill above the controls shows how far behind
  live you are — one tap catches back up. Works from the popup, the panel
  icon, the Space key and the media keys. Off by default (Settings →
  Automation → Live radio); the copy is deleted when playback stops and
  never leaves the machine.
- Ogg and FLAC stations play again. Live Ogg-family streams (FLAC, Vorbis,
  Opus) stalled within the first quarter second of playback. They now play
  through a small local relay, a few seconds behind the broadcast.
  Reported on GitHub by a listener — thank you.
- Disconnecting a Bluetooth speaker by hand no longer gets it paged and
  reconnected by the sync watchdog a moment later.
- The auto-care description in the settings now matches what the check
  actually does: it listens on a tone too high to hear while the music
  keeps playing. Nothing clicks, nothing pauses. Described in all
  thirteen languages.

## 2026.26

- The muted-speaker notices added in 2026.24 now speak all twelve languages
  the widget ships in — they had gone out in English everywhere.
- Sync fine-tune fixes: a correction that would dip below zero now reaches
  the speakers instead of quietly vanishing, and the fine-tune slider, the
  popup's advice and the applied delay always quote the same number — they
  could drift apart after an automatic adjustment or a Bluetooth reconnect.
- A speaker muted during the microphone check is no longer at risk of being
  remembered as muted by the listener when the check itself failed to
  restore it.

## 2026.25

On Air loads again on distributions shipping Qt 6.10 — Kubuntu 26.04 LTS
among them. Two variables were named `final`, which newer Qt quietly accepts
but Qt 6.10's QML parser rejects as a reserved word, so the whole widget
failed right at install with "Expected token `identifier`". Reported by a
listener on the KDE forum the day after 2026.24 shipped — thank you. Nothing
else changed: if 2026.24 already runs on your system, this release changes
nothing you can see.

## 2026.24

The multi-speaker sync now looks after itself. A periodic check listens to
the room with a tone too high to hear and, when the speakers have drifted
apart, corrects them quietly — no clicks, no parked music, nothing you can
hear. A correction needs several readings that agree on the direction, lands
as their median, and waits for a natural break in the sound, so playback is
never interrupted.

- **A muted speaker is muted, not broken.** A speaker you mute — before or
  even during a check — sits that check out by name and comes back when you
  unmute it, instead of being written off for the rest of the session.
- **Bluetooth reconnects are trimmed automatically.** A speaker that comes
  back from a reconnect with different buffering is compensated against its
  calibration, and the fine-tune slider always shows the number actually in
  force.
- **Enabling the sync respects your volume.** Switching it on no longer
  jumps the machine to full volume — and switching it off really ends the
  measurement, whichever way you cancel it.
- **Podcast downloads land where they should.** A relative download folder
  works, covers are saved next to their episodes, two shows that both
  publish a "Trailer" no longer share one file, and a downloaded episode
  survives its show moving to a new feed address. Half-finished downloads
  are cleaned up at startup.
- **Casting can scrub.** A podcast episode on a Chromecast or DLNA renderer
  can be seeked, and resumes where it left off.
- **Covers and logos behave.** Track covers arrive faster and only when
  they actually belong to the track; station logos are fetched more
  carefully and rebuilt from zero when the catalogue changes.
- **Sturdier all around.** A podcast feed with broken XML can no longer
  freeze the panel; stream, recording and download addresses stay out of
  places other users of the machine could read; the search's country chip,
  genre chips and the download toast all tell the truth again; and the
  widget goes easier on the battery when the laptop is unplugged.

## 2026.23

A privacy fix on the radio path. The station stream URL — which for some
services carries a per-listener token in its query — no longer rides on the
metadata reader's command line, where any other user on the machine could read
it out of `/proc` for the reader's whole life, every few seconds of listening.
The URL now travels through an owner-only file in the runtime directory and the
reader is handed only its path; and a title from a station you already left can
no longer be pinned onto the one you switched to.

- **Stream URLs stay private.** The ICY title reader used to receive the full
  stream URL as a command-line argument, leaving it world-readable in
  `/proc/<pid>/cmdline` while it ran. It now reads the URL from a 0600 file in
  `$XDG_RUNTIME_DIR`; only the file path is ever on the command line. A missing
  or blank file is retried quietly instead of silencing the station's titles.
- **Right title, right station.** Each metadata query is tagged with the
  playing source's generation, so a slow reply from a just-switched-away
  station is dropped rather than shown — or, worse, mistaken for "this station
  has no titles" and pinned off for the rest of the session.
- **Covers reach the TV.** Casting a podcast episode sent the (empty) station
  logo slot instead of the show cover, so a Chromecast showed nothing; it now
  carries the show art. DLNA/UPnP renderers now receive an `albumArtURI` in
  their metadata as well — previously they got only a title. The art picked
  for a cast is the show cover for a podcast, the resolved track cover
  otherwise, and only ever an http(s) image a receiver can actually fetch.
- **A streamed episode is not a station.** Playing an episode straight from
  its feed (rather than downloading it) no longer polls the enclosure for
  radio-style ICY metadata — a feed host can't feed a crafted "now playing"
  string into the track history or cover lookup, and a well-behaved one isn't
  re-fetched every few seconds.
- **The remembered-speed list is bounded.** The per-show playback-speed memory
  is capped, so trying hundreds of shows can no longer grow the config without
  limit.
- **Search speaks geography.** Type `70s in UK` or `jazz from France` and the
  search runs inside that country — names, genres and the word-order pass all
  scoped, with paging to match. The country pins as a flag chip: follow-up
  queries stay inside it until its ✕ releases them, and a bare country search
  or Trending hands the country role back honestly. Requested by a listener on
  KDE Discuss.
- **Two new languages: Finnish and Hindi.** The widget now ships in thirteen
  languages — suomi joins as the home-country language, and हिन्दी for the
  sizeable Indian listener community.
- **The world grew flags and a dice.** Every search result now carries its
  country's flag (emoji, no image assets). A `Popular in <your country>`
  shortcut reads the system locale — nothing asked, nothing sent — and the
  🎲 *Surprise me* button tunes into a random country's top station: press it
  again to travel on, star what you want to keep.

## 2026.22

The podcatcher release. The popup grew a map — five labeled tabs — and the Podcasts tab behind it grew from a search box into a podcatcher that stands next to the dedicated apps: three directories, instant streaming, chapters, an Up-next queue, self-refreshing subscriptions that download and clean up after themselves, and a wake-up alarm that plays your show. I picked it apart hard before tagging it, and everything I managed to break on purpose is now held down by a test.

- **The popup gets a map.** Five labeled tabs — Stations, Playing, My Music, Podcasts, Timers. Every clock (sleep timer, alarms, scheduled recordings) lives on one page, the master volume moved into the output hub, the now-playing cover sizes itself so the controls always fit, and the menus' resize grips actually hold the drag now. Reordering stations became direct: the row rides the pointer live instead of the list rebuilding under it.
- **Podcasts arrive, download-first.** Search shows, subscribe, and every episode is a real file in Music/OnAir/Podcasts — playable on the bus, deletable with the file manager. The feed parser treats every feed as hostile: size caps, entity bombs, script in show notes, injection through file names — all closed and tested. Episodes remember where you stopped, scrub on a seek bar, play at your speed (pitch kept), and show notes render as safe plain text with tappable timestamps and links. OPML import/export moves subscription lists in and out whole.
- **A tap plays, the arrow keeps.** Tapping an episode row plays it immediately — streamed straight from the network with the seek bar, speed control, chapters and the position memory all live — while the ⬇ arrow still makes it network-proof on disk. A stream cut mid-episode keeps its bookmark and is never counted as played; the thirty seams where a streamed episode was still being treated like a radio station (identity, resume, stall recovery, casting, the LIVE pill, history and cover pollution) were hunted down one by one and each is closed behind a regression test.
- **Chapters and Up next.** A show that marks chapters gets a chapter menu on the player page — jump to the segment, skip the one you don't care about. A queue button on every episode lines up listening across shows; when an episode ends the queue head plays next, and the queue survives a restart.
- **The podcatcher looks after itself.** On a cadence you pick (default every 12 hours) the shows are checked quietly in the background; a show with something new can download its newest episode by itself — ready before the commute; played downloads older than three days make room, past ten files per show the oldest played go, and an unheard episode is never touched. The show can continue to the next unplayed episode when one ends, and stretches of dead air inside an episode can be skipped. All of it sits behind plain switches on the new Settings → Automation page, each with an honest description of what it will do to your disk.
- **An alarm that wakes you with your show.** A wake-up alarm can point at a subscribed show instead of a station: at the hour you set it plays the newest episode on disk — fetched overnight by the auto-download — at your alarm volume, with the fallback chime standing by if the disk has nothing yet. Radio alarms had every promise re-checked too: a spring-forward morning fires the alarm at the right minute instead of skipping the day, and a refresh cycle that reached nobody no longer stamps the clock as if it had.
- **Three directories, one result list.** The search asks Apple Podcasts, fyyd and gpodder.net at once; the same show found twice wears one row, and the twin with the better artwork wins it. Big feeds past the size cap parse the half already fetched instead of claiming the address isn't a podcast; a subscription whose feed address died is found again by its exact name and healed permanently.
- **Covers stopped going grey.** Episode art upgrades itself when a better source appears, a hotlink-blocked image loses to any loadable one, and a show with nothing loadable wears its monogram on its own fixed color — no more broken grey squares in search results or subscriptions.
- **Downloads have an address.** A Downloaded shelf on My Music lists every episode on disk with art and size, plays with one tap and deletes with two — the second tap is the confirmation.
- **The Bluetooth honesty round.** Forget lives at the far side of the row from the enable tick, so the two can't flicker into each other under the pointer; every Bluetooth gesture lifts a soft-blocked adapter first (a click means "I want Bluetooth"), and a truly powered-off adapter reports itself honestly instead of pretending to connect; the device list updates in place, so rows stopped flashing on every heartbeat.
- **One knob per room.** The popup's volume slider and the keyboard's volume keys finally move the same thing: with the sync off the widget follows the system default output, and the master row mirrors the system volume while the popup is open — what the slider shows is what the keys change.

## 2026.21

The caretaker release: the sync learns to look after itself — and was made honest before anyone heard it — favorites move like real objects, covers shed their broadcast dressing, the idle graph parks itself, and one shared gate now guards every road toward the private net. Two of 2026.20's own fixes turned out inert or harmful on real hardware (the silent recompensation read a flat 0 from bluez sinks; the watchdog's kick cost a JBL its pairing) — both are truly fixed here, measured on the speakers themselves.

- **The caretaker's ears are fixed before anyone heard them.** A last hard listen before release caught the new auto-care's monitor recording falling back to the default microphone on native PipeWire — the sink's ".monitor" name is a pulse-layer alias with no PipeWire node behind it, so both recorders heard the same mic and real drift could read as in-sync forever. The monitor leg now targets the sink itself with stream.capture.sink (verified against the live graph: pw-record links to the sink's monitor ports). Around it: the drift probe runs under the same SIGTERM conversion as its siblings, so a wedged run can no longer orphan two recorder children holding the microphone open; a crash inside it prints a sentinel instead of a traceback; a drift confirmation landing during a manual calibration, a recording or an alarm is consumed instead of hardware-muting speakers over them; and an absolute volume gesture during the auto-check's quiet minute — the popup slider, the unmute button, an MPRIS SetVolume — applies as spoken instead of folding onto the pre-park level and persisting a full blast.
- **One private-net gate, every spelling.** The search probe's and the settings pages' host guards merged into one shared, tested gate (HostGuard.js) that refuses every alternate spelling of a private address: IPv4-mapped IPv6 in both notations, longhand and partial-run IPv6 loopback, the decimal/octal/hex/shortened IPv4 forms Qt normalizes to 127.0.0.1 (verified live against this Qt), 0.0.0.0, localhost with a trailing root dot and its RFC 6761 subdomains, and doubled userinfo — while public addresses in the same dialects still pass. The probe guard had none of these closures; the two guards can no longer drift apart.
- **Reordering favorites finally feels like moving things.** The favorites view gets the same drag-and-drop the full list has (hidden favorites keep their exact places), an arrow step moves ONE row in place instead of rebuilding the whole list — the rebuild recreated every delegate, killed the hover under the pointer and cascaded an animation per station for every single step, which with a long favorites list read as "reordering is broken" — and the reorder controls keep their space reserved instead of popping into the layout on hover and shifting the target under the arriving pointer.
- **Covers stopped losing to broadcast dressing.** "NOW PLAYING:" prefixes, track numbers, decoration asterisks, "| Station" tails and the third "- Station" segment Estonian stations love are stripped before the artwork search — measured live, the dressed queries returned empty from Deezer while the undressed ones found the cover, and a dressed query's definitive "no cover" used to poison the cache key for its whole TTL. A new track now clears the previous cover the moment its lookup starts, and a definitive miss clears it too — the honest vinyl beats the previous song's face. The display and history lose the same noise.
- **The sync looks after itself now — opt in and forget it.** A new "Keep sync tuned automatically" switch in the sync menu turns on the caretaker: every few minutes while music plays, the microphone listens to the room next to what was actually sent and cross-correlates their energy envelopes — no clicks, nothing stored, nothing ever leaving the computer. When two consecutive estimates agree the speakers have audibly drifted apart, the widget runs one automatic click-verify (the same measurement the Calibrate button uses) and corrects; a repeat drift in the same session gets one quiet "run Calibrate when convenient" instead. It never measures over an alarm, a recording or a running calibration. Default off, because a widget should never touch a microphone unasked. All eleven languages ship complete again at 357 strings.
- **The sync study's fixes: the drift-detector actually works now, and verify stopped crying wolf.** A measured investigation (three real stream-restart cycles, a native-PipeWire prototype built and beaten on this very hardware) proved the plumbing right and the observations perceptual: a constant stale-calibration residual that speech exposes and music masks. The fixes that follow from it — the reported-latency probe now reads the Bluetooth node's real latency from PipeWire (pactl reports a flat 0 for bluez sinks, so the whole recompensation mechanism had been silently inert), it runs at every graph bring-up, and a 50+ ms drift gets one quiet "recalibrate when convenient" word per session; the sync check measures Bluetooth members first with a proper post-mute wake-up (a real speaker sleeps ~1 s after the other member's mute cycle — two of three checks used to end in a false PARTIAL) and gives a sleeping speaker one retry round; the combined sink pins itself to the graph's clock rate so the everything-resamples-upstream guarantee stops depending on this machine's config; and grep-class invariant tests now pin the proven facts — the playback path stays sync-free (a station switch can never move the offset), every directory-identity lookup encodes its uuid (the test caught a fifth site on arrival), and device-name stripping stays at every model door.
- **The idle sync graph parks itself.** Fifteen minutes with no sound job alive (playback, casting, a recording, or a standing order mid-recovery) takes the combined graph down with the wish kept — on an old laptop the null-sink, the loopback resamplers and the held Bluetooth link were a constant CPU and battery cost while doing nothing. The next play, heal replay or wake-up alarm brings it back through the normal enable road. The full state story is honest end to end: the popup switch shows a parked sync as ON and can genuinely switch it off, a wake landing inside the park's own teardown queues for it instead of racing it, and a wake whose Bluetooth speaker auto-powered off during the park arms the same retry insurance the login path carries — the speaker's return completes the wake. The graph never parks under a calibration, a verify, a watchdog cure or an in-flight rebuild.
- **Loose ends from everything since 2026.20.** Deleting the very station a standing order is about now retires the order with it (it used to stand forever — never parking the idle graph, and replaying whatever row inherited the top slot on the next network edge); the media-key Stop now also silences a recovery in progress instead of letting the retry ladder restart the refused stream; the silent sync recompensation demands its two concordant readings for the FIRST reference too, an unusable reading retires a stale half-confirmation, and the transport probe inside the watchdog kick is time-boxed so a wedged audio server cannot hold the watchdog hostage; the last raw uuid concatenation adopted the encoding invariant; and a logo upgrade that kept its working tiny logo is no longer counted as a failure.
- **The last rough edges from 2026.20.** Device names arriving from the LAN or over Bluetooth are stripped of markup metacharacters before they reach any list (a hostile beacon's name can never read as rich text); the deleted-station heal's identity lookup encodes its uuid like its two siblings already did; a stop pressed during a stall retires the stall clock too, so its pending retry cannot restart the silenced stream; and a single seconds-deep Bluetooth latency reading (a codec-switch transient) can no longer move the room — a large shift now needs two concordant readings before the sync recompensates. Also: the watchdog's profile bounce restores the previous profile if both standard A2DP names fail (the card can never be left dead on "off"), and monogram initials now speak Greek, Cyrillic, Hebrew, Arabic, kana, CJK and Hangul.

## 2026.20

The morning-after release: the sync corrects itself silently, a stubborn speaker can no longer lose its pairing, every station wears a face, and the two alarm edges I had put off are closed for real. Root-caused with a microphone, not a hunch — the measurements are in the commit messages.

- **The sync recompensates itself — silently.** A Bluetooth speaker's buffering re-rolls every time its transport is re-established: measured live, the same speaker sat at 239–302 ms within one connection and the stored compensation had drifted 50 ms stale — under the ~30 ms audibility line on dense music, over it on speech, which is exactly why talk stations sounded "out of sync" while music stations did not (station bitrate was measured innocent: decode happens once, upstream of the split). Calibration now snapshots the transport's reported latency as a reference, and after every rebuild or reconnect a silent probe reads the fresh report and shifts the applied delay by the difference — no clicks, no interruption, dead-zoned at the transport's own jitter so it never ping-pongs. A fresh calibration remains the truth and retires the shift.
- **The watchdog can no longer cost a speaker its pairing.** Its last-resort kick used to cycle the Bluetooth connection; measured on a real JBL Flip 7, that software disconnect destroyed the pairing outright. The kick is a card-profile bounce now — the A2DP transport still renegotiates, the link and the pairing are never touched.
- **An alarm outlives its station's deletion — fully.** Every playback recovery road (the retry backoff, the network-back resume, the directory heal and its callbacks) now falls back to the order's own saved copy of the station when the list row is gone, instead of only re-knocking on the dead address: the full heal ladder runs for a deleted station's alarm, the directory identity rides on the alarm entry so heal-by-identity works too, the alarm's volume floor and fallback tone survive every automated replay, and a heal that finds the station's new address updates the copy itself.
- **A zone change cannot resurrect a long-missed entry.** Re-expressing schedules after a timezone move now skips entries no zone shift could still save — a Saturday once-alarm missed by days reports itself missed instead of ringing on whatever day the offset happened to move.
- **Media keys survive a quick off-and-on.** The media-key bridge's delayed sweeper recognizes helpers by a name that never changes — re-enabling inside its two-second window handed it a brand-new helper to kill. The restart now waits the window out and starts clean.
- **Every station gets a face.** Stations whose logo field is empty ask the directory themselves (identity first, exact name otherwise) and the find is saved; the logo cache no longer blacklists everything for 24 hours after an offline login and only caches formats the player can actually show; a corrupt cached logo heals itself everywhere through one shared mechanism; and a station with no obtainable logo shows its initials on its own fixed color — in the list and on the vinyl label — with the row number returning the moment a reorder control is used. The Add dialog looks up a logo for a station saved without one, "Fetch missing logos" also upgrades known-tiny icons, and every road a logo URL can enter the configuration passes one http(s)-or-empty gate.

## 2026.19

The hardening release. I went back over the whole codebase hunting for the ways this widget could misbehave or betray you, fixed what I found, and tripled the test suite while I was in there. Short version below; the commit history tells each story in full.

**Critical**
- A calibration can no longer leave the music muted forever, a failing wake-up alarm can no longer end in silence, and notifications work past the first one — the three worst ways this widget could betray you, each root-caused and pinned by tests.
- A shell-injection reachable from the LAN (a hostile DLNA renderer's identity), a crash in the search's liveness probes, and a settings page that failed to load are all fixed; outbound pings (radio-browser click, AI title cleanup) are opt-in now.

**Sync — it measures, it survives, it comes back**
- Calibration cross-correlates the exact click it played (sub-millisecond), measures every speaker including wired ones, verifies itself through the live room afterwards, retries louder in a noisy room, and hands itself to a working microphone when yours is touch-muted.
- The group survives logout and PipeWire restarts, rebuilds itself, remembers the room's master level (no more blasts, no more whisper-quiet rooms), and cleans up every park and mute even when a session dies mid-measurement.
- Bluetooth connect is verified against the device's real state with a scan wake-up for sleeping speakers, a full routing window, one free repair for a wedged A2DP profile, and an honest word when sound truly never arrives. New speakers arrive politely at 25 %.

**Search & stations — the heart, tuned**
- Dead directory mirrors replaced by live discovery; previews start instantly from the row you clicked; results are probed for a real pulse; accents, word order and Estonian/Finnish inflections all match; a dead entry hands off to its living twin, and when nothing answers you get a human sentence, not a backend growl.
- Station healing follows a moved station by directory identity first, name ranking second, audition capped — and the address only becomes permanent on the station's own domain.
- Logos heal themselves: a dead stored logo triggers one identity lookup and the fresh one lands in the config without a click. Stations now reorder by drag and drop — one gesture, one write; the arrows stay for keyboards and screen readers.
- Album art rejects Deezer's placeholder in both spellings; My Music covers live in a hidden sidecar folder and leave with their track.

**Schedules & the clock**
- Alarms and recordings are timezone- and DST-safe — including the spring-forward hole, which Qt resolves an hour backwards; a deleted station no longer strands an alarm without retries; the wake chime loops until someone says "I'm up".

**Everywhere else**
- The sync fine-tune applies on slider release (one gap, not one per notch), a manual millisecond field for exact ears, red two-round calibration progress text, cast helpers hardened against hostile networks, metadata polling that backs off instead of pinning, and eleven complete translation catalogs at 352/352.

## 2026.18

- **The sync engine moved into its own home.** Everything combined-output — the loopbacks and their delays, per-speaker balances and channel modes, exclusions, the microphone calibration, the join watchdog and the default-sink etiquette — now lives in `SyncEngine.qml` behind one narrow seam, instead of being woven through the widget's main file. The seam is what makes it testable: a mock-driven harness now exercises the whole state machine end to end — enable/disable round-trips, answers arriving from superseded generations, the exact shell commands built for the loopbacks (delays, channel maps, quoting of hostile device names), the calibration loudness math with its cubic fold-back, the watchdog's reconnect cycle and the default-sink steal watch. Twenty-five new tests; the main file shed a quarter of its weight; the extraction was cross-checked line by line against the previous code, which caught four missed call-site rewrites before they could ship. No behavior change intended, none found after the fixes.

## 2026.17

Wake up to the radio — and the sync engine's last rough edges, sanded.

- **Wake-up alarms.** Next to the scheduled recordings on the My Music page: pick a station, a time, once/daily/weekly and a volume, and the widget starts playing on its own. An evening's leftovers don't stand in the way — a running sleep fade or pending sleep timer is cancelled the moment the alarm fires. The volume has a floor of 15 %, because an alarm set to silent is not an alarm; if the station cannot come alive within half a minute (network down, stream dead), a built-in chime takes over — an alarm that fails must fail loudly, never quietly. An alarm missed while the machine was off says so afterwards; one missed by a suspend still fires up to an hour late, on wake. "Keep the computer awake until the alarm" holds a single self-releasing sleep inhibitor — no background daemon, nothing to leak. If cast devices are selected, the alarm plays through them: waking up to the same bedroom speaker the evening ended on is the point.
- **The first QML logic tests.** The scheduling math behind alarms and scheduled recordings moved into its own file and runs under qmltestrunner — locally in the lint gate and in CI. Every release-breaking bug so far has lived on the QML side, out of reach of the Python tests; this is the start of the net for that class.
- **The sync stopped fighting over the default output.** While the sync is on, the combined output re-asserted itself as the system default on every internal rebuild — including every fine-tune slider move — silently overriding a default the user had deliberately pointed elsewhere. It now reclaims the default only from members of its own group and from sinks that appeared just that second (the switch-on-connect steal it was built against); a default moved by hand to anything else stands.
- **The re-enable bounce picks a polite stop.** Re-enabling the sync momentarily routes playback through another output to force a real re-attach; it used to grab the first device on the list, which could be a Bluetooth speaker in another room. It now prefers the device that was playing before the sync, then a wired group member — a speaker deliberately ticked out of the group is never blipped first.
- **A hung calibration cleans up after itself.** The measurement's own restore commands are the only place that knows every parked volume, so the measurement is now killed inside the guard window if it wedges — the sinks come back from their parked 55 % and the loopbacks from full, no matter how the run dies. And when the loudness pass replaces balances that were set by hand earlier, the result notification says so instead of doing it silently.
- **The join watchdog stopped calling its own cure a failure.** Its automatic connection cycle takes up to ~27 s end to end, and the ~30 s give-up could declare "did not join" while that cycle was still working. The countdown now holds during the cycle and restarts after it, so the reconnected speaker gets the full window again.
- **Calibration works on plain PulseAudio.** The microphone capture falls back from pw-record to parecord, which ships in the same package as the paplay the clicks already use — no new dependency.
- **The player renamed itself on the media bus.** It now appears as `org.mpris.MediaPlayer2.onair` (with the usual instance suffix) instead of the inherited `…advancedradio` — scripts that matched the old name need the new one. The media controls themselves are unaffected.
- Every handled failure in the cast bridge now leaves a trace on stderr (stdout stays reserved for the results the widget parses) — silent except-and-move-on branches made "why doesn't my TV appear" undebuggable.
- **An abandoned sync toggle can no longer haunt the system default.** Flipping the sync on and straight off (or an enable failing outright) left the "restore this output later" note behind — and every later login then silently re-pointed the system default sink at it, forever. The note is now cleared on every path that abandons an enable, consumed once at startup, and the startup restore itself only acts when the default still points at the widget's own swept sink.
- **Loudness matching now equalizes what the room actually plays.** The calibration compares speakers at one parked volume — pure sensitivity — but playback runs at each sink's own level, so a sink sitting at 40 % came out trimmed as if it were at 100 %. Each sink's real volume now rides along with the measurement and is folded back into the trim math (volumes are cubic), so the matched loudness is the one the listener hears.
- **One wedged speaker can no longer abort a calibration.** A dying sink holding the click player hostage used to throw away the whole run — including the already-successful delay measurement. It now costs exactly its own level line, and the run is covered end to end by new tests that execute the real script against stub audio tools.
- **Rebuild bookkeeping made generation-proof.** A stale rebuild answer arriving after a quick sync off/on could adopt superseded audio modules next to the fresh ones (audible phasing); rebuilds now carry their generation and stale answers are unloaded on sight. A new speaker's registration retries also get a fresh budget instead of inheriting one exhausted by some earlier stuck sink, and an enable whose speakers were all still registering waits for them instead of declaring failure.

## 2026.16

Stereo pairs, and the group finally takes requests.

- **Stereo pairs.** Every speaker in the sync group got a channel button next to its balance: stereo (the default), left only, right only, or a mono mix of both. Two speakers set to L and R become a true stereo pair with the room between them; the mono mix suits a lone speaker in the kitchen that would otherwise miss half the song. Implemented as the loopback's own channel map and measured before shipping (on PipeWire — plain PulseAudio takes the same pactl commands, but the pair modes were not bench-tested there): a single explicit position takes exactly that source channel — full level, zero bleed — while duplicate-position maps turned out half-broken in pactl and were left alone. Remembered per device, like everything else here.
- **A speaker can sit an evening out.** Each speaker row now carries a tick — untick the bedroom and the group plays on without it, no disconnecting, no re-pairing. The choice is remembered; a speaker excluded into absurdity is self-correcting: if the remembered exclusions would leave the group empty, flipping the sync on clears them, because the explicit action of right now outranks the leftovers of some earlier evening. The join watchdog respects the choice too — it will not drag an excluded speaker back in.

## 2026.15

The sync looks after itself now: speakers walk themselves into the group, and the calibration levels the room's loudness while it is at it.

- **A Bluetooth speaker that connects without its audio no longer needs a second try.** Some speakers (the JBL Xtreme 3 on the test bench, notoriously) report "Connected: yes" with no audio profile behind it, so their output never appears — and the fix everyone eventually finds by hand is "connect it again". The widget now watches every connect that should join the sync all the way in: a missing loopback gets a rebuild, a sink that never shows up gets the connection cycled once automatically, and if half a minute of that leads nowhere it says so instead of leaving a silently absent speaker.
- **The mid-build retry window covers slow sinks now.** A Bluetooth sink can register up to ~6 s after the connect finishes; the old window gave up at 4.5 s, right before the speaker arrived.
- **One calibration, two results: delay and loudness.** The microphone already times every speaker's click — now it reads each click's height too. With every sink parked at the same volume for the run, the amplitude ratio between speakers is their real loudness difference at the listening position: the quietest speaker becomes the reference and the louder ones are trimmed down to it, straight into the per-speaker balances (software volumes are cubic, so the ratio lands as its cube root). Every speaker in the group is measured, not just the timed pair, and nothing is ever boosted — no headroom surprises, no clipping.

## 2026.14.1

Hotfix round for the sync, found on real hardware within hours of 2026.14.

- **The volume keys move the whole room now.** They act on the system default sink, which stayed on the wired output the whole time — so "volume up" never reached the Bluetooth speaker. While the sync is on, the combined output takes over as the system default (its volume provably scales every speaker's feed) and hands the default back on disable, on failed loads, and after a crash. The master starts at 100% so enabling never jumps the loudness.
- **A speaker mid-connect can no longer poison the sync.** Loading a loopback whose sink is still registering does not fail — pactl quietly attaches it to the default sink, which while the sync is on is the combined sink itself: a silent feedback loop, and the just-connected speaker sat out of the group until the sync was toggled by hand. Every loopback load is now gated on its sink actually existing, with a short-fuse retry for the skipped one.
- **"Playing" but silent, fixed.** Re-enabling the sync recreates the combined sink under the same name, and the same-id device assignment looked like a no-op — the player's stream stayed bound to the dead node. The route now bounces through another output first, forcing a real re-attach.
- **Bluetooth connects verify themselves.** The verdict comes from the device's actual Connected state (bluez can finish a connect after the client times out), a sleeping speaker gets one automatic retry, and the route window covers the whole retry path. An awake speaker connects in about three seconds, measured.

## 2026.14

One volume for the whole house — and the sync engine went through a hardening pass on real hardware.

- **Group volume with per-speaker balance.** The volume slider was already the master for every target; now each speaker and device also carries its own balance (5–100 % of the master), so quiet desk speakers and a boomy soundbar keep their relationship while one slider drives the room. Balance rows sit right under each picked device in the cast menu, and under the sync switch for local speakers. Every balance is remembered per device — Cast/DLNA by uuid, Bluetooth by address, wired outputs by sink — and survives restarts.
- **Volume moves ride the sync delays.** The master is applied to the stream itself, upstream of the combined output, so on local speakers a volume change travels through each speaker's own delay together with the music — turning the room down cannot smear the sync. Local balances go on the widget's own loopbacks only: other applications' audio and the speaker's own volume buttons stay untouched.
- **A joining device keeps its loudness.** A network device picked into the group adopts the level it is already playing at (its ratio to the master becomes its balance) instead of jumping to the master level on the first slider move. Two new cast.py commands (get-volume, dlna-get-volume) read the level back, with dispatch tests to match.
- Calibration raises the widget's own loopbacks to full for the clicks and puts the balance back right after — a heavily trimmed speaker would otherwise measure as silence.
- **Calibration now silences the radio for its clicks.** Calibrating while music played — the natural moment to reach for it — either drowned the clicks (every measurement failed) or let a drum hit win the peak search, and a plausible-but-wrong delay was remembered for the speaker. The stream mutes for the few seconds of measurement and comes right back; results up to 900 ms are accepted now (slow televisions are real), with the fine-tune slider to match.
- **Sync engine edge cases, fixed on real PipeWire.** Flipping the sync switch off and on quickly could leave every speaker with two differently-delayed audio paths — the exact echo the feature exists to prevent — until the next login; stale setups now dismantle themselves on arrival. Connecting a Bluetooth speaker while the sync is on no longer steals the music onto that speaker alone: it joins the group. A crash while the sync was active no longer loses your chosen output device. Plain PulseAudio systems now take Bluetooth speakers into the group too (they name their sinks differently than PipeWire). Two widget instances no longer dismantle each other's sync at login.
- **Station healing keeps your address book yours.** The catalog it heals from is publicly writable, so a name-lookalike entry could have permanently replaced a saved station's address. A healed address is saved only when it lives on the station's own domain; anything else plays as a session-only backup with a notification, and your saved address stays put.
- **Clicks and votes stopped depending on mirror luck.** The station-identity lookup behind them picked one random directory mirror; a single slow mirror silently disabled both the listening click and the vote button for a day. Mirrors are now tried in order, only a real "not in the catalog" answer is remembered, and all directory calls identify themselves with the widget's User-Agent.
- The cast menu scrolls when it outgrows the popup instead of clipping its top rows (the sync switch lives there), and the calibration signal path is pinned by unit tests in both directions — a detector that fires on noise would write a wrong delay into your settings.

## 2026.13

The sync calibrates itself, and the stations finally get thanked.

- **Microphone auto-calibration.** Tuning the sync slider by ear works, but nobody should have to: "Calibrate with the microphone" plays a few loud clicks through the wired reference and the Bluetooth speaker, records them with the computer's microphone, and times when each click actually arrived — the difference IS the lag, measured acoustically the way commercial room-calibration systems do it. Speaker volumes are raised for the clicks and restored right after. Verified on real hardware: a JBL Xtreme 3 measured 166 ms behind a wired desk speaker, squarely in the expected A2DP range.
- **Per-device sync memory.** A JBL and a pair of AirPods lag differently, so each speaker's calibration is remembered by its address and the right number loads whenever that speaker connects. Several Bluetooth speakers at once are all held to the slowest one's schedule, each faster device waiting exactly its share. The manual slider stays for fine-tuning and updates the connected device's memory too.
- **Thank the stations.** The worldwide catalog this widget searches ranks stations by clicks and votes — and until now we took without giving back. When a station actually starts playing, an anonymous click goes to radio-browser.info (station id only, nothing about you; off-switch in settings). The 👍 on the now-playing page casts a real vote — the same votes the search results are ordered by, one per station per ten minutes.
- **❤️ Liked songs.** Liking saves the track to a local list behind a flip on the My Music history header — same rows, same download button, per-row removal. Five hundred entries, kept locally, nothing leaves the machine.
- A standalone-app plan (Kirigami + Flathub, for every Linux desktop) now lives in docs/STANDALONE-APP.md.

## 2026.12

The sync that actually syncs, and Bluetooth pairing without leaving the menu.

- **The combined output was rebuilt on real delays.** The first version leaned on latency compensation, which trusts what a Bluetooth box claims about itself — and an A2DP speaker keeps its real buffering to itself, so the wired outputs never waited long enough. It also combined every sink it saw, including an equalizer's effect input, which doubled the audio through a second path with phasing no delay could fix. Now one null sink feeds one loopback per real hardware output, each with an actual buffer delay; Bluetooth keeps the base, the wired outputs wait the slider amount on top. Tuning is audible within a second without interrupting playback, stereo is pinned, the whole thing runs on plain PulseAudio just as well (only `pactl` is used), and it costs about half a percent of CPU while active — nothing when off.
- **Pair a new speaker from the menu.** "Pair a new speaker…" scans for nearby unpaired audio devices and one click pairs, trusts and connects — the music follows onto it, and failures say what to do instead of nothing. System Settings no longer needed for the common case.
- **The menu says how everything is connected.** A proper title row, WiFi and Bluetooth section headers with icons, connection-type icons on every device row, and honest hints for an empty Bluetooth list: a dead adapter ("check System Settings") reads differently from "nothing paired yet". The combined output introduces itself by a human name in every output picker instead of a raw node id. Speakers that only announce themselves via the device-class icon (LE-Audio models) pass the device filter now.
- Review fixes before this went out: overlapping slider moves can no longer double the loopbacks, pairing and connecting can't fight over the auto-route, and a too-fast enable/disable/enable can't strand the sync switch in an unswitchable state.

## 2026.11

Every local speaker at once, stations that follow their streams when they move, and a cast/Bluetooth layer gone over with a fine-tooth comb.

- **All local outputs, in sync.** A new switch in the cast menu plays through every local output at the same time — wired speakers are delayed to match Bluetooth (PipeWire's latency compensation), so multi-speaker listening stops echoing. Costs a fraction of a percent of CPU while active, nothing when off. Network devices can't join: they buffer on their own schedule and expose no latency control — for Cast-to-Cast sync, a Google Home speaker group already appears here as one device.
- **Self-healing stations.** Stations change servers and the saved URL rots as a dead entry. When playback of a list station fails, the widget now looks the station up on radio-browser.info (whose own probes know which addresses work right now) and auditions the best match — exact name beats a contains-match, same domain beats everything. Only an address that actually buffers replaces the dead one, with a notification saying the station moved. One lookup per station per ten minutes, previews and local files never heal, off-switch next to the bitrate option.
- **Cover art: no more grey silhouettes.** Deezer returns a valid-looking placeholder URL for artists without a photo, and it was being cached as a real cover for the whole session. Placeholder URLs are rejected on every field now, so the art chain ends in a real image or the station logo.
- **Seventeen bugs out of the speaker subsystem.** The ones you might have hit: stopping while casting also stops an instant recording; checking a device after a stop no longer autoplays the last station; a local file is no longer silenced for a device that cannot play it; devices checked while idle all start when playback begins, not just the newest; the volume slider leaves merely-selected idle devices alone; the device menu merges scan results instead of clearing, so the checked row of a playing device no longer vanishes mid-scan; the cast button's second click actually closes the menu, and Esc works there now; a Bluetooth speaker that reconnected on its own is routed to immediately instead of never; disconnecting a device disarms its pending auto-route; the "output disappeared" notification no longer fires on Bluetooth profile-switch flicker; one powered-off speaker no longer stalls the whole device discovery (cache re-verification and DLNA descriptions run in parallel); and SOAP commands keep their exact header case for the case-sensitive renderer firmware out there.
- **Hung helpers can't strand the widget anymore.** Every bluetoothctl call and yt-dlp run under hard time caps — a wedged bluez daemon used to freeze the Bluetooth menu for the whole session, and one stalled download blocked every future one.
- **The smoke test now proves the widget actually loads.** plasmoidviewer in CI had no containment to load the applet into, so the runtime check had been green while checking nothing. The widget now logs a load marker that the gate requires (with the full viewer output printed on failure), and CI installs plasma-desktop so there is something to load into.

## 2026.10.2

- **Device discovery no longer plays the lottery.** SSDP and mDNS run over UDP, and idle devices routinely sleep through a query — so each opening of the cast menu used to find a different subset of your speakers and TVs. Devices seen before are now remembered (30 days) and re-verified with one direct request each, which either proves them alive or they really are offline; six consecutive scans on a real five-device network now return the identical list. Also fixed the mDNS helper throwing away all of its output when listing took longer than the timeout — partial results are kept now.

## 2026.10.1

- Hovering the panel icon now shows what's playing — artist and title, with the station name underneath — instead of the stock widget name and description. While casting, the tooltip also says which device is playing. Requested by @CGA11 in issue #4. When nothing plays, the tooltip stays as before.

## 2026.10

Cover art that actually shows up, Bluetooth speakers in the cast menu, and a safety net of tests under the whole thing.

- **Cover art is far more reliable.** Four separate causes, all fixed:
  - A failed lookup (timeout, rate limit, network blip) was remembered as "this track has no art" for the whole session — and radio repeats its playlist, so one bad moment kept a track coverless all day. Only a real "no match" answer is cached now, and even that is retried after half an hour.
  - Lookups now go to Deezer first, one request at a time — station zapping no longer trips iTunes' strict rate limit (which answers 403 and used to poison the cache, see above).
  - Titles separated with "–", "—" or " / " now split into artist and title properly, and bitrate junk like "128 kbps" is stripped from search queries. This also fixes those tracks in the play history and the media controls.
  - When an artwork URL turns out broken (404, dead image), the widget now falls back to the station image or logo instead of pinning the vinyl placeholder.
- **Bluetooth speakers, one click.** The cast menu lists your paired Bluetooth audio devices with their connection state. Click one to connect — playback moves to it as soon as the system registers the speaker (matched by device address, so it can't grab the wrong output). Click again to disconnect; failures show a notification instead of nothing. Pairing new devices still lives in System Settings.
- **Speaker groups and multi-room, honestly.** Devices ticked separately each buffer the stream on their own, so rooms can play a few seconds apart — that's inherent to Cast/DLNA live radio and no player can fix it. For perfectly synced speakers, group them in the Google Home app: the group appears in the cast menu as a single device (now labeled as a speaker group) and plays sample-accurate everywhere. The menu explains this when you pick multiple devices; the README has the full story.
- If your chosen output device disappears mid-play (speaker off, HDMI unplugged), the widget now tells you it fell back to the system default instead of switching silently. Deliberately choosing "System default output" stays silent.
- Un-ticking and quickly re-ticking the same cast device could leave it playing — the second, identical stop command was silently dropped by the command runner. Every cast command is now unique.
- The station list no longer disables itself on systems where Qt cannot determine the network state (it stayed "offline" forever and blocked all playback); only a definite "disconnected" counts as offline now. Station logos also re-sync once a stream actually starts playing, which covers those systems after login.
- DLNA discovery hardening: the device list is snapshotted under its lock, and the discovery socket is closed deterministically on error paths.
- Under the hood: a unit-test suite for the Python helpers (argv dispatch, ICY field extraction, DLNA descriptor parsing), new lint rules distilled from past regressions, CI on every push — including a real QML load test on a current Plasma 6 stack — and a written release checklist (RELEASING.md).

## 2026.9.1

- New translations: French, Italian and Dutch — complete catalogs, no partial ones, same as the rest. That makes 11 languages.

## 2026.9

Casting grew up: multi-room, Bluetooth outputs and a proper off switch.

- **The cast menu now uses checkboxes** — tick several devices and the station plays on all of them at once. Unticking a device stops that device (previously, switching devices left the old one playing with no way to silence it from the widget — reported the same day 2026.8.1 shipped). "Stop casting everywhere" does what it says.
- **"This computer" is part of the same list**: it uncheckes itself when you pick the first network device (no PC talking over the TV), and you can tick it back for whole-house listening — local playback plus every selected device.
- **Pick the local output right in the menu** — headphones, HDMI or a paired Bluetooth speaker. The choice is remembered; if the Bluetooth speaker disconnects, playback falls back to the system default instead of going silent.
- **Frontier Silicon radios (Ruark, Roberts…) now actually play.** These renderers silently discard a stream pushed with spec-escaped metadata and then refuse to start ("Transport is locked"); packing the same metadata as CDATA makes them play — verified on a Ruark R5se, from standby too. Other renderers still get the spec-compliant form as a fallback. A failed push also no longer strands the radio in an empty "Music player" screen.
- Volume and station switches now reach every selected device, and one unreachable device no longer tears down casting on the rest.

## 2026.8.1

- Fixed the cast menu showing blank rows: the device list gained a field named `model` in 2026.8, which shadowed the delegate's own model object in QML, so device names stopped rendering. Renamed the field and switched the delegate to per-role properties. Caught minutes after release; the 2026.8 casting backend itself was fine.

## 2026.8

Casting now covers far more than Chromecast.

- **Cast to any DLNA/UPnP device** — smart TVs (Samsung, LG, Sony…), soundbars (Bose, Sonos…), AV receivers and WiFi speakers now show up in the cast menu next to Cast devices. Same model as before: the stream URL is handed to the device, which decodes and buffers it itself, so your computer does no audio work while casting.
- DLNA casting is built entirely on the Python standard library — **no new dependencies**. The cast button now appears even without `python-chromecast`; that package is only needed for Chromecast/Nest devices to show up.
- Discovery got more robust along the way: renderers that sleep through the first multicast query (some soundbars do) are found via a retried direct query, and setups where a local firewall eats SSDP replies fall back to probing mDNS-visible devices directly. Verified against a Bose Smart Soundbar 900, a Samsung Q-series TV and a Chromecast-based TV on a real network.
- Known limit, honestly stated: some Frontier Silicon based radios (Ruark, Roberts…) advertise DLNA but refuse pushed streams while idle; the widget reports "could not cast" instead of failing silently. AirPlay-only devices (Apple TV, HomePod) are not supported — Linux has no lightweight way to stream to them without pairing and a persistent transcoding process, which would defeat the low-CPU design.

## 2026.7.3

- Emergency fix: 2026.7.2 failed to load at all ("Type FullRepresentation unavailable"). The My Music fix in that release nested a `Connections` element inside `FolderListModel`, which has no default property, so the whole popup failed to parse. If you installed 2026.7.2, update immediately — nothing else changed in this release.

## 2026.7.2

- **My Music no longer lists your home directory on a fresh install** (issue #3, thanks @ChimanaTech). Until the first download created `~/Music/OnAir`, the folder didn't exist — and Qt's folder model silently falls back to the process working directory when that happens, which under plasmashell is your home. So the page showed whatever audio files were lying around in `$HOME`, and freshly downloaded tracks (saved to the real folder) never appeared there. The library folder is now created up front and the page only ever reads from it.

## 2026.7.1

- Casting actually casts now. The widget was invoking its cast helper without the command word, so playing to a device (and the device volume/stop calls) failed with "bad arguments" while discovery worked — which made it look tantalizingly close. Caught within hours of the release; the whole chain has now been verified end to end against a real device on the local network.

## 2026.7

The casting release.

### New — cast to Chromecast, Nest and Cast-enabled TVs
- **Send the radio to a Cast device.** A new cast button on the Now Playing page lists the Chromecasts, Nest speakers and Cast-enabled TVs on your network; pick one and the station plays there. Pick *This computer* to bring it back.
- **It's genuinely light on your PC.** The stream URL is handed to the device, which does all the decoding and buffering itself — your computer stops decoding audio entirely while casting. On an older or low-powered machine that's a real, measurable drop in CPU and memory use, not just a convenience.
- Volume and station switching stay in the widget and drive the device; stopping playback frees the device for other apps.
- Needs the `python-chromecast` package. Without it the cast button simply doesn't appear — nothing else changes. No Cast device is ever contacted unless you open the cast menu yourself.

### Fixed
- The station-name marquee in the settings list now repeats on hover as intended.
- The "Server status" line in the settings search info dialog no longer fails to render the last-checked time (a stray undefined reference).

## 2026.6

Reordering and translations — the two most-wished-for conveniences.

### New — reorder your stations right in the popup
- **Stations can finally be reordered without opening the settings.** Hover (or keyboard-focus) a row and use the new up/down arrows — or press **Ctrl+Up / Ctrl+Down**. Works in the main list and in the favorites view.
- **Favorites keep their own order.** The favorites view now follows the order of your favorites list itself, not the main list's — move your morning station to the top and it stays there. (Your existing favorites keep the order they were added in until you move something.)
- Reordering never interrupts playback, and the arrows hide while a search filter is active — moving rows in a filtered list would reorder things you can't see.

### New — translations
- On Air now speaks **Estonian, German, Polish, Ukrainian, Spanish, Brazilian Portuguese and Swedish** (English remains the source language). All 205 strings, no partial catalogs.
- Groundwork included: string extraction is scripted, so future releases can keep the catalogs complete.

### Fixed
- **The station search in settings can no longer hang on "Please wait…" forever.** QML silently ignores the XMLHttpRequest timeout everyone assumed was working — every network timeout in the settings pages was dead code. They now use a real watchdog that aborts the request, so a dead mirror rotates to the next one instead of hanging the page. Same fix for the logo fetcher.
- A superseded station search no longer keeps retrying in the background alongside the new one (a subtle double-query bug in the same code path).
- A stream error no longer throws away your keyboard position in the station list.
- Two settings messages inherited from the original applet had typos (one even contained a Cyrillic letter С that looked like a Latin C) — cleaned up.

## 2026.5.1

- **Much lower CPU while playing (issue #2).** The mini equalizer on the panel icon ran continuous animations for the whole playback session, keeping the window repainting at the full display refresh rate — the main reason plasmashell could sit at ~10% CPU while the radio played. The bars are now driven by ~8 discrete updates per second (they read like a real spectrum meter), and they stop ticking entirely while the panel is hidden. All equalizer instances (panel icon, station list, Now Playing) share the saving.

## 2026.5

Reliability release: recordings now tell the truth, scheduled recordings survive interruptions, and a handful of long-standing everyday annoyances are gone.

### Fixed — recording honesty
- **"Recording saved ✓" no longer lies.** Previously the only check was "the file is not empty" — a recording cut short by a dying stream or a full disk was still reported as a success. The widget now looks at ffmpeg's actual exit code, whether the recording ran its full length, and whether the file size is plausible for its duration. A capture that ended early is reported as **"Recording interrupted (12:34 captured)"** — you keep the partial file, but you know it's partial.
- **Interrupted scheduled recordings resume.** A schedule entry used to be moved to its next occurrence the moment recording *started* — so if the stream died five minutes into a two-hour show, that was it: the rest of the window was silently thrown away. The entry now advances only after the recording actually finishes; if it's interrupted mid-window, the widget picks it back up within 30 seconds and records the remainder. "Missed" is only reported when the whole window has truly closed, and repeat notifications for the same occurrence are deduplicated.

### Fixed — everyday annoyances
- **The sleep timer now keeps wall-clock time.** It used to count timer ticks, which simply pause while the machine is suspended — "sleep in 30 minutes", a 20-minute suspend, and the radio played 20 minutes longer than asked. The timer now targets a fixed deadline, so it fires when it should even across suspend/resume (and if the deadline passed during sleep, it stops immediately on wake, with the fade shortened to whatever time is left).
- **Your volume finally sticks.** Adjusting the volume (wheel, slider, media controls, mute toggle) only lasted until the next stop — then it snapped back to the setting from the config dialog. The level you set is now remembered and used everywhere the volume gets reset. Mute is deliberately not remembered: unmuting brings back the last audible level instead of starting silent.

### Fixed — fewer writes, fewer leftovers
- **Track history no longer rewrites your config file on every song.** With the radio on all day, that was hundreds of small disk writes for a nice-to-have list. History is now saved at most once every 30 seconds, and always flushed when the popup closes or the widget goes away.
- **The MPRIS helper cleans up after a Plasma crash.** If plasmashell died, its media-keys daemon kept polling as an orphan until the next login. The daemon now watches its hosting process and exits cleanly (removing its runtime files) when that process is gone. It also stopped re-reading its state file 3× per second when nothing changed — a small but permanent background saving.

## 2026.4

Widget resizing fixed (#1), four dead default stations replaced, plus stability and accessibility fixes throughout.

### Fixed — widget resizing (issue #1)
- **The widget can now actually be resized — and it stays resized.** A hardcoded maximum size (~576×648 px) silently clamped every enlarge attempt back, which looked exactly like "it always returns to its original size". Thanks to @Driglu4it for the report. The only limit now is your screen.
- Bonus: extra height you drag out goes into the cover art on Now Playing.
- Shrinking the popup below the natural height of the Now Playing page now scrolls the page instead of clipping the playback buttons out of reach.

### Fixed — default stations
- Four of the twenty bundled stations had quietly died over the years: *Radio Mirchi* (404), *#1980s Zoom* (403), *.977 Country* (403) and *NRJ* (a hanging connection that never errored out). All four now point to live, stable streams — the streamtheworld ones via the permanent redirector instead of a hardcoded edge node that expires. Every bundled station was probe-tested. (Only fresh installs are affected; your own station list is never touched.)

### Fixed — playback & MPRIS
- Removing the widget (or toggling MPRIS off) could leave its state/command files and helper processes behind: the cleanup command killed its own shell mid-chain. Teardown is now split into independent commands, with a delayed second sweep for restart races.
- A missing command file no longer sends the media-keys watcher into a tight process-respawn loop (the file is created up front, and instant failures back off to one retry per second).
- With two widget instances, a startup cleanup sweep could kill the healthy neighbour's daemon after a rare file race; it now requires the instance's whole file pair to be gone.
- If the MPRIS daemon can't start at all (python-dbus or PyGObject missing), the launcher now reports it — previously the daemon just died into /dev/null and media keys were silently dead. Daemon output goes to a small per-instance log now.
- A local track that plays to its end no longer stays in the header as a stale "now playing".
- Play (button or Space) after previewing a search result or playing a local file works as a proper toggle again, and the station list highlights the right row. Middle-click "play last station" on the panel icon recovers from the same situation.
- Starring a web search result while the radio is playing no longer silently stops the music — playback resumes once the list is updated.
- REC can no longer be started during the ~0.4 s stop fade (such a recording used to survive the stop and run until its duration cap). Track titles also recover properly after an automatic bitrate fallback.

### Fixed — security & data safety
- The "Downloading:" label was the one remaining place that rendered a stream-controlled string as rich text — a malicious station could inject HTML there. Plain text now, like everywhere else.
- Web search results are only accepted with http(s) URLs — defence in depth for everything a stream URL later touches (player, saved config, ffmpeg).
- "Re-fetch all" station logos no longer wipes a hand-entered logo URL when the lookup finds nothing better.
- The stations backup export no longer goes through `echo`, which corrupts backslash escapes on some shells.
- Track titles that genuinely start or end with an apostrophe (*'39*, *Rockin'*) are no longer mangled by the ICY parser.
- The metadata reader now has a real OS-level runtime cap — a slow-drip stream could previously keep it downloading for hours past its supposed 20-second limit. And if python-requests isn't installed, it says so once instead of crash-respawning six times per station start.

### Accessibility
- Station rows, My Music files, history entries and the panel icon now announce themselves to screen readers; the per-row delete and favorite buttons are keyboard-reachable (they used to exist only on mouse hover).
- The volume popup is fully keyboard-operable (arrow keys adjust in 5% steps, Esc closes and returns focus); the scheduler form fields have accessible labels.
- The global Space/M shortcuts stay quiet while a text field or spinner has focus.

### Settings, UI & packaging
- The automatic highest-bitrate switch is now a visible setting (Settings → Appearance) instead of a hidden config key.
- The recording scheduler's Add button now explains when a source can't be recorded (HLS/playlists) instead of doing nothing.
- The REC and download pulse animations no longer burn CPU while the popup is closed.
- Six dead config keys inherited from the original applet were removed, and the `.plasmoid` package now ships the LGPL license text it always should have.

## 2026.3

The recording release, and 24 bug fixes alongside it.

### New: Stream recording ⏺
- **One-click REC** on the Now Playing page captures the live stream to `~/Music/OnAir` as a **bit-exact copy** (`ffmpeg -c copy`, no re-encoding — original quality). The file appears in My Music immediately.
- **Scheduled recordings**: record a show once, daily or weekly (station + start time + duration) — works even while nothing is playing. If the widget starts mid-window (e.g. after a reboot), it records the remainder instead of skipping.
- A `.tracks.txt` sidecar logs the track titles with timestamps while you record — no lossy per-track splitting.
- Clear indicators everywhere: red `● REC` timer in the footer, a recording bar with a stop button on My Music, a pulsing red dot on the panel icon, desktop notifications when a recording is saved.
- **Format choice** (Settings → Recording): *Original stream* (bit-exact, recommended), *MP3* (high-quality VBR re-encode for device compatibility) or *WAV* (uncompressed for editing). An MP3 stream recorded "as MP3" is kept bit-exact instead of being re-encoded.
- Safety by design: one recording at a time, a hard duration cap (Settings → Recording, default 3 h) so a forgotten recording can never fill the disk, and orphan cleanup after a Plasma crash.
- *Recordings are for personal use only — do not redistribute them.* The feature does not circumvent any copy protection (plain public HTTP/ICY streams).

### Fixed — station logos now load reliably
- Station logos are downloaded **once** into a persistent disk cache (`~/.cache/onair-favicons/`) and always shown from there — instant after every Plasma restart, offline included. Previously they lived only in process memory and re-downloaded (or silently failed) on every restart.
- Downloads use a full browser User-Agent — some hosts rejected Qt's bare default UA with 403, so those logos never appeared at all.
- Failed downloads are retried (once per day, and whenever the network comes back up — the post-login race was the main reason logos "sometimes" vanished); every cached file is validated as a real image, and a corrupted cache entry self-heals by falling back to the remote URL.

### Fixed — playback & engine
- A delayed auto-bitrate lookup could hijack a just-started local file (or a removed station's neighbour) and restart the radio — all direct-start paths now invalidate in-flight lookups.
- Stop is now truly final: a pending bitrate-fallback can no longer restart playback ~0.6 s after an explicit stop.
- Media-key commands can no longer get stuck for minutes in a rare MPRIS wakeup race; two widget instances no longer kill each other's daemon at startup.
- `'::'` in track titles rendered correctly again (a trailing-whitespace trim ate the protocol separator).
- A transient network error no longer permanently disables track titles for the session; malformed ICY headers (negative/huge metaint) are rejected safely.

### Fixed — security & robustness
- Station names and track titles are now always rendered as plain text — a malicious station could previously inject HTML (including remote image loading) into the UI.
- The download-finished detector now uses a unique command sentinel, so a track title containing tool text can no longer confuse it.
- Station URLs containing an apostrophe no longer break the metadata reader.

### Fixed — My Music & settings
- `~/...` in the download folder setting is now expanded (downloads no longer land in a literal `~` directory).
- Files with `#` or `?` in the name play correctly; names like "Mr. Brightside.mp3" are no longer shown as "Mr".
- Renaming a station in settings no longer silently drops its favorite mark; removing one of two stations with the same URL deletes the right one; empty-URL entries can no longer be added.
- Adding a station from the popup (⭐) while the settings window is open is no longer lost on Apply.
- The station search in settings no longer hangs on "Please wait…" if a mirror returns a bad response; Clear Results always restores the default list.

### Fixed — keyboard & UI
- The numpad Enter key now works everywhere Return does; Esc returns from My Music to the station list instead of closing the popup.
- Web search results are now keyboard-focusable and screen-reader accessible, with a visible focus ring.
- Screen-reader activation of toggle buttons works correctly (Toggle action handled).
- The default popup is now tall enough to show the complete Now Playing page on a fresh install.
- Short country codes ("uk") work in the web search; the "Searching the web…" indicator no longer disappears mid-retry.

## 2026.2

Hardening and polish release: the places this widget could break or be abused, closed.

### Security
- **Track-title AI cleanup is now sandboxed.** The untrusted ICY stream title is passed to the optional `claude` CLI via stdin with `--allowedTools "" --strict-mcp-config`, so a malicious station name can no longer trigger any tool/command execution.

### Accessibility
- Custom round buttons are now exposed to screen readers (Orca) and are keyboard-reachable (Tab) and activatable (Space/Enter), with a visible focus ring.

### Fixes
- **MPRIS:** `Stop`/`Pause` no longer start playback — only `PlayPause` toggles.
- **MPRIS:** state/command files and the D-Bus bus name now derive from the stable per-applet id instead of a timestamp — no more orphaned "ghost" media entries after a Plasma restart, and two widget instances no longer collide.
- **Downloads:** a missing `yt-dlp` now shows a clear "yt-dlp is not installed" message instead of a confusing generic error.

### New settings (now exposed in the config UI)
- **Follow system accent color** — opt in to recolor the whole UI with your Plasma accent instead of the built-in emerald theme (off by default).
- Download **format** (best / mp3 / opus / mp4), download **folder**, and the optional **title cleanup** toggle are now all configurable from Settings.

### Housekeeping
- All source comments translated to English.
- Cleaned up package metadata (license, authors, removed stale localized descriptions); default download folder is `~/Music/OnAir`.

## 2026.1

First public release. Modern animated UI, worldwide station search (radio-browser.info), live track info with album art, one-click track downloads (yt-dlp) with an offline library, recently-played history, MPRIS media keys, sleep timer, and more. Based on Advanced Radio Player by Yuri Saurov.
