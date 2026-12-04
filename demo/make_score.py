#!/usr/bin/env python3
"""
从音频分析结果生成「合唱转录谱」：SATB 四声部 + 钢琴缩编 + 歌词，导出 MusicXML / MIDI / PDF。

流程：
  1. 读 SATB 四个 MIDI（choir_parts.py 的产物）与歌词时间轴（align_versions.py 的产物）
  2. 用「音乐起点 + 小节网格」把秒量化到 16 分音符
  3. 单声部化（每个声部同一时刻只留一个音）
  4. 套用谱面约束（第 1 页已知：前 4 小节只有钢琴，第 5–8 小节只有 T/B）
  5. 按歌词行分配音节
  6. 由四声部和声自动生成钢琴缩编
  7. 导出 MusicXML → 交给 MuseScore 渲染 PDF

⚠️ 这是**转录谱**，不是原谱：音高来自音频估计（存在谐波误判），只保证调性/节拍/
   段落/歌词对齐与录音一致。

用法:
  python3 make_score.py --work work/choir --out work/choir/score \
      --bpm 58.5 --t0 3.2 --bars 71 --constrain-first-page
"""
import argparse, json, os, subprocess, sys

import numpy as np

# ---------- 读 MIDI（带真实时间） ----------
def read_notes(path, bpm):
    import mido
    mid = mido.MidiFile(path)
    spb = 60.0 / bpm
    notes = []
    for tr in mid.tracks:
        t = 0; active = {}
        for msg in tr:
            t += msg.time
            if msg.type == "note_on" and msg.velocity > 0:
                active.setdefault(msg.note, []).append(t)
            elif msg.type == "note_off" or (msg.type == "note_on" and msg.velocity == 0):
                if active.get(msg.note):
                    st = active[msg.note].pop()
                    notes.append({"start": st / mid.ticks_per_beat * spb,
                                  "end": t / mid.ticks_per_beat * spb,
                                  "pitch": int(msg.note)})
    notes.sort(key=lambda n: n["start"])
    return notes

def monophonic(notes):
    """同一时刻只保留一个音：后开始的音截断前一个。"""
    out = []
    for n in notes:
        if out and n["start"] < out[-1]["end"]:
            out[-1]["end"] = max(out[-1]["start"] + 0.05, n["start"])
        out.append(dict(n))
    return [n for n in out if n["end"] - n["start"] > 0.06]

def quantize(notes, beat_dur, grid=0.25):
    """把秒量化到 grid 拍的网格上（以音乐起点为 0）。"""
    step = beat_dur * grid
    out = []
    for n in notes:
        s = round(n["start"] / step) * step
        e = round(n["end"] / step) * step
        if e <= s:
            e = s + step
        out.append({"start": s, "end": e, "pitch": n["pitch"]})
    # 去重（量化后可能完全重叠）
    seen = set(); uniq = []
    for n in out:
        key = (n["start"], n["pitch"])
        if key in seen:
            continue
        seen.add(key); uniq.append(n)
    return uniq

def bars_constraint(t0, bar_dur, first_page=True):
    """返回 (允许的最早小节, {小节: 允许的声部集合})。"""
    allow = {}
    min_bar = 1
    if first_page:
        # 第 1–4 小节：只有钢琴；第 5–8 小节：只有 T/B（来自公开谱第 1 页）
        for b in range(1, 5):
            allow[b] = set()
        for b in range(5, 9):
            allow[b] = {"T", "B"}
    return min_bar, allow

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", default="work/choir")
    ap.add_argument("--out", default="work/choir/score")
    ap.add_argument("--bpm", type=float, default=58.5)
    ap.add_argument("--t0", type=float, default=3.2, help="音乐起点（秒，扣掉开头现场声）")
    ap.add_argument("--bars", type=int, default=71)
    ap.add_argument("--constrain-first-page", action="store_true")
    ap.add_argument("--title", default="落叶归根（合唱转录谱）")
    ap.add_argument("--snap-scale", default=None,
                    help="把音高吸附到指定音阶（如 F:maj），去掉转录带来的无谓升降号")
    args = ap.parse_args()
    os.makedirs(args.out, exist_ok=True)

    from music21 import (stream, note as mnote, chord, meter, key, tempo, clef,
                         layout, metadata, dynamics, articulations, pitch as mpitch)
    snap = None
    if args.snap_scale:
        kname, mode = args.snap_scale.split(":")
        mode = {"maj": "major", "min": "minor"}.get(mode, mode)
        kobj = key.Key(kname, mode)
        scale_pcs = {q.pitchClass for q in kobj.getScale().pitches}

        def snap_pitch(m):
            pc = m % 12
            if pc in scale_pcs:
                return m
            best = min(scale_pcs, key=lambda c: min((pc - c) % 12, (c - pc) % 12))
            delta = best - pc
            return m + delta

    part_files = {"S": "part_S.mid", "A": "part_A.mid", "T": "part_T.mid", "B": "part_B.mid"}
    raw = {}
    for p, f in part_files.items():
        path = os.path.join(args.work, "parts", f)
        if not os.path.exists(path):
            sys.exit(f"缺少 {path}")
        raw[p] = read_notes(path, args.bpm)

    bar_dur = 4 * 60 / args.bpm
    beat_dur = 60 / args.bpm
    _, allow = bars_constraint(args.t0, bar_dur, args.constrain_first_page)

    # 歌词行
    lyr = json.load(open(os.path.join(args.work, "lyrics.json"), encoding="utf-8"))
    lines = [l for l in lyr["lines"] if l.get("start") is not None]

    parts_data = {}
    for p, notes in raw.items():
        notes = [n for n in notes if n["start"] >= args.t0]
        for n in notes:
            n["start"] -= args.t0
            n["end"] -= args.t0
        notes = monophonic(notes)
        notes = quantize(notes, beat_dur, grid=0.25)
        # 谱面约束
        kept = []
        for n in notes:
            bar = int(n["start"] / bar_dur) + 1
            if bar > args.bars:
                continue
            if args.constrain_first_page:
                ok = allow.get(bar)
                if ok is not None and p not in ok:
                    continue
            kept.append(n)
        parts_data[p] = kept
        print(f"{p}: {len(kept)} 个音（量化后）")

    # 音高吸附到指定音阶（去掉转录噪声带来的升降号）
    if args.snap_scale:
        for p in parts_data:
            for n in parts_data[p]:
                n["pitch"] = snap_pitch(n["pitch"])

    # 时间 → 四分音符长度（相对音乐起点）
    ql = lambda sec: sec / beat_dur

    # ---------- 组装乐谱 ----------
    sc = stream.Score()
    md = metadata.Metadata()
    md.title = args.title
    md.composer = "词曲：王力宏"
    md.arranger = "合唱改编：董磊（现场）；转录：音频分析流水线"
    md.copyright = "本谱由音频分析自动生成，仅用于研究；原曲版权归王力宏及权利人"
    sc.insert(0, md)

    PART_META = {
        "S": ("Soprano", clef.TrebleClef()),
        "A": ("Alto", clef.TrebleClef()),
        "T": ("Tenor", clef.Treble8vbClef()),
        "B": ("Bass", clef.BassClef()),
    }

    for p in "SATB":
        part = stream.Part(id=p)
        part.partName = PART_META[p][0]
        part.insert(0, PART_META[p][1])
        part.insert(0, meter.TimeSignature("4/4"))
        part.insert(0, key.Key("F"))
        if p == "S":
            part.insert(0, tempo.MetronomeMark(number=round(args.bpm, 1)))
            part.insert(0, dynamics.Dynamic("mp"))

        # 歌词分配：每行文字按该行时间窗内的音符依次填
        notes_in = parts_data[p]
        for ln in lines:
            s = ln["start"] - args.t0
            e = ln["end"] - args.t0
            sel = [n for n in notes_in if s - 0.05 <= n["start"] < e]
            chars = [c for c in ln["text"] if c.strip()]
            if not sel or not chars:
                continue
            if len(chars) >= len(sel):
                # 音符少：把多余的字合并到最后一个音
                per = [""] * len(sel)
                for i, c in enumerate(chars):
                    per[min(i, len(sel) - 1)] += c
            else:
                per = [chars[i] if i < len(chars) else "" for i in range(len(sel))]
            for n, txt in zip(sel, per):
                n.setdefault("lyric", []).append(txt)

        # 写入音符
        for n in notes_in:
            mn = mnote.Note(n["pitch"])
            st_q = round(ql(n["start"]) * 4) / 4
            bar_end = (int(st_q // 4) + 1) * 4
            dur_q = min(ql(n["end"] - n["start"]), bar_end - st_q)
            mn.quarterLength = max(0.25, round(dur_q * 4) / 4)
            n["st_q"] = st_q
            n["dur_q"] = max(0.25, round(dur_q * 4) / 4)
            for txt in n.get("lyric", []):
                mn.addLyric(txt)
            part.insert(st_q, mn)

        part.makeMeasures(inPlace=True)
        part.makeTies(inPlace=True)
        # 补齐到固定小节数（否则各声部小节数不一致，MuseScore 会拒绝导入）
        while len(part.getElementsByClass("Measure")) < args.bars:
            part.append(stream.Measure())
        sc.insert(0, part)

    # ---------- 钢琴缩编 ----------
    # 每拍取当拍所有声部的音：右手取最高 2 个、左手取最低 1 个
    total_beats = int(args.bars * 4)
    rh = stream.Part(id="PianoRH"); rh.partName = "Piano"
    lh = stream.Part(id="PianoLH"); lh.partName = "Piano"
    for pp in (rh, lh):
        pp.insert(0, clef.TrebleClef() if pp is rh else clef.BassClef())
        pp.insert(0, meter.TimeSignature("4/4"))
        pp.insert(0, key.Key("F"))
    rh.insert(0, clef.TrebleClef())

    all_notes = [(p, n) for p in "SATB" for n in parts_data[p]]
    for b in range(total_beats):
        t = b * beat_dur
        sounding = [n["pitch"] for _, n in all_notes if n["start"] <= t + 1e-6 < n["end"]]
        if not sounding:
            continue
        sounding.sort()
        rh_pitches = sorted(set(sounding[-2:]))
        lh_pitch = sounding[0] - 12
        on = float(b)   # 第 b 拍 = 第 b 个四分音符
        bar_end = (int(on // 4) + 1) * 4
        dur_q = min(1.0, bar_end - on)
        rh.insert(on, chord.Chord(rh_pitches, quarterLength=dur_q))
        lh.insert(on, mnote.Note(lh_pitch, quarterLength=dur_q))

    # 前奏（第 1–4 小节）：把音频里提取的钢琴旋律补进 RH，低八度补 LH
    intro = os.path.join(args.work, "piano_gaps", "p0", "melody.json")
    if os.path.exists(intro) and args.constrain_first_page:
        try:
            mel = json.load(open(intro, encoding="utf-8"))["events"]
            for e in mel:
                st = e["start"] + 3.0 - args.t0     # p0 的坐标从 3.0 s 起
                if st < 0 or st >= 4 * bar_dur:
                    continue
                off = round(st / beat_dur * 4) / 4
                bar_end = (int(off // 4) + 1) * 4
                dur = max(0.25, round(min((e["end"] - e["start"]) / beat_dur, bar_end - off) * 4) / 4)
                rh.insert(off, mnote.Note(int(e["pitch"]), quarterLength=dur))
                lh.insert(off, mnote.Note(int(e["pitch"]) - 12, quarterLength=dur))
            print(f"前奏钢琴旋律：补入 {len(mel)} 个音")
        except Exception as ex:
            print("前奏补入失败:", ex)

    for pp in (rh, lh):
        pp.makeMeasures(inPlace=True)
        pp.makeTies(inPlace=True)
        while len(pp.getElementsByClass("Measure")) < args.bars:
            pp.append(stream.Measure())
        if pp is rh:
            pass
        sc.insert(0, pp)

    # 导出给 AI 歌声合成用的音符表（含歌词）
    export = []
    for pkey in "SATB":
        for n in parts_data[pkey]:
            export.append({"part": pkey,
                           "start_q": round(float(n.get("st_q", 0)), 4),
                           "dur_q": round(float(n.get("dur_q", 0)), 4),
                           "pitch": int(n["pitch"]),
                           "lyric": (n.get("lyric") or [""])[0] if n.get("lyric") else ""})
    json.dump({"bpm": args.bpm, "bars": args.bars, "notes": export},
              open(os.path.join(args.out, "score_notes.json"), "w", encoding="utf-8"),
              indent=1, ensure_ascii=False)

    # 声部大括号 + 钢琴大谱表
    try:
        choir_group = layout.StaffGroup([sc.parts[i] for i in range(4)],
                                        name="Choir", symbol="bracket", barTogether=True)
        piano_group = layout.StaffGroup([sc.parts[4], sc.parts[5]],
                                        name="Piano", symbol="brace", barTogether=True)
        sc.insert(0, choir_group)
        sc.insert(0, piano_group)
    except Exception as e:
        print("staff group skipped:", e)

    # 段落排练记号
    try:
        import math
        for sec in lyr.get("sections", []):
            bar = int(round((sec["start"] - args.t0) / bar_dur)) + 1
            if 1 <= bar <= args.bars:
                from music21 import expressions as _expr
                rm = _expr.RehearsalMark(sec["name"])
                sc.parts[0].measure(bar).insert(0, rm)
    except Exception as e:
        print("rehearsal mark skipped:", e)

    xml = os.path.join(args.out, "choir_score.musicxml")
    midi = os.path.join(args.out, "choir_score.mid")
    sc.write("musicxml", fp=xml)
    sc.write("midi", fp=midi)
    print("写出:", xml, midi)
    print("小节数:", args.bars, "｜ 速度:", args.bpm, "｜ 调:", "F")

if __name__ == "__main__":
    main()
