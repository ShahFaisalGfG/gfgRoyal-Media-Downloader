# gfgRoyal Media Downloader for Android

The phone version of gfgRoyal Media Downloader: save videos and music from YouTube and the other sites
yt-dlp supports, straight into your phone's Download folder.

- **Share to download.** In YouTube or any other app, tap Share and pick **Download**, then choose
  video or audio and the quality. The notification shows how it is going, with Pause and Cancel. Apps
  that let you set an external downloader, such as ReVanced and Morphe, work the same way: give them
  the package name `com.gfgroyal.mediadownloader`.
- **Paste.** Copy a link, open the app, and tap **Paste** to see what it holds: the title,
  every quality with its file size, and a playlist's or channel's videos to pick from. A YouTube mix
  goes on without end, so it shows 50 videos, and **Load 50 more** adds the next ones. A Reddit post's
  pictures are saved too, a gallery in a folder of its own.
- **Save as Auto, Video, or Audio.** Auto saves music sites' links (YouTube Music, SoundCloud,
  Bandcamp) as audio and everything else as video.
- **Search.** Type in the search box to find videos on YouTube, or with Save as Audio, songs on
  YouTube Music. Tap a result's download button.
- **Browser.** Open a page inside the app, watch its video, and tap **Download** to pick from the
  qualities the page's own player uses; several videos on a page show a list. A round download button also
  sits under the video that plays, and a small one on a page's other videos, which reads that video's own page
  first; while an advert plays, both mean the video after it. **Open in Browser** appears
  when a link holds no video the app can use, or only a low quality. **Incognito**, in the tabs view, keeps a separate
  session: closing it clears its history, cookies, and sign-ins, its downloads finish, and only the saved
  files stay. An unfinished one's details stay on the phone, encrypted, so it goes on even after the app was
  closed, and are deleted when it ends or is removed. Incognito needs a current Android System WebView.
- **Tabs and speed dial.** Tabs come back after a restart. In the tabs view, slide a tab away to close it,
  hold it and drag it onto another to make a group, or hold it and let go to select several. A closed
  group stays in the groups view until you delete it. A new tab shows your favorite sites as tiles.
  **History** in the menu searches the pages opened before, opens several at once or as a group, and clears them.
- **Ads and trackers blocked**, with uBlock Origin's and Ghostery's lists. The shield beside the address
  allows a site's ads; **Settings > Browser** turns blocking off and removes the lists.
- **Your search engine, DNS, and lock.** **Settings > Browser** picks the search engine and an encrypted DNS
  server, which downloads use too. **Lock Incognito** asks for your fingerprint, face, or screen lock when you
  come back to open Incognito tabs. **Force zoom** lets you pinch any page, also one that forbids it. The same
  place clears Normal's data.
- **Where files go.** Into `Download/gfgRoyal`: songs in `Audio`, videos in `Video`, pictures in
  `Image`, and a playlist in a folder named after it, where your gallery, music player, and Files app
  find them. **Settings > Downloads > Save to** picks another folder. Files saved before stay where
  they are. Android 8 and 9 ask for storage access at the first download.
- **Your downloads at a glance.** A finished download opens with a tap; songs show their cover on a
  record. The three-dot menu (or a long press) has Open with, Share, Details, Remove from list, and
  Delete file, which asks first. Hold one to select several. The Library shows everything as a list or a grid you can narrow to videos,
  music, or pictures, sort, and search. To open a file another app put back, the app asks for access to
  your media.
- **A Trash for deleted files.** The bin beside the Library's search lists files that were deleted or moved,
  with their picture, type, length, and size. **Download again** gets one again, in another quality or as audio
  too; hold one to pick several, to download again or remove. A moved file that comes back returns to its place.
- **No second copy by accident.** A video or song you already have says **Already downloaded** and offers
  **Open**; with other choices picked, it says which one you have.
- **Built-in players.** Songs play in the app and on in the background, with the media notification,
  lock-screen and Bluetooth controls, a queue, shuffle, repeat, speed, and synced lyrics (also full
  screen). Videos play at the top of the screen with the Library's other videos listed under them, and the
  next one starts when one ends. The full-screen button, or turning the phone, fills the screen, where
  swipes set brightness and volume and a pinch fills it. Double-tap skips 10 seconds, and there are
  picture-in-picture, speed, and subtitle, audio, and video track choices; each video resumes where you
  left off. **Settings > Video player** sets whether subtitles show, which subtitle and audio language to
  prefer, and whether the next video plays. Pictures open in a
  viewer with zoom and swipe. **Open with** sends a file to another app, and gfgLock's file browser
  opens its pictures, videos, and songs here.
- **Music with lyrics.** Songs get their cover, artist, title, and timed lyrics, from the video's
  captions or from LRCLIB (switch the online lookup off in Settings). The `.lrc` lyrics file sits
  beside the song, where music players find it, as subtitles sit beside their video. In the Library,
  **Save the audio** turns a saved video into a song.
- **Sign-ins.** Public posts need no account. For videos that do, the app offers **Sign in** when it
  can't read the link, and reads it again once you have. You can also sign in to the site in Settings.
  It opens in the Browser, and a site you sign in to there while browsing is used for downloads by itself.
  Sign-ins are encrypted with a key Android keeps for this app.
- **gfgLock vaults.** With [gfgLock](https://github.com/ShahFaisalGfG/gfgLock) installed, pair a vault
  in Settings and tap the lock on a download's sheet: the file goes into the encrypted vault and
  never into the phone's folders. Downloads shows what is on its way as one card with the vault's name,
  percentage, and speed; tap it, and gfgLock asks for the vault's password, or your fingerprint or face if you set that up,
  before the titles and pictures show. They hide again when you leave the app or tap **Hide**. Notifications say only
  **Vault download**, and once it is in the vault it leaves Downloads and never shows in the Library. If gfgLock
  can't take a file, the finished download waits in the app's private folder, and **Try again** hands it
  over without downloading it again. **Move to vault** puts files you already have into the vault and deletes the
  originals, and **Vaults** in the Library opens the paired vault over the app.
- **Downloads resume.** A paused download, or one cut off by a restart, carries on where it stopped.
  **Settings > Downloads > Background downloads** keeps Android's battery saving from stopping them.
- **Light and dark.** The app follows your phone's light or dark mode, or keeps the one you pick in
  Settings.
- **Updates.** The app checks for a new version once a day, unless you turn that off in Settings (or tap **Check for updates** in
  **Settings > About**), downloads it, and installs it after you confirm.

## Screenshots

| | Downloads | A link | Browser | Library | Video player | Settings |
|---|---|---|---|---|---|---|
| Light | <img src="screenshots/downloads.webp" width="140" alt="Downloads"> | <img src="screenshots/sheet.webp" width="140" alt="A link's qualities"> | <img src="screenshots/browser.webp" width="140" alt="Browser"> | <img src="screenshots/library.webp" width="140" alt="Library"> | <img src="screenshots/player.webp" width="140" alt="A video over its queue"> | <img src="screenshots/settings.webp" width="140" alt="Settings"> |
| Dark | <img src="screenshots/downloads_dark.webp" width="140" alt="Downloads in the dark theme"> | <img src="screenshots/sheet_dark.webp" width="140" alt="A link's qualities in the dark theme"> | <img src="screenshots/browser_dark.webp" width="140" alt="Browser in the dark theme"> | <img src="screenshots/library_dark.webp" width="140" alt="Library in the dark theme"> | <img src="screenshots/player_dark.webp" width="140" alt="A video over its queue in the dark theme"> | <img src="screenshots/settings_dark.webp" width="140" alt="Settings in the dark theme"> |

*Big Buck Bunny* is by the Blender Foundation (CC BY 3.0).

## Install

The app is published as APK files on the project's GitHub releases (tagged `android-vX.Y.Z`): one per
processor type, and a larger universal one that runs on any phone. Google Play doesn't allow YouTube
downloaders, so it isn't there. [On F-Droid](docs/f-droid.md) describes the build for F-Droid, which asks before
it downloads a newer yt-dlp.

The Android app is free software under the GNU General Public License version 3 (see [LICENSE](LICENSE)),
because it includes youtubedl-android, which is GPL-3.0. The desktop app stays under the MIT licence.
The software and font it includes are listed in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

## For contributors

The app is Kotlin with Jetpack Compose (Material 3, in the desktop app's rose colour), Room, and a
foreground service. [youtubedl-android](https://github.com/yausername/youtubedl-android) 0.18.1
provides Python 3.12, yt-dlp, FFmpeg, and QuickJS; the app runs yt-dlp itself (see
`engine/YtDlp.kt`) and keeps it up to date from yt-dlp's releases, checking each file against the
release's SHA2-256SUMS. YouTube's JavaScript checks are solved by the phone's V8 engine
(androidx.javascriptengine, which has no language data, so the plugin stands in for it) through a yt-dlp plugin (`assets/ytdlp-plugin/gfgmd_v8.py`,
`engine/JsSolver.kt`), with QuickJS left as the fallback.

The look ("gfgRoyal Aurora") comes from the design kit in `kit/` (package `com.gfgroyal.kit`): the
theme made from the brand colour, the Manrope title font, glass surfaces, the floating bar, the
segmented pill, shape tiles, the morphing loader, progress rings, and empty-state pictures. gfgLock
for Android keeps a byte-identical copy, so change both together; each app passes only its brand
(`GfgTheme(brand = Brand.Rose)` here). Frosted glass and blurred cover art need Android 12; older
phones, low-memory phones, and phones with animations off get solid tinted surfaces, a wash of the
cover's colour, and fades instead. Debug builds have **Settings > Testing > Force simple effects** to
see those fallbacks on any phone.

`app/src/main/java/com/gfgroyal/mediadownloader/core/` is a port of the desktop engine in `gfgmd/core`
(the yt-dlp commands, link classification, progress parsing, file names, error categories, search,
captions and lyrics, audio extraction, and the signed update feed). It has no Android code, so its tests
run on the PC, and they replay vectors the desktop engine writes, so the two stay in step. The readers
beside it are the phone's own: YouTube's videos, playlists, and mixes come straight from its services, and
Reddit, Vimeo, and mirror posts from the pages those sites show everyone (`engine/SiteReader.kt` fetches them). A
download starts from the details the link sheet read (`--load-info-json`), so the link isn't read twice.

YouTube's plain files go through a second yt-dlp plugin, `assets/ytdlp-plugin/gfgmd_streams.py`. A file's
address names two servers, and the first is often a cache at the internet provider that can be down or
overloaded. The plugin asks the first for a small sample, asks the second as well when the sample takes
longer than 0.8 seconds, downloads from whichever delivers first, and fetches the file in 4 MB pieces,
eight at once. It says which server answered and how large each file it splits is, on yt-dlp's output: the
progress takes the size from there, and `adb logcat -s JobRunner` shows both. Its tests are in
`tests/test_android_streams.py` and run with the desktop's.

On every site a video's plain files come before its streams in pieces: they start sooner, and their size is
known. When a try's server refuses or sends nothing at all, the next one takes the other kind.

The Browser tab is Android System WebView (`browser/WebPage.kt`), which introduces itself as Chrome on the
phone. It notes the stream lists and files a page asks for and asks the page's players what they play;
`core/PageMedia.kt`, the port of `gfgmd/core/page_media.py`, picks the videos out of that, and yt-dlp
downloads the chosen one with the page's address and cookies, which reach it through its input. So that a
download goes on after the app was stopped, `download/PageVideos.kt` keeps those details until it ends, each
file encrypted with a key from Android's keystore (`data/KeystoreSeal.kt`); for Incognito, the database holds
only "Private download". Normal and Incognito are separate WebView profiles (`browser/BrowserProfiles.kt`), apart from the
one the sign-in window uses. Closing Incognito clears its profile at once; Android removes the emptied
folder when the app next starts, since a profile can't be deleted while the app that used it runs. An
older WebView (110, for one) has no profiles: Incognito is off, and Normal shares the sign-in window's.
Ads and trackers are blocked by Brave's adblock-rust, in `blocker/` with the few functions the app calls
(`src/lib.rs`, `src/jni.c`, `engine/BlockEngine.kt`). WebView can't run extensions, so `engine/BlockerFiles.kt`
fetches uBlock Origin's lists and page scripts and the advertising and analytics rules of Ghostery's
tracker list, checks each against GitHub's checksum, and keeps the previous set in case the new one doesn't
open. `browser/PageBlocker.kt` answers a page's requests, puts in the scripts for its site before its own run,
and hides what is left of the ads (`assets/block.js`). uBlock Origin's scripts are modules, which a hidden
WebView without a network turns into what the engine reads (`assets/scripts.html`).

Only `https` pages open; debug builds also open `http` on the phone itself, for `tests/e2e/site.py`
(`adb reverse tcp:8931 tcp:8931` and `tcp:8932`, then open `localhost:8931`).

To write the vectors again:

```powershell
.venv\Scripts\python.exe android\scripts\make_engine_vectors.py
```

Run that from the repository root whenever `gfgmd/core` changes, then from `android/`:

```powershell
.\gradlew :app:testDebugUnitTest :kit:testDebugUnitTest lint
```

The kit's tests check that text keeps 4.5:1 contrast on every surface, on glass, and on the hero card
in both brands and both themes, and that the fallbacks are chosen where they should be.

```powershell
.\gradlew :app:assembleDebug
```

The same tests also run on a phone or emulator, since Android's regular expressions and runtime differ
from the PC's Java:

```powershell
.\gradlew :app:connectedDebugAndroidTest
```

To take the screenshots above again, with one emulator running (from the repository root):

```powershell
.venv\Scripts\python.exe android\scripts\make_screenshots.py
```

Builds need JDK 21, the Android SDK (platform 36, and its NDK 27.1.12297006), and
[Rust](https://rustup.rs) with the four Android targets, for the ad blocker:

```powershell
rustup target add aarch64-linux-android armv7-linux-androideabi i686-linux-android x86_64-linux-android
```

The first build compiles it for each processor type, which takes several minutes; the next ones reuse it. Release builds are signed when
`GFGMD_ANDROID_KEYSTORE`, `GFGMD_ANDROID_KEYSTORE_PASSWORD`, `GFGMD_ANDROID_KEY_ALIAS`, and
`GFGMD_ANDROID_KEY_PASSWORD` are set.

App updates come from `update-android.json` and its `.sig` on the newest `android-vX.Y.Z` release,
signed with the desktop app's release key; the desktop's `update.json` and "latest release" are never
touched, since Android releases are published with `--latest=false`.

### Releasing

Pushing a tag `android-vX.Y.Z` runs `.github/workflows/android-release.yml`. The tag must match
`versionName` in `app/build.gradle.kts` (raise `versionCode` too), and
`release_notes/release_notes_android_vX.Y.Z.md` must exist. The workflow checks the engine vectors,
runs the tests, builds and signs the APKs, writes `update-android.json` with
`scripts/make_android_manifest.py`, signs it with `scripts/sign_update.py`, and creates the release.
It needs these repository secrets: `ANDROID_KEYSTORE_BASE64` (the upload keystore, base64),
`ANDROID_KEYSTORE_PASSWORD`, `ANDROID_KEY_ALIAS`, `ANDROID_KEY_PASSWORD`, `UPDATE_SIGNING_KEY`, and
`RELEASE_PAT`. Keep the keystore safe: every later version must be signed with it, or phones refuse
the update.
