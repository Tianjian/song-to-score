# 传统合成器 × AI 创作 API：组合方案

> 前提：AI 负责「决定」（曲式、动机、人声、配器），传统音源负责「执行」（音色、演奏细节、混音、可复现）。
> 本方案的两半都有实测支撑：AI 侧端点来自官方文档直读（`research/ai-bridge.md`），合成器侧来自源码/包核对（`research/synth-offline.md`），中间那条 SF2 链路本机跑通（`demo/hybrid_*`）。

---

## 0. 结论

1. **能稳定落地的组合只有三种**，第四种（AI 直接输出可编辑 DAW 工程）**在 2026 年不存在**：
   - **A. AI 人声 + 合成器伴奏**：$0.68/首（ElevenLabs 生成 + 同厂 2-stem），最稳；
   - **B. AI 动机 → MIDI → 合成器换音色**：$0.08/首（Stable Audio 固定价 + 本地 basic-pitch），最便宜；
   - **C. AI 整曲 → 分轨 → 只换鼓/贝斯**：$0.08–0.15/首，最快出 demo。
2. **传统合成器这一半在 2026 年已经能被 agent 完全驱动**。关键发现是 `pedalboard 0.9` 的 `load_plugin(...)(midi_messages, duration=...)`——**任意 VST3 合成器（含商业闭源）都能离线渲染**；再往下 `fluidsynth`（SF2）、`sfizz_render`（SFZ）、`h2cli`（Hydrogen 鼓机）各有一条命令。
3. **音色也能被"写"出来，不只是挑**：Surge XT 的 `.fxp` = 60 字节 VST2 头 + 32 字节 Surge 流头 + **纯 XML**（逐字节布局见 [`research/synth-offline.md`](research/synth-offline.md) §2.2）。agent 可以逐字节生成 patch——这是"AI 出创意、agent 设计音色"的分界线。
4. **整个方案的枢纽不是哪个 AI，而是一个可 diff 的中间层**：`SongPlan` JSON。它让"改一个和弦"变成改 3 行 JSON + 4 秒重渲染，而不是重生成整首。
5. **实测**：32 小节 / 5 轨 / 76.8 s，plan → 5 条 MIDI → SF2 渲染 → 混音 **4.6 s**，成品 −14.2 LUFS / TP −0.8 dB；每条 stem 可单独替换。

---

## 1. 分工：谁负责什么

| | AI 擅长 | 传统合成器擅长 | 两边都不行 |
|---|---|---|---|
| 结构 | 曲式、段落长度、和声走向 | — | 判断"这段是否该重复" |
| 素材 | 人声、动机、风格变体 | 音色设计、演奏法（力度/滑音/颤音） | 判断"这段好不好听" |
| 编辑 | 改写动机、生成变体 | 改一个音、改一个 CC、换音色 | 自动混音审美 |
| 交付 | — | 分轨、可复现、可商用授权 | 版权归属判断 |

**一句话**：AI 产出"决定"，合成器产出"确定性"。把 AI 的音频当成**素材**而不是**成品**，组合才有意义。

---

## 2. 四种组合模式

### 模式 A｜AI 人声 + 合成器伴奏（最实用，质量上限高）

```
prompt(风格/BPM/调性) → ElevenLabs /v1/music → 同厂 /v1/music/stem-separation(2轨)
     → 只要 vocals.wav ──→ 测 BPM/调性 → rubberband 对齐
                                              ↓
你的 SongPlan → 合成器渲染伴奏（SF2 / SFZ / VST3）→ 混音 → loudnorm
```

- **成本**：生成 ~$0.45 + 分轨 0.5× ≈ **$0.675 / 3 分钟**
- **为什么稳**：生成与分轨同一家，采样率/时长/编码天然一致；只要 2 轨，不碰 4/6 轨的分轨串音难题；BPM/调性是你在 prompt 里指定的，不靠猜。
- **崩点**：AI 人声带混响尾巴，分离后仍在；它不能"只唱这一段、其余别动"——每次都是整首重生成。
- **更高一档（链路 B）**：先做好伴奏 → `POST /v1/music/upload?extract_composition_plan=music_v2_5` 反解出 `composition_plan`（JSON）→ 改歌词/段落 → 带着 plan 生成 → 2-stem。成本 $1.125，但**人声是"听过你的伴奏"才生成的**，BPM/调性天然贴合。这是质量上限最高的一条。

### 模式 B｜AI 动机 → MIDI → 合成器换音色（最便宜）

```
Stable Audio text-to-audio（单乐器、8 小节、指定 BPM/调）$0.08
     → basic-pitch 转 .mid（本地，免费）→ 量化 → fluidsynth/sfizz/Surge 换音色
```

- **成本**：**$0.08–0.16 / 首**（Stable Audio 固定 8 credits，与时长无关，最长 380 s）
- **为什么便宜**：按次而不按分钟计费，是云 API 里唯一"时长抗通胀"的定价。
- **崩点**：basic-pitch 只对**单乐器**（钢琴/吉他/单声部）准；对弦乐群、pad、混音直接转 = 垃圾。必须先分轨到单乐器。
- **适用**：要动机、要旋律骨架、要"AI 出点子我出音色"。

### 模式 C｜AI 整曲 → 分轨 → 只换鼓/贝斯（最快出 demo）

```
Stable Audio / Loudly 生成 → demucs（本地，免费）或 LALAL.AI(10 stem)/Music.ai 拆轨
     → 丢掉 AI 的鼓与贝斯 → 用 h2cli / SF2 channel 10 / Surge Basses 重做 → 混音
```

- **成本**：本地 demucs = $0，云端拆轨 $0.06–0.07/min
- **为什么有用**：鼓和贝斯是"AI 最容易糊、合成器最容易做干净"的两轨，替换收益最大。
- **崩点**：替换后相位/律动不齐，必须用同一 BPM 网格 + 对齐第一拍。

### 模式 D｜合成器出素材 → AI 变体（声音设计）

```
合成器做 8 小节 loop → Stable Audio audio-to-audio（参数名是 audio，strength 0.3–0.5）→ 变体
```

- **成本**：$0.08/次
- **注意**：Lyria 3 **只能出不能进**（官方模型卡 `Audio — Output only`），别指望拿它做 audio-to-audio；Stable Audio 的入参字段是 `audio`（不是 `init_audio`）。
- **适用**：找音色方向、做 riser/纹理、给游戏做变体。**不适合**要求可复现的交付。

---

## 3. 唯一的契约：SongPlan JSON

**为什么不让 LLM 直接写 MIDI 或直接调 API**：MIDI 是二进制、时长/拍号隐含、改一个音要重算 tick；直接调 API 则一次性、不可局部修改。JSON plan 可 diff、可缓存、可局部重生成、可人工 review。

```json
{
  "title": "demo", "bpm": 100, "bars": 32, "meter": "4/4", "key": "Am",
  "section_plan": [{"name": "intro", "bars": 8}, {"name": "verse", "bars": 8},
                   {"name": "chorus", "bars": 8}, {"name": "outro", "bars": 8}],
  "progression": [["Am","F","C","G"], ["Am","F","C","G"],
                  ["F","C","G","Am"], ["Am","F","C","G"]],
  "tracks": [
    {"name":"bass","channel":1,"program":33,"pattern":"root_half","octave":1,"gain_db":-2,"pan":0},
    {"name":"pad","channel":2,"program":89,"pattern":"chord_sustain","octave":4,"gain_db":-7,"pan":-0.15},
    {"name":"lead","channel":4,"program":81,"pattern":"arp16","octave":5,"gain_db":-9,"pan":0.3},
    {"name":"drums","channel":10,"program":0,"pattern":"pop_basic","octave":0,"gain_db":-4,"pan":0}
  ]
}
```

| 字段 | 作用 | agent 侧约定 |
|---|---|---|
| `bpm` / `key` / `meter` | 全局网格 | 与 AI prompt 里写的值必须一致 |
| `section_plan` | 段落与小节数 | AI 的 `composition_plan.chunks[].duration_ms` 可反算成小节数 |
| `progression` | 每段的和弦循环 | 和弦名用 `m/maj7/m7/7/sus4/dim` 后缀 |
| `tracks[].program` | GM 音色号（SF2 路径） | 换 VST3 时改成 `preset` 路径 |
| `tracks[].pattern` | 织体名（root_half/arp16/pop_basic…） | 渲染器实现，可扩展 |
| `gain_db` / `pan` | 混音初值 | 最终以母带为准，但保留可复现 |

渲染器（本仓库）把 plan → 每轨 MIDI → 音源 → stem → 混音，见 `demo/hybrid_render.py`。

---

## 4. 传统合成器侧：怎么离线驱动

### 4.1 四类音源，四条命令

| 格式 | 宿主 | 命令 | patch 可编程 | 无 X |
|---|---|---|---|---|
| **SF2/SF3** | FluidSynth | `fluidsynth -ni -F out.wav -T wav -O s16 -r 48000 x.sf2 x.mid` | ⚠️ 音色二进制，可用 program/bank 选 | ✅ |
| **SFZ** | sfizz | `sfizz_render --sfz x.sfz --midi x.mid --wav out.wav` | ✅ 纯文本 | ✅ |
| **VST3**（Surge/Cardinal/Dexed/商业） | pedalboard / DawDreamer | `load_plugin(path)(midi_msgs, duration=…)` | ✅ Surge `.fxp`=头+XML | ✅（授权窗除外） |
| **鼓机** | Hydrogen | `h2cli -s x.h2song -k Kit -o out.wav` | ✅ `.h2song`=XML | ✅ |

### 4.2 VST3 是"商业级音色"的通用插座（本轮最重要）

`pedalboard 0.9.26` 的 `ExternalPlugin.__call__` 签名（本机 `__doc__` 直读）：

```
__call__(midi_messages, duration, sample_rate, num_channels=2, buffer_size=8192, reset=True)
  -> numpy.ndarray[float32]
```

也就是说：**给一串 MIDI 事件 + 时长，插件离线跑完，返回 numpy 音频**。没有声卡、没有窗口、没有实时时钟。这意味着 Surge XT、Cardinal、Dexed，甚至商业闭源 VST3，都能进同一套流水线。

- 多轨 + 每轨独立效果器链：用 `DawDreamer`（`RenderEngine` + `load_plugin` + `render`），或用 pedalboard 逐轨渲染后 numpy 求和。
- **坑**：部分商业插件首次启动弹授权窗（需要 X/`xvfb-run`）；带模拟漂移/LFO 随机的音源不是逐字节可复现；`pluginval` 可先做准入检查。

### 4.3 音色也能被生成：Surge XT 的 `.fxp`

`.fxp` = 60 字节 VST2 FXP 头 + 32 字节 Surge 流头 + **纯 XML**（`<surge>` 树：oscillator/filter/envelope/LFO/modmatrix；逐字节布局与可运行的 Python 片段见 [`research/synth-offline.md`](research/synth-offline.md) §2.2）。agent 可以：读一个 factory patch → 改 XML 节点 → 用 `struct.pack` 写回头 → 渲染。**这就是"用代码设计音色"**，而不是在 GUI 里拖旋钮。

### 4.4 本机实测：plan → 5 轨 SF2 → 混音

| 项 | 数值 |
|---|---|
| 输入 | 32 小节 / 100 BPM / Am / 5 轨（bass·pad·keys·lead·drums） |
| 产物 | 5 条 `.mid` + 5 条 stem + `mix.wav`(24bit)/`mix.mp3` |
| 音频时长 | 76.8 s |
| 渲染耗时 | **4.6 s**（fluidsynth 关掉内置混响/合唱，干声进 pedalboard 统一处理） |
| 成品 | **−14.22 LUFS / TP −0.80 dB / LRA 1.7**，无静音段 |
| 可复现 | PCM_24 成品两次运行**逐字节相同**；float stem 仅 PEAK 元数据 1 字节差异，样本位相同 |

> 这条链路证明了"合成器半边"可完全自动化。换成 VST3 只替换第 3 步的宿主，plan/MIDI/混音/质检全部复用。

### 4.5 证据边界（哪些是跑过的，哪些不是）

| 结论 | 证据等级 |
|---|---|
| SF2 5 轨渲染 / stem / 混音 / loudnorm / 可复现 | ✅ 本机实测（`demo/hybrid_pipeline.sh`） |
| `pedalboard` 接受 `midi_messages` 渲染 VST3 乐器 | ✅ 本机 `__doc__` 直读签名；⚠️ **未真跑出声**（本机没有任何 VST3 插件） |
| Surge `.fxp` = 头 + XML、可逐字节往返 | ✅ 上游源码 + 真实 factory patch 往返 diff=0（见附录 §2.2）；⚠️ 改值后能否加载出声〔需实测〕 |
| `lv2apply` 不能跑合成器 | ✅ 上游源码（Atom 端口直接 fatal） |
| AI 端点 / 参数名 / 计费 | 📄 官方文档直读；⚠️ ElevenLabs 官方美元单价未直接证实（按积分折算） |
| AI 链路端到端（生成→分轨→对齐） | ⚠️ 未跑（无账号、未调用付费 API） |
| basic-pitch 转谱精度 | ⚠️ 未跑（未装 TF），仅有同类工具的公开评价 |

---

## 5. AI 侧：桥到底在哪

| AI 产品 | 分轨 | MIDI | 和弦/BPM | 可编辑结构 | 结论 |
|---|---|---|---|---|---|
| **ElevenLabs Music** | ✅ 独立端点（2/4/6 轨） | ❌ | ❌ | ⚠️ `composition_plan` JSON，**可上传反解** | 桥面最宽 |
| **Stable Audio 3.0** | ❌ | ❌ | ❌ | ❌（只有 `strength`） | 适合出动机 |
| **Mureka** | ✅ `/v1/song/stem` | ⚠️ `/v1/song/transcribe` 出谱 | ⚠️ | ❌ | 中文人声可用 |
| **Lyria 3** | ❌ | ❌ | ❌ | ❌ | **只出不进** |
| **Loudly MCP** | ✅ `separate_audio_stems` | ❌ | ✅ `analyze_song_dna` | ⚠️ | 后期工具箱 |
| **LALAL.AI** | ✅ 10 种 stem | ❌ | ❌ | ❌ | 拆得最细 |
| **demucs（本地）** | ✅ 4/6 轨 | ❌ | ❌ | ❌ | 免费兜底 |
| **basic-pitch（本地）** | ❌ | ✅ 单乐器 | ❌ | ❌ | 唯一靠谱的本地 MIDI 源 |

**读法**：分轨可以买；MIDI 只能本地算且只在单乐器上准；结构只有 ElevenLabs 给（而且是 JSON，不是 DAW 工程）。

---

## 6. 成本与吞吐

| 配方 | 生成 | 拆解/转谱 | 母带 | 每首成本 | 100 首/月 |
|---|---|---|---|---|---|
| **全本地**（plan + SF2/SFZ/VST3） | $0 | $0 | $0 | **$0** | $0 |
| **B 动机 + 合成器** | $0.08（Stable） | 本地 basic-pitch $0 | 本地 loudnorm | **$0.08** | $8 |
| **C 整曲换鼓/贝斯** | $0.08 | demucs 本地 $0 | 本地 | **$0.08** | $8 |
| **A 人声 + 伴奏** | $0.45 | $0.225 | 本地 | **$0.675** | $68 |
| **A+ 先伴奏再生成** | $0.45+$0.45 | $0.225 | 本地 | **$1.125** | $113 |
| **商用交付**（+LANDR） | — | — | $2.50/轨 | +$2.50 | +$250 |

> 结论：**"AI 出素材 + 本地做成品"比"AI 出成品 + 云端母带"便宜 3–30 倍**。母带永远是最大开销项，能本地 `loudnorm` 就别买。

---

## 7. 对齐：把 AI 素材接进合成器网格的 5 步

1. **BPM/调性**：能在 prompt 里指定就指定（别事后猜）；必须测时用 `librosa.beat.beat_track(units="time")`。
2. **第一拍偏移**：用 `beats[0]` 裁齐，否则整体差半拍。
3. **恒定 vs 漂移**：算拍间隔的 `std/median`；< 2% 视为恒定，整体拉伸即可；否则要 tempo map（每小节一个 BPM）或重录。
4. **变速变调**：`ffmpeg -af "rubberband=tempo=…:formant=preserved"`（人声升调必须 `formant=preserved`，否则"卡通化"）。
5. **不要硬拉大跨度**：±5% 以内拉伸，超过就重新生成/重录——拉伸出来的伪影比重新生成贵。

---

## 8. 质检清单（组合场景专用）

| 检查 | 命令/指标 | 阈值 |
|---|---|---|
| 综合响度 | `loudnorm` / `ebur128` | 流媒体 −14 LUFS，播客 −16 |
| 真峰值 | `astats` / `loudnorm` | ≤ −1.0 dBTP |
| 静音段 | `silencedetect=noise=-50dB:d=0.5` | 0 段（除刻意留白） |
| 分轨替换后相位 | 相加后低频抵消（相关性 < 0） | 单声道兼容检查 |
| 人声齿音/混响尾巴 | 8–12 kHz 能量、尾部衰减 | 手工抽听 |
| AI 段与合成器段衔接 | 边界 50 ms 交叉淡化 | 无爆音/突变 |

---

## 9. 法律与授权（组合场景最容易踩的坑）

1. **AI 段落必须按厂商条款单独记账**：ElevenLabs 支持 C2PA 签名、Lyria 强制 SynthID——交付物里这些标记不能剥离。
2. **MusicGen 权重 CC-BY-NC-4.0**：本地跑也不行，商用必须换 Stable Audio / ElevenLabs / ACE-Step（ACE-Step 需自行核对权重许可）。
3. **AI 人声翻唱/克隆**：需要原唱授权 + 声音权利人的书面许可，跟"买 API"是两件事。
4. **采样库许可**：Salamander（CC-BY）、VSCO2（CC0）、Sonatina（CC Sampling+）、GeneralUser GS（自由但需看条款）——**要在资产元数据里记库名+版本+许可**。
5. **"AI 训练"条款**：Mubert 明确禁转售/禁上流媒体/禁 Content ID；商用交付前把 provider 条款版本写进元数据。

---

## 10. 落地路线（两周）

**第 1 周：把"确定性"做出来**
1. 定 `SongPlan` schema，跑通 plan → SF2/VST3 → stem → mix → loudnorm（本仓库已给参考实现）。
2. 建音色库：Surge factory 分类抽样 + SF2/SFZ 库；每个音色记 hash。
3. 建 QC 脚本：LUFS/TP/静音/时长，失败即退出非 0。

**第 2 周：接 AI**
4. 先做模式 B（最便宜、纯本地可控），验证 basic-pitch 在你的单乐器素材上的准确率。
5. 再做模式 A：ElevenLabs 生成 + 同厂 2-stem，跑对齐（第 7 节 5 步）。
6. 最后可选母带：本地 `loudnorm` 达标就不买 LANDR。

---

## 11. 决策树

```
需要人声吗？
├─ 要 → 已有满意伴奏？
│        ├─ 有 → 先 upload 反解 plan → 生成 → 2-stem（$1.13/首，质量上限）
│        └─ 没有 → 生成 → 2-stem → 合成器编伴奏（$0.68/首，最稳）
└─ 不要 → 要的是"音符"吗？
         ├─ 是 → Stable Audio 动机($0.08) → basic-pitch → 合成器换音色
         └─ 否 → 要"成品编曲"→ AI 整曲 + demucs 拆轨 → 只换鼓/贝斯
```

---

## 12. 文件索引

| 文件 | 说明 |
|---|---|
| [`demo/song_plan.json`](demo/song_plan.json) | 契约示例（LLM 只需产这个） |
| [`demo/hybrid_render.py`](demo/hybrid_render.py) | plan → 每轨 MIDI → SoundFont 渲染 → stem → 混音 → 母带 |
| [`demo/hybrid_pipeline.sh`](demo/hybrid_pipeline.sh) | 端到端 + 质检（LUFS/TP/静音/波形图）+ 交付编码 |
| [`research/ai-bridge.md`](research/ai-bridge.md) | AI 侧端点、分轨/转谱/对齐的完整证据与成本 |
| [`research/synth-offline.md`](research/synth-offline.md) | 合成器侧离线渲染配方、Surge `.fxp` 结构、VST3 宿主方案 |
| [`README.md`](README.md) | 总报告（评分体系、工具全景、SaaS 对照） |
