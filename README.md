<div align="center">

<img src="gfgmd/assets/icons/Square150x150Logo.scale-100.png" alt="gfgRoyal Media Downloader" width="96" />

# gfgRoyal Media Downloader

**Download and play videos, music, Shorts, playlists, channels, live streams, and pictures from YouTube, TikTok, Instagram, Facebook, X, and the other sites yt-dlp supports, and songs from Spotify links: a desktop app with a queue, search, built-in players, synced lyrics, subscriptions, website sign-ins, and a command-line tool, free and open source.**

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Python](https://img.shields.io/badge/Python-3.12%2B-3776AB.svg?logo=python&logoColor=white)](pyproject.toml)
[![Platform](https://img.shields.io/badge/Platform-Windows%2010%20%7C%2011-0078D4.svg)](#download--install)
[![Tests](https://github.com/ShahFaisalGfG/gfgRoyal-Media-Downloader/actions/workflows/tests.yml/badge.svg)](.github/workflows/tests.yml)

</div>

---

gfgRoyal Media Downloader saves a single video, a whole playlist, a channel, a Short or Reel, or a live stream as clean, quality-labeled files such as `Episode 001 (1080p).mp4`, and music as MP3 (320 kbps by default) or another format with its cover art and synced lyrics. Paste a link and press Download: Smart Mode downloads at once with your video or audio defaults, or turn it off to pick the quality, audio tracks, subtitles, and the exact videos you want. Play what you downloaded in the built-in video and music players. Downloads resume after a dropped connection, a crash, or a restart, and the app keeps its own copies of yt-dlp, FFmpeg, and Deno up to date so site changes don't break it.

> *Paste once. Come back to a finished playlist.*

It grew out of YouTube Video Downloader, an earlier command-line script. Version 1.0.0 was the first release of the desktop app for video and music, and the script lives on as the `gfgmd` command line, with the same options. Version 1.0.1 adds a Windows 11 look with a navigation pane and Mica, search, parts of videos and one file per chapter, pictures from posts and picture sites with a photo viewer, and Spotify playlists, albums, and songs.

---

## Table of Contents

- [Who Is This For?](#who-is-this-for)
- [Features](#features)
- [Screenshots](#screenshots)
- [Download & Install](#download--install)
- [Quick Start](#quick-start)
- [Search](#search)
- [Browser](#browser)
- [Video and Audio Formats](#video-and-audio-formats)
- [Lyrics](#lyrics)
- [Extract Audio](#extract-audio)
- [Part of a Video and Chapters](#part-of-a-video-and-chapters)
- [Pictures](#pictures)
- [Spotify](#spotify)
- [Built-in Players](#built-in-players)
- [Shorts, Reels, and Other Sites](#shorts-reels-and-other-sites)
- [Signing In to Sites](#signing-in-to-sites)
- [Subscriptions](#subscriptions)
- [Vault](#vault)
- [Scheduling and When-Done](#scheduling-and-when-done)
- [Live Streams](#live-streams)
- [Companion Browser Extension](#companion-browser-extension)
- [Command Line](#command-line)
- [Where Files Go](#where-files-go)
- [Keyboard Shortcuts](#keyboard-shortcuts)
- [Settings](#settings)
- [Privacy and Security](#privacy-and-security)
- [Code Signing Policy](#code-signing-policy)
- [Troubleshooting](#troubleshooting)
- [Roadmap](#roadmap)
- [Changelog](#changelog)
- [For Developers](#for-developers)
- [Responsible Use](#responsible-use)
- [License & Credits](#license--credits)

---

## Who Is This For?

- **Learners** saving course playlists to watch offline
- **Travelers and commuters** with slow or unreliable connections
- **Creators and archivists** keeping copies of their own uploads and channels
- **Anyone** who wants files that play everywhere, named by title and quality

---

## Features

- 📚 **Every kind of link**: YouTube videos, Shorts, playlists, and channels (Videos, Shorts, and Live tabs); TikToks, Instagram and Facebook Reels and posts, X posts, Snapchat Spotlight, Pinterest, and Reddit; and the other sites yt-dlp supports, such as Vimeo, Twitch, Dailymotion, and SoundCloud
- 🎯 **Video your way**: best quality up to 4K or any limit, MP4, MKV, or WebM, files that play everywhere or the best picture the site has, and the original audio track or dubbed languages too
- 🎵 **Music your way**: MP3 at 320 kbps by default, or 64 to 256 kbps, M4A, Opus, OGG, lossless FLAC or WAV, or the site's own stream; the thumbnail becomes a square album cover, and artist and title go in the tags
- 🎤 **Synced lyrics**: songs get a timed `.lrc` file from the site's captions, or from LRCLIB when the length matches, and plain lyrics in the file's tags
- 🔎 **Search**: type words in the search box to search YouTube, or YouTube Music's songs with Audio chosen, and download one result or several
- 🌐 **Browser**: open a page, watch its video, and choose **Download** without leaving the app, up to the quality the page's own player uses, with tabs, a speed dial, and ads and trackers blocked; **Incognito** leaves no history, cookies, or sign-ins behind
- ✂️ **Parts and chapters**: download only part of a video by its times or one of its chapters, or save one file per chapter (an album video becomes one song each, numbered and tagged)
- 🖼️ **Pictures**: a post's pictures saved with its videos (Instagram, X, Reddit, Pinterest, TikTok, Facebook, Tumblr, Bluesky), a post with pictures only, picture sites (pixiv, DeviantArt, Imgur, ArtStation, Flickr), and direct links to pictures
- 🟢 **Spotify**: playlists, albums, and songs, each song found on YouTube and saved as "Artist - Title" with Spotify's title, artists, album, track number, and cover
- ▶️ **Built-in players**: a video player with subtitles, audio tracks, speed, and fullscreen, a music player with a queue, shuffle, repeat, cover art, and lyrics that follow the song, and a photo viewer with zoom, a slideshow, and a filmstrip
- 🧾 **Pick the videos**: read a playlist or channel first, then filter, check ranges, or take only the videos you don't have yet
- 💬 **Subtitles and extras**: written or automatic subtitles in the languages you pick, embedded, as SRT or WebVTT files, or both; embedded thumbnail, details, and chapters; SponsorBlock marks or cuts sponsor segments
- 🗂️ **A full queue**: several downloads at once, per-site limits, pause, resume, retry, reorder, and progress on the taskbar; a playlist, channel, or subscription lists every video under it, each saved, waiting, or downloading, and **Videos at once** downloads up to four of one list's videos side by side
- ⏯️ **Resumable**: partial files continue, finished videos are skipped through per-playlist archives, and interrupted downloads resume when the app starts again
- 🔁 **Knows when to retry**: dropped connections retry with growing waits; a video whose server stops answering waits while the rest of its playlist downloads; a signed-in playlist's video that fails with the sign-in is downloaded once more without it; private, removed, or region-locked videos are skipped instead of retried forever; a sign-in request or a full disk stops and tells you why
- 🔑 **Website sign-ins**: one click opens the site in your own browser; sign in and click Done, and your private playlists, Watch later, Liked videos, and members-only or age-restricted videos download; sign-ins stay encrypted on your PC
- 🛡️ **Vault**: save new downloads straight into a gfgLock vault, an encrypted space with its own password, even while it is locked; the app keeps no record of them
- 🔔 **Subscriptions**: watch channels and playlists and download new uploads on a schedule, without downloading anything twice
- 🕑 **Scheduling**: start the queue at a set time, limit the speed by time of day, and sleep or shut down the PC when everything is done
- 🔴 **Live streams**: record from the start, or wait for a scheduled stream or premiere and record it when it begins
- 🧩 **Companion extension**: send the page you are watching to the app, or sign a site in, from Chrome, Edge, Opera, Brave, or Vivaldi
- 🗄️ **Library**: every finished download, searchable, in **All**, **Videos**, **Audio**, and **Pictures** tabs that count what each holds, with each playlist, channel, and post grouped in its own order, and Play or View, Play all, show in folder, extract audio, download again, and Recycle Bin
- ⌨️ **Command line**: `gfgmd` keeps the original script's options and exit codes for scripts and scheduled tasks
- 🎨 **Built for everyday use**: light and dark themes, buttons and switches that ease between states (still when Windows' Animation effects is off), keyboard shortcuts, tooltips on icon buttons and the choices that need explaining, tray icon, notifications, and in-app updates

---

## Screenshots

<details>
<summary>📸 Click to expand screenshots</summary>
<br />

| Downloads | Download options |
|---|---|
| ![A video and an album downloading](./screenshots/downloads.png) | ![A video's qualities, file types, and subtitles](./screenshots/options.png) |

| Search | Library |
|---|---|
| ![Videos a search found](./screenshots/search.png) | ![Saved videos, songs, and a playlist](./screenshots/library.png) |

| Dark theme | Preferences |
|---|---|
| ![Downloads in the dark theme](./screenshots/downloads_dark.png) | ![Preferences in the dark theme](./screenshots/preferences_video_dark.png) |

</details>

---

## Download & Install

With the Windows Package Manager, in a terminal:

```powershell
winget install gfgRoyal.MediaDownloader
```

It installs for your account; add `--scope machine` for every account on the PC. Or get a file from the [Releases page](https://github.com/ShahFaisalGfG/gfgRoyal-Media-Downloader/releases/latest):

| File | Use it when |
|---|---|
| `gfgRoyal-Media-Downloader_<version>_user_installer.exe` | You want it for your account only; no administrator rights needed |
| `gfgRoyal-Media-Downloader_<version>_system_installer.exe` | You want it for every account on the PC |
| `gfgRoyal-Media-Downloader_<version>_portable.exe` | You want one file that runs from anywhere and keeps its data beside itself |
| `gfgRoyal-Media-Downloader_<version>_portable.7z` | The same, unpacked, with `gfgmd.exe` included |
| `gfgRoyal-Media-Downloader-Companion_<version>_chrome.zip` | The companion browser extension (see [below](#companion-browser-extension)) |

The Windows files are signed as the [Code signing policy](#code-signing-policy) describes, and the installers show the [privacy policy](PRIVACY.md) before they install.

Windows 10 version 1809 or later, 64-bit. On first start the app offers to download its tools from their official releases: yt-dlp, FFmpeg, and Deno, which every download needs, and gallery-dl and spotDL, for pictures and long Spotify playlists (about 350 MB in all). Or choose **Use the installed tools** if you installed them yourself with winget. The app works without gallery-dl and spotDL: while either is missing, the same card on Downloads offers it, and one **Download tools** gets every missing tool (**Not now** hides the offer until the app starts again).

### Updating

The app checks GitHub once a day and installs updates when you quit, after checking the release's signature and checksums. Preferences > Updates and logs turns either step off. Your downloads, library, sign-ins, and settings stay.

On mobile data or another metered connection, nothing updates on its own: app updates wait to download, and yt-dlp, FFmpeg, and Deno wait to update, until you're off it. **Download** in the update notice and **Update tools** in Preferences > Tools still work there, and **Update on metered connections** in Preferences > Updates and logs (off by default) lets updates run there too.

---

## Quick Start

1. Copy a link from your browser, or type what you're looking for (see [Search](#search)).
2. Click **Paste link** at the top of **Downloads**. **Save as** beside the search box says what you get: **Auto** (the default) picks from the link (video sites give video, YouTube Music and Spotify give audio, picture sites and posts give pictures), or choose **Video**, **Audio**, or **Pictures** for every link. You can also press **Ctrl+V** to put the link in the search box, and press **Download** there.
3. With **Smart Mode** on (the default; it sits at the bottom of the navigation pane and its bulb glows while it is on), Download downloads at once with your Video or Audio defaults from Preferences. Turn **Smart Mode** off and Download opens **Download options** first, to choose the quality, subtitles, and which videos; Ctrl+Shift+O opens them either way.

Drag links from the browser onto the window to queue them, or drop a `.txt` file with one link per line. Turn on **Offer copied links** in Preferences and the app offers to download each link you copy. A link to one video watched inside a playlist asks whether to download that video or the whole playlist.

**Downloads** lists what is downloading, waiting, paused, or failed, and what finished since you opened the app; the **Library** keeps every finished file. Each row's own button fits what it is doing: **Pause**, **Resume**, **Download first**, or **Try again**, and a finished one plays on a double-click. A playlist or channel is one download that lists every video under it, each with its own button. Select several rows with the round box on their thumbnails, or Ctrl+click and Shift+click, to act on them together. The [user guide](docs/user-guide.md#the-downloads-list) explains the Downloads list in full.

---

## Search

Type words in the round search box (**Ctrl+K**) and press **Search** inside it: the results show where Download options open, each with its thumbnail, title, channel, length, and views. With **Audio** chosen under **Save as** it searches YouTube Music's songs; otherwise, YouTube. **Download** on a result follows Smart Mode (at once, or Download options first); tick several and **Download selected** takes them all. **More results** shows up to 50, Esc closes the results, and a search made in the last ten minutes comes back at once. Words pasted into the box search too.

From the command line, `gfgmd search WORDS` lists the results with their links (`--music` for songs, `--limit N` for how many).

---

## Browser

The **Browser** page (**Ctrl+2**) opens web pages inside the app, for watching a video first, or when a link offers less than its page does:

1. Type an address, or words to search the web, and play the video.
2. Click **Download**. One video opens Download options with its qualities; several show a list to pick from.
3. It downloads in **Downloads** like any other video.

- **Tabs** work as in any browser and come back after a restart. A new tab shows your **speed dial**; the pin beside the address adds the open page to it.
- **Ads and trackers are blocked** by uBlock Origin Lite and Ghostery, which keep themselves up to date. The shield beside the address allows a site's ads.
- Preferences > Network has the **search engine** and the **DNS** server, which downloads use too.

**Open in Browser** appears when a link holds no video the app can use, or only a low quality. **Incognito** keeps a separate session that is deleted when you leave it; a download started there goes on, and only the saved file stays. Preferences > Network > **Browsing data** clears Normal's history, sign-ins, and site data.

Copy-protected videos can't be downloaded, and Google doesn't allow signing in from a browser inside an app, so sign in to YouTube on the Sign-ins page. More in the [user guide](docs/user-guide.md#browser).

---

## Video and Audio Formats

Preferences > Video and Audio hold the defaults: Smart Mode downloads with them, and Download options start from them. Download options show the everyday choices first (quality and file type, or the audio format and quality; subtitles; dubbed tracks; lyrics) and fold the rest under **Advanced**.

- **Video**: the best available, or a limit from 2160p down to 360p, as MP4, MKV, or WebM, with subtitles and dubbed audio tracks in the languages you pick
- **Audio**: MP3 (320 kbps by default), M4A, Opus, OGG, FLAC, WAV, or the site's own sound, with the thumbnail as a square cover, and lyrics

The [user guide](docs/user-guide.md#video-and-audio-formats) lists every choice.

---

## Lyrics

Audio downloads save the song's lyrics as `<song>.lrc` beside the file, timed line by line, which the built-in music player and most music players show as the song plays, and plain lyrics in the file's tags (MP3, M4A, and FLAC). They come from the site's own captions, or from [LRCLIB](https://lrclib.net), a free and open lyrics database, when a song has none. Turn lyrics or the LRCLIB lookup off in Preferences > Audio; the lookup sends only the song's title, artist, album, and length. [How lyrics are found](docs/how-it-works.md#lyrics).

---

## Extract Audio

**Extract audio** in a finished download's menu (or a library video's) turns a video you already downloaded into a song, without downloading it again. It offers the audio download's choices: format and bitrate, the cover, the tags and chapters, and lyrics. The song goes in the audio folder.

**Remove** takes a download off the list and deletes its unfinished parts; for one that saved files, **Also move the saved files to the Recycle Bin** sends them there too. **Cancel and delete unfinished files** stops a download, deletes its unfinished parts, and takes it off the list at once. The [user guide](docs/user-guide.md#extract-audio-and-remove) has the details.

---

## Part of a Video and Chapters

1. For one video that isn't live, open **Advanced** in Download options and find **Part**.
2. Type where it starts and ends (`1:30`, `1:02:30`, or seconds; leave the end empty to run to the end), or pick one of the video's chapters to fill both.
3. Turn on **Exact cut** to start and end on the times you typed (slower); without it the part starts at the nearest keyframe, up to a few seconds early.

The file name carries the times, such as `Talk (1m30s-4m05s).mp4`. **Chapters** saves one file per chapter instead, in a folder named after the video: `01 Intro.mp3`, `02 First Song.mp3`, and so on, so an album video becomes one song each. More in the [user guide](docs/user-guide.md#part-of-a-video-and-chapters).

---

## Pictures

- A video download of an Instagram, X, Reddit, Pinterest, TikTok, Facebook, Tumblr, or Bluesky post saves its pictures too, and a post with pictures only saves them.
- A link to pixiv, DeviantArt, Imgur, ArtStation, or Flickr, or a direct link to a picture, saves its pictures whatever Video or Audio says.
- Pictures go to `Pictures\gfgRoyal Media Downloader`, and **View** in the Library opens them in the photo viewer.

Pictures download with gallery-dl, one of the download tools. More in the [user guide](docs/user-guide.md#pictures).

---

## Spotify

Paste a Spotify playlist, album, or song link. Spotify's own audio can't be downloaded, so each song is found on YouTube and downloaded as audio with your Audio defaults, whatever Video or Audio says:

1. Download options list the link's songs with their lengths; tick the ones you want.
2. The songs download into a folder named after the playlist or album, named "Artist - Title", with Spotify's title, artists, album, track number (for an album), and cover, and lyrics as for any song.

A song with no good match is listed as skipped, by name. Artist and podcast links aren't supported, and no Spotify account is needed or used. [How songs are matched](docs/how-it-works.md#spotify).

---

## Built-in Players

A double-click, Enter, or the Play on a thumbnail, in the Library or on a finished download, opens videos in the player window and songs in the music bar at the bottom of the app; **Play all** plays the list as filtered. Both continue where a file last stopped.

- **Video player**: its own window, with subtitles, audio tracks, speed, loop, keep on top, and fullscreen
- **Music player**: cover art, shuffle, repeat, and **Lyrics and up next**, with lyrics that light up and scroll with the song
- **Photo viewer**: zoom, a slideshow, and a filmstrip, opened by **View** on a picture

The [user guide](docs/user-guide.md#built-in-players) describes each player, and [Keyboard Shortcuts](#keyboard-shortcuts) lists their keys.

---

## Shorts, Reels, and Other Sites

Paste a link from any site yt-dlp supports: YouTube Shorts, TikToks, Instagram Reels and posts, Facebook Reels and videos, X posts, Snapchat Spotlight, Pinterest pins, Reddit posts, and sites such as Vimeo, Twitch, Dailymotion, and SoundCloud. Reddit posts, many Instagram and Facebook posts, and some TikToks and X posts need a sign-in to the site; sites protected with DRM (Netflix, Disney+) can't be downloaded. [The links the app recognizes](docs/how-it-works.md#links-the-app-recognizes).

---

## Signing In to Sites

Some videos need an account: your own private playlists, Watch later, and Liked videos, members-only and age-restricted videos on YouTube, and most posts on Instagram and Facebook. When a link or a download needs a sign-in, it stops with a **Sign in** button instead of retrying, and continues by itself once you have signed in. If a video of a signed-in playlist fails to download with the sign-in, the app downloads it once more by its own link without it, into the playlist's folder.

1. On the **Sign-ins** page, click **Sign in** next to the site. The site's sign-in page opens in Google Chrome (or your default browser) in a window of its own, so your everyday browsing isn't touched.
2. Sign in there, then click **Done** in the app. It closes that window and saves the sign-in.

A YouTube sign-in then offers **Watch later**, **Liked videos**, and **Your playlists** to download from. **Other ways to sign in** (in the site's ⋯ menu) signs in with another browser window, the companion extension, Firefox, or a `cookies.txt` file. Sign-ins are saved encrypted for your Windows account, and **Sign out** in the same menu deletes the sign-in from this PC. More in the [user guide](docs/user-guide.md#other-ways-to-sign-in) and in [how sign-ins are kept](docs/how-it-works.md#sign-ins).

---

## Subscriptions

On the **Subscriptions** page, subscribe to a channel or playlist as video or audio (with the defaults in Preferences at that time) and a check interval (every hour to once a day). By default only uploads from now on download; turn on **Earlier uploads too** to get the whole channel first. New uploads join the queue on their own, or wait for **Download new** when automatic downloads are off. Scheduled streams and premieres wait in the queue and record when they start.

Checks run while the app is open or in the tray; turn on **Start with Windows** to keep checking after a restart. Import your YouTube subscriptions from [Google Takeout](https://takeout.google.com/)'s `subscriptions.csv`, or export and import the app's own list. A subscription never downloads a video twice ([how](docs/how-it-works.md#subscriptions)).

---

## Vault

A vault is a virtual encrypted partition made by [gfgLock](https://github.com/ShahFaisalGfG/gfgLock), a free encryption app by the same developer: it keeps files encrypted with its own password, and unlocked in gfgLock it opens as a drive in File Explorer. The **Vault** tab (**Ctrl+6**) saves your downloads into one.

1. Without gfgLock, the tab offers **Download**: it gets the gfgLock that matches this copy of the app (the installer for your account, the one for every account, or the portable exe kept with this app's data), checks its publisher signature and SHA-256 checksum, and installs it with no further questions. Installing for every account shows Windows' administrator prompt once. A gfgLock you already have, of any kind, is found and used instead.
2. Click **Create vault**: gfgLock opens to make a vault that takes your downloads while it is locked, and to save its recovery key. Then click **Use for downloads** on its card in the Vault tab and type the vault's password. The password is checked by gfgLock and not kept; it makes sure downloads only go into a vault you can open, and the key it opens is the one pinned.
3. From then on, each finished download, with its subtitles and lyrics, is sealed into the vault's Videos, Music, or Pictures folder, even while the vault is locked (it joins at the next unlock). The vault's card says **New downloads are saved here**. In Downloads and in notifications these are named **Vault download**, with no title, link, or thumbnail; once the files are in the vault, the download leaves the list, and the Library keeps nothing of it. **Stop using for downloads** on that card saves downloads in your folders again, with no password.

While a vault download runs, its files are kept in a private folder inside this app's data folder, left out of Windows Search, and never in your Videos or Music folders; once sealed, they are deleted from it. They are on the disk unencrypted only for that time, as any download is until it finishes.

**Unlock** asks for the vault's password in this app and hands it to gfgLock, which opens the vault as a drive without showing its window (gfgLock starts minimized if it isn't running). **Lock** locks it again; files still open for writing are waited for. A vault whose header was replaced gets no downloads until you choose it again.

The tab lists only vaults that take files while locked. A vault created in gfgLock itself is **Sealed**: nothing can be put into it without its password, so downloads can't go into it. When gfgLock has sealed vaults, **Use a sealed vault from gfgLock** at the bottom of the tab shows the steps: unlock the vault in gfgLock, choose **Allow adding files while locked** in its **More actions**, and come back. A chosen vault that is sealed later stops receiving downloads, and the app says so.

## Scheduling and When-Done

- **Start downloads at** (Preferences > Network): new downloads wait until that time; **Start now** in the bottom bar overrides it.
- **Speed limits by time of day**: for example 500 KB/s from 09:00 to 18:00. The limit is shared by every running download; live recordings are never slowed.
- **When done**: quit the app, sleep, hibernate, or shut down, chosen in the bottom bar while downloads run, after a 60-second countdown you can cancel.
- **Keep the PC awake while downloading** (Preferences > Downloads, on by default): Windows doesn't sleep or hibernate on its own while downloads run or wait to try again. The screen can still turn off, and Sleep in the Start menu still works.
- **Keep the PC responsive** (Preferences > Speed, on by default): the download tools leave one processor thread free for Windows, and only one download at a time joins, converts, or writes into its files ([why](docs/how-it-works.md#keeping-the-pc-responsive)).

---

## Live Streams

The download options show **Live now** or **Starts** for streams. A live stream records from its beginning where the site allows it; a scheduled stream or premiere waits in the queue and starts recording on time. MKV is used for recordings, since it stays playable even when a recording stops early.

---

## Companion Browser Extension

The companion adds a toolbar button and a right-click entry to Chrome, Edge, Opera, Brave, and Vivaldi:

- **Download this page**, or right-click a link or video: the app downloads it with your Video or Audio defaults, or opens Download options for it when Smart Mode is off.
- **Sign this site in to the app**: sends that site's cookies to the app. The extension asks for permission to read that one site's cookies on that click and gives the permission back right after.

The installers connect the extension to the app. Until the extension is in the Chrome Web Store, load it from the release's zip: unzip it, open `chrome://extensions`, turn on Developer mode, and choose **Load unpacked**.

---

## Command Line

`gfgmd` downloads from a terminal, a script, or a scheduled task, with the original script's options and exit codes. The installers can add it to PATH (an option on the last page), and the portable `.7z` includes `gfgmd.exe`.

```powershell
gfgmd "https://www.youtube.com/playlist?list=PLAYLIST_ID"
gfgmd "https://music.youtube.com/playlist?list=PLAYLIST_ID" --audio
gfgmd search "lofi beats" --limit 5
```

[Command line](docs/command-line.md) covers the exit status, JSON output for scripts and AI agents, and the Agent Skill; the [command reference](skills/gfgmd/references/commands.md) lists every option.

---

## Where Files Go

Videos go to `Videos\gfgRoyal Media Downloader`, audio to `Music\gfgRoyal Media Downloader`, and pictures to `Pictures\gfgRoyal Media Downloader` (Preferences > Downloads changes them). A single download goes straight into that folder; a playlist, channel, profile, or post with several videos gets a folder of its own. Files are named after the title and the quality, such as `Episode 001 (1080p).mp4`.

A video downloaded before isn't downloaded twice: its entry reads **Already downloaded**, and **Play** opens the file you have. **Download again** in its menu, or in the Library, downloads it once more anyway. [Every folder and file name](docs/how-it-works.md#where-files-go).

---

## Keyboard Shortcuts

| Shortcut | Action |
|---|---|
| Ctrl+V | Paste the copied link |
| Enter | Download (at once with Smart on, or through Download options) |
| Ctrl+Shift+O | Open Download options for the link |
| Space | Pause or resume the selected download |
| Ctrl+Shift+P | Pause or resume every download |
| Ctrl+1 to Ctrl+6 | Downloads, Browser, Library, Subscriptions, Sign-ins, Vault |
| Ctrl+, | Preferences |
| Ctrl+Q | Quit (closing the window keeps the app in the tray; asks first while downloading) |

In the players, Space or K plays or pauses, J and L go back or ahead 10 seconds, and F goes fullscreen. The [user guide](docs/user-guide.md#keyboard-shortcuts) lists every shortcut.

---

## Settings

**Preferences** (Ctrl+,) lists its sections down the side: General, Downloads, Video, Audio, Speed, Network, Subscriptions, Tools, and Updates and logs. Video and Audio hold the defaults Smart Mode downloads with. **Reset to defaults** puts folders, quality, speed limits, the proxy, and the start time back; your downloads, library, subscriptions, and sign-ins stay. [Every setting and its default](docs/settings.md).

---

## Privacy and Security

- **No accounts, no telemetry, no ads.** The app contacts the sites you download from, GitHub and Codeberg (for its own updates and the tools), LRCLIB for lyrics, YouTube's search when you search, Spotify's public pages for Spotify links, the pages you open in Browser (and the search engine you chose there), the DNS server you choose, if any, and nothing else. The [privacy policy](PRIVACY.md) lists each connection; the installers let you turn off the ones the app makes on its own, and Preferences turns them off at any time.
- **Sign-ins stay on your PC**, encrypted for your Windows account, and are never written to logs.
- **Verified downloads.** The download tools must match their published checksums, and app updates must carry the release signature.
- **No administrator rights** are needed to run the app or to install it for your account.

[Privacy and security in detail](docs/how-it-works.md#privacy-and-security).

---

## Code Signing Policy

Free code signing provided by [SignPath.io](https://about.signpath.io/), certificate by [SignPath Foundation](https://signpath.org/).

Releases are built from this repository by GitHub Actions and signed through SignPath once the project is accepted into the SignPath Foundation's program for open-source projects; until then they are unsigned. Signed files name SignPath Foundation as their publisher, and each release is approved by hand before it is signed.

- Committers and reviewers: [Shah Faisal](https://github.com/ShahFaisalGfG)
- Approvers: [Shah Faisal](https://github.com/ShahFaisalGfG)

Privacy policy: see [PRIVACY.md](PRIVACY.md). This program connects only to the sites and searches you use, GitHub, Codeberg, and LRCLIB, as that page describes.

---

## Troubleshooting

| Message | What to do |
|---|---|
| **Sign-in needed** / **This is private. Sign in with an account that can see it** | Sign in to the site on the Sign-ins page; waiting downloads and the link you opened continue on their own |
| **This is private** / **removed** / **isn't available in your country** | The video is skipped; the rest of the playlist continues |
| **The video's link has expired** | Click **Open in Browser**, play the video, and click **Download**: the same download goes on |
| **The drive is full** | Downloads pause; free some space or choose another folder, then **Resume all** |
| **The site wants to check that you aren't a bot** | The app updates its download tools and tries again; signing in to the site usually ends these checks |
| **The download tools are missing or damaged** | Click **Update tools** on the download (it installs them all again), or **Download tools** in Preferences > Tools when they're missing; **Previous version** after a bad update |

[Every message and what to do](docs/troubleshooting.md).

Still stuck? [Open an issue](https://github.com/ShahFaisalGfG/gfgRoyal-Media-Downloader/issues) with the link (if you can share it) and, with logging turned on in Preferences, the last lines of the log, which hold yt-dlp's own words for each failure. Logs never contain your sign-ins.

---

## Roadmap

| Target | Plan |
|---|---|
| **1.0.x** | Fixes and polish |
| **Companion** | Chrome Web Store listing, and sending a right-clicked picture to the app |
| **Later** | A whole profile's pictures from a post site, Spotify artist pages, per-subscription folders and file names, more languages for the interface |

Have a feature idea? [Open an issue](https://github.com/ShahFaisalGfG/gfgRoyal-Media-Downloader/issues).

---

## Changelog

What's new: the [changelog](docs/changelog.md) lists every version's changes, and the [release notes](release_notes/) describe each release.

---

## For Developers

The app is Python 3.12 and PySide6, with an engine that drives yt-dlp, FFmpeg, Deno, gallery-dl, and spotDL, and a companion extension built with WXT and TypeScript.

- [Development](docs/development.md): running from source, tests, builds, and signing releases
- [How it works](docs/how-it-works.md): the download tools, links, quality and speed, where files go, and privacy and security
- [Settings](docs/settings.md): every setting, its key in `settings.json`, and its default
- [Command line](docs/command-line.md), with the [command reference](skills/gfgmd/references/commands.md) and the [JSON events](skills/gfgmd/references/json-events.md)
- [Changelog](docs/changelog.md)

---

## Responsible Use

Download only videos you own or have permission to save, and follow each site's terms and the copyright law where you live. This project is not affiliated with or endorsed by YouTube, Google, or any other site.

---

## License & Credits

Released under the [MIT License](LICENSE): free to use, modify, and distribute. Bundled components and the separately downloaded tools are listed in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

Downloads are made by [yt-dlp](https://github.com/yt-dlp/yt-dlp), with [FFmpeg](https://ffmpeg.org/) for merging and probing and [Deno](https://deno.com/) for YouTube's JavaScript challenges. Pictures are saved by [gallery-dl](https://github.com/mikf/gallery-dl), and long Spotify playlists are read by [spotDL](https://github.com/spotDL/spotify-downloader).

Built with ❤️ by **Shah Faisal** · [Portfolio](https://shahfaisalgfg.github.io/) · [LinkedIn](https://www.linkedin.com/in/shahfaisalgfg) · [shahfaisalgfg@gmail.com](mailto:shahfaisalgfg@gmail.com)

---

*Paste once. Come back to a finished playlist.* 📥
