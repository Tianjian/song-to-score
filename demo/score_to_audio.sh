#!/usr/bin/env bash
# 谱面（MusicXML + 同名 MIDI）→ 合唱 + 钢琴音频
# 用法: ./score_to_audio.sh score.musicxml [outdir]
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
PY="$HERE/../.venv-audio/bin/python"
[ -x "$PY" ] || PY=python3
MS_APP="${MS_APP:-$HERE/tools/squashfs-root/AppRun}"
[ -x "$MS_APP" ] || { echo "缺少 MuseScore：$MS_APP（见 toolchain.md §5.5 安装）" >&2; exit 2; }
"$PY" "$HERE/score_to_audio.py" "$1" --out "${2:-$HERE/out/score_audio}" --ms-app "$MS_APP"
