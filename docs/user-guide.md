# User Guide

This page covers everyday use in full: the Downloads list, every format choice, the browser, extracting audio and removing downloads, parts and chapters, pictures, the players, the other ways to sign in, and every keyboard shortcut. The README has the short version of each.

[Back to the README](../README.md)

## Adding Links

The app starts reading a link as soon as it is pasted, so Download options are usually ready when they open; a YouTube link's title and thumbnail show within about a second. A link to one video watched inside a playlist (`watch?v=...&list=...`) asks whether to download that video or the whole playlist, and can remember the answer (Preferences > Downloads changes it).

## The Downloads List

**Downloads** lists what is downloading, waiting, paused, or failed, and what finished since you opened the app; the **Library** keeps every finished file. What is happening comes first: downloads in progress, then those that failed, try again soon, or need a sign-in, then those waiting their turn (paused ones too), then those that ended. Each group keeps the queue's order, so the waiting ones show the order they start in, and **Move up** and **Move down** move a download within its group. Rows glide to their new place as downloads start and end. Each row's own button fits what it is doing: **Pause** while it downloads or waits, **Resume** once paused, **Download first** while it waits (it starts next), and **Try again** once it failed. A finished one plays on a double-click or its thumbnail's Play.

A playlist, channel, or several new uploads from a subscription make one download that lists every video under it, numbered, as soon as the site names them: **Saved**, **Downloading** with its size, speed, and time left, **Waiting**, **Downloaded before**, **Skipped** with the reason, **Waiting for its server**, or **Paused**. Each video has its own button too, acting on it alone while the rest of the list goes on: **Pause** stops it (its partial file waits) and **Resume** lets it go on; **Download first** makes it the next one the list downloads (for a playlist or a subscription's uploads; a channel counts its tabs, not its videos); **Try again** gives a video that couldn't download, or was skipped, another chance. When the list has ended, Resume, Download first, and Try again queue it again for that video. The same order applies there: the videos downloading, then those that couldn't download, were skipped, or wait for their server, then those still to come, then those saved, each video keeping its number in the playlist; a video that finishes takes its place among the saved ones. Its button (**8 videos**, **8 songs**) shows or hides the list, and each song lands in the Library the moment it is saved. When a video's download stops moving for a minute and a half (its server stopped answering), it waits while the rest of the list downloads, then tries again with fresh links; the playlist's progress counts what is saved and never jumps back. **Clear finished** above the list tidies it at any time, and finished downloads leave it on their own when you quit the app (Preferences > Downloads can keep them). Failed and unfinished downloads stay, to be tried again or resumed.

## Browser

The **Browser** page opens web pages inside the app. Type an address, or words to search the web; pages you opened in Normal before are suggested as you type. Preferences > Network picks the search engine. Back, Forward, and Reload sit beside the address, and a video's own full-screen button fills the screen. The pane on the left folds to its icons here to leave the page more room; its top button unfolds it.

**Download** sits under the video that plays; where a page has no room there, the button is on the video, and for music without a picture it is in the page's lower right corner. While an advert plays before a video, Download means the video, not the advert. The page's other videos have a small button of their own, which reads the video's own page out of sight first, so the qualities are the ones its player has. Download options open with the qualities the video has, and **Other videos** there shows the rest of the page's. On a playlist, a channel, or a post, the arrow in the address bar downloads the whole of it.

**Tabs** sit in the title bar: **+** or Ctrl+T opens one, Ctrl+W closes it, Ctrl+Shift+T opens the last closed one again, and Ctrl+Tab goes to the next. Normal's tabs come back after a restart. A link that asks for a new window opens in a new tab. The eight tabs used last stay loaded; older ones load again when you open them, but a tab that plays is never put to sleep. A tab's menu puts it in a **group**, which has a name and a color; a click on the group's heading folds its tabs away.

**History** (Ctrl+H) lists the pages opened in Normal by day, with a search box. Ctrl+click, Shift+click, or Space selects several, to open them all, open them as a tab group, or remove them, and **Clear history** empties the list. Incognito's pages are never in it.

**The speed dial** is what a new tab shows. **Add site** or the heart in the address bar adds a tile; the heart is filled while the page is on the speed dial, and a second click takes it off. A tile's menu renames, moves, or removes it.

**Ads and trackers** are blocked on every page. The shield beside the address shows it and has **Allow ads on** the site you are on; Preferences > Network lists the allowed sites and turns blocking off altogether. The blockers download the first time you open the Browser. The first page waits for them, up to a minute, and **Open without them** skips the wait; it then loads again once they work. After that the app looks for new versions at every start and every three hours. Sites change often to get ads past blockers, so one can show until the next version.

**DNS** (Preferences > Network) looks up site names through Cloudflare, Google, Quad9, AdGuard, Mullvad, or a server of your own, encrypted, for the Browser and for downloads. It opens sites that your internet provider blocks by name only. When the server doesn't answer, the page says so and offers another.

**Open in Browser** opens a link's page there. Download options offer it when the link holds no video the app can use, or only a quality below your limit (below 720p with no limit) on a site the app doesn't know. A download whose address has expired offers it too; finding the video again continues the same download.

| | Normal | Incognito |
|---|---|---|
| History, cookies, and sign-ins | Kept for the Browser page until you clear them (Preferences > Network > **Browsing data**) | Deleted when you leave Incognito, or at the next start after a crash |
| In Downloads | The video's title and page | "Private download", with the video's title only until it ends |
| In the Library | Title, thumbnail, and page | The saved file by its name, without a link |
| After a restart | Continues, or asks to open the page again | Unfinished downloads are removed |

Leaving Incognito doesn't stop its downloads: each keeps what it needs in memory until it ends. Pop-ups that open by themselves are blocked, with **Open** to allow one. Pages can't use the camera, the microphone, your location, or notifications, or open other apps.

What it can't do: download copy-protected videos (Netflix and similar), or record live streams found only on a page. A few players build their video without a stream list or a file; those can be watched, not downloaded. You can't add bookmarks or other extensions. On Windows the page needs Microsoft Edge WebView2, which Windows 11 includes; without it, the page links to Microsoft's download. On Linux it comes with the app, without H.264, HEVC, and AAC ([Linux](linux.md)).

## The Trash

When a saved file is deleted, or moved to another folder, it leaves **Downloads** and the Library's other tabs and is listed under **Trash** in the Library, with its picture, type, quality, length, and size. Restore the file from the Recycle Bin, or put it back, and it is listed as before.

**Download again**, on each file in the Trash and in the menu of every download and Library file, opens Download options for its link, so it can come back in another quality or as audio. Select several to download them again together, or to take them out of the Trash; **Empty trash** clears the list. Neither touches the Recycle Bin. Files saved from Incognito have no link, so they don't go to the Trash.

## Files You Already Have

When a video or song is downloaded already with the choices picked in Download options, they say **Already downloaded** and offer **Open**, with **Download again** beside it. With other choices they say what you have, such as "Already downloaded in 720p MP4", and **Download** saves the new one too. A link that downloads without Download options asks the same way before it is added.

## The Library's Views

The switch at the right of the Library's search box shows files as a **list** or a **grid**, and the app remembers which. In both, a playlist, channel, or post is one item that opens into its files.

**Move to vault** in a file's menu, in Downloads and the Library, puts it in a vault that takes files while locked. The original is always deleted, but only once the vault has the whole file. Select several to move them together.

## Downloads for a Vault

Downloads on their way into a vault are one card in **Downloads**: the vault's name, how many are saved, and their percentage and speed together. A click, or **Enter**, asks for the vault's password and lists them under the card, with the same buttons and menus as other downloads. If the vault is unlocked here already, they are listed without asking. **Lock** on the card, or the vault locking by itself, hides them again.

With a vault chosen for new downloads, Download options has a **Save to vault** switch: turn it off to keep one download in your folders.

The card's **⋯** menu has **Pause all**, **Resume all**, **Try again**, and **Remove all**, which work while the vault is locked too. "1 needs attention" means a download failed or left something out: unlock the vault to see which. The card goes with its last download.

## A Vault's Files

A click on a vault in the **Vaults** tab shows its files, after its password when it is locked. A vault already open in gfgLock asks here too: only gfgLock and the apps given the password can see its files. **Vaults** beside the Library's tabs goes there as well.

- **All**, **Videos**, **Music**, and **Pictures** choose what shows; a kind, or words in **Search**, looks through every folder. Backspace goes up a folder.
- **Add files** and **Add folder** move files in: the originals go to the Recycle Bin once the vault has them. Turn off **Remove originals** in **Preferences > Downloads** to keep them.
- **Export** saves decrypted copies outside the vault. **Delete** can't be undone, as a vault has no Recycle Bin.
- **Open in another player** shows that one file to other programs until the vault locks.

## Selecting Several

Songs, and playlists or albums of songs, show a square card, their cover, and videos a wide one; the square sits in the middle of a video card's room, so titles line up in a list of both. Each has a badge naming the type (**♪ MP3**, **▶ MP4**). To act on several at once, select them with the round box on their thumbnails (it appears on hover or on the row the keyboard is on), or Ctrl+click and Shift+click them; a bar above the list then offers Pause, Resume, Try again, and Remove in Downloads, and Play, Extract audio, Move to vault, Remove, and Recycle Bin in the Library. A right-click on one of them offers the same. **Select all** there takes every file the Library's search and filters show.

## Video and Audio Formats

Preferences > Video and Audio hold the defaults: Smart Mode downloads with them, and Download options start from them. Download options show the everyday choices first (quality and file type, or the audio format and quality; subtitles; dubbed tracks; lyrics) and fold the rest under **Advanced**: compatibility, where subtitles go and their file type, what goes inside the file, the cover's shape, and SponsorBlock. For one video, **Subtitles** lists the subtitles it has: the creator's own, the captions the site made from its speech, and the site's machine translations, folded under a search box. Several links pasted at once share one set of choices.

| Video | Choices |
|---|---|
| Quality | Best available, 2160p, 1440p, 1080p, 720p, 480p, 360p (measured on the shorter side, so portrait Shorts fit too) |
| File type | MP4 (plays everywhere; a video MP4 can't hold is saved as MKV), MKV (keeps everything), WebM (for web browsers) |
| Compatibility | Balanced (highest resolution first, the default), Plays everywhere (older devices too), Best quality (not for older devices) |
| Audio tracks | The original language only, or dubbed languages too as extra tracks in one MP4 or MKV file; the download options list the languages a video has |
| Subtitles | Pick from the languages a video has (or common languages for a playlist); inside the video, as separate SRT or WebVTT files, or both; optionally the site's automatic captions |

| Audio | Choices |
|---|---|
| Format | MP3 (default), M4A (Apple devices), Opus, OGG, FLAC and WAV (full quality, larger files), or Original (the site's own sound, as it sends it) |
| Quality | 320 kbps (default), 256, 192, 160, 128, 96, or 64 kbps; FLAC, WAV, and Original have none. Higher numbers sound better and make bigger files; above 256 the sound can't get better than the site's. M4A and Opus keep the site's sound as it is when they can |
| Cover | The video's thumbnail, cropped square like an album cover or kept in its shape; WAV gets it as a `.jpg` beside the file |
| Lyrics | A timed `.lrc` file and plain lyrics in the tags (see [Lyrics](../README.md#lyrics)) |

## Extract Audio and Remove

**Extract audio** in a finished download's menu (or a library video's) turns a video you already downloaded into a song, without downloading it again. It offers the audio download's choices, starting from Preferences: format and bitrate, the cover and its shape, the tags and chapters, and lyrics. The cover is the thumbnail the video holds, the artist and title are cleaned up as in audio downloads, and the lyrics come from the video's caption files, then LRCLIB. The extraction runs in the download list with its progress, and the song takes the video's place in the audio folder: a single video's song goes straight into it, and a playlist video's into a folder of the playlist's name.

**Cancel and delete unfinished files** in the same menu stops a download, deletes its unfinished parts, and takes it off the list at once; the files it saved stay in the Library. **Remove** takes a download off the list and always deletes its unfinished parts too. A cancelled or failed download that saved nothing goes at once; an unfinished one asks first; one that saved files asks too, and **Also move the saved files to the Recycle Bin** sends them there with their captions and lyrics (left unticked, they stay in the folder and the Library).

## Part of a Video and Chapters

For one video that isn't live, **Advanced** in Download options offers **Part**: type where it starts and ends (`1:30`, `1:02:30`, or seconds; leave the end empty to run to the end), or pick one of the video's chapters to fill both. The file name carries the times, such as `Talk (1m30s-4m05s).mp4`, so several parts of one video sit side by side, and a part never counts as the whole video being downloaded. Parts start at the nearest keyframe, up to a few seconds early; **Exact cut** (under Advanced, with a default in Preferences > Downloads) converts the part again to start and end on the times you typed, which takes longer. A video's part converts on the graphics card when the PC has one that can ([how](how-it-works.md#parts-on-the-graphics-card)). SponsorBlock only marks the sponsor parts of a part.

**Chapters** (a switch for a video with chapters, or for a playlist, where each video splits by its own) saves one file per chapter instead of the whole video, in a folder named after the video: `01 Intro.mp3`, `02 First Song.mp3`, and so on. Each file is tagged with its chapter's title and its place (track 2 of 13), with the video's title as the album, and songs keep the cover and get their own lyrics. A part and chapters don't combine. Preferences > Video and Audio each hold a default for it, off to start with; `gfgmd` takes `--section START-END`, `--exact-cut`, and `--split-chapters`.

## Pictures

Pictures download with **gallery-dl**, one of the download tools.

- **Posts.** A video download of an Instagram, X, Reddit, Pinterest, TikTok, Facebook, Tumblr, or Bluesky post saves its videos, then its pictures, so a carousel of both keeps both. A post with pictures only saves them. **Save the pictures in posts** in Preferences > Downloads (on by default), and the **Pictures** switch in Download options for a post, turn this off; audio downloads never save pictures.
- **Picture sites.** A link to pixiv, DeviantArt, Imgur, ArtStation, or Flickr (a post, an album, or a profile) saves its pictures whatever Video or Audio says, and so does a direct link to a picture file, which keeps its own name. Download options show the link's first pictures before you download.
- **Where they go.** `Pictures\gfgRoyal Media Downloader` (Preferences > Downloads changes it). A post with one picture puts it straight in; several get a folder named after the site and the post, such as `Instagram DLtSAJ3t3Ia`. Pictures saved before are skipped.
- **In the Library.** Pictures show themselves as thumbnails, the **Pictures** tab lists them alone, and a post's pictures group in one row. **View** opens the photo viewer (see [Built-in Players](#built-in-players)).
- Instagram and X usually need a sign-in to the site for their pictures, as for their videos. A post whose pictures couldn't be saved keeps its saved videos and says why.

## Built-in Players

A double-click, Enter, or the Play on a thumbnail, in the Library or on a finished download, opens videos in the player window and songs in the music bar at the bottom of the app (a playlist's thumbnail, or Enter on it, plays it all); **Play all** plays the list as filtered. Both continue where a file last stopped, and **Open in another player** uses the program Windows chooses.

- **Video player**: its own window, so downloads stay in view. Subtitles (embedded, or files saved beside the video), audio tracks, speed from 0.25× to 2×, loop, keep on top, and fullscreen. Portrait videos open in a portrait window.
- **Music player**: cover art, previous and next, shuffle, repeat the list or one song, speed, and volume. **Lyrics and up next** opens the Now playing view: a large cover, lyrics that light up and scroll with the song (click a line to jump to it), and the play order.
- **Photo viewer**: its own window, opened by **View** on a picture. The picture fits the window (never past its own size); the wheel zooms where the pointer is, dragging moves a zoomed picture, and a filmstrip shows the post's or list's other pictures. A slideshow, turning the view, fullscreen, **Open in another app**, **Show in folder**, and **Move to the Recycle Bin** are on its bar; GIFs and animated WebP pictures play.

The music bar takes the keyboard when you click anywhere on it or reach it with Tab (it shows a focus ring), and then the same keys work on the song; in the Library, Space plays and pauses the song too.

Media keys play, pause, and skip songs while the app is in front, and the tray menu plays or pauses the music.

## Other Ways to Sign In

On the **Sign-ins** page, click **Sign in** next to the site. It opens in a tab of the Browser, which closes once you are signed in, and downloads use that sign-in. A site you sign in to while browsing in Normal is used too, without asking. For a site whose cookies don't tell the app that you are signed in, click **Done** above the page.

If Google refuses the sign-in in the Browser, or the PC has no WebView2, the page opens in Google Chrome instead, or without Chrome in your default browser, in a window with its own profile, so your everyday browsing isn't touched. Sign in there, then click **Done** in the app.

A YouTube sign-in is checked by opening Watch later, and the site's card offers **Watch later**, **Liked videos**, and **Your playlists** to download from.

**Other ways to sign in** (in the site's ⋯ menu) offers:

| Method | How it works |
|---|---|
| **In another browser's window** | In a window of an installed browser, with **Done** in the app when you are signed in. **Refresh from the browser** in the ⋯ menu renews a browser-window sign-in later without a window, and the app does it by itself once when a download finds the sign-in expired. |
| **Companion extension** | Open the site signed in, click the extension, and choose **Sign this site in to the app**. Works with the browser you use every day; **Install extension** there [adds it](../README.md#companion-browser-extension). |
| **Firefox** | Downloads read your everyday Firefox's sign-in each time. |
| **Cookies file** | Import a `cookies.txt` exported from a browser; the app offers to move the original to the Recycle Bin. |

**Sign out** deletes the sign-in from this PC; signing out on the site itself also ends the session there. [How sign-ins are kept](how-it-works.md#sign-ins).

## Keyboard Shortcuts

### The App

| Shortcut | Action |
|---|---|
| Ctrl+V | Put the copied link in the search box |
| Enter | Download (at once with Smart on, or through Download options) |
| Ctrl+Shift+O | Open Download options for the link |
| Esc / Ctrl+Enter | In Download options: close them / download |
| Ctrl+K or Ctrl+L | Go to the search box; Ctrl+L goes to the address bar in Browser |
| Space | Pause or resume the selected download |
| Delete | Remove the selected download from the list (asks first when it is unfinished or has saved files) |
| Ctrl+click, Shift+click | Select several downloads or library files, or a range of them |
| Ctrl+A / Ctrl+Space / Esc | Select every row / select the current row / clear the selection |
| Menu key or Shift+F10 | Open the current row's menu (Downloads, Library, Subscriptions) |
| Enter | Play the current file or group (Library); check now (Subscriptions); sign in (Sign-ins) |
| Right / Left | Show or hide a playlist's videos (Downloads) or a group's files (Library's list) |
| + / - | Show or hide a group's files (Library, list and grid) |
| Backspace / F2 / Delete | Up one folder / rename / delete (an open vault's files) |
| Ctrl+Shift+P | Pause or resume every download |
| Ctrl+T, Ctrl+W, Ctrl+Shift+T | New tab, close the tab, open the last closed one again (Browser) |
| Ctrl+Tab, Ctrl+Shift+Tab | The next or the previous tab (Browser) |
| Alt+Left, Alt+Right, Alt+Home, F5 | Back, Forward, Home, Reload (Browser) |
| Ctrl+H | History (Browser) |
| Ctrl+1 to Ctrl+6 | Downloads, Browser, Library, Subscriptions, Sign-ins, Vaults |
| Ctrl+, | Preferences |
| F5 | Check subscriptions now (on Subscriptions) |
| F1 | About |
| Ctrl+Q | Quit (closing the window keeps the app in the tray; asks first while downloading) |

### Video Player and Music Bar

| Key (video player, and the music bar while it has the keyboard) | Action |
|---|---|
| Space or K | Play or pause |
| J / L | Back or ahead 10 seconds |
| Left / Right | Back or ahead 5 seconds |
| Up / Down | Volume |
| M | Mute |
| [ / ] | Slower or faster |
| P / N | Previous or next video or song |
| Home / End | The start or the end |
| F (Esc leaves) | Fullscreen (video player) |
| C | Next subtitle choice (video player) |
| S / R | Shuffle, and repeat the list, one song, or none (music bar) |

### Photo Viewer

| Key (photo viewer) | Action |
|---|---|
| Left / Right, Page Up / Page Down | Previous or next picture |
| Home / End | First or last picture |
| + / - / 0 | Zoom in, zoom out, fit to the window |
| R / Shift+R | Turn the view right or left |
| Space | Start or stop the slideshow |
| F (Esc leaves) | Fullscreen |
| Delete | Move the picture to the Recycle Bin (asks first) |
