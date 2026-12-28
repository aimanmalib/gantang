#!/usr/bin/env bash
# Checks or renders video/index.html on another machine, never on the server that answers the questions.
#   FAR="<command that runs a folder elsewhere>" bash video/render.sh check|render <folder for the result>
# The worker needs node and the libraries of Chromium; ffmpeg comes from npm when it has none.
set -euo pipefail
: "${FAR:?set FAR to the command that runs a folder on another machine}"
here="$(cd "$(dirname "$0")" && pwd)"
what="$1" out="$2"
box="$(mktemp -d)"
trap 'rm -rf "$box"' EXIT
mkdir -p "$box/work/suara"
cp "$here/index.html" "$here/hyperframes.json" "$box/"
cp -r "$here/assets" "$box/"
cp "$here"/work/suara/*.mp3 "$box/work/suara/"
cat > "$box/job.sh" <<'JOB'
set -euo pipefail
export HYPERFRAMES_NO_TELEMETRY=1 HOME="$(mktemp -d)"
export npm_config_cache="$HOME/npm"
if ! ffmpeg -version >/dev/null 2>&1 || ! ffprobe -version >/dev/null 2>&1; then
  (cd "$HOME" && npm init -y >/dev/null && npm i ffmpeg-static@5 ffprobe-static@3 >/dev/null 2>&1)
  mkdir "$HOME/bin"
  ln -s "$(cd "$HOME" && node -p 'require("ffmpeg-static")')" "$HOME/bin/ffmpeg"
  ln -s "$(cd "$HOME" && node -p 'require("ffprobe-static").path')" "$HOME/bin/ffprobe"
  export PATH="$HOME/bin:$PATH"
fi
hf="npx --yes hyperframes@0.9.52"
$hf browser ensure >/dev/null
if [ "$1" = check ]; then
  $hf check --json > "$KELUAR/check.json"
else
  $hf render --output "$KELUAR/raw.mp4" --crf 18 > "$KELUAR/log" 2>&1 || { tail -20 "$KELUAR/log"; exit 1; }
  tail -5 "$KELUAR/log"
fi
JOB
$FAR --dari "$box" --ke "$out" -- "bash job.sh $what"
