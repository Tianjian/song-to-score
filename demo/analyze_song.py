#!/usr/bin/env python3
"""
整首歌的分轨 + 段落 + 歌词 + 配器分析，产出 sections.json / report.md / arrangement.png。

输入：
  stems/*.wav            分离后的音轨（vocals/drums/bass/other[/piano/guitar]）
  structure.json         analyze_structure.py 的结果（bpm_fit/beat_dur/bars[].chord）
  lyrics.json            align_lyrics.py 的结果（sections[].start/end/lines[]）

输出：
  sections.json          每段的起止、小节数、和弦、各轨相对电平、歌词
  arrangement.png        小节 × 音轨的电平热图（配器地图）
  report.md              给人看的报告

用法:
  python3 analyze_song.py --work work/roots --stems work/roots/sep/htdemucs/song
"""
import argparse, json, os, sys
from collections import Counter

import numpy as np
import soundfile as sf

STEM_ORDER = ["vocals", "drums", "bass", "piano", "guitar", "other"]
LABEL = {"vocals": "人声", "drums": "鼓", "bass": "贝斯", "piano": "钢琴",
         "guitar": "吉他", "other": "其他/弦乐"}

def load_stem(path):
    x, sr = sf.read(path, always_2d=True)
    return x.mean(axis=1).astype(np.float32), sr

def rms_db(x):
    if len(x) == 0:
        return -120.0
    v = float(np.sqrt(np.mean(x.astype(np.float64) ** 2)))
    return 20 * np.log10(v + 1e-12)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", default="work/roots")
    ap.add_argument("--stems", default="work/roots/sep/htdemucs/song")
    args = ap.parse_args()

    st = json.load(open(f"{args.work}/structure.json", encoding="utf-8"))
    ly = json.load(open(f"{args.work}/lyrics.json", encoding="utf-8"))

    stems, sr = {}, None
    for name in STEM_ORDER:
        p = os.path.join(args.stems, f"{name}.wav")
        if os.path.exists(p):
            x, sr = load_stem(p)
            stems[name] = x
    if not stems:
        sys.exit("找不到任何 stem")

    dur = len(next(iter(stems.values()))) / sr
    bar_dur = 4 * st["beat_dur"]
    n_bars = int(round(dur / bar_dur))

    # 每轨全局 RMS 作为参考电平
    ref = {k: rms_db(v) for k, v in stems.items()}

    # ---- 小节网格相位：用歌词行起点拟合（人声通常在小节线起唱）----
    line_starts = [l["start"] for l in ly["lines"] if l.get("start")]
    def fit_offset(starts, B):
        best_o, best_err = 0.0, 1e18
        for o in np.arange(0, B, 0.01):
            err = 0.0
            for t in starts:
                d = (t - o) % B
                d = min(d, B - d)
                err += d * d
            if err < best_err:
                best_err, best_o = err, o
        return float(best_o), float(np.sqrt(best_err / max(len(starts), 1)))
    grid_off = 0.0
    if len(line_starts) > 8:
        grid_off, grid_err = fit_offset(line_starts, bar_dur)
        print(f"小节网格：相位 {grid_off:.2f}s（相对行起点 RMS 误差 {grid_err*1000:.0f} ms）")
    def snap_time(t):
        k = round((t - grid_off) / bar_dur)
        k = max(0, min(k, n_bars))
        return snap_off(k)
    def snap_off(k):
        return max(0.0, grid_off + k * bar_dur)

    # ---- 段落：先 snap 到（拟合出来的）小节线 ----
    sections = []
    raw_secs = ly["sections"]
    for si, s in enumerate(raw_secs):
        # 不 snap：段落边界取「首句起唱时刻」，比强行套小节线更贴合听感
        start, end = float(s["start"]), float(s["end"])
        vocal_end = float(s["lines_end"]) if s.get("lines_end") else end
        sections.append({"name": s["name"], "index": s.get("index", si),
                         "start": round(start, 2), "end": round(end, 2),
                         "vocal_end": round(vocal_end, 2),
                         "bars": round((end - start) / bar_dur, 2),
                         "bars_vocal": round((vocal_end - start) / bar_dur, 2),
                         "grid_start": round(snap_time(start), 2),
                         "lyrics": [(l["text"] if isinstance(l, dict) else l) for l in s["lines"]]})
    # 段落之间 >2 小节的空白 = 器乐间奏，单列一段
    inter = []
    for i, s in enumerate(sections):
        tail = s["vocal_end"]
        nxt = sections[i + 1]["start"] if i + 1 < len(sections) else dur
        if nxt - tail > 2 * bar_dur:
            inter.append({"name": "Interlude", "start": tail, "end": nxt,
                          "vocal_end": nxt, "bars": round((nxt - tail) / bar_dur, 2),
                          "lyrics": [], "index": None,
                          "bars_vocal": round((nxt - tail) / bar_dur, 2)})
    sections = sorted(sections + inter, key=lambda x: x["start"])
    for i, s in enumerate(sections):
        s["index"] = i

    # ---- 每段 × 每轨 的相对电平 ----
    SILENT = {k for k, v in ref.items() if v < -55}
    for s in sections:
        a = s["start"]
        b = s.get("vocal_end") or s["end"]
        i0, i1 = int(a * sr), min(int(b * sr), dur and len(next(iter(stems.values()))))
        s["levels"] = {}
        for k, x in stems.items():
            seg = x[i0:i1]
            s["levels"][k] = (round(rms_db(seg) - ref[k], 1) if (len(seg) and k not in SILENT)
                              else -99.0)
        # 本段和弦（取小节里出现最多的进行）
        bars = [b for b in st["bars"] if s["start"] <= b["start"] < s["end"]]
        chords = [b["chord"] for b in bars]
        s["chords"] = chords[:8]
        s["chord_top"] = [c for c, _ in Counter(chords).most_common(4)]

    # ---- 每小节 × 每轨 相对电平（热图） ----
    M = np.zeros((len(stems), n_bars), dtype=float)
    keys = list(stems)
    for bi in range(n_bars):
        i0, i1 = int(bi * bar_dur * sr), int(min((bi + 1) * bar_dur, dur) * sr)
        for si, k in enumerate(keys):
            if k in SILENT:
                M[si, bi] = -99.0      # 近静音轨不做相对电平（否则会被自己的噪声放大成"活跃"）
                continue
            seg = stems[k][i0:i1]
            M[si, bi] = rms_db(seg) - ref[k] if len(seg) else -60.0

    # ---- 图 ----
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        from matplotlib import font_manager
        for fp in ["/usr/share/fonts/opentype/noto/NotoSerifCJK-Regular.ttc",
                   "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc"]:
            if os.path.exists(fp):
                font_manager.fontManager.addfont(fp)
                matplotlib.rcParams["font.family"] = font_manager.FontProperties(fname=fp).get_name()
                break
        matplotlib.rcParams["axes.unicode_minus"] = False

        fig, ax = plt.subplots(figsize=(16, 0.55 * len(keys) + 2.2))
        im = ax.imshow(M, aspect="auto", cmap="magma", vmin=-30, vmax=0,
                       extent=[0, n_bars, len(keys) - 0.5, -0.5])
        ax.set_yticks(range(len(keys)))
        ax.set_yticklabels([LABEL.get(k, k) + ("（无）" if k in SILENT else "") for k in keys])
        ax.set_xlabel("小节（bar）")
        ax.set_title("配器地图：每小节的相对电平（0 dB = 该轨平均电平）")
        for i, s in enumerate(sections):
            x = s["start"] / bar_dur
            ax.axvline(x, color="cyan", lw=0.8, alpha=0.8)
            ax.text(x + 0.25, -0.85 - (i % 2) * 0.55, s["name"], color="cyan",
                    fontsize=7, rotation=0, va="top")
        cb = fig.colorbar(im, ax=ax, pad=0.01)
        cb.set_label("dB")
        fig.tight_layout()
        fig.savefig(f"{args.work}/arrangement.png", dpi=130)
        print(f"图 -> {args.work}/arrangement.png")
    except Exception as e:
        print("画图失败（跳过）:", e)

    json.dump({"duration": round(dur, 2), "bar_dur": round(bar_dur, 3),
               "grid_offset": round(grid_off, 3), "bpm": st["bpm_fit"],
               "key": st["key"], "stems": keys, "ref_rms_db": {k: round(v, 1) for k, v in ref.items()},
               "sections": sections},
              open(f"{args.work}/sections.json", "w", encoding="utf-8"), indent=2, ensure_ascii=False)

    # ---- Markdown 报告 ----
    def bar(rel):
        if rel <= -90:
            return "—"
        return "●" if rel > -6 else ("○" if rel > -15 else "·")
    lines = []
    lines.append(f"# 分析报告：{os.path.basename(args.work)}\n")
    lines.append(f"- 时长：{dur/60:.2f} 分（{dur:.1f} s）｜ {st['bpm_fit']:.1f} BPM（半速记谱）｜ 调性：{st['key']}")
    lines.append(f"- 小节：约 {n_bars} 个，每小节 {bar_dur:.2f} s（4 拍）；小节相位拟合误差 {globals().get('grid_err', 0)*1000:.0f} ms，故段落边界按「首句起唱」而非硬 snap 到小节线")
    lines.append(f"- 分轨：{len(keys)} 条 — " + "、".join(LABEL.get(k, k) for k in keys))
    lines.append("")
    lines.append("> ● 主奏电平　○ 中等　· 基本缺席")
    lines.append("")
    header = "| # | 段落 | 起止 | 时长 | 小节 | " + " | ".join(LABEL.get(k, k) for k in keys) + " | 和弦（前 8 小节） |"
    lines.append(header)
    lines.append("|" + "---|" * (6 + len(keys) + 1))
    for s in sections:
        cells = " | ".join(bar(s["levels"][k]) for k in keys)
        lines.append(f"| {s['index']} | {s['name']} | {s['start']:.1f}–{s['end']:.1f}s | "
                     f"{s['end']-s['start']:.1f}s | {s['bars']:.1f} | {cells} | "
                     f"{' '.join(s['chords'][:8])} |")
    lines.append("")
    lines.append("## 歌词与段落\n")
    for s in sections:
        lines.append(f"**{s['index']:02d} {s['name']}**（{s['start']:.1f}–{s['end']:.1f}s，{s['bars']:.1f} 小节）")
        for t in s["lyrics"]:
            lines.append(f"- {t}")
        lines.append("")
    open(f"{args.work}/report_sections.md", "w", encoding="utf-8").write("\n".join(lines))
    print(f"报告 -> {args.work}/report_sections.md")
    print("\n".join(lines[:12]))

if __name__ == "__main__":
    main()
