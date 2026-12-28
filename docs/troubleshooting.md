# Troubleshooting

This page lists the messages the app shows when a download can't go on, and what to do about each.

[Back to the README](../README.md)

| Message | What to do |
|---|---|
| **The app's library was damaged and has been repaired** | Nothing; your files are safe. When some entries couldn't be read, the damaged library stays beside the new one as `library.damaged.db`; delete it once you don't miss anything, as it can name private downloads |
| **The drive with the app's data is full** | Free up some space on it; a download that has ended is added to the Library by itself |
| **The app is already open but can't be reached** | End it in Task Manager, then open it again |
| **Sign-in needed** / **This is private. Sign in with an account that can see it** | Sign in to the site on the Sign-ins page; waiting downloads and the link you opened continue on their own |
| **Saving pictures needs gallery-dl** | It downloads by itself while the PC is online. If it's still missing, click **Download tools** in Preferences > Tools, or **Update tools** on the download |
| **No matching song was found on YouTube** | The Spotify song isn't on YouTube under its name and length; the rest of the list downloads |
| **Spotify's page couldn't be read** | Update the download tools, then try again; a playlist past 100 songs needs spotDL |
| **The app found no YouTube sign-in** (or another site's) | Sign in again in the Browser. In another browser's window, wait for the site's own page to load before clicking **Done**. If a browser other than Chrome keeps failing (Edge does on some PCs), choose **Google Chrome** under **Other ways to sign in**; with logging on, the log names the cookies the window saved, never their values |
| **The site wants to check that you aren't a bot** | The app updates its download tools and tries again; signing in to the site usually ends these checks |
| **The site is getting too many downloads from you** | Downloads from that site wait and resume; lower **Downloads at once** if it keeps happening |
| **This is private** / **removed** / **isn't available in your country** | The video is skipped; the rest of the playlist continues |
| **Waiting for its server** / **The download server didn't answer** | The site sent the video from a server that isn't answering your PC; the rest of the list downloads first, then it tries again with fresh links. If it keeps happening, pause and resume the download later |
| **The video's link has expired** | A page's video addresses work for a limited time. Click **Open in Browser**, play the video, and click **Download**: the same download goes on |
| **Blocking isn't working** on the shield in Browser | Click the shield, then **Try again**; the blockers come from GitHub, which your network must reach |
| A page in Browser misses a part or doesn't work | Click the shield, then **Allow ads on** the site |
| **This video can't be played here** | The file may be damaged, or the download tools are missing (**Preferences > Tools**). **Open in another player** tries the program Windows uses for it |
| A page in Browser has no **Download** under its video | Play the video; the button comes with it |
| **This system blocks the Browser's sandbox** (Linux) | Install the `.deb` package, which tells the system about the app; [Linux](linux.md#the-browser) says more |
| **This PC needs Microsoft Edge WebView2** | Click **Get WebView2**, install it from Microsoft, then click **Try again**; Windows 11 includes it |
| **The drive is full** | Downloads pause; free some space or choose another folder, then **Resume all** |
| **The app isn't allowed to save in this folder** | Click **Choose folder** on the download, or allow the app in Windows Security > Ransomware protection |
| **The download folder can't be reached** | Plug in the drive the folder is on, or click **Choose folder** on the download |
| **spotDL** (or another tool) **couldn't be installed** | Its first start is checked after it downloads; the app waits up to two minutes and tries three times, since Windows Security scans a new program before it runs and spotDL unpacks itself on every start. If it still fails, allow it in Windows Security and click **Download tools**; with logging on, the log says why it didn't run |
| **The download tools are missing or damaged** | Click **Update tools** on the download (it installs them all again), or **Download tools** in Preferences > Tools when they're missing; **Previous version** after a bad update |

Still stuck? [Open an issue](https://github.com/ShahFaisalGfG/gfgRoyal-Media-Downloader/issues) with the link (if you can share it) and, with logging turned on in Preferences, the last lines of the log, which hold yt-dlp's own words for each failure. Logs never contain your sign-ins.
