#!/usr/bin/env python3
"""
把 MusicXML 谱面渲染成音频：合唱（S/A/T/B）+ 钢琴伴奏，分轨输出。

流程：
  1. music21 读 MusicXML，给各声部指定音色（SATB = Choir Aahs，钢琴 = Acoustic Grand）
  2. 导出三个 MusicXML：full / choir / piano
  3. MuseScore 4 无头渲染成 wav（用 MS Basic 音源）
  4. ffmpeg 混音 + loudnorm 到 -14 LUFS + mp3

用法：
  python3 score_to_audio.py score.musicxml --out out/score_audio [--lufs -14]
"""
import argparse, json, os, subprocess, sys

def sh(cmd, **kw):
    r = subprocess.run(cmd, capture_output=True, text=True, **kw)
    if r.returncode != 0:
        sys.exit(f"命令失败: {' '.join(cmd)}\n{r.stderr[-800:]}")
    return r

def midi_variant(src, dst, keep="all", base=0):
    """从整谱 MIDI 生成变体：只保留需要的轨，并给每轨分配独立通道/音色。

    choir = 前 4 个有声轨 → Choir Aahs(52)；piano = 后 2 轨 → Acoustic Grand(0)。
    MIDI 的绝对时间轴是正确的（MusicXML 的小节长度有历史遗留问题）。
    """
    import mido
    m = mido.MidiFile(src)
    note_tracks = [i for i, tr in enumerate(m.tracks)
                   if any(msg.type == "note_on" and msg.velocity > 0 for msg in tr)]
    sel = []
    if keep in ("all", "choir"):
        sel += [(i, 52) for i in note_tracks[:4]]
    if keep in ("all", "piano"):
        sel += [(i, 0) for i in note_tracks[4:6]]
    out = mido.MidiFile(ticks_per_beat=m.ticks_per_beat)
    meta = mido.MidiTrack(); out.tracks.append(meta)
    for idx, (ti, prog) in enumerate(sel):
        ch = base + idx
        nt = mido.MidiTrack(); out.tracks.append(nt)
        nt.append(mido.Message("program_change", program=prog, channel=ch, time=0))
        nt.append(mido.MetaMessage("track_name", name=f"part{idx}", time=0))
        pending = 0   # 被跳过的消息也要把 delta 累计给下一个音，否则时间轴会整体压缩
        for msg in m.tracks[ti]:
            if msg.type in ("note_on", "note_off", "control_change", "pitchwheel"):
                m2 = msg.copy(channel=ch)
                m2.time = msg.time + pending
                pending = 0
                out.tracks[-1].append(m2)
            else:
                pending += msg.time
    # 速度/拍号等 meta 必须从原曲继承，否则会按默认 120 BPM 渲染
    for tr in m.tracks:
        for msg in tr:
            if msg.type in ("set_tempo", "time_signature", "key_signature"):
                meta.append(msg.copy())
    meta.sort(key=lambda msg: 0)  # 保持原有顺序（delta 相对轨道起点）
    out.save(dst)

def mscore_render(xml_path, out_path, ms_app, env):
    cmd = [ms_app, "-o", out_path, xml_path]
    r = subprocess.run(cmd, env=env, capture_output=True, text=True)
    if r.returncode != 0 or not os.path.exists(out_path):
        sys.exit(f"MuseScore 渲染失败 ({r.returncode}): {' '.join(cmd)}\n{r.stderr[-500:]}")
    return out_path

def loudness(path):
    r = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", path,
                        "-af", "loudnorm=I=-14:TP=-1.5:LRA=11:print_format=json", "-f", "null", "-"],
                       capture_output=True, text=True)
    import re
    m = re.search(r'\{\s*"input_i".*?\}', r.stderr, re.S)
    if not m:
        return {}
    d = json.loads(m.group(0))
    return {"lufs": float(d["input_i"]), "true_peak": float(d["input_tp"])}

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("musicxml", help="MusicXML 路径（同名 .mid 用于渲染）")
    ap.add_argument("--out", default="out/score_audio")
    ap.add_argument("--ms-app", default="tools/squashfs-root/AppRun")
    ap.add_argument("--lufs", type=float, default=-14.0)
    args = ap.parse_args()
    os.makedirs(args.out, exist_ok=True)

    env = dict(os.environ, QT_QPA_PLATFORM="offscreen", SKIP_LIBJACK="1")
    env["SQUASHFS_ROOT"] = os.path.abspath(os.path.join(os.path.dirname(args.ms_app), "..", "squashfs-root"))

    src = os.path.abspath(args.musicxml)
    variants = {}
    src_mid = os.path.splitext(src)[0] + ".mid"
    if not os.path.exists(src_mid):
        sys.exit(f"需要与 MusicXML 同名的 MIDI: {src_mid}")
    for name in ("full", "choir", "piano"):
        mid = os.path.join(args.out, f"{name}.mid")
        midi_variant(src_mid, mid, keep=("all" if name == "full" else name))
        wav = os.path.join(args.out, f"{name}.wav")
        mscore_render(mid, wav, args.ms_app, env)
        variants[name] = wav
        print(f"[{name}] -> {wav}")

    # 混音：合唱 + 钢琴，人声略靠前
    mix = os.path.join(args.out, "mix_raw.wav")
    sh(["ffmpeg", "-y", "-loglevel", "error",
        "-i", variants["choir"], "-i", variants["piano"],
        "-filter_complex", "[0:a]volume=0dB[c];[1:a]volume=-3dB[p];[c][p]amix=inputs=2:normalize=0",
        "-ar", "48000", "-ac", "2", mix])

    final = os.path.join(args.out, "choir_piano.wav")
    sh(["ffmpeg", "-y", "-loglevel", "error", "-i", mix,
        "-af", f"loudnorm=I={args.lufs}:TP=-1.5:LRA=11", "-ar", "48000", "-c:a", "pcm_s24le", final])
    final_mp3 = os.path.join(args.out, "choir_piano.mp3")
    sh(["ffmpeg", "-y", "-loglevel", "error", "-i", final, "-c:a", "libmp3lame", "-b:a", "320k", final_mp3])

    def dur(p):
        r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                            "-of", "default=nw=1:nk=1", p], capture_output=True, text=True)
        return round(float(r.stdout.strip()), 2)

    manifest = {
        "source": src,
        "outputs": {k: {"file": os.path.basename(v), "duration_sec": dur(v)} for k, v in variants.items()},
        "mix": {"file": os.path.basename(final), "duration_sec": dur(final),
                "mp3": os.path.basename(final_mp3), **loudness(final)},
        "instruments": {"SATB": "Choir Aahs (GM 53)", "Piano": "Acoustic Grand (GM 1)"},
    }
    json.dump(manifest, open(os.path.join(args.out, "manifest.json"), "w"), indent=2, ensure_ascii=False)
    print(json.dumps(manifest, ensure_ascii=False, indent=2))

if __name__ == "__main__":
    main()
