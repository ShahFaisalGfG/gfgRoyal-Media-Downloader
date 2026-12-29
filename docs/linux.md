# gfgRoyal Media Downloader on Linux

What is different on Linux: how to install and update the app, what its Browser plays, how sign-ins are kept, and where the files are. Everything else in the [README](../README.md) applies as written.

[Back to the README](../README.md)

## Install

The app needs a 64-bit Intel or AMD PC with a distribution from 2022 or later (glibc 2.35), such as Ubuntu 22.04, Debian 12, or Fedora 36.

| Package | Best for |
|---|---|
| `gfgmd_<version>_amd64.deb` | Ubuntu, Debian, Linux Mint, and others that use `apt`. Adds the app to the menu and the `gfgmd` command |
| `gfgRoyal-Media-Downloader_<version>_x86_64.AppImage` | Every other distribution, or trying the app without installing it |

Both are on the [Releases](https://github.com/ShahFaisalGfG/gfgRoyal-Media-Downloader/releases/latest) page.

```bash
sudo apt install ./gfgmd_<version>_amd64.deb
```

```bash
chmod +x gfgRoyal-Media-Downloader_<version>_x86_64.AppImage
./gfgRoyal-Media-Downloader_<version>_x86_64.AppImage
```

Both check once a day for a new version. The AppImage downloads it, checks its signature, and replaces itself when you close the app. The `.deb` shows a link to it, and you install it as you did the first one.

On first start the app downloads yt-dlp, FFmpeg, Deno, gallery-dl, and spotDL from their official releases, as on Windows. spotDL, which reads Spotify playlists past their first 100 songs, needs glibc 2.38 (Ubuntu 24.04, Debian 13, or Fedora 39), and is left out on older systems.

## The Browser

The Browser is Qt WebEngine, the Chromium engine that comes with the app and is updated with it. It blocks ads and trackers with the lists of uBlock Origin and Ghostery.

- **H.264, HEVC, and AAC don't play inside the Browser**, because the engine comes without these formats. YouTube and many other sites also have VP9, AV1, and Opus, which do. A video that doesn't play in a page can still be downloaded with its link, and the built-in players play every format.
- **Ubuntu 23.10 and later** allow the Browser's sandbox only to programs they know. The `.deb` makes the app known. With the AppImage the Browser page says that the system blocks the sandbox, and everything else in the app works.
- The Browser doesn't open for the root account.

## Sign-ins

Sign-ins are saved encrypted, with a key in your desktop's keyring (GNOME Keyring, KWallet, or KeePassXC). Without a keyring they are kept in files only your account can read.

## The command line

The `.deb` adds the `gfgmd` command. With the AppImage, put `cli` first:

```bash
./gfgRoyal-Media-Downloader_<version>_x86_64.AppImage cli "https://youtu.be/VIDEO_ID"
```

A link to the AppImage that is named `gfgmd` works as the command too:

```bash
ln -s ~/Apps/gfgRoyal-Media-Downloader_<version>_x86_64.AppImage ~/.local/bin/gfgmd
```

## Where things are

| Folder | What is in it |
|---|---|
| `~/.config/gfgRoyal-Media-Downloader` | Settings and logs |
| `~/.local/share/gfgRoyal-Media-Downloader` | The library, the download tools, sign-ins, the Browser's data, and update downloads |
| `Videos`, `Music`, and `Pictures`, as your desktop names them | Your downloads, unless you choose another place |

Deleted files go to your desktop's trash. Removing the package leaves these folders.
