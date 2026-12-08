#!/usr/bin/env python3
"""
版本对齐：把参考版本（如独唱）的时间轴映射到目标版本（如合唱现场）上。

与 align_versions.py 相同的 CENS-chroma + DTW，但输出的是可复用的时间映射表，
用于把参考版的旋律音符搬到目标版时间轴。

用法:
  python3 version_map.py ref_mix.wav target_mix.wav --out map.json [--hop 2048]
"""
import argparse, json
import numpy as np
import librosa

NOTES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]

def cens(path, hop):
    y, sr = librosa.load(path, sr=22050, mono=True)
    return librosa.feature.chroma_cens(y=y, sr=sr, hop_length=hop, win_len_smooth=41), len(y) / sr

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("ref")
    ap.add_argument("target")
    ap.add_argument("--out", default="version_map.json")
    ap.add_argument("--hop", type=int, default=2048)
    args = ap.parse_args()

    Cref, dref = cens(args.ref, args.hop)
    Ctgt, dtgt = cens(args.target, args.hop)
    print(f"ref {dref:.1f}s ({Cref.shape[1]} 帧) | target {dtgt:.1f}s ({Ctgt.shape[1]} 帧)")

    best = None
    for shift in range(12):
        C2 = np.roll(Ctgt, shift, axis=0)
        D, wp = librosa.sequence.dtw(X=Cref, Y=C2, metric="cosine", subseq=True)
        cost = D[-1, :].min() / wp.shape[0]
        if best is None or cost < best[0]:
            best = (cost, shift, wp)
    cost, shift, wp = best
    print(f"最佳移调 +{shift} 半音（{NOTES[shift]}），归一化 DTW 代价 {cost:.4f}")

    # ref 帧 -> target 帧（同一 ref 帧取最后出现，保证单调）
    lut = np.full(Cref.shape[1], -1, dtype=int)
    for r, t in wp:
        lut[r] = t
    last = -1
    for i in range(len(lut)):
        if lut[i] == -1:
            lut[i] = last
        else:
            last = lut[i]

    # 以 10ms 采样成表，便于任意时间查询
    step = 0.01
    n = int(dref / step) + 1
    table = []
    for k in range(n):
        t_ref = k * step
        f = int(np.clip(round(t_ref * 22050 / args.hop), 0, len(lut) - 1))
        j = lut[f]
        if j < 0:
            table.append(None)
        else:
            table.append(round(j * args.hop / 22050, 3))

    json.dump({"ref": args.ref, "target": args.target,
               "transpose_semitones": int(shift), "dtw_cost": round(float(cost), 4),
               "ref_duration": round(dref, 2), "target_duration": round(dtgt, 2),
               "step": step, "map": table},
              open(args.out, "w"), ensure_ascii=False)
    print(f"映射表 {len(table)} 项 -> {args.out}")

if __name__ == "__main__":
    main()
