# 成果索引：《落叶归根》合唱版（国家大剧院）

> 对照单人演唱版做的第二遍分析：同样的流水线，针对「复音合唱」换了三个方法
> （多音高转录 / DTW 版本对齐 / 钢琴旋律提取）。全部离线 CPU 完成。

## 一眼看完

| 文件 | 说明 |
|---|---|
| [`report.md`](report.md) | **主报告**：与单人版对照、素材诊断、声部转录、歌词对齐、钢琴旋律、工具建设 |
| [`score-comparison.md`](score-comparison.md) | **曲谱对照**：找到的 SATB 谱（F/4-4/60bpm/70 小节）vs 音频测量，逐项核对与差异解释 |
| `score/` | **完整转录谱**：PDF 17 页 + MusicXML + MIDI；另附公开谱第 1 页截图用于对照 |
| `score-harmonized/` | **乐理推断版**：用独唱旋律 + 声部存在性 + 和弦/声部进行规则生成的 SATB（PDF/MusicXML/MIDI） |
| `audio/ab_theory_vs_transcription.mp3` | A/B：先旧转录（30 s），再乐理推断版（30 s） |
| `audio/` | **合成音频**：合唱+钢琴混音（mp3/wav）、合唱分轨、钢琴分轨、波形图 |
| `audio/vocal/` | **AI 歌声版**：DiffSinger/OpenUtau 唱出歌词 + 钢琴混音 |
| [`arrangement.png`](arrangement.png) | 配器地图（人声/伴奏电平随小节变化，鼓贝斯标「无」） |
| [`lyrics.lrc`](lyrics.lrc) | **48 行歌词时间轴**（从单人版 DTW 迁移，无需重新识别） |
| [`lyrics.json`](lyrics.json) | 逐行 start/end + 参考版时间 + DTW 参数 |
| [`sections.json`](sections.json) | 8 个段落 × 各轨相对电平 |
| [`part_sections.json`](part_sections.json) | 8 个段落 × SATB 各声部覆盖度 |
| `stems/` | vocals（合唱）、accompaniment_piano（钢琴）FLAC |
| `parts/` | **SATB 四部**：MIDI + 渲染试听 + 四部混音 |
| `piano/` | 前奏 / 间奏 / 尾奏的钢琴旋律 MIDI + 试听 |
| `manifest.json` | 全部文件的尺寸、时长、sha256 |

## 试听顺序

| 文件 | 内容 |
|---|---|
| `parts/choir_parts_mix.mp3` | 四部转录后重新合成的合唱（对照原人声听准确度） |
| `parts/part_S.mp3` / `A` / `T` / `B` | 单声部旋律线（GM Choir Aahs 音色） |
| `piano/piano_seg0.mp3` | 前奏钢琴旋律（3–21.8 s） |
| `piano/piano_seg1.mp3` | 间奏钢琴旋律（104.6–125.2 s） |
| `piano/piano_seg2.mp3` | 尾奏（281.7–294.8 s） |

## 关键数字

| 项 | 值 |
|---|---|
| 时长 / 速度 / 调性 | 294.8 s ｜ 58.5 BPM（半速）｜ F（比单人版低 3 个半音） |
| 首句人声 | 21.64 s（单人版 39.63 s，前奏短 18 s） |
| 分轨可用性 | 人声 ✅、钢琴 ✅、鼓/贝斯「无」 |
| 声部转录 | S 614 / A 409 / T 440 / B 473 音符；中位音高 D5/F4/A3/C3 |
| 转录可信度 | 四部合成 vs 原人声 chroma 相关 **0.513** |
| 歌词对齐 | DTW 代价 0.0973，移调 +3；与合唱版 Whisper 首句差 0.06 s |
| 钢琴旋律 | 前奏 46 音 / 间奏 43 音，音级相似度 0.875（同一主题再现） |

## 数据结构

```jsonc
// part_sections.json（节选）
{"name": "Chorus", "start": 68.7, "end": 128.2, "dur": 59.4,
 "S": {"notes": 138, "cover": 1.10},
 "A": {"notes": 84,  "cover": 0.54},
 "T": {"notes": 96,  "cover": 0.78},
 "B": {"notes": 82,  "cover": 0.50}}
```

## 复现

```bash
cd demo
python -m demucs -n htdemucs -j 4 -o work/choir/sep work/choir/song.wav
# 歌词：从单人版 DTW 迁移（不跑 ASR）
python align_versions.py work/roots/song.wav work/choir/song.wav work/roots/lyrics.json \
  --out work/choir/lyrics.json --lrc work/choir/lyrics.lrc
# 声部：多音高显著性 → SATB
python choir_parts.py work/choir/sep/htdemucs/song/vocals.wav --out work/choir/parts --bpm 58.5 --max-peaks 4
# 钢琴旋律（只在前奏/间奏段有意义）
python piano_melody.py work/choir/piano_gaps/seg0.wav --out work/choir/piano_gaps/p0 --bpm 58.5
```

## 已知限制

- **声部不是真分离**：无开源四部合唱分离模型，转录按音域先验归属，重叠区有歧义。
- **钢琴旋律只在前奏/间奏/尾奏**：副歌段是伴奏织体，取最高声部≠歌曲主旋律。
- **歌词时间轴来自 DTW**：两版编曲差异大的段落可能偏移 0.5 s 以上。


---

> **关于音频文件**：除两个交付用的 160k mp3（`audio/vocal/`）外，其余 wav/flac 中间产物未入库；
> 可用 `docs/PIPELINE.md` 的命令重新生成。
