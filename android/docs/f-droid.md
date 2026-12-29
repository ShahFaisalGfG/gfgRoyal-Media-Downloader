# gfgRoyal Media Downloader on F-Droid

How gfgRoyal Media Downloader gets into F-Droid's catalog. The recipe is [`fdroid/com.gfgroyal.mediadownloader.yml`](../fdroid/com.gfgroyal.mediadownloader.yml), and the listing's text and pictures are in [`fastlane/metadata/android/en-US`](../../fastlane/metadata/android/en-US) at the top of the repository, where F-Droid looks for them.

[Back to the Android README](../README.md)

## Submitting it

1. Release first: F-Droid builds from a tag, `android-v1.0.0`, on the public repository.
2. Fork [fdroiddata](https://gitlab.com/fdroid/fdroiddata) on GitLab and add the recipe as `metadata/com.gfgroyal.mediadownloader.yml`. Put the tag's full commit hash in every `commit:`; F-Droid asks for a hash, not a tag.
3. In the fork, run `fdroid lint com.gfgroyal.mediadownloader` and `fdroid build com.gfgroyal.mediadownloader`, or let GitLab's checks run them.
4. Open a merge request with the template "App inclusion". The reviewers' questions come there.

Later versions need no work: F-Droid finds the new `android-v` tag and builds it. Raise `versionCode` in `app/build.gradle.kts` with each release, and rewrite `changelogs/default.txt`.

F-Droid signs its copy with its own key, so a copy from F-Droid and one from GitHub can't be installed over each other.

## What the reviewers look at

- **A build of its own:** the recipe sets `gfgmd.fdroid=true`. That build has no update check of its own and no permission to install apps, as F-Droid brings its updates.
- **yt-dlp:** the app comes with a copy. A newer one is downloaded only after the user agreed: the app asks once at the first start, with two equal buttons, and says that F-Droid doesn't check that copy. Until then nothing is downloaded, and **Settings > Download tools** asks again before an update.
- **Programs in the app:** Python, yt-dlp, FFmpeg, and QuickJS come from youtubedl-android on Maven Central (GPL-3.0), as in Seal and YTDLnis, which are on F-Droid.
- **The ad blocker:** Brave's adblock-rust, built from source in `blocker/`. Its lists and page scripts are downloaded when the Browser first opens; they are rules and scripts for web pages. Turning **Block ads and trackers** off stops that.
- **Anti-feature:** `NonFreeNet`, as YouTube and most of the sites are non-free services.

## Checking the recipe

```sh
pip install fdroidserver
fdroid lint com.gfgroyal.mediadownloader
```

To make the same build on a PC, from `android/`:

```powershell
.\gradlew :app:assembleRelease "-Pgfgmd.fdroid=true"
```
