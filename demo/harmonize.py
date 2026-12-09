#!/usr/bin/env python3
"""
乐理推断多声部：给定「完整旋律 + 每小节和弦 + 声部存在性」，用声部进行规则生成 SATB。

思路（针对复音素材无法可靠分离的问题）：
  1. 旋律来自单声部参考版本（可靠），经 DTW 搬到目标版时间轴；
  2. 和弦来自目标版音频的和声分析；
  3. 内声部不是"从音频里抠出来的"，而是按乐理生成：
     和弦音候选 + 音域约束 + 避免平行五八度 + 级进优先 + 不交叉；
  4. 音频分析的"声部存在性"决定某段用 SATB 还是 TB，声部不存在的地方休止。

用法:
  python3 harmonize.py melody_target.json structure.json activity.json \
      --out satb_notes.json --midi-dir work/harmonized/parts --bpm 58.5
"""
import argparse, json, os
import numpy as np
import mido

QUAL = {"maj": [0, 4, 7], "m": [0, 3, 7], "7": [0, 4, 7, 10], "m7": [0, 3, 7, 10],
        "maj7": [0, 4, 7, 11], "dim": [0, 3, 6], "sus4": [0, 5, 7], "sus2": [0, 2, 7],
        "6": [0, 4, 7, 9], "m6": [0, 3, 7, 9], "add9": [0, 4, 7, 14]}

def parse_chord(name):
    """'Dm7' -> {2,5,9,0}；返回 (pcs, root_pc)。"""
    name = name.strip()
    if not name:
        return {0, 4, 7}, 0
    letters = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
    root = letters[name[0]]
    i = 1
    while i < len(name) and name[i] in "#b":
        root += 1 if name[i] == "#" else -1
        i += 1
    q = name[i:] or "maj"
    if q.startswith("m") and not q.startswith("maj"):
        q = "m" + q[1:]
    ivs = QUAL.get(q)
    if ivs is None:
        for k in sorted(QUAL, key=len, reverse=True):
            if q.startswith(k):
                ivs = QUAL[k]; break
    ivs = ivs or QUAL["maj"]
    return {(root + x) % 12 for x in ivs}, root % 12

def chord_at(bars, t):
    for b in bars:
        if b["start"] <= t < b["end"]:
            return b
    return bars[-1]

def act_at(bars, t):
    for b in bars:
        if b["start"] <= t < b["end"]:
            return b
    return bars[-1]

def perfect(iv):
    return iv % 12 in (0, 7)

def parallel(px, x, py, y):
    dx, dy = x - px, y - py
    if dx == 0 and dy == 0:
        return False
    if dx * dy <= 0:
        return False
    return perfect(x - y) and perfect(px - py)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("melody")
    ap.add_argument("structure")
    ap.add_argument("activity")
    ap.add_argument("--out", default="satb_notes.json")
    ap.add_argument("--midi-dir", default="parts")
    ap.add_argument("--bpm", type=float, default=58.5)
    ap.add_argument("--beam", type=int, default=48)
    ap.add_argument("--melody-octave", type=int, default=12)
    ap.add_argument("--full", action="store_true", default=True,
                    help="四个声部都唱满每句歌词（默认开）")
    ap.add_argument("--texture", dest="full", action="store_false",
                    help="按音频活跃度切换 SATB/TB")
    args = ap.parse_args()

    mel = json.load(open(args.melody, encoding="utf-8"))["notes"]
    bars = json.load(open(args.structure, encoding="utf-8"))["bars"]
    act = json.load(open(args.activity, encoding="utf-8"))["bars"]

    # 音域
    RNG = {"S": (60, 84), "A": (55, 72), "T": (48, 67), "B": (36, 55)}

    def cands(pcs, part):
        lo, hi = RNG[part]
        return [m for m in range(lo, hi + 1) if m % 12 in pcs]

    def fold(m, lo=52, hi=74):
        while m < lo: m += 12
        while m > hi: m -= 12
        return m

    notes = []
    prev = None
    states = [(0.0, None)]  # (cost, (s,a,t,b))
    for n in mel:
        t, dur, base = n["start"], max(0.12, n["end"] - n["start"]), fold(n["midi"])
        bar = chord_at(bars, t)
        pcs, root = parse_chord(bar["chord"])
        a = act_at(act, t)
        # 默认四声部唱满（每句歌词在每个声部都完整）
        mode = "S" if args.full else ("S" if (a["active"]["S"] + a["active"]["A"]) >=
                                      (a["active"]["T"] + a["active"]["B"]) else "T")

        if mode == "S":
            s = min(RNG["S"][1], max(RNG["S"][0], base + args.melody_octave))
            s_pcs = {s % 12}
            ac = cands(pcs | s_pcs, "A")
            tc = cands(pcs, "T")
            bc = [m for m in range(36, 56) if m % 12 in (root, (root + 7) % 12)]
            new = []
            for cost, st in states:
                ps, pa, pt, pb = st if st else (None, None, None, None)
                for a_ in ac:
                    if not (s > a_): continue
                    for t_ in tc:
                        if not (a_ > t_): continue
                        for b_ in bc:
                            if not (t_ > b_): continue
                            if s - a_ > 12 or a_ - t_ > 12 or t_ - b_ > 19: continue
                            c = cost
                            if ps is None:
                                c += 0.3 * abs(a_ - s) / 12
                            else:
                                for (px, x), (py, y) in (((ps, s), (pa, a_)), ((pa, a_), (pt, t_)), ((pt, t_), (pb, b_))):
                                    if parallel(px, x, py, y): c += 15
                                    c += 0.35 * abs(y - py)
                                    c += 0.5 * max(0, abs(y - py) - 5)
                                if (a_ - pa) * (s - ps) < 0: c -= 0.3
                                if (t_ - pt) * (s - ps) < 0: c -= 0.15
                            c += 0.0 if b_ % 12 == root else 1.2
                            new.append((c, (s, a_, t_, b_)))
            new.sort(key=lambda x: x[0])
            states = new[:args.beam]
            best = states[0][1]
            ch = n.get("char")
            for part, p in zip("SATB", best):
                notes.append({"part": part, "start": round(t, 3), "dur": round(dur, 3),
                              "pitch": int(p), "bar": bar["index"], "char": ch})
        else:
            # TB：旋律在 T，B 配根音
            t_ = min(RNG["T"][1], max(RNG["T"][0], base))
            bc = [m for m in range(36, 56) if m % 12 in (root, (root + 7) % 12)]
            new = []
            for cost, st in states:
                pb = st[3] if st else None
                for b_ in bc:
                    if not (t_ > b_): continue
                    c = cost + (0.2 * abs(b_ - pb) if pb else 0)
                    new.append((c, (None, None, t_, b_)))
            new.sort(key=lambda x: x[0]); states = new[:args.beam]
            best = states[0][1]
            ch = n.get("char")
            for part, p in (("T", best[2]), ("B", best[3])):
                notes.append({"part": part, "start": round(t, 3), "dur": round(dur, 3),
                              "pitch": int(p), "bar": bar["index"], "char": ch})

    os.makedirs(args.midi_dir, exist_ok=True)
    for part in "SATB":
        mid = mido.MidiFile(ticks_per_beat=480)
        tr = mido.MidiTrack(); mid.tracks.append(tr)
        tr.append(mido.MetaMessage("set_tempo", tempo=mido.bpm2tempo(args.bpm), time=0))
        tr.append(mido.Message("program_change", program=52, channel=0, time=0))
        evs = []
        for x in notes:
            if x["part"] != part: continue
            evs.append((x["start"], 1, x["pitch"]))
            evs.append((x["start"] + x["dur"], 0, x["pitch"]))
        evs.sort(key=lambda e: (e[0], e[1]))
        last = 0.0
        for tt, on, p in evs:
            dt = max(0, int(round((tt - last) * 480 * args.bpm / 60))); last = tt
            tr.append(mido.Message("note_on" if on else "note_off", note=int(p),
                                   velocity=80 if on else 0, time=dt))
        mid.save(os.path.join(args.midi_dir, f"part_{part}.mid"))

    json.dump({"bpm": args.bpm, "notes": notes}, open(args.out, "w"), indent=1, ensure_ascii=False)
    from collections import Counter
    print(f"{len(notes)} 个音 {dict(Counter(x['part'] for x in notes))} -> {args.out}")

if __name__ == "__main__":
    main()
