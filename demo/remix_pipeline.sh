#!/usr/bin/env bash
# 音频二创流水线：获取 → 分离 → 结构/切割 → 重新编配 → 母带
#
# 用法:
#   ./remix_pipeline.sh [输入音频] [工作目录]
#   ./remix_pipeline.sh samples/persephone.mp3 work/remix
#
# 前置（只装一次）：
#   ./setup_localroot.sh                      # sox/fluidsynth/SF2 到本地前缀
#   .venv-audio/bin/pip install demucs librosa soundfile   # 分离 + 分析
#   .venv/bin/pip install mido numpy soundfile pedalboard  # 编排 + 混音
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
SONG="${1:-$HERE/samples/persephone.mp3}"
WORK="${2:-$HERE/work/remix}"
PYA="$HERE/../.venv-audio/bin/python"
PY="$HERE/../.venv/bin/python"
export LD_LIBRARY_PATH="$HERE/localroot/usr/lib/x86_64-linux-gnu:$HERE/localroot/usr/lib:${LD_LIBRARY_PATH:-}"
export FLUIDSYNTH="${FLUIDSYNTH:-$HERE/localroot/usr/bin/fluidsynth}"
export SF2="${SF2:-$HERE/localroot/usr/share/sounds/sf2/FluidR3_GM.sf2}"
[ -x "$FLUIDSYNTH" ] || FLUIDSYNTH=fluidsynth
mkdir -p "$WORK"

echo "[1/6] 统一到 44.1k wav（避免 mp3 解码器 20–40ms 偏移）"
ffmpeg -y -loglevel error -i "$SONG" -ar 44100 -ac 2 -c:a pcm_s24le "$WORK/song.wav"

echo "[2/6] 人声/伴奏分离（demucs htdemucs；CPU 上 4 分钟歌约 4 分钟）"
if [ ! -f "$WORK/stems/drums.wav" ]; then
  "$PYA" -m demucs -n htdemucs -j 4 -o "$WORK/sep" "$WORK/song.wav" >/dev/null 2>&1
  mkdir -p "$WORK/stems"
  cp "$WORK/sep/htdemucs/song/"*.wav "$WORK/stems/"
fi
ls -1 "$WORK/stems"

echo "[3/6] 结构分析（BPM / 拍点 / 小节 / 段落 / 和弦）"
"$PYA" "$HERE/analyze_structure.py" "$WORK/song.wav" --json "$WORK/structure.json"

echo "[4/6] 按段落切割"
"$PYA" "$HERE/cut_sections.py" "$WORK/song.wav" "$WORK/structure.json" --out "$WORK/clips"

echo "[5/6] 重新编配：取最长段落，用其和弦重写 bass/pad/arp，保留原鼓轨"
"$PYA" - "$WORK" <<'PY'
import json, sys, os
work = sys.argv[1]
man = json.load(open(f"{work}/clips/manifest.json"))
st = json.load(open(f"{work}/structure.json"))
clip = max(man["clips"], key=lambda c: c["bars"] or 0)
chords = clip["chords"] or ["Am"]
# 不足 2 小节的和弦序列用循环补齐，交给 rearrange 按 bars 循环
json.dump({"clip": clip, "bpm": st["bpm_fit"], "chords": chords, "bars": clip["bars"]},
          open(f"{work}/rearrange_args.json", "w"), ensure_ascii=False)
print(f"  选中 {clip['file']}  {clip['bars']} 小节  {clip['chords'][:8]}")
PY
ARGS="$WORK/rearrange_args.json"
"$PYA" - "$ARGS" "$WORK/args.env" <<'PY'
import json, sys
d = json.load(open(sys.argv[1]))
with open(sys.argv[2], "w") as f:
    f.write('BPM=%s\nBARS=%d\nCHORDS="%s"\n' % (d["bpm"], int(round(d["bars"])),
                                                ",".join(d["chords"][:8])))
PY
# shellcheck disable=SC1090
source "$WORK/args.env"
echo "  bpm=$BPM bars=$BARS chords=$CHORDS"

# rearranged 以 48k 渲染；把原鼓轨也统一到 48k 再混
ffmpeg -y -loglevel error -i "$WORK/stems/drums.wav" -ar 48000 "$WORK/drums48.wav"
"$PY" "$HERE/rearrange.py" --bpm "$BPM" --bars "$BARS" --chords "$CHORDS" \
  --keep "$WORK/drums48.wav" --keep-gain -2 --out "$WORK/rearranged"

echo "[6/6] 质检 + 交付"
ffmpeg -y -loglevel error -i "$WORK/rearranged/rearranged.wav" \
  -af loudnorm=I=-14:TP=-1.5:LRA=11 -ar 48000 -c:a pcm_s24le "$WORK/deliver.wav"
ffmpeg -y -loglevel error -i "$WORK/deliver.wav" -c:a libmp3lame -b:a 256k "$WORK/deliver.mp3"
ffmpeg -hide_banner -nostats -i "$WORK/deliver.wav" \
  -af "silencedetect=noise=-50dB:d=0.5,loudnorm=I=-14:TP=-1.5:LRA=11:print_format=json" \
  -f null - 2> "$WORK/qc.log" || true
"$PYA" - "$WORK" <<'PY'
import json, re, sys
work = sys.argv[1]
log = open(f"{work}/qc.log", encoding="utf-8", errors="ignore").read()
m = re.search(r'\{\s*"input_i".*?\}', log, re.S)
d = json.loads(m.group(0)) if m else {}
qc = {"silence_segments": log.count("silence_start"),
      "integrated_lufs": float(d.get("input_i", 0) or 0),
      "true_peak_db": float(d.get("input_tp", 0) or 0),
      "lra": float(d.get("input_lra", 0) or 0)}
json.dump(qc, open(f"{work}/qc.json", "w"), indent=2)
print(json.dumps(qc, indent=2))
PY
echo "完成：$WORK/deliver.wav / $WORK/deliver.mp3"
