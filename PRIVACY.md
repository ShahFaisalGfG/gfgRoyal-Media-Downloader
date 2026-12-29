# Privacy Policy

gfgRoyal Media Downloader has no accounts, no telemetry, and no ads. It never sends what you download, your library, your settings, or your sign-ins to the developer or to anyone else. This page lists every place the app connects to.

## Connections you ask for

- **The sites you download from, play from, subscribe to, or sign in to.** yt-dlp reads and downloads the links you give the app, and the app fetches their thumbnails. A link pasted into the link box is read as soon as it is pasted, and a YouTube link's title and thumbnail come first from YouTube's own oEmbed page (youtube.com/oembed), which is sent only that link. A YouTube video's qualities and a playlist's videos are read straight from YouTube (the video's page, or youtube.com/youtubei), which is sent the video's or playlist's ID without your sign-in; the Android app also sends back the visitor ID YouTube gives it, kept only until the app closes. Subscriptions check the channels and playlists you added, as often as you set.
- **Vimeo and Reddit's video server, for their links while you're signed out.** The app reads a Vimeo video from the public page of Vimeo's own player (player.vimeo.com), and a `v.redd.it` video from its public list of streams, and asks their servers for the files' sizes. They are sent only the link, with no cookies.
- **The pages you open in Browser**, and whatever those pages load, as in any browser. Words typed in its address bar go to the search engine you chose in Preferences or Settings, DuckDuckGo (duckduckgo.com) unless you change it. The speed dial's icons come from the sites themselves. Ads and trackers are blocked unless you allow them. The page is drawn by Microsoft Edge WebView2 on Windows and Android System WebView on Android, whose protection against dangerous sites (Microsoft Defender SmartScreen, Google Safe Browsing) may check addresses with Microsoft or Google, in Incognito too. On Linux it is drawn by Qt WebEngine, which comes with the app and has no such check.
- **The DNS server you choose** (Cloudflare, Google, Quad9, AdGuard, Mullvad, or your own). It is asked for the address of each site the Browser and downloads open, over an encrypted connection. On Automatic, which is the default, your system's DNS answers as for any other program.
- **A site's sign-in page**, opened in the Browser when you click Sign in, or on Windows in another browser's window when the Browser can't be used. Downloads use the sites you are signed in to in the Browser's Normal tabs; **Sign out** stops that. A YouTube sign-in is checked once by opening your Watch later list.
- **YouTube's search**, when you type words in the link box (YouTube Music's song search with Audio chosen). The words go to YouTube, as a search on its own site would send them.
- **Spotify and YouTube, for a Spotify link.** The app reads the playlist's, album's, or song's public embed page (open.spotify.com/embed) and its cover from Spotify's picture servers, then searches YouTube for each song by its artist and title and downloads the matches from YouTube. For a playlist longer than 100 songs, spotDL reads the whole list from Spotify's web player. Spotify is sent only the link; no Spotify account is used.
- **Picture sites** (Instagram, X, Reddit, Pinterest, pixiv, Imgur, Flickr, and others), when you download a post's pictures or a picture link: gallery-dl reads them from the site, as yt-dlp does videos.
- **The download tools' releases** when you choose to install or update them from Preferences > Tools: yt-dlp, FFmpeg, Deno, and spotDL from GitHub, and gallery-dl from Codeberg (codeberg.org), each checked against its published checksum.
- **gfgLock's release (GitHub)** when you click **Download** in the Vaults tab: its signed list of files, then the installer or portable exe that matches this app, checked against its signature and checksum. The requests carry nothing about you.
- **WinFsp's release (GitHub)** when you click **Install WinFsp** in the Vaults tab: gfgLock downloads this free driver, which vaults open through, and checks it before installing it.

## Connections the app makes on its own

Each of these is on unless you turned it off during installation, and each can be turned off at any time in Preferences.

- **App updates (GitHub), once a day.** The app asks GitHub whether a newer version exists; the request looks like any browser's and says nothing about you or this copy of the app. Turn it off in Preferences > Updates and logs, or with **Check for app updates** in Settings on Android. A copy from F-Droid never asks: F-Droid brings its updates.
- **Download tool updates (GitHub and Codeberg), once a day.** The app checks the yt-dlp, FFmpeg, Deno, gallery-dl, and spotDL releases and installs newer versions, checking every file against its published checksum. On a metered connection it waits until you're off it, unless Preferences > Updates and logs allows updates there. Turn it off in Preferences > Tools. The Android app checks only yt-dlp (Settings > Download tools), and a copy from F-Droid only after you allowed it.
- **The Browser's ad blockers (GitHub), from the first time you open the Browser.** On Windows the app downloads uBlock Origin Lite and Ghostery; on Linux and Android it downloads uBlock Origin's lists and scripts and Ghostery's list of trackers. It looks for newer ones at each start and every three hours, checks each file against GitHub's checksum, and sends nothing about you or the pages you open. On Windows, Ghostery's reports to its maker are switched off and blocked, and uBlock Origin Lite sends none; the Linux and Android apps have only the lists. Turn it off with **Block ads and trackers** in Preferences > Network, or in Settings on Android.
- **Lyrics (LRCLIB, lrclib.net).** When an audio download has no lyrics from its own site, the app sends the song's title, artist, album, and length to LRCLIB, a free lyrics service, to find them. Turn it off in Preferences > Audio.

These services have their own privacy policies: [GitHub's privacy statement](https://docs.github.com/site-policy/privacy-policies/github-general-privacy-statement), [Codeberg's privacy policy](https://codeberg.org/codeberg/org/src/branch/main/PrivacyPolicy.md), [Spotify's privacy policy](https://www.spotify.com/legal/privacy-policy/), and [LRCLIB](https://lrclib.net).

## What stays on your PC

- Your downloads, library, settings, and subscriptions. A deleted download's title, link, and small picture stay in the Library's Trash until you remove them there. Downloads from Incognito leave nothing in it.
- Your sign-ins, encrypted for your Windows account, or on Linux with a key in your desktop's keyring (without a keyring, in files only your account can read). A download that needs one gets a copy for that run only.
- The Browser page's history, cookies, and site data, until you clear them (Preferences > Network, or Settings on Android). Incognito's are deleted when you leave it, or at the next start after a crash. A site whose ads you allow in Incognito is forgotten with it. A video downloaded from Incognito is listed as "Private download"; the saved file stays, and the Library lists it by its file name. On Android, an unfinished Incognito download's details are kept on the phone, encrypted with a key only the app can use, so that it can go on after the app was closed; they are deleted when the download ends or is removed.
- What is on its way into a gfgLock vault: its link and title, until it is in the vault or removed, and its files, unencrypted in the app's private folder until then. On Android the title is encrypted with a key only the app can use. **Downloads** shows titles and pictures only after the vault's password, or on Android its fingerprint or face, and keeps those pictures in memory only.
- Logs, which are off by default, stay on your PC, and never contain your sign-ins.

## The companion browser extension

The extension talks only to the app on this PC. It sends a site's cookies to the app only when you choose **Sign this site in to the app**, and it gives back its permission to read that site's cookies right after.

## Contact

Questions about privacy: open an issue at https://github.com/ShahFaisalGfG/gfgRoyal-Media-Downloader/issues or email shahfaisalgfg@gmail.com.
