#!/usr/bin/env bash
# 「AI 写 plan → 传统音源渲染 → 质检 → 交付」最小流水线
# 用法: ./hybrid_pipeline.sh [plan.json] [outdir]
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
PLAN="${1:-$HERE/song_plan.json}"
OUT="${2:-$HERE/out/hybrid}"
PY="$HERE/../.venv/bin/python"
[ -x "$PY" ] || PY=python3

export LD_LIBRARY_PATH="$HERE/localroot/usr/lib/x86_64-linux-gnu:$HERE/localroot/usr/lib:${LD_LIBRARY_PATH:-}"
export FLUIDSYNTH="${FLUIDSYNTH:-$HERE/localroot/usr/bin/fluidsynth}"
export SF2="${SF2:-$HERE/localroot/usr/share/sounds/sf2/FluidR3_GM.sf2}"
[ -x "$FLUIDSYNTH" ] || FLUIDSYNTH=fluidsynth

mkdir -p "$OUT"
echo "[1/4] plan -> 每轨 MIDI -> SoundFont 渲染 -> 混音"
"$PY" "$HERE/hybrid_render.py" "$PLAN" --out "$OUT" >/dev/null

echo "[2/4] 质检：静音段 / 综合响度 / 真峰值"
ffmpeg -hide_banner -nostats -i "$OUT/mix.wav" \
  -af "silencedetect=noise=-50dB:d=0.5,loudnorm=I=-14:TP=-1.5:LRA=11:print_format=json" \
  -f null - 2> "$OUT/qc_raw.log" || true
"$PY" - "$OUT" <<'PY'
import json, re, sys
out = sys.argv[1]
log = open(f"{out}/qc_raw.log", encoding="utf-8", errors="ignore").read()
m = re.search(r'\{\s*"input_i".*?\}', log, re.S)
ln = json.loads(m.group(0)) if m else {}
sil = log.count("silence_start")
qc = {"silence_segments": sil,
      "integrated_lufs": float(ln.get("input_i", 0) or 0),
      "true_peak_db": float(ln.get("input_tp", 0) or 0),
      "lra": float(ln.get("input_lra", 0) or 0)}
json.dump(qc, open(f"{out}/qc.json", "w"), indent=2)
print(json.dumps(qc, indent=2))
PY

echo "[3/4] 波形图（给人看）"
ffmpeg -y -loglevel error -i "$OUT/mix.wav" \
  -filter_complex "showwavespic=s=1400x260:colors=#ff8a3d" -frames:v 1 "$OUT/wave.png"

echo "[4/4] 交付编码（-14 LUFS 母带 / 24-bit wav + 256k mp3）"
ffmpeg -y -loglevel error -i "$OUT/mix.wav" \
  -af loudnorm=I=-14:TP=-1.5:LRA=11 -ar 48000 -c:a pcm_s24le "$OUT/deliver.wav"
ffmpeg -y -loglevel error -i "$OUT/deliver.wav" -c:a libmp3lame -b:a 256k "$OUT/deliver.mp3"
echo "完成：$OUT/deliver.wav  $OUT/deliver.mp3"
