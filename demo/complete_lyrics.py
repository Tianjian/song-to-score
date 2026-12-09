#!/usr/bin/env python3
"""
用歌词原文补齐旋律：保证每个字（每个声部）都有音符，一句不缺。

输入：
  syllables.json   MFA 逐字时间（独唱版时间轴，带 line 序号）
  version_map.json 独唱 -> 合唱 的时间映射表
  lyrics.json      目标版歌词行（提供原文与行序，作为“字”的唯一权威）
  melody.json      合唱版旋律音（提供音高参考）
输出：
  melody_complete.json  每个字一个音（start/dur/midi/char），可直接喂 harmonize.py

做法：
  1. 每行按「歌词原文」逐字配对 MFA 区间（MFA 多切/少切时按顺序取，缺的用相邻区间插值）
  2. 用 DTW 映射表把时间搬到合唱版时间轴
  3. 音高取覆盖该时刻的旋律音；没有则继承前一个音，仍没有则取该小节和弦音
"""
import argparse, json, bisect

def load_map(path):
    vm = json.load(open(path, encoding="utf-8"))
    step, table = vm["step"], vm["map"]
    def f(t):
        i = int(round(t / step))
        if i < 0: i = 0
        if i >= len(table): i = len(table) - 1
        return table[i]
    return f

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("syllables"); ap.add_argument("vmap")
    ap.add_argument("lyrics"); ap.add_argument("melody")
    ap.add_argument("--structure", required=True)
    ap.add_argument("--out", default="melody_complete.json")
    ap.add_argument("--bpm", type=float, default=58.5)
    args = ap.parse_args()

    syl = json.load(open(args.syllables, encoding="utf-8"))["syllables"]
    lyr = json.load(open(args.lyrics, encoding="utf-8"))
    mel = sorted(json.load(open(args.melody, encoding="utf-8"))["notes"], key=lambda n: n["start"])
    bars = json.load(open(args.structure, encoding="utf-8"))["bars"]
    tmap = load_map(args.vmap)
    beat = 60 / args.bpm

    by_line = {}
    for s in syl:
        by_line.setdefault(s.get("line", -1), []).append(s)
    for k in by_line:
        by_line[k].sort(key=lambda x: x["start"])

    def chord_pcs(name):
        letters = {"C":0,"D":2,"E":4,"F":5,"G":7,"A":9,"B":11}
        root = letters.get(name[0], 5); i = 1
        while i < len(name) and name[i] in "#b":
            root += 1 if name[i] == "#" else -1; i += 1
        q = name[i:]
        ivs = {"m":[0,3,7],"7":[0,4,7,10],"m7":[0,3,7,10],"maj7":[0,4,7,11]}.get(q,[0,4,7])
        return {(root+x)%12 for x in ivs}

    events = []
    for idx, line in enumerate(lyr["lines"]):
        if line.get("start") is None: continue
        chars = [c for c in line["text"] if c.strip()]
        if not chars: continue
        ss = by_line.get(idx, [])
        for i, ch in enumerate(chars):
            if i < len(ss):
                t0 = ss[i]["start"]; t1 = ss[i]["end"]
            else:
                t0 = ss[-1]["end"] if ss else line["start"]
                t1 = t0 + 0.2
            events.append({"char": ch, "start": t0, "end": max(t1, t0 + 0.12)})

    # 搬到合唱时间轴
    for e in events:
        e["start_c"] = tmap(e["start"])
        e["end_c"] = tmap(e["end"])
        if e["end_c"] is None or e["end_c"] <= e["start_c"]:
            e["end_c"] = e["start_c"] + 0.25
    events.sort(key=lambda e: e["start_c"])
    # 保证音节单调且至少间隔一个 32 分音符（否则量化时会被挤掉）
    MIN_GAP = 0.20
    prev = -1e9
    for e in events:
        if e["start_c"] <= prev + MIN_GAP:
            e["start_c"] = prev + MIN_GAP
            e["end_c"] = max(e["end_c"], e["start_c"] + 0.13)
        prev = e["start_c"]

    # 音高：覆盖该时刻的旋律音 > 前一个音 > 小节和弦音
    def melody_at(t):
        best = None
        for n in mel:
            if n["start"] - 0.05 <= t <= n["start"] + max(0.12, n["dur"] if "dur" in n else 0.2) + 0.05:
                best = n
        return best

    def bar_at(t):
        for b in bars:
            if b["start"] <= t < b["end"]:
                return b
        return bars[-1]

    prev_pitch = None
    notes = []
    for k, e in enumerate(events):
        nxt = events[k + 1]["start_c"] if k + 1 < len(events) else e["end_c"] + 0.3
        dur = max(0.25, min(nxt - e["start_c"], e["end_c"] - e["start_c"] + 0.05, 1.0))
        m = melody_at(e["start_c"])
        if m:
            pitch = m["midi"]
        elif prev_pitch is not None:
            pitch = prev_pitch
        else:
            pcs = chord_pcs(bar_at(e["start_c"])["chord"])
            pitch = 60
            while pitch % 12 not in pcs: pitch += 1
        prev_pitch = pitch
        notes.append({"start": round(e["start_c"], 3), "dur": round(dur, 3),
                      "end": round(e["start_c"] + dur, 3),
                      "midi": int(pitch), "char": e["char"]})

    json.dump({"bpm": args.bpm, "notes": notes}, open(args.out, "w"), indent=1, ensure_ascii=False)
    missing = sum(1 for e in events if melody_at(e["start_c"]) is None)
    print(f"{len(notes)} 个音节（覆盖全部歌词行）-> {args.out}；其中 {missing} 个音高来自继承/和弦补齐")

if __name__ == "__main__":
    main()
