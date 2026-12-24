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
- **Where files go.** Into `Download/gfgRoyal`: songs in `Audio`, videos in `Video`, pictures in
  `Image`, and a playlist in a folder named after it, where your gallery, music player, and Files app
  find them. **Settings > Downloads > Save to** picks another folder. Files saved before stay where
  they are. Android 8 and 9 ask for storage access at the first download.
- **Your downloads at a glance.** A finished download opens with a tap; songs show their cover on a
  record. The three-dot menu (or a long press) has Open with, Share, Details, Remove from list, and
  Delete file, which asks first. The Library shows everything as a grid you can narrow to videos,
  music, or pictures, sort, and search.
- **Built-in players.** Songs play in the app and on in the background, with the media notification,
  lock-screen and Bluetooth controls, a queue, shuffle, repeat, speed, and synced lyrics (also full
  screen). Videos play full screen in landscape with picture-in-picture, gestures (double-tap to skip
  10 seconds, swipe for brightness and volume, pinch to fill), subtitles and audio and video track
  choices, and resume where you left off. **Settings > Video player** sets whether subtitles show and
  which subtitle and audio language to prefer when a video has more than one. Pictures open in a
  viewer with zoom and swipe. **Open with** sends a file to another app, and gfgLock's file browser
  opens its pictures, videos, and songs here.
- **Music with lyrics.** Songs get their cover, artist, title, and timed lyrics, from the video's
  captions or from LRCLIB (switch the online lookup off in Settings). The `.lrc` lyrics file sits
  beside the song, where music players find it, as subtitles sit beside their video. In the Library,
  **Save the audio** turns a saved video into a song.
- **Sign-ins.** Public posts need no account. For videos that do, the app offers **Sign in** when it
  can't read the link, and reads it again once you have. You can also sign in to the site in Settings.
  Sign-ins are encrypted with a key Android keeps for this app.
- **gfgLock vaults.** With [gfgLock](https://github.com/ShahFaisalGfG/gfgLock) installed, pair a vault
  in Settings and turn on **Save to gfgLock** for a download: the file goes into the encrypted vault and
  never into the phone's folders.
- **Downloads resume.** A paused download, or one cut off by a restart, carries on where it stopped.
  **Settings > Downloads > Background downloads** keeps Android's battery saving from stopping them.
- **Light and dark.** The app follows your phone's light or dark mode, or keeps the one you pick in
  Settings.
- **Updates.** The app checks for a new version once a day (or tap **Check for updates** in
  **Settings > About**), downloads it, and installs it after you confirm.

## Screenshots

| | Downloads | A link | Library | Settings |
|---|---|---|---|---|
| Light | <img src="screenshots/downloads.webp" width="180" alt="Downloads"> | <img src="screenshots/sheet.webp" width="180" alt="A link's qualities"> | <img src="screenshots/library.webp" width="180" alt="Library"> | <img src="screenshots/settings.webp" width="180" alt="Settings"> |
| Dark | <img src="screenshots/downloads_dark.webp" width="180" alt="Downloads in the dark theme"> | <img src="screenshots/sheet_dark.webp" width="180" alt="A link's qualities in the dark theme"> | <img src="screenshots/library_dark.webp" width="180" alt="Library in the dark theme"> | <img src="screenshots/settings_dark.webp" width="180" alt="Settings in the dark theme"> |

*Big Buck Bunny* is by the Blender Foundation (CC BY 3.0).

## Install

The app is published as APK files on the project's GitHub releases (tagged `android-vX.Y.Z`): one per
processor type, and a larger universal one that runs on any phone. Google Play doesn't allow YouTube
downloaders, so it isn't there.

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
Reddit and Vimeo posts from the pages those sites show everyone (`engine/SiteReader.kt` fetches them). A
download starts from the details the link sheet read (`--load-info-json`), so the link isn't read twice.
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

Builds need JDK 21 and the Android SDK (platform 36). Release builds are signed when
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
