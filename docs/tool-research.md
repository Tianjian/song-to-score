# 附：Linux/Ubuntu「Agent 友好」音乐工具调研（完整报告）

> 这是项目的背景调研，回答「哪些工具能被 agent 无人值守驱动」。
> 案例实践见根目录 `README.md` 与 `docs/ANALYSIS-LOG.md`。


> 调研时间：2026-12 ｜ 基准环境：Ubuntu 24.04.5 LTS (noble)、i7-1165G7、RTX 2060 6 GB、PipeWire 1.0.5
> 视角：**不是「人用起来爽不爽」，而是「一个 coding agent 能不能不开 GUI、不点鼠标、只用命令/API，把输入变成成品音频，并且可复现」**。
> 证据分级：✅ 本机实测 ｜ 📄 官方文档/源码核对 ｜ ⚠️ 第三方来源 ｜ ❓ 未查证（本报告不猜、不补）

---

## 0. 先看结论

1. **「Agent 友好」和「功能强大」在音频领域是两套排序。** 评分 5 分的全是命令行工具和纯文本语言（`ffmpeg`/`sox`/`loudnorm`/LilyPond/`fluidsynth`/Csound/pedalboard），而功能很强的 DAW（Bitwig、Renoise、Qtractor、Audacity）恰恰是 1–2 分——它们的最后一步导出锁死在 GUI 里。
2. **能「一条命令渲染整张工程并退出、返回退出码」的 DAW，全 Linux 生态只有两个：REAPER 和 LMMS**（Ardour 要靠独立辅助二进制，且官方文档里根本没有 `--no-gui`）。
3. **云端市场在 2026 年被「有没有官方 REST API」劈成两半**：ElevenLabs / Stable Audio / Lyria / Mureka / LANDR 可无人值守；**Suno、Udio、AIVA、BandLab 没有可用 API**，只能靠 Playwright 抓网页——脆弱、违约、随时断供。
4. **成本反直觉**：生成已经很便宜（$0.08–0.5/首），**母带常常比生成贵 5–30 倍**（LANDR $2.50/轨）。做 100 首：生成 $8，母带 $250。
5. **本机已跑通一条 4 秒出 40 秒成品的全自动链路**（无 root、无 GUI、无声卡）：`Python 合成 → fluidsynth 真实音源渲染 → ffmpeg 响度归一 → sox 剪辑`，见 §7 与 `demo/`。
6. **传统合成器 × AI API 的组合方案另成一册**：[`hybrid-plan.md`](../hybrid-plan.md)。核心是「AI 出人声/动机，音色与混音全本地」，每首成本可压到 **$0.08–0.68**；且 `pedalboard 0.9` 能离线驱动任意 VST3 合成器，Surge XT 的 patch 还是可生成的 XML。
7. **音频二创工具链另成一册**：[`toolchain.md`](../toolchain.md)。获取 → 人声/伴奏分离 → 段落识别 → 切割 → 重新编配，本机跑通 4 分钟 CC-BY 歌曲全链路：分离 1m56s，分析+切割+重配+母带 **14 s**，成本 $0。

---

## 1. 怎么给「Agent 友好」打分

六个维度，各 0–1 分，合成 1–5 分（附录三份报告沿用同一口径）：

| 维度 | 问的问题 | 5 分的模样 |
|---|---|---|
| **H 无头** | 没有 GUI、没有 X、没有 `/dev/snd`，能跑完吗？ | 进程跑完就退出，不依赖窗口/焦点/声卡 |
| **I 接口** | 有没有参数化的 CLI / Python / REST / OSC？ | `--flag` 覆盖所有关键参数，或文档齐全的 JSON API |
| **R 可复现** | 输入相同，输出逐字节相同吗？工程文件能 diff 吗？ | 文本工程（`.rpp`/`.csd`/`.ly`）+ 固定种子 → 同 hash |
| **F 反馈** | 失败怎么知道？能给机器读的结构化结果吗？ | 退出码 + stderr + `--json`/`--score-meta`/webhook |
| **D 安装** | 一条命令装得上吗？ | `apt install` / 独立 wheel / 单文件二进制 |
| **C 成本** | 许可与调用费 | GPL/MIT 且免费，或按量计费可预估 |

> 关键在 **H**。音频软件行业的历史包袱是「实时音频」：缓冲、时钟、声卡独占。凡是要「先开引擎再实时出声」的设计（SuperCollider 实时模式、VCV Rack、TidalCycles、Sonic Pi），对 agent 都只能算半自动——**必须找它的离线/文件渲染模式**（SuperCollider 的 NRT `-N`、Pure Data 的 `-batch`、FluidSynth 的 `-F`、Csound 的 `-o`）。

---

## 2. 全景图：四层工具箱

```
L4  生成模型   云端 API（ElevenLabs/Stable Audio/Lyria/Mureka/LANDR）
               本地 AI（MusicGen / ACE-Step / RAVE / Magenta，需 GPU）
                    ↑ 出素材 / 出草稿
L3  编曲宿主   REAPER（-renderproject）· Ardour（Lua + 无头二进制）· LMMS（lmms render）
                    ↑ 编排 / 混音 / 精修
L2  合成引擎   Csound · SuperCollider(NRT) · ChucK · Pure Data(-batch) · FAUST
               FluidSynth(SF2) · sfizz(SFZ) · Surge XT(LV2) · pedalboard · DawDreamer
                    ↑ 发声
L1  乐谱/记谱   LilyPond（纯文本）· MuseScore 4（CLI 批转）· music21 / Abjad（Python）
                    ↑ 结构化音符
L0  原子层     ffmpeg · sox · rubberband · loudnorm · audiowaveform · flac/lame
                    ↑ 剪辑 / 转码 / 归一 / 质检
```

**给 agent 的直觉**：越往下越可编程、越幂等；越往上越"像人"。真正稳定的流水线是 **L0 + 其中一个 L1/L2 引擎**，L3 只在需要多轨混音/插件链时引入，L4 负责素材而不是成品。

---

## 3. 主清单（精选 27 行，含对照组）

评分为 agent 友好度（5 = 可完全无人值守）。每行的深度分析见 `research/` 三份附录。

| # | 工具 | 层 | 许可/价格 | 关键 agent 接口 | 无头 | 分 |
|---|---|---|---|---|---|---|
| 1 | **ffmpeg** | L0 | LGPL/GPL | `-af loudnorm/ebur128/rubberband`、`-filter_complex amix`、`showwavespic` | ✅ | **5** |
| 2 | **sox** | L0 | GPL | `sox in out trim/fade/tempo/pitch/gain/reverb norm`、`soxi`、`-n synth` | ✅ | **5** |
| 3 | **rubberband-cli** | L0 | GPL | `rubberband -t 1.05 -p 2 in out` | ✅ | **5** |
| 4 | **audiowaveform** | L0 | GPL (BBC) | `-i x.wav -o x.json -b 8`（波形数据）/ `-o x.png` | ✅ | **5** |
| 5 | **LilyPond** | L1 | GPL | `lilypond -o out --pdf\|--png x.ly`、`-dwarning-as-error` | ✅ | **5** |
| 6 | **MuseScore 4** | L1 | GPL | `mscore -o out.pdf in.mscz`、`-j job.json`、`--score-meta` | ✅（需 X） | **5** |
| 7 | **music21 / Abjad** | L1 | BSD | Python 对象树 → MusicXML/LilyPond | ✅ | **5** |
| 8 | **Csound 6.18** | L2 | LGPL | `csound -o out.wav x.csd`（`.csd` 是文本） | ✅ | **5** |
| 9 | **FluidSynth 2.3** | L2 | LGPL | `fluidsynth -ni -F out.wav -r 44100 x.sf2 x.mid` | ✅ | **5** |
| 10 | **sfizz_render** | L2 | BSD | `sfizz_render --sfz x.sfz --midi in.mid --wav out.wav` | ✅ | **5** |
| 11 | **pedalboard** (Spotify) | L2 | GPL | Python 效果链（Reverb/Compressor/Limiter），确定性 DSP | ✅ | **5** |
| 12 | **DawDreamer** | L2 | GPL | Python 驱动 JUCE，可渲染 VST3/LV2、可内联 Faust | ✅ | **4** |
| 13 | **SuperCollider** | L2 | GPL | `sclang x.scd`；**NRT** `-N` 离线渲染；OSC 控制 | ⚠️ 需 NRT | **4** |
| 14 | **ChucK** | L2 | GPL | `chuck --silent x.ck` + `WvOut` | ✅ | **4** |
| 15 | **Pure Data** | L2 | BSD | `pd -batch -nogui` + `writesf~`（注意 `-nogui` 仍开声卡） | ✅ 仅 `-batch` | **3** |
| 16 | **FAUST** | L2 | LGPL | `.dsp` 文本 → `faust2*` 工具链 / LV2 | ✅ | **4** |
| 17 | **REAPER 7.86** | L3 | $60/$225 | `reaper -renderproject x.rpp`、`-batchconvert`、ReaScript | ✅ 需 xvfb | **4** |
| 18 | **Ardour 8/9** | L3 | GPL | `ardour8-export`、`ardour8-lua`、`luasession`、Lua API | ✅ Dummy 后端 | **4** |
| 19 | **LMMS 1.2.2** | L3 | GPL | `lmms render x.mmpz -o out.wav`、`lmms dump` | ✅ | **4** |
| 20 | **Renoise / Zrythm / Qtractor / Audacity** | L3 | — | Lua API 很强 / YAML 工程 / 管道插件 | ❌ 导出锁 GUI | **2** |
| 21 | **ElevenLabs Music** | L4 | $0.15/min | `POST /v1/music`（同步返回音频） | ✅ | **5** |
| 22 | **Stable Audio 3.0** | L4 | $0.08/次（≤380 s） | `POST /v2beta/.../text-to-audio` → 轮询 | ✅ | **5** |
| 23 | **Lyria 3**（Gemini/Vertex） | L4 | $0.04 / $0.08 | preview 模型，带 SynthID | ✅ | **4** |
| 24 | **Mureka V9.5** | L4 | $0.5/首（¥3） | Bearer + 异步任务查询 | ✅ | **4** |
| 25 | **LANDR**（母带） | L4 | $2.50/轨起 | `POST /v1/master/single` → status → download + webhook | ✅ | **5** |
| 26 | **Loudly** | L4 | 商务 | REST **+ 官方托管 MCP** `mcp.loudly.com` | ✅ | **5** |
| 27 | **Suno / Udio / AIVA / BandLab** | L4 | 订阅 | 无可用 API，只能 Playwright 抓网页 | ❌ | **1** |

---

## 4. 六个流传很广、但会坑死 agent 的说法

| 说法 | 事实 | 影响 |
|---|---|---|
| "`ardour --no-gui` 可以无头导出" | ❌ 不存在。上游 `opts.cc` 的 `-A` 是"打印菜单动作名"，`-N` 建完工程停在 GUI。真无头是独立二进制：`ardour8-export`、`ardour8-lua`、`luasession` | 按网上教程写脚本必然卡住/等输入 |
| "`surge-xt-cli` 能渲染 wav" | ❌ 源码自述是 *Command Line **player***，只有 `--audio-interface/--midi-input`，无 `-o` | 它要开声卡实时播，容器里直接失败 |
| "`rack --headless` 能离线出音频" | ⚠️ `-h` 只是"无窗口跑 autosave 的 patch 并实时出声"，出文件靠 Recorder 录制 | 时长依赖实时时钟，不可复现 |
| "`pd -nogui` 就是无头" | ⚠️ 仍会打开音频设备；真正离线是 `-batch`（源码注释：run off-line as a batch process），且只能用 `writesf~` 出文件 | 服务器上没声卡就报错 |
| "MusicGen 用 Replicate 调就行，能商用" | ❌ 权重 **CC-BY-NC-4.0**，托管方改变不了；且 HuggingFace Inference Providers **不托管** MusicGen（`inferenceProviderMapping` 为空） | 商用交付有法律风险 |
| "Suno 有 API" | ❌ 2026-07 才开"合作方意向表"，无自助 API、无定价、无 SLA；第三方转售（kie.ai 等）已对中国大陆 IP 停服 | 把它放进无人值守流水线 = 定时炸弹 |

同类提醒：**Zrythm 2.0 删掉了 Guile 脚本**；**Bitwig 无 CLI、工程格式私有**；**Audacity 的 `mod-script-pipe` 需要 GUI 存活且窗口有焦点**——都不是流水线组件。

---

## 5. 四套推荐方案（按需求选一条）

> 传统合成器与 AI API 的**组合玩法**单独成篇：[`hybrid-plan.md`](../hybrid-plan.md)（四种组合模式、SongPlan 契约、$0.08–1.13/首 的成本对照）。

### 方案 A｜全本地 · 零 API 费 · 可复现（首选起步）

**适合**：BGM、游戏/视频配乐、批量变体、需要进 git 的可复现产物。

```
Python(numpy 合成 + pedalboard 母带) → fluidsynth(SF2 真实音色) → ffmpeg(loudnorm -14 LUFS) → sox(剪辑) → manifest.json
```

- **成本**：0 元。依赖：`pip install numpy soundfile pedalboard mido` + `apt install fluidsynth fluid-soundfont-gm sox ffmpeg`
- **实测**：40 秒成品全链路 **4.0 秒**（见 §7）
- **优点**：完全离线、无账号、无版权风险、产物可逐字节复现（固定 seed）
- **缺点**：音色"合成器味"，人声不可能；复杂编曲要自己写生成器

### 方案 B｜本地 DAW 精修（要"像人做的"）

**适合**：需要多轨、插件链、真实混音的作品；愿意付 $60 换工程质量。

```
agent 生成 song.rpp（纯文本）→ xvfb-run reaper -cfgfile ci.ini -ignoreerrors -renderproject song.rpp → ffmpeg 质检/归一
```

- **为什么是 REAPER**：唯一"进程起来→渲完→退出→返回码"的 DAW；`.rpp` 是纯文本 token 树，agent 可直接写/改，可进 git、可 code review；ReaScript（Lua/Python/EEL2）覆盖 API 级操作。若不接受商业许可，换 Ardour（`ardour8-export` + `luasession` + Dummy 后端，GPL）。
- **注意**：Linux 版仍需 X（`xvfb-run`）；渲染参数必须预置在工程里。
- **成本**：REAPER $60 折扣 / $225 商业（60 天试用）。

### 方案 C｜云端 API 无人值守（要人声/要快）

**适合**：批量商用配乐、有版权合规要求、不想养 GPU。

| 组合 | 链路 | 100 首（3 min）成本 | 风险 |
|---|---|---|---|
| **商用最稳** | ElevenLabs Music（`POST /v1/music` 同步）→ LANDR 母带 | 生成 $45 + 母带 $250 ≈ **$295** | 母带占 85% 成本；并发仅 2，批量要排队 |
| **量大最省** | Stable Audio 3.0（$0.08/次，**与时长无关**）→ 抽样母带 | $8 + $50 ≈ **$58** | 人声弱，当器乐/BGM 用；`duration` 上限 380 s |
| **中文人声** | Mureka V9.5（¥3/首 / $0.5/首，双区域）→ LANDR | ≈ **$300** | 官方文档站反爬，集成前人工确认参数 |

**通用工程要求**：抽象一层 `MusicProvider`（`submit → job_id → poll → fetch`），把同步（ElevenLabs）和异步（Stability/Mureka/LANDR）统一；提交带幂等键；生成前先算预估成本并设月度上限；**绝不重试"已受理"的请求**（会重复扣费）。

### 方案 D｜纯记谱/排版（要总谱、要印刷品）

`LilyPond`（文本 → PDF/SVG/MIDI，`-dwarning-as-error` 给出干净 CI 语义）或 `MuseScore 4 -j job.json`（一把梭转 pdf/mp3/musicxml，`--score-meta` 给结构化反馈）。LLM 生成 `.ly` 的可靠度远高于生成任何 GUI 工程。

---

## 6. 落地骨架

### 6.1 统一的 Provider 接口（Python，伪代码但可直接实现）

```python
class MusicProvider(Protocol):
    def submit(self, plan: dict, idem_key: str) -> str: ...   # -> job_id
    def poll(self, job_id: str) -> dict: ...                  # -> {state, url, error}
    def fetch(self, url: str, path: Path) -> Path: ...

# 规则：
# 1) 每次调用前 estimate_cost(plan) 落日志，超预算抛异常
# 2) 幂等键落库，重试只重试"提交失败"，不重试"已受理"
# 3) 产物元数据写 provider/model/授权条款版本/C2PA|SynthID 标记
```

### 6.2 每个产物必过的质检（ffmpeg 一行搞定）

```bash
# 静音/爆音/直流/真峰值
ffmpeg -hide_banner -i out.wav -af "silencedetect=noise=-50dB:d=0.5,ebur128=peak=true" -f null - 2> qc.log
ffmpeg -i out.wav -af loudnorm=I=-14:TP=-1.5:LRA=11:print_format=json -f null - 2>&1 | tail -12
# 波形图给人看
ffmpeg -y -i out.wav -filter_complex "showwavespic=s=1200x240:colors=#4aa3ff" -frames:v 1 qc.png
```

### 6.3 幂等的 5 个隐形杀手

随机种子（ChucK/SC/numpy/torch 都要显式固定）· 实时时钟（凡是"实时推进"的引擎，产物长度随机器负载漂移）· 浮点/版本（Csound、FAUST、torch 版本一变结果就变）· 外部采样库（`.sf2`/SFZ 换文件音色全变，要 pin hash）· 响度（不做归一化，两段拼接音量对不上，固定 `-16/-14 LUFS`）。

---

## 7. 本机实测记录（本次真正跑过的）

| 项 | 结果 |
|---|---|
| 环境 | Ubuntu 24.04.5 / Python 3.12.3 / ffmpeg 6.1.1 预装；**sudo 需要密码 → 未装任何系统包** |
| 绕过 root 的办法 | `apt-get download sox libsox3 fluid-soundfont-gm fluidsynth libinstpatch…` + `dpkg-deb -x` 到本地前缀，`LD_LIBRARY_PATH` 指过去即可运行（sox 14.4.2、fluidsynth 2.3.4、csound 6.18.1 全部跑通）。**注意：这些都未写入系统**，`/usr/bin` 里没有，demo 脚本一律走 `demo/localroot/usr/bin` + `LD_LIBRARY_PATH` |
| Python 合成 | 16 小节 Am-F-C-G、96 BPM、40.0 s，**2.0 s** 墙钟；产出 wav + mp3 + mid + 4 条分轨 |
| MIDI → 真实音源 | 609 字节 `.mid` → fluidsynth + FluidR3_GM.sf2 → 42.7 s 立体声 wav，**0.38 s** |
| Csound | 6.25 s 双振荡器 `.csd` 离线渲染 **0.011 s**，`0 errors in performance` |
| 响度 | `loudnorm` 实测输入 **I=-12.16 LUFS / TP=0.70**，归一后 -13.97 / -1.50 |
| sox 编辑 | `trim/fade/tempo/treble/bass` 全部成功；**注意 stderr 的 `clipped` 警告**——agent 必须解析 stderr 而不只看退出码 |
| 全链路 | `demo/pipeline.sh`：合成→GM 渲染→loudnorm→mp3→剪辑→manifest.json，**4.0 s** |
| 组合链路（合成器半边） | `demo/hybrid_pipeline.sh`：32 小节/5 轨/76.8 s，plan→5 条 MIDI→SF2 渲染→stem→混音→质检，**4.6 s**，−14.22 LUFS / TP −0.80；PCM_24 两次运行逐字节相同 |
| 二创链路（真实歌曲） | ccMixter「Persephone」(CC-BY, 238 s)：demucs 4 轨 **1m56s**（CPU 8 核）→ 结构分析 **10.3 s** → 切 7 段 → 重配 27 小节 **3.5 s** → 交付 **−14.22 LUFS / TP −1.44**；复用 stems 时端到端 **14.5 s** |

复现：`cd demo && ./pipeline.sh`（产物在 `demo/out/pipeline/`）。

---

## 8. 选型决策树

```
要人声 / 要"像发行级成品"？
├─ 是 → 有预算 & 要合规：ElevenLabs → LANDR（$295/100 首）
│        中文人声：Mureka → LANDR
│        ❌ 不要：Suno/Udio 网页自动化、MusicGen（CC-BY-NC）
└─ 否 → 要多轨混音/插件链？
      ├─ 是 → REAPER（-renderproject，$60）／ Ardour（GPL，ardour*-export）
      └─ 否 → 要"代码即音乐"、可复现、进 git？
            ├─ 是 → Csound（.csd）或 numpy+pedalboard（Python）
            └─ 否 → 只是剪辑/转码/归一 → ffmpeg + sox 一组命令
要总谱/印刷 → LilyPond（文本）/ MuseScore 4（-o / -j）
```

---

## 9. 可直接粘给 agent 的约束清单

1. 优先选**文件渲染**模式，永远不要依赖实时出声（`fluidsynth -F`、`csound -o`、SC `-N`、PD `-batch`、`reaper -renderproject`）。
2. 每步都用 `set -euo pipefail`；**同时检查退出码和 stderr**（sox 会带 warning 正常退出）。
3. 所有随机源显式固定种子；所有采样库/模型版本 pin 住并记 hash。
4. 输出统一 **48 kHz / 24-bit**，交付前 `loudnorm` 到 -14 LUFS（流媒体）或 -16 LUFS（播客）。
5. 长任务（云端生成 30 s–3 min）用轮询 + 幂等键，**不要重试已受理的请求**。
6. 生成类 API 前先估成本并设月度上限；母带通常是最大开销项。
7. 资产元数据记录：provider / model / 生成时间 / 授权版本 / C2PA 或 SynthID 标记。
8. 禁用清单写进 provider 注册表：`meta/musicgen`（CC-BY-NC）、Suno/Udio/BandLab 浏览器路径。

---

## 10. 附录

| 文件 | 内容 |
|---|---|
| [`hybrid-plan.md`](../hybrid-plan.md) | **组合方案**：传统合成器 × AI 创作 API。四种模式、SongPlan 契约、VST3 离线宿主、对齐 5 步、成本表 |
| [`toolchain.md`](../toolchain.md) | **音频二创流水线**：获取 → 分离 → 结构识别 → 切割 → 重新编配，含四份交接契约与三条端到端配方 |
| [`research/linux-daw.md`](../research/linux-daw.md) | DAW/编辑/记谱 16 个工具深度评测：Ardour 无头二进制的真实用法、REAPER CLI 全参数、LMMS 容器坑、MuseScore/LilyPond 批处理 |
| [`research/prog-synth.md`](../research/prog-synth.md) | 可编程合成引擎：Csound/SuperCollider/ChucK/PD/FAUST/FluidSynth/sfizz/pedalboard/DawDreamer + 本地 AI 显存门槛 + 三套完整命令序列 |
| [`research/web-saas.md`](../research/web-saas.md) | 35 个网页 SaaS 与云 API：端点、计费、商用授权、限流、MCP 支持；含 2026 价格表与三个最稳组合 |
| [`research/ai-bridge.md`](../research/ai-bridge.md) | AI 产物 → 可编辑素材的「桥」：分轨 / 转 MIDI / 和弦 BPM / 结构反解，三条链路与崩点清单 |
| [`research/synth-offline.md`](../research/synth-offline.md) | 传统合成器离线渲染：Surge `.fxp` 逐字节结构、pedalboard 驱动 VST3、h2cli、18 行配方表 |
| [`research/acquire.md`](../research/acquire.md) | 音频获取：合法源（Jamendo/IA/Wikimedia/ccMixter）、yt-dlp 现状与风险、beets 入库、ffmpeg 实测坑 |
| [`research/separate-structure.md`](../research/separate-structure.md) | 分离/结构/切割：demucs vs BS-RoFormer vs MVSEP、beat_this + allin1、切割精度实测 |
| [`research/reorchestrate.md`](../research/reorchestrate.md) | 转谱/重配：basic-pitch 三大坑、MuseScore CLI、音色库许可、R1–R5 配方 |
| [`demo/make_music.py`](../demo/make_music.py) | 纯 Python 40 秒配乐生成器（和弦/贝斯/琶音/鼓 + 母带链），输出 wav/mp3/mid/分轨 |
| [`demo/pipeline.sh`](../demo/pipeline.sh) | 端到端流水线脚本（合成→GM 渲染→归一→剪辑→清单） |
| [`demo/hybrid_render.py`](../demo/hybrid_render.py) | SongPlan JSON → 每轨 MIDI → SoundFont 渲染 → stem → 混音（5 轨 / 76.8 s / 4.6 s） |
| [`demo/hybrid_pipeline.sh`](../demo/hybrid_pipeline.sh) | 组合方案端到端：渲染 + 质检（LUFS/TP/静音/波形）+ 交付编码 |
| [`demo/remix_pipeline.sh`](../demo/remix_pipeline.sh) | 二创端到端：转码 → demucs 分离 → 结构 → 切割 → 重配 → 母带 |
| [`demo/mp4_to_mp3.sh`](../demo/mp4_to_mp3.sh) | mp4/mkv/webm → mp3/wav：批量、多音轨、无音轨检测、元数据保留 |
| [`demo/analyze_structure.py`](../demo/analyze_structure.py) | 轻量结构分析（bpm/beats/小节/段落/和弦），输出机器可读 JSON |
| [`demo/cut_sections.py`](../demo/cut_sections.py) / [`rearrange.py`](../demo/rearrange.py) | 按段切割 + 重新编配（改 program / 混原鼓） |

---

### 一句话总结

**要无人值守，就别碰 GUI；要可复现，就别碰实时。** 本地用 `Csound` 或 `numpy+pedalboard` 打底、`ffmpeg/sox` 收尾、`REAPER` 做精修；云端用 `ElevenLabs / Stable Audio / Mureka` 生成、`LANDR` 母带。Suno 那类"只能抓网页"的产品，留给人在环。
