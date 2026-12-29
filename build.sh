#!/bin/sh
set -eu
cd "$(dirname "$0")"
ARCH=$(uname -m)
FF_VER=7.0.2
QJS_VER=0.19.0
case "$ARCH" in
  x86_64) FF=amd64; FF_SHA=abda8d77ce8309141f83ab8edf0596834087c52467f6badf376a6a2a4c87cf67
    QJS_SHA=a3ccc5e977de30b9441a9100fa07479f2e307330d9df6cd62dec0ea7e14393cb ;;
  aarch64) FF=arm64; FF_SHA=f4149bb2b0784e30e99bdda85471c9b5930d3402014e934a5098b41d0f7201b1
    QJS_SHA=c2169b136a273bd2663285eced4f6a192ed2d1786bc29e3e24b723dbd4ddbf12 ;;
  *) echo "unsupported architecture: $ARCH" >&2; exit 1 ;;
esac
B=${BUILD_DIR:-build}
mkdir -p "$B" dist

[ -d "$B/venv" ] || python3 -m venv "$B/venv"
"$B/venv/bin/pip" install -q -U pip==26.3 pyinstaller==6.22.3 staticx==0.14.2 patchelf==0.19.3.0 \
  streamlink==8.6.3 yt-dlp==2026.12.12 yt-dlp-ejs==0.9.0 certifi==2026.10.23
PATH="$(cd "$B" && pwd)/venv/bin:$PATH"
export PATH

if [ ! -x "$B/ffmpeg" ]; then
  tmp=$(mktemp -d "$B/ffmpeg.XXXXXX")
  curl -fsSL --retry 10 --retry-all-errors --retry-delay 3 \
    "https://johnvansickle.com/ffmpeg/releases/ffmpeg-$FF_VER-$FF-static.tar.xz" -o "$tmp/ffmpeg.tar.xz"
  echo "$FF_SHA  $tmp/ffmpeg.tar.xz" | sha256sum -c -
  tar -xJ -C "$tmp" -f "$tmp/ffmpeg.tar.xz"
  "$tmp"/ffmpeg-*/ffmpeg -version >/dev/null
  mv "$tmp"/ffmpeg-*/ffmpeg "$B/ffmpeg"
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
  --collect-all streamlink --collect-all streamlink_cli --collect-all yt_dlp --collect-all yt_dlp_ejs \
  --add-binary "$(cd "$B" && pwd)/ffmpeg:." --add-binary "$(cd "$B" && pwd)/qjs:." app.py

"$B/venv/bin/staticx" "$B/dist/streamtube" "$B/streamtube-static"
chmod 755 "$B/streamtube-static"
mv -f "$B/streamtube-static" "dist/streamtube-linux-$ARCH"  # works even while the old one is running
ls -lh "dist/streamtube-linux-$ARCH"
