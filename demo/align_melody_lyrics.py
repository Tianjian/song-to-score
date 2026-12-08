#!/usr/bin/env python3
"""
在「参考版本」自己的时间轴上，把歌词音节对齐到旋律音符（此时两者都来自同一录音，没有 DTW 误差）。

输出 melody_solo_lyrics.json：每个旋律音带 char 字段。之后再用 version_map 把音符（含字）搬到目标版。

用法:
  python3 align_melody_lyrics.py melody_solo.json solo_lyrics.json --out melody_solo_lyrics.json
"""
import argparse, json

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("melody")
    ap.add_argument("lyrics")
    ap.add_argument("--out", default="melody_solo_lyrics.json")
    ap.add_argument("--window", type=float, default=0.35, help="音节按行窗口外扩（秒）")
    args = ap.parse_args()

    mel = json.load(open(args.melody, encoding="utf-8"))["notes"]
    lyr = json.load(open(args.lyrics, encoding="utf-8"))

    syls = []
    for line in lyr["lines"]:
        if line.get("start") is None: continue
        chars = [c for c in line["text"] if c.strip()]
        if not chars: continue
        t0, t1 = line["start"], line["end"]
        if t1 <= t0: t1 = t0 + 0.3 * len(chars)
        for i, ch in enumerate(chars):
            syls.append((t0 + (i + 0.5) * (t1 - t0) / len(chars), ch))
    syls.sort()

    notes = sorted(mel, key=lambda n: n["start"])
    # 只保留落在歌词覆盖范围内的音
    lo, hi = syls[0][0] - 2.0, syls[-1][0] + 2.0
    notes = [n for n in notes if lo <= n["start"] <= hi]

    ts = [s[0] for s in syls]
    tn = [n["start"] for n in notes]
    S, N = len(ts), len(tn)
    INF = 1e9
    dp = [[INF] * (N + 1) for _ in range(S + 1)]
    dp[0][0] = 0.0
    for i in range(S + 1):
        for j in range(N + 1):
            cur = dp[i][j]
            if cur >= INF: continue
            if i < S and j < N:
                c = cur + abs(ts[i] - tn[j])
                if c < dp[i + 1][j + 1]: dp[i + 1][j + 1] = c
            if j < N:
                c = cur + 0.02
                if c < dp[i][j + 1]: dp[i][j + 1] = c
            if i < S:
                c = cur + 4.0
                if c < dp[i + 1][j]: dp[i + 1][j] = c

    i, j = S, N
    char_of = {}
    while i > 0 or j > 0:
        if i > 0 and j > 0 and abs(dp[i][j] - (dp[i-1][j-1] + abs(ts[i-1] - tn[j-1]))) < 1e-6:
            char_of[round(tn[j-1], 3)] = syls[i-1][1]
            i, j = i - 1, j - 1
        elif j > 0 and abs(dp[i][j] - (dp[i][j-1] + 0.02)) < 1e-6:
            j -= 1
        else:
            i -= 1

    out = []
    for n in notes:
        ch = char_of.get(round(n["start"], 3))
        out.append({**n, "char": ch})
    json.dump({"source": args.melody, "lyrics": args.lyrics,
               "syllables": len(syls), "matched": len(char_of), "notes": out},
              open(args.out, "w"), indent=1, ensure_ascii=False)
    matched = sum(1 for n in out if n["char"])
    print(f"音节 {len(syls)}，对齐上 {len(char_of)}，旋律音 {len(out)}（含字 {matched}）-> {args.out}")

if __name__ == "__main__":
    main()
