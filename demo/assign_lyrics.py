#!/usr/bin/env python3
"""
把歌词按「拍」分配到音符上（修复吐字不清/各声部文本不一致）。

问题：直接按音符分字，会让不同声部的音节错位，且一个字被拆到多个短音符上。
做法：先按歌词行的时间窗，把每个字均分到「拍」；再让每个音符唱它所在拍的那个字。
这样四个声部在同一个拍上唱同一个字，吐字自然对齐；连续同字的音符用延音（同一元音）。

用法:
  python3 assign_lyrics.py score_notes.json lyrics.json --out score_notes_lyric.json --bpm 58.5
"""
import argparse, json, re

CJK = re.compile(r"[\u4e00-\u9fffA-Za-z]")

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("notes_json")
    ap.add_argument("lyrics_json")
    ap.add_argument("--out", default="score_notes_lyric.json")
    ap.add_argument("--bpm", type=float, default=58.5)
    args = ap.parse_args()

    data = json.load(open(args.notes_json, encoding="utf-8"))
    lyr = json.load(open(args.lyrics_json, encoding="utf-8"))
    beat_sec = 60 / args.bpm

    # 拍 -> 字
    beat_map = {}
    for line in lyr["lines"]:
        if line.get("start") is None:
            continue
        chars = [c for c in line["text"] if CJK.match(c)]
        if not chars:
            continue
        b0 = int(line["start"] / beat_sec)
        b1 = max(b0 + 1, int(line["end"] / beat_sec))
        n = b1 - b0
        for i, ch in enumerate(chars):
            b = b0 + int(i * n / len(chars))
            beat_map.setdefault(b, ch)

    out_notes = []
    stats = {"with_lyric": 0, "fallback": 0}
    for n in data["notes"]:
        b = int(n["start_q"])
        ch = beat_map.get(b)
        if ch is None:
            # 允许跨拍：向前找最近的一个字（延音）
            for k in range(1, 4):
                ch = beat_map.get(b - k)
                if ch:
                    break
        if ch is None:
            ch = "a"
            stats["fallback"] += 1
        else:
            stats["with_lyric"] += 1
        out_notes.append({**n, "lyric": ch})

    json.dump({"bpm": data["bpm"], "bars": data["bars"], "notes": out_notes},
              open(args.out, "w", encoding="utf-8"), indent=1, ensure_ascii=False)
    print(f"分配完成：{stats['with_lyric']} 个音有字，{stats['fallback']} 个用 'a' -> {args.out}")
    # 抽样
    for n in out_notes[40:48]:
        print(" ", n["part"], round(n["start_q"], 2), n["lyric"])

if __name__ == "__main__":
    main()
