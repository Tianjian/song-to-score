#!/usr/bin/env python3
"""
单声部旋律提取：从干净的人声轨（例如独唱版本）得到音符序列。

用于「以独唱旋律为骨架」的多声部推断：独唱版本是单声部，音高与节奏比复音素材可靠得多。

用法:
  python3 extract_melody.py vocals.flac --out melody.json [--fmin 130 --fmax 900]
"""
import argparse, json, os
import numpy as np
import librosa

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("audio")
    ap.add_argument("--out", default="melody.json")
    ap.add_argument("--fmin", type=float, default=120)
    ap.add_argument("--fmax", type=float, default=900)
    ap.add_argument("--min-dur", type=float, default=0.10)
    ap.add_argument("--min-gap", type=float, default=0.06)
    args = ap.parse_args()

    y, sr = librosa.load(args.audio, sr=22050, mono=True)
    hop = 256
    f0, vflag, vprob = librosa.pyin(y, fmin=args.fmin, fmax=args.fmax, sr=sr,
                                    frame_length=2048, hop_length=hop)
    t = librosa.times_like(f0, sr=sr, hop_length=hop)
    midi = np.where(vflag & ~np.isnan(f0), 69 + 12 * np.log2(np.maximum(f0, 1e-6) / 440), np.nan)

    # 中值平滑（5 帧）
    sm = midi.copy()
    for i in range(len(midi)):
        w = midi[max(0, i - 2):i + 3]
        w = w[~np.isnan(w)]
        if len(w):
            sm[i] = np.median(w)

    # 切音符：音高稳定在 ±0.7 半音内
    notes = []
    cur = None
    for i, m in enumerate(sm):
        if np.isnan(m):
            if cur is not None:
                notes.append(cur); cur = None
            continue
        if cur is None:
            cur = {"start": float(t[i]), "end": float(t[i]), "pitch": float(m)}
        elif abs(m - cur["pitch"]) <= 0.7:
            cur["end"] = float(t[i])
        else:
            notes.append(cur)
            cur = {"start": float(t[i]), "end": float(t[i]), "pitch": float(m)}
    if cur is not None:
        notes.append(cur)

    # 合并同音近距离碎片 + 过滤短音
    merged = []
    for n in notes:
        if merged and abs(n["pitch"] - merged[-1]["pitch"]) < 0.6 and n["start"] - merged[-1]["end"] < args.min_gap:
            merged[-1]["end"] = n["end"]
        else:
            merged.append(dict(n))
    merged = [n for n in merged if n["end"] - n["start"] >= args.min_dur]

    out = [{"start": round(n["start"], 3), "end": round(n["end"], 3),
            "midi": int(round(n["pitch"])), "cents": round(float(n["pitch"] - round(n["pitch"])), 2)}
           for n in merged]

    json.dump({"audio": args.audio, "duration": round(len(y) / sr, 2),
               "fmin": args.fmin, "fmax": args.fmax,
               "notes": out}, open(args.out, "w"), indent=1, ensure_ascii=False)
    print(f"{len(out)} 个旋律音 -> {args.out}")

if __name__ == "__main__":
    main()
