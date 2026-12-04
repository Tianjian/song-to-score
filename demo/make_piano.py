#!/usr/bin/env python3
"""
生成连续的钢琴伴奏（修复「断断续续」）：按每小节和声，写一个 ballad 织体。

输入：score_notes.json（SATB 音符表，含 pitch / start_q）
输出：piano_notes.json（钢琴音符表）+ 可选 MIDI，供 MuseScore / OpenUtau 渲染

织体（每小节 4 拍）：
  左手：第 1 拍根音（低八度），第 3 拍五度；用二分音符持续（有踏板感）
  右手：8 分音符琶音 [3,5,8,5] 循环；最后一拍留一个和弦
这样任何小节都有声音，不会出现「只有唱的地方才有伴奏」。

用法:
  python3 make_piano.py score_notes.json --out work/choir/score --bars 71 --bpm 58.5
"""
import argparse, json, os

MAJOR = [0, 2, 4, 5, 7, 9, 11]
MINOR = [0, 2, 3, 5, 7, 8, 10]

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("notes_json")
    ap.add_argument("--out", default=".")
    ap.add_argument("--bars", type=int, default=71)
    ap.add_argument("--bpm", type=float, default=58.5)
    ap.add_argument("--key", default="F")
    args = ap.parse_args()

    data = json.load(open(args.notes_json, encoding="utf-8"))
    notes = data["notes"]
    root_pc = {"C": 0, "C#": 1, "D": 2, "D#": 3, "E": 4, "F": 5, "F#": 6,
               "G": 7, "G#": 8, "A": 9, "A#": 10, "B": 11}[args.key]

    # 每小节的音高集合（取 SATB 同时发声的音）
    by_bar = {}
    for n in notes:
        bar = int(n["start_q"] // 4)
        by_bar.setdefault(bar, []).append(n["pitch"])

    out = []
    last_chord = None
    for bar in range(args.bars):
        pitches = by_bar.get(bar)
        if pitches:
            pcs = {p % 12 for p in pitches}
            bass = min(pitches)
            r = bass % 12
            is_major = (r + 4) % 12 in pcs
            third = r + (4 if is_major else 3)
            fifth = r + 7
            chord = [bass, bass + 12, bass + 12 + (third - r), bass + 12 + 7]
            last_chord = chord
        else:
            chord = last_chord or [root_pc + 29, root_pc + 41, root_pc + 45, root_pc + 48]

        t0 = bar * 4
        # 左手：根音（低八度）+ 五度，二分音符
        out.append({"pitch": chord[0] - 12, "start_q": t0, "dur_q": 2.0, "hand": "L"})
        out.append({"pitch": chord[0] - 12, "start_q": t0 + 2, "dur_q": 2.0, "hand": "L"})
        # 右手：8 分琶音 3-5-8-5，重复两遍
        arp = [chord[2], chord[3], chord[1], chord[3],
               chord[2], chord[3], chord[1], chord[3]]
        for i, pitch in enumerate(arp):
            out.append({"pitch": pitch, "start_q": t0 + i * 0.5, "dur_q": 0.5, "hand": "R"})
        # 最后一拍补一个和弦（长音，模拟踏板）
        out.append({"pitch": chord[2], "start_q": t0 + 3, "dur_q": 1.0, "hand": "R"})
        out.append({"pitch": chord[3], "start_q": t0 + 3, "dur_q": 1.0, "hand": "R"})

    # 导出 MIDI（钢琴）
    import mido
    mid = mido.MidiFile(ticks_per_beat=480)
    tr = mido.MidiTrack(); mid.tracks.append(tr)
    tr.append(mido.MetaMessage("set_tempo", tempo=mido.bpm2tempo(args.bpm), time=0))
    tr.append(mido.Message("program_change", program=0, channel=0, time=0))
    evs = []
    for n in out:
        evs.append((n["start_q"], 1, n["pitch"]))
        evs.append((n["start_q"] + n["dur_q"], 0, n["pitch"]))
    evs.sort(key=lambda e: (e[0], e[1]))
    last = 0.0
    for t, on, pitch in evs:
        dt = max(0, int(round((t - last) * 480))); last = t
        tr.append(mido.Message("note_on" if on else "note_off", note=int(pitch),
                               velocity=78 if on else 0, time=dt))
    mid.save(os.path.join(args.out, "piano.mid"))

    json.dump({"bpm": args.bpm, "bars": args.bars, "notes": out},
              open(os.path.join(args.out, "piano_notes.json"), "w", encoding="utf-8"),
              indent=1, ensure_ascii=False)
    print(f"piano notes: {len(out)}（{args.bars} 小节，连续织体）-> {os.path.join(args.out,'piano_notes.json')}")

if __name__ == "__main__":
    main()
