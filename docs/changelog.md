# Changelog

This page lists the changes in each version of gfgRoyal Media Downloader, newest first; v1.0.1 is the current version.

[Back to the README](../README.md)

## v1.0.1 - December 2026

- 🐧 **Linux**: a `.deb` for Ubuntu, Debian, and Linux Mint and an AppImage for other distributions, with the whole app: the Browser with ads and trackers blocked, the download tools, the players, vaults, the companion extension, and `gfgmd`; [Linux](linux.md) says what differs
- 🪟 **A Windows 11 look**: a navigation pane, Mica behind the window, Windows' own shadow, rounded corners, and Snap Layouts, and **Paste link** beside a round search box
- 🧩 **Install** in Preferences > Network sets up the companion extension: the app carries it, connects your browser, and shows the three steps left, in the portable versions too
- 🏷️ The app's version is shown in **About** only, no longer in the window's title or the tray
- 🖼️ **Save as: Auto, Video, Audio, or Pictures**: Auto picks from each link (video sites, YouTube Music and Spotify, picture sites and posts)
- 🛡️ **Vaults**: make, unlock, browse, and manage gfgLock vaults in a tab of their own, while gfgLock works without its window: files as a list or a grid with search and previews, adding, exporting, renaming, and deleting, passwords and recovery keys, and each vault's settings. The tab gets and installs gfgLock in one click, matching this copy of the app
- 📥 **Downloads into a vault**: save new downloads straight into one, locked or not; Downloads shows them as one card with the vault's name, percentage, and speed, and lists them once you enter the vault's password; notifications say only "Vault download", and once the file is in the vault nothing about it stays in Downloads or the Library
- 🔎 **Search**: words in the search box search YouTube, or YouTube Music's songs with Audio chosen; results show with thumbnails, channels, lengths, and views, to download one or several; `gfgmd search` lists them
- 🌐 **Browser**: open a page inside the app, watch its video, and download it in up to the quality its own player uses; **Open in Browser** appears where a link offers less; **Incognito** keeps no history, cookies, or sign-ins
- 🏠 A **Home** button in the Browser (Alt+Home), and an icon alone for Incognito
- 🗂️ **Tabs and a speed dial** in the Browser: tabs sit in the title bar and come back after a restart, a closed one opens again with Ctrl+Shift+T, tabs form named groups, and a new tab shows your favorite sites as tiles, which the heart in the address bar adds to
- 🕘 **History** in the Browser (Ctrl+H): search it, open several pages at once, as a tab group too, and clear it
- 🛡️ **Ads and trackers are blocked** in the Browser by uBlock Origin Lite and Ghostery, in Incognito too; the shield beside the address allows a site's ads, and the blockers stay up to date by themselves. On YouTube, a video that starts slowly without its ads shows one steady loading ring
- 🔍 **Your search engine and DNS**: Google, Bing, DuckDuckGo, Brave, Startpage, Ecosia, or your own, and an encrypted DNS server for the Browser and downloads alike
- 🔑 **Sign in once, in the Browser**: every site's **Sign in** opens a tab there, YouTube's too, and closes it once you're signed in; downloads use the sites you're signed in to without asking, and keep up when a site renews the session
- 🎯 Download on a page's thumbnail reads the video's own page out of sight and offers the qualities its player has; while an advert plays, Download means the video after it
- 🔘 **Download** sits under the video that plays, a page's other videos carry a small button of their own, pages follow the app's light or dark theme, and the address shows without its `https://`
- ✂️ **Part of a video**: From and To times, or a chapter, download only that part, named with its times; **Exact cut** converts it to the exact times, on the graphics card (NVIDIA, AMD, or Intel) when the PC has one that can
- 📑 **One file per chapter**: a chaptered video becomes one numbered, tagged file per chapter in its own folder; an album video becomes its songs, each with its lyrics
- 🖼️ **Pictures**: a post's pictures save with its videos, a post with pictures only saves them, picture sites (pixiv, DeviantArt, Imgur, ArtStation, Flickr) and direct picture links save their pictures, into `Pictures\gfgRoyal Media Downloader`; Download options preview them, and `gfgmd` takes `--no-photos`
- 🔍 **Photo viewer**: zoom, pan, turn, slideshow, filmstrip, fullscreen, and Recycle Bin, with animated GIFs and WebP pictures playing
- 🗄️ The Library lists pictures with their own thumbnails, with a **Pictures** filter, and groups a post's pictures
- 🟢 **Spotify**: playlists, albums, and songs download from YouTube, matched on title, artists, and length, named "Artist - Title", and tagged with Spotify's details and cover; Download options list the songs to pick from
- 🧰 Two more download tools: gallery-dl (from Codeberg) for pictures and spotDL for long Spotify playlists, installed with the others, checked against their published checksums
- 🧰 The download tools come **by themselves** when the PC is online, with their progress on Downloads; one that fails is tried again quietly, and the app offers them only when it can't get those every download needs
- 🐞 Fixed: gallery-dl, for pictures, couldn't be downloaded any more, as its site refuses requests that name an old browser version; the app's requests now name the version Windows keeps up to date
- 🖼️ **Better video previews**: a video shows its own cover, or else a clear frame from inside it, past opening logos and black screens, in the Library, Downloads, and vaults, the same on every PC
- 🐞 Fixed: a copy of the app installed with pip couldn't load its window style
- 🐞 Fixed: a link or file sent to the open window (from the browser extension, or by opening the app again) was now and then lost on a busy PC
- 🐞 Fixed: the main window's short messages, such as "Already in the list", didn't show
- 🐞 Fixed: after the tools updated, Preferences > Tools showed their old versions for several seconds
- ✨ **A polished look**: buttons and their icons answer the pointer (a download arrow dips, a refresh turns), the tabs' and choices' highlight slides, menus and dialogs fade in, lists fade their hover, and a part folds open smoothly; all of it stays still when Windows' Animation effects is off; a chosen tab, Preferences section, or option shows its icon filled
- 🖼️ Larger thumbnails with rounded corners and the length on each; a saved file's row shows its type and quality, length, size, CC for subtitles, and Lyrics, each with its icon; a playlist's card looks like a stack with its count; Play on a thumbnail under the pointer
- 🗂️ The Library opens on **All**, with **Videos**, **Audio**, and **Pictures** tabs beside it, each with its count, as a list or a grid
- 🔐 **Move to vault** in Downloads and the Library takes one file or several, deleting the originals once the vault has them
- 🗑️ **Trash** in the Library lists deleted and moved files with their picture, type, length, and size, to download again or remove, one or several at once; they leave Downloads and the other tabs, and return when the file comes back
- ♻️ A video or song you already have in the chosen quality says **Already downloaded** and offers to open it; with other choices, Download options say which one you have
- 🏷️ The only video of an ordinary web page is saved under the page's name, without a "(1)" after it
- 🎧 The audio bar has room to breathe: the play controls sit in its middle with a round Play button, and its sliders are slimmer
- 🧵 **Videos at once**: a playlist or channel downloads up to four of its videos side by side, set for that download alone in Download options or its ⋯ menu; `gfgmd --videos-at-once N`
- 🏷️ A list that names its videos by link only (Dailymotion's playlists) gets each video's title, length, and thumbnail, read in the background; Part moved under Advanced in Download options
- 🚀 **The window opens sooner**, in about half the time on a slow PC: the pages you aren't looking at, Preferences, and the look for gfgLock come right after it
- ♿ **Screen readers:** password and number boxes say what they are for, and the buttons of a download, file, vault, subscription, or sign-in say which one they act on
- ⌨️ The music bar takes the keyboard on a click or Tab, with a focus ring, and the video player's keys work on it (plus S for shuffle and R for repeat); Space plays and pauses the song from the Library, and the Library's rows play on a double-click, Enter, or their thumbnail instead of a Play button; a playlist's, channel's, or post's group has an Open folder button, as a file has Show in folder
- ⏯️ Every row in Downloads has the button for what it is doing: **Pause**, **Resume**, **Download first**, or **Try again**, for a download and for each video of a list alone; a finished one plays on a double-click or its thumbnail's Play
- 🔝 Downloads shows what is happening first: in progress, then failed or trying again, then waiting, then ended, and a playlist's videos the same way; **Move up** and **Move down** act within the group, and rows glide to their new place
- 🧊 **Keep the PC responsive** (on by default): the download tools leave one processor thread free, and only one download at a time joins, converts, or writes into its files while the others keep downloading; `gfgmd --full-speed` turns it off
- ⚡ **YouTube links open in a second or two**: a video's qualities show with their sizes, and a playlist's videos are listed and ready to download; a video's subtitles, dubbed tracks, and chapters follow. When YouTube asks to confirm you're not a bot, the link is read the usual, slower way
- ⚡ **Downloads start in seconds**: a download uses what Download options already read, and takes a video's plain files first, moving to its streams in pieces when their server refuses
- 📏 The total size stays the one shown beside the quality, instead of moving up and down as the video downloads
- 🔓 Vimeo videos their owner lets other sites show, and `v.redd.it` videos, download without a sign-in
- 💬 A site that refuses a request now says so, instead of asking for a sign-in that wouldn't help
- 🐞 Fixed: videos picked from a YouTube mix could download as others, as YouTube makes the mix up anew each time
- 🐞 Fixed: a video of a kind MP4 can't hold (VP8, on some older sites) failed at the end; it is now saved as MKV
- 🐞 Fixed: songs of a Spotify list were skipped as having no match when the search for them broke off; it is tried once more
- 🐞 Fixed: a sign-in could fail to load at the moment it was being renewed
- 🐞 Fixed: yt-dlp refused some browsers' exported cookies files
- 🐞 Fixed: a video with one-channel (mono) sound couldn't be saved as Opus or OGG Vorbis at the highest bitrates
- 🐞 Fixed: videos from some sites (PeerTube's among them) showed a standard list of qualities instead of their own, with no sizes; one whose quality isn't known now offers only the best
- 🐞 Fixed: Ctrl+click and Shift+click in Downloads and the Library left out the row clicked just before
- ♾️ A YouTube mix, which never ends, downloads its first 50 videos
- ⚙️ **Preferences** has a **Speed** page, shorter words, and a line that says when a change is saved; Esc closes it
- ℹ️ **About** lists every shortcut and links to the privacy policy, the licences, and reporting a problem
- 🧹 Less on screen: no page titles, no tooltips that repeat a label, one progress bar for each download, and **Clear finished** and **When done** in the bottom bar of Downloads when they apply; the navigation pane stays folded or open as you left it
- 🔐 **Save to vault** in Download options keeps one download out of the vault chosen for new ones; a vault's password box keeps what is typed while a password is being checked
- 🧯 **The library survives trouble:** a damaged one is repaired as the app starts, keeping every entry that can be read; a full drive says so, and a download that ends meanwhile reaches the Library once there is room; the app never works on one library twice
- 🛑 A download the site answers with the same error ten times in a row ends instead of trying forever; a lost connection still keeps trying
- 🔑 A copied vault recovery key stays out of the clipboard history and leaves the clipboard after 2 minutes
- 🐞 Fixed: an unexpected error while gfgLock was downloading or working on a vault left it busy until the app closed
- 🐞 Fixed: a link sent to the app on its first start failed for want of the download tools, which were still on their way; it waits for them
- 🐞 Fixed: `gfgmd` ended with an error of its own when the drive it saved to was pulled out; it says that the folder can't be used
- 🐞 Fixed: a podcast's episodes, and other lists that name no IDs, didn't show in Download options, so they couldn't be picked
- 🐞 Fixed: a download whose title never arrived kept saying "Reading the link" after it had failed; it is called by its link
- 🐞 Fixed: a connection cut off while a link was read was reported as a change of the site
- 🐞 Fixed: long lists barely moved when the mouse wheel was turned fast
- 🐞 Fixed: windows for choosing files and folders opened in the app's own program folder; they open in Documents
- 🔒 A gfgLock vault open in gfgLock asks for its password here too, since its files are now closed to other programs

## v1.0.0 - November 2026

- 🖥️ The first release of the desktop app: queue, Download options, Library, Subscriptions, Sign-ins, Preferences, tray, notifications, and in-app updates
- 🌐 Every site yt-dlp supports, with YouTube channels and their tabs, and TikToks, Reels, X posts, and other short-form links
- 🎵 Music as MP3 320 kbps or other formats and bitrates, with square covers, tags, and synced lyrics
- ▶️ Built-in video and music players
- 🗣️ Dubbed audio tracks and subtitle choices for videos
- 🔑 Website sign-ins, subscriptions, scheduling, live recording, and the companion extension
- 🧰 yt-dlp, FFmpeg, and Deno downloaded, verified, and kept current by the app
- ⌨️ `gfgmd` replaces the YouTube Video Downloader script (`download_playlist.py`) with the same options and new ones; yt-dlp configuration files and plugins are always ignored (the script still loaded `config.txt`), and private or removed videos no longer keep a run retrying forever; Python 3.12 or later

Re-released on 26 November 2026 with these changes since its first build of 19 November. The in-app updater sees the same version number, so install this build over the first one to get them; your library, settings, and sign-ins stay.

- 🎵 **Extract audio** from a downloaded video, with the same format, cover, tag, and lyrics choices as an audio download
- 🗑️ **Remove** deletes a download's unfinished parts, asks only for unfinished downloads or ones with saved files, and can move saved files to the Recycle Bin; **Cancel and delete unfinished files** stops a download, deletes its unfinished parts (a paused one's too), and takes it off the list
- 🎬 The default preset is **Video, best quality MP4**, which replaces the 1080p and 720p MP4 presets
- ☑️ Select several downloads or library files (boxes on the thumbnails, Ctrl+click, Shift+click, Ctrl+A) and act on them together; songs and videos are told apart by their cover shape and a type badge
- 🔽 **Options** became the arrow on the **Download** button, which opens the download options for the link and closes them again
- 🔗 The link box holds a paste button while it is empty, takes only characters a link can hold (spaces and line breaks are dropped), and keeps several pasted links together as **+N more**
- ⚙️ Preferences lists its sections down the side (General, Downloads, Video, Audio, Network and schedule, Subscriptions, Tools, Updates and logs)
- 🗂️ **Downloads** holds work in progress and this session's finished downloads, which leave it when you quit (the Library keeps them); **Clear finished** sits above the list
- 📁 Single downloads go straight into the download folder; playlists, channels, profiles, and posts with several videos get folders of their own, and the `.archives` and `.incomplete` folders are hidden
- ♻️ A video downloaded before reads **Already downloaded** and plays the file you have, or downloads again when you deleted its file; **Download again** (in its menu and the Library) downloads it anyway, and a link already waiting in the list isn't added twice
- 📊 Audio downloads show how far the conversion has got, and the progress bar moves on downloads whose size the site doesn't list
- 📜 A playlist, channel, or several new subscription uploads list every video under one download, numbered, with each one's state, progress, and Play button; finished songs reach the Library and get their clean names as they land, not when the whole list ends
- 🗄️ The Library groups each playlist's and channel's files in one row that opens into them in the playlist's order, with **Play all**; a search opens the groups that hold matches
- ⏭️ A video whose download stops moving (its server stopped answering) waits while the rest of the list downloads, then tries again with fresh links; the progress bar counts what is saved and no longer jumps back between tries
- 💬 Every status, step, and message is in plain words: "Song 2 of 8", "About 3 minutes left", "Putting the video together", "Preparing the cover", and errors that say what to do, with tool output, codes, and file paths kept for the log
- 🔔 Playlist subscriptions read the whole playlist, so videos added at its end are found even when its first ones were downloaded before, and new uploads go in the playlist's own folder; uploads from sites other than YouTube are kept for **Download new**; the Subscribe dialog keeps a link it can't take and says why, including "You're already subscribed to this"
- 🚪 **Ctrl+Q** quits (asking first while downloading), the first close to the tray says the app is still running there, the tray's **Quit** quits even with the window open, and downloads stopped by quitting start again as soon as the app opens
- 🎧 Songs drop video clutter such as "(Official Video)" and "(Lyrics)" from their names and tags, and YouTube's quieter "stable volume" audio copy is never picked when the full one is offered
- ♻️ **Download again** in the Library keeps the file's own type (a song stays a song, an MKV stays an MKV) and says it was added; Choose folder on a download that couldn't save changes the folder of its own type
- ⌨️ Keyboard and screen reader use: the Download options video list, page tabs, Preferences sections, and every list's menu (Menu key or Shift+F10) work from the keyboard; notices are read out; text boxes have names; selected rows say so; focus never scrolls out of sight; toggle buttons show when they are on
- 🛡️ Reliability: a file that couldn't be finished, or a subtitle another program held open, no longer stops a download or loses its file; a playlist video that keeps failing is skipped after three tries instead of retrying the list forever; Cancel and Remove stay what they are when you quit right after; a download folder on an unplugged drive says so and offers **Choose folder**; the Library and long playlists stay fast
- ⌨️ `gfgmd` accepts links typed without `https://`, numbers retries by failed attempts only, and says a reason once
- 🛡️ Lyrics, thumbnails, and tool downloads use the proxy set in Preferences; a browser window's sign-in is read over a private pipe instead of a local debugging port; check boxes and radio buttons match the rest of the app and show a focus ring
- 🔁 A video of a signed-in playlist that fails with the sign-in (YouTube's signed-in downloads can break off partway) is downloaded once more by its own link without it, into the playlist's folder, so a song that downloads on its own also downloads in its playlist; with logging on, the log holds yt-dlp's own words for each failure
- 🔁 A playlist video that keeps breaking off with an error that doesn't name it (a missing part, "HTTP Error 403") is given up on like any other, so the list finishes; a download waiting to try again says why ("Trying again in 5 minutes · The connection dropped"); a list's videos you already have show **Downloaded before** as the list is read (yt-dlp's current wording, which names each one, wasn't recognized), and the summary leaves out a count of nothing saved ("7 downloaded before, 1 couldn't be downloaded"); a finished download deletes what earlier attempts left unfinished of the videos it saved, and a download leaving the list takes its other unfinished files with it
- ⌨️ Where a message points at the app's window (sign in, choose a folder, wait for a stream), `gfgmd` names its own option instead (`--cookies`, `--output-dir`, `--wait-for-video`)
- 🔏 A [privacy policy](../PRIVACY.md) lists every connection the app makes; the installers show it and let you turn off app update checks, download tool updates, and online lyrics, and connecting the companion extension is an installer choice too. Every exe carries the app's name and version, and releases are ready to be signed through SignPath ([Code signing policy](../README.md#code-signing-policy))
- 🗑️ Moving a playlist's, channel's, subscription's, or profile's files to the Recycle Bin removes its folder once it is empty (a channel's folder goes with its last tab folder; the download folder stays); WAV playlists no longer save the playlist's own cover beside their songs, which kept the folder; the empty folders yt-dlp leaves in `.incomplete` are removed when a download ends; and a video whose server never sent anything no longer leaves its thumbnail and empty part there once its download leaves the list
- ☕ **Keep the PC awake while downloading** (on by default) explains in Preferences what it does: no sleep or hibernation on its own while downloads run or wait to try again
- 🐞 Fixed: videos in AV1 played only their sound, over a black window, on PCs whose graphics card can't decode it; the app's own FFmpeg now shows them, up to 1080p
- 🐞 Fixed: choosing Audio only in the download options froze the app, then made two of its rows blink; a single click in the video player paused before a double click went fullscreen; download menus cut their text off; ticking a download in progress let go of it a moment later; a step yt-dlp names without "FFmpeg" read "Processing"; a YouTube playlist subscription's uploads went to a folder named "NA"; "Download again" could fetch a song twice after a retry; the portable `.7z` held the app in a `dist\gfgRoyal-Media-Downloader` folder away from its portable marker, so the unpacked copy kept its data in %APPDATA% instead of beside itself
- ⌨️ `gfgmd tools install` gets the download tools without opening the app, `gfgmd tools update` gets newer ones, and `gfgmd tools` lists them
- 🤖 `gfgmd --json` reports in JSON lines for scripts and AI agents, `gfgmd --help` shows examples, and `gfgmd skill install` installs the [Agent Skill](../skills/gfgmd/SKILL.md) that teaches Claude Code, Codex, Cursor, and other agents to use `gfgmd`
- 💡 **Smart Mode** (on by default): Download downloads at once with the Video or Audio defaults from Preferences; off, it opens Download options first. Its button sits at the right of the page tabs, and its bulb glows golden while it is on. It replaces presets, and the preset you used carries over as your defaults
- 🎚️ A **Video | Audio** switch beside the link box replaces the preset list; **Download** sits inside the link box and shows once it holds a link
- ❓ A link to one video inside a playlist asks **Download this video** or **Download the whole playlist**, showing the video's and the playlist's titles and pictures, and can remember the answer; `gfgmd` downloads just the video unless given `--whole-playlist`
- ⚡ Link details load faster: reading starts on paste, a YouTube link's title and thumbnail show within about a second, a playlist lists its videos as they are read, and a link read once opens again at once
- 🗂️ **Download options** keep the everyday choices in view and fold compatibility, subtitle placement, what goes in the file, the cover's shape, and SponsorBlock under **Advanced**; **Subtitles** lists the subtitles each video has (the creator's, the automatic captions, and folded machine translations); several links share one set of choices
- ⚙️ Every choice in Download options has a default in Preferences (video quality, recording live streams from the start, and audio's own cover, details, and chapter choices are new); SponsorBlock moved to Preferences > Downloads
- 🐞 Fixed: a file played in the built-in players couldn't be moved to the Recycle Bin until another file played or the app quit; deleting it while its audio was being extracted failed too. A file Windows can't move now stays in the Library and is named in the message
- 🐞 Fixed: reading a link ignored the proxy and IPv4 choices in Preferences, and a link read before another could show its details or error over the newer one
- ✨ Buttons, switches, check boxes, and menus ease between states, and the Advanced arrow turns as it opens; nothing moves while Windows' Animation effects is off
- 💬 Tooltips match the light or dark theme, show just below what they describe (above it at the window's bottom edge), and appear only on icon buttons and choices that need explaining
- 📶 On mobile data or another metered connection nothing updates on its own: app updates wait to download and yt-dlp, FFmpeg, and Deno wait to update, while **Download** in the update notice and **Update tools** still work; **Update on metered connections** in Preferences (off by default) lets them run there

[Full release notes →](../release_notes/)
