# Builds dist\streamtube-windows-x86_64.exe (portable, single file). Nothing is installed system-wide.
$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"
Set-Location $PSScriptRoot
$PY_VER = "3.14.11"
$PY_SHA = "8a4fa1ea5416120d30b6488ac4757cd0ccca3f132e3b7da22d696ccad30090ae"
$FF_VER = "9.1"
$FF_SHA = "b9bbbb3acece000cbeec994f856649354e52c773807841e78908374b24d658fd"
$QJS_VER = "0.19.0"
$QJS_SHA = "b1315b129faab4fd7fa466946289f33446917476e86cbb5ad523124318e6628c"
$B = if ($env:BUILD_DIR) { $env:BUILD_DIR } else { "build-win" }
New-Item -ItemType Directory -Force $B, dist | Out-Null
$B = (Resolve-Path $B).Path

function Fetch($url, $out, $sha) {
    Invoke-WebRequest $url -OutFile $out
    $got = (Get-FileHash $out -Algorithm SHA256).Hash.ToLower()
    if ($got -ne $sha) { throw "checksum mismatch for ${url}: $got" }
}

if (-not (Test-Path "$B\python\tools\python.exe")) {
    Fetch "https://api.nuget.org/v3-flatcontainer/python/$PY_VER/python.$PY_VER.nupkg" "$B\python.zip" $PY_SHA
    Expand-Archive "$B\python.zip" "$B\python" -Force
}
if (-not (Test-Path "$B\venv\Scripts\python.exe")) { & "$B\python\tools\python.exe" -m venv "$B\venv" }
$py = "$B\venv\Scripts\python.exe"
& $py -m pip install -q -U pip==26.3 pyinstaller==6.22.3 `
    streamlink==8.7.0 yt-dlp==2026.12.12 yt-dlp-ejs==0.9.0 certifi==2026.10.23
if ($LASTEXITCODE) { throw "pip failed" }

if (-not (Test-Path "$B\ffmpeg.exe")) {
    Fetch "https://github.com/GyanD/codexffmpeg/releases/download/$FF_VER/ffmpeg-$FF_VER-essentials_build.zip" "$B\ffmpeg.zip" $FF_SHA
    Expand-Archive "$B\ffmpeg.zip" "$B\ffmpeg-x" -Force
    Copy-Item "$B\ffmpeg-x\ffmpeg-$FF_VER-essentials_build\bin\ffmpeg.exe" "$B\ffmpeg.exe"
    Remove-Item -Recurse "$B\ffmpeg-x", "$B\ffmpeg.zip"
    & "$B\ffmpeg.exe" -version | Out-Null
}

# JavaScript runtime for yt-dlp (YouTube's challenges)
if (-not (Test-Path "$B\qjs.exe")) {
    Fetch "https://github.com/quickjs-ng/quickjs/releases/download/v$QJS_VER/qjs-windows-x86_64.exe" "$B\qjs.tmp" $QJS_SHA
    Move-Item "$B\qjs.tmp" "$B\qjs.exe"
}

& "$B\venv\Scripts\pyinstaller.exe" --onefile --noconfirm --name streamtube `
    --distpath "$B\dist" --workpath "$B\work" --specpath $B `
    --collect-all streamlink --collect-all streamlink_cli --collect-all yt_dlp --collect-all yt_dlp_ejs --collect-submodules attr `
    --add-binary "$B\ffmpeg.exe;." --add-binary "$B\qjs.exe;." app.py
if ($LASTEXITCODE) { throw "pyinstaller failed" }
Copy-Item "$B\dist\streamtube.exe" "dist\streamtube-windows-x86_64.exe" -Force
Get-Item "dist\streamtube-windows-x86_64.exe" | Select-Object Name, Length
