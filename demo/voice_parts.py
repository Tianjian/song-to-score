#!/usr/bin/env python3
"""
合唱录音的声部分析：多音高转录 → 按音域归入 S/A/T/B → 每声部 MIDI + 活动曲线。

说明（重要）：
  * demucs 只能把「合唱人声」作为一个整体分出来，**不区分声部**。
  * 这里用 basic-pitch 的多音高转录拿到同时发声的音符，再按音域聚类归入四个声部。
    音域在 SATB 之间本来就重叠（女高/女低、男高/男低交界处），所以这是**近似归属**，
    不是真正的声源分离；低频/高频交叉段落会有歧义，报告里会标出来。
  * 同时给一份「分频段近似分离」的音频，用于试听对比。

用法:
  python3 voice_parts.py vocals.wav --midi choir.mid --out work/choir/parts [--start 0 --end 0]
"""
import argparse, json, os, subprocess, sys

import numpy as np
import soundfile as sf

# 声部音域（MIDI，含常见极端值）
RANGES = {
    "S": (60, 86),   # C4 - D6
    "A": (53, 79),   # F3 - G5
    "T": (45, 72),   # A2 - C5
    "B": (40, 65),   # E2 - F4
}
# 归属时用「区间中点距离」，重叠区按最近中心
CENTER = {k: (a + b) / 2 for k, (a, b) in RANGES.items()}

def load_midi_notes(path):
    import mido
    mid = mido.MidiFile(path)
    notes = []
    for track in mid.tracks:
        t = 0; active = {}
        for msg in track:
            t += msg.time
            if msg.type == "note_on" and msg.velocity > 0:
                active.setdefault(msg.note, []).append((t, msg.velocity))
            elif msg.type in ("note_off",) or (msg.type == "note_on" and msg.velocity == 0):
                if msg.note in active and active[msg.note]:
                    st, vel = active[msg.note].pop()
                    notes.append({"start": st / mid.ticks_per_beat,
                                  "end": t / mid.ticks_per_beat, "pitch": msg.note, "vel": vel})
    # 注意：basic-pitch 的 MIDI tempo 是 120，若传入 tempo 需要换算；这里只用 tick/ppq 相对值
    return notes, mid.ticks_per_beat

def assign_part(pitch):
    return min(CENTER, key=lambda k: abs(pitch - CENTER[k]))

def band_split(x, sr, outdir, name="band"):
    """按声部中心频率做 4 段带通（近似分离，仅供试听对比）。"""
    from scipy.signal import butter, sosfilt
    bands = {"S": (520, 1400), "A": (330, 800), "T": (200, 520), "B": (80, 330)}
    os.makedirs(outdir, exist_ok=True)
    out = {}
    for k, (lo, hi) in bands.items():
        sos = butter(4, [lo / (sr / 2), min(hi, sr / 2 * 0.98) / (sr / 2)], btype="band", output="sos")
        y = sosfilt(sos, x)
        p = os.path.join(outdir, f"{name}_{k}.wav")
        sf.write(p, y.astype(np.float32), sr)
        out[k] = p
    return out

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("vocals")
    ap.add_argument("--midi", default=None)
    ap.add_argument("--out", default="work/choir/parts")
    ap.add_argument("--bpm", type=float, default=120.0, help="basic-pitch MIDI 的 tempo（默认 120）")
    args = ap.parse_args()
    os.makedirs(args.out, exist_ok=True)

    x, sr = sf.read(args.vocals, always_2d=True)
    x = x.mean(axis=1).astype(np.float32)
    dur = len(x) / sr

    report = {"vocals": args.vocals, "duration": round(dur, 2), "parts": {}}

    # 1) 分频段近似分离（试听用）
    bands = band_split(x, sr, os.path.join(args.out, "bands"))

    # 2) 多音高转录 → 声部归属
    if args.midi and os.path.exists(args.midi):
        import mido
        mid = mido.MidiFile(args.midi)
        spb = 60.0 / args.bpm
        notes = []
        for track in mid.tracks:
            t = 0; active = {}
            for msg in track:
                t += msg.time
                if msg.type == "note_on" and msg.velocity > 0:
                    active.setdefault(msg.note, []).append((t, msg.velocity))
                elif msg.type == "note_off" or (msg.type == "note_on" and msg.velocity == 0):
                    if active.get(msg.note):
                        st, vel = active[msg.note].pop()
                        notes.append({"start": st / mid.ticks_per_beat * spb,
                                      "end": t / mid.ticks_per_beat * spb,
                                      "pitch": int(msg.note), "vel": int(vel)})
        notes.sort(key=lambda n: n["start"])
        for n in notes:
            n["part"] = assign_part(n["pitch"])
        report["notes"] = len(notes)
        report["pitch_hist"] = {str(p): sum(1 for n in notes if n["pitch"] == p)
                                for p in range(36, 90)}
        for part in "SATB":
            sel = [n for n in notes if n["part"] == part]
            report["parts"][part] = {
                "notes": len(sel),
                "seconds": round((sum(n["end"] - n["start"] for n in sel)) / max(dur, 1) * 100, 1),
                "pitch_min": min((n["pitch"] for n in sel), default=None),
                "pitch_max": max((n["pitch"] for n in sel), default=None),
            }
            # 每声部 MIDI（1 秒一格活动曲线也写进 json）
            if sel:
                m = mido.MidiFile(ticks_per_beat=480)
                tr = mido.MidiTrack(); m.tracks.append(tr)
                evs = []
                for n in sel:
                    evs.append((n["start"], 1, n["pitch"], n["vel"]))
                    evs.append((n["end"], 0, n["pitch"], 0))
                evs.sort(key=lambda e: (e[0], e[1]))
                last = 0.0
                for t, on, pitch, vel in evs:
                    dt = max(0, int(round((t - last) / spb * 480))); last = t
                    tr.append(mido.Message("note_on" if on else "note_off", note=pitch,
                                           velocity=vel, time=dt))
                m.save(os.path.join(args.out, f"part_{part}.mid"))

    json.dump(report, open(os.path.join(args.out, "voice_parts.json"), "w"), indent=2,
              ensure_ascii=False)
    print(json.dumps({k: report[k] for k in ("duration", "notes", "parts") if k in report},
                     ensure_ascii=False, indent=2))
    print("band splits ->", os.path.join(args.out, "bands"))

if __name__ == "__main__":
    main()
