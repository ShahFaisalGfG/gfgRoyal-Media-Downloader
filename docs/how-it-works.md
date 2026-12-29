# How It Works

This page explains what happens under the hood: the download tools, the links the app recognizes, quality and speed, how lyrics and Spotify songs are found, subscriptions, sign-ins, where files go, and privacy and security.

[Back to the README](../README.md)

## The Download Tools

yt-dlp does the downloading, FFmpeg merges, converts, and tags, Deno solves YouTube's player challenges, gallery-dl saves pictures, and spotDL reads Spotify playlists past their first 100 songs. The app downloads them from their official releases ([yt-dlp](https://github.com/yt-dlp/yt-dlp/releases), [yt-dlp's FFmpeg builds](https://github.com/yt-dlp/FFmpeg-Builds/releases), [Deno](https://github.com/denoland/deno/releases), [gallery-dl](https://codeberg.org/mikf/gallery-dl/releases) on Codeberg, [spotDL](https://github.com/spotDL/spotify-downloader/releases)), checks every file against the checksums those projects publish, and keeps them in `%LOCALAPPDATA%\gfgRoyal Media Downloader\tools`. Missing ones download by themselves whenever the PC is online. They update once a day and right after a download fails in a way a newer yt-dlp usually fixes. gallery-dl ignores its configuration files, and spotDL keeps its settings in the app's folder, so neither reads or changes a setup of your own. Preferences > Tools shows each version, switches yt-dlp to early fixes (updated daily), goes back to the previous version, or uses programs already installed on this PC or in a folder you choose. Its one button takes the next step: **Download tools** while one is missing, **Check for updates**, and **Update tools** once a check finds newer versions, which installs just those. Preferences > Updates and logs works the same way for the app itself: **Check for updates**, then **Update to** the new version, then **Restart to install**.

The players use Qt Multimedia with FFmpeg, decoding on the graphics card where it can. The FFmpeg inside Qt can't decode AV1, which YouTube uses for many videos, without a graphics card that does. On other PCs the video window takes the picture from the app's own FFmpeg, which decodes on the processor, while Qt plays the sound. A PC too slow for the full size gets a smaller picture. Codec packs aren't used: K-Lite's serve older players, and VLC keeps its codecs to itself.

## Links the App Recognizes

Paste a link from any site yt-dlp supports. These short-form and social links are recognized, cleaned of share-tracking parameters, and saved as described in [Where Files Go](#where-files-go):

| Site | Links |
|---|---|
| YouTube | Shorts (`/shorts/`), and channels' Shorts tabs |
| TikTok | Videos and photo posts (`/@user/video/`), share links (`vm.tiktok.com`), and profiles (`/@user`) |
| Instagram | Reels (`/reel/`, `/reels/`), posts including carousels (`/p/`), and stories (needs a sign-in) |
| Facebook | Reels (`/reel/`, `/share/r/`), videos (`/watch`, `/videos/`, `fb.watch`) |
| X (Twitter) | Posts with one or more videos (`/status/`), and `t.co` links |
| Snapchat, Pinterest, Reddit | Spotlight, pins (`pin.it`), and posts (`v.redd.it`) |

Some sites list a playlist's videos by link alone, with no titles (Dailymotion, for one): the app then reads each video's title, length, and thumbnail with yt-dlp in the background, a few at a time, in Download options and in Downloads. A post's pictures are saved too (see [Pictures](user-guide.md#pictures)). Many Instagram and Facebook posts, and some TikToks and X posts, need a sign-in to the site; sites protected with DRM (Netflix, Disney+) can't be downloaded, and Spotify's songs come from YouTube (see [Spotify](#spotify)).

A Vimeo video that its owner lets other sites show, and a `v.redd.it` video, are read without an account from what the site serves to everyone. A Reddit post needs a [sign-in](user-guide.md#other-ways-to-sign-in) to Reddit, which refuses downloads of posts without one.

## Quality and Speed

A download starts from the details Download options read, kept for up to 30 minutes, so the link isn't read a second time. Without them, a signed-out YouTube video up to 2160p is first read the quick way, which skips YouTube's JavaScript challenge. When either way fails, the link is read in full at once. Balanced quality ranks both combined and separate video streams by resolution. At the same resolution, separate video takes priority so the downloader can pick the audio track. Among equivalent streams, plain files start sooner and their size is known. When their server refuses or never answers, the next try prefers streams in pieces.

For links on `allxh.blog` and `xhopen.com`, the app checks the public stream list preloaded by the page. That list can contain higher resolutions than the fallback video in the page markup.

The quality limit applies to the shorter side, so 1080 suits landscape videos and portrait Shorts alike. **Plays everywhere** prefers H.264 video and AAC sound, which every player handles; **Best quality** allows AV1 and VP9, which older devices may not play. Streams download eight pieces at a time by default; **Test** (Preferences > Speed) measures 4, 8, and 16 on your connection and keeps the fastest. Three downloads run at once by default, with at most two or three per site.

A playlist or channel is one download, so its videos save one after another. **Videos at once** (1 to 4) downloads several of them side by side: choose it in Download options when you add the list, or later from the list's ⋯ menu in Downloads, where a change takes effect at once and the list goes on from its partial files. It belongs to that download alone and goes when you remove it, and **Downloads at once** still counts the list as one download. Each of its runs takes every Nth video, so the list still saves roughly in its order.

## Keeping the PC Responsive

**Keep the PC responsive** (Preferences > Downloads, on by default): the download tools leave one processor thread free for Windows. Joining video and audio, converting, and writing details into a file copy the whole file at the drive's full speed, so only one download at a time does them; the others keep downloading and show **Waiting for another download to finish** until their turn. The command line does the same unless given `--full-speed`.

## Parts on the Graphics Card

Part of a video can be cut exactly with **Exact cut**, which converts it again. A video's part converts on the graphics card when the PC has one that can: NVIDIA (NVENC), AMD (AMF), or Intel (Quick Sync, which even an Intel HD Graphics 530 has), about five times faster than the processor and leaving the processor almost idle. The app finds the card with a test of under two seconds the first time, remembers it, and converts on the processor when there is none, or when a conversion on the card fails.

## Lyrics

Audio downloads save the song's lyrics as `<song>.lrc` beside the file, timed line by line, which the built-in music player and most music players show as the song plays. The site's own captions come first, in the song's language: they were timed against this very recording. When a song has none, the app asks [LRCLIB](https://lrclib.net), a free and open lyrics database, by artist, title, album, and length, and uses its timed lyrics only when the track length matches the file within two seconds, so the lines land where they are sung. Plain lyrics also go in the file's tags (MP3, M4A, and FLAC). Turn lyrics or the LRCLIB lookup off in Preferences > Audio; the lookup sends only the song's title, artist, album, and length.

## Spotify

Spotify's own audio can't be downloaded, so a Spotify playlist, album, or song link downloads each song from YouTube, as audio with your Audio defaults whatever Video or Audio says:

1. The app reads the link's songs from Spotify's public page in about a second. Download options list them with their lengths, to select the ones you want.
2. Each song is searched on YouTube by its artist and title, and the result that fits best is taken: the title's words, the artists, and the length must match (a result more than 15 seconds off is never taken), and remixes, live versions, covers, karaoke, and sped-up copies lose out unless Spotify's title names them. YouTube's own copy of the released recording is preferred.
3. The songs download into a folder named after the playlist or album, named "Artist - Title", and get Spotify's title, artists, album, track number (for an album), and cover, with lyrics as for any song.

A song with no good match is listed as skipped, by name. Spotify's page lists a playlist's first 100 songs; a longer playlist is read whole by **spotDL**, one of the download tools, which takes a few minutes, and without spotDL the first 100 songs download and the download says so. Artist and podcast links aren't supported, and no Spotify account is needed or used. `gfgmd` takes Spotify links too.

## Browser

The Browser page is Microsoft Edge WebView2, the Chromium engine Windows keeps up to date, with a profile of its own that shares nothing with Edge. Downloads use the sites you are signed in to there; the app compares a site's account cookies to know a new sign-in from one it has. Incognito's sign-ins stay in Incognito.

On Linux the page is Qt WebEngine, Chromium as a part of the app, and runs in the app's own process. Ads and trackers are blocked by Brave's adblock-rust with the lists of uBlock Origin and Ghostery: each request is asked about before it leaves, a blocked script is replaced with uBlock Origin's stand-in, and what is left of an ad is hidden. Incognito keeps everything in memory there. [Linux](linux.md) says which formats it plays.

**Finding a video.** The app notes which stream lists (HLS and DASH) and video files a page asks for, and asks the page's players what they are playing. Segments and lists that belong to another list are left out. The rest are ranked by how well their length matches the playing video, then by quality, so an advert's short clip doesn't win; what a page marks as an advert, or shows a skip button on, is left out while the video it covers is there. For a thumbnail on a page, the app opens the page it leads to in a view nobody sees, silent and in the same session, and reads that page's player. What a page says about itself is only a hint: every address is checked and read by the app before it is offered. Encrypted lists are named as copy-protected.

**Downloading it.** yt-dlp downloads the chosen stream as it does any other, so qualities, progress, retries, names, and the Library work the same. It gets the page's address, the browser's User-Agent, and the cookies for the stream's own servers through its input, never on the command line or in a file. A stream's address is often signed and expires, so it is never saved: a Normal download keeps its page's link and asks to open it again. Certificates are always checked, and an `http` stream is used only from an `http` page.

**Blocking ads.** uBlock Origin Lite blocks ads and trackers; Ghostery blocks trackers and answers cookie pop-ups, with its own ad blocking off, because two full ad blockers get in each other's way. Both come from their makers' finished releases on GitHub, checked against the checksum GitHub publishes, and the version before stays for the case that a new one doesn't start. Ghostery's reports are switched off, and the address it would send them to is blocked. The first page of a start waits a few seconds for the blockers at most, and up to a minute the very first time; a page that opened without them loads again once they work. Ghostery's own notices over pages are switched off.

**DNS.** With a DNS server chosen, a small relay inside the app, open only to this PC, looks names up over HTTPS and passes the connection on. The Browser and the download tools go through it. The app never falls back to the provider's DNS by itself. With a proxy set, the proxy looks names up, and the choice does nothing.

**Incognito** runs on a temporary profile, deleted once its browser has closed and, after a crash, at the next start. WebView2's InPrivate mode doesn't run extensions, so the app uses it only while blocking is off; while it is on, Incognito gets a copy of an empty profile that has the blockers in it, and what its pages store is on the disk until you leave it. Its downloads keep their title, page, and cookies in memory only; the library database holds "Private download", and logs leave out their titles and addresses. The lyrics lookup is off for them, since it would send the title.

## Subscriptions

A subscription shares its archive with downloads of the same channel, so nothing downloads twice. A channel is checked newest first and stops at the first upload you have; a playlist is read whole each time (up to 2,000 videos), since new videos are usually added at its end.

## Sign-ins

Sites such as YouTube replace a session's cookies as you browse. The app looks at the Browser's cookies every minute, and again when a download finds its sign-in refused, so downloads always have the current ones. If a video fails with the sign-in, it is tried once without it.

**Another browser's window** is that browser on a profile of its own. The app opens one by itself only when the PC has no WebView2, or when Google refuses the sign-in in the Browser. Because that profile isn't used for browsing, YouTube doesn't replace the session. For YouTube through the extension, use a private window that you close afterwards for the same reason.

Sign-ins are saved encrypted for your Windows account (DPAPI), so a copied file is useless on another account or PC. Each download receives only its own site's cookies, in a file deleted when the download ends. **Sign out** deletes the sign-in from this PC; signing out on the site itself also ends the session there.

## Where Files Go

Videos go to `Videos\gfgRoyal Media Downloader`, audio to `Music\gfgRoyal Media Downloader`, and pictures to `Pictures\gfgRoyal Media Downloader` (Preferences > Downloads), wherever Windows keeps those folders. The original script's `Videos\youtube-video-downloader` is used instead when it already holds downloads, so its archives keep working.

A single download goes straight into that folder; anything holding several videos gets a folder of its own. Subscriptions use the same folders as downloading the channel or playlist yourself.

| Download | Folder |
|---|---|
| A video, Short, Reel, TikTok, song, or live recording | The download folder itself |
| A post holding several videos (an X post, an Instagram carousel) | `<post title>\` (a post with one video stays in the download folder) |
| A playlist, including Watch later and Liked videos | `<playlist name>\` |
| A YouTube channel | `<channel>\Videos\`, `Shorts\`, `Live\` |
| A TikTok, Instagram, or X profile | `<account>\` |
| A video split by chapters | `<video title>\`, one numbered file per chapter |
| A post's pictures, or a picture site's post, album, or profile | The pictures folder; several pictures get `<site> <post>\` |
| A Spotify playlist or album | `<playlist or album name>\` in the audio folder (a single song goes straight in) |

Files are named after the title and the quality measured from the finished file, such as `Episode 001 (1080p).mp4`: a 1080p request that was only offered at 720p ends in `(720p)`, and videos that share a title get ` (2)`, ` (3)` instead of overwriting each other. Preferences offers other name styles (title only, date first, playlist number first). Unfinished files wait in the `.incomplete` folder, and per-playlist, per-format archives in `.archives` record what is done; both folders are hidden.

Moving files to the Recycle Bin, from the Library or with **Remove** in Downloads, takes their captions, lyrics, and covers with them, and a playlist's, channel's, or profile's folder goes too once nothing else is in it. The download folder itself always stays.

A video downloaded before isn't downloaded twice: its entry reads **Already downloaded**, and **Play** opens the file you have. When that file is gone (you deleted it), the video downloads again. A single link whose file is there asks first: **Open** plays it, and **Download again**, also in its menu and the Library, downloads it once more. A deleted file's entry, with its link and a small picture, stays in the Library's **Trash** until you remove it or download the file again.

## Privacy and Security

- **No accounts, no telemetry, no ads.** The app contacts the sites you download from, GitHub and Codeberg (for its own updates and the tools), LRCLIB for lyrics (title, artist, album, and length only), YouTube's search when you search, Spotify's public pages for Spotify links, the pages you open in Browser (and the search engine you chose there), the DNS server you choose, if any, and nothing else. The [privacy policy](../PRIVACY.md) lists each connection; the installers let you turn off the ones the app makes on its own, and Preferences turns them off at any time.
- **No configuration from elsewhere runs.** Every yt-dlp run ignores yt-dlp's own configuration files, plugins, and remote code, and links are always passed after `--`, so nothing can add options such as `--exec`.
- **Verified downloads.** Tools must match their published SHA-256 checksums and come only from GitHub or Codeberg over HTTPS; app updates must carry the release signature.
- **Sign-ins stay on your PC**, encrypted for your Windows account, and are never written to logs. A download that needs one gets a copy for that run only, removed when it ends (and at the next start after a crash). A browser window's sign-in is read over a private pipe, never a network port another program could reach.
- **Your proxy covers the app's own requests.** Lyrics, thumbnails, and tool downloads go through the HTTP proxy set in Preferences > Network, as downloads do (a SOCKS proxy applies to downloads only); app updates follow Windows' proxy settings.
- **Text from sites is only text.** Titles and names are shown as plain text, and nothing a site puts in a title can pose as the app's own progress lines or point it at a file outside the download folder.
- **The tools are never taken from the current folder**, so a program dropped where the command line runs can't stand in for yt-dlp or FFmpeg.
- **No administrator rights** are needed to run the app or to install it for your account.
- **Vault downloads leave no trace here.** Downloads for a gfgLock vault show as one card with the vault's name and their progress together; their titles, links, and thumbnails are listed only while the vault is unlocked here, and those thumbnails are kept in memory, never on the disk. Notifications say "Vault download", and logs name the vault, never the file. The app's own database holds its link and title only until it is sealed; then the download, any thumbnail of it, and its archive are deleted, and it never enters the Library. One that couldn't be sealed, or skipped a video, stays in the vault's card, which says how many need attention, until you remove it. Only gfgLock, with the vault's password, can list or open it.
- **gfgLock opens the vaults.** The Vaults tab runs its command line and never reads a vault's folder itself. Passwords and recovery keys go to it through its input, never on a command line, and nothing here keeps them. An unlocked vault that isn't a drive shows its files only to the programs given its password; this app is one while it runs, and the vault locks a few seconds after it ends, unless gfgLock's own window is open. Previews of a vault's files are made in memory only, and playing them leaves no position or name behind.
