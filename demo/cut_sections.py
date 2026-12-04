#!/usr/bin/env python3
"""
按结构 JSON 把一首歌切成段落片段（样本精确、带淡入淡出）。

用法:
  python3 cut_sections.py song.wav structure.json --out work/clips [--min-bars 4]

输出:
  work/clips/seg_00_A.wav ...
  work/clips/manifest.json   # 每段的起止、小节数、和弦、文件
"""
import argparse, json, os, subprocess, sys

def run(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        sys.exit(f"ffmpeg failed: {' '.join(cmd)}\n{r.stderr[-600:]}")
    return r

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("audio")
    ap.add_argument("structure")
    ap.add_argument("--out", default="work/clips")
    ap.add_argument("--min-bars", type=float, default=2.0, help="短于该小节数的段落丢弃")
    args = ap.parse_args()

    st = json.load(open(args.structure, encoding="utf-8"))
    os.makedirs(args.out, exist_ok=True)
    bars = st["bars"]

    manifest = {"source": args.audio, "bpm": st["bpm_fit"], "key": st["key"], "clips": []}
    for i, sec in enumerate(st["sections"]):
        if sec.get("bars", 99) < args.min_bars:
            continue
        dur = round(sec["end"] - sec["start"], 3)
        name = f"seg_{i:02d}_{sec['label']}.wav"
        path = os.path.join(args.out, name)
        # -ss/-t 放在 -i 前 + 重编码 => 样本精确（-c copy 会按 mp3 帧对齐，短 10-20ms）
        fade_out = max(0.0, dur - 0.05)
        run(["ffmpeg", "-y", "-loglevel", "error",
             "-ss", f"{sec['start']:.3f}", "-t", f"{dur:.3f}", "-i", args.audio,
             "-af", f"afade=t=in:st=0:d=0.02,afade=t=out:st={fade_out:.3f}:d=0.05",
             "-c:a", "pcm_s24le", path])
        chords = [b["chord"] for b in bars
                  if b["start"] >= sec["start"] - 1e-6 and b["end"] <= sec["end"] + 1e-6]
        manifest["clips"].append({
            "file": name, "index": i, "label": sec["label"],
            "start": sec["start"], "end": sec["end"], "bars": sec.get("bars"),
            "snapped": sec.get("snapped"), "chords": chords})

    json.dump(manifest, open(os.path.join(args.out, "manifest.json"), "w", encoding="utf-8"),
              indent=2, ensure_ascii=False)
    for c in manifest["clips"]:
        print(f"{c['file']:20s} {c['bars']:5.1f} 小节  {c['start']:7.2f}-{c['end']:7.2f}s  "
              f"{' '.join(c['chords'][:8])}")

if __name__ == "__main__":
    main()
