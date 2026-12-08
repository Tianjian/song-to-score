#!/usr/bin/env python3
"""
声部存在性分析：只回答「某个时段哪些音域在发声」，不做分离、不分配音符。

对复音素材来说，频率切分/多音高分离在声部重叠时必然失败；
但「哪个音域有能量、大约几个声部」是可靠得多的证据，可以约束后续的乐理推断。

输出每小节：
  active: {S,A,T,B} 各音域显著峰的帧占比（0–1）
  voices: 每帧显著峰数的中位数
  top/bottom: 最高/最低显著音

用法:
  python3 voice_activity.py vocals.flac --out activity.json --bpm 58.483 --bars 71
"""
import argparse, json
import numpy as np
import librosa
import sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from choir_parts import salience_map

# 音域按“声部中心音”划分，互不重叠；用于把显著峰归给声部（只表示存在，不做分离）
def part_of(midi):
    if midi <= 50: return "B"
    if midi <= 59: return "T"
    if midi <= 67: return "A"
    return "S"

PARTS = ["S", "A", "T", "B"]

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("audio")
    ap.add_argument("--out", default="activity.json")
    ap.add_argument("--bpm", type=float, default=58.483)
    ap.add_argument("--bars", type=int, default=71)
    ap.add_argument("--thresh", type=float, default=0.45)
    args = ap.parse_args()

    y, sr = librosa.load(args.audio, sr=22050, mono=True)
    hop = 1024
    midis, sal = salience_map(y, sr, n_fft=8192, hop=hop)
    frame_t = np.arange(sal.shape[1]) * hop / sr
    bar_dur = 4 * 60 / args.bpm

    # 逐帧取互不重叠的显著峰，再按音域归给声部
    rms = librosa.feature.rms(y=y, frame_length=2048, hop_length=hop)[0]
    gate = rms > max(1e-5, 0.08 * np.percentile(rms, 95))
    n_frames = sal.shape[1]
    active = {p: np.zeros(n_frames, dtype=bool) for p in PARTS}
    for t in range(n_frames):
        if not gate[t]:
            continue
        col = sal[:, t]
        chosen = []
        for i in np.argsort(col)[::-1]:
            if col[i] < args.thresh:
                break
            if all(abs(midis[i] - midis[j]) >= 3 for j in chosen):
                chosen.append(i)
            if len(chosen) >= 5:
                break
        for j in chosen:
            active[part_of(int(midis[j]))][t] = True
    voices = np.array([sum(1 for p in PARTS if active[p][i]) for i in range(n_frames)])

    bars = []
    for b in range(args.bars):
        t0, t1 = b * bar_dur, (b + 1) * bar_dur
        m = (frame_t >= t0) & (frame_t < t1)
        if not m.any():
            continue
        rec = {"bar": b, "start": round(t0, 2), "end": round(t1, 2)}
        for p in PARTS:
            rec.setdefault("active", {})[p] = round(float(active[p][m].mean()), 2)
        rec["voices"] = int(np.median(voices[m]))
        rec["gate"] = round(float(gate[m].mean()), 2)
        sub = sal[:, m]
        top = int(midis[int(np.argmax(sub.max(axis=1)))])
        rec["top_midi"] = top
        bars.append(rec)

    json.dump({"audio": args.audio, "bpm": args.bpm, "bar_dur": round(bar_dur, 3),
               "bars": bars}, open(args.out, "w"), indent=1, ensure_ascii=False)

    print(f"{len(bars)} 小节 -> {args.out}")
    for r in bars[:12]:
        a = r["active"]
        print(f"  bar {r['bar']:2d} voices={r['voices']} S={a['S']:.2f} A={a['A']:.2f} "
              f"T={a['T']:.2f} B={a['B']:.2f} top={r['top_midi']}")

if __name__ == "__main__":
    main()
