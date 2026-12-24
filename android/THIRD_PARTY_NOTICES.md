# Third-party notices: gfgRoyal Media Downloader for Android

gfgRoyal Media Downloader for Android is free software under the GNU General Public License version 3
(see [LICENSE](LICENSE)). It includes the following software and font; each keeps its own licence.

## Download engine

| Component | Licence |
|---|---|
| [youtubedl-android](https://github.com/yausername/youtubedl-android) 0.18.1, and the Python 3.12 it bundles | GPL-3.0; Python under the PSF License |
| [yt-dlp](https://github.com/yt-dlp/yt-dlp) | The Unlicense |
| [FFmpeg](https://ffmpeg.org) (as built by youtubedl-android) | LGPL-2.1 or later, or GPL, depending on the build options |
| [QuickJS](https://bellard.org/quickjs/) | MIT |

## Android libraries

All under the Apache License 2.0:

- Jetpack Compose (UI, Material 3, Material icons), AndroidX Core, Activity, Lifecycle, and Room
- AndroidX JavaScriptEngine (the phone's V8 for YouTube's checks)
- AndroidX graphics-shapes (the morphing loader) and Palette (cover-art colours)
- AndroidX Media3 1.11.1: ExoPlayer, the media session, and the player view (the built-in players)
- AndroidX DocumentFile (the gfgRoyal folder) and core-splashscreen (the launch screen)
- [Haze](https://github.com/chrisbanes/haze) 1.7.2 (frosted glass)
- [Coil](https://github.com/coil-kt/coil) (pictures)
- Kotlin, kotlinx.coroutines, and kotlinx.serialization

## Font

[Manrope](https://github.com/googlefonts/manrope), the display and title font, is Copyright 2018 The
Manrope Project Authors and is licensed under the SIL Open Font License 1.1. The licence ships inside
the app as `assets/licenses/Manrope-OFL.txt` (in the source: `kit/src/main/assets/licenses/Manrope-OFL.txt`).
