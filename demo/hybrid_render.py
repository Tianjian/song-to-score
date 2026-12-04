#!/usr/bin/env python3
"""
「AI 写 plan → 传统音源发声」的可复现参考实现。

输入：song_plan.json（LLM/agent 可以只产这个文件：调性、BPM、和弦走向、每轨音色与织体）
输出：每条轨道的 MIDI + 独立 stem（fluidsynth + SF2 离线渲染）+ 混音成品 + 清单

设计要点（对照 hybrid-plan.md）：
  * plan 是纯 JSON，可 diff、可缓存、可让 LLM 生成
  * 每条轨单独渲 stem → 后期可单独替换/重做音色（这就是"传统合成器"的价值）
  * fluidsynth 关掉内置混响/合唱，干声进 pedalboard 统一处理，链路可复现
  * 渲染参数全部显式写出，不依赖任何 GUI 状态

用法：
  python3 hybrid_render.py song_plan.json --out out/hybrid
"""
import argparse, json, os, subprocess, sys
from pathlib import Path

import numpy as np
import soundfile as sf
import mido
from pedalboard import (Pedalboard, Reverb, Compressor, HighpassFilter,
                        LowpassFilter, Limiter)

SR = 44100
FLUID = os.environ.get("FLUIDSYNTH", "fluidsynth")
SF2 = os.environ.get("SF2", "/usr/share/sounds/sf2/FluidR3_GM.sf2")

# ---------- 乐理 ----------
NOTE = {"C": 0, "C#": 1, "D": 2, "D#": 3, "E": 4, "F": 5,
        "F#": 6, "G": 7, "G#": 8, "A": 9, "A#": 10, "B": 11}
QUALITY = {          # 三和弦/七和弦的音程结构
    "": [0, 4, 7], "m": [0, 3, 7], "7": [0, 4, 7, 10], "m7": [0, 3, 7, 10],
    "maj7": [0, 4, 7, 11], "dim": [0, 3, 6], "sus4": [0, 5, 7],
}

def parse_chord(name: str):
    """'Am7' -> (root_pc, [intervals])"""
    for q in sorted(QUALITY, key=len, reverse=True):
        if q and name.endswith(q):
            return NOTE[name[:-len(q)]], QUALITY[q]
    return NOTE[name], QUALITY[""]

def chord_pitches(name, octave):
    pc, ivs = parse_chord(name)
    base = 12 * (octave + 1) + pc          # C4 = 48? 这里用 (octave+1)*12，octave=4 -> 60=C4
    return [base + i for i in ivs]

# ---------- 织体（pattern）----------
def pattern_notes(pattern, chord, octave, bar_dur, beat_dur, idx):
    """返回 [(bar_local_sec, dur_sec, pitch, velocity)]"""
    root = chord_pitches(chord, octave)[0]
    tones = chord_pitches(chord, octave)
    out = []
    if pattern == "root_half":
        out += [(0, beat_dur * 2, root, 100), (beat_dur * 2, beat_dur * 2, root, 88)]
    elif pattern == "chord_sustain":
        for p in tones:
            out.append((0, bar_dur * 0.98, p, 70))
    elif pattern == "chord_stabs":
        for k in (0, 1.5, 2.5, 3.5):
            for p in tones:
                out.append((k * beat_dur, beat_dur * 0.45, p, 82))
    elif pattern == "arp16":
        seq = [tones[0], tones[1], tones[2], tones[0] + 12]
        for k in range(16):
            out.append((k * bar_dur / 16, bar_dur / 16 * 0.85, seq[k % 4], 76 + (8 if k % 4 == 0 else 0)))
    elif pattern == "pop_basic":
        kick, snare, hat = 36, 38, 42
        for beat in (0, 2):
            out.append((beat * beat_dur, 0.2, kick, 110))
        for beat in (1, 3):
            out.append((beat * beat_dur, 0.2, snare, 100))
        for k in range(8):
            out.append((k * beat_dur / 2, 0.08, hat, 70 if k % 2 else 88))
    else:
        raise ValueError(f"unknown pattern: {pattern}")
    return out

# ---------- MIDI ----------
def build_track_midi(plan, track, out_path, length_sec):
    bpm = plan["bpm"]
    beat_dur = 60 / bpm
    bar_dur = 4 * beat_dur
    meter = plan.get("meter", "4/4")
    if meter != "4/4":
        raise ValueError("本示例只支持 4/4")

    mid = mido.MidiFile(ticks_per_beat=480)
    meta = mido.MidiTrack(); mid.tracks.append(meta)
    meta.append(mido.MetaMessage("set_tempo", tempo=mido.bpm2tempo(bpm), time=0))
    meta.append(mido.MetaMessage("time_signature", numerator=4, denominator=4, time=0))

    trk = mido.MidiTrack(); mid.tracks.append(trk)
    ch = (track["channel"] - 1) % 16
    trk.append(mido.Message("program_change", channel=ch, program=track["program"], time=0))
    if track["name"] == "drums":
        ch = 9  # GM 打击乐通道

    events = []
    bar = 0
    for sec_idx, sec in enumerate(plan["section_plan"]):
        prog = plan["progression"][sec_idx % len(plan["progression"])]
        for _ in range(sec["bars"]):
            chord = prog[bar % len(prog)]
            for (t, d, pitch, vel) in pattern_notes(track["pattern"], chord,
                                                    track["octave"], bar_dur, beat_dur, bar):
                events.append((bar * bar_dur + t, d, pitch, vel))
            bar += 1

    events.sort(key=lambda e: (e[0], e[2]))
    on_events = []
    for start, dur, pitch, vel in events:
        on_events.append((start, "on", pitch, vel))
        on_events.append((min(start + dur, length_sec - 0.02), "off", pitch, 0))
    on_events.sort(key=lambda e: (e[0], e[1] != "off"))   # 同一时刻先 off 再 on

    last = 0.0
    for t, kind, pitch, vel in on_events:
        dt = max(0, int(round((t - last) * 480 * bpm / 60)))
        last = t
        if kind == "on":
            trk.append(mido.Message("note_on", note=int(pitch), velocity=int(vel),
                                    channel=ch, time=dt))
        else:
            trk.append(mido.Message("note_off", note=int(pitch), velocity=0,
                                    channel=ch, time=dt))
    mid.save(out_path)
    return out_path

# ---------- 渲染 ----------
def render(midi_path, wav_path):
    cmd = [FLUID, "-ni", "-F", wav_path, "-r", str(SR), "-g", "1.0",
           "-o", "synth.reverb.active=0", "-o", "synth.chorus.active=0",
           "-T", "wav", "-O", "float", SF2, midi_path]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"fluidsynth failed: {r.stderr[-800:]}")
    return wav_path

def load(path):
    x, sr = sf.read(path, always_2d=True)
    if sr != SR:
        raise ValueError(f"expected {SR} Hz, got {sr}")
    return x.astype(np.float32)

def pan_gain(x, pan, gain_db):
    g = 10 ** (gain_db / 20)
    if x.shape[1] == 1:
        x = np.repeat(x, 2, axis=1)
    l = g * min(1.0, 1.0 - pan)
    r = g * min(1.0, 1.0 + pan)
    return np.stack([x[:, 0] * l, x[:, 1] * r], axis=1)

def master(x):
    board = Pedalboard([
        HighpassFilter(cutoff_frequency_hz=30),
        Compressor(threshold_db=-16, ratio=2.5, attack_ms=12, release_ms=150),
        Reverb(room_size=0.35, damping=0.6, wet_level=0.16, dry_level=0.88),
        LowpassFilter(cutoff_frequency_hz=16000),
        Limiter(threshold_db=-1.0, release_ms=100),
    ])
    y = board(x.T.astype(np.float32), SR).T      # pedalboard 收 (channels, samples)
    peak = float(np.max(np.abs(y))) or 1.0
    return (y / peak * 0.89).astype(np.float32)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("plan")
    ap.add_argument("--out", default="out/hybrid")
    args = ap.parse_args()

    plan = json.load(open(args.plan, encoding="utf-8"))
    out = Path(args.out); out.mkdir(parents=True, exist_ok=True)
    stems_dir = out / "stems"; stems_dir.mkdir(exist_ok=True)

    bar_dur = 4 * 60 / plan["bpm"]
    total_bars = sum(s["bars"] for s in plan["section_plan"])
    length_sec = total_bars * bar_dur
    n = int(length_sec * SR)

    mix = np.zeros((n, 2), dtype=np.float32)
    manifest = {"title": plan.get("title"), "bpm": plan["bpm"], "bars": total_bars,
                "length_sec": round(length_sec, 2), "stems": [], "warnings": []}

    for track in plan["tracks"]:
        name = track["name"]
        mid = out / f"track_{name}.mid"
        wav = out / f"track_{name}.wav"
        build_track_midi(plan, track, str(mid), length_sec)
        render(str(mid), str(wav))
        x = load(str(wav))
        x = x[:n] if len(x) >= n else np.pad(x, ((0, n - len(x)), (0, 0)))
        x = pan_gain(x, track.get("pan", 0.0), track.get("gain_db", 0.0))
        sf.write(str(stems_dir / f"{name}.wav"), x, SR, subtype="FLOAT")
        mix += x
        peak = float(np.max(np.abs(x))) or 1.0
        if peak >= 0.999:
            manifest["warnings"].append(f"{name}: stem clipped at {peak:.3f}")
        manifest["stems"].append({"name": name, "program": track["program"],
                                  "pattern": track["pattern"],
                                  "peak": round(peak, 4)})

    final = master(mix)
    sf.write(str(out / "mix.wav"), final, SR, subtype="PCM_24")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(out / "mix.wav"),
                    "-codec:a", "libmp3lame", "-b:a", "256k", str(out / "mix.mp3")], check=True)

    manifest["files"] = ["mix.wav", "mix.mp3"] + [f"track_{t['name']}.mid" for t in plan["tracks"]]
    json.dump(manifest, open(out / "manifest.json", "w", encoding="utf-8"),
              indent=2, ensure_ascii=False)
    print(json.dumps(manifest, ensure_ascii=False, indent=2))

if __name__ == "__main__":
    main()
