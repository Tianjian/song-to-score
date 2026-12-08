#!/usr/bin/env python3
"""
谱面质量对比：声部进行层面的客观指标（不依赖听感）。

指标：
  - 平行五度/八度（相邻声部，同向且音程为纯五/纯八）次数
  - 声部交叉（S<A / A<T / T<B）次数
  - 和弦音覆盖率（按 structure.json 的每小节和弦）
  - 各声部音域

用法:
  python3 score_quality.py --parts work/harmonized/parts --structure work/choir/structure.json --label 乐理推断
  python3 score_quality.py --parts work/choir/parts --structure work/choir/structure.json --label 音高转录
"""
import argparse, json, os
import mido

PART_ORDER = ["S", "A", "T", "B"]

def read_midi(path):
    mid = mido.MidiFile(path)
    t = 0
    notes = []
    on = {}
    for msg in mid:
        t += msg.time
        if msg.type == "note_on" and msg.velocity > 0:
            on[msg.note] = t
        elif msg.type in ("note_off",) or (msg.type == "note_on" and msg.velocity == 0):
            if msg.note in on:
                notes.append({"start": on.pop(msg.note), "end": t, "pitch": msg.note})
    return sorted(notes, key=lambda n: n["start"])

def at(notes, t):
    cur = None
    for n in notes:
        if n["start"] <= t < n["end"]:
            cur = n["pitch"]
    return cur

def quality(parts, structure):
    bars = structure["bars"]
    voices = {p: read_midi(os.path.join(parts, f"part_{p}.mid")) for p in PART_ORDER}
    # 采样点：每 0.2 秒
    tmax = max((n["end"] for v in voices.values() for n in v), default=0)
    step = 0.2
    ts = [i * step for i in range(int(tmax / step))]
    par5 = par8 = cross = total = 0
    chord_hits = chord_total = 0
    def pcs_at(t):
        for b in bars:
            if b["start"] <= t < b["end"]:
                return b["chord"]
        return None
    letters = {"C":0,"D":2,"E":4,"F":5,"G":7,"A":9,"B":11}
    def chord_pcs(name):
        if not name: return None
        root = letters.get(name[0])
        if root is None: return None
        i = 1
        while i < len(name) and name[i] in "#b":
            root += 1 if name[i] == "#" else -1; i += 1
        q = name[i:]
        ivs = {"m":[0,3,7],"7":[0,4,7,10],"m7":[0,3,7,10],"maj7":[0,4,7,11]}.get(q, [0,4,7])
        return {(root+x)%12 for x in ivs}
    prev = None
    for t in ts:
        cur = [at(voices[p], t) for p in PART_ORDER]
        if any(c is not None for c in cur):
            total += 1
            pc = chord_pcs(pcs_at(t))
            if pc:
                for c in cur:
                    if c is not None:
                        chord_total += 1
                        if c % 12 in pc: chord_hits += 1
            if all(c is not None for c in cur):
                if not (cur[0] > cur[1] > cur[2] > cur[3]): cross += 1
                if prev and all(p is not None for p in prev):
                    for i in range(3):
                        a0, b0 = prev[i], prev[i+1]
                        a1, b1 = cur[i], cur[i+1]
                        da, db = a1-a0, b1-b0
                        if da and db and ((da>0)==(db>0)):
                            iv0, iv1 = abs(a0-b0) % 12, abs(a1-b1) % 12
                            if iv0 == iv1 == 7: par5 += 1
                            if iv0 == iv1 == 0: par8 += 1
        prev = cur
    return {"parallel_fifths": par5, "parallel_octaves": par8,
            "voice_crossings": cross, "samples": total,
            "chord_tone_rate": round(chord_hits / chord_total, 3) if chord_total else None,
            "ranges": {p: [min((n["pitch"] for n in voices[p]), default=None),
                           max((n["pitch"] for n in voices[p]), default=None)] for p in PART_ORDER}}

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--parts", required=True)
    ap.add_argument("--structure", required=True)
    ap.add_argument("--label", default="")
    args = ap.parse_args()
    st = json.load(open(args.structure, encoding="utf-8"))
    q = quality(args.parts, st)
    print(json.dumps({"label": args.label, **q}, ensure_ascii=False, indent=1))

if __name__ == "__main__":
    main()
