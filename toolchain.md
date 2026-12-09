# 音频二创工具链：获取 → 分离 → 结构 → 切割 → 重编配

> 踩坑速查见 [`docs/LESSONS.md`](docs/LESSONS.md)（9 类坑 + 可复用规则）。

> 目标：把「一首现成的 mp3」变成「切好的段落 + 可重新配器的素材 + 新编配成品」，**全程可被 agent 无人值守调用**。
> 证据等级：✅ 本机实测 ｜ 📄 官方文档/源码 ｜ ⚠️ 第三方 ｜ ❓ 未查证
> 配套：`research/acquire.md`（获取）、`research/separate-structure.md`（分离/结构/切割）、`research/reorchestrate.md`（转谱/重配）、`hybrid-plan.md`（AI × 合成器）

---

## 0. 结论

1. **七步里有五步今天能全自动**（统一格式、分离、结构、切割、渲染母带）；「获取」受法律约束，「重编配的审美判断」需要人。
2. **最脆弱的是时间网格，不是模型**。三个 20 ms 级的误差会叠加：mp3 解码器差 20–40 ms、`-c copy` 切短 19 ms、BPM 标量推算累积 150 ms。**统一转 wav + 永远重编码 + 永远用 downbeats 数组**，三件事缺一不可。
3. **合法且可批量的源只有 4 个**（Jamendo / Internet Archive / Wikimedia / ccMixter）。yt-dlp 抓流媒体在法律上是灰的，且 2025-11 之后 YouTube 需要外部 JS runtime + PO token，官方明确警告账号 cookies 有封号风险。
4. **分离的质量分水岭是 3.5 dB**：demucs 9.0、BS-RoFormer 9.8、MVSEP 集成 12.48（自家口径）。但**离线 + MIT + 一条 pip 的只有 demucs**——本机 4 分钟歌，CPU 上 **1m56s–3m44s** 跑完。
5. **结构分析推荐 `beat_this`（MIT，pip 一行）+ `allin1`（唯一一条命令给全 JSON）**；SongFormer 更准但没有 pip 包。轻量替代是 librosa（本机实测 10 s 出结果，够做"粗切"，不保证小节相位）。
6. **"重新编配"最便宜的实现不是 AI，是改 program_change**：同一份 MIDI 换 GM 音色，结构零变化、耗时 0.2 s。AI 只在"换音色也换演奏法"时才值得上。
7. **basic-pitch 有三个源码级坑**：MIDI tempo 硬编码 120、乐器硬编码 GM 4 电钢琴、默认单轨。所以栅格化必须用上游给的 downbeats，不能信它自带的 tempo。
8. **弦乐群/pad 的复音转谱至今没有可用工具**（可用性：鼓 ≫ 钢琴 > 贝斯 > 人声 > 吉他 ≫ 弦乐/pad）。这一段只能走音频路线（Stable Audio inpaint），不要指望 MIDI。

---

## 1. 总图与交接契约

```
[1] 获取      mp3/flac ← 合法源 API / yt-dlp(人工确认)   → audio/*.mp3 + license.json
[2] 统一      ffmpeg → 44.1k wav（消掉解码器偏移）       → work/song.wav
[3] 分离      demucs / audio-separator / MVSEP            → stems/{vocals,drums,bass,other}.wav
[4] 结构      beat_this / allin1 / librosa                → structure.json（bpm/beats/downbeats/sections/bars/chords）
[5] 切割      ffmpeg 重编码（-ss/-t 在 -i 前）            → clips/*.wav + manifest.json
[6] 重编配    改 program / MuseScore / inpaint            → rearranged/*.wav
[7] 混音母带  pedalboard / ffmpeg loudnorm                → deliver.wav/.mp3 + qc.json
```

**为什么要有契约**：每一段都可能被换掉（本地 ↔ 云端），只有中间格式固定，流水线才不用重写。四份契约：

| 文件 | 必含字段 | 消费者 |
|---|---|---|
| `license.json` | `source, url, license, author, commercial_ok, downloaded_at` | 交付 `LICENSE` 清单 |
| `stems/*.wav` | 固定命名 `vocals/drums/bass/other`，44.1k，同长 | 分离、切段、重配 |
| `structure.json` | `bpm_fit, beats[], downbeats[], sections[{start,end,label,raw_start,snapped}], bars[{start,end,chord}]` | 切割、重配、编曲 |
| `clips/manifest.json` | `file, start, end, bars, chords[]` | 重配、QA |

> 关键设计：**structure.json 里同时保留 `raw_start`（模型预测）和 `start`（snap 到小节后）**，并带 `snapped: false` 的警告。下游要不要用 snap 后的值，由规则决定，而不是隐式发生。

---

## 2. 第一段：获取

### 2.1 合法且可自动化的源（agent 默认只走这四条）

| 源 | 接口 | 许可字段 | 商用 |
|---|---|---|---|
| **Jamendo** | REST API，`audiodownload_allowed` | `license_ccurl` | 视曲目；商用需另购 |
| **Internet Archive** | `advancedsearch.php` + 直链 | 逐条 `licenseurl` | 逐条判断 |
| **Wikimedia Commons** | MediaWiki API | 页面许可 | 多为 CC-BY-SA |
| **ccMixter** | `api/query?f=json` | `license_name` | 挑 CC-BY，避开 NC |

> 本机实测：ccMixter API 返回 JSON，`files[].download_url` 直链**需要带 Referer**（否则 403）。下载后 9.2 MB / 238.3 s / 320 kbps。
> FMA 已关停 API 且禁止抓取；Pixabay 音乐无 API；YouTube Audio Library 只能 Studio 手点——都不适合 agent。

### 2.2 yt-dlp：能用，但已经"变天"

- 上游 2026.11.23；Ubuntu 24.04 仓库只有 2024.04.09（backports 2025.08.11）→ **必须用 pipx/官方二进制**。
- 2025-11-12 起 YouTube 完整支持需要外部 JS runtime（Deno ≥ 2.0）+ 外部 PO Token；**官方 wiki 明确警告账号 cookies 有封号风险** 📄。
- 退出码：0 成功 / 1 一般错误 / 2 用户中断 / 100 更新后重试 / 101 下载错误；`--ignore-errors` 下仍可能返回 1（部分失败）。
- **给 agent 的默认策略**：非授权内容不做；授权内容（自己上传、CC 来源）人工确认后再做。

### 2.3 入库与规范化

- `beets` 是入库段唯一 5 分：`beet import -A -q -f '$albumartist/$album%aunique{}/$track $title'` 可无交互批量；无 JSON 输出。
- 封面/歌词/ReplayGain：`ffmpeg` 嵌封面、`rsgain easy` 扫 ReplayGain。
- **两个实测坑**：① 截断 FLAC 解码报错时 **ffmpeg 仍 exit 0**（`-xerror` 也 0），必须解析 stderr 或 `flac -t`；② `loudnorm` 内部跑 192 kHz，输出 flac 会变 24-bit，要显式 `-ar/-sample_fmt`。

### 2.4 视频文件（mp4/mkv/mov）→ mp3/wav

这是「获取」之后最常见的输入形态（会议录像、课程、MV、录屏）。用 `demo/mp4_to_mp3.sh`：

```bash
# 单个 / 批量
./mp4_to_mp3.sh talk.mp4                       # 输出同目录同名 .mp3（VBR V2）
./mp4_to_mp3.sh -b 192k -o out/ a.mp4 b.mkv    # 固定码率 + 指定目录
./mp4_to_mp3.sh -f wav video.mp4               # 直接出 24bit wav，喂给分离/分析
```

要点：

| 项 | 说明 |
|---|---|
| 只取音轨 | `-map 0:a:0 -vn -sn -dn`，丢掉视频/字幕/数据轨 |
| 多音轨 | 默认取第一条；要指定用 `-map 0:a:1`（脚本可改） |
| 无音频流 | 先 `ffprobe -select_streams a` 检测，否则 ffmpeg 会成功退出但没有文件语义（本机 `~/Videos/demo.mp4` 就是纯视频） |
| 码率 | 源通常是 AAC 128 kbps 左右；再高的 mp3 不会变好。默认 VBR V2（≈190 kbps），要兼容老设备用 `-b 192k` |
| 采样率 | mp3 支持 32/44.1/48 kHz；源是 48 kHz 时 ffmpeg **原样保留**（本机实测：48k AAC → 48k mp3，没有重采样）。只有需要 44.1k 时才显式 `-ar 44100` |
| 元数据 | `-map_metadata 0` 保留；mp4 的 `major_brand/encoder` 这类容器标签要显式清掉，否则会进 ID3 |
| 速度 | 纯解复用+编码，本机 178 s / 41 MB 视频 **2.05 s（≈97× 实时）**，1 小时视频约 40 s |

**关键建议**：如果下一步是分离/结构分析，**直接出 wav**（`-f wav`），不要 mp3 → 再转 wav，否则多一层有损、还要再处理一次解码偏移。

**网页视频**走另一条路：`yt-dlp -x --audio-format mp3 --embed-metadata URL`（法律边界见 §2.2）。

---

## 3. 第二段：人声/伴奏分离

| 方案 | 质量（公开 SDR） | 许可 | 离线 | CPU 可行 | 成本 |
|---|---|---|---|---|---|
| **demucs htdemucs** | 9.00 dB | MIT | ✅ | ✅ 本机 3:58 歌 **1m56s–3m44s** | $0 |
| **BS-RoFormer**（audio-separator） | 9.80 dB | 权重需逐项核 | ✅ | ✅ | $0 |
| **MVSEP 集成** | 12.48 dB（自家口径） | 商业服务 | ❌ | — | 按分钟 |
| **LALAL.AI** | 10 stem | 商业服务 | ❌ | — | $0.06–0.067/min |
| **Music.ai** | 按件点单 | 商业服务 | ❌ | — | 按模块 |

**本机实测（htdemucs，CPU 8 核，无 GPU）**：
- 4 分钟歌 2-stem 3m44s、4-stem 1m56s（同一首歌两次，差异来自系统负载）；
- 峰值内存 ~2.9 GB，权重 168 MB（HF cache）；**没有用到 GPU**（装的是 CPU 版 torch）。

**三个必须知道的坑**：
1. `--two-stems=vocals` **既不省时间也不省显存**（内部先分 4 轨再相加）——别用它来做"更快"。
2. `--clip-mode=rescale`（默认）会**整条缩放到峰值**，你按固定增益混音时比例已经变了；要严格比例用 `--clip-mode=clamp`。
3. `--other-method=add`（默认）把三轨误差叠加到伴奏里；对"干净伴奏"要求高时，云端集成比本地 demucs 高 3.5 dB，安静段听得出来。

**质量自检（本机做法）**：ccMixter 曲目自带官方 acapella，可当参照——对齐后波形相关 **0.764**、粗估 SI-SDR **3.8 dB**（非标准评测：官方 acapella 有独立处理，只作趋势参考）。

---

## 4. 第三段：结构识别与切割

### 4.1 工具分层

| 任务 | 首选 | 备选 | 输出 |
|---|---|---|---|
| BPM / 拍 / 小节 | **beat_this**（MIT，pip，`--gpu=-1`） | librosa `beat_track` | beats / downbeats 数组 |
| 段落 + 标签 | **allin1**（一条命令 → JSON，含 `segments[].label`） | SongFormer（SOTA 但无 pip 包） | sections[] |
| 和弦 | chord-extractor（Chordino）/ madmom（**非商用许可**） | 模板匹配（粗） | chord per bar |
| 轻量兜底 | **librosa 全流程**（本机 10 s/4 分钟歌） | — | 同类 JSON，精度低 |

> allin1 的两个前提：① 输入必须是 wav（不同 mp3 解码器有 20–40 ms 偏移，而 beat 容差 70 ms）；② Linux 上 NATTEN 要手工装 wheel，建议独立 py3.10 环境。模型跑 fold0 就够，`harmonix-all` 是 8 倍时间换一点精度。

### 4.2 本机实测的轻量方案（librosa）

`demo/analyze_structure.py`：拍点 → 拍同步 chroma → 递归聚类出段落 → 贪心贴 A/B/C 标签 → 4/4 小节网格 → 每小节模板匹配和弦 → Krumhansl 调性。

在 **已知和弦的合成曲**（Am-F-C-G）上校准：检出 **Am F C Em7**，4 个里对 3 个；真实歌曲上只能当"粗提示"（本机跑 "Persephone" 得 100 BPM / Am / 7 段 / 100 小节，和弦可信度低）。

**结论**：librosa 方案适合"今天就要跑、不装模型"，**不要用它做精确和弦/段落标注**；生产用 beat_this + allin1。

### 4.3 切割：数字都来自本机 ffmpeg 6.1.1

| 做法 | 结果 |
|---|---|
| mp3 上 `-c copy` 切 1.0 s | 实得 **0.9807 s（短 19 ms）**，且起点按帧对齐 |
| 重编码 `-ss 1 -t 1 -i`（wav/mp3） | 精确 **44100 帧** |
| wav 上 `-ss` 在 `-i` 前/后 | **都精确**（推翻"必须放后面"的传言） |
| `ffprobe` 容器时长 vs 解码时长 | 3.0302 vs 3.0000 s → **别用容器时长算比例** |

**规则**：切点永远取 `downbeats[i]`（数组），不取 `bpm × 小节数`；跨边界做 20–50 ms 交叉淡化；输出 manifest 记录 `raw_start / snapped / bars`。

### 4.4 段落边界 ≠ 小节线

段落模型给的是 0.1 s 级预测，且人工标注本身就不严格落在重拍。**必须 snap 到最近 downbeat，容差 ≤ 半拍（0.3–0.35 s），超容差就不动并写 warning**。snap 之后段长会变成非 4/8 倍数——"补一小节还是砍一小节"是规则决策，别让模型猜。

### 4.5 歌词对齐（可选，但做「段落 ↔ 歌词」对应时必做）

思路：**文本用官方歌词，时间用 whisper**。唱歌转写会错字，但字级时间大体可信。

```bash
# 1) 只转写人声轨（faster-whisper small，5 分钟歌约 30 s）
python transcribe_vocals.py stems/vocals.wav --out whisper.json --model small
# 2) 字符级单调对齐：官方歌词 vs whisper 字流（Needleman-Wunsch）
python align_lyrics.py lyrics.txt whisper.json --out lyrics.json --lrc lyrics.lrc
```

要点：
- **不要用整段转写文本当歌词**，只把它当时间锚点；文本真值来自官方歌词。
- whisper 常把两行并成一段 → 必须先展开成**字符流**再对齐，不能按 segment 做 1:1。
- 输出 `lyrics.json` 每行带 `start/end/section`，可直接和段落表 join；`lyrics.lrc` 是标准歌词文件。
- 对齐代价（DP 总代价）可作质量指标：约等于字数的 30–40% 属正常（有错字/漏字）。
- 无词段落（间奏、尾奏「喔～」）whisper 不出来，属于正常。

实测（案例 02，5:14 的合唱现场）：48 行全部对齐，行级误差约 ±0.1 s，处理约 27 s（CPU）。

### 4.6 多版本对齐（复音素材的救命方法）

合唱/乐队等复音录音**做不了可靠的 ASR**（实测：5 分钟合唱，Whisper 只出 9 段、一段横跨 90 秒）。
但同一首歌的两个版本可以做**音频对齐**，把已有歌词时间轴搬过去：

```bash
python align_versions.py ref.wav target.wav ref_lyrics.json --out target_lyrics.json --lrc target.lrc
```

- 特征用 CENS-chroma（对速度/配器差异稳），`librosa.sequence.dtw(..., subseq=True)`
- **自动估计移调**：枚举 12 个半音，取代价最小者（实测合唱版比单人版低 3 个半音）
- 输出里带 `transpose_semitones`、`dtw_cost`；代价 > 0.15 要人工复核
- 交叉验证：映射结果和「目标版残缺的 ASR 时间戳」比对，首句差 0.06 s 即通过

---

## 5. 第四段：重新编配

### 5.1 四条路线

| 路线 | 做法 | 成本 | 保结构 | 适用 |
|---|---|---|---|---|
| **R1 符号替换** | 转 MIDI → 改 program → SF2/SFZ 渲染 | $0 | ✅ 严格 | 鼓/贝斯/钢琴（**默认**） |
| **R2 出谱** | MIDI → MuseScore `-o/-j` → 渲染 | $0 | ✅ | 要交付总谱 |
| **R3 整段重画** | Stable Audio audio-to-audio（`strength` 0.25–0.45） | $0.08 | ⚠️ 近似 | 弦乐/pad 这类转谱不可用的 |
| **R4 局部重画** | Stable Audio inpaint（`mask_start/mask_end` 等长替换） | $0.08 | ✅ 等长 | 精确段落替换（最稳） |

> **`strength` 的方向容易搞反**：它是 denoising 强度，**0 = 几乎等于输入，1 = 几乎不用输入**。要保结构用 0.25–0.45，不是"越大越像"。

### 5.1.5 合唱声部（SATB）——只能近似转录

开源生态没有可直接用的四部合唱分离模型（demucs 只分「人声 vs 伴奏」）。可行做法是**转录后按音域归属**：

```bash
python choir_parts.py vocals.wav --out parts --bpm 58.5 --max-peaks 4
```

- 谐波显著性（36–86 号音、6 次谐波求和）→ 每帧取 ≤4 个显著峰 → 音符跟踪 → 按 SATB 音域中心归属
- 产出每声部 MIDI + 渲染试听；可信度用「四部重合成 vs 原人声」的 chroma 相关衡量（实测 0.51）
- **这不是声源分离**：SATB 音域交界（F3–C5）重叠，八度常有歧义。要真分离需训练专用模型。

### 5.1.6 多声部推断：频率切分解决不了混叠

**先说结论**：按频段切声部（把 80–300 Hz 当男低、300–700 当女低……）只是**听觉上的分轨**，
声部一旦重叠（SATB 在 F3–C5 大量重叠），切出来的每一段都是几个声部的混合，不能当"分离"用；
基于显著峰的逐帧音高转录同样会因谐波泄漏把 T 的八度分到 A/S。

**可用的路子是"谱面推断"，不是"音频分离"**：

```
单声部参考版本（独唱/旋律谱）      目标版本音频
        │ 旋律提取                     │ 声部存在性分析
        │ extract_melody.py            │ voice_activity.py
        ▼                              ▼
   可靠旋律 + 歌词  ──DTW 时间映射──>  目标时间轴
        │                              │
        └──────────┬───────────────────┘
                   ▼
        和弦分析（每小节）+ 乐理约束
                   ▼
        harmonize.py：和弦音候选 + 音域 + 避免平行五八度 + 级进 + 不交叉
                   ▼
        SATB 谱（可排 PDF、可出声、可喂 DiffSinger）
```

- **旋律**来自单声部参考版本：比在复音里做多音高检测可靠一个数量级
- **声部存在性**（`voice_activity.py`）：只回答"哪个音域在这几小节发声、大约几个声部"，
  用来决定该段用 SATB 还是 TB，**不做音符分配**
- **内声部**由乐理生成：`harmonize.py` 用束搜索（beam=48）在每小节和弦音里选 A/T/B，
  代价函数惩罚平行五/八度、交叉、大跳，奖励级进与反向进行

实测（案例 02）：

| 指标 | 音高转录（旧） | 乐理推断（新） |
|---|---|---|
| 和弦音覆盖率 | 0.674 | **0.861** |
| 声部交叉 | 0 | 0 |
| 平行五度 | 0 | 0 |
| 平行八度 | 0 | 6（采样窗内的漏网，可加大惩罚） |

> 注意：和弦来自音频和声分析（本身有误差），旋律来自独唱版（移调 -3 半音后映射）。
> 这条链路的误差是"和弦判断"级别，不是"音高检测"级别——比逐帧多音高检测可控得多。

> **歌词与节拍（2026-12 补充）**：小节线按音频时间对齐（`t0=0`，第 5 小节≈20.5 s 处进入人声）。
> 歌词不要按谱面网格硬分，而是**在参考版本自己的时间轴上**把音节对齐到旋律音
> （`align_melody_lyrics.py`，DTW 单调对齐，329 个音节对上 325 个），
> 再连同音符一起经 `version_map.py` 搬到目标版——这样字与音的对应关系不会在版本映射时被拆散。
> 谱面写入用 `satb_score.py`：32 分量化、同一拍点只留一个音、四个声部同一拍同一个字。

#### MFA 强制对齐（2026-12 实测）

```bash
# 1) conda 环境（无 root；注意关掉 CUDA，否则会拖 3GB cuda 包）
micromamba create -y -p tools/mfa-env -c conda-forge python=3.10 montreal-forced-aligner
tools/mfa-env/bin/pip install spacy-pkuseg dragonmapper hanziconv   # 中文分词

# 2) 模型（中文）
export MFA_ROOT_DIR=$PWD/tools/mfa-root
mfa model download acoustic mandarin_mfa
mfa model download dictionary mandarin_mfa

# 3) 按歌词行切段 → 对齐 → 解析
python make_mfa_corpus.py vocals.flac lyrics.json --out work/mfa/corpus
PATH=tools/mfa-env/bin:$PATH mfa align work/mfa/corpus \
  tools/mfa-root/pretrained_models/dictionary/mandarin_mfa.dict \
  tools/mfa-root/pretrained_models/acoustic/mandarin_mfa.zip \
  work/mfa/out --clean --single_speaker
python mfa_to_syllables.py work/mfa/out work/mfa/corpus lyrics.json --out mfa_syllables.json
```

- 48 段、195 s 语音，CPU 对齐 **47 秒**
- 329 个音节里 **341 个区间**（MFA 会把个别字切分/合并），样例：举 39.71 / 头 40.02 / 望 40.32 —— 与旋律完全对得上
- 三个坑：`fstcompile` 要 PATH；中文要 `spacy-pkuseg`；`CONDA_OVERRIDE_CUDA=""` 避免 CUDA 依赖

#### 用歌词原文补齐（2026-12 实测）

MFA 拿到逐字时间后，还要保证**每个声部每句歌词都完整**（不能被旋律漏音吃掉）：

```bash
python complete_lyrics.py mfa_syllables.json version_map.json target_lyrics.json melody_choir.json \
  --structure structure.json --out melody_complete.json
```

- 以**歌词原文为唯一权威**：每行逐字配对 MFA 区间（多切/少切按顺序取，缺的插值）
- 音节间隔强制 ≥ 0.2 s（否则 32 分量化会把字挤掉）
- 没有旋律音覆盖的字，音高继承前一个音或取小节和弦音（实测 128/329 个属于此类）
- `harmonize.py --full`（默认）让四个声部都唱满：每句歌词在 S/A/T/B 各出现一次

结果：四声部各 **328/329 个字**，序列一致（唯一一处「远/底」顺序互换，来自 MFA 的分段边界）。

#### 钢琴伴奏补全（2026-12 实测）

`satb_score.py` 里的钢琴不再是「每小节一个柱式和弦」，而是两行完整织体：

- 左手：第 1 拍根音、第 3 拍五度（各二分音符）
- 右手：8 个八分音符的分解和弦（根-三-五-三 两遍）
- 和弦来自每小节和声分析（`structure.json` 的 `bars[].chord`），全曲 71 小节 + 前奏都不空

实测坑：music21 直接导 MIDI 会坏（ticks_per_beat=10080、长度 4 tick），MIDI 一律走
`MuseScore -o x.mid x.musicxml`；另外 `MetronomeMark` 必须插进**小节**才会导出
`<sound tempo>`，否则 MuseScore 按 120 BPM 渲染，291 s 的曲子只会出 145 s。

### 5.2 转谱工具与可用性

| 乐器 | 可用性 | 工具 |
|---|---|---|
| 鼓 | 高 | **drum2midi**（MIT，CLI，含力度/量化）、Omnizart |
| 钢琴 | 高 | piano_transcription_inference、aria-amt |
| 贝斯 | 中 | basic-pitch（限制频率窗） |
| 人声 | 中 | basic-pitch / MT3 |
| 吉他 | 低 | basic-pitch |
| **弦乐 / pad** | **不可用** | 只能走音频 inpaint |

### 5.3 音色库许可（比音质更容易踩雷）

`MuseScore_General` = MIT ｜ `FluidR3` = MIT ｜ `VSCO2 CE` = CC0（最省心）｜ `Salamander` = CC-BY（要署名）｜ `GeneralUser GS` = 自定义许可（可商用，需随附）｜ **Muse Sounds：作品可商用，但样本不能拆出来当音色库**。

### 5.4 本机实测

- 「换配器 = 只改 program_change」：同音符换 GM 音色，结构零变化，渲染 **0.2 s/19.2 s 音频**。
- `demo/rearrange.py`：27 小节（64.8 s）新写 bass/pad/arp + 混入原鼓轨，**3.5 s**，输出 24-bit wav + mp3 + manifest。

### 5.5 制谱：MusicXML → PDF（流水线的最后一段）

转录出来的 MIDI 要变成"谱面"，需要三个工具：`music21`（生成 MusicXML）+ **MuseScore**（排版）+ `pdftoppm`（预览）。

```bash
# 1) 生成 MusicXML（内部做量化/单声部化/歌词分配/钢琴缩编）
python make_score.py --work work/choir --out work/choir/score   --bpm 58.5 --t0 3.2 --bars 71 --constrain-first-page --snap-scale F:maj

# 2) 装 MuseScore（无 root：AppImage 解包即可）
curl -L -o tools/MuseScore.AppImage <官方 4.7.8 x86_64 AppImage>
cd tools && chmod +x MuseScore.AppImage && ./MuseScore.AppImage --appimage-extract

# 3) 无头排版
QT_QPA_PLATFORM=offscreen SKIP_LIBJACK=1 tools/squashfs-root/AppRun \
  -o out.pdf in.musicxml
```

**四个实测坑**（都踩过）：
1. **各声部小节数必须一致**，否则 MuseScore 直接 exit 40、不写任何文件；生成后要补齐到固定小节数。
2. MusicXML 里的 `<accidental>` 显式标记会让谱面满屏升降号——导出后统一 strip，交给 MuseScore 按调号推断。
3. 两个钢琴 part 会各自打印一次 "Piano" 行名，需要把第二个 `<part-name>` 清空。
4. 钢琴缩编的偏移量别写错：`round(b*0.25*4)/4` 会把内容压缩到 1/4 长度（正确是 `on = b`）。

**质量判断**：转录谱的调性/节拍/段落/歌词/声部进入可信；具体音高需要与真实谱面对照。
若拿到真实谱，可做「符号引导转录」——用谱面音高约束每小节每声部的候选音，精度会明显提升。

### 5.6 谱面 → 音频：合唱 + 钢琴怎么出声

有了 MusicXML，出声有两条路：**MuseScore 内置音源**（快、免费）或**采样器/SF2**（可控）；要"唱出歌词"就得接 AI 歌声合成。

```bash
# 本地渲染（MuseScore MS Basic 音源：SATB → Choir Aahs，钢琴 → Acoustic Grand）
python score_to_audio.py score.musicxml --out out/score_audio --ms-app tools/squashfs-root/AppRun
# 产物：choir.wav / piano.wav / choir_piano.wav(+mp3) + manifest.json
```

**三个实测坑**（都踩过）：
1. **从 MIDI 渲染，不要从这份 MusicXML 渲染**：music21 导出的小节长度可能超拍（40320→47880 等），MuseScore 会按超拍时长播放，291 s 变成 321 s。MIDI 的绝对时间轴是对的。
2. **过滤 MIDI 轨道时要累计被跳过消息的 delta**，否则时间轴整体压缩（291 s → 145 s）。
3. **变体 MIDI 必须继承原曲的 tempo meta**，否则 MuseScore 按默认 120 BPM 播放。

| 出声方案 | 人声 | 歌词 | 成本 | 适用 |
|---|---|---|---|---|
| MuseScore MS Basic（本地） | 合唱 "aah" | ❌ | 免费 | 快速试听、校对谱面 |
| FluidSynth + SF2（本地） | GM 53 Choir Aahs | ❌ | 免费 | 分轨可控、批量 |
| Muse Sounds（本地） | 较好的合唱音色 | ❌ | 订阅/需账号 | 音质更好，但不适合无人值守 |
| **ACE Studio**（SaaS） | 中文 AI 歌手/合唱 | ✅ | 订阅 | 要"唱出歌词" |
| **Synthesizer V Studio Pro**（商业本地） | 中文 AI 歌手 | ✅ | $89 起 | 离线、可精细调 |
| **DiffSinger / OpenUtau**（开源） | 中文 AI 歌手 | ✅ | 免费 | 需自己配模型，折腾 |
| Suno / ElevenLabs Music | 生成式整曲 | ✅ | 按次 | 不跟谱面走，不适合"按谱合成" |

**推荐组合**：谱面校对用 MuseScore 出声；定稿后把 MusicXML 连同歌词导入 ACE Studio / Synthesizer V，用 AI 歌手替换合唱声部，钢琴仍用本地音源，最后统一混音。

### 5.7 AI 歌声合成：DiffSinger / OpenUtau（无头）

MuseScore 出的是 "aah"，要**唱出歌词**就得接歌声合成。OpenUtau 的渲染管线可以无头运行：

```bash
# 1) 引擎：openutau-mcp（自带 .NET 运行时的 ~90MB 引擎，MCP stdio 协议）
npm i -g openutau-mcp        # 或直接下载 GitCode release 的 linux-x64 包
# 2) 声库：放进 ~/.local/share/OpenUtau/Singers/<声库名>/
# 3) 声码器依赖：pc_nsf_hifigan 装到 ~/.local/share/OpenUtau/Dependencies/
# 4) 音符 → 歌声
python score_to_vocal.py score_notes.json --out out/vocal --singer Chiaki --phonemizer "DIFFS ZH"
```

**五个实测坑**（按踩到顺序）：
1. **声库必须有 `dsdur/`**：新版 OpenUtau 的 DiffSinger 音素器强制加载时长模型，2023 年的老声库（只有 acoustic.onnx）会直接报 `Failed to load .../dsdur/dsconfig.yaml`。
2. **声码器是独立依赖**：`dsconfig.yaml` 里写 `vocoder: nsf_hifigan` 时，OpenUtau 会去找 `Dependencies/pc_nsf_hifigan_44.1k_hop512_128bin_2025.02`；缺了报 `Package ... not found`。可从 <https://openutau.github.io/svs-index/registry/v1/softwares/all.json> 查到下载地址。
3. **必须指定中文音素器**：`add_track` 不带 `phonemizer` 时用 DefaultPhonemizer，汉字会被原样送去当音素，报 `Phoneme "举" isn't supported`。用 `DIFFS ZH`。
4. **`OPENUTAU_MCP_HOME` 不改变声库搜索路径**：便携模式只改数据/缓存，声库仍从 `~/.local/share/OpenUtau/Singers/` 读（用软链接最省事）。
5. **render 返回 `rendered:true` 不代表有声音**：先看 `bytes`，46 字节就是空 WAV；失败原因只在 `~/.local/share/OpenUtau/Logs/mcp-*.log` 里。

| 方案 | 中文 | 歌词 | 离线 | 备注 |
|---|---|---|---|---|
| **OpenUtau + DiffSinger 声库** | ✅ | ✅ | ✅ | 本方案；CPU 可跑，速度约 1–3× 实时 |
| ACE Studio（SaaS） | ✅ | ✅ | ❌ | 音质更好，需订阅 |
| Synthesizer V | ✅ | ✅ | ✅(Win/mac) | 无 Linux 版 |
| MuseScore MS Basic | ❌(aah) | ❌ | ✅ | 只适合校对 |

**声库许可要单独看**：本机测试用的 Chiaki 是多语种 DiffSinger 声库，许可是 `chiaki-voicebank-terms`（研究用途）；商用请换有明确商用授权的声库。

### 5.8 让 AI 合唱「像合唱」的三件事

1. **伴奏要连续**：别用「只有人声处才补和弦」的缩编（听起来断断续续）。用 `make_piano.py` 按小节和声生成固定织体（左手根音+五度、右手 8 分琶音），覆盖前奏到尾奏。
2. **音色要分**：一个声库也能做出四个音色——给每个声部设 `gen`（formant 偏移，S +0.18 / A +0.06 / T −0.08 / B −0.18），比单纯调音量有效得多。
3. **歌词按拍分**：按音符分字会让四个声部错位，且一个字被拆到多个短音上；先按「拍」分配，再让每个音唱所在拍的字，并合并同音高相邻音，吐字会清楚很多。

混音配比也别拍脑袋：人声与伴奏按实测 RMS 自动配（钢琴 ≈ 人声 −6 dB），再走 loudnorm。

---

## 6. 三条端到端配方

### P1｜全本地零成本（本机跑通）

```
CC-BY mp3 → ffmpeg 转 44.1k wav → demucs 4 轨 → analyze_structure.py
  → cut_sections.py（按段切）→ rearrange.py（改 program，保留 drums）
  → pending 母带 loudnorm → deliver.wav/.mp3
```
成本 **$0**；本机 4 分钟歌端到端约 **6–8 分钟**（分离占 2–4 分钟，其余 20 秒）。

### P2｜AI 人声 + 本地编曲

```
ElevenLabs 生成 → 同厂 2-stem → 只留 vocals → 本机测 BPM/调性
  → SongPlan（JSON）→ 合成器渲染伴奏 → 混音
```
成本 **$0.675/首**（详见 `hybrid-plan.md`）。

### P3｜云端高质量拆解（不占显存）

```
本地 mp3 → MVSEP sep_type=26（SDR 12.48，异步 create/get + webhook）
  → Music.ai Sections（$0.04/min，需另配 beats）→ 本地切割/重配 → LANDR 母带
```
适合作品要交付、且不想跑 4 分钟 CPU 的情形。

---

## 7. 成本与耗时（4 分钟歌，单首）

| 环节 | 本地 | 云端 | 耗时（本地） |
|---|---|---|---|
| 获取 | $0（CC 源） | — | 秒级 |
| 分离 | $0 | $0.06–0.07/min | **1m56s–3m44s** |
| 结构 | $0 | $0.04/min | 10 s（librosa） |
| 切割 | $0 | — | <1 s |
| 重编配 | $0 | $0.08/次（inpaint） | 3.5 s/27 小节 |
| 母带 | $0 | $2.50/轨（LANDR） | 2 s |

---

## 8. 法律与合规（逐段）

1. **获取**：只从带许可字段的源批量取；yt-dlp 抓流媒体需人工确认；不要绕过 DRM/付费墙。
2. **分离**：分离本身不产生新版权，**成品仍是原作的演绎**——商用需要原作授权，除非原作是 CC/PD。
3. **重编配**：改配器属于演绎作品；原曲作者仍有署名权（CC-BY 必须署名，CC-BY-SA 有传染性）。
4. **AI 环节**：inpaint/a2a 的输出受服务条款约束（Stable Audio 商用 OK），且不能剥离 C2PA/SynthID。
5. **采样库**：把库名+版本+许可写进交付清单（`license.json`）。

---

## 9. 本次实测记录

| 项 | 结果 |
|---|---|
| 素材 | ccMixter「Persephone」snowflake，CC-BY 3.0，238.3 s / 320 kbps（下载需 Referer）|
| 分离 | demucs 4.1.0（PyPI，MIT）CPU 8 核：2-stem 3m44s、4-stem 1m56s，峰值 ~2.9 GB |
| 分离质检 | 与官方 acapella 对齐 lag=0 ms，波形相关 0.764，粗估 SI-SDR 3.8 dB |
| 结构 | librosa 1.0.1：10.3 s → 100.0 BPM（拟合）/ Am / 7 段 / 100 小节 |
| 切割 | 7 个段落片段，时长与 `end-start` 一致（重编码精确） |
| 重编配 | 27 小节 64.8 s，新 bass/pad/arp + 原鼓，**3.5 s**，−14.22 LUFS / TP −1.44 |
| 端到端 | 复用 stems 时 **14.5 s**；含分离约 2–4 分钟 |

复现：`cd demo && ./remix_pipeline.sh samples/persephone.mp3 work/remix`

---

## 10. 决策树

```
有版权明确的素材吗？
├─ 没有 → 先解决来源（Jamendo/IA/Wikimedia/ccMixter），不要抓流媒体
└─ 有 → 要"干净伴奏"吗？
        ├─ 要 → 云端集成（MVSEP 12.48）或 BS-RoFormer
        └─ 不要 → 本地 demucs（MIT，离线，一条 pip）
              ↓
        要切段落吗？
        ├─ 要 → beat_this（拍）+ allin1（段）→ snap 到小节 → 重编码切
        └─ 不要 → 直接整曲
              ↓
        要换乐器吗？
        ├─ 鼓/贝斯/钢琴 → R1 改 program（$0、最稳）
        ├─ 弦乐/pad → R4 inpaint（$0.08、等长）
        └─ 要总谱 → R2 MuseScore
```

---

## 11. 文件索引

| 文件 | 说明 |
|---|---|
| [`research/acquire.md`](research/acquire.md) | 获取：合法源、yt-dlp 现状、beets 入库、ffmpeg 实测坑 |
| [`research/separate-structure.md`](research/separate-structure.md) | 分离/结构/切割：模型对比、CPU 耗时、切割精度、命令序列 |
| [`research/reorchestrate.md`](research/reorchestrate.md) | 转谱/重配：basic-pitch 三大坑、MuseScore CLI、音色库许可、R1–R5 |
| [`demo/analyze_structure.py`](demo/analyze_structure.py) | 轻量结构分析（bpm/beats/sections/bars/chords） |
| [`demo/cut_sections.py`](demo/cut_sections.py) | 按段落切割 + manifest |
| [`demo/rearrange.py`](demo/rearrange.py) | 重新编配（改 program + 混原鼓 + 母带） |
| [`demo/remix_pipeline.sh`](demo/remix_pipeline.sh) | 端到端流水线 |
| [`demo/transcribe_vocals.py`](demo/transcribe_vocals.py) | 人声轨转写（faster-whisper，字级时间戳） |
| [`demo/align_lyrics.py`](demo/align_lyrics.py) | 官方歌词 ↔ 转写时间 的字符级对齐，输出 LRC/JSON |
| [`demo/analyze_song.py`](demo/analyze_song.py) | 段落 × 音轨 电平分析 + 配器地图 |
| [`demo/align_versions.py`](demo/align_versions.py) | 多版本对齐：CENS-chroma + DTW，自动估移调，迁移歌词时间轴 |
| [`demo/choir_parts.py`](demo/choir_parts.py) | 合唱 SATB 近似转录：多音高显著性 → 音域归属 → 每部 MIDI |
| [`demo/extract_melody.py`](demo/extract_melody.py) | 单声部旋律提取（pyin + 音符切分） |
| [`demo/version_map.py`](demo/version_map.py) | 两版音频的 DTW 时间映射表（可复用） |
| [`demo/map_melody.py`](demo/map_melody.py) | 把参考版旋律搬到目标版时间轴（含移调与歌词窗过滤） |
| [`demo/voice_activity.py`](demo/voice_activity.py) | 声部存在性：每小节各音域活跃度（不做分离） |
| [`demo/harmonize.py`](demo/harmonize.py) | 乐理推断 SATB：和弦音 + 声部进行规则 + 束搜索 |
| [`demo/score_quality.py`](demo/score_quality.py) | 谱面质量指标：平行五八度/交叉/和弦音率 |
| [`demo/piano_melody.py`](demo/piano_melody.py) | 伴奏最高声部旋律提取 → MIDI |
| [`demo/make_score.py`](demo/make_score.py) | 量化/单声部化/歌词分配/钢琴缩编 → MusicXML（接 MuseScore 排版） |
| [`demo/score_to_audio.py`](demo/score_to_audio.py) | MusicXML/MIDI → 合唱 + 钢琴分轨音频（含混音/母带） |
| [`demo/score_to_vocal.py`](demo/score_to_vocal.py) | 音符+歌词 → DiffSinger 歌声（驱动 OpenUtau 引擎，MCP 协议） |
| [`demo/assign_lyrics.py`](demo/assign_lyrics.py) | 按「拍」分配歌词（四声部同字、减少错位） |
| [`demo/make_piano.py`](demo/make_piano.py) | 按小节和声生成连续钢琴织体（修复伴奏断裂） |
| [`demo/make_chorale.py`](demo/make_chorale.py) | 把细碎旋律按拍和弦化（柱式和声，吐字最清楚） |
| [`demo/mix_parts.py`](demo/mix_parts.py) | 四声部独立渲染后的分轨混音（声像/电平/EQ） |
| [`demo/mix_vocal_piano.py`](demo/mix_vocal_piano.py) | AI 人声 + 钢琴混音（人声链 + loudnorm） |
| [`cases/02-choir-performance/audio/`](cases/02-choir-performance/audio/) | 验证案例 02 的合成结果：合唱+钢琴、分轨 |
| [`cases/02-choir-performance/`](cases/02-choir-performance/) | 验证案例 02（合唱）：DTW 歌词、SATB 转录、钢琴旋律 |
| [`cases/02-choir-performance/score/`](cases/02-choir-performance/score/) | 验证案例 02 的**完整转录谱**：17 页 PDF + MusicXML + MIDI |
| [`cases/01-solo-recording/`](cases/01-solo-recording/) | 验证案例 01（单人演唱）：分轨、LRC、段落表、配器地图、报告 |
| [`hybrid-plan.md`](hybrid-plan.md) | AI API × 传统合成器的组合方案 |
| [`demo/setup_audio_env.sh`](demo/setup_audio_env.sh) | 重建两个 Python 环境（`.venv` 编排 / `.venv-audio` 分离+分析） |
| `demo/samples/persephone*.mp3` | 测试素材（ccMixter, CC-BY 3.0, snowflake；含官方 acapella 用于质检） |

> 环境说明：`demo/.venv`（编排/混音，~110 MB）与 `demo/.venv-audio`（torch CPU + demucs + librosa，~1.6 GB）。
> 两个都能用 `demo/setup_audio_env.sh` 重建；CI 里建议把 `.venv-audio` 做成缓存层。
