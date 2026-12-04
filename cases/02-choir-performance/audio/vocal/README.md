# AI 歌声版（DiffSinger / OpenUtau）

用 **OpenUtau 的 DiffSinger 渲染管线**把谱面音符 + 歌词唱出来，再与钢琴混音。

| 文件 | 内容 | 时长 |
|---|---|---|
| [`choir_piano_diffsinger.mp3`](choir_piano_diffsinger.mp3) | **AI 人声 + 钢琴**成品（−13 LUFS） | 4:52 |
| [`vocal_only.mp3`](vocal_only.mp3) | 只留 AI 人声（SATB 四轨混） | 4:51 |
| [`wave.png`](wave.png) | 波形 | — |

## v4 / v5：针对「吐字、混叠、声部听不清」

| 文件 | 版本 | 做了什么 |
|---|---|---|
| [`choir_piano_diffsinger.mp3`](choir_piano_diffsinger.mp3) | **v4** | 四声部**独立渲染**（各自 formant），再按声部分别做 EQ、声像（S/A 左、T/B 右）、自动电平归一 |
| [`chorale_version.mp3`](chorale_version.mp3) | **v5** | 把细碎旋律**按拍和弦化**（每拍每声部一个音、同一拍换字），柱式和声，吐字最清楚；代价是旋律细节被抹平 |
| [`abc_compare.mp3`](abc_compare.mp3) | 对比 | v3（22 s）→ v4（22 s）→ v5（22 s），同一段落 40–62 s |

**声库现状（重要）**：目前只有 **Chiaki** 是完整可用的（含 `dsdur/dspitch/dsvocoder`）。
另外试了两个中文声库——OpenCpop 多语种（Multi-langs V4）和环小忆（HuanXiaoyi），都是 **2023 年的老格式、没有 `dsdur/`**，
新版 OpenUtau 的音素器强制加载时长模型，所以直接报错；把 Chiaki 的 dsdur 拷过去也不行（它引用自己的 `files/languages.json`）。
**要真正多声库，需要拿到这些声库作者发布的 dsdur 包**，或换 2024+ 发布的声库。

## v3：修了钢琴/吐字/音色/混音

| 问题 | 原因 | 修复 |
|---|---|---|
| **钢琴断断续续** | 旧钢琴只补「有唱的地方」的和弦，且是 1 拍短促柱式，拍与拍之间是空的 | 新写 `make_piano.py`：按每小节和声生成**连续织体**（左手根音+五度的二分音符，右手 8 分琶音），852 个音覆盖全部 71 小节，含前奏/尾奏 |
| **音色单一** | 四个声部用同一个声库、同一个 formant | 每个声部设 `gen`（formant 偏移）：S +0.18 / A +0.06 / T −0.08 / B −0.18，一次渲染出四种音色 |
| **吐字不清** | 歌词按「音符数」分，四声部错位、一个字被拆到多个短音 | 新写 `assign_lyrics.py`：先按**拍**分配字，再让每个音唱它所在拍的字；同时合并同音高相邻音符，减少重复咬字 |
| **mix 失衡** | 钢琴固定 −4 dB，人声过冲、中频糊 | 混音器按实测 RMS 自动配比（钢琴 = 人声 −6 dB），人声链加 320 Hz 去 mud + 3.2 kHz presence |

## 链路

```
score_notes.json（音符 + 逐字歌词，来自 make_score.py）
  → score_to_vocal.py
      MCP stdio → OpenUtauMcp 引擎
      create_project(bpm) → add_track(Chiaki, DIFFS ZH) → add_notes(歌词/音高/tick) → render
  → vocal.wav（291.4 s）
  → mix_vocal_piano.py：人声链（HPF 90 → 压缩 3:1 → 小厅混响 12%）+ 钢琴 −4 dB + loudnorm −14
  → final.mp3
```

- 声库：**Chiaki**（多语种 DiffSinger 声库，含 dsdur/dspitch/dsvocoder）
- 声码器：`pc_nsf_hifigan_44.1k_hop512_128bin_2025.02`
- 音素器：`DIFFS ZH`
- 渲染耗时：**约 8.5 分钟**（4 轨 × 291 s + 1632 个 formant 参数，CPU 8 核并行）
- 4 个声部用同一音色 + formant 偏移区分，接近四重唱而非真实合唱团；要真合唱需 4 个不同声库

## 五个坑（都已解决）

| 坑 | 现象 | 解法 |
|---|---|---|
| 声库缺 `dsdur/` | `Failed to load .../dsdur/dsconfig.yaml` | 换 2024+ 完整声库（Chiaki 有 dsdur） |
| 缺声码器 | `Package "pc_nsf_hifigan..." not found` | 从 OpenUtau 官方 registry 下载 .oudep 解到 `Dependencies/` |
| 未指定音素器 | `Phoneme "举" isn't supported` | `add_track(phonemizer="DIFFS ZH")` |
| 便携目录不生效 | 声库列表为空 | 放到 `~/.local/share/OpenUtau/Singers/`（软链接） |
| **引擎按 120 BPM 播放** | 291 s 的曲子只渲出 142 s | tick 按 `480×(120/bpm)` 换算 |

## 限制

1. **音高来自转录谱**：和声在四部重叠处有误判，唱出来的和声不一定准。
2. **一个音色唱四个声部**：听起来像"同一个人的四重唱"，不是真正的合唱团音色。
3. **逐字音节**：歌词按音符数分配，一字多音/多字一音处会有拖腔或挤字。
4. **声库许可**：Chiaki 的 `chiaki-voicebank-terms` 限研究用途；商用需换授权声库。
