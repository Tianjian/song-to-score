#!/usr/bin/env python3
"""
Agent 友好的音乐生成 demo：纯 Python（numpy + pedalboard + mido + soundfile）离线合成
一首 16 小节背景音乐，并导出 wav / mp3 / midi / 分轨。

不需要 root、不需要 GUI、不依赖实时音频设备：
    python3 make_music.py --out out/demo

产物：
    out/demo.wav / demo.mp3 / demo.mid
    out/stems/pad.wav bass.wav arp.wav drums.wav
"""
import argparse, json, math, os, subprocess

import numpy as np
import soundfile as sf
import mido
from pedalboard import (Pedalboard, Reverb, Compressor, HighpassFilter,
                        LowShelfFilter, Limiter, Gain)

SR = 44100
BPM = 96
BAR = 4 * 60 / BPM          # 一小节秒数 2.5s
BARS = 16
DUR = BARS * BAR

# ---------- 乐理 ----------
def hz(m):
    return 440.0 * 2 ** ((m - 69) / 12)

# 和弦用 MIDI 音高表示：Am F C G
CHORDS = [
    ("Am", [57, 60, 64], 33),
    ("F",  [53, 57, 60], 29),
    ("C",  [60, 64, 67], 36),
    ("G",  [55, 59, 62], 31),
]

# ---------- 合成原语 ----------
def adsr(n, a, d, s, r, sr=SR):
    """简单 ADSR 包络，长度 n 采样。"""
    a, d, r = int(a * sr), int(d * sr), int(r * sr)
    s_len = max(0, n - a - d - r)
    env = np.concatenate([
        np.linspace(0, 1, a, endpoint=False) if a else np.array([]),
        np.linspace(1, s, d, endpoint=False) if d else np.array([]),
        np.full(s_len, s),
        np.linspace(s, 0, r) if r else np.array([]),
    ])
    if len(env) < n:
        env = np.pad(env, (0, n - len(env)))
    return env[:n]

def tone(freq, dur, sr=SR, harmonics=(1.0, 0.35, 0.12), detune=0.0):
    """加性合成单音（含轻微失谐的双振荡器，声音更厚）。"""
    n = int(dur * sr)
    t = np.arange(n) / sr
    out = np.zeros(n)
    for i, amp in enumerate(harmonics, start=1):
        out += amp * np.sin(2 * np.pi * freq * i * t)
        if detune:
            out += amp * 0.5 * np.sin(2 * np.pi * freq * i * (1 + detune) * t)
    return out / (sum(harmonics) * (1.5 if detune else 1.0))

def place(buf, sig, at_sec):
    i = int(at_sec * SR)
    end = min(len(buf), i + len(sig))
    if end > i:
        buf[i:end] += sig[: end - i]

# ---------- 音色 ----------
def pad_note(midi, dur):
    s = tone(hz(midi), dur, harmonics=(1.0, 0.4, 0.18, 0.08), detune=0.003)
    return s * adsr(len(s), 0.35, 0.2, 0.75, 0.5)

def bass_note(midi, dur):
    s = tone(hz(midi), dur, harmonics=(1.0, 0.5, 0.1))
    return np.tanh(s * 2.2) * 0.6 * adsr(len(s), 0.005, 0.1, 0.85, 0.08)

def pluck_note(midi, dur):
    s = tone(hz(midi), dur, harmonics=(1.0, 0.6, 0.3, 0.2, 0.1))
    return s * adsr(len(s), 0.004, 0.18, 0.25, 0.12)

def kick(dur=0.45):
    n = int(dur * SR); t = np.arange(n) / SR
    f = 120 * np.exp(-28 * t) + 45
    s = np.sin(2 * np.pi * np.cumsum(f) / SR)
    return np.tanh(s * 1.8) * np.exp(-9 * t)

def snare(dur=0.22):
    n = int(dur * SR); t = np.arange(n) / SR
    rng = np.random.default_rng(7)
    noise = rng.standard_normal(n) * np.exp(-22 * t)
    body = np.sin(2 * np.pi * 185 * t) * np.exp(-30 * t)
    return 0.55 * noise + 0.35 * body

def hat(dur=0.06):
    n = int(dur * SR); t = np.arange(n) / SR
    rng = np.random.default_rng(11)
    x = rng.standard_normal(n) * np.exp(-70 * t)
    # 简易高通：一阶差分
    return np.diff(x, prepend=0.0) * 0.28

# ---------- 编曲 ----------
def build():
    pad = np.zeros(int(DUR * SR) + SR)
    bas = np.zeros_like(pad)
    arp = np.zeros_like(pad)
    drm = np.zeros_like(pad)
    mid = mido.MidiFile(); tr = mido.MidiTrack(); mid.tracks.append(tr)
    tr.append(mido.MetaMessage("set_tempo", tempo=mido.bpm2tempo(BPM), time=0))
    events = []   # (abs_sec, msg)

    for bar in range(BARS):
        name, notes, root = CHORDS[bar % 4]
        t0 = bar * BAR
        # pad 铺底
        for m in notes:
            place(pad, pad_note(m, BAR * 1.05), t0)
        # bass：每小节 1&3 拍
        place(bas, bass_note(root, BAR * 0.45), t0)
        place(bas, bass_note(root, BAR * 0.45), t0 + BAR * 0.5)
        # 琶音 16 分
        seq = [notes[0] + 12, notes[1] + 12, notes[2] + 12, notes[1] + 12]
        for k in range(16):
            if k % 4 == 3 and bar % 2 == 1:
                continue
            place(arp, pluck_note(seq[k % 4], BAR / 4 * 0.9), t0 + k * BAR / 16)
        # 鼓
        for beat in (0, 2):
            place(drm, kick(), t0 + beat * BAR / 4)
        for beat in (1, 3):
            place(drm, snare(), t0 + beat * BAR / 4)
        for k in range(8):
            place(drm, hat(), t0 + k * BAR / 8)
        # MIDI 记录（pad 整小节 / bass / 琶音）
        for m in notes:
            events.append((t0, "on", m, 80))
            events.append((t0 + BAR * 0.95, "off", m, 0))
        events.append((t0, "on", root, 96))
        events.append((t0 + BAR * 0.45, "off", root, 0))
        events.append((t0 + BAR * 0.5, "on", root, 96))
        events.append((t0 + BAR * 0.95, "off", root, 0))

    events.sort(key=lambda e: e[0])
    last = 0
    for t, kind, note, vel in events:
        dt = int(round((t - last) * 480 * BPM / 60))
        last = t
        if kind == "on":
            tr.append(mido.Message("note_on", note=note, velocity=vel, time=max(0, dt)))
        else:
            tr.append(mido.Message("note_off", note=note, velocity=0, time=max(0, dt)))
    return pad, bas, arp, drm, mid

def master(stem, sr=SR):
    board = Pedalboard([
        HighpassFilter(cutoff_frequency_hz=32),
        LowShelfFilter(cutoff_frequency_hz=180, gain_db=2.0, q=0.7),
        Compressor(threshold_db=-18, ratio=3.0, attack_ms=8, release_ms=120),
        Reverb(room_size=0.42, damping=0.55, wet_level=0.20, dry_level=0.85, width=0.9),
        Limiter(threshold_db=-1.5, release_ms=120),
    ])
    x = board(stem.astype(np.float32), sr)
    peak = float(np.max(np.abs(x))) or 1.0
    return (x / peak * 0.89).astype(np.float32)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="out/demo", help="输出前缀，不含扩展名")
    args = ap.parse_args()
    outdir = os.path.dirname(os.path.abspath(args.out))
    stemdir = os.path.join(outdir, "stems")
    os.makedirs(stemdir, exist_ok=True)

    pad, bas, arp, drm, mid = build()
    n = int(DUR * SR)
    # 分轨（各自过一遍混音链，便于单独使用）
    stems = {"pad": master(pad[:n] * 0.5), "bass": master(bas[:n] * 0.9),
             "arp": master(arp[:n] * 0.55), "drums": master(drm[:n] * 0.8)}
    for k, v in stems.items():
        sf.write(os.path.join(stemdir, f"{k}.wav"), v, SR, subtype="PCM_16")

    mix = pad[:n] * 0.5 + bas[:n] * 0.9 + arp[:n] * 0.55 + drm[:n] * 0.8
    sf.write(args.out + ".wav", master(mix), SR, subtype="PCM_16")
    mid.save(args.out + ".mid")

    # 用系统 ffmpeg 转 mp3（另一个 agent 友好工具的衔接点）
    mp3 = args.out + ".mp3"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", args.out + ".wav",
                    "-codec:a", "libmp3lame", "-b:a", "192k", mp3], check=True)

    info = {"duration_sec": round(DUR, 2), "bpm": BPM, "bars": BARS, "sample_rate": SR,
            "chords": [c[0] for c in CHORDS], "files": [args.out + ".wav", mp3, args.out + ".mid"]}
    print(json.dumps(info, ensure_ascii=False, indent=2))

if __name__ == "__main__":
    main()
