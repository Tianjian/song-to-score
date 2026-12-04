#!/usr/bin/env python3
"""
版本对齐：把「参考版（单人演唱）」的时间轴映射到「目标版（合唱）」上。

为什么不用 ASR 直接转写合唱：合唱是复音、混响重，Whisper 在合唱人声上基本失效
（本机实测：5 分钟只出 9 段、且有一段跨越 90 秒）。
但两个版本唱的是同一首歌 —— 用**音频相似度对齐（DTW on CENS chroma）**，
把参考版已有的歌词时间轴「搬」到目标版，既稳又不需要重新识别歌词。

用法:
  python3 align_versions.py ref.wav target.wav ref_lyrics.json \
      --out target_lyrics.json --lrc target.lrc
"""
import argparse, json, sys

import numpy as np
import librosa

NOTES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]

def cens(path, hop=2048):
    y, sr = librosa.load(path, sr=22050, mono=True)
    c = librosa.feature.chroma_cens(y=y, sr=sr, hop_length=hop, win_len_smooth=41)
    return c, sr, hop, len(y) / sr

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("ref")
    ap.add_argument("target")
    ap.add_argument("ref_lyrics", help="参考版的 lyrics.json（来自 align_lyrics.py）")
    ap.add_argument("--out", default="target_lyrics.json")
    ap.add_argument("--lrc", default="target.lrc")
    ap.add_argument("--hop", type=int, default=2048)
    args = ap.parse_args()

    Cref, sr, hop, dref = cens(args.ref, args.hop)
    Ctgt, _, _, dtgt = cens(args.target, args.hop)
    print(f"ref {dref:.1f}s ({Cref.shape[1]} 帧) | target {dtgt:.1f}s ({Ctgt.shape[1]} 帧)")

    # 先估计全局移调（合唱版常降调）
    best = None
    for shift in range(12):
        C2 = np.roll(Ctgt, shift, axis=0)
        D, wp = librosa.sequence.dtw(X=Cref, Y=C2, metric="cosine", subseq=True)
        cost = D[-1, :].min() / wp.shape[0]
        if best is None or cost < best[0]:
            best = (cost, shift, wp, D)
    cost, shift, wp, D = best
    print(f"最佳移调：+{shift} 半音（{NOTES[shift]}），归一化 DTW 代价 {cost:.4f}")

    # 路径：wp[:,0] = ref 帧，wp[:,1] = target 帧（subseq 时从 target 的某处开始）
    ref_idx, tgt_idx = wp[:, 0], wp[:, 1]
    # 同一 ref 帧可能对应多个 target 帧，取最后一条保证单调
    lut = np.full(Cref.shape[1], -1, dtype=int)
    for r, t in zip(ref_idx, tgt_idx):
        lut[r] = t
    # 前向填充
    last = -1
    for i in range(len(lut)):
        if lut[i] == -1:
            lut[i] = last
        else:
            last = lut[i]

    def map_time(t_sec):
        f = int(np.clip(round(t_sec * 22050 / hop), 0, len(lut) - 1))
        j = lut[f]
        if j < 0:
            j = lut[lut >= 0][0]
        return round(j * hop / 22050, 2)

    ly = json.load(open(args.ref_lyrics, encoding="utf-8"))
    lines = []
    for ln in ly["lines"]:
        if ln.get("start") is None:
            continue
        s = map_time(ln["start"]); e = map_time(ln["end"])
        if e <= s:
            e = s + 0.6
        lines.append({"section": ln["section"], "text": ln["text"],
                      "start": s, "end": e,
                      "ref_start": ln["start"], "ref_end": ln["end"]})

    sections = []
    for ln in lines:
        if not sections or sections[-1]["name"] != ln["section"]:
            sections.append({"name": ln["section"], "index": len(sections),
                             "start": ln["start"], "end": ln["end"], "lines": []})
        sections[-1]["lines"].append(ln["text"])
        sections[-1]["end"] = max(sections[-1]["end"], ln["end"])
    for i in range(len(sections) - 1):
        sections[i]["end"] = sections[i + 1]["start"]

    def ts(t):
        return "[%02d:%05.2f]" % (int(t // 60), t % 60)
    with open(args.lrc, "w", encoding="utf-8") as f:
        f.write("[ti:落叶归根（合唱版）]\n[ar:国家大剧院]\n[by:agent-dtw-aligned]\n")
        cur = None
        for ln in lines:
            if ln["section"] != cur:
                f.write(f"\n; {ln['section']}\n"); cur = ln["section"]
            f.write(f"{ts(ln['start'])}{ln['text']}\n")

    json.dump({"reference": args.ref, "target": args.target,
               "transpose_semitones": int(shift), "dtw_cost": round(float(cost), 4),
               "lines": lines, "sections": sections},
              open(args.out, "w", encoding="utf-8"), indent=2, ensure_ascii=False)

    print(f"\n映射示例：前 5 行")
    for ln in lines[:5]:
        print(f"  ref {ln['ref_start']:7.2f}s -> target {ln['start']:7.2f}s  {ln['text']}")
    print(f"\n{len(lines)} 行 -> {args.out} / {args.lrc}")

if __name__ == "__main__":
    main()
