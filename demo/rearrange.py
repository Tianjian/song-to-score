#!/usr/bin/env python3
"""
「重新编配」最小实现：给一段音频的和弦/速度，用传统音源重新演奏，并可与原鼓轨混合。

两种用法：
  1) 全替换：用新编配覆盖整段
       python3 rearrange.py --bpm 100 --chords Am,F,C,G --bars 8 --out out/rearr
  2) 保留原鼓：把原鼓 stem 混进来（这就是"换乐器但保留律动"）
       python3 rearrange.py --bpm 100 --chords Am,F,C,G --bars 8 \
         --keep work/sep/htdemucs/persephone/drums.wav --out out/rearr

设计要点：
  * 只换 program_change 就能换乐器（本机实测：结构零变化）
  * 渲染走 fluidsynth 干声，混音走 pedalboard，参数全显式
  * 输出 stem + mix + manifest，便于逐轨替换
"""
import argparse, json, os, subprocess, sys
from pathlib import Path

import numpy as np
import soundfile as sf
import mido
from pedalboard import (Pedalboard, Reverb, Compressor, HighpassFilter, Limiter)

SR = 48000
FLUID = os.environ.get("FLUIDSYNTH", "fluidsynth")
SF2 = os.environ.get("SF2", "localroot/usr/share/sounds/sf2/FluidR3_GM.sf2")

NOTE = {"C": 0, "C#": 1, "D": 2, "D#": 3, "E": 4, "F": 5,
        "F#": 6, "G": 7, "G#": 8, "A": 9, "A#": 10, "B": 11}
QUAL = {"": [0, 4, 7], "m": [0, 3, 7], "7": [0, 4, 7, 10], "m7": [0, 3, 7, 10],
        "maj7": [0, 4, 7, 11], "dim": [0, 3, 6], "sus4": [0, 5, 7]}

def parse_chord(name):
    for q in sorted(QUAL, key=len, reverse=True):
        if q and name.endswith(q):
            return NOTE[name[:-len(q)]], QUAL[q]
    return NOTE[name], QUAL[""]

def pitches(name, octave):
    pc, ivs = parse_chord(name)
    base = 12 * (octave + 1) + pc
    return [base + i for i in ivs]

def make_midi(path, chords, bars, bpm, program, octave, pattern, channel=0):
    beat = 60 / bpm
    bar = 4 * beat
    mid = mido.MidiFile(ticks_per_beat=480)
    meta = mido.MidiTrack(); mid.tracks.append(meta)
    meta.append(mido.MetaMessage("set_tempo", tempo=mido.bpm2tempo(bpm), time=0))
    trk = mido.MidiTrack(); mid.tracks.append(trk)
    trk.append(mido.Message("program_change", program=program, channel=channel, time=0))

    events = []
    for bar_index in range(bars):
        ch = chords[bar_index % len(chords)]
        tones = pitches(ch, octave)
        root = tones[0]
        if pattern == "pad":
            for p in tones:
                events += [(bar_index * bar + 0.0, bar * 0.98, p, 72)]
        elif pattern == "bass":
            events += [(bar_index * bar + 0.0, bar * 0.45, root - 12, 104),
                       (bar_index * bar + bar * 0.5, bar * 0.45, root - 12, 92)]
        elif pattern == "arp":
            seq = [tones[0] + 12, tones[1] + 12, tones[2] + 12, tones[0] + 24]
            for k in range(16):
                events.append((bar_index * bar + k * bar / 16, bar / 16 * 0.8,
                               seq[k % 4], 74))
        else:
            raise ValueError(pattern)

    evs = []
    for start, dur, pitch, vel in events:
        evs.append((start, 1, pitch, vel))
        evs.append((start + dur, 0, pitch, 0))
    evs.sort(key=lambda e: (e[0], e[1]))   # 同一时刻先 off 后 on
    last = 0.0
    for t, kind, pitch, vel in evs:
        dt = max(0, int(round((t - last) * 480 * bpm / 60))); last = t
        trk.append(mido.Message("note_on" if kind else "note_off", note=int(pitch),
                                velocity=int(vel), channel=channel, time=dt))
    mid.save(path)

def render(mid_path, wav_path):
    cmd = [FLUID, "-ni", "-F", wav_path, "-T", "wav", "-O", "float",
           "-r", str(SR), "-g", "1.0",
           "-o", "synth.reverb.active=0", "-o", "synth.chorus.active=0",
           SF2, mid_path]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        sys.exit(f"fluidsynth failed: {r.stderr[-500:]}")

def load(path, n):
    x, sr = sf.read(path, always_2d=True)
    if sr != SR:
        x = np.stack([np.interp(np.linspace(0, 1, n), np.linspace(0, 1, len(x)), x[:, c])
                      for c in range(x.shape[1])], axis=1)
    x = x.astype(np.float32)
    if len(x) < n:
        x = np.pad(x, ((0, n - len(x)), (0, 0)))
    return x[:n]

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bpm", type=float, required=True)
    ap.add_argument("--chords", required=True, help="逗号分隔，如 Am,F,C,G（每小节一个）")
    ap.add_argument("--bars", type=int, required=True)
    ap.add_argument("--keep", default=None, help="要保留的原轨（通常是 demucs 的 drums.wav）")
    ap.add_argument("--keep-gain", type=float, default=-3.0)
    ap.add_argument("--out", default="out/rearr")
    args = ap.parse_args()

    out = Path(args.out); out.mkdir(parents=True, exist_ok=True)
    stems = out / "stems"; stems.mkdir(exist_ok=True)
    chords = [c.strip() for c in args.chords.split(",")]
    bar = 4 * 60 / args.bpm
    n = int(args.bars * bar * SR)

    tracks = [
        ("bass", 33, 2, "bass", -1.0, 0.0),
        ("pad", 89, 4, "pad", -9.0, -0.2),
        ("arp", 81, 5, "arp", -11.0, 0.25),
    ]
    mix = np.zeros((n, 2), dtype=np.float32)
    info = {"bpm": args.bpm, "chords": chords, "bars": args.bars,
            "length_sec": round(args.bars * bar, 3), "stems": []}
    for name, program, octv, pattern, gain_db, pan in tracks:
        mid = out / f"{name}.mid"
        wav = stems / f"{name}.wav"
        make_midi(str(mid), chords, args.bars, args.bpm, program, octv, pattern)
        render(str(mid), str(wav))
        x = load(str(wav), n)
        g = 10 ** (gain_db / 20)
        l = g * min(1.0, 1.0 - pan); r = g * min(1.0, 1.0 + pan)
        x = np.stack([x[:, 0] * l, x[:, 1] * r], axis=1)
        sf.write(str(stems / f"{name}_panned.wav"), x, SR, subtype="FLOAT")
        mix += x
        info["stems"].append({"name": name, "program": program, "gain_db": gain_db})

    if args.keep:
        k = load(args.keep, n)
        g = 10 ** (args.keep_gain / 20)
        mix += k[:, :2] * g if k.shape[1] >= 2 else np.stack([k[:, 0], k[:, 0]], axis=1) * g
        info["kept"] = {"file": args.keep, "gain_db": args.keep_gain}

    board = Pedalboard([
        HighpassFilter(cutoff_frequency_hz=32),
        Compressor(threshold_db=-16, ratio=2.5, attack_ms=10, release_ms=140),
        Reverb(room_size=0.32, damping=0.6, wet_level=0.15, dry_level=0.88),
        Limiter(threshold_db=-1.0, release_ms=100),
    ])
    y = board(mix.T, SR).T
    peak = float(np.max(np.abs(y))) or 1.0
    y = (y / peak * 0.89).astype(np.float32)
    sf.write(str(out / "rearranged.wav"), y, SR, subtype="PCM_24")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(out / "rearranged.wav"),
                    "-ar", "48000", "-codec:a", "libmp3lame", "-b:a", "256k",
                    str(out / "rearranged.mp3")], check=True)
    json.dump(info, open(out / "manifest.json", "w", encoding="utf-8"),
              indent=2, ensure_ascii=False)
    print(json.dumps(info, ensure_ascii=False, indent=2))

if __name__ == "__main__":
    main()
