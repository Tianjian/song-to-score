#!/usr/bin/env python3
"""
把转录谱「和声化」：每个拍取各声部当前发声的音，生成长度为一拍的柱式和弦。

为什么：转录出的旋律细碎、四声部节奏互相错位，叠在一起就糊。
按拍取音后，四个声部同一拍同时换字/换音，像合唱谱的柱式和声，吐字和声部都清楚。

用法:
  python3 make_chorale.py notes_lyric.json --out work/choir/chorale [--bpm 58.5] [--step 1.0]
"""
import argparse, json, os

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("notes_json")
    ap.add_argument("--out", default=".")
    ap.add_argument("--bpm", type=float, default=58.5)
    ap.add_argument("--bars", type=int, default=71)
    ap.add_argument("--step", type=float, default=1.0, help="每个和弦的拍长（1 = 一拍）")
    args = ap.parse_args()
    os.makedirs(args.out, exist_ok=True)

    data = json.load(open(args.notes_json, encoding="utf-8"))
    by_part = {}
    for n in data["notes"]:
        by_part.setdefault(n["part"], []).append(n)
    for p in by_part:
        by_part[p].sort(key=lambda n: n["start_q"])

    total_q = args.bars * 4
    out = []
    last_lyric = {}
    b = 0.0
    while b < total_q:
        for part in "SATB":
            notes = by_part.get(part, [])
            # 优先取「本拍内起音」的最长音；否则取覆盖本拍的音
            starting = [n for n in notes if b - 1e-6 <= n["start_q"] < b + args.step - 1e-6]
            active = starting or [n for n in notes if n["start_q"] <= b + 1e-6 < n["start_q"] + n["dur_q"]]
            if not active:
                continue
            n = max(active, key=lambda x: x["dur_q"])
            # 一直延到下一个音或下一个和弦边界
            nxt = [m["start_q"] for m in notes if m["start_q"] > b + 1e-6]
            end = min(n["start_q"] + n["dur_q"], b + args.step)
            if nxt:
                end = min(end, min(nxt))
            dur = max(0.5, round((end - b) * 4) / 4)
            lyric = n.get("lyric") or "a"
            if lyric == "a" and last_lyric.get(part):
                lyric = last_lyric[part]
            else:
                last_lyric[part] = lyric
            out.append({"part": part, "start_q": round(b, 3), "dur_q": dur,
                        "pitch": n["pitch"], "lyric": lyric})
        b += args.step

    # 去掉同拍重复（同 part 同 pitch）
    seen = set(); uniq = []
    for n in out:
        key = (n["part"], n["start_q"], n["pitch"])
        if key in seen:
            continue
        seen.add(key); uniq.append(n)

    json.dump({"bpm": args.bpm, "bars": args.bars, "notes": uniq},
              open(os.path.join(args.out, "chorale_notes.json"), "w", encoding="utf-8"),
              indent=1, ensure_ascii=False)
    counts = {p: sum(1 for n in uniq if n["part"] == p) for p in "SATB"}
    print(f"和弦化完成：{len(uniq)} 个音 {counts} -> {os.path.join(args.out,'chorale_notes.json')}")

if __name__ == "__main__":
    main()
