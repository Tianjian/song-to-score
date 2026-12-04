#!/usr/bin/env python3
"""
用 OpenUtau 引擎（DiffSinger 声库）把音符表渲染成歌声。

输入：make_score.py 导出的 score_notes.json（每音带 part / start_q / dur_q / pitch / lyric）
输出：vocal.wav（四声部混在一条轨里；要分轨就按 part 分别渲染）

原理：openutau-mcp 把 OpenUtau.Core 的渲染管线做成 MCP 工具，
这里用 stdio JSON-RPC 直接驱动：create_project → add_track → add_notes → render。

用法:
  python3 score_to_vocal.py score_notes.json --out out/vocal [--singer "多语言"] [--parts SATB]
"""
import argparse, json, os, select, subprocess, sys, time

TICKS = 480  # USTX 每拍 tick 数

class Mcp:
    def __init__(self, engine, env):
        self.p = subprocess.Popen([engine], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  stderr=subprocess.PIPE, env=env, text=True, bufsize=1)
        self.id = 0

    def send(self, obj):
        self.p.stdin.write(json.dumps(obj, ensure_ascii=False) + "\n")
        self.p.stdin.flush()

    def recv(self, timeout=600):
        r, _, _ = select.select([self.p.stdout], [], [], timeout)
        if not r:
            raise TimeoutError("MCP 响应超时")
        return json.loads(self.p.stdout.readline())

    def call(self, name, args, timeout=600):
        self.id += 1
        self.send({"jsonrpc": "2.0", "id": self.id, "method": "tools/call",
                   "params": {"name": name, "arguments": args}})
        while True:
            msg = self.recv(timeout)
            if msg.get("id") != self.id:
                continue
            if "error" in msg:
                raise RuntimeError(f"{name} 失败: {msg['error']}")
            content = msg["result"].get("content", [])
            text = "".join(c.get("text", "") for c in content if c.get("type") == "text")
            return text

    def init(self):
        self.send({"jsonrpc": "2.0", "id": 0, "method": "initialize", "params": {
            "protocolVersion": "2024-11-05", "capabilities": {},
            "clientInfo": {"name": "score-to-vocal", "version": "1"}}})
        self.recv(60)
        self.send({"jsonrpc": "2.0", "method": "notifications/initialized"})

    def close(self):
        try:
            self.p.terminate()
        except Exception:
            pass

def merge_same_pitch(notes, gap_ticks=150):
    """同一音高、相邻很近的音符合并成一个长音，减少"字被重复咬"的听感。"""
    if not notes:
        return notes
    notes = sorted(notes, key=lambda n: n["pos_tick"])
    out = [dict(notes[0])]
    for n in notes[1:]:
        prev = out[-1]
        if n["tone"] == prev["tone"] and n["pos_tick"] - (prev["pos_tick"] + prev["dur_tick"]) <= gap_ticks:
            prev["dur_tick"] = max(prev["dur_tick"], n["pos_tick"] + n["dur_tick"] - prev["pos_tick"])
            if prev.get("lyric") in (None, "", "a"):
                prev["lyric"] = n.get("lyric", prev.get("lyric"))
        else:
            out.append(dict(n))
    return out

def split_lyric(notes):
    """把「这样开始走」这种多字音符拆成等长单字音符，便于逐字发音。"""
    out = []
    for n in notes:
        lyr = n.get("lyric") or "a"
        lyr = "".join(ch for ch in lyr if ch.strip()) or "a"
        if len(lyr) <= 1:
            out.append({**n, "lyric": lyr})
            continue
        per = n["dur_tick"] // len(lyr)
        if per < 30:
            out.append({**n, "lyric": lyr[0]})
            continue
        for i, ch in enumerate(lyr):
            out.append({"lyric": ch, "tone": n["tone"],
                        "pos_tick": n["pos_tick"] + i * per,
                        "dur_tick": per if i < len(lyr) - 1 else n["dur_tick"] - i * per})
    return out

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("notes_json")
    ap.add_argument("--out", default="out/vocal")
    ap.add_argument("--singer", default="Chiaki")
    ap.add_argument("--engine", default="tools/oumcp/OpenUtauMcp")
    ap.add_argument("--home", default="tools/ouhome")
    ap.add_argument("--parts", default="SATB")
    ap.add_argument("--name", default="落叶归根-合唱")
    ap.add_argument("--phonemizer", default="DIFFS ZH")
    ap.add_argument("--gender", default="S:0.18,A:0.06,T:-0.08,B:-0.18",
                    help="各声部 formant 偏移（gen 参数），逗号分隔")
    args = ap.parse_args()
    os.makedirs(args.out, exist_ok=True)

    data = json.load(open(args.notes_json, encoding="utf-8"))
    bpm = data["bpm"]
    by_part = {}
    for n in data["notes"]:
        if n["part"] not in args.parts:
            continue
        by_part.setdefault(n["part"], []).append(n)

    env = dict(os.environ,
               DOTNET_SYSTEM_GLOBALIZATION_INVARIANT="1",
               OPENUTAU_MCP_HOME=os.path.abspath(args.home),
               LD_LIBRARY_PATH=os.path.abspath(os.path.dirname(args.engine)) + ":" +
                               os.environ.get("LD_LIBRARY_PATH", ""))
    cli = Mcp(os.path.abspath(args.engine), env)
    cli.init()
    print(cli.call("create_project", {"name": args.name, "bpm": bpm,
                                      "output_dir": os.path.abspath(args.out)}))
    print(cli.call("list_voicebanks", {})[:300])

    # 引擎实际按 120 BPM 播放（create_project 的 bpm 不改变时间轴），
    # 因此把「四分音符位置」换算成 120 BPM 下的 tick：tick = q * 480 * (120/bpm)
    tick_scale = 120.0 / bpm
    print(f"tick scale {tick_scale:.4f}（引擎 120 BPM / 谱面 {bpm} BPM）")
    gen_map = {}
    if args.gender:
        for kv in args.gender.split(","):
            k, v = kv.split(":")
            gen_map[k.strip()] = float(v)
    for i, part in enumerate([p for p in "SATB" if p in by_part]):
        notes = []
        for n in by_part[part]:
            notes.append({"lyric": n.get("lyric") or "a", "tone": int(n["pitch"]),
                          "pos_tick": int(round(n["start_q"] * TICKS * tick_scale)),
                          "dur_tick": max(60, int(round(n["dur_q"] * TICKS * tick_scale)))})
        notes = merge_same_pitch(notes)
        notes = split_lyric(notes)
        print(cli.call("add_track", {"singer": args.singer, "name": part,
                                     "phonemizer": args.phonemizer})[:200])
        r = cli.call("add_notes", {"track_no": i, "part_name": part, "notes": notes})
        print(part, "notes:", len(notes), r[:160])
        # 音色差异化：给每个音设 gen（formant 偏移）
        g = gen_map.get(part, 0.0)
        if g:
            for n in notes:
                cli.call("set_note_expression", {"track_no": i, "part_name": part,
                                                 "pos_tick": n["pos_tick"], "abbr": "gen", "value": g})
            print(f"  {part}: gen={g:+.2f} 已设置 {len(notes)} 个音")

    wav = os.path.abspath(os.path.join(args.out, "vocal.wav"))
    print(cli.call("render", {"path": wav}, timeout=1800)[:400])
    cli.close()
    print("渲染完成:", wav, os.path.getsize(wav) if os.path.exists(wav) else "缺失")

if __name__ == "__main__":
    main()
