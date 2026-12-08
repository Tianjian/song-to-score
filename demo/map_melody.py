#!/usr/bin/env python3
"""
把参考版本的旋律音符映射到目标版本时间轴（用 version_map.py 的映射表）。

流程：参考版旋律 → 只保留落在参考版歌词行内的音 → 查表映射时间 →
      按 DTW 估计的移调平移音高 → 只保留落在目标版歌词行内的音。

用法:
  python3 map_melody.py melody_solo.json version_map.json \
      --ref-lyrics ref_lyrics.json --target-lyrics target_lyrics.json \
      --out melody_target.json
"""
import argparse, json

def in_windows(t, windows, pad=0.25):
    return any(a - pad <= t <= b + pad for a, b in windows)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("melody")
    ap.add_argument("vmap")
    ap.add_argument("--ref-lyrics", required=True)
    ap.add_argument("--target-lyrics", required=True)
    ap.add_argument("--out", default="melody_target.json")
    ap.add_argument("--transpose", type=int, default=None,
                    help="半音；缺省用 DTW 估计值（负号=目标更低）")
    args = ap.parse_args()

    mel = json.load(open(args.melody, encoding="utf-8"))
    vm = json.load(open(args.vmap, encoding="utf-8"))
    ref_ly = json.load(open(args.ref_lyrics, encoding="utf-8"))
    tgt_ly = json.load(open(args.target_lyrics, encoding="utf-8"))

    semis = args.transpose if args.transpose is not None else -int(vm["transpose_semitones"])
    step = vm["step"]
    table = vm["map"]

    def to_target(t):
        i = int(round(t / step))
        if i < 0 or i >= len(table):
            return None
        return table[i]

    ref_windows = [(l["start"], l["end"]) for l in ref_ly["lines"] if l.get("start") is not None]
    tgt_windows = [(l["start"], l["end"]) for l in tgt_ly["lines"] if l.get("start") is not None]

    out = []
    dropped_ref = dropped_map = dropped_tgt = 0
    for n in mel["notes"]:
        if not in_windows(n["start"], ref_windows):
            dropped_ref += 1; continue
        ts = to_target(n["start"])
        te = to_target(n["end"])
        if ts is None:
            dropped_map += 1; continue
        if te is None or te <= ts:
            te = ts + max(0.08, n["end"] - n["start"])
        if not in_windows(ts, tgt_windows):
            dropped_tgt += 1; continue
        out.append({"start": round(ts, 3), "end": round(te, 3),
                    "midi": int(n["midi"]) + semis,
                    "src_start": n["start"], "char": n.get("char")})

    out.sort(key=lambda n: n["start"])
    json.dump({"source": args.melody, "map": args.vmap, "transpose": semis,
               "notes": out}, open(args.out, "w"), indent=1, ensure_ascii=False)
    print(f"保留 {len(out)} 音（丢弃：非歌词段 {dropped_ref}、无映射 {dropped_map}、目标无歌词 {dropped_tgt}）"
          f"，移调 {semis:+d} -> {args.out}")

if __name__ == "__main__":
    main()
