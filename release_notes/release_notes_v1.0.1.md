# gfgRoyal Media Downloader v1.0.1 - Release Notes

**Released:** December 2026 · **Status:** Stable · **Platform:** Windows 10 (1809 or later) / 11, and Linux with glibc 2.35 or later (64-bit)

---

v1.0.1 adds a Windows 11 look, a built-in browser, search, parts of videos and one file per chapter, pictures from posts and picture sites with a built-in photo viewer, and Spotify playlists, albums, and songs. The in-app updater offers it to v1.0.0; your library, settings, and sign-ins stay.

---

## New

- **A Windows 11 look.** The pages move to a navigation pane on the left that folds to its icons in a narrow window, with **Smart Mode** and **Preferences** at its foot. On Windows 11 the window shows Mica, and has Windows' own shadow, rounded corners, snapping, and Snap Layouts on its Maximize button. Controls, corners, and text follow Windows 11's sizes.
- **Paste link and a search box.** **Paste link** downloads the link you copied; the round search box beside it searches YouTube (**Ctrl+K**), and still takes a typed or dropped link.
- **Save as: Auto, Video, Audio, or Pictures.** **Auto**, the new default, picks from each link: video sites give video, YouTube Music and Spotify give audio, and picture sites and posts give pictures. The other choices apply to every link.
- **Vaults.** A new tab makes, opens, and manages gfgLock vaults, encrypted spaces with their own passwords, inside this app; gfgLock works in the background, without its window. Without gfgLock, **Download** gets the one matching this copy of the app (installer for your account, installer for every account, or portable), checks its signature, and installs it; one Windows prompt appears only for an all-users install. **Create vault** asks for a name and a password and shows the recovery key once, to save, copy, or print. A click on a vault, or **Unlock**, opens its files after its password (and its drive in File Explorer, when it shows as one): a list or a grid with search, sorting, and previews, to play, view, add, export, rename, or delete. A video shows its own cover, or else a clear frame from inside it, past opening logos and black screens. Its **⋯** menu changes the password, recovers access, extends the time before it locks, and holds its settings.
- **Downloads into a vault.** With **Save new downloads here** on, each finished download (with its subtitles and lyrics) is sealed into that vault, even while it is locked, and kept out of the Library. Downloads shows them as one card with the vault's name, how many are saved, and their percentage and speed; the vault's password lists them with their titles and pictures, until the vault locks. Notifications say only "Vault download", and a download leaves the list once it is in the vault. Until sealed, vault downloads stay in a private folder of this app, never in your Videos or Music folders. Vaults made here always accept files while locked; one sealed in gfgLock takes nothing without its password.

- **Search.** Type words in the search box and **Search** finds them on YouTube, or YouTube Music's songs with Audio chosen. Results show with their thumbnails, channels, lengths, and views; download one, or tick several and **Download selected**. `gfgmd search WORDS` lists them with their links (`--music`, `--limit`, `--json`).
- **Browser.** A new page opens web pages inside the app: watch a video, then click **Download** to pick from the qualities its own player uses, several videos on a page included. **Open in Browser** appears when a link holds no usable video, only a low quality, or an address that has expired. **Incognito** uses a separate session that is deleted when you leave it; its downloads finish, and only the saved files stay. It needs Microsoft Edge WebView2, which Windows 11 includes.
- **Tabs and a speed dial.** The Browser has tabs with the usual shortcuts (Ctrl+T, Ctrl+W, Ctrl+Tab, Ctrl+Shift+T), which come back after a restart. A new tab shows your favorite sites as tiles to add, rename, move, and remove.
- **Ads and trackers blocked.** uBlock Origin Lite and Ghostery run in the Browser, in Normal and Incognito. The shield beside the address allows ads on the site you are on, and Preferences > Network turns blocking off. They download the first time you open the Browser and are kept up to date every few hours. YouTube can hold a video back for a few seconds when its ads are blocked; one steady loading ring shows until it plays.
- **Search engine and DNS.** Preferences > Network picks the Browser's search engine and an encrypted DNS server (Cloudflare, Google, Quad9, AdGuard, Mullvad, or your own), which downloads use too. A page that doesn't open because the DNS server is silent offers another.
- **The companion extension, from the app.** Preferences > Network > Browser extension has **Install**: the app carries the extension, connects the browser you pick, opens its extensions page, and shows the three steps left. It works in the portable versions too, and app updates bring the extension up to date.
- **One sign-in.** **Sign in** on the Sign-ins page opens the site in the Browser, and a site you signed in to while browsing can be used for downloads. YouTube, which ends a sign-in used in two places, keeps its own Chrome window.
- **Buttons on the page.** Videos in a page carry a small download button of their own. Pages follow the app's light or dark theme.
- **Part of a video.** **Advanced** in Download options for one video offers **Part**: From and To times, or one of the video's chapters. The file name carries the times, so several parts sit side by side. **Exact cut** converts the part to the exact times (slower); Preferences > Downloads holds its default. A video's part converts on the graphics card when the PC has one that can (NVIDIA NVENC, AMD AMF, or Intel Quick Sync, down to an Intel HD Graphics 530), about five times faster with the processor almost idle; the app tests for it once, and uses the processor otherwise. `gfgmd` takes `--section START-END` and `--exact-cut`.
- **One file per chapter.** **Chapters** saves a chaptered video as one numbered file per chapter in a folder named after it, tagged with each chapter's title, its place, and the video's title as the album. An album video becomes its songs, each with its cover and lyrics. Preferences > Video and Audio hold its defaults; `gfgmd` takes `--split-chapters`.
- **Pictures.** A video download of an Instagram, X, Reddit, Pinterest, TikTok, Facebook, Tumblr, or Bluesky post saves its pictures too, and a post with pictures only saves them instead of failing. Links to pixiv, DeviantArt, Imgur, ArtStation, and Flickr, and direct links to pictures, save their pictures. They go to `Pictures\gfgRoyal Media Downloader`: one picture straight in, several in a folder named after the post. Download options preview a link's pictures, and **Save the pictures in posts** (Preferences > Downloads) or `gfgmd --no-photos` turns the pictures off for posts.
- **Photo viewer.** **View** on a picture opens it in its own window: fit, zoom with the wheel or + and -, drag to move, turn the view, slideshow, filmstrip, fullscreen, and Recycle Bin. GIFs and animated WebP pictures play.
- **Trash in the Library.** Deleted and moved files leave Downloads and the Library's other tabs and are listed under **Trash**, with their picture, type, length, and size. Download them again, in another quality or as audio too, or remove them, one or several at once. A file you restore from the Recycle Bin returns to its place.
- **Files you already have.** Download options say **Already downloaded** and offer to open the file when you have it with the same choices, and which one you have when the choices differ. A link that downloads without Download options asks first.
- **Pictures in the Library.** Pictures show themselves as thumbnails, the **Pictures** tab lists them alone, and a post's pictures group in one row.
- **Spotify.** A Spotify playlist, album, or song link downloads each song from YouTube as audio with your Audio defaults. Songs are matched on their title, artists, and length (never more than 15 seconds off, and remixes, live versions, and covers lose out unless Spotify names them), saved as "Artist - Title" in a folder named after the list, and tagged with Spotify's title, artists, album, track number, and cover. Download options list the songs to pick from. A song with no good match is listed as skipped, by name.
- **Videos at once.** A playlist or channel can download up to four of its videos side by side. Choose it in Download options when you add the list, or later in the list's ⋯ menu in Downloads, where it takes effect at once. It belongs to that download alone, and **Downloads at once** in Preferences still counts the list as one download. `gfgmd` takes `--videos-at-once N`.
- **Titles for lists named by link only.** Some sites list a playlist's videos by link alone (Dailymotion, for one). Each video's title, length, and thumbnail are now read in the background, a few at a time, in Download options and in Downloads, and the list shows its first video's picture and its uploader.
- **Two more download tools.** gallery-dl (from Codeberg) saves pictures, and spotDL reads Spotify playlists past the 100 songs Spotify's page lists. Both install with the other tools and are checked against their published checksums. The app works without them. When either is missing (after updating from v1.0.0, for example), Downloads offers it with **Download tools**, the same card and button the first start uses, and Preferences > Tools says what each is for.
- **The command line gets its own tools.** `gfgmd tools install` downloads yt-dlp, FFmpeg, and the others without opening the app, and `gfgmd tools update` gets newer versions.
- **Keep the PC responsive** (Preferences > Downloads, on by default). The download tools leave one processor thread free for Windows. Joining video and audio, converting, and writing details into a file copy the whole file at the drive's full speed, and a few at once could leave the PC waiting on the drive; now one download at a time does them while the others keep downloading, showing **Waiting for another download to finish**. `gfgmd` does the same unless given `--full-speed`.

## New: gfgRoyal Media Downloader for Linux

- **Two packages:** an AppImage that runs on distributions from 2022 or later and updates itself, and a `.deb` for Ubuntu, Debian, and Linux Mint, with a menu entry and the `gfgmd` command.
- **The whole app:** the Browser with ads and trackers blocked and Incognito, the download tools fetched by themselves, the players, the Library, subscriptions, gfgLock vaults, and the companion extension.
- **In the Browser there, H.264, HEVC, and AAC don't play inside pages**, as its engine comes without them. VP9, AV1, and Opus do, and a video that doesn't play in a page can still be downloaded. On Ubuntu 23.10 and later the Browser needs the `.deb`.
- **It feels at home:** notifications and file dialogs are your desktop's own, on KDE Plasma, GNOME, and others.
- [gfgRoyal Media Downloader on Linux](https://github.com/ShahFaisalGfG/gfgRoyal-Media-Downloader/blob/main/docs/linux.md) covers installing, updating, and where things are.

## A polished look

- **Motion.** Buttons and their icons answer the pointer: a download arrow dips, a refresh icon turns, a chevron slides, and a press sinks the button in. The page tabs' and Video | Audio's highlight slides to the new choice, menus and dialogs fade in, rows fade their hover, and Advanced folds open and shut smoothly. Everything stays still while Windows' Animation effects is off.
- **Icons.** A chosen page tab, Preferences section, option, or toggle (Shuffle, Repeat, Loop) shows its icon filled, and outlined otherwise, with a small spring as it fills; these icons come from Microsoft's Fluent System Icons. Preferences' section icons take their title's color and answer the pointer, as does Smart Mode's bulb, which warms to gold under the pointer while Smart Mode is off.
- **Scroll bars** are slim and rounded in the app's own colors. They widen under the pointer, fade out a moment after scrolling, and sit in a lane beside lists and pages, so they never cover a download's buttons or a Preferences card. A long list's handle stays long enough to grab.
- **Rows.** Thumbnails are larger, with rounded corners and the video's length in a corner. Songs, and playlists or albums of songs, show a square card, their cover, in Downloads, the Library, and search results, lined up with the videos' titles. A saved file's row shows its type and quality, length, size, CC when it has subtitles, and Lyrics for a song, each with its icon, in Downloads and in the Library. A playlist's, channel's, or post's card looks like a stack with its count. Play shows on a thumbnail under the pointer, and titles take two lines.
- **The music bar answers the keyboard.** A click anywhere on it, or Tab, gives it the keyboard, with a focus ring, and the video player's keys work on the song: Space or K to play and pause, J and L or Left and Right to go back or ahead, Up and Down for the volume, M to mute, [ and ] for the speed, P and N for the previous and next song, Home and End, and S and R for shuffle and repeat. In the Library, Space plays and pauses the song too. The Library's rows play on a double-click, Enter, or their thumbnail's Play, so they no longer carry a Play button, and a playlist's thumbnail plays it all. A playlist's, channel's, or post's group has an Open folder button beside its count, as a file has Show in folder.
- **One button for updates.** Preferences > Tools has one button that takes the next step: **Download tools** while a tool is missing, **Check for updates**, then **Update tools** when newer versions are found, which installs just those (it used to install every tool again). Preferences > Updates and logs does the same for the app: **Check for updates**, **Update to** the new version, **Cancel download**, and **Restart to install**.
- **A button for what each row is doing.** In Downloads, a row's button is **Pause** while it downloads or waits, **Resume** once paused, **Download first** while it waits, and **Try again** once it failed, in place of a Play button; a finished one plays on a double-click or its thumbnail's Play. A playlist's videos get them one by one: pause a video while the rest goes on, make one the next to download, or try one again. When the list has ended, Resume, Download first, and Try again queue it again for that video.
- **What is happening comes first.** Downloads lists downloads in progress at the top, then those that failed, try again soon, or need a sign-in, then those waiting their turn, then those that ended. A playlist's videos follow suit: the ones downloading, then the ones that couldn't download or were skipped, then the ones still to come, then the saved ones, each keeping its number. Each group keeps its own order, so a finished video returns to its place among the saved ones and the waiting downloads show the order they start in. **Move up** and **Move down** act within a download's group, and rows glide to their new place instead of the list redrawing.
- **Library tabs.** The Library opens on **All**, with **Videos**, **Audio**, and **Pictures** beside it, each with how many files it holds.
- **The audio bar** no longer crowds its top edge: the play controls sit in its middle with a round Play button, and its sliders are slimmer.
- **Type.** Captions and chips use Windows 11's Segoe UI Variable Small and titles its Display cut, as Windows draws its own text.
- **Faster Download options.** A YouTube video's qualities show in a second or two, each with its size, and Download works at once; subtitles, dubbed tracks, and chapters follow. A YouTube playlist lists all its videos in a second or two. When YouTube asks to confirm you're not a bot, the link is read the usual, slower way. Only the qualities the video has are listed.
- **Mixes end.** A YouTube mix, which YouTube goes on making without end, is read and downloaded up to its first 50 videos.
- **Preferences** gets a **Speed** page, shorter words, and a line that says when a change is saved, and Esc closes it. **About** lists every shortcut and links to the privacy policy, the licences, and reporting a problem.
- **The version** is in **About** only, no longer in the window's title or the tray.
- **Less on screen.** Pages no longer repeat their name as a title, each download has one progress bar, and the bottom bar shows **Pause all**, **When done**, and **Clear finished** only when they apply.
- **Part** moved under **Advanced** in Download options; folded, Advanced still names the part chosen.

## Fixed

- A full drive or a damaged library kept the app from starting, or lost a finished download's entry. The library is now repaired as the app starts, keeping every entry that can be read, and a download that ends on a full drive reaches the Library once there is room. Your files are never touched.
- A download the site always answered with the same error tried forever. It now ends after ten in a row; a lost connection still keeps trying.
- A video of a kind MP4 can't hold (VP8, on some older sites) failed at the end. It is now saved as MKV after two tries.
- Songs of a Spotify list were skipped as having no match when the search for them broke off. The search is now tried once more.
- An unexpected error while gfgLock was downloading or working on a vault left it busy until the app closed.
- A vault recovery key stayed on the clipboard. It now stays out of the clipboard history and leaves the clipboard after 2 minutes.
- The only video of an ordinary web page was saved with "(1)" after its name.
- Some videos played their sound over a black window: AV1, which YouTube uses for many videos, on PCs whose graphics card can't decode it. They now play, up to 1080p.
- A copy of the app installed with pip couldn't load its window style.
- On PCs with many folders in PATH, the window stopped responding for a few seconds each time a link was read, while the app looked for its tools.
- A link or file sent to the open window, from the browser extension or by opening the app again, was now and then lost on a busy PC.
- The main window's short messages, such as "Already in the list", didn't show.
- After the tools updated, Preferences > Tools showed their old versions for several seconds while it started each tool again; it now shows the new versions at once.
- On some PCs a sign-in made in Microsoft Edge wasn't found after **Done**. **Sign in** now opens Google Chrome whenever it is installed, ahead of your default browser; Edge and the others stay under **Other ways**, and a failed sign-in's message points to Chrome.
- Videos from some sites, PeerTube's among them, showed a standard list of qualities instead of their own, with no sizes.
- On some PCs spotDL "couldn't be installed" until tried a few times: the check that it runs gave its first start 30 seconds, while Windows Security scans a new program and spotDL unpacks itself on every start. The first start now gets up to two minutes and three tries, and the log says why a tool didn't run.
- A link sent to the app on its first start failed because the download tools were still on their way. It now waits for them.
- A podcast's episodes, and other lists that name no IDs, didn't show in Download options, so they couldn't be picked.
- A download whose title never arrived kept saying "Reading the link" after it had failed. It is now called by its link.
- A connection cut off while a link was read was reported as a change of the site, with the advice to update the download tools.
- Uninstalling a copy that had been updated left an empty folder behind.
- Long lists barely moved when the mouse wheel was turned fast.
- Windows for choosing files and folders opened in the app's own program folder. They now open in Documents, and for a download folder at the one in use.
- Typing in a list of choices finds the entry that begins with the letters typed together, where each letter searched on its own before.

## Install

- `gfgRoyal-Media-Downloader_1.0.1_user_installer.exe`: for your account, no administrator rights
- `gfgRoyal-Media-Downloader_1.0.1_system_installer.exe`: for every account on the PC
- `gfgRoyal-Media-Downloader_1.0.1_portable.exe`: one file, keeps its data beside itself
- `gfgRoyal-Media-Downloader_1.0.1_portable.7z`: the same, unpacked, with `gfgmd.exe`
- `gfgmd_1.0.1_amd64.deb`: Ubuntu, Debian, and Linux Mint
- `gfgRoyal-Media-Downloader_1.0.1_x86_64.AppImage`: other Linux distributions
- `gfgRoyal-Media-Downloader-Companion_1.0.1_chrome.zip`: the companion extension as a zip; the app carries the same one

## Known limitations

- A profile on a post site (an Instagram or X account) saves its videos, not its pictures; picture sites' profiles save their pictures.
- The Browser page can't download copy-protected videos or record live streams, and has no bookmarks. YouTube changes often to get its ads past blockers, so they can show until the blockers' next version. Google refuses sign-ins there; use the Sign-ins page for YouTube.
- Spotify artist and podcast links aren't supported. A playlist past 100 songs needs spotDL, which takes a few minutes to read it.
- The companion extension isn't in the Chrome Web Store yet, so the browser needs Developer mode for it.
- Subscriptions are checked only while the app runs (in the tray, or after Start with Windows).
