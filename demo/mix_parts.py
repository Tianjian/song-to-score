#!/usr/bin/env python3
"""
四声部独立渲染后的混音：分轨 EQ / 声像 / 电平，再与钢琴合并。

用法:
  python3 mix_parts.py --stems "S=path/a.wav,A=path/b.wav,T=...,B=..." piano.wav --out out/mix
"""
import argparse, json, os, subprocess, re

import numpy as np
import soundfile as sf
from pedalboard import (Pedalboard, Compressor, Gain, HighpassFilter,
                        HighShelfFilter, LowShelfFilter, PeakFilter, Reverb, Limiter)

SR = 48000
PAN = {"S": -0.55, "A": -0.20, "T": 0.20, "B": 0.55}
# 每个声部的 EQ 色调（更亮/更暗）
TONE = {
    "S": [PeakFilter(cutoff_frequency_hz=3200, gain_db=2.5, q=0.9)],
    "A": [PeakFilter(cutoff_frequency_hz=2600, gain_db=1.5, q=0.9)],
    "T": [PeakFilter(cutoff_frequency_hz=1800, gain_db=-1.0, q=0.8)],
    "B": [PeakFilter(cutoff_frequency_hz=1500, gain_db=-2.0, q=0.8),
          LowShelfFilter(cutoff_frequency_hz=180, gain_db=1.5, q=0.7)],
}
GAIN_DB = {"S": -1.0, "A": -1.5, "T": -2.5, "B": -3.0}

def load(path):
    x, sr = sf.read(path, always_2d=True, dtype="float32")
    if x.shape[1] == 1:
        x = np.repeat(x, 2, axis=1)
    if sr != SR:
        import librosa
        x = librosa.resample(x.T, orig_sr=sr, target_sr=SR).T.astype(np.float32)
    return x

def fit(x, n):
    return x[:n] if len(x) >= n else np.pad(x, ((0, n - len(x)), (0, 0)))

def rms_db(x):
    return 20 * np.log10(np.sqrt(np.mean(x.astype(np.float64) ** 2)) + 1e-12)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("piano")
    ap.add_argument("--stems", required=True, help='S=path,A=path,T=path,B=path')
    ap.add_argument("--out", default="out/mix_parts")
    ap.add_argument("--reverb", type=float, default=0.08)
    ap.add_argument("--piano-gain", type=float, default=None)
    args = ap.parse_args()
    os.makedirs(args.out, exist_ok=True)

    stems = {}
    for kv in args.stems.split(","):
        k, v = kv.split("=", 1)
        stems[k.strip()] = load(v)
    piano = load(args.piano)
    n = max([len(piano)] + [len(v) for v in stems.values()])
    piano = fit(piano, n)

    vocal = np.zeros((n, 2), dtype=np.float32)
    info = {}
    for part in "SATB":
        if part not in stems:
            continue
        x = fit(stems[part], n)
        board = Pedalboard([HighpassFilter(cutoff_frequency_hz=90)] + TONE[part] +
                           [Compressor(threshold_db=-20, ratio=2.5, attack_ms=8, release_ms=120),
                            Gain(gain_db=GAIN_DB[part])])
        y = board(x.T, SR).T
        # 自动把每个声部拉到同一基准电平（-26 dB），再按声像摊开，避免男低音被埋
        cur = rms_db(y)
        adj = (-26.0 - cur)
        y = y * (10 ** (adj / 20))
        pan = PAN[part]
        l = y[:, 0] * min(1.0, 1.0 - pan)
        r = y[:, 1] * min(1.0, 1.0 + pan)
        vocal += np.stack([l, r], axis=1)
        info[part] = {"rms_db": round(rms_db(y), 1), "pan": pan,
                      "gain_db": GAIN_DB[part], "auto_adj_db": round(adj, 1)}
        sf.write(os.path.join(args.out, f"stem_{part}.wav"), y, SR, subtype="FLOAT")

    # 合唱整体一点点厅堂感（湿声低，避免糊）
    verb = Reverb(room_size=0.28, damping=0.65, wet_level=args.reverb,
                  dry_level=1 - args.reverb * 0.5, width=0.9)
    vocal = verb(vocal.T, SR).T

    g = args.piano_gain
    if g is None:
        g = (rms_db(vocal) - 6.0) - rms_db(piano)
    piano2 = piano * (10 ** (g / 20))
    mix = vocal + piano2
    peak = float(np.max(np.abs(mix))) or 1.0
    if peak > 0.98:
        mix = mix / peak * 0.95

    raw = os.path.join(args.out, "mix_raw.wav")
    sf.write(raw, mix.astype(np.float32), SR, subtype="FLOAT")
    final = os.path.join(args.out, "final.wav")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", raw,
                    "-af", "loudnorm=I=-14:TP=-1.5:LRA=11", "-ar", str(SR),
                    "-c:a", "pcm_s24le", final], check=True)
    mp3 = os.path.join(args.out, "final.mp3")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", final,
                    "-c:a", "libmp3lame", "-b:a", "320k", mp3], check=True)

    r = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", final,
                        "-af", "loudnorm=I=-14:TP=-1.5:LRA=11:print_format=json", "-f", "null", "-"],
                       capture_output=True, text=True)
    m = re.search(r'\{\s*"input_i".*?\}', r.stderr, re.S)
    d = json.loads(m.group(0)) if m else {}
    manifest = {"stems": info, "piano_gain_db": round(g, 2),
                "output": {"mp3": mp3, "lufs": float(d.get("input_i", 0)),
                           "true_peak": float(d.get("input_tp", 0))}}
    json.dump(manifest, open(os.path.join(args.out, "manifest.json"), "w"), indent=2, ensure_ascii=False)
    print(json.dumps(manifest, ensure_ascii=False, indent=2))

if __name__ == "__main__":
    main()
