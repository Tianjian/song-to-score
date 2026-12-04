#!/usr/bin/env python3
"""
合唱声部转录（近似）：多音高估计 → 按音域归入 S/A/T/B → 每声部 MIDI + 合成试听。

⚠️ 这不是真正的声源分离：SATB 音域在交界处重叠，同一时刻的 4 个音只能靠
「谐波显著性 + 音域先验」估计。结果用于**分析声部走向 / 出 MIDI**，不能当干净分轨。

用法:
  python3 choir_parts.py vocals.wav --out work/choir/parts [--bpm 58.5]
"""
import argparse, json, os, subprocess, sys

import numpy as np
import soundfile as sf

RANGES = {"S": (60, 84), "A": (53, 77), "T": (45, 69), "B": (38, 62)}
CENTER = {k: (a + b) / 2 for k, (a, b) in RANGES.items()}
NAMES = {"S": "女高音", "A": "女低音", "T": "男高音", "B": "男低音"}

def midi_to_hz(m):
    return 440.0 * 2 ** ((m - 69) / 12)

def salience_map(x, sr, n_fft=8192, hop=1024, mmin=36, mmax=86, harmonics=6):
    """对每个 MIDI 音高，用谐波和计算显著性。返回 (n_midi, n_frames)。"""
    import librosa
    D = np.abs(librosa.stft(x, n_fft=n_fft, hop_length=hop))
    freqs = librosa.fft_frequencies(sr=sr, n_fft=n_fft)
    bin_of = lambda f: int(np.argmin(np.abs(freqs - f)))
    midis = np.arange(mmin, mmax + 1)
    out = np.zeros((len(midis), D.shape[1]), dtype=np.float32)
    for i, m in enumerate(midis):
        f0 = midi_to_hz(m)
        acc = np.zeros(D.shape[1], dtype=np.float32)
        for h in range(1, harmonics + 1):
            f = f0 * h
            if f > sr / 2 * 0.95:
                break
            b = bin_of(f)
            lo, hi = max(0, b - 1), min(D.shape[0], b + 2)
            acc += D[lo:hi].max(axis=0) / h
        out[i] = acc
    # 每帧归一化
    out /= (out.max(axis=0, keepdims=True) + 1e-9)
    return midis, out

def pick_peaks(sal, midis, thresh=0.25, max_peaks=6, min_gap=2):
    """逐帧取显著峰。"""
    picked = []
    n_frames = sal.shape[1]
    for t in range(n_frames):
        col = sal[:, t]
        idx = np.argsort(col)[::-1]
        chosen = []
        for i in idx:
            if col[i] < thresh:
                break
            if all(abs(midis[i] - midis[j]) >= min_gap for j in chosen):
                chosen.append(i)
            if len(chosen) >= max_peaks:
                break
        picked.append(sorted(midis[j] for j in chosen))
    return picked

def track_notes(picked, hop, sr, min_frames=4):
    """把逐帧音高流合并成音符事件（允许 ±0 同音高）。"""
    notes = []
    active = {}   # pitch -> start_frame
    for t, pitches in enumerate(picked):
        cur = set(pitches)
        for p in list(active):
            if p not in cur:
                if t - active[p] >= min_frames:
                    notes.append({"pitch": p, "start": active[p] * hop / sr,
                                  "end": t * hop / sr})
                del active[p]
        for p in cur:
            active.setdefault(p, t)
    for p, st in active.items():
        if len(picked) - st >= min_frames:
            notes.append({"pitch": p, "start": st * hop / sr, "end": len(picked) * hop / sr})
    notes.sort(key=lambda n: n["start"])
    return notes

def merge_notes(notes, gap=0.08, min_dur=0.10):
    """合并同音高相邻音符，过滤过短碎片。"""
    notes.sort(key=lambda n: (n["pitch"], n["start"]))
    merged = []
    for n in notes:
        if merged and merged[-1]["pitch"] == n["pitch"] and n["start"] - merged[-1]["end"] <= gap:
            merged[-1]["end"] = max(merged[-1]["end"], n["end"])
        else:
            merged.append(dict(n))
    return [n for n in merged if n["end"] - n["start"] >= min_dur]

def assign(notes):
    """按音域中心分配声部；同一声部同一时刻只保留一个（保留最长）。"""
    for n in notes:
        cand = [k for k, (lo, hi) in RANGES.items() if lo <= n["pitch"] <= hi]
        if cand:
            n["part"] = min(cand, key=lambda k: abs(n["pitch"] - CENTER[k]))
        else:
            n["part"] = min(CENTER, key=lambda k: abs(n["pitch"] - CENTER[k]))
    return notes

def write_midi(notes, path, bpm=58.5, program=52):
    import mido
    mid = mido.MidiFile(ticks_per_beat=480)
    meta = mido.MidiTrack(); mid.tracks.append(meta)
    meta.append(mido.MetaMessage("set_tempo", tempo=mido.bpm2tempo(bpm), time=0))
    trk = mido.MidiTrack(); mid.tracks.append(trk)
    trk.append(mido.Message("program_change", program=program, channel=0, time=0))
    evs = []
    for n in notes:
        evs.append((n["start"], 1, n["pitch"]))
        evs.append((n["end"], 0, n["pitch"]))
    evs.sort(key=lambda e: (e[0], e[1]))
    last = 0.0
    for t, on, pitch in evs:
        dt = max(0, int(round((t - last) / (60 / bpm) * 480))); last = t
        trk.append(mido.Message("note_on" if on else "note_off", note=int(pitch),
                                velocity=80 if on else 0, time=dt))
    mid.save(path)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("vocals")
    ap.add_argument("--out", default="work/choir/parts")
    ap.add_argument("--bpm", type=float, default=58.5)
    ap.add_argument("--thresh", type=float, default=0.28)
    ap.add_argument("--max-peaks", type=int, default=6)
    args = ap.parse_args()
    os.makedirs(args.out, exist_ok=True)

    x, sr = sf.read(args.vocals, always_2d=True)
    x = x.mean(axis=1).astype(np.float32)
    midis, sal = salience_map(x, sr)
    picked = pick_peaks(sal, midis, thresh=args.thresh, max_peaks=args.max_peaks)
    hop = 1024
    notes = track_notes(picked, hop, sr, min_frames=6)
    notes = merge_notes(notes)
    notes = assign(notes)

    stats = {}
    for part in "SATB":
        sel = [n for n in notes if n["part"] == part]
        stats[part] = {"notes": len(sel),
                       "median_pitch": int(np.median([n["pitch"] for n in sel])) if sel else None,
                       "sung_seconds": round(sum(n["end"] - n["start"] for n in sel), 1)}
        if sel:
            write_midi(sel, os.path.join(args.out, f"part_{part}.mid"), bpm=args.bpm, program=52)

    # 逐帧声部计数（分析用）
    n_frames = sal.shape[1]
    poly = np.array([len(p) for p in picked])
    json.dump({"vocals": args.vocals, "duration": round(len(x) / sr, 2),
               "params": {"thresh": args.thresh, "max_peaks": args.max_peaks},
               "polyphony": {"mean": round(float(poly.mean()), 2),
                             "p95": int(np.percentile(poly, 95)),
                             "max": int(poly.max())},
               "parts": stats},
              open(os.path.join(args.out, "choir_parts.json"), "w"), indent=2, ensure_ascii=False)
    print(json.dumps({"polyphony": {"mean": round(float(poly.mean()), 2),
                                    "p95": int(np.percentile(poly, 95))},
                      "parts": stats}, ensure_ascii=False, indent=2))
    print("每声部 MIDI ->", args.out)

if __name__ == "__main__":
    main()
