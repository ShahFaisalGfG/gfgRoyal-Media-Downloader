# Settings

This page lists every setting in Preferences, the key it is saved under in `settings.json`, and its default, followed by the few values the app keeps there on its own. Keys are written as `section.name`, the way they nest in the file.

[Back to the README](../README.md)

## Where Settings Are Kept

The installed app keeps `settings.json` and its logs in `%APPDATA%\gfgRoyal Media Downloader`, and everything large or tied to this PC (the library, the download tools, caches, sign-ins, and updates) in `%LOCALAPPDATA%\gfgRoyal Media Downloader`. The portable app keeps both in a `gfgRoyal Media Downloader data` folder beside its exe, and uses the installed locations when that folder can't be written. Running from source keeps `settings.json` next to the code, in `gfgmd\utils`, and the library and tools in `build\local`, so it never touches an installed copy. On Linux the folders are `~/.config/gfgRoyal-Media-Downloader` and `~/.local/share/gfgRoyal-Media-Downloader`.

A setting missing from `settings.json`, or one with a value the app doesn't accept, takes its default, and when the file can't be read at all, the app uses the defaults and says so. **Reset to defaults** at the bottom of Preferences puts folders, quality, speed limits, the proxy, and the start time back to their defaults; your downloads, library, subscriptions, and sign-ins stay.

## General

| Setting | Key | Default | What it does |
|---|---|---|---|
| App theme | `theme` | `system` | System (follow Windows), Light (`light`), or Dark (`dark`) |
| Start with Windows | `startup.start_with_windows` | Off | Starts in the tray so subscriptions keep being checked; needs the installed app |
| Start in the tray | `tray.start_minimized` | Off | Opens in the tray instead of a window |
| Keep running in the tray when closed | `tray.close_to_tray` | On | Off, closing the window quits |
| Offer copied links | `clipboard.watch` | Off | When you copy a link the app can download, it offers to |
| Notifications | `notifications.enabled` | On | When downloads finish, fail, or need a sign-in, and when subscriptions find new uploads |

## Downloads

| Setting | Key | Default | What it does |
|---|---|---|---|
| Videos | `downloads.folder` | Empty: `Videos\gfgRoyal Media Downloader` | Where videos go; empty uses the default, or the original script's `Videos\youtube-video-downloader` when it already holds downloads |
| Audio | `downloads.audio_folder` | Empty: `Music\gfgRoyal Media Downloader` | Where audio goes |
| Pictures | `downloads.photo_folder` | Empty: `Pictures\gfgRoyal Media Downloader` | Where pictures go |
| Save the pictures in posts | `downloads.save_photos` | On | A video download of a post saves the post's pictures too, and a post with pictures only saves them |
| Smart Mode | `downloads.smart_mode` | On | On, Download downloads at once with the Video and Audio defaults; off, it opens Download options first |
| Download as | `downloads.kind` | `auto` | **Save as** beside the search box: `auto` (picked from each link), `video`, `audio`, or `photo` (pictures); links from the browser extension and the tray use it too |
| A video in a playlist | `downloads.playlist_links` | `ask` | For a link to one video watched inside a playlist: ask each time, download just the video (`video`), or download the whole playlist (`playlist`) |
| Record live streams from the start | `downloads.live_from_start` | On | Download options start with this for a stream that is live now, where the site allows it |
| Cut parts at the exact times | `formats.exact_cut` | Off | Converts a part of a video or song again to start and end on the times you typed; off, it starts at the nearest keyframe |
| File names | `downloads.filename_style` | `title-quality` | Title (quality), Title (`title`), Upload date - Title (`date-title`), or Playlist number - Title (`index-title`) |
| Action, when downloads finish | `schedule.when_done` | `nothing` | Do nothing, quit the app (`quit`), sleep (`sleep`), hibernate (`hibernate`), or shut down (`shutdown`); the starting choice each time the app opens, which **When done** in the bottom bar changes for now |
| Clear the list when the app closes | `downloads.clear_finished_on_exit` | On | Finished downloads leave the list when you quit; their files stay in the Library, and failed and unfinished downloads stay |
| Keep the PC awake while downloading | `downloads.keep_awake` | On | Windows doesn't sleep or hibernate on its own while downloads run or wait to try again |
| Remove originals (Vaults) | `vaults.remove_originals` | On | Files added to a vault in the Vaults tab move there: the originals go to the Recycle Bin once the vault has them |
| Sponsor parts (SponsorBlock, YouTube) | `formats.sponsorblock` | `off` | Off, mark sponsor parts as chapters (`mark`), or cut them out (`remove`), for video and audio alike |
| SponsorBlock categories | `formats.sponsorblock_categories` | `sponsor`, `selfpromo`, `interaction` | Which parts count: Sponsor, Self promotion, Interaction reminder, Intro (`intro`), Outro (`outro`), Preview or recap (`preview`), Filler (`filler`), and Non-music section (`music_offtopic`) |

## Video

These are the Smart Mode defaults for video, and Download options start from them.

| Setting | Key | Default | What it does |
|---|---|---|---|
| Quality | `formats.max_height` | `0` (Best available) | The best quality up to 2160, 1440, 1080, 720, 480, or 360, measured on the shorter side; a video offered only lower downloads its best |
| File type | `formats.container` | `mp4` | MP4, MKV (`mkv`), or WebM (`webm`) |
| Subtitles | `formats.subtitles`, `formats.subtitle_langs` | `none`, `en.*` | Whether subtitles are saved (`none`, or where they go: `embed`, `sidecar`, `both`), and the languages, as yt-dlp patterns (`en.*` is every kind of English) |
| Audio tracks | `formats.audio_tracks` | `original` | The original language only, the original and chosen languages (`languages`), or every language available (`all`) |
| Extra audio languages | `formats.audio_langs` | None | Short language codes, such as `es` and `pt-BR`; extra languages need MP4 or MKV |
| One file per chapter | `formats.split_chapters` | Off | A video with chapters is saved as one file per chapter, in a folder named after the video |
| Compatibility (Advanced) | `formats.codec_profile` | `balanced` | Plays everywhere (`compatible`), Balanced (highest resolution first), or Best quality (`best`) |
| Subtitle placement (Advanced) | `formats.subtitle_placement` | `embed` | Inside the video, as separate files (`sidecar`), or both (`both`); kept for when languages are chosen again |
| Subtitle file type (Advanced) | `formats.subtitle_format` | `srt` | SRT or WebVTT (`vtt`) |
| Automatic captions (Advanced) | `formats.auto_subtitles` | Off | The site's machine-made captions for a video without written subtitles in these languages |
| Save the thumbnail in the file (Advanced) | `formats.embed_thumbnail` | On | |
| Save the details in the file (Advanced) | `formats.embed_metadata` | On | The title, uploader, and date |
| Save chapter marks in the file (Advanced) | `formats.embed_chapters` | On | |

## Audio

These are the Smart Mode defaults for audio, and Download options start from them.

| Setting | Key | Default | What it does |
|---|---|---|---|
| Format | `formats.audio_format` | `mp3` | MP3, M4A (`m4a`), Opus (`opus`), OGG (`vorbis`), FLAC (`flac`), WAV (`wav`), or Original, the site's own sound (`best`) |
| Quality | `formats.audio_quality` | `320` | 320, 256, 192, 160, 128, 96, or 64 kbps; FLAC, WAV, and Original have none |
| Lyrics | `formats.lyrics` | On | Timed lyrics (`.lrc`) from the site's captions |
| Look up lyrics online | `formats.lyrics_online` | On | Asks LRCLIB when a song has no captions |
| One song per chapter | `formats.audio_split_chapters` | Off | A video with chapters (an album, a mix) is saved as one numbered song per chapter, in a folder named after the video |
| Save the cover in the file (Advanced) | `formats.audio_embed_cover` | On | The video's thumbnail becomes the song's cover (WAV songs get it as a picture next to the file) |
| Cover shape (Advanced) | `formats.cover` | `square` | Square like an album cover, or the original shape (`original`) |
| Save the details in the file (Advanced) | `formats.audio_embed_metadata` | On | The title, artist, and date |
| Save chapter marks in the file (Advanced) | `formats.audio_embed_chapters` | On | |

## Speed

| Setting | Key | Default | What it does |
|---|---|---|---|
| Downloads at once | `downloads.concurrent` | `0` (Automatic) | How many downloads run at the same time, 1 to 8; Automatic runs three, with at most two or three per site |
| Parts at once | `downloads.fragments` | `0` (Automatic) | How many pieces of one video download at the same time: 1, 2, 4, 6, 8, 12, or 16; Automatic is 8, and **Test** under Best settings for this PC finds the fastest |
| Attempts | `downloads.max_attempts` | `0` | Attempts after a temporary problem, waiting longer each time, up to five minutes; `0` keeps trying until the download finishes or you stop it, except when the site answers with the same error ten times in a row |
| Keep the PC responsive | `downloads.keep_responsive` | On | The download tools leave one processor thread free, and only one download at a time joins, converts, or writes into its files; applies to downloads that start after the change |

## Network

| Setting | Key | Default | What it does |
|---|---|---|---|
| Speed limit (KB/s) | `network.limit_kib` | `0` | The total for all downloads; `0` is no limit, and live recordings are never slowed |
| Limits by time of day | `network.limit_windows` | None | Each limit is saved as `{"start": "09:00", "end": "18:00", "limit_kib": 500}` |
| Start downloads at | `schedule.queue_start` | Empty | New downloads wait until this time (24-hour, such as `02:00`); empty starts them right away |
| Proxy | `network.proxy` | Empty | Only if your network needs one, such as `http://proxy:8080`; downloads, lyrics, thumbnails, and the download tools go through it (a SOCKS proxy: downloads only) |
| DNS | `network.dns`, `network.dns_custom` | `auto` | Looks up site names for the Browser and downloads, encrypted: `cloudflare`, `google`, `quad9`, `adguard`, `mullvad`, or the `https://` address of a `custom` server; `auto` leaves it to Windows. With a proxy, the proxy does it |
| Connect over IPv4 only | `network.force_ipv4` | Off | Try this if downloads are slow or fail to connect |
| Search engine | `browser.search`, `browser.search_custom` | `duckduckgo` | For words typed in the Browser's address bar: `google`, `bing`, `duckduckgo`, `brave`, `startpage`, `ecosia`, or a `custom` address with `%s` for the words |
| Block ads and trackers | `browser.block_ads` | On | With uBlock Origin Lite and Ghostery (their lists on Linux), on every page of the Browser |
| Allowed sites | `browser.allowed_sites` | None | Where ads are allowed; the shield in the Browser adds one |

## Subscriptions

| Setting | Key | Default | What it does |
|---|---|---|---|
| Check new subscriptions | `subscriptions.interval_hours` | `6` | Every 1, 3, 6, or 12 hours, or once a day (`24`) |
| Download new uploads automatically | `subscriptions.auto_download` | On | Off, new uploads wait for **Download new** |

## Tools

| Setting | Key | Default | What it does |
|---|---|---|---|
| Source | `tools.source` | `managed` | Managed by the app, which keeps them up to date, installed on this PC (`path`), or chosen by you (`custom`) |
| Updates | `tools.channel` | `stable` | Stable, or early fixes, updated daily and less tested (`nightly`) |
| Update automatically | `tools.auto_update` | On | Once a day; on a metered connection, only when Updates and logs allows it |
| yt-dlp, FFmpeg, Deno, gallery-dl, and spotDL program | `tools.ytdlp_path`, `tools.ffmpeg_path`, `tools.deno_path`, `tools.gallery_dl_path`, `tools.spotdl_path` | Empty | Each program's path, for programs you choose |

## Updates and Logs

| Setting | Key | Default | What it does |
|---|---|---|---|
| Check automatically | `updates.auto_check` | On | Once a day while the app runs |
| Install automatically | `updates.auto_install` | On | Downloads in the background and installs when you quit |
| Update on metered connections | `updates.allow_metered` | Off | Off, app updates and download tool updates wait until you're off mobile data or another limited connection; **Download** in the update notice and **Update tools** still work |
| Keep logs | `advanced.enable_logs` | Off | **Open logs folder** and **Clear logs** sit beside it |
| What to log | `advanced.log_level` | `critical` | Errors only, or everything (`all`) |

## Kept by the App

These values have no control in Preferences; the app saves them as you use it.

| Key | Default | What it holds |
|---|---|---|
| `downloads.retry_delay` | `10` | Seconds before the first retry after a temporary problem; the wait doubles up to five minutes |
| `downloads.vault`, `downloads.vault_name`, `downloads.vault_pin` | Empty | The gfgLock vault new downloads are sealed into (its id), its name, and its key's fingerprint, pinned when **Save new downloads here** was turned on for it; empty keeps downloads in the folders above |
| `player.volume`, `player.muted`, `player.speed` | `0.8`, `false`, `1.0` | The players' volume, mute, and speed |
| `player.repeat`, `player.shuffle` | `off`, `false` | The music player's repeat (`off`, `all`, or `one`) and shuffle |
| `player.video_width`, `player.video_height` | `960`, `540` | The video player window's size |
| `vaults.list_grid`, `vaults.files_grid` | `false` | Whether the vaults, and an open vault's files, show as a grid |
| `vaults.sort`, `vaults.show_hidden` | `name`, `false` | The order of an open vault's files (`name`, `date`, or `size`), and whether hidden ones show |
| `tray.told_running` | `false` | Whether the app has said, on the first close to the tray, that it is still running there |
| `install.connections` | Empty | The installer's connection choices as they were last applied, such as `OnlineLyrics=0;ToolUpdates=1;UpdateChecks=1` |
