#!/usr/bin/env python3
"""
把乐理推断的 SATB 音符写成 MusicXML：按「拍」量化 + 每拍一个字 + 简单钢琴伴奏。

为什么按拍：复音素材的旋律时间来自 DTW，直接按 16 分量化会把歌词和音符错位；
用户确认「小节线是对齐的」，所以用拍网格（每小节 4 拍）放歌词最稳：
一行歌词的字依次落在该行起始拍之后的每一拍上，四个声部同一拍唱同一个字。

用法:
  python3 satb_score.py satb_notes.json structure.json lyrics.json --out score.musicxml \
      --bpm 58.5 --bars 71
"""
import argparse, json, os
from music21 import (stream, note, chord, meter, tempo, key, clef, layout,
                     expressions, metadata)

LETTERS = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
QUAL = {"m": [0, 3, 7], "7": [0, 4, 7, 10], "m7": [0, 3, 7, 10],
        "maj7": [0, 4, 7, 11]}

def chord_ivs(name):
    root = LETTERS.get(name[0], 5)
    i = 1
    while i < len(name) and name[i] in "#b":
        root += 1 if name[i] == "#" else -1
        i += 1
    q = name[i:]
    return root % 12, QUAL.get(q, [0, 4, 7])

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("notes")
    ap.add_argument("structure")
    ap.add_argument("lyrics")
    ap.add_argument("--out", default="score.musicxml")
    ap.add_argument("--bpm", type=float, default=58.5)
    ap.add_argument("--bars", type=int, default=71)
    ap.add_argument("--title", default="合唱（乐理推断 SATB）")
    args = ap.parse_args()

    data = json.load(open(args.notes, encoding="utf-8"))
    bars = json.load(open(args.structure, encoding="utf-8"))["bars"]
    lyr = json.load(open(args.lyrics, encoding="utf-8"))

    beat = 60 / args.bpm
    q = lambda t: t / beat

    # 1) 量化到 16 分，保留节奏
    GRID = 0.125
    raw = []
    for n in data["notes"]:
        q0 = round(q(n["start"]) / GRID) * GRID
        dur = max(GRID, round(q(n["dur"]) / GRID) * GRID)
        raw.append({"part": n["part"], "q": q0, "dur": dur, "pitch": n["pitch"],
                    "char": n.get("char")})
    raw.sort(key=lambda x: (x["part"], x["q"]))
    merged = {}
    for n in raw:
        merged.setdefault(n["part"], []).append(n)
    for p in merged:
        arr = sorted(merged[p], key=lambda x: x["q"])
        out = []
        for n in arr:
            same_char = (not n.get("char")) or (n.get("char") == out[-1].get("char")) if out else False
            if out and out[-1]["pitch"] == n["pitch"] and same_char and n["q"] <= out[-1]["q"] + out[-1]["dur"] + 1e-6:
                out[-1]["dur"] = max(out[-1]["dur"], n["q"] + n["dur"] - out[-1]["q"])
            else:
                out.append(dict(n))
        # 同一拍点只保留一个音：优先保留带歌词的，其次保留时值长的
        by_q = {}
        for n in out:
            k = round(n["q"], 3)
            if k not in by_q or (n.get("char") and not by_q[k].get("char")) or (n["dur"] > by_q[k]["dur"] and not by_q[k].get("char")):
                by_q[k] = n
        merged[p] = [by_q[k] for k in sorted(by_q)]

    # 2) 歌词由上游（参考版本逐音对齐 + DTW）直接带在音符上
    char_at = {round(q(n["start"]) / GRID) * GRID: n["char"]
               for n in data["notes"] if n.get("char")}
    sections = []
    seen = set()
    for line in lyr["lines"]:
        sec = line.get("section")
        if not sec or sec in seen or line.get("start") is None: continue
        seen.add(sec)
        sections.append((int(round(q(line["start"]))) // 4, sec))

    sections = []
    seen = set()
    for line in lyr["lines"]:
        sec = line.get("section")
        if not sec or sec in seen or line.get("start") is None: continue
        seen.add(sec)
        sections.append((int(round(q(line["start"])) ) // 4, sec))

    # 3) 组装乐谱
    sc = stream.Score()
    sc.metadata = metadata.Metadata()
    sc.metadata.title = args.title
    sc.metadata.composer = "词曲：王力宏"

    def make_part(name, clef_obj):
        p = stream.Part(id=name)
        p.insert(0, clef_obj)
        p.insert(0, meter.TimeSignature("4/4"))

        p.insert(0, key.Key("F"))
        for b in range(args.bars):
            m = stream.Measure(number=b + 1)
            p.append(m)
        return p

    parts = {"S": make_part("Soprano", clef.TrebleClef()),
             "A": make_part("Alto", clef.TrebleClef()),
             "T": make_part("Tenor", clef.TrebleClef(octaveChange=-1)),
             "B": make_part("Bass", clef.BassClef())}

    for bar_idx, sec in sections:
        if bar_idx >= args.bars: continue
        parts["S"].measure(bar_idx + 1).insert(0, expressions.RehearsalMark(sec))

    for part, arr in merged.items():
        p = parts[part]
        last_char = None
        for n in arr:
            bar, inset = int(n["q"] // 4), n["q"] % 4
            if bar >= args.bars: continue
            m = p.measure(bar + 1)
            dur = min(n["dur"], 4 - inset)
            nt = note.Note(n["pitch"])
            nt.quarterLength = float(max(0.25, dur))
            ch = n.get("char") or char_at.get(round(n["q"], 3))
            if ch:
                nt.addLyric(ch); last_char = ch
            elif last_char:
                nt.addLyric("-")
            m.insert(inset, nt)

    for p in parts.values():
        for m in p.getElementsByClass(stream.Measure):
            filled = max([float(e.offset) + float(e.duration.quarterLength) for e in m.notesAndRests] or [0])
            if filled < 4:
                m.insert(filled, note.Rest(quarterLength=4 - filled))

    # 钢琴伴奏：左手根音/五度（二分音符），右手八分琶音，保证每小节都有声音
    pr = make_part("Piano.RH", clef.TrebleClef())
    pl = make_part("Piano.LH", clef.BassClef())
    for b in range(args.bars):
        name = bars[b]["chord"] if b < len(bars) else "F"
        root_pc, ivs = chord_ivs(name)
        base = 48
        while (base % 12) != root_pc:
            base += 1
        root_low = base - 12 if base - 12 >= 33 else base
        fifth = base + 7
        # 左手：1 拍根音、3 拍五度（各两拍）
        pl.measure(b + 1).insert(0, note.Note(root_low, quarterLength=2))
        pl.measure(b + 1).insert(2, note.Note(fifth, quarterLength=2))
        # 右手：8 个八分音符的分解和弦（根-三-五-三 两遍）
        third = base + (ivs[1] if len(ivs) > 1 else 4)
        fifth_r = base + 7
        pattern = [base + 12, third + 12, fifth_r + 12, third + 12,
                   base + 12, third + 12, fifth_r + 12, third + 12]
        for i, p in enumerate(pattern):
            pr.measure(b + 1).insert(i * 0.5, note.Note(p, quarterLength=0.5))

    tm = tempo.MetronomeMark(number=args.bpm)
    for pp in list(parts.values()) + [pr, pl]:
        pp.measure(1).insert(0, tm)

    sc.insert(0, layout.StaffGroup([parts["S"], parts["A"], parts["T"], parts["B"]],
                                   symbol="bracket", name="Choir", barTogether=False))
    sc.insert(0, layout.StaffGroup([pr, pl], symbol="brace", name="Piano", barTogether=False))
    for p in [parts["S"], parts["A"], parts["T"], parts["B"], pr, pl]:
        sc.append(p)

    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    sc.write("musicxml", fp=args.out)
    mid_path = os.path.splitext(args.out)[0] + ".mid"
    try:
        sc.write("midi", fp=mid_path)
    except Exception as e:
        print("MIDI 导出失败:", e)
    print(f"写出 {args.out}（{len(char_at)} 个音节位置）")

if __name__ == "__main__":
    main()
