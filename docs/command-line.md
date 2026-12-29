# Command Line

This page covers `gfgmd`, the command-line tool: getting it, examples, what it prints, its exit status, JSON output for scripts and AI agents, and the Agent Skill. The [command reference](../skills/gfgmd/references/commands.md) lists every option with its default, and [JSON events](../skills/gfgmd/references/json-events.md) lists every event `--json` prints.

[Back to the README](../README.md)

## Getting gfgmd

The installers can add `gfgmd` to PATH (an option on the last page), and the portable `.7z` includes `gfgmd.exe`. From source, run `python -m gfgmd.cli`. On Linux the `.deb` adds it, and the AppImage has it behind `cli` ([Linux](linux.md#the-command-line)). It needs only Python's standard library. The command line uses the same download tools as the app, otherwise yt-dlp, FFmpeg, Deno, gallery-dl, and spotDL on PATH.

The app gets its tools when it opens. Without opening it, for example on a server, `gfgmd tools install` gets the missing ones (250 to 350 MB in all, from their projects' own releases and checked against the published checksums), `gfgmd tools update` gets newer versions, and `gfgmd tools` lists what is there.

`gfgmd` replaces the YouTube Video Downloader script, and the original script's options keep their names and defaults. Its download folder, `Videos\youtube-video-downloader`, is kept when it exists, so its archives keep working.

## Examples

```powershell
gfgmd "https://www.youtube.com/playlist?list=PLAYLIST_ID"
gfgmd "https://youtu.be/VIDEO_ID" -r 720 -c 4
gfgmd "https://music.youtube.com/playlist?list=PLAYLIST_ID" --audio
gfgmd "https://www.tiktok.com/@user/video/VIDEO_ID"
gfgmd "https://vimeo.com/123456" --subs "en.*" --embed-subs --limit-rate 2M
gfgmd "https://www.instagram.com/p/POST_ID/" --cookies-from-browser firefox
gfgmd "https://open.spotify.com/album/ALBUM_ID"
gfgmd search "lofi beats" --limit 5
```

`URL` is a video, Short, playlist, or channel, a page on another site, a picture link, or a Spotify playlist, album, or song. `-r 1080` (the default) is the highest resolution on the shorter side, and `-r 0` takes the best. The [command reference](../skills/gfgmd/references/commands.md) lists every option.

## Search

`gfgmd search WORDS` lists YouTube's results with their links (`--music` searches YouTube Music's songs, `--limit N` up to 50, `--json` for scripts).

## Progress and Exit Status

Progress reads like `Video 2 of 8  Downloading  45% of 40.0 MB  2.1 MB/s  About 1 minute left`, and a video that can't be downloaded is named with the reason. With `--strict`, a run exits with status 1 when any video couldn't be downloaded.

| Exit status | When |
|---|---|
| `0` | Every available video was saved (private or removed ones are listed but don't fail the run unless `--strict`) |
| `1` | Failures remain after `--max-attempts` |
| `2` | The link, the tools, or the folders can't be used |
| `130` | After Ctrl+C |

## For Scripts and AI Agents

With `--json`, stdout carries one JSON object per line and nothing else: `start`, `item`, `progress`, `file` (each saved path), `skipped`, `error`, `warning`, `retry`, and last a `done` event with `ok`, `exit_code`, and the counts. Titles and paths are escaped, so they arrive exact whatever the console's code page.

```powershell
gfgmd "https://youtu.be/VIDEO_ID" --json --max-attempts 3
```

[JSON events](../skills/gfgmd/references/json-events.md) lists every event and its fields.

## Agent Skill

The repository's [`skills/gfgmd`](../skills/gfgmd/SKILL.md) is an [Agent Skill](https://agentskills.io) that teaches AI coding agents (Claude Code, Codex, Cursor, GitHub Copilot, Gemini CLI, and others) to use `gfgmd`: finding it, the common downloads, reading the JSON, and when to ask you first. `gfgmd.exe` carries it:

- `gfgmd skill install` copies it into `~/.agents/skills` and `~/.claude/skills`, which Codex, Claude Code, Cursor, Cline, and others read.
- `gfgmd skill install --agent NAME` puts it in one agent's own folder: `codex`, `cursor`, `copilot`, `gemini`, `windsurf`, `opencode`, `goose`, and more (`gfgmd skill install --help` lists them).
- `gfgmd skill install --dir FOLDER` puts it in any skills folder.
- `gfgmd skill uninstall` removes it, and `gfgmd skill path` lists where it is.
- `gfgmd skill show` prints it, to paste into the instructions of an agent that can't load skills.

[The skill command](../skills/gfgmd/references/commands.md#the-skill-command) has the full list. Without the app, `npx skills add ShahFaisalGfG/gfgRoyal-Media-Downloader` installs it for any of the agents the open `skills` installer knows.
