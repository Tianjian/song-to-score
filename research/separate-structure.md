# 人声/伴奏分离 + 结构识别 + 按小节切割：Linux 工具链对 AI coding agent 的友好度

> 调研目标：这是「音频二创流水线」的二、三段。上游刚拿到一个 mp3，下游要把段落切出来重新编配。
> 只问三件事：**① 能不能无人值守跑完；② 输出是不是机器可读；③ CPU-only / 6 GB 显存能不能扛住。**
> 环境基准（本机实测，2026-12-03）：Ubuntu 24.04.5 LTS，**Python 3.12.3**，**ffmpeg 6.1.1-3ubuntu5**，
> **RTX 2060 / 6144 MiB / 驱动 575.57.08**，`.venv` 里只有 numpy 2.5.5 + pedalboard 0.9.26 + mido 1.3.3。
> 证据分级：**✅ 本机实测**（只在本轮真跑过）｜**📄 官方文档/源码/README 直读** ｜**⚠️ 第三方可交叉验证** ｜**❓ 未查证（本报告不猜）**
> 约束：本轮**未 apt/pip install、未下载任何模型权重、未跑任何分离**（会和主进程抢资源）。
> **唯一真跑过的实验是 ffmpeg 切割**（在 `/tmp/cuttest` 用 3 秒合成正弦波做，50 KB 级别，不占资源）——§4 的每个数字都是实测。

---

## 0. 先看结论（TL;DR）

十条，值得先记住：

1. **分离这层的 2026 年答案已经不是 demucs，而是 BS-RoFormer。** 官方口径：demucs v4（`htdemucs_ft`）在 MUSDB-HQ 上 **9.0–9.2 dB** 平均 SDR〔📄 demucs README〕；BS-RoFormer 在 MUSDB18HQ **无额外数据**下 **9.80 dB**〔📄 arXiv 2309.02612 摘要〕；MVSEP 用 BS-RoFormer + Mel-RoFormer + SCNet 做集成，**2 轨人声 SDR 12.48 dB、4 轨平均 13.92 dB**〔📄 MVSEP API 文档内的模型表〕。**但 SDR 差 0.8 dB 换来的东西是「代码 MIT + 一条 pip + 全离线」**，这是个真实的权衡，不是纯粹的谁更好。
2. **`facebookresearch/demucs` 已归档（archived=true，最后 push 2024-04-24）。** 作者离职后开了个人 fork `adefossez/demucs`，PyPI 上的 `demucs` 仍更新到 **4.1.0（2026-07-11）**，`home_page` 已指向那个 fork〔📄 PyPI JSON + GitHub API〕。**结论：能装、能用，但必须钉版本**，别指望 issue 有人回。
3. **`--two-stems=vocals` 不省时间也不省显存。** README 原话：*"This will mix the files after separating the mix fully, so this won't be faster or use less memory."*〔📄〕这是被传错最多的一条：它只是把 4 轨相加后输出 2 个文件，模型照样跑满 4 源。
4. **结构分析这层，`allin1` 是唯一「一条命令 → 一个 JSON，里面 bpm + beats + downbeats + beat_positions + segments[].label 全有」的工具**，输出契约最接近 agent 想要的样子。代价：**发版停在 1.1.0（2023-10-10）**，Linux 上 **NATTEN 要手工装 wheel**（不在 pip 依赖里），依赖里 `demucs` / `numpy` 都没钉版本〔📄 PyPI requires_dist〕。它仍是本段**首选候选**，但要当成「需要固定镜像的老项目」来用。
5. **2025 年的 SOTA 是 `SongFormer`**：HarmonixSet 上 **ACC 0.807 / HR3F 0.780**，allin1 是 **0.740 / 0.730**（同表对比）〔⚠️ 数字取自 SongFormer 论文仓库的 benchmark 表〕。**但它没有 pip 包**：conda + 两个 git submodule（MuQ、MusicFM）+ 手工取 checkpoint，单人 3 分钟歌在 L40 上 2–4 s。
6. **`beat_this`（ISMIR 2024）是这一段工程上最干净的一块**：`pip install beat-this` 一行、**代码与权重都是 MIT**、CLI 就是 `beat_this in.mp3 -o out.beats`、`--gpu=-1` 强制 CPU、**downbeat 直出**。它只做「拍 + 小节第一拍」，不做段落，但正好是「小节网格」缺的那块拼图。
7. **小节网格绝不要从 `bpm` 反推。** `bpm` 是全局标量，`downbeats` 是绝对时间数组。用 bpm 乘小节数去切，第 30 秒就开始累积漂移（3 分钟歌 0.1 BPM 误差 ≈ 150 ms 偏差，足够让切点落进下一拍）。allin1 额外给 `beat_positions`（每拍是第几拍），可以直接切小节。
8. **切割：想样本精确就必须重编码。** 本机实测：mp3 上 `-c copy` 切 1.0 s 实际得到 **0.9807 s（短 19 ms）**；重编码 `-ss 1 -t 1 -i` 得到 **精确 44100 帧 = 1.0000 s**〔✅ 实测，见 §4.2〕。`-ss` 放在 `-i` 前，在 **wav** 上无损、在 **mp3 + copy** 上会落在帧边界。
9. **allin1 自己会先跑一遍 demucs 分轨**（`demix_dir`），所以「分离 + 结构」不要各跑一套：用 allin1 的 `-k` 留下 byproduct，或反过来先把分轨做好再喂。否则 3 分钟歌在 CPU 上要把 demucs 跑两遍。
10. **三个最容易崩的点**（§5 展开）：**① 段落边界 ≠ 小节线**（snap 会改段长）；**② 人声残留/串音**（SIR 不是无穷，且 `--clip-mode=rescale` 会悄悄改相对音量）；**③ 速度漂移**（bpm 是全局量，必须用 downbeats 数组）。bonus：**mp3 解码偏移 20–40 ms**，allin1 README 自己就写了。

---

## 1. 本机环境快照与评分口径

### 1.1 实测到的（本轮 `command -v` / `--version` 真实结果）

| 项 | 值 | 备注 |
|---|---|---|
| OS / Python | Ubuntu 24.04.5 LTS / **3.12.3** | Python 3.12 是很多老模型的分水岭（见下） |
| ffmpeg | **6.1.1-3ubuntu5** | 已装；含 `atrim`/`afade`/`acrossfade`/`concat`/`aloop` |
| GPU | RTX 2060，**6144 MiB**，驱动 575.57.08 | 本报告所有「显存够不够」都按 6 GB 判 |
| demucs | **未装** | `command -v demucs` → absent |
| audio-separator / spleeter | **未装** | 同上 |
| sox | **未装** | 所以 §4.9 的 sox 命令全部标〔需实测〕 |
| `.venv` 内容 | numpy 2.5.5、pedalboard 0.9.26、mido 1.3.3 | **没有** librosa / soundfile / torch |

**本机三个现实约束（会直接决定命令怎么写）**：

1. **Python 3.12 + numpy 2.x**。`spleeter` 要求 `python<3.12`（硬门），`allin1` 是 2023 年的代码且 `numpy` 未钉版本。这两个都建议**单独建 3.10/3.11 venv**，不要往主环境混装。
2. **`.venv` 里没有 torch**。装 demucs / beat_this / allin1 任何一个都会拉进 CUDA 版 torch（约 2.5 GB 下载 + 5 GB 磁盘），这在「不许装」的本轮只能写成命令。
3. **6 GB 显存**是 demucs 的模糊地带：官方说**最少 3 GB、默认参数约 7 GB**〔📄 README〕——也就是说**默认参数在 2060 上就是不够的**。

### 1.2 评分口径（沿用本系列）

五维各 0–1，合成 1–5：

| 维度 | 问的问题 | 5 分的模样 |
|---|---|---|
| **H 无头** | 没 GUI / 没 X / 没声卡能跑完吗 | 进程跑完退出，不碰窗口 |
| **I 接口** | 有参数化 CLI 吗 | 一条命令覆盖所有关键参数 |
| **M 机器可读** | 输出能被 `jq`/`json.load` 直接吃吗 | 结构化 JSON/TSV，不是日志里抠数字 |
| **R 可复现** | 同输入同输出、版本可钉吗 | 权重有校验、版本能钉、无随机 |
| **C 维护** | 2026 年还活着吗 | 一年内有 commit + 有 release |

---

## 2. A 段：源分离

### 2.1 `demucs` v4 —— 老牌、MIT、能全离线，但上游已归档

#### 三个模型到底差在哪（📄 README + PyPI）

| 模型 | 是什么 | 训练数据 | 官方 SDR | 速度 | 备注 |
|---|---|---|---|---|---|
| **`htdemucs`**（默认） | v4 Hybrid Transformer，4 源 | MusDB + **额外 800 首** | **9.00 dB**（MUSDB-HQ 测试集） | 1× | 默认就是它 |
| **`htdemucs_ft`** | 同一网络**按源微调**（4 个模型 bag） | 同上 | **9.0–9.2 dB** | **≈4×**（README 原话 "4 times more time"） | 想再榨 0.1–0.2 dB 用它 |
| **`mdx_extra`** | MDX 2021 挑战赛 Track B 第 2 名 | MusDB HQ **+ 额外数据（含 MusDB 测试集）** | ⚠️ 榜单分数**被数据泄漏抬高** | 1× | **别拿它的分数跟 htdemucs 比** |
| **`htdemucs_6s`** | 6 源（+ guitar / piano） | 同上 | — | 1× | README 明说 **piano 效果不好**（"a lot of bleeding and artifacts"） |
| **`hdemucs_mmi`** | v3 重训 | MusDB + 800 | — | 1× | 兜底/对齐旧结果 |
| `mdx_q` / `mdx_extra_q` | 上面两个的量化版 | — | 略差 | 更小 | 省磁盘 |

**这里有个必须记住的坑**：`mdx_extra` 的训练集包含 MUSDB 测试集〔📄 README 原文 "including MusDB test set"〕，所以它在 MUSDB 上的任何分数都**不可用于横向比较**——它是「刷榜用」的模型，不是「诚实基准」。同理 `htdemucs` 的 9.00 dB 是在 MUSDB-HQ test 上，而它又用了 800 首额外训练曲（非 MUSDB），这两件事让「demucs vs BS-RoFormer」的对比天然不公平——**BS-RoFormer 的 9.80 dB 是「无额外数据」的**，所以真实差距比数字看起来更大。

**文档已经跟不上包了**（这也是「仓库归档」的直接后果）：README 写「至少 Python 3.8」，而 PyPI 4.1.0 的 `requires_python` 是 **`>=3.10`**；README 的依赖清单也不含 4.1.0 实际带的 `sphn`、`safetensors`、`huggingface-hub`〔📄 PyPI JSON〕。**以 PyPI 元数据为准，别以 README 为准。**

#### 参数（逐个核对过 `separate.py` 与 `pretrained.py` 的 argparse，不是凭记忆）

```bash
demucs [-n NAME] [-o OUT] [--filename FMT] [-d DEVICE] [--shifts N] [--overlap F]
       [--segment N | --no-split] [--two-stems STEM] [--other-method {none,add,minus}]
       [--int24 | --float32] [--clip-mode {rescale,clamp,none}] [--flac | --mp3]
       [--mp3-bitrate KBPS] [--mp3-preset {2..7}] [-j JOBS] tracks...
```

| 参数 | 默认值（📄 源码） | agent 该关心什么 |
|---|---|---|
| `-n/--name` | `htdemucs` | 见上表 |
| `-o/--out` | `separated` | 会再套一层 `<model>/` |
| `--filename` | `"{track}/{stem}.{ext}"` | **这是唯一的输出路径模板**，可用 `{track}`/`{trackext}`/`{stem}`/`{ext}` |
| `-d/--device` | `cuda` if available else `cpu` | **自动**，不需要手写；要强制 CPU 就 `-d cpu` |
| `--shifts` | **1** | >1 是 shift trick，线性变慢；README 说「没 GPU 别用」 |
| `--overlap` | 0.25 | 可降到 0.1 提速（README 建议） |
| `--segment` | 模型自带（HT 系列 **7.8 s**） | **整数秒**；6 GB 卡上这是唯一的省显存旋钮。⚠️ README 自身有矛盾：正文说 HT「最大只支持 7.8 s」，又说「只有 3 GB 就设 `SEGMENT=8`」——8 > 7.8，**实际取 7 更安全** |
| `--no-split` | 关 | 开=整首一次进网络，显存暴涨 |
| `--two-stems` | 关 | 只输出 `{STEM}.wav` + `no_{STEM}.wav` |
| `--other-method` | **`add`** | `add`=其余轨相加；`minus`=原混音减目标轨；`none`=不存伴奏 |
| `--clip-mode` | **`rescale`** | **会按需缩放整条 stem 以避免削波 → 相对音量会变**；要严格保音量用 `clamp` 或 `none` |
| `--int24` / `--float32` | int16 | 二创建议 `--float32`（后面要多次处理） |
| `--mp3` / `--mp3-bitrate` | 关 / 320 | `--mp3-preset` 2=最好，7=最快 |
| `-j/--jobs` | **0**（=不并行） | ⚠️ **默认 0 是「单进程逐个加载分块」，不是「用满核」**（源码里它直接传给 `num_workers`）。`-j N` 开 N 个 worker，**RAM 成倍**（README 明说） |

#### 输出目录结构（📄 README 原文）

```
separated/
└── htdemucs/                 # = <模型名>
    └── <TRACK_NAME>/         # = 输入文件名去扩展名
        ├── drums.wav
        ├── bass.wav
        ├── other.wav
        └── vocals.wav        # 44.1 kHz / stereo / int16（除非 --float32/--int24）
```

`--two-stems=vocals` 时是 `vocals.wav` + `no_vocals.wav`。`--mp3` 时后缀变 `.mp3`。

**agent 侧提醒**：`<TRACK_NAME>` 直接来自输入文件名，**含中文/空格/斜杠都原样落盘**（README 特意提醒文件名带空格要引号）。批处理时建议先 `--filename "{track}/{stem}.{ext}"` 之外自己改名，或先规范化输入文件名。

#### 速度与显存（这是被问最多的部分，我只能给「有出处的」）

| 场景 | 数字 | 出处 |
|---|---|---|
| **CPU**，官方口径 | **≈ 1.5 × 音频时长** → 3 分钟歌 ≈ **4.5 分钟** | 📄 README: *"processing time should be roughly equal to 1.5 times the duration of the track"* |
| **CPU**，第三方可复现基准 | Ryzen 5950X（16c/32t）**4 分钟歌 → 10 分 23 秒（RTF ≈ 2.6）** | 📄 `demucs.cpp/.github/PERFORMANCE.md`（同算法，C++ 实现） |
| **CPU**，同上多线程 4 线程 | 4 分钟 → **4 分 09 秒（RTF ≈ 1.04）** | 同上 |
| **CPU**，本机 i7-1165G7（8 线程） | **❓ 无数据** | 官方只给 1.5×，与 5950X 实测 2.6× 已有矛盾；本机更弱的 U 我**不猜**，按 3–5× 规划预算即可 |
| **GPU**，默认参数 | 需 **约 7 GB** 显存 | 📄 README |
| **GPU**，最小 | **3 GB**（`--segment 8` 左右） | 📄 README |
| **GPU**，RTX 2060 6 GB | **❓ 无公开基准**（README 只说 6 类卡的通用门槛） | 本机未装，遵守约束未实测 |

**3 分钟歌在 2060 上的可执行方案（需实测显存峰值）**：

```bash
PYTORCH_NO_CUDA_MEMORY_CACHING=1 demucs -n htdemucs --float32 --segment 6 \
  --filename "{track}/{stem}.{ext}" -o separated song.wav
```

> `--segment 6` 是把 7.8 s 的默认窗口压到 6 s（`--segment` 是整数秒）。**这是唯一不需要改环境变量就能省显存的旋钮**；再不够就 `-d cpu` + `-j 2`。

#### 许可证

| 对象 | 许可 | 依据 |
|---|---|---|
| 代码 | **MIT** | 📄 `LICENSE` 首行 + GitHub API `license.spdx_id = MIT` |
| 预训练权重 | **README 与 LICENSE 均未单列权重条款**；官方表述是「Demucs is released under the MIT license」 | 📄 → **建议按 MIT 处理，但商用前自查** ⚠️ |

---

### 2.2 `audio-separator`（PyPI，UVR 模型的 CLI 封装）—— 想要 BS-RoFormer 就走这里

这是**当前唯一一条「pip 装得上、CLI 调得动、能拿到 BS-RoFormer / Mel-Band RoFormer」的路**。

#### 事实卡（📄 README + PyPI）

| 项 | 值 |
|---|---|
| PyPI 包名 | `audio-separator` |
| 版本 / 发布时间 | **0.49.1 / 2026-12-01**（很活跃） |
| 许可 | **MIT**（README 明确要求：用 UVR 模型要保留对 UVR 的署名） |
| Python | `>=3.10, !=3.14.1` |
| 支持的架构 | **MDX**、**MDXC**、**VR Arch**、**Demucs**（还有 denoise/echo removal 类） |
| 默认模型 | **`model_bs_roformer_ep_317_sdr_12.9755.yaml`**（= BS-RoFormer ViperX 1297） |
| 默认输出格式 | **FLAC**（不是 wav！`--output_format` 可改） |
| 模型缓存目录 | `/tmp/audio-separator-models/`（`--model_file_dir` 或 `AUDIO_SEPARATOR_MODEL_DIR`） |
| 权重来源 | 自家 GitHub release → 回退 UVR / Meta CDN；**每个文件校验 SHA-256**（`model-checksums.json`），不匹配就丢弃换源 |
| GPU | CUDA 11.8 / 12.2；`--use_autocast` / `--use_native_fp16` / `--use_torch_compile` |

#### 关键参数（📄 README 的完整 usage，逐项核过）

```bash
audio-separator song.wav \
  --model_filename model_bs_roformer_ep_317_sdr_12.9755.ckpt \
  --output_format WAV \
  --output_dir out/ \
  --single_stem Vocals \
  --custom_output_names '{"Vocals":"vocals","Instrumental":"inst"}'
```

| 参数 | 作用 | agent 关注点 |
|---|---|---|
| `-m/--model_filename` | 选模型（带扩展名） | 第一次会自动下载 |
| `--output_format` | **默认 FLAC** | 二创要 wav 就写 `WAV`；`--output_bitrate` 配 mp3 |
| `--output_dir` | 输出目录 | 默认当前目录 |
| `--single_stem` | 只留一条（`Vocals`/`Instrumental`/…） | 省磁盘 |
| `--custom_output_names` | **JSON 自定义文件名** | 唯一接受 JSON 的分离参数 |
| `--mdxc_segment_size` / `--mdxc_overlap` / `--mdxc_batch_size` | RoFormer 类的显存旋钮 | 6 GB 卡上优先调这三个 |
| `--demucs_shifts`（默认 **2**）/ `--demucs_segment_size` | 走 demucs 架构时 | 注意默认 shifts=2 比 demucs 原生（1）慢一倍 |
| `--chunk_duration` | 长音频分块（>1 h 用 600） | **分块是简单拼接、不做交叉淡化**（README 自己承认边界偶有 artifact） |
| `--list_models --list_format json` | **模型清单出 JSON** | 这是它唯一的 JSON 输出 |

#### 它到底支持哪些模型（📄 README 里 `-l` 的真实输出）

```
model_bs_roformer_ep_317_sdr_12.9755.ckpt   MDXC   vocals* (12.9), instrumental (17.0)  BS-Roformer-Viperx-1297
model_bs_roformer_ep_368_sdr_12.9628.ckpt   MDXC   vocals* (12.9), instrumental (17.0)  BS-Roformer-Viperx-1296
vocals_mel_band_roformer.ckpt              MDXC   vocals* (12.6), other                   MelBand Roformer | Vocals
melband_roformer_big_beta4.ckpt            MDXC   vocals* (12.5), other                   ...
htdemucs_ft.yaml                           Demucs vocals (10.8), drums (10.1), bass (11.9), other
htdemucs.yaml                              Demucs vocals (10.0), drums (9.4),  bass (11.3), other
```

**两件事必须说清楚**：

1. 这些括号里的 SDR **不是 MUSDB 官方分数**，是 UVR 模型元数据里的自评/异源评测。同一个 `htdemucs` 在这里写 vocals 10.0，而 demucs 官方说整曲平均 9.00——**两套口径，不能混着引用**。
2. 列表里 `vocals*` 带星号，`instrumental 17.0` 这种数字明显是「伴奏轨 vs 人声轨」的内部口径（伴奏 SDR 天然虚高），**看相对排序可以，看绝对值不行**。

#### 它**没有**的东西（这点很关键）

- **没有分离结果的 JSON**。`--list_format json` 只对**模型清单**生效。分离本身只吐音频文件路径（Python API 里是 `separate()` 返回的路径列表）。**要 JSON 自己拼。**
- 没有退出码约定文档，但有明确异常类型：`BatchSeparationError`（带 `successful_files` 和 `failures`）、`InvalidAudioDataError`、`AudioExportError`〔📄 README〕。**agent 侧应捕获 `BatchSeparationError` 并读 `.failures`。**

#### 许可证（这里是最容易踩雷的地方）

| 对象 | 许可 | 依据 |
|---|---|---|
| 包本体 | **MIT** | 📄 README |
| 模型权重 | **不统一**。UVR 生态里部分模型**仅限非商用**，且各作者不同；README 只说「用 UVR 模型请署名前 UVR」 | ⚠️ **每个 `--model_filename` 用之前必须单独查它的 license，不要假设 MIT** |

**这是本报告最想强调的一条许可风险**：`demucs` 的权重至少是「MIT 项目发的」；`audio-separator` 是一堆**第三方人上传的 UVR 模型**的集合，**包是 MIT 不代表权重能商用**。生产环境必须建一张「model_filename → license → 来源」的表。

---

### 2.3 其他本地方案（都不推荐做主线）

| 工具 | 现状 | 对 agent 的判断 |
|---|---|---|
| **`spleeter`** | PyPI **2.4.2 / 2025-04-03**，`python <3.12`，**`tensorflow==2.12.1` 硬钉 + `numpy<2`** | **在有 Python 3.12 的机器上装不上**。质量（5.9 dB 整曲）已被 demucs 全面超过〔📄 demucs README 对比表〕。**只适合考古**。评分 2 |
| **`demucs.cpp`** | C++17 + Eigen + ggml 权重，**CPU-only**，实现了 htdemucs / htdemucs_ft / 6s / hd-mmi | 优点：**无需 Python/torch、内存极小（为 Android/WASM 设计）**；SDR 与 PyTorch 版**几乎一致**（单曲逐源差 <0.1 dB，📄 `SDR_scores.md`）。缺点：要自己 cmake 编译 + 从 HF 下 ggml 权重；6 个 bin，单模型 80 MB。**在「没 GPU 但要批量」的场景值得一看**。评分 3 |
| **`mdx-net` / `kuielab/mdx-net-submission`** | MDX 2021 挑战赛提交（Keras/TF1 时代），仓库 README 已 404〔❓ 仓库状态未查证〕 | **不要用**。算法以 ONNX 形式活在 UVR/audio-separator 生态里，直接用 `audio-separator` 即可。 |
| **`UVR` GUI 本体** | Qt 桌面应用 | 非无头，直接排除。 |

---

### 2.4 云端分离

> 这一节的取舍：云端唯一的价值是「比 2060 快 + 质量更高 + 不占显存」，代价是网络、计费、以及**你的音频要出境**。

#### (1) MVSEP.com —— **有正经 REST API，且文档里自带 SDR 排行**

**端点（📄 mvsep.com/en/full_api 逐字核对）**

| 动作 | 方法/URL | 关键字段 |
|---|---|---|
| 建任务 | `POST https://mvsep.com/api/separation/create` | `api_token`、`audiofile`（二进制）或 `url`、`sep_type`、`add_opt1/2/3`、`output_format`、`is_demo`、**`webhook_url`**（可选，省掉轮询） |
| 取结果 | `GET https://mvsep.com/api/separation/get?hash=...` | 返回 `status`：`waiting` / `processing` / `done` / `failed` / `distributing` / `merging`；`done` 时给 `files` |
| 取消 | `POST https://mvsep.com/api/separation/cancel` | 未开始处理的会退 credits |
| 模型清单 | `GET .../separation/types`（文档节名 get separation types） | — |
| 用户/额度 | 文档节 get user / get separation history | 用来做预算闸门 |

- **区域端点**：`de.` / `de2.` / `sg.` / `hk.`（hk 已 deprecated，由 sg 承接）。**建议直接用 apex `https://mvsep.com/api`**，它按地域 geo-steer。
- **输出格式**：`0`=mp3 320（默认）、`1`=wav 16、`2`=flac 16、`3`=m4a、`4`=wav 32、`5`=flac 24。**要 wav 必须显式传 `1`。**
- **并发**：非 Premium **只能 1 个并发任务**〔📄〕。这条对「批量 50 首」是硬限制。

**计价（📄 mvsep.com/en/plans）**

| 档 | 限制 | 价格 |
|---|---|---|
| 未注册 / 注册免费 | 10 min、100 MB、**50 次/天**、1 并发、API **受限** | $0 |
| Premium Pro（credits 预付） | 100 min、1000 MB、无限次、无限并发 | from **$3** |
| credits | 标准模型 **1 credit = 1 分钟音频** | $3/60 → $1000/110000，折 **$0.05/min → $0.0091/min** |

> 「$0.0091/min」是**买 $1000 那一档**的价格；小额档 $3 那档是 **$0.05/min**。**量小的时候它比 Music.ai 贵**，量大才便宜。

**质量（📄 MVSEP 自己的模型表，所以是「自家评测」⚠️）**

| sep_type | 内容 | 最高档 SDR |
|---|---|---|
| 26 | Ensemble（vocals + instrumental） | **vocals 12.48**（BS Roformer 124 bands + Sub Roformer，默认档） |
| 28 | Ensemble（4 轨） | **平均 13.92**（v.2026.11.20，默认档） |

**agent 判断**：**4.5/5**。JSON 进 JSON 出、状态机清楚、有 webhook、有 credits 查询。扣分在「非 Premium 1 并发」和「SDR 数字是自家口径」。

#### (2) Music.ai（就是 Moises 的 B2B 平台）—— **结构/和弦也能买**

先纠正一个常见误解：**Music.ai 与 Moises 是同一家公司**。官网原话：*"Founded in 2019... Moises is the creative suite for musicians... The Music AI Platform offers AI audio models to power businesses."*〔📄 music.ai 首页〕。所以「Music.ai（Moises）」这个并列是对的，但**Moises 消费端 App 没有公开 API，API 走 Music.ai**。

**计价（📄 music.ai/pricing，逐项核对）**

| 模块 | 单价 |
|---|---|
| Stem separation – Instrumental stem | **$0.07/min**（同表其他 stem 变体 $0.05–0.15） |
| Stem separation – Clean up (Vocals/Bass/Drums/Guitars/Keys) | $0.07/min |
| Stem separation – Vocals（lead/backing） | $0.10/min |
| **Transcription – Sections** | **$0.04/min** |
| Transcription – Beats | $0.03/min |
| Transcription – Chords | $0.04/min |
| Transcription – Lyrics（word alignment） | $0.09/min |

**`Sections` 模块的输入输出契约（📄 music.ai/modules/transcription/sections/）**

| 方向 | 字段 | 类型 | 说明 |
|---|---|---|---|
| in | `inputFileUrl` | string | 音频 |
| in | **`inputBeatsUrl`** | string | **必须同时提供 beat map** |
| out | `sectionsMap` | string | 段落时间轴（JSON 字符串） |

> **这条很关键**：Music.ai 的 Sections **不是端到端**的，它要求你先跑 Beats 模块拿 beat map 再喂进去。也就是**它的段落边界天生对齐拍点**——正好治「段落边界≠小节线」那个坑，但你要多付一次 $0.03/min 且串两步。

**CLI（📄 music.ai/docs/clients/cli/）**：有个 npm 包 `@music.ai/cli`，`export MUSIC_AI_API_KEY=...` 然后

```bash
musicai process file <workflow> <fileLocation> <outputFolder>   # 建任务+等完成+下载+删任务
musicai process folder <workflow> <inDir> <outDir> [--watch]
musicai job add|info|list|delete ...
```

**这是全表里唯一「官方给了 CLI 且会自己下载结果」的云服务**——对 agent 极友好。评分 **4.5/5**，扣分在「Sections 要两步」。

#### (3) LALAL.AI

- **有 API**：官网 *"OpenAPI specification for API v1 is available here"*，另有 SDK〔📄 lalal.ai/api/〕。
- **计价（📄 lalal.ai/pricing 的 Top-Up 说明）**：Master **750 min / $50**、Premium **3000 min / $190**、Enterprise **5000 min / $300** → **$0.067 / $0.063 / $0.060 每分鐘**。与 `research/ai-bridge.md` 里的 $0.060–0.067 一致。
- 特色：**stem 拆得最细**（10 类：vocals/instrumental/drums/bass/guitar/synth/string-wind/piano…，另有 lead/back vocal splitter、echo/reverb remover）。
- **❓ 未查证**：API v1 的具体端点名与返回体（OpenAPI spec 链接本轮没抓下来）。
- 评分 **3.5/5**。

#### (4) AudioShake

- **有 API**：官网开发者区写明 *"REST API + quickstart"*、*"SDK, docs, changelog"*、*"Dev platform"*〔📄 audioshake.ai 首页〕。
- **计价 ❓**：`/pricing`、`/pricing-plans`、`/api` 均 404，官网只有 "CONTACT SALES" / "TRY IT FREE"。**企业报价制，不可预算化**。
- 定位偏「影视/音乐工业」，能力包括 dialogue isolation、music&effects separation、lyric transcription。
- 评分 **2/5**（对 agent 而言：能力好但价格不可预知 = 不能进无人值守流水线）。

#### (5) vocalremover.org

- 官网返回 **403**（Cloudflare 类防护），**无公开 API、无 ToS 允许自动化**〔❓ 仅探测到 403〕。
- **不要用**。评分 **1/5**。

#### (6) Moises

- 消费端 App（iOS/Android/桌面/Web），**没有自助公开 API**。企业能力走 Music.ai（见上）。
- 评分 **1/5**（作为 agent 工具）。

---

### 2.5 质量指标：SDR / SI-SDR 怎么看，以及「人声残留」到底什么样

**先明确 SDR 的含义边界**：SDR 是「整段信号能量比误差能量」，它**奖励「整体像」而惩罚不了局部鬼影**。所以 SDR +3 dB 不等于「人声干净了 3 dB」。真正决定二创体验的是 **SIR（source-to-interference ratio，串音）** 和 **SAR（artifacts）**。demucs.cpp 的 `SDR_scores.md` 正好给了一首曲子的四项分解〔📄〕：

| 源 | SDR | **SIR** | ISR | SAR |
|---|---|---|---|---|
| vocals | 8.34 | **18.27** | 15.84 | 8.35 |
| drums | 10.06 | 18.60 | 17.02 | 10.81 |
| bass | 3.93 | **12.41** | 6.94 | 3.20 |
| other | 7.42 | 11.29 | 14.24 | 8.18 |

**怎么读这张表**：

- **vocals 的 SIR 18 dB** 意味着「人声里混进来的伴奏」比人声低约 18 dB——**听感上已经接近干净，但在安静段/清唱段仍然能听出乐器残影**。
- **bass 的 SDR 只有 3.9 dB**，且 SIR 12.4 dB 是四源里最低——**贝斯是分离质量最差的一轨**。要重新编配贝斯的话，别指望从 demucs 的 `bass.wav` 里拿到干净的低音线，宁可自己重写。
- **SAR 8 dB 级别** = 有可闻的处理痕迹（金属感/水声）。二次压缩/母带会放大它。

**SDR 与 SI-SDR 的区别（引数字前必须先认清口径）**：

| 指标 | 定义 | 谁在用 | 对 agent 的影响 |
|---|---|---|---|
| **SDR**（BSS Eval v4 / museval） | 误差能量比，**对整段做单一比例缩放最优**，会惩罚「音量不对」 | demucs、BS-RoFormer、MVSEP、MDX —**本领域事实标准** | 本报告引的所有数字都是它 |
| **SI-SDR**（scale-invariant） | **先允许任意标量缩放**再算，因此只衡量「波形形状」 | 语音分离（Conv-TasNet 一系）为主 | **不能和上面的 SDR 直接比大小**；因为免掉了尺度惩罚，**同一条结果算 SI-SDR 会偏高**（差值随素材变，无固定换算），所以「SI-SDR 12 dB」不等于「比 SDR 9 dB 强」 |
| **SIR / SAR / ISR** | SDR 的分解：干扰 / 伪影 / 空间 | museval 默认输出 | **这才是判断「人声残留」用的**（见上表） |

> **实操结论**：网上「BS-RoFormer 12.9 dB」和「demucs 9.0 dB」经常被并列，但前者是**UVR 模型元数据的异源口径**、后者是 **MUSDB 官方口径**。**看到没有口径的 SDR 数字，一律当 ⚠️。**

**公开数字总表（务必看「口径」列）**

| 模型 | 平均 SDR | 口径 | 出处 |
|---|---|---|---|
| Spleeter | 5.9 | MUSDB，25k 训练曲 | 📄 demucs README 对比表 |
| Demucs v3 (hybrid) | 7.7 | MUSDB | 同上 |
| **HT Demucs（htdemucs）** | **9.00** | MUSDB-HQ test，+800 额外曲 | 📄 demucs README |
| **HT Demucs f.t.** | **9.0**（表）/ **9.20**（正文，稀疏注意力+微调） | 同上 | 📄 README **自相矛盾**，取保守值 9.0 |
| **BS-RoFormer** | **9.80** | **MUSDB18HQ，无额外数据**（小模型） | 📄 arXiv 2309.02612 摘要 |
| MVSEP 集成（2 轨） | vocals **12.48** | **MVSEP 自家评测** | 📄 MVSEP API 模型表 ⚠️ |
| MVSEP 集成（4 轨） | 平均 **13.92** | 同上 | 同上 ⚠️ |
| BS-RoFormer ViperX（UVR 权重） | vocals **12.9755** | **UVR 模型元数据**（异源） | 📄 audio-separator 模型清单 ⚠️ |

> **这张表的正确用法**：只在**同一口径内**比。`9.80`（BS-RoFormer，MUSDB 无额外数据）vs `9.00`（demucs，MUSDB+800 曲）——BS-RoFormer 更好；`13.92`（MVSEP 集成）不能和 `9.80` 比，因为前者是集成 + 自家口径。

**「人声残留」的实际表现（这是二创真正的痛点）**：

1. **`no_vocals.wav` 不是「无人声」，是「原曲减人声」**。默认 `--other-method=add` 是把 drums+bass+other 相加，残差（人声混响尾巴、和声、气声）会**留在 three 轨各自的误差里**，加起来就是你听到的「鬼影」。用 `minus` 会让残差直接出现在伴奏里，通常更难听。
2. **混响尾巴**是最难消的：人声的空间感来自混响，分离模型把「干声」拿走，混响的**后期反射**留在伴奏里，听起来像「有人在隔壁唱歌」。
3. **`--clip-mode=rescale`（默认）会改相对音量**：一旦某轨需要避免削波，demucs 会**整条缩放**。你后面按固定增益混音，比例就已经不是原曲了。要严格保持比例用 `--clip-mode clamp` 或 `none` 并自己控峰值。
4. **BS-RoFormer 的 `instrumental` 轨在安静段更容易「露人声」**——SDR 高是平均值，段落级表现不均。**验收要给 agent 一条自动检测**：见 §7 步骤 8 的「人声残留自检」。

---

## 3. B 段：结构 / 乐句识别

### 3.1 `allin1`（All-In-One Music Structure Analyzer）—— 本段首选候选

#### 它到底输出什么（📄 README 的 JSON 原样）

```json
{
  "path": "/path/to/your_audio_file.wav",
  "bpm": 100,
  "beats": [0.33, 0.75, 1.14, ...],
  "downbeats": [0.33, 1.94, 3.53, ...],
  "beat_positions": [1, 2, 3, 4, 1, 2, 3, 4, 1, ...],
  "segments": [
    {"start": 0.0,   "end": 0.33,   "label": "start"},
    {"start": 0.33,  "end": 13.13,  "label": "intro"},
    {"start": 13.13, "end": 37.53,  "label": "chorus"},
    {"start": 37.53, "end": 51.53,  "label": "verse"},
    {"start": 89.93, "end": 105.93, "label": "bridge"},
    {"start": 153.95,"end": 154.67, "label": "end"}
  ]
}
```

**这是全表里唯一「一个文件、一个 JSON、五样东西全给」的输出**：BPM、拍点、小节第一拍、拍内位置、段落（带标签）。`beat_positions` 尤其值钱——它直接告诉你「这一拍是小节第几拍」，**小节网格不需要你从零推**。

> 上面数组里的 `...` 是 README 原文的省略，**所以那段示例本身不是合法 JSON**；真实输出是完整数组。本报告 §4.10 的契约示例是合法 JSON（已用 `json.loads` 校验过）。

#### 标签集合（📄 `allin1.HARMONIX_LABELS`，10 类）

```
start, end, intro, outro, break, bridge, inst, solo, verse, chorus
```

注意它**没有 pre-chorus**（SongFormer 有），也**没有 `silence`**。`break`/`inst`/`solo` 三个是「器乐段」的细分，做二创时通常合并成 `inst`。

#### CLI（📄 README 的 `-h` 原文）

```bash
allin1 [-o OUT_DIR] [-v] [--viz-dir VIZ_DIR] [-s] [--sonif-dir SONIF_DIR]
       [-a] [-e] [-m MODEL] [-d DEVICE] [-k] [--demix-dir DEMIX_DIR] [--spec-dir SPEC_DIR]
       paths [paths ...]
```

| 选项 | 含义 | agent 用法 |
|---|---|---|
| `-o/--out-dir` | 结果目录，默认 `./struct` | 固定到工作区 |
| `-m/--model` | 默认 **`harmonix-all`**（8 折集成=8 个模型） | **想快用 `harmonix-fold0`（单模型，约 1/8 计算量）** |
| `-d/--device` | 默认 cuda if available else **cpu** | CPU 能跑，只是慢 |
| `-k/--keep-byproducts` | 保留 demix 音轨与频谱 | **和 demucs 复用**的关键 |
| `--demix-dir` / `--spec-dir` | byproduct 落盘位置 | — |
| `-a/--activ` | 存帧级 activation（`.npz`，100 FPS） | 想自己做后处理时用 |
| `-e/--embed` | 存 embedding（`[stems=4, T, 24]`） | 研究用 |

#### 依赖（这是它最大的工程风险，📄 README + PyPI requires_dist）

| 依赖 | 状态 | 风险 |
|---|---|---|
| **PyTorch** | 自己装 | 常规 |
| **NATTEN** | **Linux 上必须手工装**：去 shi-labs.com 下 wheel | ⚠️ **最大卡点**。`natten` 在 PyPI 依赖里**只对 Darwin 声明**（`natten; platform_system == 'Darwin'`），Linux 上 pip 装 allin1 **不会**帮你装它，然后 import 就炸 |
| **madmom** | `pip install git+https://github.com/CPJKU/madmom`（README 明写） | ⚠️ 必须装 **git 版**，PyPI 的 0.16.1 只支持到 py3.7 |
| **demucs** | 未钉版本，直接 `demucs` | ⚠️ 会拉到 4.1.0；allin1 是 2023 代码，兼容性**未验证** |
| **numpy** | **未钉版本** | ⚠️ 2023 年代码 + numpy 2.x = 高概率 `np.float_` / ABI 类报错 |

**版本事实**：`allin1` PyPI **1.1.0 / 2023-10-10**，仓库最后 push **2024-05-09**，license **MIT**〔📄 GitHub API〕。**两年多没发版**。

**结论**：**必须用独立的、钉死版本的环境**。建议 `python 3.10 + torch 2.2 + numpy<2 + demucs==4.0.1 + natten wheel(对应 torch 版本)`。这套组合**本轮没有验证**（不许装），**标 ❓，落地时必须先跑通 import 再谈质量**。

#### 速度（📄 README）

> *"With an RTX 4090 GPU and Intel i9-10940X CPU (14 cores, 28 threads, 3.30 GHz), the `harmonix-all` model processed 10 songs (33 minutes) in 73 seconds."*

→ **GPU 上 RTF ≈ 0.037**，即 **3 分钟歌 ≈ 6.6 秒**（4090，8 模型集成）。
交叉验证：SongFormer 仓库的对比表里 *"All-In-One 9–12 seconds"*〔⚠️ 第三方，L40〕——同一个量级。

**CPU 上**：`❓ 无官方数字`。可推算的只有底层事实：allin1 **内部会先跑 demucs 分 4 轨**，所以 CPU 时间是 `demucs 时间（≈1.5× 时长 → 270 s）+ 8 模型推理`，**3 分钟歌在 CPU 上大概率是 5–15 分钟级**。这是推算不是实测，**规划时按最坏情况排**。

#### 质量（⚠️ 第三方表，取自 SongFormer 论文仓库的 SongFormBench-HarmonixSet）

| 方法 | ACC | HR.5F | HR3F |
|---|---|---|---|
| **All-In-One（allin1）** | 0.740 | 0.596 | 0.730 |
| LinkSeg-7Labels | 0.780 | 0.630 | 0.762 |
| Gemini 2.5 Pro | 0.748 | 0.423 | 0.813 |
| **SongFormer (HX+E+H+G)** | **0.807** | 0.696 | 0.780 |

**读法**：ACC 0.74 = **约 1/4 的边界不在 0.5 s 容差内**。也就是说：**你拿到的段落边界，四个里有一个是错的或偏的**。这不是「用来切歌的工具」，是「用来给切歌提建议的工具」——必须配兜底（见 §5.1）。

#### 评分 **3/5**

- 加：输出契约最完美（JSON + 五样全给 + 有 beat_positions）、CLI 干净、MIT。
- 减：NATTEN 手工装、依赖未钉、两年未发版、CPU 很慢、边界 1/4 不准。

---

### 3.2 `msaf`（Music Structure Analysis Framework）—— 「算法全集」，但不做功能标签

#### 它解决的是另一类问题

**msaf 做的是「把歌切成相似的块，并给这些块编号（A/B/C）」，不是「标出 verse/chorus」。** 这是最容易搞混的一点：

- 它输出**聚类标签**（`A`、`B`、`C`…），告诉你「第 2 段和第 5 段是同一个段」；
- 它**不**知道哪一段是副歌。要 `verse/chorus` 语义必须自己从「重复次数 + 位置」推（通常「出现最多、且不在开头」的是副歌）。

#### 算法清单与真实基准（📄 msaf README 的 benchmark 表，默认参数 + `pcp` 特征）

**边界检测（3 s 容差 F-measure）**

| 算法 | BeatlesTUT | SPAM | Isophonics | SALAMI | 单线程秒/曲 |
|---|---|---|---|---|---|
| `sf` | **0.680** | **0.454** | **0.645** | **0.536** | 1.31 |
| `foote` | 0.571 | 0.443 | 0.581 | 0.528 | **0.21** |
| `olda` | 0.598 | 0.477 | 0.604 | 0.542 | 1.24 |
| `scluster` | 0.608 | 0.469 | 0.586 | 0.497 | 0.80 |
| `cnmf` | 0.544 | 0.425 | 0.535 | 0.463 | 1.64 |
| `cc` | 0.594 | 0.466 | 0.593 | 0.516 | 0.32 |
| `siplca` | 0.549 | 0.428 | 0.538 | 0.473 | 0.66 |
| `vmo` | 0.437 | 0.371 | 0.452 | 0.401 | 0.58 |

**标签一致性（NCE F-measure）**

| 算法 | BeatlesTUT | SPAM | Isophonics | SALAMI | 秒/曲 |
|---|---|---|---|---|---|
| **`fmc2d`** | **0.875** | 0.808 | **0.882** | 0.776 | 0.26 |
| `cc` | 0.847 | 0.761 | 0.826 | 0.744 | 0.33 |
| `siplca` | 0.821 | 0.752 | 0.806 | 0.727 | 0.69 |
| `vmo` | 0.794 | **0.853** | 0.836 | 0.771 | 0.60 |
| `cnmf` | 0.801 | 0.714 | 0.788 | 0.716 | 0.90 |

**这两个表要连起来看才不会误判**：

- **`fmc2d` 的「标签」分很高（0.88），但它在「边界」表里根本没出现**——因为 FMC2D 是**在给定边界上做聚类**的算法，它不产生边界。**单独用 `fmc2d` 会得到「标签很准但没有切点」的荒谬结果**，必须 `sf`（找边界）+ `fmc2d`（给标签）串起来。
- 单线程秒/曲不含特征提取：README 明说 *"without computing the features (10 to 25 seconds per track, but only the first time, since MSAF stores them)"*。**首次跑要额外 10–25 s/曲**，之后命中缓存。

#### 输入是特征还是音频？

**两者都行**（这正是它叫 framework 的原因）：
- 传统路径：`audio` → `librosa` 提特征（默认 `pcp`，可选 `mfcc`/`tonnetz`/`chroma`）→ 算法；
- 也接受你自己喂的特征矩阵（做多模态/融合研究时用）。

#### 输出格式

走 **JAMS**（`jams` 是硬依赖〔📄 PyPI deps〕）——JSON 的超集，带 namespace/sandbox/annotation。**这就是它 agent 友好的地方**：`jams` 是标准格式，有 Python 库直接读。

#### 工程现实

| 项 | 值 | 影响 |
|---|---|---|
| PyPI 版本 | **0.1.84 / 2026-11-22** | **很活跃**（这点比 allin1 强） |
| 许可 | **MIT** | 干净 |
| Python | classifiers 到 **3.13** | 3.12 没问题 |
| **CLI** | **没有**！`setup.py` 里**无 `entry_points`/`console_scripts`**〔📄 源码〕 | **只能 Python 调用**，agent 得包一层脚本 |
| 依赖 | `cvxopt`、`vmo`、`enum34`、`scikits.samplerate`（extra） | ⚠️ `cvxopt` 要编译（BLAS/LAPACK），`enum34` 是 py2 遗留物 |
| 缓存 | 特征**存到磁盘** | ⚠️ 幂等性风险：缓存目录不同 → 结果相同但慢；缓存损坏 → 难查 |

#### 评分 **3/5**

- 加：算法全、有公开 benchmark、MIT、活跃、JAMS 输出。
- 减：无 CLI、`cvxopt` 编译门槛、不做功能标签（对「切出副歌」这个目标只完成一半）。

---

### 3.3 `beat_this`（2025）—— 只做拍/小节，但做得最干净

**这是本报告最推荐「先装上」的一块。**

#### 事实卡（📄 README + PyPI）

| 项 | 值 |
|---|---|
| PyPI 包名 | **`beat-this`**（注意连字符） |
| 版本 / 时间 | **1.1.0 / 2026-04-14** |
| 许可 | **代码 + 发布的权重都是 MIT**〔📄 README「License」节，这句话千金难买〕 |
| Python | `>=3`（deps 只要 numpy/torch/torchaudio/einops/rotary-embedding-torch/soxr） |
| 依赖亮点 | **不依赖 madmom**（除非你要 `--dbn`） |
| 论文 | ISMIR 2024，《Beat This! Accurate Beat Tracking Without DBN Postprocessing》 |

#### CLI（📄 README）

```bash
beat_this path/to/audio.file -o path/to/output.beats
beat_this a.mp3 b.mp3 dir/ -o outdir/        # 多输入 → 输出目录
beat_this in/ -o out/ --gpu=-1               # 强制 CPU
beat_this in/ -o out/ --float16              # 新卡提速
beat_this in/ -o out/ --touch-first --skip-existing --gpu=$gpu   # 多卡/多进程分片
beat_this in.mp3 -o out.beats --dbn          # 可选 DBN 后处理（要装 madmom git 版）
```

- 默认用**第一块 GPU**，无 CUDA 才回落 CPU；`--gpu=-1` 强制 CPU。
- `--touch-first` + `--skip-existing` = **断点续跑**，这是长批处理里少见的贴心设计。

#### Python API（📄）

```python
from beat_this.inference import File2Beats
f2b = File2Beats(checkpoint_path="final0", device="cuda", dbn=False)
beats, downbeats = f2b("song.wav")     # 两个秒数组
```

要 `.beats` 文件（Sonic Visualiser/TSV）用 `beat_this.utils.save_beat_tsv`。

#### 模型（📄 README）

`final0/1/2`（主模型，约 78 MB/个）、`small0/1/2`（约 8.1 MB）、`single_final*`、`fold0..7`（8 折）。默认 `final0`，自动下载。

> ⚠️ README 自己警告：**在训练集里出现过的曲子上跑 `final*`/`small*` 分数会虚高**。要公平评测用 `fold*` 在 val 上跑，或只在 GTZAN 上评。

#### 小节线：能不能直接给？

**能，但只给「每小节第一拍」，不给「一小节几拍」。** `downbeats` 是数组，相邻两个 downbeat 之间就是一个小节；**拍号（3/4 还是 4/4）不在它的输出里**。推导方法：

```python
bars = [(d[i], d[i+1]) for i in range(len(downbeats)-1)]
beats_per_bar = round((downbeats[-1]-downbeats[0]) / (len(downbeats)-1) * bpm / 60)
```

`beats_per_bar` 用中位数（而不是均值）更稳，且**必须对整首歌算一次、不要逐段算**（分段算会在段落交界抖动）。想更稳就 `Counter` 取众数。

#### 评分 **5/5**

这是本报告唯一给 5 分的结构工具：pip 一行、MIT（含权重）、CLI + Python 双接口、`--gpu=-1`、`--skip-existing`、输出 TSV。**唯一的「不满足」是它不做段落**——但那本来就是另一件事。

---

### 3.4 `madmom` —— 功能最全，但许可和安装都有坑

#### 安装事实（这是本报告要纠正的最大传言）

| 渠道 | 版本 | Python | 结论 |
|---|---|---|---|
| **PyPI** | **0.16.1（2018-11-14）** | classifiers 只到 **3.7** | **py3.12 装不上** |
| **git main（CPJKU/madmom）** | `0.17.dev0` | classifiers **3.9 / 3.10 / 3.11 / 3.12** | **必须走 git** |

`setup.py` 事实〔📄 源码〕：`version='0.17.dev0'`、`numpy>=1.13.4`、`scipy>=1.13`、Cython 扩展（`comb_filters`、`beats_crf`、`hmm`、`nn.layers`）。→ **要装 Cython + 编译器**，且 Cython 扩展对 numpy 2.x 的 ABI 兼容性**未验证** ⚠️。

**正确装法（README 官方口径）**：

```bash
pip install git+https://github.com/CPJKU/madmom
```

#### 许可（这条是「商用红线」）

`setup.py` 里：`license='BSD, CC BY-NC-SA'`，classifiers 含 **`License :: Free for non-commercial use`**〔📄 源码〕。

→ **代码 BSD，但预训练模型 CC BY-NC-SA = 禁止商用**。**任何要上线的二创产品，都不能用 madmom 的模型。** 这一点 `research/ai-bridge.md` 也提过，此处复核为真。

#### 你要的那几个处理器（📄 源码逐字）

| 类 | 模块 | 关键参数 | 输出 |
|---|---|---|---|
| `RNNBeatProcessor` | `madmom.features.beats` | — | 帧级 beat activation |
| `DBNBeatTrackingProcessor` | 同上 | `min_bpm/max_bpm/num_tempi/transition_lambda/observation_lambda/threshold/correct/fps/online` | **秒数组** |
| `RNNDownBeatProcessor` | `madmom.features.downbeats` | — | 帧级 (beat, downbeat) 激活 |
| **`DBNDownBeatTrackingProcessor`** | 同上 | **`beats_per_bar=[3,4]`**、`fps=100`、`min_bpm/max_bpm`… | `[(time, beat_number)]` |
| **`DeepChromaProcessor`** + **`DeepChromaChordRecognitionProcessor`** | `madmom.audio.chroma` / `madmom.features.chords` | CRF 模型，fps 必须匹配 | **`[(start, end, 'F:maj'), ...]`** |
| `CNNChordFeatureProcessor` + `CRFChordRecognitionProcessor` | `madmom.features.chords` | — | 同上 |

**`DBNDownBeatTrackingProcessor` 的 `beats_per_bar` 是必填参数**（不是可选的），这是它和 beat_this 的核心差别：**madmom 要你告诉它拍号，beat_this 不需要（它自己学）。**

和弦输出的格式非常友好：`[(0.0, 1.6, 'F:maj'), (1.6, 2.5, 'A:maj'), ...]`——**直接就是 `{start, end, label}` 三元组**。

#### 评分 **2/5**

- 加：功能最全（拍/小节/和弦/调性/音符一个库全有）、和弦输出格式直接可用。
- 减：**PyPI 停在 2018**、装 git 版要编译、**模型禁商用**、无 CLI（纯 Python API）。

---

### 3.5 `librosa` —— 事实标准，但别指望它有「段落识别」函数

#### 版本事实

| 项 | 值 |
|---|---|
| 版本 | **1.0.1** |
| 许可 | **ISC** |
| **Python** | **`>=3.12`**〔📄 PyPI〕 |

> **这是个反直觉的点**：librosa 1.0 **要求 py3.12+**，而 allin1/spleeter 要 **<3.12**。**同一台机器上这两个需求直接冲突** → 必须分环境。（本机恰好是 3.12.3，librosa 1.0.1 能装。）

#### 三个常用函数（📄 源码签名）

**(a) `beat_track` —— 注意 1.0 起参数是 keyword-only**

```python
librosa.beat_track(*, y=None, sr=22050, onset_envelope=None, hop_length=512,
                   start_bpm=120.0, tightness=100, trim=True, bpm=None, prior=None,
                   units="frames", sparse=True) -> (bpm, beats)
```

- `units` 可选 `"frames"`（默认）/ `"samples"` / **`"time"`**。**要喂给切割工具必须 `units="time"`**。
- **1.0 起 `y` 是 keyword-only**（`*` 在最前）→ 老代码 `beat_track(y, sr=sr)` 会报错，必须 `beat_track(y=y, sr=sr)`。
- `bpm=` 给已知 BPM 时它就不猜——**自己做的歌直接传**，最省事。

**(b) `segment.agglomerative` —— 时域约束的层次聚类**

```python
boundaries = librosa.segment.agglomerative(data, k, *, clusterer=None, axis=-1)
```

- **`k` 必须你自己给**（要切成几段），返回**帧号**（首元素恒为 0）。
- 典型用法：`chroma_cqt` → `agglomerative(chroma, 20)`。**它对「段数」敏感，对「段边界准不准」不保证**。

**(c) `segment.recurrence_matrix` + `segment.recurrence_novelty`**

- `recurrence_matrix`：自相似矩阵（`mode='affinity'` 给相似度而非 0/1）。
- **`recurrence_novelty` 是 1.0 新增**（`n`/`window`/`var`/`kernel`/`clip`/`exclude`/`mode`/`fillvalue`）——**这正是「checkerboard kernel 新颖度」的官方实现**，替代了以前手写卷积的做法。

**关于「laplacian segmentation」的重要澄清**：**librosa 里没有 `segment.laplacian` 这个函数**〔📄 源码里 grep 不到〕。所谓 Laplacian segmentation 是**官方 example（`docs/examples/plot_segment.py`）里手写的一段谱聚类**：`recurrence_matrix` → 高斯化 → `sklearn.cluster.spectral_clustering` → 按 cluster 变化点取边界。**别去 API 文档里找这个函数，找不到。**

#### 它对 agent 的定位

**不是一个「工具」，是一个「零件库」**：没有 CLI、没有端到端段落识别、`agglomerative` 还要你指定段数。**适合当兜底/自研的底座，不适合当流水线的一个环节。**

#### 评分 **4/5**（作为库）／**2/5**（作为「结构识别工具」）

---

### 3.6 段落**标签**（intro/verse/chorus/bridge）：2025 年有了更好的选择

#### `SongFormer`（arXiv 2510.02797，2025-09 开源）—— 当前 SOTA

| 项 | 值 |
|---|---|
| 仓库 | `ASLP-lab/SongFormer`（203★，最后 push 2026-05） |
| 许可 | **代码 CC-BY-4.0**〔📄 README〕（注意：**不是 MIT**，CC-BY 要求署名） |
| 依赖 | conda `python=3.10` + **git submodule（MuQ、MusicFM）** + `utils/fetch_pretrained.py` 下 checkpoint |
| 输出 | **MSA TXT**：每行 `<start_time> <label>`（**只有起点，终点=下一行起点**） |
| 标签 | **8 类**：`intro` / `verse` / `chorus` / `bridge` / `inst` / `outro` / `silence` / **`pre-chorus`** |
| 评测口径 | 主流评测把 `pre-chorus` 映射回 `verse`（官方 eval 脚本默认行为） |
| 速度 | **2–4 s/整首**（L40，不含模型加载）〔📄 README〕 |
| 推理入口 | `src/SongFormer/infer/infer.py` + `infer.sh`（`-i` 输入 SCP 列表、`-o` 输出目录、`--checkpoint`、`-gn`/`-tn` 多卡多进程） |

**质量（📄 README 的 SongFormBench，同一张表里 allin1 也在）**

| 方法 | HarmonixSet ACC | HarmonixSet HR.5F | CN 集 ACC |
|---|---|---|---|
| allin1 | 0.740 | 0.596 | 0.834 |
| LinkSeg-7Labels | 0.780 | 0.630 | 0.828 |
| Gemini 2.5 Pro | 0.748 | 0.423 | 0.806 |
| **SongFormer (HX+E+H+G)** | **0.807** | 0.696 | **0.891** |

**注意 `pre-chorus` 这个标签的价值**：它是「主歌到副歌的过渡」，二创时最常被单独抽出来做 build-up 的段落，而 **allin1 根本没有这一类**（会强行归到 verse 或 chorus）。**这是 SongFormer 相对 allin1 的实质性能力差异，不只是分数差异。**

**但它对 agent 不友好**：没有 pip 包、要 conda、要 submodule、checkpoint 要跑脚本下、输出只有起点没有终点。

评分 **3/5**。

#### 其他标签来源

| 来源 | 标签能力 | 对 agent |
|---|---|---|
| **allin1** | 10 类（无 pre-chorus，有 break/inst/solo） | 一条命令出 JSON，最好用 |
| **Music.ai `Sections`** | 有标签，但**要同时给 beat map** | 有 API/CLI，$0.04/min |
| **Loudly `analyze_song_dna`** | mood/key/bpm/instruments/genres/loudness，**不是段落** | 有 MCP server（见 `research/web-saas.md`），但**不做段落切分** |
| **msaf** | 只有 A/B/C 聚类标签 | 无 CLI |
| **Gemini 2.5 Pro 多模态** | 能出段落（HR3F 0.813 最高！但 HR.5F 只有 0.423） | 大模型 API；**粗粒度行、精确边界差** |

> Gemini 那一行很值得玩味：**HR3F 0.813 是全场最高，HR.5F 只有 0.423**＝它「大致知道段落在哪，但边界很糊」。**如果你的下游只需要「大概 8 小节一级」的段落，多模态大模型够用且最省事；如果要 0.5 s 精度，它最差。**

---

### 3.7 和弦识别

| 工具 | 方法 | 许可 | 输出 | 状态 |
|---|---|---|---|---|
| **`madmom` DeepChroma + CRF** | Deep Chroma（ISMIR 2016）+ CRF 解码，12 大调 + 12 小调 | **模型 CC BY-NC-SA（禁商用）** | `[(start, end, 'F:maj')]` | 装 git 版可用；最全但许可最差 |
| **`chord-extractor`** | **包的是 Chordino（NNLS-Chroma Vamp 插件）**，不是 CNN | **GPL-2.0**〔📄 GitHub API〕 | `[ChordChange(chord='C', timestamp=0.743), ...]` | pip 可装，但要 `libsndfile1`、要**先装 numpy 再装它** |
| **`autochord`** | NNLS-Chroma 提特征 + **Bi-LSTM-CRF（TensorFlow）** | **Apache-2.0** | `[(start, end, 'D:maj')]` + `.lab` 文件（MIREX 格式） | **25 类**（12 大三 + 12 小三 + N），自报**准确率 67.33%**；只在 Ubuntu 18.04 验证过，**TF 老版本，py3.12 大概率装不上** ⚠️ |
| **`music-x-lab`** | 文档站（MIR 工具索引） | — | — | **❓ 站点 `music-x-lab.github.io` 返回 404，已下线** |

**关于 `chord-extractor` 的两个修正**：

1. 任务描述里写「（ISMR 2020 CNN）」——**实际是 Chordino（Vamp 插件）的封装，不是 CNN**。README 原话：*"The extraction process wraps Chordino but is extensible"*〔📄〕。它的论文是 ISMIR 2020 的 **LBD（late-breaking demo）**，讲的是「这个库怎么用」，不是「一个新 CNN」。
2. **GPL-2.0 是传染性许可**。它把 Chordino 二进制一起分发（README 说「安装包里带了一个编译好的 Linux 64-bit 库」），**闭源产品里用要小心**。

**选型和弦的现实建议**：

- **要商用** → 排除 madmom（NC）。剩 `chord-extractor`（GPL，要评估）+ 自己写 chroma 模板（librosa，30 行）+ 云端 Music.ai（$0.04/min）。
- **要准** → madmom 的 DeepChroma+CRF 是这批里最成熟的（CRF 平滑是它相对模板匹配的最大优势）。
- **只要「大概的和弦走向」** → librosa `chroma_cqt` + 24 个三和弦模板 + Viterbi，30 行，零许可风险，准确率对「大调流行歌」够用。

---

### 3.8 乐句级（4/8 小节短语）：没有现成工具，但可以稳地推出来

**先说结论：截至 2026-12，没有任何一个上述工具直接输出「第 5 小节到第 8 小节是一个乐句」。** 这是必须自己算的一层。

**可落地的做法**（三步，全部基于已有输出）：

1. **建小节网格**：`downbeats`（beat_this 或 allin1）→ `bars[i] = (downbeats[i], downbeats[i+1])`。
2. **假设乐句 = 4 或 8 小节**：流行乐里 **8 小节**是绝对主流（占绝大多数主歌/副歌），4 小节是半句。**不要假设 4**——4 会把每个乐句切成两半。
3. **用「小节同步」的自相似度验证/修正**：
   - 取 `downbeats` 作为节拍网格，对每小节算一个 chroma/MFCC 均值向量（`librosa.util.sync` 可以做「按小节聚合特征」）；
   - 对「小节 × 小节」矩阵跑 `librosa.segment.recurrence_matrix` + `recurrence_novelty`；
   - **novelty 的峰值如果落在第 8n 小节附近 ±1 小节内 → 支持 8 小节假设；否则按峰值切**。

**为什么值得做**：段落边界（allin1）和乐句边界（8 小节）**经常不一致**——副歌可能从第 33 小节进，但乐句网格是 8 的倍数（32/40）。**两者不一致正是「段落边界≠小节线」这个坑的来源**（§5.1）。

**验证方法（低成本）**：把算出来的小节线画到波形上，看是否落在鼓点的重拍上。allin1 的 `-v` 自带可视化，`beat_this` 的 `.beats` 能直接导进 Sonic Visualiser——**这是本段唯一「人眼 5 秒就能验」的环节，别省。**

---

## 4. C 段：切割

> **本节所有数字都是本机实测**（ffmpeg 6.1.1，`/tmp/cuttest`，3 秒 44.1 kHz 立体声正弦波 + 由其压出的 320 kbps mp3）。
> 合成信号的好处：**能算出「精确答案」**（1.000 s = 44100 帧），所以误差是真实测量而非估计。

### 4.1 测试素材

```bash
ffmpeg -f lavfi -i "sine=frequency=1000:duration=3:sample_rate=44100" -ac 2 -c:a pcm_s16le src.wav
# src.wav: 132300 帧 = 3.000000 s
ffmpeg -i src.wav -c:a libmp3lame -b:a 320k src.mp3
# src.mp3: 解码后 132300 帧 = 3.0000 s，但 ffprobe 报 duration=3.030204  ← 见 4.4
```

### 4.2 `-ss` 放在 `-i` 前 vs 后（这是 agent 最容易写错的一行）

| 命令 | 目标 | 实测结果 | 误差 |
|---|---|---|---|
| `-ss 1.0 -t 1.0 -i src.wav -c:a pcm_s16le a.wav` | 1.0 s @1.0 s | **44100 帧 = 1.000000 s** | 0（wav 上无损耗） |
| `-i src.wav -ss 1.0 -t 1.0 b.wav` | 同上 | **44100 帧 = 1.000000 s** | 0 |
| `-i src.wav -af "atrim=start=1.0:end=2.0,asetpts=PTS-STARTPTS" c.wav` | 同上 | **44100 帧 = 1.000000 s** | 0 |
| `-i src.wav -af "atrim=start=1.2345:end=2.3456,..." n.wav` | 1.1111 s | **49000 帧 = 1.111111 s** | **1 个采样（22.7 µs）** |

**结论**：**在 PCM/wav 上三种写法都精确到采样。** 所以「`-ss` 必须放 `-i` 后」这个说法**在 wav 上是错的**——真正的差别在**有损格式 + `-c copy`**（见 4.3）。

`-ss` 放 `-i` 前的真实优势是**速度**：它让解码器直接 seek 到关键帧附近再解码，长文件上快得多。**代价在有损容器上**。

### 4.3 `-c copy` 的代价（mp3 实测，这是本节最重要的测量）

| 命令 | 目标 | 实测解码帧数 | 实际时长 | 误差 |
|---|---|---|---|---|
| `-ss 1.0 -i src.mp3 -c copy m1.mp3` | 1.0 s 起至结束（=2 s） | 84381 | **1.9134 s** | **−86.6 ms** |
| `-i src.mp3 -ss 1.0 -t 1.0 -c copy m2.mp3` | 1.0 s @1.0 s | 43247 | **0.9807 s** | **−19.3 ms** |
| `-ss 1.0 -t 1.0 -i src.mp3 -c:a libmp3lame m3.mp3` | 同上 | **44100** | **1.0000 s** | **0** |

**为什么**：mp3 是 1152 采样一帧（44.1 kHz 下 **26.12 ms/帧**）。`-c copy` 只能整帧丢，所以切点被量化到帧边界；容器里的 `start_time`/`skip_samples` 又无法在流拷贝时精确表达，于是**误差在 −0 到 −1 帧之间，实测 −19 ms**。

> **视频里的同一个问题叫「GOP 对齐」**：`-c copy` 只能从 I 帧（关键帧）开始，而 I 帧间隔可能是 1–10 秒，所以切点会被拉到**上一个关键帧**，误差是**秒级**而不是毫秒级。音频没有 GOP，但有等价的「帧边界」问题——**原理一样，只是尺度小 100 倍**。二创流水线如果也要切视频（MV 片段），**必须重编码，或切完再 decode 一次对齐**。

**agent 的硬规则**：

```
音频切割永远重编码（-c:a pcm_s16le / flac / aac），永远不要对切段用 -c copy。
-c copy 只允许用在「整段拼接且各段编码参数完全一致」的场景。
```

### 4.4 别信容器时长，也别信「默认时间戳」（实测）

`src.mp3` 的 `ffprobe format=duration` = **3.030204**，而**解码出来是 3.0000 s**。差的 30 ms 是 LAME 的编码器延迟/padding。

**这直接影响切点计算**：如果你用 `ffprobe` 的 duration 去算比例（"80% 处大概是 145 s"），会系统性偏 **1%**。**永远用解码后的采样数或 `beats/downbeats` 的绝对时间，不要用容器 duration 做比例运算。**

**第二个陷阱：`start_time` 可能不是 0。** `-ss`/`-copyts` 之后的片段常带正的 `start_time`，某些播放器/DAW 会把开头当静音（听感是「切完前面多了一小段空白」，实际是时间戳偏移）。三个相关开关：

| 开关 | 作用 | 什么时候用 |
|---|---|---|
| `-avoid_negative_ts make_zero` | 若输出时间戳为负，整体平移到 0 | **流拷贝 + 有 edit list 的 mp4/m4a 时必须加**（否则开头被吃掉或音画错位） |
| `-avoid_negative_ts make_non_negative` | 只保证不为负（不强制平移到 0） | 要保留原有时间基准时 |
| `-copyts` | 保留输入时间戳 | 做「对齐原始时间轴」时用；**普通切段不要加** |

**本机实测（诚实记录）**：对 `-ss 1.0 -t 1.0 -i src.mp3` 这种**重编码**场景，加 `-avoid_negative_ts make_zero` 后输出时长仍是 **1.044898，与不加完全一致**〔✅〕——**因为重编码路径本来就会重新生成从 0 开始的时间戳**。这个开关真正起作用的是**流拷贝/带 edit list 的容器**，本机没有这类样本来复现〔❓〕。

**所以 agent 的最省事做法是**：切段时**始终加 `-avoid_negative_ts make_zero` + `-fflags +genpts`**（幂等、无害），而不是去判断"这个文件需不需要"。

### 4.5 精确切割（wav 源、重编码、样本级）

```bash
# 单段：从 62.500 s 切 12.000 s（0.5 s 淡入淡出 + 时间戳归零）
ffmpeg -i song.wav -ss 62.500 -t 12.000 \
  -af "afade=t=in:st=0:d=0.5,afade=t=out:st=11.5:d=0.5" \
  -c:a pcm_s16le -ar 44100 -avoid_negative_ts make_zero -fflags +genpts seg_chorus.wav
```

**实测**（1 s 切片 + 0.1 s 淡入淡出）：**44100 帧 = 1.000000 s**，长度不受 `afade` 影响。

### 4.6 一次切 N 段（`-filter_complex`，单次解码）

**为什么必须这么做**：切 10 段 = 解码 10 次 = 10× 时间；`asplit` + 多个 `atrim` + 多个 `-map` 只需解码一次。

```bash
ffmpeg -i song.wav -filter_complex "\
[0:a]asplit=3[s0][s1][s2];\
[s0]atrim=start=0:end=13.13,asetpts=PTS-STARTPTS[v0];\
[s1]atrim=start=13.13:end=37.53,asetpts=PTS-STARTPTS[v1];\
[s2]atrim=start=37.53:end=51.53,asetpts=PTS-STARTPTS[v2]" \
  -map "[v0]" -c:a pcm_s16le seg0.wav \
  -map "[v1]" -c:a pcm_s16le seg1.wav \
  -map "[v2]" -c:a pcm_s16le seg2.wav
```

**实测**（3×1 s + `concat` 回拼）：**132300 帧 = 3.0000 s，零漂移**。

**注意 `asetpts=PTS-STARTPTS` 是必须的**——不重置时间戳，输出文件会有正的 `start_time`，某些播放器/DAW 会把开头当静音。

### 4.7 拼接（`concat` demuxer vs filter）

| 方式 | 实测 | 适用 |
|---|---|---|
| `-f concat -safe 0 -i list.txt -c copy` | 3×1 s → **132300 帧 = 3.0000 s**（wav，参数完全一致） | **同格式同参数**、要快 |
| `concat` filter（见 4.6） | 同上，**零漂移** | 参数不一致、需要重采样/加淡入淡出 |

`list.txt` 格式（**`file 'x'` 每行一个，路径含单引号要转义**）：

```
file '/abs/path/seg0.wav'
file '/abs/path/seg1.wav'
```

**`-safe 0` 是必需的**（否则绝对路径被拒）。**`-c copy` 只在这三段的 codec/采样率/声道数完全一致时才成立**——不同模型/不同工具产生的 stem 经常不一致，那就用 filter。

### 4.8 循环 / 交叉淡化

| 需求 | 工具 | 实测/说明 |
|---|---|---|
| 段内淡入淡出 | `afade=t=in:st=0:d=0.5` / `afade=t=out:st=11.5:d=0.5` | ✅ 长度不变 |
| 两段交叉淡化 | `[a][b]acrossfade=d=0.25:c1=tri:c2=tri` | ✅ **1 s + 1 s − 0.25 s = 1.75 s**（实测 77175 帧） |
| 循环某段 | `-stream_loop N -i seg.wav` | 输入级循环；**接缝处会有咔哒声**，要 `acrossfade` 或 `aloop` |
| 无缝循环 | `aloop=loop=N:size=2e+09` | **`size` 是采样数**（不是毫秒），设错会截断 |
| 淡到静音再接 | `afade` + `adelay` | 组合用 |

**`acrossfade` 的语义要记住：输出长度 = A + B − d。** 想保持总长不变，A 和 B 各要多切 d/2。

### 4.9 其他切片工具

| 工具 | 精度 | 结论 |
|---|---|---|
| **`sox`** | 采样级 | `sox in.wav out.wav trim 62.5 12.0`（`trim start [duration]`）。**本机未装**〔❓需实测〕。优点：`trim` 之后还能直接接 `fade`/`norm`/`rate` 一条链；缺点：多轨/复杂路由不如 ffmpeg |
| **`pydub`** | **毫秒（浮点秒）** | 内部还是调 ffmpeg，且 `AudioSegment` 会把整段读进内存。**3 分钟立体声 ≈ 30 MB 内存**，可接受；**精度不如 soundfile**（它按 ms 取整） |
| **`soundfile`** | **采样级（最强）** | `sf.read(..., start=..., frames=...)` 直接按帧号读写，**没有任何隐式重采样/量化**。要「绝对精确 + 可复现」就用它。本机 `.venv` **没装**〔❓〕 |

**给 agent 的建议**：
- **要快、要命令行一次搞定** → `ffmpeg -ss/-t` + 重编码；
- **要逐采样精确、要可 diff** → `soundfile`（帧号就是整数，无浮点误差）；
- **`pydub` 只在你已经有一堆 pydub 代码时用**，新代码别选它（多一层 ffmpeg + ms 取整）。

### 4.10 输出契约：建议的 JSON schema

这是「切好的段落 + 小节网格 + 和弦」三合一的最小契约。**核心设计原则：所有时间是「秒（float）」和「采样（int）」双写**——采样号给精确切割用，秒给人看/给别的工具用。

```json
{
  "schema_version": 1,
  "source": {
    "path": "song.mp3",
    "sha256": "9f2c0f7a1b3d4e5f60718293a4b5c6d7e8f90a1b2c3d4e5f60718293a4b5c6d7",
    "sample_rate": 44100,
    "channels": 2,
    "samples": 7938000,
    "duration": 180.0
  },
  "analysis": {
    "bpm": 100.0,
    "bpm_method": "allin1/harmonix-fold0",
    "time_signature": 4,
    "time_signature_source": "inferred-from-beat_positions",
    "tools": [
      {"name": "beat_this", "version": "1.1.0", "model": "final0", "license": "MIT"},
      {"name": "allin1", "version": "1.1.0", "model": "harmonix-fold0", "license": "MIT"}
    ]
  },
  "bars": [
    {"index": 1,  "start": 0.33,  "end": 2.73,  "samples": [14553, 120393]},
    {"index": 2,  "start": 2.73,  "end": 5.13,  "samples": [120393, 226233]}
  ],
  "segments": [
    {
      "id": "seg-03",
      "label": "chorus",
      "label_source": "allin1",
      "confidence": 0.81,
      "start": 37.53, "end": 51.53,
      "samples": [1655073, 2272473],
      "start_bar": 11, "end_bar": 15, "bars": 4,
      "raw_start": 37.42,
      "snapped": true,
      "snap_delta": 0.11
    }
  ],
  "chords": [
    {"start": 37.53, "end": 39.93, "label": "F:maj", "bar": 11, "beat": 1}
  ],
  "phrases": [
    {"start_bar": 11, "end_bar": 18, "bars": 8, "kind": "8-bar"}
  ],
  "cuts": [
    {
      "id": "cut-03",
      "segment": "seg-03",
      "in": 37.53, "out": 51.53,
      "samples": [1655073, 2272473],
      "fade_in": 0.02, "fade_out": 0.25,
      "file": "out/seg-03_chorus.wav"
    }
  ],
  "warnings": [
    "segment seg-03 boundary moved +0.110s to downbeat",
    "bpm drift: 0.8% between bar 1 and bar 60"
  ]
}
```

**字段设计说明**：

| 字段 | 为什么必须有 |
|---|---|
| `samples: [int, int]` | **唯一无歧义的表示**。ffmpeg 的 `-ss` 吃秒（float 有 1e-7 级误差），soundfile 吃帧号。**有帧号就能做到零误差。** |
| `raw_start` + `snapped` + `snap_delta` | **可审计**。snap 改了段长，下游必须知道改了多少、能不能回退。 |
| `bar` / `start_bar` / `end_bar` | 「按小节切割」的核心。**没有 bar 字段，下游还得再算一遍。** |
| `label_source` + `confidence` | 段落标签是会错的（allin1 ACC 0.74）。**必须知道是谁说的、多确信。** |
| `warnings[]` | 把「漂移 0.8%」「边界被挪了 0.11 s」这类事**显式传下去**，而不是默默吞掉。 |
| `tools[]` | 可复现的审计线索：哪个版本、哪个模型、什么许可。 |

---

## 5. 关键判断

### 5.1 最容易崩的三个点（按发生概率排序）

#### ① 段落边界 ≠ 小节线（**必然发生，不是「可能」**）

- **根因有三层**：
  1. allin1/SongFormer 的边界本来就是 **0.1 s 级预测**，不是采样级真值；
  2. HarmonixSet 的人工标注**本身就不严格落在重拍上**（标注者按「听感换段」标，不是按小节标）；
  3. 段落长度**不必是 4/8 小节的整数倍**（副歌可以进在第 33 小节，而乐句网格是 8 的倍数）。
- **后果**：你把 `start=37.42` 直接喂给 `ffmpeg -ss`，切出来的是「第 15 小节第 3 拍」，听起来就是**抢拍**。
- **解法（必须做，不能只靠工具）**：snap 到最近 downbeat，**容差 ≤ 半拍（0.3–0.35 s）**，**超容差就不动并写 warning**。见 §7 步骤 6 的代码。
- **反向坑**：snap 会把段长改成非 4/8 倍数 → **下游编曲如果要「整齐 8 小节」，就得在 snap 之后再决定「补一小节」还是「砍一小节」**。这个决策**机器做不了**，必须留给规则（例如：优先补到 8 的倍数、补的那小节复制前一节的最后两拍）。

#### ② 人声残留 / 串音（**SIR 有限，且默认参数会改音量**）

- **根因**：分离是「估计」，不是「减法」。vocals 的 SIR 约 18 dB（好模型）意味着伴奏里还有 −18 dB 的人声；**安静段/清唱段最明显**。
- **三个放大器**：
  1. `--other-method=add`（demucs 默认）把三条 stem 的误差**叠加**；
  2. **`--clip-mode=rescale`（默认）会整条缩放**，你按固定增益混音时比例已经变了；
  3. **下游重编配会加压缩/限幅**，把 −18 dB 的鬼影人声抬到能听见。
- **解法**：
  - 要严格比例 → `--clip-mode=clamp`，自己控峰值；
  - **不要拿 demucs 的 `bass.wav` 当贝斯线**（SDR 3.9 dB 是四源最差），宁可重写；
  - **一定要做 §7 步骤 8 的第 ④ 项自检**，别信「听起来还行」；
  - 二创要「干净伴奏」时，**用云端集成（MVSEP 2 轨 SDR 12.48）而不是本地 demucs**——这 3.5 dB 在安静段是听得出来的。

#### ③ 速度漂移（**bpm 是全局量，用它推算必然累积误差**）

- **根因**：`bpm` 是一个标量（allin1 给整数、librosa 给 float），但真实演奏的 BPM 会漂。**3 分钟歌里 0.1 BPM 的估计误差 → 到结尾累积 ~150 ms**。
- **最隐蔽的形态**：`live` 录音、渐慢结尾、以及**AI 生成的音乐**（很多生成模型不保证恒定 BPM，见 `research/ai-bridge.md` §4.4）。
- **解法（唯一正确姿势）**：
  - **永远用 `downbeats`/`beats` 数组，绝不用 `bpm` 乘时间**；
  - 切点从数组里取（`downbeats[i]`），不从 `bpm` 算；
  - 加漂移自检：前半段/后半段各算局部 BPM，差 >1% 就 `warnings.push`（§7 步骤 6 已实现）；
  - **<2% 漂移**：可直接量化到网格；**>2%**：要么整段 time-stretch 到目标 BPM（`rubberband`/`atempo`），要么做 **tempo map**（每小节一个 BPM）。

#### bonus ④｜mp3 解码偏移 20–40 ms（**两端误差会叠加**）

- allin1 README 明说：不同 mp3 解码器偏移差 **20–40 ms**，而 beat tracking 容差 **70 ms**。
- 本报告又实测了第二个 20 ms：**`-c copy` 切 mp3 短 19 ms**（§4.3）。
- **两个 20 ms 叠起来 = 40 ms，已经吃掉容差的一半。** 所以：**统一转 wav（消掉第一个）+ 永远重编码（消掉第二个）**，两个动作都不能省。

### 5.2 选型决策（一句话版）

| 你的处境 | 选它 |
|---|---|
| **有 6 GB 卡、要离线、要许可干净** | `demucs -n htdemucs --segment 6 --float32` + `beat_this` + `allin1 -m harmonix-fold0` |
| **要最好的人声/伴奏质量、能联网** | `MVSEP sep_type=26 / add_opt2=10`（SDR 12.48）或 `audio-separator` + BS-RoFormer |
| **要 pre-chorus、能折腾环境** | `SongFormer`（8 类标签，ACC 0.807） |
| **要商用、一点 NC 许可都不能碰** | 分离用 `demucs`(MIT) 或 `audio-separator` 里**逐模型核过 license** 的那些；和弦**不能用 madmom** |
| **只要「大概段落」、不想装东西** | `Music.ai Sections`（$0.04/min，但**要额外买 Beats**） |
| **纯 CPU、内存紧张、批量** | `demucs.cpp`（C++，无需 torch，16 核上 4 分钟歌 ~4 分钟） |

---

## 6. 汇总表

> 评分口径见 §1.2。「3 分钟耗时」一列：**有出处的写出处，没有的写 ❓，推算的标「推算」**。

| 工具 | 用途 | 许可 | CPU/GPU | 3 分钟歌耗时 | 输出格式 | agent 评分 |
|---|---|---|---|---|---|---|
| **`demucs` 4.1.0** | 4/6 源分离 | **MIT**（权重条款未单列 ⚠️） | 都行；GPU 默认需 ~7 GB，6 GB 要 `--segment` | **CPU ≈1.5×（官方）→ 4.5 min**；GPU/2060 **❓** | `separated/<model>/<track>/*.wav` | **4** |
| **`audio-separator` 0.49.1** | UVR 全家桶（含 **BS-RoFormer**） | **MIT 代码**；**权重逐个不同，可能仅非商用** ⚠️ | 都行（CUDA 11.8/12.2） | **❓**（无官方基准） | 音频文件（默认 **FLAC**）；模型清单可 JSON | **4** |
| `demucs.cpp` | 同上（C++ 重实现） | 跟随 demucs（MIT）⚠️ | **仅 CPU** | 5950X 16 核：4 min → **10m23**（单线程程序）/ **4m09**（4 线程）/ v3 **2m35** | wav（`target_N_<stem>.wav`） | **3** |
| `spleeter` 2.4.2 | 2/4/5 源 | MIT | 都行 | ❓（质量已被超越） | wav | **2** |
| `mdx-net`（kuielab） | 历史模型 | ❓ 仓库 README 404 | — | — | — | **1** |
| **MVSEP API** | 云端分离（集成） | 商业服务 | 云端 | 队列制，**❓ 无 SLA 数字** | JSON + 文件 URL（wav/flac/mp3 可选） | **4.5** |
| **Music.ai** | 云端分离 + **Sections/Beats/Chords** | 商业（$0.04–0.15/min） | 云端 | 异步 job | JSON（`sectionsMap` 字符串） | **4.5** |
| LALAL.AI | 云端分离（10 stem） | 商业（$0.060–0.067/min） | 云端 | 异步 task | 文件 | **3.5** |
| AudioShake | 云端分离/转录 | 商业（**报价制**） | 云端 | ❓ | REST JSON | **2** |
| vocalremover.org | 网页分离 | ❓（403，无公开 API） | — | — | 网页 | **1** |
| **`allin1` 1.1.0** | **结构+拍+小节+标签** | **MIT** | 都行（`-d cpu`） | GPU 4090：33 min→73 s（**≈6.6 s/3min**）；**CPU ❓ 推算 5–15 min** | **JSON（最完整）** | **3** |
| **`SongFormer`** | 结构+**8 类标签** | **CC-BY-4.0** | GPU（单卡） | L40：**2–4 s/首** | MSA TXT（`start label`） | **3** |
| `msaf` 0.1.84 | 结构分割（A/B/C） | MIT | CPU 为主 | 1–2 s/曲（**不含首次特征提取 10–25 s**） | **JAMS** | **3** |
| **`beat_this` 1.1.0** | 拍 + **小节第一拍** | **MIT（含权重）** | 都行（`--gpu=-1`） | **❓**（无官方数字；模型仅 78 MB，CPU 可跑） | `.beats` TSV / 两个秒数组 | **5** |
| `madmom` 0.17.dev0 | 拍/小节/和弦/调性 | **BSD 代码 + CC BY-NC-SA 模型（禁商用）** | CPU/GPU | ❓ | 秒数组 / `(s,e,chord)` | **2** |
| `librosa` 1.0.1 | 零件库（拍/自相似/分割） | ISC | 都行 | 秒级（纯 CPU） | numpy 数组 | **4** |
| `chord-extractor` | 和弦（Chordino 封装） | **GPL-2.0** | CPU | ❓ | `ChordChange` 对象 / `.lab` | **3** |
| `autochord` | 和弦（TF Bi-LSTM-CRF） | Apache-2.0 | CPU | ❓ | `(start,end,chord)` + `.lab` | **2** |
| **`ffmpeg` 6.1.1** | 切割/淡入淡出/拼接 | LGPL/GPL | CPU | **秒级**（3 分钟 wav 切 10 段：**只解码一次**，就是一次解码的时间；❓ 具体秒数未在 3 分钟素材上实测） | 任意音频 | **5** |
| `sox` | 切割/处理 | GPL | CPU | 秒级 | wav | **4** |
| `pydub` | Python 切片 | MIT | CPU | 秒级 | AudioSegment | **3** |
| `soundfile` | **采样级**读写 | BSD-3 | CPU | 秒级 | numpy + wav/flac | **4** |

---

## 7. 从 mp3 到「切好的段落 + 小节网格 + 和弦」的完整命令序列

> 标 **〔需实测〕** 的步骤本轮没跑（不许装）；标 **✅ 已实测** 的在本机真跑过。
> 所有路径都在工作区内，**没有一步需要 GUI / 声卡**。

### 步骤 0｜建两个环境（这一步不能省）

```bash
# env-A：结构分析（老依赖，py3.10/3.11 + numpy<2）
# env-B：现代库（py3.12 + librosa 1.0 + beat_this）
# 本机系统是 3.12.3，librosa 1.0.1 要求 >=3.12，而 allin1/spleeter 要求 <3.12 → 必须分开
uv venv ~/envs/struct310 --python 3.10          # 〔需实测〕uv 已装
uv venv ~/envs/mir312   --python 3.12
```

### 步骤 1｜mp3 → wav（**必须先做**，allin1 README 明确要求）

```bash
ffmpeg -i song.mp3 -ar 44100 -ac 2 -c:a pcm_s24le work/song.wav     # ✅ 本机 ffmpeg 支持
```
> **为什么必须转**：allin1 README 原话——不同 mp3 解码器有 **20–40 ms 偏移差**，而 beat tracking 的容差是 **70 ms**。**不统一到 wav，后面所有时间戳都带一个系统性偏移。**

### 步骤 2｜分离（二选一）

**2a. 本地 demucs（MIT、离线、6 GB 要压 segment）**〔需实测显存〕

```bash
PYTORCH_NO_CUDA_MEMORY_CACHING=1 demucs -n htdemucs --float32 --segment 6 \
  --filename "{track}/{stem}.{ext}" -o work/separated work/song.wav
# → work/separated/htdemucs/song/{vocals,drums,bass,other}.wav
```

**2b. 本地 BS-RoFormer（质量更高，走 audio-separator）**〔需实测显存〕

```bash
audio-separator work/song.wav \
  --model_filename model_bs_roformer_ep_317_sdr_12.9755.ckpt \
  --output_format WAV --output_dir work/stems/ --single_stem Instrumental
```

**2c. 云端 MVSEP（要质量、不想占显存）**

```bash
HASH=$(curl -s -X POST https://mvsep.com/api/separation/create \
  -F "audiofile=@work/song.wav" -F "api_token=$MVSEP_TOKEN" \
  -F "sep_type=26" -F "add_opt1=0" -F "add_opt2=10" -F "output_format=1" \
  | jq -r '.data.hash')
# 轮询（或用 webhook_url 省掉这步）
until [ "$(curl -s "https://mvsep.com/api/separation/get?hash=$HASH" | jq -r '.status')" = "done" ]; do sleep 10; done
curl -s "https://mvsep.com/api/separation/get?hash=$HASH" | jq -r '.data.files[] | .url' 
```
> `sep_type=26` = 2 轨集成；`add_opt2=10` = 最高档（BS Roformer 124 bands + Sub Roformer，SDR 12.48）；`output_format=1` = wav 16 bit。

### 步骤 3｜拍点 + 小节（beat_this，最快最稳）

```bash
beat_this work/song.wav -o work/song.beats --gpu=-1        # 〔需实测〕CPU
# 或 GPU：beat_this work/song.wav -o work/song.beats
```

Python 拿数组：

```python
from beat_this.inference import File2Beats
beats, downbeats = File2Beats(checkpoint_path="final0", device="cpu")(  "work/song.wav")
```

### 步骤 4｜段落 + 标签（allin1）

```bash
# 复用步骤 2 的分轨，避免重复跑 demucs：把 -k 打开，demix_dir 指到同一处
allin1 -o work/struct -k --demix-dir work/demix -d cpu -m harmonix-fold0 work/song.wav
# → work/struct/song.json
```
> **`-m harmonix-fold0` 而不是默认的 `harmonix-all`**：默认是 8 模型集成，**8 倍时间**换一点点精度。agent 场景先用 fold0，需要时再上集成。

### 步骤 5｜和弦（三选一）

```bash
# 5a. madmom（最准，但模型禁商用）〔需实测：要编译 Cython 扩展〕
python -c "
from madmom.audio.chroma import DeepChromaProcessor
from madmom.features.chords import DeepChromaChordRecognitionProcessor
ch = DeepChromaProcessor()('work/song.wav')
print(DeepChromaChordRecognitionProcessor()(ch))"

# 5b. chord-extractor（GPL-2.0，包 Chordino）〔需实测：要 libsndfile1 + 先装 numpy〕
python -c "
from chord_extractor.extractors import Chordino
print([(c.chord, c.timestamp) for c in Chordino().extract('work/song.wav')])"

# 5c. 零依赖兜底：librosa chroma + 模板（30 行，无许可风险）
```

### 步骤 6｜合并成契约 JSON（含「段落边界 → 小节线」的 snap）

这是整条流水线的**核心 40 行**，也是「段落边界≠小节线」这个坑的**唯一解法**：

```python
import json, bisect

def snap_to_downbeat(t, downbeats, tol=0.35):
    """把时间点吸到最近的 downbeat；超过 tol 就不动（保留原值 + 警告）。"""
    i = bisect.bisect_left(downbeats, t)
    cand = [d for d in (downbeats[i-1] if i else None, downbeats[i] if i < len(downbeats) else None) if d is not None]
    best = min(cand, key=lambda d: abs(d - t))
    if abs(best - t) <= tol:
        return best, True, best - t
    return t, False, 0.0

def build(sr, beats, downbeats, struct, chords, dur):
    warnings = []
    # 1. 小节网格
    bars = [{"index": k+1, "start": d, "end": downbeats[k+1] if k+1 < len(downbeats) else dur,
             "samples": [round(d*sr), round((downbeats[k+1] if k+1 < len(downbeats) else dur)*sr)]}
            for k, d in enumerate(downbeats)]
    # 2. 段落 → snap 到 downbeat
    segs = []
    for s in struct["segments"]:
        st, snapped, delta = snap_to_downbeat(s["start"], downbeats)
        if snapped and abs(delta) > 1e-6:
            warnings.append(f'segment {s["label"]} boundary moved {delta:+.3f}s to downbeat')
        start_bar = next((b["index"] for b in bars if b["start"] <= st + 1e-6 <= b["end"]), None)
        segs.append({**s, "raw_start": s["start"], "start": st, "snapped": snapped,
                     "snap_delta": round(delta, 4), "start_bar": start_bar,
                     "samples": [round(st*sr), round(s["end"]*sr)]})
    # 3. 速度漂移自检（前后半段各算一次局部 BPM）
    def local_bpm(a, b):
        sel = [x for x in beats if a <= x < b]
        return 60.0 * (len(sel)-1) / (sel[-1]-sel[0]) if len(sel) > 2 else None
    b1, b2 = local_bpm(0, dur/2), local_bpm(dur/2, dur)
    if b1 and b2 and abs(b1-b2)/b1 > 0.01:
        warnings.append(f"bpm drift {abs(b1-b2)/b1*100:.1f}% ({b1:.1f} -> {b2:.1f})")
    return {"schema_version": 1, "source": {"sample_rate": sr, "duration": dur},
            "analysis": {"bpm": struct["bpm"], "time_signature": 4},
            "bars": bars, "segments": segs,
            "chords": [{"start": s, "end": e, "label": l} for s, e, l in chords],
            "warnings": warnings}
```

> **`tol=0.35 s` 是怎么来的**：allin1 的边界分辨率是 **0.1 s 级**（帧级 100 FPS），而一个 100 BPM 的 4/4 小节里**一拍 = 0.6 s**。tol 超过半拍（0.3 s）就会把边界吸到**错误的小节**上。**0.35 s 是「半拍多一点」的上限**——再大就不是修边界，是改曲式了。

### 步骤 7｜切割（一次解码切 N 段，全部重编码）

```bash
# 由 JSON 生成 filter_complex（伪代码，实际用 python 拼）
# 每段：atrim + asetpts + 短淡入淡出
# 这条路径里 asetpts=PTS-STARTPTS 已把时间戳归零，不再需要 -avoid_negative_ts
ffmpeg -i work/song.wav -filter_complex "\
[0:a]asplit=4[s0][s1][s2][s3];\
[s0]atrim=start=0.33:end=13.13,asetpts=PTS-STARTPTS,afade=t=in:st=0:d=0.02,afade=t=out:st=12.7:d=0.1[a0];\
[s1]atrim=start=13.13:end=37.53,asetpts=PTS-STARTPTS[a1];\
[s2]atrim=start=37.53:end=51.53,asetpts=PTS-STARTPTS[a2];\
[s3]atrim=start=51.53:end=64.34,asetpts=PTS-STARTPTS[a3]" \
  -map "[a0]" -c:a pcm_s24le out/seg0.wav \
  -map "[a1]" -c:a pcm_s24le out/seg1.wav \
  -map "[a2]" -c:a pcm_s24le out/seg2.wav \
  -map "[a3]" -c:a pcm_s24le out/seg3.wav
```

### 步骤 8｜验收（agent 必做的 4 个自检）

```bash
# ① 段长是否等于契约里的 samples 差（采样级）
ffprobe -v error -show_entries stream=nb_frames -of csv=p=0 out/seg0.wav

# ② 有没有静音段/削波/直流
ffmpeg -hide_banner -i out/seg0.wav -af "astats=metadata=1:reset=0,silencedetect=n=-50dB:d=0.5" -f null - 2>&1 | grep -E "silence_|Peak level|DC offset"

# ③ 真峰值（-1 dBTP 是安全线）
ffmpeg -hide_banner -i out/seg0.wav -af "loudnorm=print_format=json" -f null - 2>&1 | tail -20

# ④ 人声残留自检：对 instrumental 段算「人声频段能量占比」的突变
#    （简化版：中频 300-3k 的 RMS 在段内是否与段首差异过大 → 提示有鬼影人声）
```

**第 ④ 条值得单独说**：没有现成的「人声残留检测器」，但可以用一个廉价代理指标——**取 instrumental 的 300–3 kHz 频段能量包络，找「有节奏起伏的窄峰」**（人声的基频/共振峰在该频段有强周期性，纯乐器通常更平）。这不是可靠 detector，但**能当报警器**：对 20 段跑一遍，能量起伏异常的那几段人工听一下。

---

## 8. 未查证清单（**不要当事实用**）

| # | 事项 | 状态 | 为什么没查证 / 下一步怎么查 |
|---|---|---|---|
| 1 | **demucs 在 RTX 2060 6 GB 上的实际耗时与显存峰值** | ❓ | 本机未装、不许装。README 只给「≥3 GB / 默认 ~7 GB」的通用门槛。**落地第一件事就是跑一次 `--segment 6` 并 `nvidia-smi` 看峰值** |
| 2 | **demucs 在本机 i7-1165G7 上的 CPU RTF** | ❓ | 官方 1.5×、5950X 实测 2.6×，两者已矛盾；本机更弱，**不猜**。按 3–5× 排预算 |
| 3 | **`audio-separator` 各模型的权重许可逐项表** | ⚠️ | README 只说「用 UVR 模型要署名前 UVR」，**没有逐模型 license 清单**。生产前必须自己建表 |
| 4 | **allin1 在 Python 3.12 + numpy 2.x + demucs 4.1.0 下能否 import** | ❓ | 2023 年代码 + 未钉依赖，**高概率报错**。本文给的「py3.10 + torch2.2 + numpy<2」组合**未验证** |
| 5 | **NATTEN 是否有对应 torch 2.2 / cu121 的 Linux wheel** | ❓ | README 让去 shi-labs.com 手选，本轮没抓 wheel 列表 |
| 6 | **SongFormer 在本机 6 GB 卡上的显存占用** | ❓ | README 只说「单 GPU 可跑」，未给显存下限 |
| 7 | **`beat_this` 的 CPU 耗时与 F1 具体数字** | ❓ | 摘要只说「超越 SOTA」，具体数字在论文表 2；本轮没下 PDF。CPU 时间无官方数据 |
| 8 | **MVSEP 单任务的实际排队/处理时长** | ❓ | 文档只说 status 机（waiting→processing→done），**没有 SLA/预计时间** |
| 9 | **MVSEP 的 12.48 / 13.92 dB 是在什么测试集上算的** | ⚠️ | 文档只写「SDR Vocals 12.48」，**未写数据集**。不能与 MUSDB 的 9.80 直接比较 |
| 10 | **LALAL.AI API v1 的端点名与返回体** | ❓ | 官网说 OpenAPI spec「available here」，本轮没抓到（链接是 JS 渲染） |
| 11 | **AudioShake 的价格** | ❓ | `/pricing` `/plans` 全 404，只有 Contact Sales |
| 12 | **`music-x-lab` 站点** | ❓ | `music-x-lab.github.io` 返回 **404，已下线**。别再引用它 |
| 13 | **`kuielab/mdx-net-submission` 仓库状态** | ❓ | raw README 返回 404；GitHub API 本轮被限流（`rate limit exceeded`），无法确认是改名还是删除 |
| 14 | **`sox trim` 在本机的实测精度** | ❓ | **sox 未安装**。`trim start duration` 的语义来自 man page，没跑过 |
| 15 | **`soundfile` 按帧读写的实测** | ❓ | `.venv` 里**没有 soundfile**（只有 numpy/pedalboard/mido） |
| 16 | **`madmom` git 版在 numpy 2.x 下能否编译** | ❓ | setup.py 只写 `numpy>=1.13.4`，Cython 扩展对 numpy 2 的 ABI 兼容**未验证** |
| 17 | **`chord-extractor` 里 Chordino 二进制在 x86_64 之外的可用性** | ⚠️ | README 说自带「Linux 64-bit」二进制，其它平台要 `VAMP_PATH` 指到自编译版 |
| 18 | **`-avoid_negative_ts` 在带 edit list 的 mp4/m4a 上的实际效果** | ❓ | 本机无此类样本。重编码路径上加不加结果**完全一致**（已实测）；真正起作用的流拷贝场景没复现 |

---

## 9. 一句话总结

**分离**：2026 年质量上限在 BS-RoFormer（MUSDB 9.80 dB / 集成口径 12.48 dB），但**工程上限在 demucs**（MIT、一条 pip、全离线、上游虽归档但 PyPI 还在更）。**6 GB 卡上 demucs 默认参数不够用，`--segment 6` 是必写项。**

**结构**：**`beat_this`（MIT 含权重、pip 一行、downbeat 直出）负责小节网格，`allin1`（一个 JSON 给全五样）负责段落和标签**——这两个组合起来，就是今天 agent 能稳定拿到的「小节 + 段落」的最好结果。`SongFormer` 更强但没 pip 包，`msaf` 只有 A/B/C，`madmom` 的模型禁商用。

**切割**：**`ffmpeg` 重编码是唯一能到采样精确的方式**（实测 `-c copy` 在 mp3 上短 19 ms），一次解码切 N 段用 `asplit`+`atrim`，段长用采样号表达。

**最大的坑不是工具不会用，是三个「边界」**：**段落边界不是小节边界**（要 snap，容差半拍）、**人声分离不是减法**（SIR 18 dB 也有鬼影，且 `rescale` 偷偷改音量）、**BPM 不是常量**（只信 downbeats 数组，不信 bpm 标量）。这三个都不是「换更好的模型」能解决的，只能靠契约里带上 `raw_start`/`snapped`/`warnings` 把它显式传下去。
