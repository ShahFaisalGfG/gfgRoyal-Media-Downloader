# Development

This page covers running gfgRoyal Media Downloader from source, the tests and checks, building the installers, versions, and signing releases.

[Back to the README](../README.md)

## Running from Source

```powershell
git clone https://github.com/ShahFaisalGfG/gfgRoyal-Media-Downloader.git
cd gfgRoyal-Media-Downloader
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python -m gfgmd
```

Running from source keeps settings next to the code and the library and tools in `build\local`, so it never touches an installed copy.

## Tests, Checks, and Builds

| Command | What it does |
|---|---|
| `python -m pytest` | Every test, with Qt offscreen (`$env:QT_QPA_PLATFORM = "offscreen"`); a fake yt-dlp and a fake gallery-dl mean no test contacts a site |
| `python -m pytest tests/core tests/test_cli.py` | The engine and command line only (no PySide6 needed, also on Linux) |
| `python tests/e2e/site.py` | A local site for trying the Browser page by hand: a page with a 480p file whose player uses a 1080p HLS list, and pages with a direct file, DASH, two videos, an advert, a framed player, and pop-ups (needs FFmpeg to make its clips) |
| `pyright gfgmd` | Type check |
| `pyside6-qmllint -I gfgmd/qml -I gfgmd/qml/components <files>` | QML lint |
| `python scripts/make_icons.py` | Redraw the app's and the extension's icons |
| `python scripts/make_icon_fonts.py` | Cut Fluent System Icons down to the outlined and filled icons the gfgRoyal apps show for a chosen tab or option (needs `pip install fonttools`) |
| `python scripts/render_screenshots.py` | Every screen, rendered offscreen into `build/renders` (`--theme`, `--size`, `--only`); `--readme` refreshes the README's `screenshots/` |
| `./scripts/build.ps1` | Both installers and the portable exe (needs Node.js 22 and Inno Setup 6) |

The Linux packages are built and tested in a container, with Docker on Linux or in WSL:

```bash
docker build -f scripts/linux/Dockerfile -t gfgmd-linux .
docker run --rm -v "$PWD:/src" gfgmd-linux sh scripts/linux/build.sh
docker run --rm --cap-add SYS_ADMIN --security-opt apparmor=unconfined -v "$PWD:/src" gfgmd-linux sh scripts/linux/test.sh
```

`build.sh` leaves the AppImage and the `.deb` in `build/linux`. The container also builds the Browser's ad blocker (`android/blocker`, in Rust). To run the app from source on Linux with blocking, copy `/opt/libblocker.so` from the container to `gfgmd/assets/blocker/`.

The companion extension is in `companion/` (Node.js 22): `npm install`, `npm run build`, `npm run typecheck`, `npm run lint`, `npm test`, and `npm run test:e2e`. The builds carry it in the app; from source, build it once and **Install** in Preferences hands `companion/.output/chrome-mv3` to the browser.

Versions follow [Semantic Versioning](https://semver.org/); the version lives in `pyproject.toml`, and a `v<version>` tag builds and publishes a release with its notes from `release_notes/`. Every exe the build makes carries the app's name as its product name and the version from `pyproject.toml`.

The installers have a test of their own on GitHub's machines (`installers.yml`, on every push to `dev` that changes them): `scripts/test_installers.ps1` installs the released version, updates it, starts the app, runs the command line, uninstalls, and installs again, for one user and for all users. Raise the released version in the workflow after each release.

## Signing Releases

The release workflow signs through SignPath when the repository has the variables `SIGNPATH_ORGANIZATION_ID`, `SIGNPATH_PROJECT_SLUG`, and `SIGNPATH_POLICY_SLUG` and the secret `SIGNPATH_API_TOKEN`; without them it publishes unsigned files. Each release makes two signing requests, and each waits up to two hours for approval in SignPath:

1. The app's programs (`gfgRoyal-Media-Downloader.exe`, `gfgmd.exe`, and the companion's host), before the installers are built from them.
2. Both installers and the portable exe.

The SignPath project takes its artifact configurations from `.signpath/artifact-configurations/`: `programs.xml` under the slug `programs` and `packages.xml` under `packages`. Both accept a file only when its product name is the app's and its product version is the release's.

## Contributing

Report a bug or suggest a feature by [opening an issue](https://github.com/ShahFaisalGfG/gfgRoyal-Media-Downloader/issues). The [Roadmap](../README.md#roadmap) lists what is planned.
