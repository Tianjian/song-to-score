#!/usr/bin/env python3
"""
把「已知歌词文本」对齐到 whisper 转写（字符级单调对齐），输出 LRC + 结构化 JSON。

为什么不用 whisper 的整段文本：唱歌转写会错字、且常把两行并成一段，
但**每个字的发音时间**大体可信。所以：
  1. 把 whisper 的 word 时间展开成「字符 -> 时间」流
  2. 官方歌词也拆成字符流
  3. 做一次全局单调对齐（Needleman-Wunsch），把歌词每个字映射到时间
  4. 每行的起止 = 该行首字/末字的时间

用法:
  python3 align_lyrics.py lyrics.txt whisper.json --out lyrics.json --lrc lyrics.lrc
"""
import argparse, json, re, sys

CJK = re.compile(r"[\u4e00-\u9fff]")

def norm_chars(s):
    return [c for c in s if CJK.match(c)]

def load_whisper(path):
    d = json.load(open(path, encoding="utf-8"))
    chars = []   # [(char, start, end)]
    for seg in d["segments"]:
        words = seg.get("words") or []
        if not words:
            cs = norm_chars(seg["text"])
            if not cs:
                continue
            step = (seg["end"] - seg["start"]) / max(len(cs), 1)
            for k, c in enumerate(cs):
                chars.append((c, seg["start"] + k * step, seg["start"] + (k + 1) * step))
            continue
        for w in words:
            cs = norm_chars(w["text"])
            if not cs:
                continue
            step = max(w["end"] - w["start"], 1e-3) / len(cs)
            for k, c in enumerate(cs):
                chars.append((c, w["start"] + k * step, w["start"] + (k + 1) * step))
    return d, chars

def parse_lyrics(path):
    lines, section = [], "?"
    for raw in open(path, encoding="utf-8"):
        s = raw.strip()
        if not s:
            continue
        m = re.match(r"^\[(.+)\]$", s)
        if m:
            section = m.group(1)
            continue
        lines.append({"section": section, "text": s, "chars": norm_chars(s)})
    return lines

def align(L, W, sub=1.0, gap=0.55):
    n, m = len(L), len(W)
    dp = [[0.0] * (m + 1) for _ in range(n + 1)]
    bt = [[None] * (m + 1) for _ in range(n + 1)]
    for i in range(1, n + 1):
        dp[i][0] = dp[i - 1][0] + gap; bt[i][0] = (i - 1, 0, "gapL")
    for j in range(1, m + 1):
        dp[0][j] = dp[0][j - 1] + gap; bt[0][j] = (0, j - 1, "gapW")
    for i in range(1, n + 1):
        Li = L[i - 1]
        for j in range(1, m + 1):
            c = 0.0 if Li == W[j - 1] else sub
            best = (dp[i - 1][j - 1] + c, (i - 1, j - 1, "diag"))
            v = dp[i - 1][j] + gap
            if v < best[0]:
                best = (v, (i - 1, j, "gapL"))
            v = dp[i][j - 1] + gap
            if v < best[0]:
                best = (v, (i, j - 1, "gapW"))
            dp[i][j] = best[0]; bt[i][j] = best[1]
    mapping = [-1] * n
    i, j = n, m
    while i > 0 or j > 0:
        pi, pj, op = bt[i][j]
        if op == "diag":
            mapping[i - 1] = j - 1
        i, j = pi, pj
    return mapping, dp[n][m]

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("lyrics")
    ap.add_argument("whisper")
    ap.add_argument("--out", default="lyrics.json")
    ap.add_argument("--lrc", default="lyrics.lrc")
    args = ap.parse_args()

    wh, wchars = load_whisper(args.whisper)
    lines = parse_lyrics(args.lyrics)

    L = [c for ln in lines for c in ln["chars"]]
    W = [c for c, _, _ in wchars]
    mapping, cost = align(L, W)
    print(f"whisper {len(W)} 字 / 歌词 {len(L)} 字，对齐代价 {cost:.1f}（越接近 0 越好）")

    idx = 0
    for ln in lines:
        times = []
        for _ in ln["chars"]:
            j = mapping[idx]
            if j >= 0:
                times.append((wchars[j][1], wchars[j][2]))
            idx += 1
        if times:
            ln["start"] = round(min(t[0] for t in times), 2)
            ln["end"] = round(max(t[1] for t in times), 2)
        else:
            ln["start"] = ln["end"] = None

    for i, ln in enumerate(lines):
        if ln["start"] is None:
            prev = next((l for l in reversed(lines[:i]) if l["start"]), None)
            nxt = next((l for l in lines[i + 1:] if l["start"]), None)
            if prev and nxt:
                ln["start"] = prev["end"]; ln["end"] = nxt["start"]
            elif prev:
                ln["start"], ln["end"] = prev["end"], prev["end"] + 3.0

    # 段落按「出现顺序」聚，不按名字（副歌会出现多次）
    sections = []
    for ln in lines:
        if not sections or sections[-1]["name"] != ln["section"]:
            sections.append({"name": ln["section"], "start": ln["start"],
                             "lines_end": ln["end"], "lines": []})
        sections[-1]["lines"].append({"text": ln["text"], "start": ln["start"], "end": ln["end"]})
        sections[-1]["lines_end"] = max(sections[-1]["lines_end"], ln["end"])
    for i, sec in enumerate(sections):
        sec["end"] = sections[i + 1]["start"] if i + 1 < len(sections) else sec["lines_end"]
        sec["index"] = i
        sec["duration"] = round(sec["end"] - sec["start"], 2)
        sec["vocal_span"] = round(sec["lines_end"] - sec["start"], 2)

    def ts(t):
        return "[%02d:%05.2f]" % (int(t // 60), t % 60)
    with open(args.lrc, "w", encoding="utf-8") as f:
        f.write("[ti:落叶归根]\n[ar:王力宏]\n[by:agent-aligned]\n")
        cur = None
        for ln in lines:
            if ln["section"] != cur:
                f.write(f"\n; {ln['section']}\n"); cur = ln["section"]
            f.write(f"{ts(ln['start'])}{ln['text']}\n")

    out = {"audio": wh.get("audio"), "lines": lines, "sections": sections,
           "stats": {"whisper_chars": len(W), "lyric_chars": len(L),
                     "cost": round(cost, 1),
                     "avg_line_sec": round(sum(l["end"] - l["start"] for l in lines) / len(lines), 2)}}
    json.dump(out, open(args.out, "w", encoding="utf-8"), indent=2, ensure_ascii=False)

    for s in sections:
        print(f"\n[{s['index']:02d} {s['name']}] {s['start']:6.2f}-{s['end']:6.2f}s "
              f"（{s['duration']:5.1f}s，人声到 {s['lines_end']:.2f}）")
        for ln in s["lines"]:
            print(f"   {ln['start']:6.2f}  {ln['text']}")
    print(f"\n-> {args.out} / {args.lrc}")

if __name__ == "__main__":
    main()
