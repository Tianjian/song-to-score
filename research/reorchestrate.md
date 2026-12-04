# 把「分轨」变成「可重新编配的素材」再重新配器 —— 对 AI coding agent 的友好度调研

> 调研时间：2026-12 ｜ 基准环境：Ubuntu 24.04.5 LTS (noble)、i7-1165G7、RTX 2060 6 GB、PipeWire 1.0.5
> 在整条「音频二创流水线」中的位置：**第 4 段（重编配）**。输入＝上一段切好的 stems（人声/鼓/贝斯/其他）+ 段落边界；输出＝「换一批乐器重新演奏」的成品。
> 视角：**一个 coding agent 能不能不开 GUI、不点鼠标、只用命令/API，把 stems 变成一份重新配器过的音频，并且可复现、可无人值守。**
> 证据分级：✅ 本机实测 ｜ 📄 官方仓库/源码/文档核对 ｜ ⚠️ 第三方来源或推断 ｜ ❓ 未查证（本报告不猜）

---

## 0. 先看结论（10 条硬结论）

1. **这条路只有两种走法，成本差 100 倍：**
   - **符号路线**（audio → MIDI → 改配器 → SoundFont 渲染）：全程本地、$0、可 diff、可复现，但**转谱精度是天花板**；
   - **音频路线**（audio → audio-to-audio 模型 → 对齐）：保留原音色质感与"人味"，但**结构靠 strength 玄学**，且按次计费。
   本报告的建议是**两条都要，按乐器分工**：鼓/贝斯/钢琴走符号路线，弦乐群/pad/合成器 texture 走音频路线。

2. **「整轨混音直接转 MIDI」今天依然是死路。** `basic-pitch` 官方原话是「works best on one instrument at a time」；更关键的是它的 MIDI 输出**默认只有一条轨/一个音色，而且那个音色写死成 GM 4「电钢琴」**（源码 `note_creation.py`；只有开 `--multiple-pitch-bends` 时才按 pitch 拆乐器，那是为了塞 pitch bend，不是分声部）。你把整首歌丢进去，出来的是**一份没有声部信息的钢琴卷帘**——能听，但不能用来换编制。**先分轨不是优化，是前提。**

3. **转谱工具的可用性排序（按乐器，不是按论文 SOTA）：**
   **鼓 ≫ 钢琴(独奏) > 贝斯 > 人声/单旋律 > 吉他 ≫ 弦乐群/pad/合成器(≈不可用)**。
   鼓今天已经有**工程级**方案（`drum2midi`，2026 年，MIT，含力度与踩镲踏板），钢琴有 172 MB 的成熟模型，而**弦乐/铺底/合成器 pad 的复音转谱至今没有可用工具**——这是整条流水线最硬的一堵墙。

4. **`basic-pitch` 的输出 MIDI 里，tempo 是写死的 120 BPM**（`--midi-tempo` 默认 120）。它记录的是**秒**，不是拍。这意味着：**任何"重新编配"的下一步都必须自己做时间栅格化**——而**正确的做法是用上一段已经解出来的 `downbeats`/`beats` 数组**（见 §2.11），不要重新估 BPM。这是最容易被 agent 忽略、也最容易毁掉成品的一步。

5. **`MuseScore 4` 的命令行比想象中强，但它没有"改乐器"这个参数。** 它有的是：`-o` 转任意格式、`-j` 批量 JSON 作业、`-M` MIDI 导入操作文件（XML，含量化/连音/摇摆/简化时值）、`--sound-profile "MuseScore Basic"|"MuseSounds"`、`--score-meta`/`--score-transpose`/`--score-elements` 结构化输出。**"换配器"要么在 MIDI 层改 program，要么用 `-j` 里的 `.qml` 插件钩子**（插件在导出前执行）——后者是本报告发现的最有价值的自动化缝隙〔需实测〕。

6. **纯符号侧的"自动配器"并不存在可用的开源实现。** `music21` 能移调、分声部、`chordify()`、转 MusicXML；**它不能替你决定"这段该给英国管还是给中提琴"**。IRCAM 的 `Orchidea` 是这条路上唯一的严肃工具，但**闭源、GUI、mac/win、无 CLI**；`Synfire`（mac/win + iLok）和 `NotePerformer`（mac/win + Sibelius/Dorico/Finale 宿主）在 Linux 上直接出局。**自动配器 = 规则 + 搜索，审美那一步必须人来定规则。**

7. **AI 侧"换编制"最实用的是 Stable Audio 的 audio-to-audio，而 `strength` 的语义是反的、必须先搞懂**：官方定义是 **denoising 强度**——`strength=0` 输出≈输入，`strength=1` 等于完全不用输入音频。所以"保结构换编制"要 **0.25–0.45**，不是"越大越像"。SA3 端点 `POST /v2beta/audio/stable-audio/audio-to-audio`，`strength` 0–1 默认 1，**8 credits = $0.08/次**，异步 202 + 轮询。

8. **"局部重画"比"整段重画"可靠一个数量级**：Stable Audio 的 `inpaint`（`mask_start`/`mask_end`，0–380 s）和 ACE-Step 的 Repainting（起止秒）都是**等长原位替换**，天然不需要对齐；而整段 a2a 会产生时长/相位漂移，必须再过一遍 rubberband 对齐。

9. **音色库这一层，许可比音质更容易踩雷**：`MuseScore_General` = MIT 可商用；`FluidR3` = MIT；`VSCO2 CE` = CC0（最省心）；`Salamander` = CC-BY-3.0（要署名）；`GeneralUser GS` = 自定义 GeneralUser GS License v2.0（可商用、可改，但要随附许可）；**`Muse Sounds` 是另一回事**——EULA 允许你卖用它的音源做出来的音乐，但**样本本身是 Muse 的财产，不能拆出来当音色库用**。
   另注：**`sfizz` 仓库 2025-03 已 archived**，别再把它当长期依赖。

10. **今天真正无法自动化的只有三件事**（详见 §7）：复杂混音的自动转谱、自动配器的**审美判断**、以及"哪个音色配这段好听"。**其余全部可以无人值守**——包括本机已验证的"MIDI → 换 program → 渲染"整段（3 分钟 4 轨，1.2 秒渲完）。

---

## 1. 评分口径与本机基线

沿用本系列同一口径（6 维 → 1–5 分）：

| 维度 | 问的问题 |
|---|---|
| **H 无头** | 没 GUI / 没 X / 没声卡，能跑完吗？ |
| **I 接口** | 有没有参数化 CLI / Python / REST？参数覆盖关键旋钮吗？ |
| **R 可复现** | 同输入同输出吗？中间产物能 diff 吗？ |
| **F 反馈** | 退出码 + stderr + 结构化结果？失败能定位吗？ |
| **D 安装** | 一条命令装得上吗？依赖会不会把现代 Python 拖死？ |
| **C 成本** | 许可 + 调用费 |

### 1.1 本机现状（✅ 实测，2026-12-03）

```
ffmpeg 6.1.1-3ubuntu5          ✅ 有，且带 rubberband / atempo / loudnorm / astats 滤镜
.venv: numpy 2.5.5, soundfile 0.14.0, mido 1.3.3, pedalboard 0.9.26
                               ✅ 有（mido 可直接写/改 MIDI，够做量化与重配器）
fluidsynth / sox / lilypond / mscore / sfizz
                               ❌ 不在 PATH —— 但 demo/localroot/ 里有：
                               fluidsynth 2.3.4、sox、csound、FluidR3_GM.sf2
basic-pitch / torch / music21 / partitura / ms3 / madmom
                               ❌ 未装（本报告**未安装任何东西**，符合约束）
```

**关键判断：本机现状足以跑「符号路线」的右半段**（MIDI → 改配器 → 渲染 → 混音），缺的只是左半段（audio → MIDI）的一个转谱器。

### 1.2 本机实测：重配器的"最小闭环"跑通了

四轨 MIDI（钢琴/弦乐/贝斯/鼓，8 小节 @100 BPM）→ fluidsynth 离线渲染：

```bash
# ✅ 实测：19.2 s 的音乐，0.21 s 渲完（约 90× 实时）
$FLUID -ni -F out.wav -r 44100 -g 0.7 FluidR3_GM.sf2 orch_src.mid

# ✅ 实测：3 分钟 4 轨（182.2 s），1.20 s 渲完，峰值内存 175 MB
#    wav = 32.1 MB，flac = 8.3 MB（-T flac）
```

**然后只改 program change（不动一个音符）就完成了"重新配器"**：

| | 原始（钢琴/弦乐/贝斯） | 改后（弦乐合奏 48 / 大提琴 42 / 贝斯 32，贝斯升八度） |
|---|---|---|
| RMS | −24.67 dB | −25.76 dB |
| 峰值 | −8.11 dB | −10.59 dB |
| 渲染耗时 | 0.21 s | 0.21 s |
| md5 | 不同 | 不同 |

**这条结论很重要**：在符号路线上，「换一批乐器」= **改 8 个字节的 program number + 改音域**，代价接近零，且**结构 100% 保留**（BPM/和声/旋律/节奏一个字节都没变）。质量风险只剩一个：**新音色的音域/演奏法是否合理**（把弦乐四重奏的低音给到短笛会难听——这属于 §7 的审美判断）。

---

## 2. A 部分：音频 → MIDI / 音符（多乐器）

### 2.1 关键问题：整轨混音直接转 MIDI 会怎样？

先把机制说清楚，再谈工具。

**为什么必然失败（不是"精度不够"，是"信息不存在"）：**

1. **音区重叠 → 音符合并**。鼓的瞬态和贝斯的低频、人声和吉他的中频，在频谱上互相遮蔽。单声道 22.05 kHz 的输入经过 basic-pitch 之后，输出是**一个 pitch×time 的能量栅格**，同度/八度的重叠音会粘成一个音。
2. **没有乐器标签**。basic-pitch 是 instrument-agnostic——它不知道也不告诉你"这个 C4 是小提琴还是长笛"。而"重新配器"的核心动作恰恰是**按乐器换音色**。没有标签，后面全瞎。
3. **默认单轨、且音色写死成电钢琴**。`basic_pitch/note_creation.py` 里 `piano_program = instrument_name_to_program("Electric Piano 1")`（GM 4）——**所有音符默认都塞进这一个 program**；只有 `--multiple-pitch-bends` 时才 `instruments[note_number]`（"each pitch to its own instrument"，纯粹为了绕开 MIDI 不支持 per-note pitch bend 的限制，**不是真的在分乐器**）。所以就算你转出来了，**也没法分声部换编制**。
4. **力度/演奏法信息丢失**。转出来的是"有音高有起止"，没有 arco/pizz、没有连断、没有揉弦——这些恰好是"重新演奏"听起来像不像人拉的差别。
5. **节奏栅格是假的**。`--midi-tempo` 默认 120（见下），音符时间戳来自音频秒数；**原曲 96 BPM 的 swing 会被写成 120 BPM 的直拍**。

**多乐器模型（MT3/YourMT3/Omnizart）能"尝试"整轨，但那是另一个赌注**：它们训练在 Slakh2100 这类**用 MIDI 渲染出来的合成混音**上，对真实录音有域偏移；而且它们输出的是"按音色分组的轨"，分组粒度是**训练集的 program 集合**（钢琴/吉他/贝斯/弦乐/鼓…），不是你真正想要的"这一轨小提琴、那一轨中提琴"。**真实混音上，它们的输出通常需要人工大修，agent 无法判断修没修对。**

> **结论：把"先分轨"当作硬前提。** 上一段的 stems 不是可选项，而是这一步的输入契约。分轨越细（4 轨 → 6/10 轨），这一段的成品率越高。

### 2.2 Spotify `basic-pitch` —— 默认选择，但要知道它的三条边界

📄 GitHub `spotify/basic-pitch`，**Apache-2.0**，PyPI `basic-pitch` **0.4.0**（2024-08-16 之后未再发版）。

**CLI（全部参数与默认值均取自 `basic_pitch/predict.py` 源码，不是猜的）：**

```bash
basic-pitch <output-dir> <input-1> [<input-2> ...]
```

| 参数 | 默认 | 说明（官方 help 原文要点） |
|---|---|---|
| `--onset-threshold` | **0.5** | onset 出现的最小似然，0–1 |
| `--frame-threshold` | **0.3** | 一帧"持续发声"的最小似然，0–1 |
| `--minimum-note-length` | **127.70** | 最短音符，**毫秒** |
| `--minimum-frequency` / `--maximum-frequency` | 无 | 按 Hz 掐掉范围外的音（**分轨后按乐器设范围，这是最有效的降噪旋钮**） |
| `--midi-tempo` | **120** | 写进 MIDI 的 tempo（⚠️ 与真实 BPM 无关） |
| `--multiple-pitch-bends` | off | 允许重叠音各占一个"乐器"（为了 pitch bend） |
| `--no-melodia` | off | 关掉 melodia 后处理 |
| `--save-note-events` | off | 额外存 **CSV 音符事件**（秒级起止 + pitch + 力度）← **agent 最该用它，别信 MIDI 的 tick** |
| `--save-model-outputs` | off | 存原始 npz（帧级概率，可自己重做后处理） |
| `--sonify-midi` | off | 顺手渲一版 wav（做 A/B 试听） |
| `--model-serialization` | 自动 | `tf` / `coreml` / `tflite` / `onnx` |
| `--sonification-samplerate` | 44100 | 渲 wav 的采样率 |

**运行时与 CPU 可用性（📄 PyPI 依赖 + README）：**

- Linux 默认装 **`tflite-runtime`**（仅 `python_version < "3.11"`）→ **纯 CPU 就能跑，不需要装 TensorFlow**。这是它对 agent 最友好的地方。
- `python_version >= "3.11"` 时会拉 `tensorflow<2.15.1`（因为 basic-pitch 固定了这个上界）。**⚠️ 推论：Python 3.12 上很可能装不上**（TF 2.15 只发到 3.11 的 wheel）——本机 venv 正是 3.12，所以本轮**没有本机实测**〔需实测：`pip install basic-pitch` 在 py3.12 的解析结果〕。**工程上就一句话：给转谱单独建一个 Python 3.10 的 venv。**
- 输入：任意采样率 → 内部重采样到 **22050 Hz、单声道**；支持 mp3/ogg/wav/flac/m4a。
- **输出 MIDI 的乐器是写死的 GM 4（Electric Piano 1）**，tempo 是 `--midi-tempo`（默认 120）→ **R1 的第 ③ 步必须先重写 program，否则你会得到一版电钢琴**。
- 单乐器准确率：官方 README 只说"可与更大的 AMT 系统竞争"，**不给数字**（论文 ICASSP 2022）〔❓ 无本机基准〕。

**对鼓/贝斯的适用性（这是分轨后最实际的两个问题）：**

| 轨 | 适用性 | 理由 |
|---|---|---|
| **贝斯** | **可用**（中） | 单声部为主、音域窄 → 用 `--minimum-frequency 30 --maximum-frequency 400` 能拿到干净的根音线。**但**低频的起音检测偏晚，转出来的音会"短一截"，需要量化时把 note-off 延长到下一音。 |
| **鼓** | **不可用** | 鼓是无音高打击；basic-pitch 会把 snare 的音量包络识别成某个低音（常见是 40–60 号音），得到一条**毫无意义的音高线**。**鼓必须走 §2.8 的专用工具。** |
| **人声** | 可用（中） | 单旋律准；气声/转音会被拆成多个音（把 `--frame-threshold` 提到 0.4、`--minimum-note-length` 提到 100 可缓解）。 |
| **弦乐群/pad/合成器** | **不可用** | 复音 + 持续音 + 大量泛音 → 输出几百个碎音。这是本报告最重要的一条负面结论。 |

**许可证**：Apache-2.0（可商用，含模型权重；模型随仓库分发）。

### 2.3 `piano_transcription_inference`（bytedance）—— 钢琴最准，但只认钢琴

📄 GitHub `qiuqiangkong/piano_transcription_inference`（**MIT**），PyPI 0.0.6（2025-01-26）。

```bash
# 仓库自带 example.py 的用法（📄 README）
python3 example.py --audio_path='resources/cut_liszt.mp3' \
                   --output_midi_path='cut_liszt.mid' --cuda
```

```python
# 📄 README 的库用法
transcriptor = PianoTranscription(device='cuda', checkpoint_path=None)  # 'cuda' | 'cpu'
transcribed_dict = transcriptor.transcribe(audio, 'out.mid')
```

- **模型大小：171.97 MB**（`CRNN_note_F1=0.9677_pedal_F1=0.9186.pth`，✅ 从 Zenodo record 4034264 的 API 读到文件大小）。
- **权重许可：CC-BY-4.0**（✅ 同上，Zenodo 元数据）；代码 MIT。
- **精度**：文件名自带指标——note F1 **0.9677**、pedal F1 0.9186（📄 官方发布名，非本机复现）。
- **输出**：`.mid`，**带踏板 CC64**（这点在"重新配器"里很有用：踏板是演奏法信息）。
- **已知坑（📄 README）**：开发于 Python 3.7 + PyTorch 1.4（可跑新版但不保证）；需要 ffmpeg 读 mp3；内存不足会直接被 `Killed`；Windows 未测试。
- **CPU 可用性**：`device='cpu'` 明确支持，但模型 172 MB + CRNN 递归回归，CPU 上比 basic-pitch 慢〔需实测 RTF〕。

**判断**：如果 stems 里有**独立的钢琴轨**（钢琴曲二创场景），它是首选。否则对"重新配器"意义有限。

### 2.4 `MT3`（Google Magenta，2021/2022 论文，2023 之后基本冻结）

📄 GitHub `magenta/mt3`（**Apache-2.0**，★1.78k；API 显示 2026-10 有过一次 push，但代码层面仍是 T5X 时代）。

- **框架：T5X（JAX）**，不是 PyTorch。README 明说：**"For now, we do not (easily) support training."**
- **可用入口只有 Colab**：`mt3/colab/music_transcription_with_transformers.ipynb`，两个 checkpoint——ISMIR 2021 的**钢琴**模型、ICLR 2022 的**多乐器**模型。
- **权重许可**：仓库 Apache-2.0；checkpoint 托管在 Google Cloud Storage 上，**卡面上没有单独声明权重许可**〔❓ 未查证，商用前必须确认〕。
- **现状判断**：**能跑但不该作为新流水线的地基**。T5X + 旧 JAX 的安装地狱，对 agent 的 D 维度是灾难。它的价值是"论文层面的多乐器转谱基线"。

### 2.5 `YourMT3`（2024，多乐器 + 鼓）

📄 GitHub `mimbres/YourMT3`（**GPL-3.0**，★260；最后 push **2024-11-29**）。YourMT3+（MLSP 2024）的代码是 **pre-release**（README 里指向 issue #2 的 comment）。

- **权重**：HuggingFace `mimbres/YourMT3`，**license = apache-2.0**（✅ HF API 实测），仓库里有 5 个 `model.ckpt`（路径形如 `logs/2024/mc13_256_all_cross_v6.../checkpoints/model.ckpt`）——即"多任务/多数据集"的若干变体，**选哪个是门学问**〔需实测〕。
- **安装**：官方走 conda + `environment.yml` + `pip install -e .`；不是一条 `pip install`。
- **入口**：官方给的是 **HuggingFace Space（免费 GPU）** 和 Colab，**不是稳定 CLI**〔需实测是否有 `yourmt3 transcribe` 之类入口〕。
- **判断**：**2026 年仍是"研究可用、工程半成品"**。GPL-3.0 对闭源产品也不友好。如果一定要多乐器转谱，它是目前最像样的开源选择；但要接受"围绕它写胶水"。

### 2.6 `Omnizart`（多乐器 + 鼓 + 和弦 + 拍点，CLI 最规整）

📄 GitHub `Music-and-Culture-Technology-Lab/omnizart`（**MIT**，★2.0k，PyPI **0.6.3 / 2026-05-31** —— 出乎意料地还在更新）。

```bash
pip install omnizart
omnizart download-checkpoints          # 📄 必须单独下载权重

omnizart music transcribe in.wav -m Pop -o out.mid     # 📄 文档原文用法
omnizart drum  transcribe in.wav -o drums.mid
omnizart chord transcribe in.wav
omnizart vocal transcribe in.wav
omnizart beat  transcribe in.wav
```

- **`omnizart music` 的 mode**：**Piano / Stream / Pop**（📄 文档）——`Stream` 用于"流媒体里的多乐器混音"。
- **`omnizart drum` 的输出**：MIDI；**标签是 5 类**（BD/SD/HH/TT/CY 量级，📄 论文与文档 `drum/labels.py`）——比 GM 的 47 类鼓细，映射回 GM 要自己写表。
- **`-o` 按扩展名决定格式**（可 MIDI、CSV 等，📄 文档）。
- **两个硬坑**：
  1. **依赖 `madmom>=0.16.1`**（✅ PyPI 元数据）。madmom 是 2018 年的库，需要旧 numpy/Cython 才能编译——**在 py3.11/3.12 + numpy 2.x 上大概率装不上**〔需实测〕。这是它"看着 MIT 很好装、实际装不上"的原因。
  2. README 自己写：**drum 模型训练有 unknown bug（loss 不收敛），只能用官方 checkpoint**；**ARM macOS 不兼容**。
- **许可证**：MIT（代码）；checkpoint 许可未单独声明〔❓〕。

### 2.7 `aria-amt`（2024/2025 钢琴 SOTA 路线的工程实现）

📄 GitHub `EleutherAI/aria-amt`（**Apache-2.0**，★79，push 2025-12）。

```bash
# 📄 README 原文
aria-amt transcribe \
    medium-double \
    <path-to-checkpoint> \
    -load_path <path-to-audio> \
    -save_dir <path-to-save-dir> \
    -bs 1 \
    -compile
```

- **权重要自己 wget**：`huggingface.co/datasets/loubb/aria-midi/resolve/main/piano-medium-double-1.0.safetensors`（📄 README）。注意它挂在 **datasets** 仓库下，不是 models 仓库。
- **要求 Python 3.11**（📄 README 原文 "Requires Python 3.11"）；`-compile` 显著提速但要等编译；`-q8` int8 量化**只在支持 BF16 的 GPU 上**可用。
- **仅钢琴**。
- **判断**：想追"钢琴 SOTA"时值得试；对"多乐器重新配器"帮助有限。它的 neighbor 论文（`amt-os/ai4m-miros`，★5）是 2025 转录竞赛冠军，可作为后续观察点。

### 2.8 鼓：这是唯一"今天就能写好流水线"的乐器

#### (1) `drum2midi`（2026，**推荐**）

📄 GitHub `miraer/drum2midi`（**MIT**，push 2026-11-25）。定位精准：**"把混音里的鼓变成 MIDI，只用开源模型"**。

```bash
# 📄 README 原文（$py = .venv 里的解释器）
$py drum2midi.py "drums.wav" -o out.mid              # 鼓 stem 进，MIDI 出
$py drum2midi.py "song.mp3"  -o out.mid --from-song  # 整首进：先 htdemucs 抽鼓
$py drum2midi.py "folder/"   -o "midi/"              # 批量：一个文件一个 MIDI
$py drum2midi.py "drums.wav" --separator larsnet     # ~50× 更快，质量略低
$py drum2midi.py "drums.wav" --no-separate           # 最快，力度恒定 100
$py drum2midi.py "drums.wav" --quantize 16 --tempo 120
$py drum2midi.py drums.wav -o out.mid --device cpu
```

- **流水线（📄 README 的架构图）**：`htdemucs 抽鼓（仅 --from-song）→ ADTOF 出 onset+类别 → 逐鼓分离 → 力度/踏板模型 → MIDI`。也就是说**它把你上一段的分轨和这一段的转谱缝在一起了**。
- **量化/映射旋钮**：`--quantize 16`、`--tempo 120`、`--notes 36=35,49=57`（改音符号）、`--channels 36=3`（把某个鼓踢到独立通道）、`--pedal`。
- **自带评测（📄 README 表）**：MDB 语料 0.882 vs 商业品 ReStem 2 Pro 0.834；ENST-Drums 语料 0.837 vs 0.835（作者自己诚实标注"在更大的语料上两者无差别"）。
- **依赖**：Python **3.10–3.13（推荐 3.12）**、需要 `ffmpeg` 在 PATH、首次运行下载 **~400 MB** 的 MDX23C 分离模型、仓库自带 2.3 MB 的 velocity/pedal 模型（scikit-learn pickle）。
- **为什么它 agent 友好**：正统 CLI + 明确的输入输出 + 批量模式 + `--device cpu` + MIT。

#### (2) `ADTOF` / `ADTOF-pytorch`

- `MZehren/ADTOF`：**CC BY-NC-SA 4.0**（✅ README 明写）→ **禁商用**。仓库是"论文附加材料"，入口是 Jupyter notebook（`bin/drumTranscriptor.ipynb`）或 Colab，**没有 CLI**。
- `xavriley/ADTOF-pytorch`：把 Keras 权重转成 PyTorch（只需 torch/librosa/pretty_midi），**性能只降约 0.2% F-measure**（📄 表：88.74 → 88.51）。**但仓库没有 LICENSE 文件**（GitHub API `license: null`）→ **默认版权保留，不能商用/不能随意分发**。用它做原型可以，做产品不行。
- 结论：**ADTOF 系是"数据集与论文"，`drum2midi` 是"能进流水线的产品"。**

#### (3) `omnizart drum`

见 §2.6：CLI 最规整，但 madmom 依赖是拦路虎。它的价值是 5 分类更细、且同一套命令还能出 chord/beat。

### 2.9 商业转谱：Klangio 是唯一"文档级 REST"的

#### Klangio（✅ 官方 API 文档逐条核对）

```http
POST https://api.klang.io/transcription
  header: kl-api-key: <KEY>
  query:  model=universal&title=...&composer=...&webhook_url=https://...
  form:   file=@in.wav, outputs=[midi, mxml, pdf]     # outputs 可多个
→ 200 {job_id, creation_date, deletion_date, status_endpoint_url, regen flags...}

GET https://api.klang.io/job/{job_id}/status
GET https://api.klang.io/job/{job_id}/{format}       # xml / midi / midi_quant / gp5 / pdf
```

- **输出格式（✅ 文档列举）**：`mxml`(MusicXML)、`gp5`(Guitar Pro 5)、`midi`、**`midi_quant`(已量化)**、`pdf`。**注意有 `midi_quant`**——对"重新配器"来说，量化版直接可用，省掉自己做栅格化。
- **结果保留 14 天**（✅ "Results will be available for 14 days"）→ **必须在流水线里立刻落盘**。
- **模型清单（✅ 逐条）**：`detect`（自动选模型）、`universal`、`piano`、`guitar`、`bass`、`vocal`、`lead`（主旋律+和弦）、`drums`、`wind`、`string`、**`piano_arrangement`（直接把音频做成钢琴改编谱）**。
  - 👉 **`piano_arrangement` 和 `string` 是这条流水线上最值钱的两个模型**：前者是"整段 → 可演奏钢琴谱"，后者是"弦乐组转谱"——正好补上 §2.2 的空白。**代价：付费、且成了黑盒依赖。**
- **附带能力**：source separation、beat tracking、chord recognition、strum recognition（同一套 job 模型）。
- **价格**：dashboard 里选套餐〔❓ 未能读 pricing 页，DNS 不通；本报告不猜单价〕。
- **agent 友好度**：异步 job + webhook + 5 种格式 → **4 分**（扣分在"必须联网付费 + 结果 14 天"）。

#### Music.ai（Moises 的企业侧）

- 上一段报告已按官方文档记录：`GET /upload` → `POST /job` → `GET /job/:id`，模块化计价（转谱类：Chords \$0.04/min、Beats \$0.03/min、Sections \$0.04/min、**General Purpose Transcription \$0.08/min**）。
- **本轮复核受限**：`docs.music.ai` 在本机 DNS 不通，只确认了 `music.ai` 域名可达、`/docs/api/jobs/` 404。**"General Purpose Transcription 是否输出 MIDI"仍然 ❓**（上一段就标了 ⚠️，本轮没有新证据）。**别拿它当 basic-pitch 的替代品下单。**
- 唯一确定的是：**它的转谱模块价格按分钟计，是最透明的计价方式**。

#### Moises（消费端 App）

- Moises 是 C 端产品（App Store 描述里含"音频转 MIDI"作为 **Studio/Pro 功能**）⚠️；**没有面向开发者的转谱 REST**（开发者入口是 Music.ai）。**要给 agent 用，只有 Music.ai 这条路；Moises App 只能人工点。**

### 2.10 各乐器转录的"可用性排序"（本报告的核心判断之一）

| 排名 | 乐器/素材 | 今天最优解 | 输出质量 | agent 可无人值守？ |
|---|---|---|---|---|
| 1 | **鼓** | `drum2midi`（MIT，CLI） | 工程级（F≈0.84–0.88） | ✅ 可以，含量化/力度 |
| 2 | **钢琴（独奏）** | `piano_transcription_inference`（172 MB, CC-BY-4.0）→ 追 SOTA 用 `aria-amt`/Klangio `piano` | 高 | ✅ 可以 |
| 3 | **贝斯（单轨）** | `basic-pitch` + 频率窗 30–400 Hz | 中（根音准，细节丢） | ✅ 可以 |
| 4 | **人声旋律** | `basic-pitch`（单旋律） | 中（气声/转音会碎） | ✅ 可以 |
| 5 | **吉他** | `basic-pitch` / Klangio `guitar`（出 gp5 tab） | 中低 | ⚠️ 需人修 |
| 6 | **弦乐组 / wind** | **Klangio `string`/`wind`（付费）** ；开源无解 | 未知（黑盒） | ⚠️ 付费可跑，质量不可控 |
| 7 | **pad / 合成器 / 环境声** | **无** | — | ❌ 不可用 |
| 8 | **整首混音（不分轨）** | 不接受 | — | ❌ 别试 |

### 2.11 与上一段（`separate-structure.md`）的接口契约

上一段的产出是 **stems + 一个结构 JSON**（`allin1` 的契约：`bpm` / `beats` / `downbeats` / `beat_positions` / `segments[].label`）。这一段**必须把它当输入，而不是再估一遍节奏**：

| 上一段给的 | 这一段怎么用 | 千万别做的事 |
|---|---|---|
| `stems/*.wav`（vocals / drums / bass / other） | 逐轨单独转谱（§2.2–2.8） | ❌ 把 4 轨混回去再转 |
| `downbeats`（秒数组） | **小节网格的唯一真源**：段落按 downbeat 对齐，音符按 `beats` 量化 | ❌ 用 basic-pitch 的 120 BPM，或用 `bpm` 反推小节线（第 30 秒就开始漂） |
| `beat_positions`（第几拍） | 决定 4/4 与 3/4 段落该量化到几分音符 | ❌ 假设全曲 4/4 |
| `segments[].label`（intro/verse/chorus…） | **决定哪段走 R1/R2（保结构）、哪段走 R3/R4（重画）** | ❌ 全曲一套参数 |
| 段落起止秒 | R4 的 `mask_start`/`mask_end` 直接用（注意：inpaint 的 mask 是**绝对秒**，不是相对段长） | ❌ 用相对偏移 |

> **一句话**：上一段已经把「时间轴」解出来了，这一段**不要再自己解**。转谱器只负责"音高"，节奏全部由 `downbeats`/`beats` 决定——这样即使 basic-pitch 的 120 BPM 是错的，最终成品也是对的。**这也是 R1 能被信任的根本原因。**

---

## 3. B 部分：MIDI → 乐谱 / 再编配

### 3.1 `MuseScore 4`：记谱领域的自动化标杆（但也有明确的"没有"）

📄 **GPLv3**（✅ 手册原文 "released under the GNU General Public Licence (GPLv3)"）。**Ubuntu 24.04 的 apt 里没有 4.x**（只有 `musescore3`/`musescore` 2.x，见 `research/linux-daw.md` §8 的核对），要 4.x 得用官方 AppImage/.deb/Flatpak。

**命令行全貌（✅ 从 `src/app/internal/commandlineparser.cpp` 源码逐条读出）：**

| 选项 | 作用 | agent 用法 |
|---|---|---|
| `-o, --export-to <file>` | 按扩展名转格式，**切到 converter 模式，完全不启 GUI** | 核心 |
| `-j, --job <file.json>` | **批量作业**（见下） | 核心 |
| `-M, --midi-operations <file>` | MIDI 导入操作文件（**XML**） | 量化/连音/摇摆 |
| `-S, --style <file>` | 先载入样式文件 | 统一排版 |
| `-f, --force` | 忽略"文件损坏/版本不符"警告 | CI 必加 |
| `--sound-profile <p>` | `"MuseScore Basic"` 或 `"MuseSounds"`（配合 `-o .mp3` 或 `-j`） | **音源切换** |
| `--score-meta` | 元数据 → **JSON 到 stdout** | 结构化反馈 |
| `--score-media` | 除 mp3 外所有媒体 → 一个 JSON 到 stdout | 批量出图/出音频 |
| `--score-parts` / `--score-parts-pdf` | 出分谱（.mscz 或 JSON） | 分谱流水线 |
| `--score-transpose <options>` | 导出前移调 | **改调性** |
| `--score-elements` | 扫描谱面元素 → JSON | 审计 |
| `--transpose <options>` | 在 `-o` 之前移调 | 同上 |
| `--page` / `--region` | 只导某页/某区域 | 缩略图 |
| `--unroll-repeats` | 展开反复 | 渲染时长可控 |
| `-b, --bitrate` | mp3 码率(kbps) | — |
| `-r, --image-resolution` | 图片 DPI | — |
| `-P, --export-score-parts` | 配 `-o x.pdf` 时把分谱附在后面 | — |
| `--diff` / `--raw-diff` | 两份谱面做差分 | **回归测试神器** |
| `--run-test-script` | 跑脚本测试 | CI |
| `-F / -R` | 出厂设置 / 恢复默认但保留偏好 | 隔离环境 |
| `--long-version` | 版本+git rev，**不启 GUI** | 冒烟测试 |

**批量作业 `-j` 的 JSON 规范（✅ 手册 "Batch conversion job JSON format" 原文）：**

- 顶层必须是 **JSONArray**（可为空）；
- 每个元素是对象，键：`in`（输入文件名）、`out`（输出目标）、`plugin`（`.qml` 插件名，**在导出前执行**）；`out` 与 `plugin` **至少要有一个**；
- `out` 可以是**字符串**，也可以是**数组**（一次写出多种格式，不重新打开文件）；
- `out` 数组里还可以嵌套 `["前缀", "后缀"]` 二元组 → **自动抽分谱**（文件名 = 前缀 + 分谱名 + 后缀）；
- **合法扩展名（原文全表）**：`flac metajson mid midi mlog mp3 mpos mscx mscz musicxml mxl ogg pdf png spos svg wav xml`；
- **环境变量**：`SKIP_LIBJACK`（跳过 JACK 初始化，CI 里很有用）、`XDG_CONFIG_HOME`、`XDG_DATA_HOME`。

```json
[
  {"in": "stem_bass.mid", "out": ["work/bass.mscz", "work/bass.musicxml"]},
  {"in": "arrangement.mscz", "out": ["out/arr.mp3", "out/arr.pdf"]}
]
```

```bash
# 单文件（converter 模式，不启 GUI）
mscore -f -o out.mp3 in.mscz
# 批量
mscore -j job.json
# 换音源渲染：MS Basic vs Muse Sounds
mscore -f -o out.mp3 --sound-profile "MuseSounds" in.mscz
# 只要结构化元数据（不进 GUI）
mscore --score-meta in.mscz
```

**MIDI 导入操作文件 `-M` 是 XML，不是 JSON（✅ 源码 `importmidi_operations.cpp` 逐项核出）：**

```xml
<!-- ⚠️ 关键：QuantValue / VoiceCount / Swing 的值是"整数索引"，不是字符串枚举（见下表） -->
<MidiOptions>
  <QuantValue>2</QuantValue>            <!-- 0=1/4 1=1/8 2=1/16 3=1/32 … 8=1/1024 -->
  <VoiceCount>3</VoiceCount>            <!-- 0=1声部 1=2 2=3 3=4 -->
  <HumanPerformance>false</HumanPerformance>   <!-- true=保留人味 / false=严格对齐 -->
  <Triplets>true</Triplets>             <!-- 以下六个是布尔：true/false -->
  <Duplets>false</Duplets>
  <Swing>0</Swing>                      <!-- 0=none 1=shuffle 2=swing -->
  <SplitStaff>false</SplitStaff>        <!-- 跨谱表拆分（钢琴左右手） -->
  <ClefChanges>false</ClefChanges>
  <SimplifyDurations>true</SimplifyDurations>  <!-- 鼓轨常用 -->
  <ShowStaccato>false</ShowStaccato>
  <DottedNotes>false</DottedNotes>
  <RecognizePickupBar>true</RecognizePickupBar> <!-- 弱起 -->
  <MeasureCount2xLess>false</MeasureCount2xLess>
</MidiOptions>
```

| 元素 | 取值 | 源码依据 |
|---|---|---|
| `QuantValue` | **整数 0–8**，依次 1/4、1/8、1/16、1/32、1/64、1/128、1/256、1/512、1/1024 | `importmidi_operations.cpp` 的 `switch(index)` 表；越界只打一条 `unknown max quantization value` 日志（**不报错、静默忽略**——这是坑） |
| `VoiceCount` | **整数 0–3** → 1/2/3/4 声部 | 同上 `VoiceCount::V_1..V_4` |
| `Swing` | **整数 0–2** → NONE / SHUFFLE / SWING | 同上 |
| 其余（`Triplets` 等 6 个 + 5 个 bool） | `true`/`false` 文本 | `readBoolFromXml()` |

**三个 agent 必须知道的"没有"：**

1. **没有"改乐器"的 CLI 参数。** 换配器只能在三处发生：(a) 改 MIDI 的 program_change（最干净，见 §1.2 实测）；(b) 改 `.mscx`/`.mscz` 里的 `<Instrument>` 节点（mscz 是 zip+XML，可脚本改，但要懂 schema）〔需实测〕；(c) **`-j` 的 `plugin` 钩子**：`.qml` 插件在导出前跑，理论上可以读一个 JSON 配置批量改乐器 → **这是最像"官方给的自动化缝隙"的地方，但插件 API 需要读 MuseScore 的插件文档**〔需实测，风险：插件 API 在 4.x 变动频繁〕。
2. **渲染音频需要音源。** `-o out.mp3/wav` 依赖内置合成器 + `MS Basic.sf3`；容器/CI 里若没装音源，会渲成静音或只有钢琴〔⚠️ 上一段报告已记录，本轮未复现〕。可用 `--sound-profile` 显式指定，或用 `-s/--no-synthesizer` 明确不要声音。
3. **`--score-transpose` 的 options 是 JSON 字符串，但 schema 未在手册展开**〔❓〕。

### 3.2 Muse Sounds / MS Basic 的许可（这里最容易出事）

| 音源 | 许可状态 | 能不能用来做成品 | 能不能当通用音色库 |
|---|---|---|---|
| **MS Basic（`MS Basic.sf3`）** | 随 MuseScore 分发；其许可证文件沿用 `MuseScore_General` 的 MIT 声明（⚠️ 社区指出 `MS Basic_License.md` 内容仍是 2020 年那份、名字没改） | ✅ 可以（MIT） | ✅ 可以（SF2/SF3 本身就是通用格式） |
| **Muse Sounds（Muse Hub 下载的音色包）** | **专有 EULA**（`musehub.com/eula`）。官方论坛的答复是"**可以卖用 Muse Sounds 做的音乐**"，但 **Sound Files 的所有权归 Muse Group** | ✅ 可以（商业作品） | ❌ **不行**：不能把样本拆出来喂给别的采样器/做音色库 |
| **MuseScore_General.sf3** | **MIT**（✅ musescore.org 手册原文，指向 `share/sound/FluidR3Mono_License.md`） | ✅ | ✅ |

> **流水线含义**：如果成品要商用且要"一键可复现"，**用 MS Basic / MuseScore_General / FluidR3 渲**；Muse Sounds 只在"人工试听确认"的环节用，**不要把它写进无人值守的渲染脚本**（它需要 Muse Hub 账号登录下载，本身就不 headless）。

### 3.3 `LilyPond` —— 纯文本，agent 的原生语言

📄 **GPL**，当前稳定版 **2.26.0**（✅ lilypond.org/download.html）。

- 输入是 `.ly` 文本（可 diff、可程序生成），输出 PDF/PNG/SVG，`.ly` 里写 `\midi { }` 块还会**同时产出 `.midi`**〔📄 标准用法；本轮未本机实测〕。
- **agent 友好度 5 分**：文本进、文件出、无 GUI、可复现。缺点：**排版语言的学习曲线**，以及"从 MIDI 自动生成可读谱"不是它的强项（它是"手写谱 → 排版"，不是"MIDI → 谱"）。**在"重新配器"里它的位置是：把 MIDI 的声部结构写成总谱给人看/给下一段流程用，而不是音频渲染。**
- 与 MuseScore 的分工：**LilyPond 出"好看的谱"，MuseScore 出"能渲染音频的工程"。**

### 3.4 `music21` —— 能做和不能做，必须分清

📄 PyPI **10.5.2**（2026-10-28），**要求 Python ≥ 3.11**，**BSD-3-Clause**（✅ LICENSE 头）。

**能做（📄 文档级能力）：**

| 任务 | 入口 |
|---|---|
| MIDI/MusicXML 互转 | `converter.parse(...)` / `stream.write('midi'\|'musicxml', fp=...)`；MIDI 读入可 `quantizePost=True` 量化 |
| 移调 | `stream.transpose(interval)`（按音程或半音数） |
| 换乐器 | `part.insert(0, instrument.Trumpet())` |
| **和弦化** | `stream.chordify()` → 把复音流压成和弦序列（**做"和声骨架 → 重新配器"的关键**） |
| 和声/调性分析 | `roman` / `key` / `analyze('key')` |
| 声部/织体操作 | `voices`、`flatten()`、`makeMeasures()`、`makeNotation()` |
| 统计/特征 | `analyze`、`corpus`、`graph` |
| 生成式算法 | `alpha`/`serial`/`trecento` 等模块（**规则作曲，不是 AI**） |

**不能做（这条要写进产品预期）：**

- **不能"配器"**：没有"把这段和声分给木管四重奏"的模型；`chordify()` 给你和弦，**给不了配器法**。
- **不能判断"好不好听"**：音区重叠、声部交叉、doubling 是否浑浊——全是人的判断。
- **不能可靠地把"真实演奏的 MIDI"变成"可读的谱"**：`makeNotation()` 是启发式的，切分/连音/跨小节会乱；这是它和"专业记谱软件"的差距。
- **不是 CLI**：它是库。agent 需要写 20 行 Python——这反而更好（可 diff、可测试）。

### 3.5 `partitura` / `ms3` —— 符号数据的两个专业工具

| | `partitura` | `ms3` |
|---|---|---|
| 许可 | **Apache-2.0**（✅ LICENSE） | **GPL-3.0-only**（✅ PyPI） |
| 版本/Python | 1.9.0 / ≥3.10 | 2.7.1 / ≥3.10 |
| 能读 | MusicXML、MIDI、**Humdrum kern**、MEI | **MuseScore 3 和 4 的 `.mscx`/`.mscz`**（📄 README 原文 "parses MuseScore 3 and 4 files, dispensing with lossy conversion to musicXML"） |
| 能写 | MusicXML、MIDI | 主要出 **TSV/DataFrame**（不写回谱面） |
| 强项 | **performance ↔ score 对齐**（演奏 MIDI 与谱面对齐，做"人味"分析） | **直接读 MuseScore 工程**，拿到音符/力度/谱表结构，绕开 MusicXML 的有损转换 |
| 对 agent 的意义 | 若要做"保留原演奏细微差别的重新配器"，它是对齐工具 | 若要"改 .mscz 工程里的乐器"，它是解析器（**但 GPL-3.0**，闭源商用要小心） |

### 3.6 自动配器 / 编曲：今天到底有什么

| 工具 | 平台 | 许可/价格 | 有无 CLI/API | 能不能无人值守 | 判断 |
|---|---|---|---|---|---|
| **`music21`（自写规则）** | Linux | BSD-3 | 库 | ✅ | **唯一能在 Linux 无人值守跑的"自动配器"**——但你要自己写规则（音区表、doubling 规则、密度规则） |
| **`Orchidea`**（IRCAM，target-based orchestration） | mac/win（GUI） | 2018 起免费但**源码闭源** | ❌ | ❌ | 学术上最正统的"给一段目标音频找配器"；**Linux 上直接出局**〔❓ 平台细节未查证〕 |
| **`Synfire`**（Cognitone） | **mac/win only**（✅ 手册：安装需 **iLok**） | 商业 | ❌ | ❌ | 有"自动配器/声部进行"能力，但绑定 iLok + 无 Linux |
| **`NotePerformer 5`**（Wallander） | **mac/win only**（✅ 系统要求 macOS 10.9+/Win7+） | **$129** | ❌ | ❌ | 它不是"配器 AI"，是**演奏表现力引擎**（宿主：Sibelius 7.1.3+/Dorico 3.5+/Finale 27+）；v5 **不再支持 VST3 宿主** |
| **`Sibelius` / `Dorico`** | mac/win（**无 Linux 版**） | 商业 | 有限 | ❌ | 它们的"Arrange"功能是 GUI 里的对话框，不可脚本化 |

> **结论**：**"自动配器"在 Linux + agent 语境下 = 自己写规则 + music21**。没有现成的黑盒可买（除 Klangio 的 `piano_arrangement` 这种"单目标改编"）。

### 3.7 音色库：许可与体积（这是"能不能商用"的分水岭）

| 音色库 | 格式 | 体积 | 许可 | 商用 | 备注 |
|---|---|---|---|---|---|
| **FluidR3_GM** | SF2 | **142 MB**（✅ 本机 `ls -lh`） | **MIT**（📄 musescore.org 手册） | ✅ | 本机 `demo/localroot/usr/share/sounds/sf2/FluidR3_GM.sf2` 已有；GM 128 音色 + 鼓，**通用但不惊艳** |
| **MuseScore_General** | SF3/SF2 | 35.9 MB(SF3) / 208 MB(SF2) | **MIT** | ✅ | FluidR3 的修正版；MuseScore 2.2+ 默认 |
| **GeneralUser GS** | SF2 | 29.8 MB | **GeneralUser GS License v2.0**（自定义、宽松） | ✅ | 原文："可无限制用于自己的音乐创作，私人的或商业的；可修改、可用在软件项目里"；**但样本继承各自原始权利**，再分发要带许可 |
| **VSCO 2 Community Edition** | SFZ | 分乐器包 | **CC0-1.0**（✅ 第三方 notices 与仓库一致） | ✅ **无需署名** | **许可最省心的管弦乐音色**；质量够做小样 |
| **Salamander Grand Piano** | SFZ | **394 MB**(16bit) / 1.18 GB(24bit) | **CC-BY-3.0**（✅ sfzinstruments 页面） | ✅ **必须署名** | 48 kHz、16 层力度、Yamaha C5；钢琴独奏场景的性价比之王 |
| **Sonatina Symphonic Orchestra** | SFZ | ~500 MB | ❓（官网 `sso.mattiaswestlund.net` **已变成 "coming soon" 停放页**） | ❓ | **可用性风险**：官方站点没了，只能找镜像 |
| **FreePats** | SF2/SFZ | 各异 | ❓（逐包不同，多为 CC0/GPL） | ⚠️ 逐包确认 | 适合补冷门乐器 |
| **Muse Sounds** | 专有 | 数 GB | EULA（专有） | 作品可商用、**样本不可复用** | 见 §3.2 |

**工程建议**：流水线里**固定一套 SF2（FluidR3 或 MuseScore_General）做"可复现的默认音源"**；要更好听时按需换 VSCO2/Salamander，并把"用了哪套 + 许可"写进输出的清单文件。

---

## 4. C 部分：AI 侧的"重新编配"

### 4.1 Stable Audio 的 audio-to-audio（换风格/换编制的主武器）

📄 官方 API 文档（`docs.stability.ai`），两个端点并存：

| | **SA 2 / 2.5** | **SA 3.0** |
|---|---|---|
| 端点 | `POST /v2beta/audio/stable-audio-2/audio-to-audio` | `POST /v2beta/audio/stable-audio/audio-to-audio` |
| 同步性 | 同步返回音频 | **异步**：202 + `GET /v2beta/audio/results/{id}` |
| `strength` | 0–1，**默认 1** | 0–1，**默认 1** |
| `duration` | 1–190 s（默认 190） | 1–**380** s（默认 190） |
| `steps` | 文档未给上下界（默认 50；计费 `17+0.06*steps`） | **4–8**（默认 8） |
| `cfg_scale` | **仅 `stable-audio-2`** | 1–25（默认 1） |
| `model` | `stable-audio-2` / `stable-audio-2.5` | `stable-audio-3` |
| 价格 | SA2 默认 **20 credits**；SA2.5 **flat 8** | **flat 8 credits**（✅ 1 credit = \$0.01，见 pricing 页描述） |
| 上限 | 50 MB | 100 MB |

**`strength` 的语义必须背下来（✅ 官方原文）：**

> "Sometimes referred to as *denoising*… A value of **0** would yield audio that is **identical to the input**. A value of **1** would be as if you **passed in no audio at all**."

于是"保结构换编制"的正确区间是 **0.25–0.45**：

| strength | 会发生什么 | 用在 |
|---|---|---|
| 0.15–0.25 | 只换音色/轻微质感，和声与节奏几乎不动 | "把这轨弦乐换成合成器 pad" |
| **0.30–0.45** | 编制/音色明显变化，旋律轮廓与拍点大体保留 | **主力区间** |
| 0.55–0.75 | 结构开始漂（段落感、和声可能被改写） | "换个风格重编" |
| ≥0.85 | ≈ 只把输入当"参考氛围"重画 | 别用于"保留原曲" |

**`inpaint`（局部重画，保结构的更稳路线）**：`POST /v2beta/audio/stable-audio/inpaint`，参数 `audio` + `mask_start` / `mask_end`（0–380 s，默认 30 / 380）+ prompt。**等长原位替换**，天然对齐——比整段 a2a 可靠得多。

```bash
# 形如（参数名已核对；-F 只是 curl 的习惯写法，实际是 multipart）
curl -sS https://api.stability.ai/v2beta/audio/stable-audio/audio-to-audio \
  -H "Authorization: Bearer $STABILITY_API_KEY" \
  -H "Accept: audio/*" \
  -F audio=@stem_strings.wav \
  -F prompt="warm analog synth pad, wide, no drums, same harmony and rhythm" \
  -F model=stable-audio-3 \
  -F strength=0.35 -F duration=32 -F steps=8 -F output_format=wav
```

⚠️ 两条硬限制（✅ 文档原文）：**"We do not allow copyrighted content to be uploaded"**；单请求 ≤100 MB。**二创别人的歌 → 这条路线在法律上就走不通**，只能用于自有素材或已获授权素材。

### 4.2 RAVE（`nn~` / torch）—— 实时与离线都有，且**离线有正经 CLI**

📄 GitHub `acids-ircam/RAVE`（文档当前标注 **v2.4 beta**）。**离线命令（✅ 官方 CLI 参考逐条）：**

```bash
# 用导出的 .ts 或 run 目录/ckpt，把一个文件夹里的音频全部过一遍
rave generate --model my_model_streaming.ts --input sounds/ --out_path generations/
#   --mode stream|full      （stream=缓存卷积分块，full=整段）
#   --chunk_size <samples>  （stream 模式必须 > 模型感受野）
#   --loudness <dB>         （可多值 → 一次出多个增益版本）
#   --device cpu|cuda|cuda:0|mps
# 输出路径规则（官方原文）：<out_path>/<model name>/<mode>/<file>_loudness=<gain>.wav

# 把训练好的模型导出成 nn~ / VST / torch 可用的 .ts
rave export --run runs/my_model_abc123 --streaming
```

- **flags 是 absl 风格**：`--flag` / `--noflag`，多值 flag 可重复，list flag 逗号分隔，`rave <cmd> --helpfull` 打印全部默认值（✅ 文档原文）。
- **RAVE 做什么**：**音色/音质迁移（timbre transfer）**，实时可用。它**保留节奏与包络**（因为它是"音频自编码 + 潜空间重合成"），但**不保证音高内容"变成某种乐器"**——它是"换成另一种质感"，不是"换成小提琴"。
- **许可**：仓库/文档未在本轮核到明确 SPDX〔❓〕；**预训练模型各自有许可（IRCAM Forum 上通常 CC-BY-NC）→ 商用前必须逐个确认**。
- **判断**：适合"把一轨合成器变成有机质感""给鼓加磁带味"，**不适合"把弦乐四重奏重写成铜管五重奏"**。

### 4.3 DDSP —— 经典，但被时代拖住了

📄 GitHub `magenta/ddsp`（Apache-2.0〔📄 仓库；本轮 API 查询被限流，未复核〕）。

- 能力：**timbre transfer**（🎤→🎻 的官方 demo）、谐波加性合成、pitch detection、autoencoder。
- 现实：**主要入口是 Colab**；依赖 TensorFlow 2.x 时代生态，在现代 Python 上装起来的痛苦程度与 MT3 同级〔需实测〕。**它更适合当"论文复现/研究"工具，不适合当流水线组件。**

### 4.4 生成式"续写/变奏"：MusicGen 的 melody conditioning

📄 `facebookresearch/audiocraft`；权重 `facebook/musicgen-melody`，**license = cc-by-nc-4.0**（✅ HF API）→ **禁商用**。

- 机制：把参考音频的**chromagram** 作为条件（README 提到 melody 模型内部依赖 Demucs 抽旋律）〔📄/⚠️〕，生成"和声/旋律走向相近的新音频"。
- **它保什么**：调性、和声轮廓、大致的旋律动机。
- **它不保什么**：**精确的拍点与时长**。生成结果的长度由你请求的 duration 决定，**不是原段落的长度**，且相位不对齐。要"贴回原曲"必须自己做对齐（rubberband/atempo + 手工找 offset）。
- **agent 友好度低**：需要 GPU、模型下载、无官方 CLI（Python API），权重禁商用。

### 4.5 ACE-Step（Apache-2.0，本地，编辑能力最全）

📄 GitHub `ace-step/ACE-Step`（**Apache-2.0**）；权重 `ACE-Step/ACE-Step-v1-3.5B`，**license = apache-2.0**（✅ HF API）。

- **能力（✅ README）**：Text2Music、**Retake**（同 seed 微变）、**Repainting**（指定起止秒重画）、**Edit**（`only_lyrics` 保旋律 / `remix` 改旋律）、**Extend**（前后延长）、lyric2vocal、singing2accompaniment。
- **"重新配器"最相关的是 Edit + Repainting**：Edit 里有"**控制保留多少原始内容**"的参数，Repainting 是等长局部替换。
- **硬件**：README 明确"**Reduced Max VRAM to 8GB**"——本机 RTX 2060 6 GB **不够**，只能 `--cpu_offload`（会很慢）。
- **致命短板（agent 视角）**：**安装后的 `acestep` 入口只启动 Gradio 服务**（`--server_name/--port/--device_id/--bf16/--torch_compile/--cpu_offload`），**任务本身要在网页里点**。要无人值守只能：①用 `gradio_client` 调它的 HTTP 接口〔需实测接口名〕；②直接调 `acestep` 的 Python 管线类〔需实测类名/签名〕。**"半个 CLI"是它最大的减分项。**

### 4.6 "保结构"还是"重画"：一张表说清

| 方法 | 保 BPM | 保和声 | 保旋律 | 保音色 | 保**时长/相位** | 本质 |
|---|---|---|---|---|---|---|
| **符号路线**（MIDI + program change） | ✅ 完全 | ✅ 完全 | ✅ 完全 | ❌（换了） | ✅ 完全 | **重演奏**（最保真） |
| MuseScore/LilyPond 重排版 | ✅ | ✅ | ✅ | ❌ | ✅ | 重记谱 |
| **Stable Audio a2a (strength 0.3–0.45)** | ⚠️ 大体 | ⚠️ 大体 | ⚠️ 轮廓 | ⚠️ 新质感 | ⚠️ **会漂**（需 duration 固定 + 对齐） | **重画一半** |
| **Stable Audio inpaint（mask 区段）** | ✅ | ⚠️ 局部 | ⚠️ 局部 | ⚠️ | ✅ **等长** | 局部重画 |
| **ACE-Step Repainting** | ✅ | ⚠️ 局部 | ⚠️ 局部 | ⚠️ | ✅ 等长 | 局部重画 |
| ACE-Step Edit (remix) | ⚠️ | ⚠️ | ❌ 改 | ⚠️ | ⚠️ | 重编 |
| **RAVE / DDSP timbre transfer** | ✅ | ✅（不碰音高） | ✅ | ✅ 换成目标质感 | ✅ | **只换音色**（不是换乐器） |
| MusicGen melody | ❌ | ⚠️ 轮廓 | ⚠️ 动机 | ❌ | ❌ | 变奏重写 |
| Klangio `piano_arrangement` | ✅（谱面） | ✅ | ✅ | ❌ | ✅ | 改编成钢琴谱 |

---

## 5. D 部分：四条完整配方（本报告的重点）

> 每条都写清：输入 → 步骤/命令 → 输出 → 成本 → 质量风险 → 什么时候用。
> **【实测】标记的步骤是在本机跑过的；其余标 📄/〔需实测〕。**

---

### 配方 R1：「保结构 · 只换音色」——符号路线的最小可用闭环（推荐默认）

**适用**：你只想要"同一首歌，换一套乐器重新演奏"，且**不能让一个音符错位**。

```
stems/{bass,piano,vocal}.wav + 原曲 BPM
  → basic-pitch（逐轨，带频率窗）        → *.mid + *.csv(音符事件)
  → 外部 BPM 栅格化（把秒重算成 tick）    → 对齐后的 .mid
  → 按乐器分配 GM program + 音域          → .mid（"新编制"）
  → fluidsynth(SF2) 或 sfizz(SFZ) 渲染   → 每轨 .wav
  → ffmpeg 混音 + loudnorm               → 成品 .wav/.mp3
```

**命令骨架：**

```bash
# ① 转谱（逐轨！单乐器！）—— 参数来自 basic-pitch 源码
basic-pitch out/midi stems/bass.wav  --onset-threshold 0.45 --frame-threshold 0.35 \
  --minimum-note-length 90 --minimum-frequency 30 --maximum-frequency 400 \
  --save-note-events --midi-tempo 120

# ② 栅格化：读 CSV（秒）→ 用上一段的 downbeats/beats 重算 tick
#    （自己写 20 行 mido；不要相信 MIDI 里那个 120 BPM，也不要重新估 BPM —— 见 §2.11）
#    目标：note_on 落到 beat 网格；note_off 延长到下一个 onset（修 basic-pitch 的"短音"）

# ③ 换配器 = 改 program_change（✅ 本机实测：只改这一处，音频就变了，结构 0 变化）
#    bass: 33(电贝斯) → 32(原声贝斯) 或 38(合成贝斯1)  [同时把音域下移/上移八度]
#    piano: 0 → 48(弦乐合奏) / 4(电钢琴) / 11(颤音琴)

# ④ 渲染（✅ 本机实测：3 分钟 4 轨 = 1.20 s，flac 8.3 MB）
fluidsynth -ni -F out/new_bass.wav -T wav -r 44100 -g 0.7 FluidR3_GM.sf2 new_bass.mid \
  && fluidsynth -ni -F out/new_bass.flac -T flac -r 44100 -g 0.7 FluidR3_GM.sf2 new_bass.mid

# ⑤ 混音 + 响度（✅ 本机 ffmpeg 6.1.1 具备这些滤镜）
ffmpeg -y -i out/new_piano.wav -i out/new_bass.wav -i out/new_pad.wav \
  -filter_complex "[0][1][2]amix=inputs=3:normalize=0,loudnorm=I=-14:TP=-1.5:LRA=11" \
  -ar 48000 -ac 2 out/mix.wav
```

| 项 | 值 |
|---|---|
| **成本** | **\$0**（全本地；只有电费）。basic-pitch CPU + fluidsynth 1.2 s/3min |
| **质量风险** | ① 转谱错音（贝斯最稳、弦乐必然崩）② **量化后"人味"没了**（直拍感）③ 音色不匹配（GM 的弦乐很难听） |
| **验收** | `ffprobe` 时长与段落一致；`amix` 后 RMS 落在 −20~−14 dB；把新渲染的 bass 与原 bass 做互相关（`sox ... stat` / numpy），offset 应 < 30 ms |
| **什么时候用** | **默认首选**。尤其是"鼓/贝斯/钢琴"三件套；以及"必须与原唱对齐"的场景 |

---

### 配方 R2：「保结构 · 出总谱 + 换音源渲染」——要交付"谱"和"音频"两份

**适用**：需要给人看谱、或要用 MuseScore 的音源/MS Basic 渲染出比 SF2 好的音质。

```
对齐后的 multichannel .mid
  → mscore -M midiops.xml 导入（量化/连音/摇摆，一次定好）
  → mscore -j job.json     （同时出 mscz + musicxml + mp3 + pdf）
  → 需要换音源：--sound-profile "MuseScore Basic"
  → 需要换配器：改 MIDI program（回到 R1 的 ③），或 .qml 插件〔需实测〕
```

```bash
# MIDI 导入操作文件：XML（元素名已从源码核出；QuantValue 是整数索引 0–8，2 = 1/16）
cat > midiops.xml <<'XML'
<MidiOptions>
  <QuantValue>2</QuantValue>
  <VoiceCount>3</VoiceCount>
  <Triplets>true</Triplets>
  <HumanPerformance>false</HumanPerformance>
  <RecognizePickupBar>true</RecognizePickupBar>
  <Swing>0</Swing>
</MidiOptions>
XML

mscore -f -M midiops.xml -o work/arr.mscz   stems/all.mid
mscore -f -M midiops.xml -o work/arr.musicxml stems/all.mid

# 批量作业（JSON 规范已从官方手册核对）
cat > job.json <<'JSON'
[
  {"in": "work/arr.mscz", "out": ["out/arr.mp3", "out/arr.wav", "out/arr.pdf"]},
  {"in": "work/arr.mscz", "out": [["out/part_", ".pdf"]]}
]
JSON
SKIP_LIBJACK=1 mscore -f -j job.json --sound-profile "MuseScore Basic"

# 结构化反馈（stdout JSON，可直接 jq）
mscore --score-meta work/arr.mscz | jq '.'
```

| 项 | 值 |
|---|---|
| **成本** | \$0（GPLv3 + MIT 音源）。渲染耗时未测〔需实测：MuseScore 4 mp3 导出 RTF〕 |
| **质量风险** | ① **量化参数会毁掉律动**（`HumanPerformance=false` + 1/16 网格 = 死板；建议先 `true` 试一版）② 4.x 批量渲染在无音源容器里会静音 ③ `mscore` 的 `-o` 需要可用的音源与 `XDG_*` 目录，CI 里要显式设 |
| **验收** | `mscore --score-meta` 的 JSON 里声部数/小节数正确；导出的 mp3 用 `ffprobe` 核对时长；`--diff` 比较两版谱面 |
| **什么时候用** | 需要 PDF 总谱/分谱；或需要"用 MuseScore 音源"的成品；或需要"人工可在 GUI 里继续改"的中间产物（`.mscz`） |

---

### 配方 R3：「重画 · 换编制/风格」——音频路线，快、糙、有质感

**适用**：弦乐群/pad/合成器这种**转谱必崩**的素材；或者你要的是"另一种质感"，不是"另一种乐器"。

```
stems/strings.wav（段落，30 s 内最佳）
  → ffmpeg 修剪到段落边界 + 目标时长
  → Stable Audio audio-to-audio (strength 0.35, duration=段落长)
  → 时长/相位对齐（rubberband 或 atempo + 互相关找 offset）
  → 与原人声/鼓混音（原轨保留 → "保结构"靠原轨撑住）
```

```bash
# ① 精确修到段落长度（等长是后面能对齐的前提）
ffmpeg -y -i stems/strings.wav -ss 32.0 -t 28.0 -ar 44100 -ac 2 seg.wav

# ② a2a（参数名已核对；strength 0.35 = 保守换编制）
#    用 SA 2.5 的同步端点最省事：一个请求直接拿音频
curl -sS https://api.stability.ai/v2beta/audio/stable-audio-2/audio-to-audio \
  -H "Authorization: Bearer $STABILITY_API_KEY" -H "Accept: audio/*" \
  -F audio=@seg.wav \
  -F prompt="chamber strings, close mics, same phrasing and rhythm, no drums, no vocals" \
  -F model=stable-audio-2.5 -F strength=0.35 -F duration=28 -F output_format=wav \
  -o seg_new.wav

#    若要 SA 3.0（更长/更便宜/更强）：它是异步的 —— 先拿 id 再轮询
#    POST /v2beta/audio/stable-audio/audio-to-audio  → 202 {id}
#    GET  /v2beta/audio/results/{id}                 → 音频字节（仍是 Accept: audio/*）

# ③ 对齐：先量时长差，再微调 tempo；必要时用互相关找 offset（numpy 20 行）
ffprobe -v error -show_entries format=duration -of csv=p=0 seg_new.wav
ffmpeg -y -i seg_new.wav -af "rubberband=tempo=1.0" aligned.wav   # tempo 由实测比值填入

# ④ 与原轨混合（原鼓+原人声撑结构，新弦乐提供"换编制"的听感）
ffmpeg -y -i stems/drums.wav -i stems/vocal.wav -i aligned.wav \
  -filter_complex "[2]volume=0.9[s];[0][1][s]amix=inputs=3:normalize=0,loudnorm=I=-14" \
  -ar 48000 -ac 2 out/mix_r3.wav
```

| 项 | 值 |
|---|---|
| **成本** | **\$0.08/次**（8 credits，SA3 flat rate）；一次段落一次调用；重试 3 次 = \$0.24 |
| **质量风险** | ① **时长会漂**（即使 duration 指定，也可能不是逐样本等长）② 和声被悄悄改写（strength 高了就换调）③ 上传版权内容违约 ④ 段落接缝处会"跳" |
| **验收** | 对齐后与原轨的互相关峰值 > 0.8；`ffprobe` 时长差 < 50 ms；接缝处用 `sox ... fade` 交叉淡化 |
| **什么时候用** | 弦乐/pad/合成器轨；要"风格迁移"而不是"音符级正确"；**必须与原人声/鼓混用**（否则结构会散） |

---

### 配方 R4：「局部重画」——最稳的"换编制"，因为它等长

**适用**：只换副歌的弦乐、只改 bridge 的编制、把某 8 小节从"钢琴"改成"弦乐+圆号"。**结构风险最低**。

```
段落（已知精确起止秒）
  → Stable Audio inpaint(mask_start/mask_end)  或  ACE-Step Repainting(start/end)
  → 等长替换 → 直接拼接（不需对齐）
  → 交叉淡化 10–30 ms → 混音
```

```bash
# Stable Audio inpaint：mask 是"绝对秒"，不是相对长度；该端点同样是异步（202 + 轮询）
curl -sS https://api.stability.ai/v2beta/audio/stable-audio/inpaint \
  -H "Authorization: Bearer $STABILITY_API_KEY" -H "Accept: audio/*" \
  -F audio=@full_song.wav \
  -F prompt="string section with french horn, sustained, no drums" \
  -F mask_start=64 -F mask_end=96 \
  -F model=stable-audio-3 -F output_format=wav \
  -o full_repaired.wav
# 注：duration 与 mask 的交互（是否必须等于输入长度）文档未明说〔需实测〕
```

| 项 | 值 |
|---|---|
| **成本** | \$0.08/次（SA3 inpaint 同价）；ACE-Step 本地 \$0（但要 ≥8 GB 显存） |
| **质量风险** | ① mask 边界会有"接缝"（必须交叉淡化）② prompt 描述不到位的区域会变得莫名其妙 ③ 音色与周围不一致（inpaint 只保证"这段像 prompt"，不保证"和旁边像"） |
| **验收** | 拼接点做 20 ms 交叉淡化；`astats` 看接缝处 RMS 无跳变；整段 `loudnorm` 后听感一致 |
| **什么时候用** | **只要你能精确定位段落边界（上一段已经给了）就用这条**，而不是 R3 的整段重画 |

---

### 配方 R5（变体）：「纯符号重配器」——和弦骨架 + 规则配器

**适用**：不想碰转谱精度，只要"和声对、编制换"。适合"给已经有和弦标注的段落重新配器"。

```
段落 → 和弦序列（music21 chordify 或 Klangio chord / 手写）
  → music21：按音区规则把和弦拆给 4–8 个声部（自己写规则表）
  → 写 .mid（每声部一个 program）
  → fluidsynth / sfizz 渲染 → 混音
```

```python
# 骨架（music21 10.x；API 名均为官方文档级）
from music21 import converter, chord, instrument, stream, note, midi
s = converter.parse('seg.mid', quantizePost=True)
ch = s.chordify()                                  # 复音 → 和弦序列
parts = {'低': instrument.Cello(), '中': instrument.Viola(),
         '高': instrument.Violin(), '低音': instrument.Contrabass()}
out = stream.Score()
for name, ins in parts.items():
    p = stream.Part(); p.insert(0, ins)
    for c in ch.recurse().getElementsByClass(chord.Chord):
        p.insert(c.offset, note.Note(pick_pitch_for(name, c)))  # ← 音区规则在这里
    out.insert(0, p)
out.write('midi', fp='reorch.mid')
```

| 项 | 值 |
|---|---|
| **成本** | \$0（music21 + fluidsynth） |
| **质量风险** | **完全取决于你写的音区/密度规则**；`chordify()` 会把经过音也算进和弦，产生脏和声 |
| **验收** | 渲染后与原始和声做 chroma 相关性（>0.85 认为和声保住了） |
| **什么时候用** | 有可靠和弦标注；或想要"规则化、可复现、可 A/B 参数"的配器实验 |

---

### 5.5 四条配方的选择树

```
要"音符级正确 + 与原唱对齐" ？
├─ 是 → 要总谱/PDF ？ ── 是 → R2（MuseScore 批量）
│                    └─ 否 → R1（basic-pitch + program change + fluidsynth）★默认
└─ 否 → 素材是弦乐/pad/合成器 ？
         ├─ 是 → 能精确定位段落边界 ？
         │        ├─ 是 → R4（inpaint，等长，最稳）
         │        └─ 否 → R3（整段 a2a strength 0.35，必须叠原轨）
         └─ 否 → 已经有和弦标注 ？ → R5（music21 规则配器）
```

**成本对照（3 分钟成品，单次）**：

| 配方 | 现金成本 | 本机耗时（实测/估算） | 需要 GPU | 可复现性 |
|---|---|---|---|---|
| R1 | **\$0** | 转谱〔需实测〕+ 渲染 1.2 s | ❌ | **高**（文本 MIDI 可 diff） |
| R2 | **\$0** | MuseScore 渲染〔需实测〕 | ❌ | 高（`.mscz` 是 zip+XML） |
| R3 | **\$0.08/段** | 网络 10–40 s + 对齐 | ❌ | 低（模型非确定，seed 可固定但不保证） |
| R4 | **\$0.08/段** | 同上 | ❌ | 低 |
| R5 | **\$0** | 渲染 1.2 s | ❌ | 高 |

---

## 6. E 部分：关键判断

### 6.1 汇总表（工具 | 用途 | 许可 | 输入 | 输出 | CPU/GPU | agent 评分 1–5）

| 工具 | 用途 | 许可 | 输入 | 输出 | CPU/GPU | 分 |
|---|---|---|---|---|---|---|
| **basic-pitch 0.4.0** | 单乐器 audio→MIDI（含 pitch bend） | **Apache-2.0** | wav/mp3/flac/m4a/ogg | `.mid` + CSV + npz | **CPU**（Linux 默认 tflite；py3.12 装不上的风险） | **4** |
| **piano_transcription_inference** | 钢琴 audio→MIDI（带踏板） | 代码 MIT / 权重 **CC-BY-4.0** | 音频 | `.mid`（172 MB 模型） | CPU/GPU（`device`） | 4 |
| **MT3** | 多乐器/钢琴转谱（研究基线） | 代码 Apache-2.0 / 权重 ❓ | 音频 | MIDI-ish（T5X 词表） | TPU/GPU 友好，CPU 慢 | 2 |
| **YourMT3** | 多乐器 + 鼓 | 代码 **GPL-3.0** / 权重 Apache-2.0 | 音频 | MIDI | GPU 推荐 | 3 |
| **Omnizart 0.6.3** | music/drum/vocal/chord/beat | **MIT** | 音频 | `.mid`/CSV | CPU 可 | 3（madmom 依赖坑） |
| **aria-amt** | 钢琴 SOTA | **Apache-2.0** | 音频 | MIDI | **GPU**（`-compile` 为常态） | 3 |
| **drum2midi** | 鼓 audio→MIDI（含分离/力度/踏板） | **MIT** | 鼓 stem 或整首 | MIDI | CPU/GPU | **5** |
| **ADTOF（原版）** | 鼓转谱（论文材料） | **CC BY-NC-SA 4.0** | 音频 | MIDI | CPU（Keras） | 2（禁商用） |
| **ADTOF-pytorch** | 鼓转谱（PyTorch 移植） | **无 LICENSE**（默认保留） | 音频 | MIDI | CPU/GPU | 2 |
| **Klangio API** | 商业转谱（11 个模型，出 midi/midi_quant/mxml/gp5/pdf） | 商业 SaaS | 音频 + key | 上述格式 | 云端 | **4** |
| **Music.ai API** | 转谱/分轨/和弦/拍点 | 商业 SaaS | 音频 + key | 模块化结果（**MIDI 未证实**） | 云端 | 3 |
| **MuseScore 4（mscore）** | 谱面批转/渲染/结构化输出 | **GPLv3** | `.mscz/.mid/.musicxml` | pdf/png/svg/mp3/wav/flac/midi/musicxml + JSON | CPU | **4.5** |
| **LilyPond 2.26** | 文本→谱 | GPL | `.ly` | PDF/PNG/SVG(+MIDI) | CPU | **5** |
| **music21 10.5.2** | 符号运算（移调/chordify/和声/写 MIDI） | **BSD-3** | MIDI/MusicXML/ABC | 同上 | CPU | **5** |
| **partitura 1.9** | 符号数据 + 演奏对齐 | **Apache-2.0** | MusicXML/MIDI/kern/MEI | MusicXML/MIDI | CPU | 4.5 |
| **ms3 2.7.1** | 解析 MuseScore 3/4 工程 | **GPL-3.0-only** | `.mscx/.mscz` | TSV/DataFrame | CPU | 4 |
| **Orchidea** | 目标驱动的自动配器 | 免费闭源 | 目标音频 + 乐器库 | 配器方案 | GUI | 1.5 |
| **Synfire** | 自动配器/声部进行 | 商业 + iLok | — | — | macOS/Win | 1 |
| **NotePerformer 5** | 演奏表现力（宿主） | 商业 \$129 | 宿主工程 | 音频 | macOS/Win | 1 |
| **Stable Audio 2/2.5/3（a2a/inpaint）** | 换风格/换编制/局部重画 | 商业 API | 音频 + prompt + strength | wav/mp3 | 云端 | **4** |
| **RAVE 2.4** | 音色迁移（实时/离线） | 仓库 ❓ / 模型各自 | 音频 + `.ts` 模型 | wav | **CPU 可**（`--device cpu`） | 3.5 |
| **DDSP** | timbre transfer / 加性合成 | Apache-2.0 | 音频 | wav | TF2 时代 | 2.5 |
| **MusicGen-melody** | melody-conditioned 生成 | 权重 **CC-BY-NC-4.0** | 音频 + prompt | wav | **GPU** | 2 |
| **ACE-Step v1-3.5B** | 生成 + repaint/edit/extend | **Apache-2.0**（代码+权重） | 音频/文本 | wav | **GPU ≥8 GB** | 2.5（Gradio 驱动） |
| **FluidSynth 2.3.4** | SF2 离线渲染 | **LGPL** | `.mid` + `.sf2` | wav/flac/… | CPU（✅ 1.2 s/3min） | **5** |
| **sfizz** | SFZ 采样器 | BSD-2 | `.mid` + `.sfz` | wav | CPU | 4（**⚠️ 2025-03 已 archived**） |

### 6.2 今天无法自动化 / 只能半自动的步骤（明确清单）

| 步骤 | 状态 | 为什么 | 人需要做什么 |
|---|---|---|---|
| **复杂混音的自动转谱（不分轨）** | ❌ **做不到** | 见 §2.1：音区重叠 + 无乐器标签 + 默认单轨 | 必须先分轨；分轨不够细就得接受错误 |
| **弦乐群 / pad / 合成器复音转谱** | ❌ **做不到** | 无工具（开源无解，Klangio `string` 是黑盒付费） | 用音频路线（R3/R4）绕开 |
| **自动配器的审美判断**（该给谁、给多高、doubling 对不对） | ❌ **做不到** | 没有可用的开源实现；Orchidea/Synfire/NotePerformer 都不在 Linux 且无 CLI | 人写规则（R5）+ 试听 |
| **"这个音色配这段好不好听"** | ❌ **做不到** | 主观；没有可优化的代理指标 | 人 A/B；agent 只能报客观指标（RMS/相关性/时长） |
| **可靠地把演奏 MIDI 变成可读谱** | ⚠️ 半自动 | `music21.makeNotation()` / MuseScore `-M` 都是启发式 | 人修切分/连音/跨小节 |
| **音乐上的"律动保留"** | ⚠️ 半自动 | 量化参数（`QuantValue`/`HumanPerformance`）是单点取舍 | 人先定"要多直" |
| **BPM/拍号自动检测** | ⚠️ 半自动 | 本报告未涉及（上一段报告有 librosa/madmom 方案） | 交叉验证：用鼓轨的 onset 反算 BPM 比用整曲更准 |
| **Muse Sounds 批量渲染** | ⚠️ 半自动 | 需要 Muse Hub 账号 + 登录下载（GUI） | 一次性人工装好，之后 `--sound-profile` 可脚本化 |
| **AI 生成结果的"结构正确性"判断** | ❌ 做不到 | 没有 oracle；a2a 会悄悄改和声 | 人试听 / 做 chroma 对比 |

### 6.3 三条容易被忽略但会致命的工程细节

1. **`basic-pitch` 的 MIDI tempo 是 120**（默认值），而 `--midi-tempo` 可以改——但**改它也不会让音符变准**，因为音符时间来自音频秒数。**正确做法：用 `--save-note-events` 的 CSV，按你自己的 BPM 重算 tick。**
2. **`omnizart` 装不上不是你的错**：`madmom` 依赖在现代 Python 上是硬伤。要试它，做一个 **Python 3.9 的独立 conda env**，不要污染主 venv。
3. **`sfizz` 已 archived（2025-03）**：SFZ 路线今天更稳的是 **fluidsynth（SF2）+ 自带采样器**或 `sfizz` 的最后一版二进制；不要在新流水线里把它当"会持续维护"的依赖。

---

## 7. 未查证清单（不要当事实用）

| # | 事项 | 状态 | 说明 |
|---|---|---|---|
| 1 | `pip install basic-pitch` 在 **Python 3.12** 上的失败方式 | ❓ | 由 `tensorflow<2.15.1` + py≥3.11 的依赖声明推断；本轮未安装验证 |
| 2 | basic-pitch 的 **CPU RTF / 单曲耗时** | ❓ | README 不给；未做本机基准 |
| 3 | basic-pitch 的**量化准确率数字** | ❓ | 官方只有 ICASSP 2022 论文，不给表 |
| 4 | **MT3 权重许可** | ❓ | 仓库 Apache-2.0，GCS 上的 checkpoint 未单独声明 |
| 5 | **YourMT3 的 CLI 入口**与 checkpoint 选型 | ❓ | 官方以 Colab/HF Space 为主；未装 |
| 6 | **Omnizart 在 py3.11/3.12 能否装上**（madmom） | ❓ | 未尝试安装 |
| 7 | **Music.ai「General Purpose Transcription」是否输出 MIDI** | ❓ | 文档域名本机 DNS 不通；上一段报告已标 ⚠️，本轮无新证据 |
| 8 | **Klangio 单价** | ❓ | dashboard 需登录；本轮未读到 pricing 表 |
| 9 | **Muse Sounds EULA 原文** | ⚠️ | `musehub.com/eula` 被 Cloudflare 拦；只能引官方论坛答复（可商用、样本归 Muse） |
| 10 | **MuseScore `-j` 里 `plugin`(.qml) 能否批量改乐器** | ❓ | 手册只说"导出前执行插件"；插件 API 未查 |
| 11 | **MuseScore `--score-transpose` / `--transpose` 的 options schema** | ❓ | 手册未展开 |
| 12 | **MuseScore 4 无头渲染 mp3 的耗时与是否需要音源** | ❓ | 本机未装 4.x |
| 13 | **mscz 内部 `<Instrument>` 节点的改法** | ❓ | 未解析 schema |
| 14 | **Sonatina SSO 许可** | ❓ | 官网已变停放页，找不到权威许可声明 |
| 15 | **FreePats 各包许可** | ❓ | 逐包不同，需逐个确认 |
| 16 | **RAVE 仓库与预训练模型的许可** | ❓ | 文档未给 SPDX；IRCAM Forum 模型多为 CC-BY-NC |
| 17 | **DDSP 当前安装可行性（TF2 版本）** | ❓ | 未装；仓库 Apache-2.0 本轮因 API 限流未复核 |
| 18 | **ACE-Step 的 Python/HTTP 入口**（绕过 Gradio） | ❓ | README 只给 Gradio；未验证 `gradio_client` 或管线类 |
| 19 | **Orchidea 的平台与许可细节** | ❓ | 官网 404/DNS 不通；只有论文与二手描述 |
| 20 | **Stable Audio a2a 的时长/相位保真度** | ❓ | 文档说 `duration` 可控，但"是否逐样本等长"未验证（影响 R3 的对齐工作量） |
| 21 | ~~`--multiple-pitch-bends` 的实际输出轨数~~ | ✅ **本轮已核实** | 源码 `note_creation.py`：默认全部音进 GM 4（Electric Piano 1）一个 program；开该开关后按 pitch 分乐器，仅为承载 per-note pitch bend |
| 22 | **basic-pitch 在多轨 stem 上的最佳阈值组合** | ❓ | 本报告给的是"起点值"（onset 0.45/frame 0.35），必须按素材实测 |

---

## 8. 与既有报告的衔接与勘误

| 既有文档 | 本报告的补充/修正 |
|---|---|
| `research/ai-bridge.md` §3.2（转 MIDI） | 本报告**补全了 basic-pitch 的全部 CLI 参数与默认值**（源自源码）；**修正**：不只是"没有可靠 tempo"，而是 **tempo 硬编码 120**；并指出**默认单轨输出**这一更致命的问题 |
| `research/ai-bridge.md`（Music.ai） | 保持 ⚠️：转谱是否出 MIDI 仍未证实。**不要下单前假设** |
| `research/ai-bridge.md` §5 链路 C | 本报告把"Stable Audio → basic-pitch → 合成器"升级为 **R1/R3 两条**，并引入 `strength` 的正确语义（0.3–0.45，而非"越大越像"） |
| `research/synth-offline.md`（FluidSynth / sfizz） | 本报告**实测**了 3 分钟 4 轨 1.20 s 的渲染速度，并给出 SF2→flac 的 `-T` 用法；**新增警告：sfizz 仓库已 archived** |
| `research/linux-daw.md` §8（MuseScore） | 本报告**补全** `-j` 的 JSON 规范、`-M` 的 XML 元素表、`--sound-profile` 的合法值、`SKIP_LIBJACK`；并**指出"没有改乐器参数"这一关键缺口** |
| `research/separate-structure.md`（上一段） | 本报告 §2.11 把它的 JSON 契约（`downbeats`/`beats`/`beat_positions`/`segments[].label`）定为本段的**唯一时间轴真源**；**接口契约**：本段的输入必须是单乐器 stem，分轨越细成品率越高。**尤其建议：鼓单独一轨（交给 `drum2midi`）、贝斯单独一轨（交给 basic-pitch）** |
| `research/web-saas.md`（SaaS） | 本报告补 Klangio 的完整 REST 契约（**唯一文档级可用的转谱 API**）与 5 种输出格式 |
| 上一段（分轨） | **接口契约**：本段的输入必须是单乐器 stem；分轨越细，本段成品率越高。**尤其建议：鼓单独一轨（交给 `drum2midi`）、贝斯单独一轨（交给 basic-pitch）** |

---

## 9. 一句话给写代码的 agent

> **默认走 R1**：`basic-pitch`（逐 stem、单乐器、带频率窗）→ **别信 MIDI 的 tempo，用 `--save-note-events` 的 CSV 自己栅格化** → 只改 `program_change` 和音域 → `fluidsynth`（1.2 s/3 min）。**弦乐/pad 不要试图转谱**，直接走 R4 的 inpaint（等长、\$0.08、最稳）；如果非要整段重画（R3），**必须把原鼓和原人声叠回去**，否则结构一定散。**"自动配器"这件事今天没有现成工具**——`music21` 给你和弦与声部，配器法得你自己写成规则表，审美得人听。
