#!/bin/sh
set -eu
cd "$(dirname "$0")"
ARCH=$(uname -m)
FF_VER=7.0.2
case "$ARCH" in
  x86_64) FF=amd64; FF_SHA=abda8d77ce8309141f83ab8edf0596834087c52467f6badf376a6a2a4c87cf67 ;;
  aarch64) FF=arm64; FF_SHA=f4149bb2b0784e30e99bdda85471c9b5930d3402014e934a5098b41d0f7201b1 ;;
  *) echo "unsupported architecture: $ARCH" >&2; exit 1 ;;
esac
B=${BUILD_DIR:-build}
mkdir -p "$B" dist

[ -d "$B/venv" ] || python3 -m venv "$B/venv"
"$B/venv/bin/pip" install -q -U pip==26.3 pyinstaller==6.22.3 staticx==0.14.2 patchelf==0.19.3.0 \
  streamlink==8.6.3 yt-dlp==2026.10.26 certifi==2026.10.23
PATH="$(cd "$B" && pwd)/venv/bin:$PATH"
export PATH

if [ ! -x "$B/ffmpeg" ]; then
  tmp=$(mktemp -d "$B/ffmpeg.XXXXXX")
  curl -fsSL --retry 10 --retry-all-errors --retry-delay 3 \
    "https://johnvansickle.com/ffmpeg/releases/ffmpeg-$FF_VER-$FF-static.tar.xz" -o "$tmp/ffmpeg.tar.xz"
  echo "$FF_SHA  $tmp/ffmpeg.tar.xz" | sha256sum -c -
  tar -xJ -C "$tmp" --wildcards '*/ffmpeg' --strip-components=1 -f "$tmp/ffmpeg.tar.xz"
  "$tmp/ffmpeg" -version >/dev/null
  mv "$tmp/ffmpeg" "$B/ffmpeg"
  rm -rf "$tmp"
fi

"$B/venv/bin/pyinstaller" --onefile --noconfirm --name streamtube \
  --distpath "$B/dist" --workpath "$B/work" --specpath "$B" \
  --collect-all streamlink --collect-all streamlink_cli --collect-all yt_dlp \
  --add-binary "$(cd "$B" && pwd)/ffmpeg:." app.py

"$B/venv/bin/staticx" "$B/dist/streamtube" "dist/streamtube-linux-$ARCH"
ls -lh "dist/streamtube-linux-$ARCH"
