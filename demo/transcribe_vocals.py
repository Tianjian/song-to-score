#!/usr/bin/env python3
"""
用 faster-whisper 转写人声轨，输出带词级时间戳的 JSON（供歌词对齐用）。

用法:
  python3 transcribe_vocals.py vocals.wav --out whisper.json --model small
"""
import argparse, json, sys

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("audio")
    ap.add_argument("--out", default="whisper.json")
    ap.add_argument("--model", default="small")
    ap.add_argument("--lang", default="zh")
    ap.add_argument("--no-vad", action="store_true")
    ap.add_argument("--prompt", default=None)
    ap.add_argument("--beam", type=int, default=5)
    args = ap.parse_args()

    import librosa
    from faster_whisper import WhisperModel

    # 用 librosa 解码（faster-whisper 的 av 解码与 av 19 不兼容），直接喂 float32 数组
    y, _sr = librosa.load(args.audio, sr=16000, mono=True)
    model = WhisperModel(args.model, device="cpu", compute_type="int8", cpu_threads=8)
    segments, info = model.transcribe(
        y, language=args.lang, beam_size=5,
        vad_filter=True, vad_parameters=dict(min_silence_duration_ms=300),
        word_timestamps=True, condition_on_previous_text=False,
    )
    segs = []
    for s in segments:
        segs.append({
            "start": round(s.start, 2), "end": round(s.end, 2),
            "text": s.text.strip(),
            "words": [{"start": round(w.start, 2), "end": round(w.end, 2),
                       "text": w.word} for w in (s.words or [])],
        })
    out = {"audio": args.audio, "language": info.language,
           "duration": round(info.duration, 2), "model": args.model, "segments": segs}
    json.dump(out, open(args.out, "w", encoding="utf-8"), indent=2, ensure_ascii=False)
    print(f"{len(segs)} 段 -> {args.out}")
    for s in segs[:12]:
        print(f"  {s['start']:7.2f}-{s['end']:7.2f}  {s['text']}")

if __name__ == "__main__":
    main()
