#!/usr/bin/env python3
"""把带时间戳的音节（MFA 输出）贴到旋律音符上（单调 DP）。"""
import argparse, json

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("melody"); ap.add_argument("syllables")
    ap.add_argument("--out", default="melody_lyrics.json")
    args = ap.parse_args()
    mel = sorted(json.load(open(args.melody))["notes"], key=lambda n: n["start"])
    syl = sorted(json.load(open(args.syllables))["syllables"], key=lambda s: s["start"])
    ts = [s["start"] for s in syl]; tn = [n["start"] for n in mel]
    S, N = len(ts), len(tn)
    INF = 1e9
    dp = [[INF]*(N+1) for _ in range(S+1)]
    dp[0][0] = 0.0
    for i in range(S+1):
        for j in range(N+1):
            c = dp[i][j]
            if c >= INF: continue
            if i < S and j < N:
                v = c + abs(ts[i]-tn[j])
                if v < dp[i+1][j+1]: dp[i+1][j+1] = v
            if j < N:
                v = c + 0.05
                if v < dp[i][j+1]: dp[i][j+1] = v
            if i < S:
                v = c + 3.0
                if v < dp[i+1][j]: dp[i+1][j] = v
    i, j = S, N
    char_of = {}
    while i or j:
        if i and j and abs(dp[i][j]-(dp[i-1][j-1]+abs(ts[i-1]-tn[j-1]))) < 1e-6:
            char_of[round(tn[j-1],3)] = syl[i-1]["char"]; i, j = i-1, j-1
        elif j and abs(dp[i][j]-(dp[i][j-1]+0.05)) < 1e-6:
            j -= 1
        else:
            i -= 1
    out = [{**n, "char": char_of.get(round(n["start"],3))} for n in mel]
    json.dump({"source": args.melody, "syllables": args.syllables, "notes": out},
              open(args.out,"w"), indent=1, ensure_ascii=False)
    print(f"贴字 {sum(1 for n in out if n['char'])} / {len(out)} -> {args.out}")

if __name__ == "__main__":
    main()
