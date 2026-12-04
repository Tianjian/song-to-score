#!/usr/bin/env bash
# Agent 驱动的全自动配乐流水线（无 GUI / 无 root / 无实时音频设备）
# 用法: ./pipeline.sh [输出目录]
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
OUT="${1:-$HERE/out/pipeline}"
PY="$HERE/../.venv/bin/python"
[ -x "$PY" ] || PY=python3
export LD_LIBRARY_PATH="$HERE/localroot/usr/lib/x86_64-linux-gnu:$HERE/localroot/usr/lib:${LD_LIBRARY_PATH:-}"
SOX="$HERE/localroot/usr/bin/sox"
FLUID="$HERE/localroot/usr/bin/fluidsynth"
SF2="$HERE/localroot/usr/share/sounds/sf2/FluidR3_GM.sf2"
mkdir -p "$OUT"

echo "[1/5] 代码合成 + 混音 -> wav/mp3/mid/stems"
"$PY" "$HERE/make_music.py" --out "$OUT/track"

echo "[2/5] MIDI -> SoundFont 真实乐器渲染 (fluidsynth, 离线)"
"$FLUID" -ni -F "$OUT/track_gm.wav" -r 44100 -g 0.8 "$SF2" "$OUT/track.mid" >/dev/null

echo "[3/5] 响度标准化 (ffmpeg loudnorm -> -14 LUFS)"
ffmpeg -y -loglevel error -i "$OUT/track.wav" \
  -af loudnorm=I=-14:TP=-1.5:LRA=11 -ar 48000 -ac 2 "$OUT/track_norm.wav"
ffmpeg -y -loglevel error -i "$OUT/track_norm.wav" -codec:a libmp3lame -b:a 256k "$OUT/track_norm.mp3"

echo "[4/5] 片段裁剪/淡入淡出/变速 (sox)"
"$SOX" "$OUT/track_norm.wav" "$OUT/clip_8s.wav" trim 0 8 fade 0.2 0 0.8
"$SOX" "$OUT/clip_8s.wav" "$OUT/clip_8s_0.9x.wav" tempo 0.9

echo "[5/5] 写清单"
"$PY" - "$OUT" <<'PY'
import json, os, subprocess, sys
out = sys.argv[1]
files = []
for f in sorted(os.listdir(out)):
    p = os.path.join(out, f)
    if os.path.isfile(p) and f.rsplit(".",1)[-1] in {"wav","mp3","mid","json"}:
        dur = ""
        if f.endswith(("wav","mp3")):
            dur = subprocess.run(["ffprobe","-v","error","-show_entries","format=duration",
                                  "-of","default=nw=1:nk=1",p],capture_output=True,text=True).stdout.strip()
        files.append({"file": f, "bytes": os.path.getsize(p), "duration_sec": dur})
json.dump({"pipeline": "python->fluidsynth->ffmpeg->sox", "files": files}, open(os.path.join(out,"manifest.json"),"w"), indent=2, ensure_ascii=False)
print(open(os.path.join(out,"manifest.json")).read())
PY
