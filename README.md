# StreamTube

A YouTube front end that plays videos through embeded, yt-dl and streamlink. It's a single Python file using only the Python standard library; at runtime it shells out to external tools.

**Building it (Linux x86_64/aarch64):** requires `python3` (with `venv`), `curl`, `sha256sum`, and `tar`. `sh build.sh` makes `dist/streamtube-linux-<arch>` for the machine you run it on (PyInstaller can't cross-compile). For both architectures, run the **build** workflow in GitHub Actions (or push a tag like `v1.0`, which also attaches both files to a release); it runs `python3 test_app.py` first. Under WSL, build from a Linux path for speed: `BUILD_DIR=/tmp/stb sh build.sh`. The built binary bundles ffmpeg, streamlink, yt-dlp, and certifi; for HD formats that need YouTube JavaScript challenge solving, it still needs a JS runtime supported by yt-dlp (for example `deno`) on `PATH`.

## Run from source (Ubuntu / WSL)

Requires Python 3, ffmpeg, streamlink, and yt-dlp. StreamTube looks for `ffmpeg`, `streamlink`, and `yt-dlp` in `~/.venvs/streamtube/bin` first, then falls back to `PATH`.

```sh
sudo apt install ffmpeg python3-venv
python3 -m venv ~/.venvs/streamtube
~/.venvs/streamtube/bin/pip install -U streamlink yt-dlp
python3 app.py --port 8765
```

For servers you 'll propably need to put the host:
```sh
./streamtube --host 0.0.0.0 --port 8765 &
```

For HD formats that need YouTube JavaScript challenge solving, install a JS runtime supported by yt-dlp (for example `deno`) and install `yt-dlp-ejs` in the same venv.

## Build binaries
Linux
```sh
./build.sh
```
Windows
```powershell
powershell -ExecutionPolicy Bypass -File .\build.ps1
```
WSL (aarch with emulation)
```sh
wsl -e sh -c 'docker info >/dev/null 2>&1 || (nohup dockerd >/tmp/dockerd.log 2>&1 & i=0; while [ $i -lt 30 ] && ! docker info >/dev/null 2>&1; do sleep 1; i=$((i+1)); done); docker run --rm --privileged tonistiigi/binfmt --install arm64 >/dev/null && docker run --rm --platform linux/arm64 -v /streamtube:/src -w /src ubuntu:24.04 sh -c "apt-get update -qq && DEBIAN_FRONTEND=noninteractive apt-get install -y -qq python3-venv libpython3.12 curl ca-certificates xz-utils build-essential scons patchelf >/dev/null && BUILD_DIR=/tmp/stb-arm64 sh build.sh"'
```
or directly
```sh
sudo systemctl start docker && sudo docker run --rm --privileged tonistiigi/binfmt --install arm64 >/dev/null && sudo docker run --rm --platform linux/arm64 -v /streamtube:/src -w /src ubuntu:24.04 sh -c "apt-get update -qq && DEBIAN_FRONTEND=noninteractive apt-get install -y -qq python3-venv libpython3.12 curl ca-certificates xz-utils build-essential scons patchelf >/dev/null && BUILD_DIR=/tmp/stb-arm64 sh build.sh"
```

## Options

| Command line | Environment | Default | |
|---|---|---|---|
| `--port` | `STREAMTUBE_PORT` | `8765` | HTTP port |
| `--host` | | `127.0.0.1` | address to listen on (`0.0.0.0` to allow other devices on your network) |
| `--db` | `STREAMTUBE_DB` | `./streamtube.db` | SQLite database |
| | `STREAMTUBE_REGION` | auto (from YouTube) | e.g. `GR`, `US` |
| | `STREAMTUBE_LANG` | from region | e.g. `el`, `en` |
| | `STREAMTUBE_YT_PARALLEL` | `4` | max simultaneous YouTube requests (background work has its own, slower lane) |
| | `STREAMTUBE_MEDIA_SLOTS` | `2` | max simultaneous video streams; extra ones get "busy" |

Quality, autoplay, resume, SponsorBlock, the live check interval, refresh on startup, the theme and a custom CSS box
are under **Settings** in the sidebar (stored in the database).

**No login, no password.** StreamTube is meant for one person to open on their own computer and start watching right away.
It listens on `127.0.0.1` by default, so only this machine can reach it. If you pass `--host 0.0.0.0` to use it from
another device, do so only on a network you trust: anyone who can reach that port has full access to your data and settings.

## Features

- **Subscriptions:** import OPML or Google Takeout `subscriptions.csv`; subscribe / unsubscribe from channel and
  watch pages; channel list at `/channels`; Home shows the newest videos from all subscriptions, with search.
- **Import from ytzero:** under **Settings**, upload a ytzero backup `.zip` to add its subscriptions, history, progress,
  watch statistics, followed playlists and For you tags to your existing data. Importing again adds no duplicates.
- **Feeds:** refreshed every 15 minutes in the background and when Home opens (at most every 15 minutes), with a live
  "Fetching feeds… x/y" bar on Home. From each channel's RSS feed; if RSS fails, from its Videos tab via yt-dlp, at
  most once an hour per channel.
- **Discovery:** YouTube search and playlist search (yt-dlp), **For you** (a feed from up to 5 keyword tags),
  recommendations on the watch page. Pasting a YouTube link, `@handle` or channel ID into search opens its page.
- **Channels:** banner, avatar, subscribers, description; tabs Videos, Live, Shorts, Playlists; sort Latest /
  Popular / Oldest.
- **Playlists:** playlist page with Play all and **Shuffle** (one random order kept across videos); playlist panel on
  the watch page; follow / unfollow, followed ones in the sidebar and under "Your playlists".
- **Player:** own control bar (play, seek, volume, time, quality with an **auto** mode, fullscreen), keyboard
  shortcuts `Space`/`k`, `f`, `m`, `←`/`→`; resume where you stopped; autoplay next; SponsorBlock (hash-prefix lookup).
  **HD up to 1080p**: YouTube keeps picture and sound separate above 360p, so ffmpeg joins them on the fly (copied,
  not re-encoded); the app relays YouTube's data to ffmpeg in 10 MB ranges, because YouTube throttles open-ended
  downloads to about 1 Mbit/s. Seeking in HD restarts the stream at the new position (well under a second). 360p is
  relayed directly and stays the fallback. **Live streams** are repackaged by ffmpeg so every browser plays them.
  yt-dlp takes over when streamlink fails. HD needs yt-dlp with a JavaScript runtime (deno + `yt-dlp-ejs`).
- **Live:** which of your channels are live (a background check of their Live tabs, interval in Settings, 0 = off;
  a red dot in the sidebar), and **Live on YouTube**: streams in your country, most viewers first, with topic chips
  (News, Music, Gaming, Sports, Radio, Nature, Space) searched in your language for ~30 languages, a country /
  Worldwide switch, and a live search box. **Live chat** next to live streams.
- **History:** the last 200 videos you watched to the end, with progress bars; remove single entries from the ⋮ menu.
- **Insights** (`/insights`): personal analytics from actual playback — 7/30/90/365-day ranges, daily viewing
  time, content mix, viewing rhythm heatmap, channel rankings and completion rates, new channel discoveries, and
  SponsorBlock time saved.
- **Themes:** Auto, Light, Dark, Gruvbox, Nord, Solarized, plus custom CSS. Installable as an app (PWA).

## Rate-limit protection

All YouTube metadata traffic (RSS, channel pages, the InnerTube API, yt-dlp, streamlink `--json`) goes through one
gate: at most `STREAMTUBE_YT_PARALLEL` requests at once, spaced out, with a separate slower lane for background work.
A 429 from any of them opens a shared breaker for the whole app (15 min, doubling up to 6 h, never shorter than
YouTube's `Retry-After`; a burst of failures counts as one block). While it is open the app shows cached results with
a note at the top. The cooldown survives restarts. Video streams themselves are not throttled.

If you get blocked anyway: refresh less often and avoid opening many videos in a row.

## Language and country

At startup StreamTube asks YouTube which country (`GL`) it assigns to your IP and picks the language from it, for the
API requests and date formats. Set `STREAMTUBE_REGION` / `STREAMTUBE_LANG` to override.

## Theme edit

You can use this template to get start on and replace any color you want:
```css
:root {
    --bg: #fff;
    --fg: #0f0f0f;
    --mut: #606060;
    --chip: #0000000d;
    --chip-h: #0000001a;
    --line: #0000001a;
    --hover: #0000000d;
    --acc: #ff0033;
    --inv: #0f0f0f;
    --inv-fg: #fff;
    --sb: #f8f8f8;
    --sbb: #d3d3d3;
    --pop: #fff;
    --link: #065fd4
}

@media (prefers-color-scheme:dark) {
    :root {
        --bg: #0f0f0f;
        --fg: #f1f1f1;
        --mut: #aaa;
        --chip: #ffffff1a;
        --chip-h: #ffffff33;
        --line: #ffffff33;
        --hover: #ffffff1a;
        --inv: #f1f1f1;
        --inv-fg: #0f0f0f;
        --sb: #222;
        --sbb: #303030;
        --pop: #282828;
        --link: #3ea6ff
    }
}
```
