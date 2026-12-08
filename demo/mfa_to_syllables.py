#!/usr/bin/env python3
"""
解析 MFA 输出的 TextGrid，得到「逐字时间戳」（在独唱版时间轴上）。

MFA 对中文的行为：词典把汉字映射到拼音音素，词层（words）的标签就是汉字。
这里只读词层，把字符按区间还原成时间戳。

用法:
  python3 mfa_to_syllables.py mfa_out_dir corpus_dir lyrics.json --out syllables.json --pad 0.05
"""
import argparse, json, os, re

def parse_textgrid(path):
    txt = open(path, encoding="utf-8").read()
    # 提取 tiers：item [n]: ... name = "words" ... intervals
    items = re.split(r'item \[\d+\]:', txt)[1:]
    tiers = {}
    for it in items:
        m = re.search(r'name = "([^"]+)"', it)
        if not m:
            continue
        name = m.group(1)
        ivs = []
        for im in re.finditer(r'xmin = ([\d.]+)\s*xmax = ([\d.]+)\s*text = "([^"]*)"', it, re.S):
            a, b, t = float(im.group(1)), float(im.group(2)), im.group(3).strip()
            if t:
                ivs.append((a, b, t))
        tiers[name] = ivs
    return tiers

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("textgrid_dir")
    ap.add_argument("corpus_dir")
    ap.add_argument("lyrics")
    ap.add_argument("--out", default="syllables.json")
    ap.add_argument("--pad", type=float, default=0.05)
    args = ap.parse_args()

    lyr = json.load(open(args.lyrics, encoding="utf-8"))
    lines = [l for l in lyr["lines"] if l.get("start") is not None]

    out = []
    for i, line in enumerate(lyr["lines"]):
        if line.get("start") is None:
            continue
        name = f"line_{i:03d}"
        tg = os.path.join(args.textgrid_dir, name + ".TextGrid")
        if not os.path.exists(tg):
            continue
        tiers = parse_textgrid(tg)
        ivs = tiers.get("words") or tiers.get("phones") or []
        offset = max(0.0, line["start"] - args.pad)
        for a, b, text in ivs:
            chars = [c for c in text if c.strip()]
            if not chars:
                continue
            # 一个词可能包含多个汉字：均分区间
            n = len(chars)
            for k, ch in enumerate(chars):
                s = offset + a + (b - a) * k / n
                e = offset + a + (b - a) * (k + 1) / n
                out.append({"char": ch, "start": round(s, 3), "end": round(e, 3),
                            "line": int(line.get("line", i))})
    out.sort(key=lambda x: x["start"])
    json.dump({"source": args.textgrid_dir, "syllables": out},
              open(args.out, "w"), indent=1, ensure_ascii=False)
    print(f"{len(out)} 个音节带时间戳 -> {args.out}")
    if out:
        print("样例:", [(x["char"], x["start"]) for x in out[:8]])

if __name__ == "__main__":
    main()
