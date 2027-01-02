#!/bin/sh
set -eu
cd "$(dirname "$0")"
ARCH=$(uname -m)
FF_VER=9.1
QJS_VER=0.19.0
case "$ARCH" in
  x86_64) FF=linux64; FF_SHA=8e44f9d620e35d67e0154112e14c3f54c6653555e7fdd7c941b26bd8b06ac033
    QJS_SHA=a3ccc5e977de30b9441a9100fa07479f2e307330d9df6cd62dec0ea7e14393cb ;;
  aarch64) FF=linuxarm64; FF_SHA=2e3ffda0a56bea15e3c6af5b831dce542f1be6ebd0c5c5904720a4e41c22ef6c
    QJS_SHA=c2169b136a273bd2663285eced4f6a192ed2d1786bc29e3e24b723dbd4ddbf12 ;;
  *) echo "unsupported architecture: $ARCH" >&2; exit 1 ;;
esac
B=${BUILD_DIR:-build}
mkdir -p "$B" dist

[ -d "$B/venv" ] || python3 -m venv "$B/venv"
"$B/venv/bin/pip" install -q -U pip==26.3 pyinstaller==6.22.3 staticx==0.14.2 patchelf==0.19.3.0 \
  streamlink==8.7.0 yt-dlp==2026.12.12 yt-dlp-ejs==0.9.0 certifi==2026.10.23
PATH="$(cd "$B" && pwd)/venv/bin:$PATH"
export PATH

if [ ! -x "$B/ffmpeg" ]; then
  tmp=$(mktemp -d "$B/ffmpeg.XXXXXX")
  curl -fsSL --retry 10 --retry-all-errors --retry-delay 3 \
    "https://github.com/FFmpeg-Builds/FFmpeg-Builds/releases/download/latest/ffmpeg-n$FF_VER-latest-$FF-gpl-$FF_VER.tar.xz" -o "$tmp/ffmpeg.tar.xz"
  echo "$FF_SHA  $tmp/ffmpeg.tar.xz" | sha256sum -c -
  tar -xJ -C "$tmp" -f "$tmp/ffmpeg.tar.xz"
  "$tmp"/ffmpeg-*/bin/ffmpeg -version >/dev/null
  mv "$tmp"/ffmpeg-*/bin/ffmpeg "$B/ffmpeg"
  rm -rf "$tmp"
fi

# JavaScript runtime for yt-dlp (YouTube's challenges)
if [ ! -x "$B/qjs" ]; then
  curl -fsSL --retry 10 --retry-all-errors --retry-delay 3 \
    "https://github.com/quickjs-ng/quickjs/releases/download/v$QJS_VER/qjs-linux-$ARCH" -o "$B/qjs.tmp"
  echo "$QJS_SHA  $B/qjs.tmp" | sha256sum -c -
  chmod +x "$B/qjs.tmp"
  mv "$B/qjs.tmp" "$B/qjs"
fi

# staticx refuses libraries with a built-in search path (Alpine's sqlite has one): bundle cleaned copies
LIBS="$(cd "$B" && pwd)/lib"
mkdir -p "$LIBS"
for so in $("$B/venv/bin/python" -c 'import sysconfig; d=sysconfig.get_config_var("DESTSHARED"); print(f"{d}/*.so" if d else "")'); do
  ldd "$so" 2>/dev/null || true
done | awk '$3 ~ "^/" {print $3}' | sort -u | while read -r lib; do
  if [ -n "$(patchelf --print-rpath "$lib")" ]; then
    cp -L "$lib" "$LIBS/"
    patchelf --remove-rpath "$LIBS/$(basename "$lib")"
  fi
done
export LD_LIBRARY_PATH="$LIBS"

"$B/venv/bin/pyinstaller" --onefile --noconfirm --name streamtube \
  --distpath "$B/dist" --workpath "$B/work" --specpath "$B" \
  --collect-all streamlink --collect-all streamlink_cli --collect-all yt_dlp --collect-all yt_dlp_ejs --collect-submodules attr \
  --add-binary "$(cd "$B" && pwd)/ffmpeg:." --add-binary "$(cd "$B" && pwd)/qjs:." app.py

"$B/venv/bin/staticx" "$B/dist/streamtube" "$B/streamtube-static"
chmod 755 "$B/streamtube-static"
mv -f "$B/streamtube-static" "dist/streamtube-linux-$ARCH"  # works even while the old one is running
ls -lh "dist/streamtube-linux-$ARCH"
