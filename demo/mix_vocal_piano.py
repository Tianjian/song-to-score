#!/usr/bin/env python3
"""
把 AI 歌声（OpenUtau/DiffSinger 渲染）与钢琴（MuseScore 渲染）混成成品。

用法:
  python3 mix_vocal_piano.py vocal.wav piano.wav --out out/mix [--vocal-gain -1] [--piano-gain -4]

链路：
  人声：高通 90Hz → 压缩(3:1) → 板式混响(小厅, 12%) → 轻微齿音控制
  钢琴：-N dB，保持动态
  总和：limiter → loudnorm(-14 LUFS)
"""
import argparse, json, os, subprocess, sys

import numpy as np
import soundfile as sf
from pedalboard import (Pedalboard, Compressor, HighpassFilter, HighShelfFilter,
                        PeakFilter, Reverb, Limiter, LowShelfFilter, Gain)

SR = 48000

def load(path):
    x, sr = sf.read(path, always_2d=True, dtype="float32")
    if x.shape[1] == 1:
        x = np.repeat(x, 2, axis=1)
    if sr != SR:
        import librosa
        y = librosa.resample(x.T, orig_sr=sr, target_sr=SR).T
        x = y.astype(np.float32)
    return x

def fit(x, n):
    if len(x) >= n:
        return x[:n]
    return np.pad(x, ((0, n - len(x)), (0, 0)))

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("vocal")
    ap.add_argument("piano")
    ap.add_argument("--out", default="out/mix")
    ap.add_argument("--vocal-gain", type=float, default=-1.0)
    ap.add_argument("--piano-gain", type=float, default=None,
                    help="钢琴增益；缺省按「人声 RMS - 6 dB」自动配比")
    args = ap.parse_args()
    os.makedirs(args.out, exist_ok=True)

    v = load(args.vocal)
    p = load(args.piano)
    n = max(len(v), len(p))
    v, p = fit(v, n), fit(p, n)

    # 人声处理链
    chain = Pedalboard([
        HighpassFilter(cutoff_frequency_hz=95),
        PeakFilter(cutoff_frequency_hz=320, gain_db=-2.5, q=1.0),
        HighShelfFilter(cutoff_frequency_hz=3200, gain_db=2.0),
        Compressor(threshold_db=-20, ratio=3.0, attack_ms=8, release_ms=120),
        Reverb(room_size=0.32, damping=0.6, wet_level=0.12, dry_level=0.92, width=0.85),
        Gain(gain_db=args.vocal_gain),
    ])
    v2 = chain(v.T, SR).T

    # 按实测 RMS 自动配比：钢琴比人声低约 6 dB（可用 --piano-gain 覆盖为绝对值）
    def rms_db(x):
        return 20 * np.log10(np.sqrt(np.mean(x.astype(np.float64) ** 2)) + 1e-12)
    vr, pr = rms_db(v2), rms_db(p)
    auto_gain = (vr - 6.0) - pr
    gain_db = args.piano_gain if args.piano_gain is not None else auto_gain
    p2 = p * (10 ** (gain_db / 20))
    print(f"人声 RMS {vr:.1f} dB / 钢琴 RMS {pr:.1f} dB -> 钢琴增益 {gain_db:+.1f} dB")
    args.piano_gain = round(gain_db, 2)
    mix = v2 + p2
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

    def dur(pth):
        r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                            "-of", "default=nw=1:nk=1", pth], capture_output=True, text=True)
        return round(float(r.stdout.strip()), 2)

    r = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", final,
                        "-af", "loudnorm=I=-14:TP=-1.5:LRA=11:print_format=json", "-f", "null", "-"],
                       capture_output=True, text=True)
    import re
    m = re.search(r'\{\s*"input_i".*?\}', r.stderr, re.S)
    d = json.loads(m.group(0)) if m else {}
    manifest = {"vocal": args.vocal, "piano": args.piano, "piano_gain_db": args.piano_gain,
                "output": {"wav": final, "mp3": mp3, "duration_sec": dur(final),
                           "lufs": float(d.get("input_i", 0)), "true_peak": float(d.get("input_tp", 0))}}
    json.dump(manifest, open(os.path.join(args.out, "manifest.json"), "w"), indent=2, ensure_ascii=False)
    print(json.dumps(manifest, ensure_ascii=False, indent=2))

if __name__ == "__main__":
    main()
