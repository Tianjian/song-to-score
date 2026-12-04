#!/usr/bin/env python3
"""
从伴奏（钢琴）轨里提取主旋律：逐帧最高显著音高 → 平滑 → 音符事件 → MIDI/试听。

说明：这是「取最高声部」的旋律提取，钢琴织体复杂时会把琶音/装饰音当旋律；
适合给「旋律轮廓 + MIDI 草稿」，不适合当精确转谱。

用法:
  python3 piano_melody.py other.wav --out work/choir/piano --bpm 58.5
"""
import argparse, json, os

import numpy as np
import soundfile as sf
import librosa

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("audio")
    ap.add_argument("--out", default="work/choir/piano")
    ap.add_argument("--bpm", type=float, default=58.5)
    ap.add_argument("--fmin", type=float, default=120.0)
    ap.add_argument("--fmax", type=float, default=1600.0)
    args = ap.parse_args()
    os.makedirs(args.out, exist_ok=True)

    y, sr = librosa.load(args.audio, sr=22050, mono=True)
    hop = 512
    f0, mag = librosa.piptrack(y=y, sr=sr, hop_length=hop, fmin=args.fmin, fmax=args.fmax)
    times = librosa.frames_to_time(np.arange(f0.shape[1]), sr=sr, hop_length=hop)

    # 每帧取 magnitude 最大的非零音高
    pitches, conf = [], []
    for i in range(f0.shape[1]):
        col = mag[:, i]
        idx = np.argmax(col)
        f = f0[idx, i]
        if f > 0 and col[idx] > 0.01 * (col.max() + 1e-9):
            pitches.append(round(float(librosa.hz_to_midi(f))))
            conf.append(float(col[idx]))
        else:
            pitches.append(None)
            conf.append(0.0)

    # 中值滤波去抖动（窗口 5 帧）
    clean = []
    for i, p in enumerate(pitches):
        win = [x for x in pitches[max(0, i - 2):i + 3] if x is not None]
        if p is None or not win:
            clean.append(None)
        else:
            clean.append(int(np.median(win)))

    # 合并成音符
    notes, cur = [], None
    for i, p in enumerate(clean):
        t = times[i]
        if p is not None and cur and cur["pitch"] == p and t - cur["end"] < 0.08:
            cur["end"] = t
        else:
            if cur and cur["end"] - cur["start"] >= 0.12:
                notes.append(cur)
            cur = {"pitch": p, "start": t, "end": t} if p is not None else None
    if cur and cur["end"] - cur["start"] >= 0.12:
        notes.append(cur)

    # MIDI
    import mido
    mid = mido.MidiFile(ticks_per_beat=480)
    meta = mido.MidiTrack(); mid.tracks.append(meta)
    meta.append(mido.MetaMessage("set_tempo", tempo=mido.bpm2tempo(args.bpm), time=0))
    trk = mido.MidiTrack(); mid.tracks.append(trk)
    trk.append(mido.Message("program_change", program=0, channel=0, time=0))
    evs = []
    for n in notes:
        evs.append((n["start"], 1, n["pitch"])); evs.append((n["end"], 0, n["pitch"]))
    evs.sort(key=lambda e: (e[0], e[1]))
    last = 0.0
    for t, on, p in evs:
        dt = max(0, int(round((t - last) / (60 / args.bpm) * 480))); last = t
        trk.append(mido.Message("note_on" if on else "note_off", note=int(p),
                                velocity=84 if on else 0, time=dt))
    midi_path = os.path.join(args.out, "melody.mid")
    mid.save(midi_path)

    hist = {}
    for n in notes:
        hist[n["pitch"]] = hist.get(n["pitch"], 0) + 1
    json.dump({"audio": args.audio, "duration": round(len(y) / sr, 2),
               "notes": len(notes), "midi": midi_path,
               "range": [min(n["pitch"] for n in notes), max(n["pitch"] for n in notes)] if notes else None,
               "pitch_hist": dict(sorted(hist.items())),
               "events": [{k: (round(v, 2) if isinstance(v, float) else v) for k, v in n.items()}
                          for n in notes]},
              open(os.path.join(args.out, "melody.json"), "w"), indent=2, ensure_ascii=False)
    print(f"{len(notes)} 个旋律音，范围 MIDI {min(n['pitch'] for n in notes) if notes else '-'}-"
          f"{max(n['pitch'] for n in notes) if notes else '-'} -> {midi_path}")

if __name__ == "__main__":
    main()
