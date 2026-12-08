#!/usr/bin/env python3
"""
准备 MFA 语料：把独唱人声按歌词行切成小段，每段配一个 .lab 文本文件。

MFA 输入约定：<corpus>/<utterance>.wav + <corpus>/<utterance>.lab（纯文本，UTF-8）

用法:
  python3 make_mfa_corpus.py vocals.flac lyrics.json --out work/mfa/corpus [--pad 0.05]
"""
import argparse, json, os
import numpy as np
import soundfile as sf

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("audio")
    ap.add_argument("lyrics")
    ap.add_argument("--out", default="mfa/corpus")
    ap.add_argument("--pad", type=float, default=0.05)
    ap.add_argument("--sr", type=int, default=16000)
    args = ap.parse_args()

    os.makedirs(args.out, exist_ok=True)
    x, sr = sf.read(args.audio, always_2d=True)
    x = x.mean(axis=1)
    if sr != args.sr:
        import librosa
        x = librosa.resample(x, orig_sr=sr, target_sr=args.sr)
        sr = args.sr

    lyr = json.load(open(args.lyrics, encoding="utf-8"))
    n = 0
    total = 0.0
    for i, line in enumerate(lyr["lines"]):
        if line.get("start") is None:
            continue
        text = "".join(c for c in line["text"] if c.strip())
        if not text:
            continue
        a = max(0.0, line["start"] - args.pad)
        b = min(len(x) / sr, line["end"] + args.pad)
        seg = x[int(a * sr):int(b * sr)]
        if len(seg) < int(0.3 * sr):
            continue
        name = f"line_{i:03d}"
        sf.write(os.path.join(args.out, name + ".wav"), seg, sr, subtype="PCM_16")
        with open(os.path.join(args.out, name + ".lab"), "w", encoding="utf-8") as f:
            f.write(text + "\n")
        n += 1
        total += len(seg) / sr

    print(f"{n} 段，共 {total:.1f}s -> {args.out}")

if __name__ == "__main__":
    main()
