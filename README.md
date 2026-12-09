# 从录音到谱面与 AI 人声 · 音频逆向工程工具链

> 一套**全本地、全命令行、零 GUI**的音频逆向工程流水线：
> 把一段演出录音拆成人声/伴奏/声部，对齐歌词，还原成可编辑的 **MusicXML 谱**，再用 **DiffSinger** 唱出来。
> 工具链与曲目无关；仓库里的两个案例只是验证。

![配器地图](cases/02-choir-performance/arrangement.png)

---

## 这个仓库是什么

1. **工具链**：分轨 → 结构/段落 → 歌词对齐 → 声部转录 → 谱面 → 钢琴/人声合成 → 混音。
   20 个脚本，全部可用命令行驱动，不依赖 GUI、不需要 root、不调用云 API。
2. **验证案例**：两个真实录音（单人演唱 / 合唱现场）跑通全流程，保留分析产物、谱面与音频，
   并记录每一步的实测数字与翻车点。

> 曲目信息只出现在 `cases/` 内；工具链与文档保持通用。

## 验证案例

| 案例 | 素材 | 关键结论 | 产物 |
|---|---|---|---|
| [`cases/01-solo-recording`](cases/01-solo-recording/) | 现场/手机录制，3:58，窄带 | 人声/伴奏可分离；鼓/贝斯因素材带宽只剩残渣 | 分轨、48 行 LRC、段落表、配器地图、报告 |
| [`cases/02-choir-performance`](cases/02-choir-performance/) | 国家大剧院现场，4:55，窄带 | 复音素材 ASR 失效 → 用两版 DTW 迁移歌词；声部用**乐理推断**（频率切分解决不了混叠） | 转录谱 + 乐理推断谱（PDF/MusicXML）、AI 人声、A/B 对比 |

两案共有的一条结论：**素材带宽决定分轨上限**——8 kHz 以上能量 <0.1% 的录音，鼓/贝斯的信息本来就不存在。

## 流水线

```
任意录音 (mp4/mp3/wav)
   │ ffmpeg
   ▼
 wav ──demucs──> {vocals, piano/other, drums, bass}
   │
   ├─ 结构/段落/和弦 ── analyze_structure.py / analyze_song.py
   ├─ 歌词对齐 ─────── transcribe_vocals + align_lyrics（单版本）
   │                   或 align_versions（复音素材，DTW 版本迁移）
   ├─ 声部转录 ─────── choir_parts.py（SATB 近似）/ voice_parts.py
   ▼
歌词逐字对齐（MFA 强制对齐）──> 用歌词原文补齐（每声部每句完整）
   │
   ▼
乐理推断 SATB（harmonize.py：和弦音 + 声部进行规则）
   │
   ▼
MusicXML（satb_score.py：32 分量化 + 四声部同字 + 钢琴伴奏）
   │
   ├─ MuseScore 无头排版 ──> PDF
   ├─ MuseScore/FluidSynth ─> 合唱 aah + 钢琴音频（score_to_audio.py）
   └─ OpenUtau + DiffSinger ─> 唱出歌词的人声（score_to_vocal.py）
                                   │
                                   ▼
                       混音/母带（mix_vocal_piano.py / mix_parts.py）
```

命令与产物契约：[`docs/PIPELINE.md`](docs/PIPELINE.md)。

## 仓库结构

```
.
├── README.md               # 本文件：项目总览
├── toolchain.md            # 工具链手册（评分模型 + 20+ 实测坑）
├── hybrid-plan.md          # 传统合成器 × AI API 的组合方案
├── docs/
│   ├── ANALYSIS-LOG.md     # 分析过程：阶段、数字、v3→v5 迭代
│   ├── LESSONS.md          # 经验清单（坑 + 规则）
│   ├── PIPELINE.md         # 流水线命令与输出契约
│   └── tool-research.md    # Linux 音乐工具的 agent 友好度调研
├── research/               # 四份深度调研（分离/结构/转谱/云 API）
├── demo/                   # 全部脚本（.py/.sh）
└── cases/
    ├── README.md           # 案例说明与曲目信息
    ├── 01-solo-recording/  # 单声部案例
    └── 02-choir-performance/  # 复音/合唱案例
```

## 快速开始

```bash
# 1) 环境（两个 venv + 无 root 音频工具）
bash demo/setup_audio_env.sh
bash demo/setup_localroot.sh

# 2) 以任意一首歌为例：分离 → 结构 → 歌词 → 谱面
cd demo
python -m demucs -n htdemucs -j 4 -o work/mycase/sep work/mycase/song.wav
python analyze_structure.py work/mycase/instrumental.wav --json work/mycase/structure.json --bpm-div 2
python transcribe_vocals.py work/mycase/sep/htdemucs/song/vocals.wav --out work/mycase/whisper.json
python align_lyrics.py work/mycase/lyrics.txt work/mycase/whisper.json --out work/mycase/lyrics.json
python make_score.py --work work/mycase --out work/mycase/score --bpm 64 --bars 84
```

分阶段命令见 [`docs/PIPELINE.md`](docs/PIPELINE.md)；`make check` 可做语法自检。

## 工具链能力

| 输入 | 处理 | 输出 |
|---|---|---|
| 任意 mp4/mp3/wav | 分离（demucs）、结构、和弦、歌词 | `stems/`、`structure.json`、`lyrics.json/lrc` |
| 单声部人声 | ASR + 字级对齐 | 逐行时间轴，误差 ~0.1 s |
| 复音/合唱 | DTW 版本迁移（无需 ASR） | 同上，跨版本对齐 |
| 和弦录音 | 多音高显著性 → 音域归属 | SATB 每声部 MIDI |
| 音符+歌词 | MusicXML 生成 + MuseScore 排版 | PDF / MusicXML / MIDI |
| 歌词 | MFA 强制对齐 + 原文补齐 | 逐字时间戳，四声部每句完整 |
| 谱面 | MuseScore 音源 / DiffSinger | 合唱 aah + 钢琴，或唱出歌词的 AI 人声 |
| AI 人声 + 伴奏 | 分轨 EQ/声像/电平 + loudnorm | 成品 mp3/wav |

## 两条制谱路线

| 路线 | 做法 | 适用 |
|---|---|---|
| **音高转录** | 多音高显著性 → 逐音归属声部 | 单声部/声部不重叠；快，但重叠处不可靠 |
| **乐理推断** | 单声部参考旋律 + DTW 对齐 + 声部存在性 + 和弦/声部进行规则生成 | 复音/合唱；误差从「音高检测」降为「和弦判断」 |

复音素材**不要**用频率切分"分离声部"——音域重叠时切出来的每一段都是混合信号。见 [`toolchain.md`](toolchain.md) §5.1.6。

## 关键发现（都来自实测）

1. **素材决定上限**：窄带现场录音（8 kHz 以上 <0.1%）的鼓/贝斯分轨只能到"残渣级"，不是算法问题。
2. **DAW 不等于可自动化**：能一条命令渲染整张工程的只有 REAPER / LMMS；Ardour 要靠 `ardour8-export`，且没有 `--no-gui`。
3. **复音素材做不了 ASR**：合唱版 Whisper 只出 9 段、一段横跨 90 秒；两版 DTW 对齐迁移歌词，首句误差 0.06 s。
4. **"重新编配"最便宜的实现是改 program_change**：同一份 MIDI 换 GM 音色，结构零变化、0.2 s 渲完。
5. **AI 人声的门槛不是模型而是依赖**：DiffSinger 声库必须有 `dsdur/`、声码器要单独装、音素器要指定、引擎按 120 BPM 播放（tick 要换算）。
6. **对齐要分两层看**：音频时间轴对齐良好（中位残差 0.02 s），谱面节拍网格只是近似（小节相位 RMS ~1 s）。
7. **逐字时间要靠强制对齐**：复音 ASR 不可用，MFA 在单声部上 47 s 拿到 341 个音节区间，歌词才不再「串行」。
8. **渲染链路的坑比模型多**：music21 直出 MIDI 是坏的、速度标记不进小节就按 120 BPM 渲、量化时丢 `char` 就丢字。

## 已知限制

- **音高来自转录**：复音和声有谐波误判 → 可能唱错音；根治需要「符号引导转录」（用真实谱约束候选音）
- **音色有限**：完整可用的免费 DiffSinger 声库很少；多声部目前靠 formant 偏移 + 声像区分
- **钢琴是生成的和声织体**，不是原谱钢琴声部
- 谱面小节相位与恒定速度假设可继续改进（tempo map）

## 文档

| 文件 | 内容 |
|---|---|
| [`docs/ANALYSIS-LOG.md`](docs/ANALYSIS-LOG.md) | 分析过程：7 个阶段、实测数字、v3→v5 迭代 |
| [`CHANGELOG.md`](CHANGELOG.md) | 版本演进与发布说明 |
| [`docs/LESSONS.md`](docs/LESSONS.md) | **经验清单**：9 类坑 + 可复用规则 |
| [`docs/PIPELINE.md`](docs/PIPELINE.md) | 各阶段命令与输出契约 |
| [`toolchain.md`](toolchain.md) | 工具链手册：评分模型、实测坑、AI 歌声链路 |
| [`docs/tool-research.md`](docs/tool-research.md) | 工具清单与云 API 对照 |
| [`hybrid-plan.md`](hybrid-plan.md) | 传统合成器 × AI API 的组合方案 |

## 版本演进

| 版本 | 内容 |
|---|---|
| `v0.1.0` | 初版：分轨 → 结构 → 歌词 → 谱面 → 音频（音高转录路线） |
| `v0.1.1` | 通用化：曲目相关全部收进 `cases/`，工具链与文档去曲目化 |
| **`v0.2.0`** | 乐理推断 SATB、MFA 强制对齐、歌词原文补齐（四声部完整）、钢琴伴奏补全、经验清单 |

## 许可

代码 MIT（见 `LICENSE`）。`cases/` 下的谱面与音频是录音的衍生转录，**仅供研究**；
原曲词曲版权归各自权利人，声库/音源版权归各自作者。
