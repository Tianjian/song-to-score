# 落叶归根 · 从现场录音到合唱谱与 AI 人声

> 一个**全本地、全命令行**的音频逆向工程案例：把一段现场演出录像，拆成人声/伴奏/声部，
> 对齐歌词，还原成可编辑的 **MusicXML 合唱谱**，再用 **DiffSinger** 唱出来。
> 零云 API、零 GUI、零 root。

![配器地图](analysis/落叶归根-合唱版/arrangement.png)

---

## 这个仓库是什么

两条线合在一起：

1. **案例**：对王力宏《落叶归根》的两个版本（单人演唱录像 / 国家大剧院合唱）做完整分析——
   分轨、结构、歌词、声部、谱面、音频合成。
2. **工具链**：把上面每一步做成可复用的脚本，并记录每个工具的「agent 友好度」评测
   （见 [`docs/tool-research.md`](docs/tool-research.md) 与 [`toolchain.md`](toolchain.md)）。

## 成果

| 产物 | 链接 | 说明 |
|---|---|---|
| **合唱转录谱** | [`analysis/落叶归根-合唱版/score/choir_score.pdf`](analysis/落叶归根-合唱版/score/choir_score.pdf) | 17 页 A4，SATB + 钢琴缩编 + 歌词 + 段落记号 |
| **可编辑谱面** | [`choir_score.musicxml`](analysis/落叶归根-合唱版/score/choir_score.musicxml) | MuseScore/Sibelius/Dorico 可直接打开 |
| **AI 人声版** | [`audio/vocal/choir_piano_diffsinger.mp3`](analysis/落叶归根-合唱版/audio/vocal/choir_piano_diffsinger.mp3) | DiffSinger 唱出歌词 + 钢琴，4:52 |
| **柱式和声版** | [`audio/vocal/chorale_version.mp3`](analysis/落叶归根-合唱版/audio/vocal/chorale_version.mp3) | 按拍和弦化，吐字最清楚 |
| **分轨** | [`analysis/落叶归根/stems/`](analysis/落叶归根/stems/) | 人声/伴奏/鼓/贝斯（FLAC） |
| **歌词时间轴** | [`lyrics.lrc`](analysis/落叶归根-合唱版/lyrics.lrc) | 48 行，行级 ±0.1 s |
| **分析报告** | [合唱版](analysis/落叶归根-合唱版/report.md) · [单人版](analysis/落叶归根/report.md) · [曲谱对照](analysis/落叶归根-合唱版/score-comparison.md) | 结构/配器/转录/对照 |

## 流水线

```
mp4 ──ffmpeg──> wav ──demucs──> {vocals, piano, other}
                                  │
       ┌──────────────────────────┼──────────────────────────┐
       ▼                          ▼                          ▼
  结构/段落/和弦             歌词对齐（ASR 或 DTW 版本迁移）      声部转录（SATB）
  analyze_structure.py        align_lyrics / align_versions     choir_parts.py
       └──────────────────────────┼──────────────────────────┘
                                  ▼
                        MusicXML（make_score.py）
                                  │
                    ┌─────────────┴─────────────┐
                    ▼                           ▼
              MuseScore 排版 PDF           音频合成
              (17 页 A4)              ┌───────┴────────┐
                                      ▼                ▼
                                传统音源          DiffSinger
                                (aah + 钢琴)      (唱出歌词)
                                      └───────┬────────┘
                                              ▼
                                    混音 / 母带（loudnorm）
```

每一步的命令与产物契约见 [`docs/PIPELINE.md`](docs/PIPELINE.md)。

## 仓库结构

```
.
├── README.md               # 本文件：项目总览
├── toolchain.md            # 工具链手册（含 20+ 个实测坑）
├── hybrid-plan.md          # 传统合成器 × AI API 的组合方案
├── docs/
│   ├── ANALYSIS-LOG.md     # 完整分析日志（决策、数字、版本演进）
│   ├── PIPELINE.md         # 流水线命令与输出契约
│   ├── tool-research.md    # Linux 音乐工具的 agent 友好度调研
├── research/               # 四份深度调研（分离/结构/转谱/云 API）
├── demo/                   # 全部脚本（.py/.sh）
├── analysis/
│   ├── 落叶归根/            # 单人版：分轨、LRC、段落、配器地图
│   └── 落叶归根-合唱版/      # 合唱版：谱面、音频、声部、对照
└── output/                 # 提取出的 mp3
```

## 快速开始

```bash
# 1) 环境（两个 venv + 无 root 音频工具）
bash demo/setup_audio_env.sh
bash demo/setup_localroot.sh

# 2) 已有素材：分离 → 结构 → 歌词 → 谱面 → AI 人声
cd demo
python -m demucs -n htdemucs -j 4 -o work/roots/sep work/roots/song.wav
python analyze_structure.py work/roots/instrumental.wav --json work/roots/structure.json --bpm-div 2
python transcribe_vocals.py work/roots/sep/htdemucs/song/vocals.wav --out work/roots/whisper.json
python align_lyrics.py work/roots/lyrics.txt work/roots/whisper.json --out work/roots/lyrics.json
python make_score.py --work work/roots --out work/roots/score --bpm 64 --bars 84
```

详细的 7 个阶段见 [`docs/PIPELINE.md`](docs/PIPELINE.md)。

## 关键发现（都来自实测）

1. **素材决定上限**：两个版本的录像都是窄带现场采集（8 kHz 以上能量 <0.1%），鼓/贝斯的分轨只能到"残渣级"——不是算法问题。
2. **DAW 不等于可自动化**：能一条命令渲染整张工程的只有 REAPER / LMMS；Ardour 要靠 `ardour8-export`，且**没有 `--no-gui`**。
3. **复音素材做不了 ASR**：合唱版 Whisper 只出 9 段、一段横跨 90 秒；改用**两版之间 DTW 对齐**迁移歌词，首句误差 0.06 s。
4. **"重新编配"最便宜的实现是改 program_change**：同一份 MIDI 换 GM 音色，结构零变化、0.2 s 渲完。
5. **AI 人声的门槛不是模型而是依赖**：DiffSinger 声库必须有 `dsdur/`、声码器要单独装、音素器要指定 `DIFFS ZH`、**引擎按 120 BPM 播放**（tick 要换算）。
6. **对齐要分两层看**：音频时间轴对齐良好（中位残差 0.02 s），但谱面节拍网格只是近似（小节相位 RMS ~1 s）。

## 已知限制

- **音高来自转录**：SATB 谐波误判 → 唱错音；根治需要「符号引导转录」（用真实谱约束候选音）
- **音色单一**：免费渠道只找到 Chiaki 一个完整声库；另两个中文声库是 2023 老格式（缺 `dsdur`）
- **钢琴是生成的和声织体**，不是原谱钢琴声部；原谱的小提琴未包含
- 谱面小节相位与恒定速度假设仍可改进（tempo map）

## 文档

| 文件 | 内容 |
|---|---|
| [`docs/ANALYSIS-LOG.md`](docs/ANALYSIS-LOG.md) | 完整分析日志：阶段、数字、翻车点、版本 v1–v5 |
| [`docs/PIPELINE.md`](docs/PIPELINE.md) | 7 个阶段的命令与输出契约 |
| [`toolchain.md`](toolchain.md) | 工具链手册：评分模型、实测坑、AI 歌声链路 |
| [`docs/tool-research.md`](docs/tool-research.md) | 27 行工具清单 + 云 API 对照 |
| [`hybrid-plan.md`](hybrid-plan.md) | 传统合成器 × AI API 的组合方案 |

## 许可

代码 MIT（见 `LICENSE`）。分析结果与谱面是音频的衍生转录，**仅供研究**；
原曲词曲版权归王力宏及权利人，声库/音源版权归各自作者。
