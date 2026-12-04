#!/usr/bin/env python3
"""
音乐结构分析：BPM / 拍点 / 小节 / 段落 / 和弦，输出机器可读 JSON。

思路（全部本地、无模型下载）：
  1. librosa 取 BPM 与拍点（beat_track）
  2. 拍同步 chroma → 递归聚类（segment.agglomerative）得到段落边界
  3. 段落内 chroma 均值聚类 → 给段落贴 A/B/C 标签
  4. 小节线 = 每 4 拍一条（4/4 假设），和弦 = 按小节平均 chroma 做模板匹配
  5. 调性 = Krumhansl-Schmuckler 模板

用法:
  python3 analyze_structure.py song.wav --json out/structure.json --k 6
"""
import argparse, json, sys

import numpy as np
import librosa

NOTES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
# 和弦模板：根音 + 三度 + 五度
CHORD_TEMPLATES = {}
for i, n in enumerate(NOTES):
    for suffix, label, ivs in (("maj", "", [0, 4, 7]), ("min", "m", [0, 3, 7]),
                               ("7", "7", [0, 4, 7, 10]), ("m7", "m7", [0, 3, 7, 10])):
        v = np.zeros(12)
        for iv in ivs:
            v[(i + iv) % 12] = 1.0
        CHORD_TEMPLATES[f"{n}{label}"] = v / np.linalg.norm(v)

KRUMHANSL_MAJOR = np.array([6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88])
KRUMHANSL_MINOR = np.array([6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17])

def detect_key(chroma_mean):
    best = (-1e9, None)
    for i in range(12):
        rot = np.roll(chroma_mean, -i)
        for scale, name in ((KRUMHANSL_MAJOR, "maj"), (KRUMHANSL_MINOR, "min")):
            score = float(np.corrcoef(rot, scale)[0, 1])
            if score > best[0]:
                best = (score, f"{NOTES[i]}{'m' if name == 'min' else ''}")
    return best[1], round(best[0], 3)

def bar_dur_min(beat_dur):
    return 4 * beat_dur

def chord_for(chroma_vec):
    v = chroma_vec / (np.linalg.norm(chroma_vec) + 1e-9)
    scored = sorted(((float(v @ tpl), name) for name, tpl in CHORD_TEMPLATES.items()), reverse=True)
    top_s, top_n = scored[0]
    # 三和弦优先：复杂和弦必须比同名三和弦高出 0.02 才采纳
    simple = top_n
    for suf in ("7", "m7"):
        if top_n.endswith(suf) and len(top_n) > len(suf):
            cand = top_n[: -len(suf)]
            if cand in CHORD_TEMPLATES:
                simple = cand
                break
    if simple != top_n and float(v @ CHORD_TEMPLATES[simple]) >= top_s - 0.02:
        top_n = simple
    return top_n, round(top_s, 3)

def analyze(path, k=None, bpm_div=1.0):
    y, sr = librosa.load(path, sr=22050, mono=True)
    tempo, beats = librosa.beat.beat_track(y=y, sr=sr, units="time", sparse=True)
    tempo = float(np.atleast_1d(tempo)[0])
    duration = len(y) / sr

    # ---- 恒定速度拟合 + 小节网格（先算，段落边界要 snap 到它）----
    idx = np.arange(len(beats), dtype=float)
    if len(beats) >= 8:
        slope, _ = np.polyfit(idx, beats, 1)
        beat_dur = float(np.clip(slope, 60 / 200, 60 / 40)) * float(bpm_div)
    else:
        beat_dur = float(60 / max(tempo, 1e-6)) * float(bpm_div)
    bpm_fit = 60.0 / beat_dur
    bar_dur = 4 * beat_dur
    # 用 onset 显著性挑 downbeat 相位：候选网格锚在文件开头（0..3 拍），
    # 逐个 phase 让「小节线」落在 onset 最强处。真实歌曲若前奏从小节中间开始，会偏差 1 拍，
    # 已在输出里用 `phase_confident` 标注（需要精确 downbeat 请换 beat_this / allin1）。
    onset_env = librosa.onset.onset_strength(y=y, sr=sr)
    best_phase, best_score, scores = 0, -1.0, []
    for ph in range(4):
        ts = [ph * beat_dur + k * bar_dur for k in range(int(duration / bar_dur) + 1)]
        fr = librosa.time_to_frames(np.array(ts), sr=sr)
        fr = fr[(fr >= 0) & (fr < len(onset_env))]
        sc = float(np.mean(onset_env[fr])) if len(fr) else -1.0
        scores.append(round(sc, 3))
        if sc > best_score:
            best_phase, best_score = ph, sc
    phase_confident = (sorted(scores)[-1] - sorted(scores)[-2]) >= 0.5 if len(scores) > 1 else False
    n_bars = int(duration / bar_dur) + 1
    bar_times = [float(best_phase * beat_dur + bar_dur * i) for i in range(n_bars + 1)]
    bar_times = [t for t in bar_times if 0 <= t < duration]
    bar_times = [t for t in bar_times if t < duration]

    # ---- 段落 ----
    chroma = librosa.feature.chroma_cqt(y=y, sr=sr, hop_length=512)
    bframes = librosa.time_to_frames(beats, sr=sr, hop_length=512)
    bframes = bframes[(bframes >= 0) & (bframes < chroma.shape[1])]
    csync = librosa.util.sync(chroma, bframes, aggregate=np.median)
    if k is None:
        k = int(np.clip(round(len(beats) / 16), 4, 8))
    bounds = librosa.segment.agglomerative(csync, k)
    bounds = [int(b) for b in bounds]
    times = [0.0] + [float(beats[min(b, len(beats) - 1)]) for b in bounds[1:-1]] + [duration]

    sections = []
    for i in range(len(times) - 1):
        sections.append({"start": round(times[i], 3), "end": round(times[i + 1], 3)})

    # snap 到最近小节线（容差 1 拍）
    for sec in sections:
        nearest = min(bar_times, key=lambda t: abs(t - sec["start"]))
        if abs(nearest - sec["start"]) <= beat_dur:
            sec["raw_start"] = sec["start"]
            sec["start"] = round(nearest, 3)
            sec["snapped"] = True
        else:
            sec["snapped"] = False
    for i, sec in enumerate(sections):
        sec["end"] = sections[i + 1]["start"] if i + 1 < len(sections) else round(duration, 3)
        sec["bars"] = round((sec["end"] - sec["start"]) / bar_dur, 2)

    # ---- 段落标签（贪心聚类，不引入 sklearn）----
    feats = []
    for sec in sections:
        i0 = int(librosa.time_to_frames(sec["start"], sr=sr, hop_length=512))
        i1 = max(i0 + 1, int(librosa.time_to_frames(sec["end"], sr=sr, hop_length=512)))
        feats.append(chroma[:, i0:i1].mean(axis=1))
    centroids, labels = [], []
    for v in np.array(feats):
        v = v / (np.linalg.norm(v) + 1e-9)
        if centroids:
            sims = [float(v @ c) for c in centroids]
            j = int(np.argmax(sims))
            if sims[j] >= 0.9:
                labels.append(j)
                centroids[j] = 0.7 * centroids[j] + 0.3 * v
                centroids[j] /= (np.linalg.norm(centroids[j]) + 1e-9)
                continue
        centroids.append(v)
        labels.append(len(centroids) - 1)
    names = "ABCD"
    for sec, lab in zip(sections, labels):
        sec["label"] = names[int(lab) % 4]

    # ---- 小节 + 和弦 ----
    bars = []
    for bi, t0 in enumerate(bar_times):
        t1 = bar_times[bi + 1] if bi + 1 < len(bar_times) else duration
        i0 = int(librosa.time_to_frames(t0, sr=sr, hop_length=512))
        i1 = max(i0 + 1, int(librosa.time_to_frames(t1, sr=sr, hop_length=512)))
        if i0 >= chroma.shape[1]:
            break
        name, score = chord_for(chroma[:, i0:i1].mean(axis=1))
        bars.append({"index": bi, "start": round(t0, 3), "end": round(t1, 3),
                     "chord": name, "chord_score": score})

    key, key_score = detect_key(chroma.mean(axis=1))
    return {
        "file": path, "duration": round(duration, 3),
        "bpm": round(tempo, 2), "bpm_fit": round(bpm_fit, 3), "beat_dur": round(beat_dur, 5),
        "beats": [round(float(b), 3) for b in beats],
        "key": key, "key_score": key_score,
        "sections": sections, "bars": bars, "k": int(k),
        "bar_phase": best_phase, "phase_scores": scores, "phase_confident": bool(phase_confident),
    }

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("audio")
    ap.add_argument("--json", default="structure.json")
    ap.add_argument("--k", type=int, default=None, help="段落数（默认按拍数自动）")
    ap.add_argument("--bpm-div", type=float, default=1.0,
                    help="拍点需要降倍时用 2（ ballad 常被检成双倍速）")
    args = ap.parse_args()
    res = analyze(args.audio, args.k, args.bpm_div)
    json.dump(res, open(args.json, "w", encoding="utf-8"), indent=2, ensure_ascii=False)
    print(f"{res['bpm']} BPM | {res['key']} | {len(res['sections'])} 段 | {len(res['bars'])} 小节 -> {args.json}")
    for s in res["sections"]:
        print(f"  {s['label']}  {s['start']:7.2f}s - {s['end']:7.2f}s  ({s['end']-s['start']:.1f}s)")

if __name__ == "__main__":
    main()
