# AI 音乐生成 API 与「可编辑素材」之间的桥接能力

> 调研目标：不问「AI 能不能生成好听的歌」，只问 **AI 的输出能不能变成 MIDI / 分轨 / 和弦 / BPM，从而交给传统合成器、DAW 继续加工**——以及这条「桥」今天到底通不通、多少钱、哪里会断。
> 环境基准：Ubuntu 24.04.5 LTS，ffmpeg **6.1.1**（本机实测带 `atempo` 与 `rubberband` 两个 filter），Python venv 仅装 `soundfile`/`mido`，**未装** `librosa`/`demucs`/`basic-pitch`/`torch`（本机实测）。
> 证据分级：✅ 本机实测 ｜ 📄 官方文档/源码直读 ｜ ⚠️ 官方博客或第三方可交叉验证 ｜ ❓ 未查证（本报告不猜）
> 约束：本轮**未注册任何账号、未调用任何付费 API、未 apt/pip install**。所有端点均来自官方文档页（多数通过 `.md` 纯文本变体或官方 OpenAPI 直读）。

---

## 0. 先看结论（TL;DR）

七条硬结论，值得先记住：

1. **没有任何一家 AI 音乐 API 直接给你 MIDI。** 全行业最接近的是 Mureka 的 `POST /v1/song/transcribe`（官方描述为「出主旋律 + 和弦的 sheet music」），其余全部只出音频字节。**MIDI 必须自己转**（`basic-pitch` / `piano_transcription_inference`），而且只在「单乐器/钢琴」这个窄条件下才准。
2. **分轨不是生成模型的「副产品」，而是一件单独收费的商品。** ElevenLabs 把 stem separation 做成独立端点，按生成价的 0.5×（2 轨）/1×（4 轨）单收；Music.ai 按 `$0.07/min`；LALAL.AI 按 `$0.06–0.067/min`；本地 `demucs` 免费但吃显存。
3. **ElevenLabs 是唯一把「结构」做成 API 对象的产品**：`composition_plan`（段落 / 时长 / 歌词 / 风格 / 条件参考）可读可写，`POST /v1/music/upload` 还能**反向**从你的音频里提取出这份 plan。这是今天最接近「可编辑工程」的东西——但它仍然不是 MIDI，也不是 DAW 工程。
4. **Lyria 3 的 audio 是 output-only。** 官方模型卡明确写 `Audio — Output only`、只接受 text/image 输入。也就是说：**你不能拿自己的素材去引导 Lyria**，它在这张桥上是单向的。
5. **Stable Audio 3.0 是唯一低门槛、参数明确的 audio-to-audio**（`audio` + `strength`），而且计价是**固定 8 credits/次（$0.08），与时长无关，最长 380 秒**——折合约 **$0.013/分钟**，是全表最便宜的「云端重编曲」。
6. **「AI 出人声、合成器出伴奏」今天最现实的链路只有一条半**：① ElevenLabs 生成 → 官方 2-stem 取人声；② 先做好合成器伴奏 → `/v1/music/upload` 提取 plan → 带着 plan 生成 → 2-stem 取人声。**后者才是关键**，因为 AI「听过」你的伴奏，人声的调性与速度天然贴合，崩的概率最低。
7. **最大的崩点不在 API，在时间网格。** AI 音频不是恒定 BPM；`librosa.beat_track` 的 `tempo` 只是一个全局估计。要落到合成器的 4/4 小节网格上，必须自己做「拍点→小节→量化」或「tempo map + 时间拉伸」，否则第 30 秒就会开始飘。

---

## 1. 先定义：什么叫「桥」的四级台阶

「可编辑」在音乐里是个含糊词。本报告把它拆成四级，后面的矩阵全部按这四级打分：

| 级别 | 产物 | 能做什么 | 谁给得了 |
|---|---|---|---|
| **L1 分轨** | vocals / drums / bass / other 的 wav | 换音色、重混、卡拉 OK、只留人声 | 生成侧（ElevenLabs）+ 拆解侧（Music.ai / LALAL / demucs） |
| **L2 转谱** | `.mid`（音符 + 力度 + 弯音） | 换合成器音源、改音符、量化、转谱 | 只有拆解侧（basic-pitch / piano_transcription） |
| **L3 结构分析** | BPM / 拍点 / 调性 / 和弦序列 / 段落 | 对齐网格、写和声、编曲 | Music.ai（chords/beats 模块）、Loudly（SongDNA）、librosa/madmom |
| **L4 工程** | `.rpp` / `.als` / `.mid` 多轨工程 | 全参数可 diff、可重渲染 | **几乎没有**。最接近的是 Loudly 的 VEGA project XML 与 ElevenLabs 的 composition_plan JSON |

一句话：**L1 能买，L2 只能自己算，L3 半买半算，L4 不存在。**

---

## 2. A 侧：AI 生成侧（只列官方 API 能力）

### 2.1 ElevenLabs Music —— 目前「桥」做得最全的一家

**端点全家桶**（📄 官方 API reference，`.md` 直读）：

| 方法 | 路径 | 作用 | 计费 |
|---|---|---|---|
| POST | `/v1/music` | 生成歌曲（prompt 或 composition_plan 二选一） | 按生成时长 |
| POST | `/v1/music/stream` | 流式生成 | 同上 |
| POST | `/v1/music/plan` | **只生成 composition plan，不生成音频** | **不消耗 credits**（仅限速） |
| POST | `/v1/music/upload` | 上传音频，可**反解出 composition plan**、词级时间戳 | 与生成同价 |
| POST | `/v1/music/stem-separation` | 分轨，返回 ZIP | 0.5×（2 轨）/ 1×（4 轨）生成价 ⚠️ |
| POST | `/v1/music/video-to-music` | 视频配乐 | — |

#### `POST /v1/music` 的请求字段（📄 逐字核对）

```
prompt                    string?   与 composition_plan 互斥
composition_plan          object?   与 prompt 互斥
music_length_ms           int?      3000 – 600000（仅 prompt 模式）
model_id                  enum      music_v1 | music_v2 | music_v2_5（默认 music_v1）
seed                      int?
force_instrumental        bool=false  仅 prompt 模式
finetune_id               string?
respect_sections_durations bool=true  仅 music_v1 生效
store_for_inpainting      bool=false  ← 关键
sign_with_c2pa            bool=false  仅 mp3
output_format             enum      mp3_44100_128 / pcm_44100 / opus_48000_128 …
```

三个字段值得单独说：

- **`store_for_inpainting`**：为真时，这次生成会被存下来供后续 inpainting / 条件参考使用。它不改变输出，但决定了这条生成的 `song_id` 能不能被别的请求引用。
- **`sign_with_c2pa`**：给 mp3 打 C2PA 内容凭证（Content Credentials）。做商用交付/版权溯源时是刚需；`/v1/music/stem-separation` 上也有同名字段。
- **`composition_plan` 有两套互不兼容的结构**，这是最容易踩的坑：
  - **MusicPrompt（仅 `music_v1`）**：`positive_global_styles[]`、`negative_global_styles[]`、`sections[]`
    - `section_name`（1–100 字符）、`positive_local_styles[]`、`negative_local_styles[]`、`duration_ms`（3000–120000）、`lines[]`（≤30 行，每行 ≤200 字符）、`source_from{song_id, range{start_ms,end_ms}, negative_ranges[]}`（inpainting 用）
  - **CompositionPlan（`music_v2` / `music_v2_5`）**：`chunks[]`，每个 chunk 二选一：
    - `GenerationChunk`：`text`（可用 `[Verse 1]` 段落名、`{scratching}` 内联指令）、`duration_ms`（3000–120000）、`positive_styles[]`、`negative_styles[]`、`context_adherence`（low/medium/high，默认 high）、**`conditioning_ref`**（指向某个 `song_id` 的时间段）、**`condition_strength`**（low/medium/high/xhigh）
    - `AudioRefChunk`：`song_id` + `range`
  - 用错模型会直接报错（文档原文：Using this field with any other model will result in an error）。

> **这张桥的真正入口在 `conditioning_ref` + `condition_strength`**：它允许你「拿一段已有音频（可以是自己上传的伴奏）当条件」去生成新的 chunk。这是官方文档里唯一一处「你的素材 → 影响 AI 输出」的机制。注意它是**条件**，不是**叠加**：模型仍然重新生成音频，不会保留你原轨的比特。

#### 分轨端点（📄）

```
POST /v1/music/stem-separation      multipart/form-data
  file               file      必填
  stem_variation_id  enum?     ← 文档没有列出取值 ❓
  sign_with_c2pa     bool?
→ 200  ZIP（每个 stem 一个文件，格式由 output_format 决定）
```

官方博客（⚠️ elevenlabs.io/blog，2025-12）说得更细：UI 支持 **2 轨（vocals / instrumental）、4 轨（vocals / drums / bass / others）、6 轨**；API 走同一个端点。`stem_variation_id` 的枚举值在文档页与 OpenAPI 里都没渲染出来——**取 2 轨还是 4 轨靠这个字段，但具体填什么得试**，这是本报告明确标注的未查证项。

#### 反向桥：`POST /v1/music/upload`（📄，被严重低估）

```
file                     file      必填
extract_composition_plan enum?     music_v1 | music_v2 | music_v2_5
                                   （传模型 id 决定返回哪种 plan 格式）
with_timestamps          bool?     返回词级时间戳 words_timestamps[{word,start_ms,end_ms}]
with_waveform_visual     bool?     返回 4 值/秒 的低分辨率波形（-1000..1000）
→ { song_id, composition_plan?, words_timestamps?, waveform_visual? }
```

这意味着一条完整的闭环：**你自己的伴奏 → 上传 → 得到结构化的 plan（段落、风格、歌词位）→ 改歌词 → 带着 plan 生成 → 得到带人声的成品**。上传计价与生成同价，且**版权检测命中会照收一半**。

#### 时长与价格的坑

- 时长：API 参数上限是 `600000ms = 10 分钟`（📄）；但同一份文档的 FAQ 一处写「最大 5 分钟」、产品页 FAQ 写「3 秒到 10 分钟」。**以 API 参数为准：3 s – 600 s**，其余是文档陈旧。
- 价格：官方只按「积分」计，帮助中心页面明确说「取决于时长和变体数，鼠标悬停看积分」（📄）。定价页 HTML 里能读到 `~$0.17` 与 `~$0.36` 两档折算值（⚠️ 页面为 RSC 渲染，无法确认各自对应哪个产品）；业界普遍报音乐 **≈900 credits/分钟**（⚠️ 第三方），两者相乘 ≈ **$0.15/min**，与 Vercel AI Gateway 挂出的 `$0.15/min`（⚠️）吻合。**但 `$0.15/min` 这个数字在 elevenlabs.io 官方页面上没有以美元直接写出**，所以本报告把它标 ⚠️ 而非 📄。
- `music_v1` 已宣布 **2027-01-31 下线**（📄），新项目直接用 `music_v2_5`。

#### 它给不了的

MIDI、和弦、BPM、可编辑工程。**给得了的是**：结构化段落计划、词级时间戳、分轨、C2PA。

---

### 2.2 Stability AI：Stable Audio 3.0 / 2.5 —— 唯一「参数化重编曲」

**两代端点并存，形态不同**（📄 docs.stability.ai）：

| 代 | 端点 | 同步/异步 | 时长上限 | 计价 |
|---|---|---|---|---|
| **3.0** | `/v2beta/audio/stable-audio/{text-to-audio,audio-to-audio,inpaint}` | **异步**：202 `{id}` → `GET /v2beta/audio/results/{id}` | **380 s** | **8 credits 固定 = $0.08** |
| **2.5** | `/v2beta/audio/stable-audio-2/{text-to-audio,audio-to-audio,inpaint}` | **同步**，直接返回音频字节 | **190 s** | 8 credits 固定 |
| 2.0 | 同上，`model=stable-audio-2` | 同步 | 190 s | `17 + 0.06 × steps`，默认 50 步 = 20 credits |

**Audio-to-Audio 的完整参数**（这是本轮调研里最「工程化」的一组）：

```
POST /v2beta/audio/stable-audio/audio-to-audio      multipart/form-data
  prompt         string   必填（≤10000 字符）
  audio          file     必填，mp3/wav，长度必须在 6–380 秒之间
  strength       float    0..1，默认 1
                          「0 = 与输入完全相同；1 = 等于没给输入」（去噪强度）
  duration       float    1..380，默认 190
  model          enum     stable-audio-3
  steps          int      4..8，默认 8
  cfg_scale      float    1..25，默认 1
  seed           int      0..4294967294
  output_format  enum     mp3 | wav
→ 202 {"id": "..."} → GET /v2beta/audio/results/{id}
```

2.5 的差异：`duration` 上限 190，`audio` 长度 6–190 秒，`strength` **最小值 0.01**（不能给 0），`cfg_scale` 默认 1（2.0 是 7），`steps` 4–8（2.0 是 30–100）。

> **命名纠正**：音频侧的入参叫 **`audio`**，不叫 `init_audio`。`init_audio` 是 Stability *图像* image-to-image 的老命名（配 `init_image_mode`/`image_strength`），音频端点没用这套。网上把两者混写的教程不少，照抄会 400。

**为什么这条对「桥」重要**：`strength` 是真正意义上的「保留多少原始结构」旋钮。把你自己用合成器弹的 8 小节动机（先渲染成 wav）丢进去，`strength=0.4` 左右，模型会在**保留旋律骨架**的前提下换编曲/换音色。这是「传统合成器出动机 → AI 出织体」的方向，也是全表唯一一个**参数语义明确**的同类能力。

**它给不了的**：分轨、MIDI、和弦、BPM；也没有人声/歌词能力（官方定位是 music & sound effects，📄 未提及人声）。输出固定 44.1 kHz 立体声。

**成本**：$0.08 / 次，与时长无关。380 秒拉满 ≈ **$0.0126/分钟**；只生成 30 秒也是 $0.08（$0.16/分钟）。**结论：尽量拉长、一次多出，别切碎。**

---

### 2.3 Google Lyria 3 / 3.5 —— 只出不进

📄 官方模型卡（Gemini Enterprise Agent Platform，原 Vertex）：

| 模型 ID | 上限 | 输入 | 输出 | 价格 |
|---|---|---|---|---|
| `lyria-3-pro-preview` | **184 秒**（整首） | 文本 + **图片** | mp3 44.1 kHz / 192 kbps | **$0.08/首** |
| `lyria-3-clip-preview` | **30 秒** | 文本 + 图片 | 同上 | **$0.04/首** |
| `lyria-3.5` | 整首 | 文本 | — | **$0.08/首** |

> `lyria-3.5` 只出现在官方**定价页**（Gemini API pricing → Lyria 3.5），模型卡索引里没有单独条目，能力表暂缺。

**关键否定结论（这是本节的重点）**：模型卡的 Modalities 表把 **Audio 标为 `Output only`**，Capabilities 里也没有任何 audio input / audio-to-audio 项。所以：

> ❌ **Lyria 3 不能拿你的素材去引导生成。** 「init_audio + strength」这种玩法在 Lyria 上不存在。

调用形态也与老 Vertex 的 `:predict` 不同（📄）：

```
POST https://aiplatform.googleapis.com/v1/projects/{PROJECT_ID}/locations/global/interactions
{
  "model": "lyria-3-pro-preview",
  "input": [{ "type": "user_input", "content": [
      {"type":"text","text":"..."},
      {"type":"image","mime_type":"image/jpeg","uri":"gs://..."}
  ]}]
}
→ steps[] 里同时返回 lyrics(text)、description(text)、audio(mime_type audio/mpeg, base64)
```

注意返回里**同时给了歌词和一段文字描述**——这是它唯一接近「结构化」的地方，但不是 BPM/和弦。

其他：支持 vocal、instrumental 模式、用户自带歌词、negative prompting **不支持**；带**音频水印 + C2PA Content Credentials**；控制项写着「Duration / BPM / Intensity」，但 REST 示例里没有对应字段（⚠️ 可能在 SDK 层或未公开）。

Lyria 2（`lyria-002`）仍可用：`:predict`，32.8 秒/段，返回 wav base64，支持 `negative_prompt` 与 `seed`。

---

### 2.4 Mureka —— 唯一「官方出谱」的一家

📄 官方文档 `platform.mureka.ai/docs`，Base `https://api.mureka.ai/v1`，Bearer 认证。侧栏列出的端点（**这就是权威清单**）：

```
Files:        POST /v1/files/upload
Lyrics:       POST /v1/lyrics/generate | /v1/lyrics/extend
Song:         POST /v1/song/generate | /v1/song/easy-generate | /v1/song/extend
              POST /v1/song/recognize | /v1/song/describe
              POST /v1/song/transcribe     ← 出谱
              POST /v1/song/stem           ← 分轨
              POST /v1/song/region-edit | /v1/song/remix | /v1/song/vocal-clone
              POST /v1/track/generate
Instrumental: POST /v1/instrumental/generate
Account:      GET  /v1/account/billing
```

**对用户提问的核实结果：**

- ✅ `POST /v1/song/stem` **存在**，官方描述「Stem the song based on the input song」，200 返回 `zip_url`。
- ❌ `/v1/vocal/separate` **不存在**（官方侧栏无此路径）。
- ❌ `/v1/song/stems`（复数）**不存在**，是 `stem`（单数）。
- ⚠️ 另有 `/v1/song/transcribe`，官方说明（意译）：「选一首**独唱、人声清晰、速度稳定、节奏型一致**的歌，才能更准确地生成含**主旋律与和弦**的乐谱；变速或频繁变节奏的歌目前不支持」。这是全行业最接近「AI 产物 → 可编辑素材」的官方能力。
- ⚠️ 第三方平台（fal.ai）挂出的 Mureka stem 结果里同时有 `zip_url` 和 **`midi_zip_url`**，并标注「optional MIDI output determined by the selected separation model」——**Mureka 官方文档没有写 MIDI**，所以这条只能算第三方观察，别当承诺。

**取不到的部分（重要）**：Mureka 文档是 VitePress SPA，`Request Body` 只渲染出「Schema JSON object」，**具体字段名、`stem` 的可选拆分、`transcribe` 的返回格式全部没有静态文本**；`openapi.json` 路径也返回 SPA 的 HTML 而非规范。所以本报告对 Mureka 只敢写「端点存在」，**不敢写参数** → 统一标 ❓。

**计价**：官方 FAQ 只说「下载免费，但**多轨（stems）功能需单独付费**」，没有公开单价 → ❓。模型为 Mureka V7.5 / O1，支持中英日韩等 10 种语言演唱。

---

### 2.5 ACE-Step（开源，可本地）—— 唯一「全参数在自己手里」

📄 GitHub `ACE-Music/ACE-Step`（README 18.8 KB 直读）+ 源码：

| 项 | 值 |
|---|---|
| 许可证 | **Apache-2.0**（LICENSE 首行确认） |
| 权重 | `ACE-Step/ACE-Step-v1-3.5B`（HF / ModelScope） |
| 最低显存 | **8 GB**（2025-05-10 内存优化后；官方给的建议启动参数 `--torch_compile true --cpu_offload true --overlapped_decode true`） |
| 速度（RTF，27 步） | 4090 **34.48×**（1 分钟音频 1.74 s）｜A100 27.27×｜3090 12.76×｜M2 Max 2.27× |
| 语言 | 19 种，前 10 为英/中/俄/西/日/德/法/葡/意/韩 |
| 装法 | `pip install -e .`，`acestep --port 7865`（Gradio） |

**「任务类型」的真实情况（这条要纠正一个常见误解）**：

源码 `acestep/ui/components.py` 里一共 **4 个 `task=` 字面量**：`"retake"`（L357）、`"repaint"`（L479）、`"edit"`（L652）、`"extend"`（L802）；`pipeline_ace_step.py` 的 `task != "edit"` 分支与之对应。**audio2audio 不是 task**，而是 Text2Music 面板里的 `Enable Audio2Audio` 复选框（配 `ref_audio`）。而 **`lyrics2song` 在 v1 仓库里没有这个任务名**——歌词是 `lyrics` 字段直接传的。

准确说法：

| 你以为的任务 | 实际形态 |
|---|---|
| text2music | ✅ 默认任务（GUI 的 Text2Music Tab） |
| repaint | ✅ `task="repaint"` + `repaint_start/repaint_end` |
| extend | ✅ `task="extend"`（独立 Tab），但**底层仍走 repaint**：源码里 `repaint_start = -left_extend_length`、`repaint_end = duration + right_extend_length`，再由 `is_extend = (repaint_start_frame < 0) or (repaint_end_frame > frame_length)` 判定 |
| edit | ✅ `task="edit"` + `edit_target_prompt/lyrics/n_min/n_max`（flow-edit，改歌词保旋律） |
| audio2audio | ⚠️ Text2Music 里的开关 + 参考音频，不是 task |
| lyrics2song | ❌ 无此任务名；歌词是字段 |
| lyric2vocal / text2samples | ✅ 通过 **LoRA** 实现（`ACE-Step-v1-chinese-rap-LoRA` 等） |

**它给不了 stems。** README 的 Coming Soon 里明确写着 **StemGen**（参考轨 + 指定乐器 → 生成该乐器 stem）和 **Singing2Accompaniment**（人声 → 伴奏）都还没发布。所以「ACE-Step 出分轨」目前不成立。

**但它给了最珍贵的东西**：`audio_duration`、`infer_step`、`guidance_scale`、`scheduler_type`、`cfg_type`、`omega_scale`、`actual_seeds`、`guidance_interval` 全部可传（`infer-api.py` 的 pydantic 模型），**同种子可复现**。对 agent 来说，这比任何云 API 都值钱。

---

### 2.6 Loudly MCP —— 不是「生成 API」，是「后期工具箱」

📄 GitHub `loudly-ai/loudly-mcp` README（含完整工具表）：

- 地址 `https://mcp.loudly.com`，Streamable HTTP + OAuth PKCE，**没有 API key**，用账号登录。
- 42 个工具，对「桥」直接相关的有：

| 工具 | 作用 | 对应本报告哪一级 |
|---|---|---|
| `separate_audio_stems` | 按乐器拆 stem | **L1** |
| `prepare_remix_with_vega` | 拆成「按段落 × 按乐器」的 stem + loop（remix pack） | L1+ |
| `separate_vega_project_stems` | 项目 → 每轨一个单乐器工程 | L1+ |
| `analyze_song_dna` | **mood / key / bpm / instruments / genres / loudness** | **L3** |
| `analyze_song_structure_and_lyrics` | 再加歌词与段落图（要几分钟） | L3 |
| `warp_audio` | **时间拉伸与变调，各自独立** | 对齐 |
| `generate_with_stable_audio` | ≤360 s 器乐/音效 | 生成 |
| `render_vega_project` | VEGA 工程 → 音频 | L4（自家格式） |
| `bundle_artifacts` | 把多个 artifact 打 zip（如 stems） | 交付 |

**纠正用户提问**：工具名不是 `split_stems`，是 **`separate_audio_stems`**（等待工具为 `wait_for_separate_audio_stems`）。

三个运营层面的坑（📄 README 明写）：
1. 慢任务先等 100 秒，超时返回 `job_id`，要继续用 `wait_for_*` 收；
2. **artifact 2 天后过期**，必须 `export_audio` 导出；
3. 每个真干活的调用都扣 credit，免费额度仅限非商用（付费起价 $10/月，⚠️ 第三方）。

---

### 2.7 A 侧小结

| 产品 | 出音频 | 出分轨 | 出 MIDI | 出 BPM/和弦 | 结构化/可编辑 | 单分钟成本 |
|---|---|---|---|---|---|---|
| ElevenLabs Music | ✅ 10 min | ✅ 独立端点（0.5×/1×） | ❌ | ❌ | ✅ composition_plan + 反向提取 | ~$0.15 ⚠️ |
| Stability SA 3.0 | ✅ 380 s | ❌ | ❌ | ❌ | ⚠️ 只有 strength 旋钮 | **$0.013** |
| Lyria 3 pro | ✅ 184 s | ❌ | ❌ | ❌ | ❌ | $0.026 |
| Lyria 3 clip | ✅ 30 s | ❌ | ❌ | ❌ | ❌ | $0.08 |
| Mureka | ✅ | ✅ `/v1/song/stem` | ⚠️ `/v1/song/transcribe` 出谱 | ⚠️ 同上 | ❌ | ❓ |
| ACE-Step（本地） | ✅ 4 min | ❌（StemGen 未发） | ❌ | ❌ | ✅ 全参数 + 种子 | $0 |
| Loudly MCP | ✅ ≤360 s | ✅ `separate_audio_stems` | ❌ | ✅ `analyze_song_dna` | ⚠️ VEGA 工程 XML | 按 credit ⚠️ |

**一句话**：**生成侧只负责「出音频 + 出结构」；「出 MIDI」必须去 B 侧。**

---

## 3. B 侧：素材拆解（AI 产物 → 可编辑）

### 3.1 分轨

#### (1) Music.ai（Moises）—— 文档最规整，按模块计价

📄 Base `https://api.music.ai/v1`，认证头 `Authorization: <api-key>`。模型是 **module → workflow → job** 三级：

```
GET  /upload                     → {uploadUrl, downloadUrl}   （先拿签名 URL 传文件）
POST /job                        {name, workflow, params:{inputUrl}, metadata?} → {id}
GET  /job/:id                    → status: QUEUED|STARTED|SUCCEEDED|FAILED + result{...}
GET  /job/:id/status
GET  /workflow                   → 列全部可用 workflow（slug 用这个查）
DELETE /job/:id
```

- 2 轨模板：`music-ai/stems-vocals-accompaniment` → `result.vocals` + `result.accompaniments`
- 已知还有 `music-ai/isolate-drums`、`music-ai/generate-chords`、以及示例里的「Extract Beat map and BPM」
- **付费方式极透明**（📄 pricing 页逐条列）：

| 模块 | 价格 |
|---|---|
| Stem separation - **Clean up stems（Vocals/Bass/Drums/Guitars/Keys 一套）** | **$0.07/min** |
| Stem separation - Instrumental stem | $0.05/min |
| Stem separation - 单件（Vocals / Drums / Bass / Piano / Strings / Wind / Guitars / Keys） | $0.07/min |
| Stem separation - 鼓组细分（Kick/Snare/Toms/Hi-hat/Cymbals） | $0.15/min |
| Stem separation - 人声 Lead/Backing | $0.10/min |
| **Transcription - Chords** | **$0.04/min** |
| Transcription - Beats | $0.03/min |
| Transcription - Sections | $0.04/min |
| Transcription - General Purpose（疑似 audio→MIDI ⚠️） | $0.08/min |
| 平台费 | PAYG $0；Professional $25/mo（含 $25 credit，模块 95 折） |

坑：PAYG **只保留 48 小时**结果；并发 2 个。

> ⚠️ 「General Purpose Transcription」是不是出 MIDI，官方文档没有明说，本报告标 ⚠️。别把它当 basic-pitch 的替代品下单。

#### (2) LALAL.AI —— 拆得最细（10 种 stem），但端点名和你想的不一样

📄 官方 OpenAPI 直读（`https://www.lalal.ai/api/v1/openapi.json`，v1.1.0）。**用户猜测的 `/split/stems`、`/split/advanced` 都不存在**。真实端点：

```
POST /api/v1/upload/                octet-stream 上传
POST /api/v1/check/                 {task_ids:[...]} 查状态
POST /api/v1/split/stem_separator/  {source_id, presets{stem, splitter, dereverb_enabled,
                                                          extraction_level, encoder_format, multivocal}}
POST /api/v1/split/multistem/       {source_id, presets{stem_list[1..6], splitter, ...}}
POST /api/v1/split/demuser/         去背景音乐
POST /api/v1/split/voice_clean/     去背景噪声
POST /api/v1/cancel/ · /cancel/all/ · /delete/
POST /api/v1/limits/minutes_left/
```

`stem` 枚举（**10 种，全表最细**）：

```
vocals | drum | piano | bass | guitar | electric_guitar
acoustic_guitar | synthesizer | strings | wind
```

`splitter` 模型代际（文档原文）：`phoenix(v3) → orion(v4) → perseus(v5) → andromeda(v6)`，另有 `lynx(v7)`/`cepheus` 专攻 voice、`lyra` 专攻 music；默认 `auto`。
其他关键参数：`multivocal: "lead_back"`（主唱/和声拆成 `vocals@0`/`vocals@1`）、`dereverb_enabled`、`extraction_level: clear_cut | deep_extraction`（clear_cut 少串音但压细节，deep 细节多但易串）、`multistem` 最多 6 轨。

**价格**（📄 pricing 页 FAQ）：Fast Queue 分钟包 **750 min/$50 = $0.067/min**、**3000 min/$190 = $0.063/min**、**5000 min/$300 = $0.060/min**；订阅制每月含 90 或 250 fast minutes。

#### (3) demucs（本地）—— 免费、够用、MIT

📄 GitHub `facebookresearch/demucs`：

```bash
python3 -m pip install -U demucs          # 官方给音乐人的装法
demucs "my music/my favorite track.mp3"   # 默认 htdemucs，出 4 轨
demucs --two-stems=vocals myfile.mp3      # 只拆人声/伴奏（也可 drums / bass）
demucs -n mdx_q myfile.mp3                # 量化版，更小略差
demucs -j 2 myfile.mp3                    # 并行，RAM 成倍
```

- 模型：`htdemucs`（Hybrid Transformer，默认），MUSDB-HQ 测试集 **SDR 9.00 dB**；另有 6 源模型（加 guitar/piano，**官方自己说 piano 效果不好**）。
- 显存：**至少 3 GB**，默认参数约需 **7 GB**；不够就 `--segment 8`（官方建议 ≥10 秒）。
- 许可：**MIT**。输出到 `separated/<model>/<track>/*.wav`。
- CPU 能跑（`-j` 多核），但慢；官方没给 CPU RTF。

#### 分轨四家对比

| | ElevenLabs | Music.ai | LALAL.AI | demucs |
|---|---|---|---|---|
| 轨数 | 2 / 4 / 6 | 2 起，按模块叠加（鼓组/吉他/人声可再细分） | **10**（multistem ≤6） | 4（或 6） |
| 价格 | 0.5×/1× 生成价 ⚠️ | $0.07/min | $0.060–0.067/min | **$0** |
| 端点形态 | 同步 ZIP | 异步 job | 异步 task | CLI |
| 最适合 | 生成后立刻拆 | 批量 + 顺带出 chords/beats | 要极细 stem | 离线、隐私、零成本 |

---

### 3.2 转 MIDI（这是整张桥最窄的一段）

#### (1) Spotify `basic-pitch` —— 默认选择

📄 GitHub `spotify/basic-pitch`（Apache-2.0，6.1k★）：

```bash
pip install basic-pitch
basic-pitch /output/dir /input/audio.wav
```

- 多音（polyphonic）、**乐器无关**、输出 **MIDI（带 pitch bend）**；可选 `--save-note-events`（CSV）、`--sonify-midi`（wav）、`--save-model-outputs`（npz）。
- **官方原话：「basic-pitch works best on one instrument at a time.」** 这是准确率的边界——整首混音丢进去，出来是一团。
- 运行时：Linux 默认 **TensorFlowLite**（CPU 可跑，无需 GPU）；macOS CoreML、Windows ONNX；Python 3.7–3.11（3.11 会拉 TensorFlow）。
- 引擎对 agent 友好：`basic-pitch OUT IN` 一条命令，退出码即结果。

#### (2) `piano_transcription_inference` —— 钢琴专用，准

📄 GitHub `qiuqiangkong/piano_transcription_inference`（MIT）：

```bash
pip install piano_transcription_inference
python3 example.py --audio_path=x.mp3 --output_midi_path=x.mid --cuda
```

```python
from piano_transcription_inference import PianoTranscription, sample_rate
t = PianoTranscription(device='cpu')       # cuda | cpu
t.transcribe(audio, 'out.mid')             # audio 需 librosa.load(sr=sample_rate, mono=True)
```

只支持钢琴，但**带踏板（pedal）建模**，是钢琴扒谱最强的一档；mp3 输入需要 ffmpeg。缺点是显存/内存吃紧时会 OOM（FAQ 里的 "Killed"）。

#### (3) `audio-to-midi`（NFJones）—— 老派 FFT，但有个独特优点

📄 PyPI `audio-to-midi 2020.7`：

```bash
audio-to-midi in.wav -o out.mid --bpm 120 --beat 4 --time-window 5 --activation-level 0 -t 20
```

原理是「对每个时间窗做 FFT → 归到 12 平均律 → 按类内平均音量决定力度」，**不是神经网络**。优点是**你必须显式给 `--bpm` 和 `--beat`**——它直接按你给的网格出 MIDI，天生对齐合成器/DAW，不需要事后量化。缺点：音准/复音一塌糊涂，只适合单音线条或打击垫。**2020 年后没更新** ⚠️。

#### (4) `amt`（SkyTNT）—— ❓ 仓库已不可达

用户提到的 `SkyTNT/amt`：GitHub **404**；该作者当前仓库里只剩 `SkyTNT/midi-model`（符号音乐生成，不是 AMT）。**不建议把这条写进任何自动化链路**，除非你能找到 fork。

#### 转 MIDI 能力矩阵

| 工具 | 许可 | 复音 | 适用乐器 | 输出 | CPU | 备注 |
|---|---|---|---|---|---|---|
| basic-pitch | Apache-2.0 | ✅ | 单乐器、人声哼唱、吉他、贝斯 | `.mid` + bend | ✅ | 默认选它 |
| piano_transcription | MIT | ✅ | **仅钢琴** | `.mid` + pedal | ✅ | 钢琴最准 |
| audio-to-midi | — | ⚠️ | 单音/打击 | `.mid`，按你给的 BPM 网格 | ✅ | 老、糙、但网格可控 |
| amt (SkyTNT) | — | — | — | — | — | **404，勿用** |

**必须说清的一件事**：这三者都**不输出「和弦轨」**。想要和弦，得走 3.3。

---

### 3.3 和弦 / 节拍 / 调性

#### (1) librosa —— 事实标准，但没有「和弦识别」函数

📄 源码 docstring（librosa main 分支，v1.0 文档结构已改版，旧 `/generated/` 路径失效，故直接读源码）：

```python
librosa.beat.beat_track(*, y=None, sr=22050, onset_envelope=None, hop_length=512,
                        start_bpm=120.0, tightness=100, trim=True,
                        bpm=None, prior=None,
                        units="frames", sparse=True) -> (tempo, beats)
```

**`units` 是关键**：`"frames"`（默认）/ `"samples"` / **`"time"`**。要喂给 DAW/合成器，必须用 `units="time"`，否则拿到的是帧号，还得自己乘 `hop_length/sr`。

```python
import librosa
y, sr = librosa.load("vocal.wav", sr=22050, mono=True)
tempo, beats = librosa.beat.beat_track(y=y, sr=sr, units="time", trim=True)
# tempo ~ float BPM；beats 是秒数组 e.g. array([0.52, 1.02, 1.51, ...])
```

- `start_bpm=120`：初值先验，速度偏快/偏慢的歌要改（电子 128、trap 140、慢歌 70）。
- `tightness=100`：拍点对齐强度，越大越死板。
- `bpm=`：如果你已经知道 BPM（比如这首歌是你自己按 120 做的），**直接传 `bpm=120`**，它就不猜了——这是让 AI 素材贴合你自己工程的最省事一招。
- **它假设恒定速度**。有渐慢/自由节奏的歌，`beat_track` 会在中段崩。

和弦：librosa **没有** `chord_recognize`。常规做法是 `chroma_cqt/chroma_stft` + 24 个大小三和弦模板做余弦相似度，再 Viterbi 平滑——自己写 30 行。调性同理（Krumhansl 模板）。

#### (2) aubio —— 命令行党友好

📄 0.4.9（GPL）。CLI 工具：`aubioonset`、`aubiopitch`、`aubiotrack`、`aubionotes`、`aubiomfcc`、`aubioquiet`、`aubiocut`。主打 onset 检测、音高检测、tempo/beat 跟踪。**没有和弦识别**。适合「只要一个 bpm 数字」：

```bash
aubiotrack in.wav        # 打印拍点时间戳
```

#### (3) madmom —— 功能最全，但许可有坑

📄 ReadTheDocs（0.17.dev0）：`madmom.features` 下有 **beats / downbeats / chords / key / notes / tempo** 六个模块，这是唯一「一个库把和弦+拍+调性+音符全给你」的。

⚠️ **两个硬坑**：
1. **PyPI 最新版是 0.16.1，发布于 2018-11-14**（📄 PyPI JSON）。Python 3.10+ 安装常炸（旧 Cython/numpy ABI）。
2. **许可证是 `BSD, CC BY-NC-SA`**（📄 PyPI metadata）——预训练模型是 **CC BY-NC-SA，禁止商用**。要商用就别用 madmom 的模型。

#### (4) 云端一把梭

- Music.ai `Transcription - Chords` **$0.04/min**、`Beats` **$0.03/min`、`Sections` **$0.04/min**（📄）
- Loudly `analyze_song_dna`：mood/key/bpm/instruments/genres/loudness 一次给全（📄，按 credit）

#### 选型建议

| 需求 | 用什么 | 理由 |
|---|---|---|
| 只要 BPM + 拍点，本地 | `librosa.beat_track(units="time")` | 零依赖烦恼、确定性 |
| 要 downbeat（小节第一拍） | madmom `downbeats` | 别家基本没有 |
| 要和弦序列 | Music.ai `$0.04/min` 或自己写 chroma 模板 | madmom 商用许可不行 |
| 要调性 | librosa chroma + Krumhansl 模板 / Loudly SongDNA | — |

---

### 3.4 变调 / 变速对齐

| 工具 | 能力 | 关键参数 | 本机 |
|---|---|---|---|
| **ffmpeg `rubberband` filter** | 变速 + 变调**独立** | `tempo` 0.01–100、`pitch` 0.01–100、`formant=preserved`、`pitchq=quality`、`transients=crisp/mixed/smooth` | ✅ **6.1.1 已编译进去** |
| ffmpeg `atempo` | 只变速 | 0.5–100；**>2 会跳采样**；可链式 | ✅ |
| `rubberband` CLI | 同上，独立二进制 | `-t 1.05 -p 2` | ❌ 未装（但 filter 够用） |
| `librosa.effects.time_stretch` | 变速 | `rate>1` 加速；相位声码器 | ❌ 未装 |
| `librosa.effects.pitch_shift` | 变调 | `n_steps`（12 = 八度），默认 `soxr_hq` 重采样 | ❌ 未装 |

**本机实测命令**（✅，ffmpeg 6.1.1）：

```bash
# 把 AI 人声拉快到 1.05 倍，同时升高 2 个半音，并保留共振峰（人声不变"卡通"）
ffmpeg -i vocal.wav -af "rubberband=tempo=1.05:pitch=1.1225:formant=preserved:pitchq=quality" out.wav
```

> `pitch=1.1225` = 2^(2/12)，即 +2 半音。`formant=preserved` 对**人声**极其重要，否则升调会变成花栗鼠。

`atempo` 的正确用法（📄 ffmpeg filters 手册）：

```bash
ffmpeg -i in.wav -af "atempo=0.8" out.wav          # 80%
ffmpeg -i in.wav -af "atempo=sqrt(3),atempo=sqrt(3)" out.wav   # 300%，避免 >2 跳采样
```

---

### 3.5 从「秒」到「小节」：对齐公式（这一节是实操核心）

AI 给你的是**秒**，合成器要的是**小节:拍:tick**。中间必须做三步：

**第 1 步：拿到拍点（秒）**

```python
tempo, beats = librosa.beat.beat_track(y=y, sr=sr, units="time")
```

**第 2 步：判断是不是恒定速度**（决定用哪种对齐）

```python
import numpy as np
ioi = np.diff(beats)
print("BPM", tempo, "拍间隔 中位数", np.median(ioi), "标准差", ioi.std())
# 标准差 / 中位数 < 2%  → 恒定，直接量化
# 否则 → 需要 tempo map（每小节一个 BPM），或整段时间拉伸到目标 BPM
```

**第 3 步：两种落地方式**

- **方式 A（推荐，恒定速度）**：把素材整体拉伸到你的工程 BPM，再按 4/4 网格对齐第一拍。
  ```
  目标 BPM = 120，素材 BPM = 118.7
  rate     = 120 / 118.7 = 1.011
  ffmpeg -i ai.wav -af "rubberband=tempo=1.011:formant=preserved" aligned.wav
  然后按 beats[0] 的偏移量（秒）在 DAW 里裁掉前面那一点点
  ```
- **方式 B（速度漂移）**：别硬拉。在 DAW 里建 **tempo map**，把 `beats[]` 逐点贴成标记（REAPER 的 `Markers`、Ardour 的 `Tempo`），让 AI 轨跟着地图走。这一步没有捷径，只能逐点。

**MIDI 侧的对齐**：`basic-pitch` 输出的 `.mid` **没有可靠的速度信息**（它按音频时间戳生成，tempo 元事件经常是默认值）。正确做法是：用 `pretty_midi`/`mido` 读出 note 的 `start/end` 秒数，**按你自己的 BPM 重新算 tick**，而不是相信 MIDI 里的 tempo。

```python
# 伪代码：秒 → 目标网格 tick
ticks_per_beat = 480
tick = round(seconds / (60 / target_bpm) * ticks_per_beat)
```

---

## 4. C 侧：关键判断

### 4.1 「桥」矩阵

四个维度：(a) 干净分轨 (b) MIDI (c) 和弦/BPM (d) 可编辑工程。
**✅ = 官方能力直接给**；**⚠️ = 能给但要绕/有条件**；**❌ = 给不了**。

| AI 产品 | (a) 分轨 | (b) MIDI | (c) 和弦/BPM | (d) 可编辑工程 | 一句话 |
|---|---|---|---|---|---|
| **ElevenLabs Music** | ✅ 独立端点，2/4/6 轨 | ❌ | ❌ | ⚠️ composition_plan JSON（可读可写、可反解） | 桥面最宽，但没有音符 |
| **Stability SA 3.0** | ❌ | ❌ | ❌ | ❌ | 只有 strength 旋钮 |
| **Lyria 3 / 3.5** | ❌ | ❌ | ❌ | ❌ | audio 只出不进 |
| **Mureka** | ✅ `/v1/song/stem` | ⚠️ `/v1/song/transcribe` 出谱（格式未核） | ⚠️ 同上 | ❌ | 唯一官方出谱，但文档是黑盒 |
| **ACE-Step** | ❌ StemGen 未发 | ❌ | ❌ | ✅ 权重+全参数+种子，本地 | 可复现性最强 |
| **Loudly MCP** | ✅ `separate_audio_stems` | ❌ | ✅ `analyze_song_dna` | ⚠️ VEGA project XML | 后期工具箱 |
| **Music.ai** | ✅ 按件点单（Clean-up 5 件套 / 鼓组 5 细分 / 人声 Lead-Back 等） | ⚠️ 疑有 | ✅ chords/beats/sections | ❌ | 按分钟买，最透明 |
| **LALAL.AI** | ✅ 10 种 stem | ❌ | ❌ | ❌ | 拆得最细 |
| **demucs（本地）** | ✅ 4/6 轨 | ❌ | ❌ | ❌ | 免费兜底 |
| **basic-pitch（本地）** | ❌ | ✅ 单乐器 | ❌ | ❌ | 唯一靠谱的 MIDI 来源 |
| **piano_transcription** | ❌ | ✅ 仅钢琴 | ❌ | ❌ | 钢琴最准 |
| **librosa / madmom** | ❌ | ❌ | ✅ | ❌ | 网格与和声 |

**读这张表的正确方式**：
- 想拿 (a)，**买生成侧的**（ElevenLabs）或**买拆解侧的**（Music.ai/LALAL），别指望生成模型顺手给你。
- 想拿 (b)，**没有捷径**：先分轨到「单乐器」，再 basic-pitch。整首混音直接转 = 垃圾。
- 想拿 (c)，本地 librosa 够用；要 downbeat/和弦再上 Music.ai 或 madmom（注意非商用）。
- (d) 在今天**只存在于 JSON 层面**，不存在于 DAW 工程层面。

---

### 4.2 三条推荐链路（含端点、顺序、每步成本）

#### 链路 A：ElevenLabs 生成 → 官方 2-stem → 合成器重做伴奏（**最现实、最不容易崩**）

> 适用：要「AI 人声 + 你自己弹的伴奏」。商业交付、有 SLA 要求。

```
① 需要一段人声（先不管伴奏）
   POST https://api.elevenlabs.io/v1/music
   {
     "prompt": "warm female vocal, 92 BPM, A minor, sparse arrangement, close mic",
     "music_length_ms": 180000,
     "model_id": "music_v2_5",
     "sign_with_c2pa": true,
     "store_for_inpainting": true
   }
   成本：~$0.15/min × 3 min ≈ $0.45

② 立刻分轨（同一家，格式/时长天然一致）
   POST https://api.elevenlabs.io/v1/music/stem-separation
   multipart: file=①的输出, stem_variation_id=<2轨>, sign_with_c2pa=true
   成本：0.5 × 生成价 ≈ $0.225（2 轨）
   → 只要 vocals.wav，instrumental.wav 直接丢弃

③ 测 BPM / 调性（本地，免费）
   tempo, beats = librosa.beat.beat_track(y=vocals, sr=22050, units="time")
   或 直接传 bpm=92（因为①里已经指定了 92）

④ 用合成器按 92 BPM / A minor 写伴奏（MIDI 或硬件）
   这一步不花钱，但决定了成品质量

⑤ 对齐（本地，免费）
   ffmpeg -i vocals.wav -af "rubberband=tempo=<92/实测BPM>:formant=preserved" vocals_aligned.wav
   按 beats[0] 的偏移裁齐第一拍

⑥ 混音 + 母带
   ffmpeg -i mix.wav -af loudnorm=I=-14:TP=-1.5:LRA=11 out.wav
```

**总成本（3 分钟成品）**：$0.45（生成）+ $0.225（2 轨）= **$0.675**，约 ¥4.9。
**为什么最不容易崩**：生成与分轨同一家，采样率/时长/编码一致；只要 2 轨（人声），**不碰 4/6 轨的串音难题**；BPM/调性是你自己在 prompt 里指定的，不是猜的。
**崩点**：ElevenLabs 的 `music_v2_5` 仍然是「整首重新生成」，你不能指定「只唱这一段词、其他别动」；人声里会带混响尾巴，分离后仍然在。

---

#### 链路 B：先做伴奏 → 上传反解 plan → 带着 plan 生成 → 取人声（**人声最贴合你的编曲**）

> 适用：你已经有了一段自己满意的合成器伴奏，想让 AI 在上面唱。这是本报告认为**质量上限最高**的一条。

```
① 你的伴奏渲染成 wav（固定 BPM，比如 100，长度 60 s，>6 s 即可）

② 反解结构（ElevenLabs 独有）
   POST https://api.elevenlabs.io/v1/music/upload
   multipart: file=①的wav, extract_composition_plan=music_v2_5, with_timestamps=true
   → { song_id, composition_plan: { chunks:[{text,duration_ms,positive_styles,...}] } }
   成本：与生成同价（按①的时长）≈ $0.15/min

③ 改 plan：保留 chunk 的 duration_ms 与 styles，把 text 换成你的歌词
   （这一步是纯 JSON 编辑，可 diff、可版本管理——这是全流程最"工程化"的地方）

④ 带着 plan 生成
   POST https://api.elevenlabs.io/v1/music
   {
     "composition_plan": <③的plan>,
     "model_id": "music_v2_5",
     "sign_with_c2pa": true
   }
   成本：≈ $0.15/min

⑤ 2-stem 分离，只留 vocals
   成本：0.5× ≈ $0.075/min

⑥ 按②里的 duration_ms 段落边界，把你的伴奏与⑤的人声对齐
   （AI 是"听过"你的伴奏才生成的，BPM/调性天然接近；剩下的偏差用 rubberband 微调）
```

**总成本（3 分钟）**：上传 $0.45 + 生成 $0.45 + 分轨 $0.225 = **$1.125**，约 ¥8。
**为什么值得多花这一倍钱**：AI 的旋律/和声是围绕你的伴奏长出来的，而不是你先听了一首 AI 歌再去模仿它。**「人声和伴奏不搭」这个最大的崩点，被前置消灭了。**
**崩点**：AI 会重新生成整首（包括伴奏），你仍然要丢掉它的伴奏；上传有版权检测，命中会照收一半费用。

---

#### 链路 C：Stable Audio 出动机 → basic-pitch 转 MIDI → 合成器换音色（**最便宜、最"可编辑"**）

> 适用：你要的是**旋律/动机**，不是人声。想让 AI 出点子、合成器出声音。

```
① 生成一段单乐器动机（器乐，不要人声——Stable Audio 本身也不擅长人声）
   POST https://api.stability.ai/v2beta/audio/stable-audio/text-to-audio
   -F prompt="solo jazz piano, sparse, 8 bars, 100 bpm, A minor"
   -F duration=30 -F output_format=wav -F model=stable-audio-3
   → 202 {id} → GET /v2beta/audio/results/{id}
   成本：固定 8 credits = **$0.08**（与时长无关，最长 380 s）

② 转 MIDI（本地，免费）
   basic-pitch ./out ./motive.wav
   → motive.mid（带 pitch bend）

③ 量化 + 换音色（本地）
   - 用 mido/pretty_midi 按 100 BPM 重算 tick
   - fluidsynth -ni -F out.wav -r 44100 piano.sf2 motive.mid   # 换成你的音源

④ 若要"AI 在你的动机上编曲"：把①的 wav 喂回 Stable Audio 的 audio-to-audio
   POST https://api.stability.ai/v2beta/audio/stable-audio/audio-to-audio
   -F audio=@motive.wav -F prompt="full band arrangement" -F strength=0.4
   成本：再 $0.08
```

**总成本**：**$0.08–0.16**，约 ¥0.6–1.1。
**为什么成本最低**：Stable Audio 是**固定 8 credits/次**，380 秒拉满 = $0.013/min，比按分钟计费的任何一家便宜一个数量级。
**崩点**：Stable Audio 不出人声；basic-pitch 对复音钢琴/吉他可以，对弦乐群/合成器 pad 基本无效；`strength=0.4` 的"保留多少"是玄学，要试。

---

### 4.3 到底选哪条？一句话决策

```
要人声？
├── 是 → 已经写好伴奏了吗？
│        ├── 是 → 链路 B（upload → plan → 生成 → 2-stem）   $1.13/3min
│        └── 否 → 链路 A（生成 → 2-stem → 自己编伴奏）      $0.68/3min
└── 否 → 要的是音符/MIDI 吗？
         ├── 是 → 链路 C（Stable Audio → basic-pitch → 合成器）  $0.08
         └── 否 → 直接买分轨（Music.ai $0.07/min 或 LALAL $0.06/min）
```

**明确回答用户的原问题**：「如果我要 AI 出旋律/人声，传统合成器出伴奏，哪条链路今天最现实、成本最低、最不容易崩？」

> **最现实 + 最不容易崩 = 链路 A**（ElevenLabs 生成 + 同厂 2-stem，$0.68/3 分钟）；**成本最低 = 链路 C**（Stable Audio 固定 $0.08 + 本地 basic-pitch，≈¥0.6）；**质量上限最高 = 链路 B**（先编伴奏再让 AI 唱，$1.13/3 分钟）。
> 三者都不是「AI 直接给你一个能打开的 DAW 工程」——**那条路今天不存在**。

---

### 4.4 崩点清单（按发生概率排序）

| # | 崩点 | 概率 | 症状 | 对策 |
|---|---|---|---|---|
| 1 | **时间网格漂移** | 极高 | 前 8 小节对得上，副歌开始错半拍 | `units="time"` 拿拍点；判断 `ioi.std()/median`；恒定用 rubberband 整体拉，漂移用 tempo map |
| 2 | **MIDI 转出来是一团** | 极高 | basic-pitch 对整首混音输出几百个错音 | **必须先分轨到单乐器**，再转 |
| 3 | **人声分离带混响/串音** | 高 | vocals 里有鼓的残响、贝斯低频 | 选 `dereverb_enabled`（LALAL）或 deep_extraction；宁可 2 轨也不要 4 轨 |
| 4 | **调性不匹配** | 高 | 人声与合成器差半音/差三度 | 生成时在 prompt 写死调性；或用 `librosa` 估调后整体 `pitch_shift` |
| 5 | **`composition_plan` 用错模型报错** | 中 | 422，提示 composition_plan 不匹配 | v1 用 `sections[]`，v2/v2_5 用 `chunks[]`，不能混 |
| 6 | **Stability 音频太短被拒** | 中 | 400，提示 audio 长度 6–380 s | 上传前先 `ffmpeg -t` 裁到区间内 |
| 7 | **LALAL 端点写错** | 中 | 404 | 没有 `/split/stems`、`/split/advanced`；只有 `/split/stem_separator/`、`/split/multistem/` |
| 8 | **madmom 装不上 / 商用违规** | 中 | pip 编译失败；或法务风险 | 用 librosa；商用别碰 madmom 模型（CC BY-NC-SA） |
| 9 | **Loudly artifact 过期** | 中 | 2 天后下载 404 | 用完立刻 `export_audio` + `bundle_artifacts` |
| 10 | **Mureka 参数猜错** | 中高 | 400 | 文档是 SPA，字段没公开；**先拿免费额度试**，别写死 |

---

## 5. 汇总表

### 5.1 端点速查（全部来自官方文档）

| 服务 | 端点 | 方法 | 用途 |
|---|---|---|---|
| ElevenLabs | `https://api.elevenlabs.io/v1/music` | POST | 生成 |
| ElevenLabs | `/v1/music/plan` | POST | 只出 plan（免费） |
| ElevenLabs | `/v1/music/upload` | POST | 反解 plan / 词级时间戳 |
| ElevenLabs | `/v1/music/stem-separation` | POST | 分轨 → ZIP |
| Stability | `https://api.stability.ai/v2beta/audio/stable-audio/text-to-audio` | POST | SA3 文生音（异步） |
| Stability | `/v2beta/audio/stable-audio/audio-to-audio` | POST | SA3 音生音（`strength`） |
| Stability | `/v2beta/audio/stable-audio/inpaint` | POST | 局部重绘 |
| Stability | `/v2beta/audio/results/{id}` | GET | 取结果 |
| Stability | `/v2beta/audio/stable-audio-2/*` | POST | SA2.5/2.0（同步） |
| Google | `https://aiplatform.googleapis.com/v1/projects/{P}/locations/global/interactions` | POST | Lyria 3 |
| Google | `.../publishers/google/models/lyria-002:predict` | POST | Lyria 2 |
| Mureka | `https://api.mureka.ai/v1/song/stem` | POST | 分轨 |
| Mureka | `/v1/song/transcribe` | POST | 出谱 |
| Mureka | `/v1/song/generate` | POST | 生成 |
| Music.ai | `https://api.music.ai/v1/job` | POST | 建任务 |
| Music.ai | `/v1/job/{id}` | GET | 取结果 |
| Music.ai | `/v1/upload` | GET | 拿签名上传 URL |
| LALAL.AI | `https://www.lalal.ai/api/v1/upload/` | POST | 上传 |
| LALAL.AI | `/api/v1/split/stem_separator/` | POST | 单 stem |
| LALAL.AI | `/api/v1/split/multistem/` | POST | 多 stem（≤6） |
| LALAL.AI | `/api/v1/check/` | POST | 查状态 |
| Loudly | `https://mcp.loudly.com` | MCP | `separate_audio_stems` 等 |

### 5.2 价格速查（统一折算到「每分钟」，便于比较）

| 服务/操作 | 官方计价 | 折合 $/min | 证据 |
|---|---|---|---|
| ElevenLabs 生成 | 积分制，≈900 credits/min（⚠️）；定价页折算值 ~$0.17–0.36 ⚠️ | **~$0.15** | ⚠️ |
| ElevenLabs 2-stem | 0.5× 生成价 | ~$0.075 | ⚠️ |
| ElevenLabs 4-stem | 1× 生成价 | ~$0.15 | ⚠️ |
| Stability SA3（任意时长 ≤380 s） | 8 credits = $0.08/次 | **$0.0126**（380 s 拉满） | 📄 |
| Stability SA2.5（≤190 s） | 8 credits/次 | $0.025（190 s 拉满） | 📄 |
| Stability SA2.0 | `17 + 0.06×steps` credits | $0.20/次（190 s，约 $0.063/min） | 📄 |
| Lyria 3 Pro（≤184 s） | $0.08/首 | $0.026 | 📄 |
| Lyria 3 Clip（30 s） | $0.04/首 | $0.08 | 📄 |
| Lyria 3.5 | $0.08/首 | — | 📄 |
| Music.ai 分轨（5 件套） | $0.07/min | $0.07 | 📄 |
| Music.ai Chords | $0.04/min | $0.04 | 📄 |
| Music.ai Beats | $0.03/min | $0.03 | 📄 |
| LALAL.AI（3000 min 包） | $190 / 3000 min | $0.063 | 📄 |
| LALAL.AI（750 min 包） | $50 / 750 min | $0.067 | 📄 |
| demucs | MIT | **$0** | 📄 |
| basic-pitch | Apache-2.0 | **$0** | 📄 |
| librosa / aubio | ISC / GPL | **$0** | 📄 |
| ACE-Step | Apache-2.0 | **$0**（自备 8 GB 显存） | 📄 |
| ffmpeg rubberband | GPL（本机已编译） | **$0** | ✅ |

### 5.3 三条链路总成本（3 分钟成品）

| 链路 | 组成 | 成本 | 拿到什么 | 崩的概率 |
|---|---|---|---|---|
| **A** 生成→2-stem→自编伴奏 | $0.45 + $0.225 | **$0.675** | 干净人声 + 自己的伴奏 | 低 |
| **B** 伴奏→反解 plan→生成→2-stem | $0.45+$0.45+$0.225 | **$1.125** | 与你编曲贴合的人声 | 最低 |
| **C** Stable Audio→basic-pitch→合成器 | $0.08（+$0.08 可选） | **$0.08–0.16** | MIDI 动机 + 任意音色 | 中（看乐器） |
| 纯本地 | ACE-Step + demucs + basic-pitch | **$0** | 全部，但慢且要 8 GB 显存 | 中高（要调） |

---

## 6. 未查证清单（不要当事实用）

| # | 项 | 状态 | 为什么没查到 |
|---|---|---|---|
| 1 | ElevenLabs `stem_variation_id` 的枚举值（2/4/6 轨各填什么） | ❓ | 文档页与 OpenAPI 都只写 `enum`，没渲染取值；`/docs/openapi.json` 返回 HTML 拦截页 |
| 2 | ElevenLabs `$0.15/min` 是否为官方当前定价 | ⚠️ | 官方只按 credits 计；$0.15 来自 Vercel AI Gateway 与媒体，官方页未以美元直写 |
| 3 | ElevenLabs 音乐时长上限 5 分钟 vs 10 分钟 | ⚠️ | 同一套文档三处不一致；以 API 参数 600000 ms 为准，但未实测 |
| 4 | Mureka `/v1/song/stem` 的请求体字段、可选拆分、是否含 MIDI | ❓ | 文档是 VitePress SPA，Schema 纯前端渲染；`openapi.json` 返回 SPA HTML |
| 5 | Mureka `/v1/song/transcribe` 的返回格式（MIDI？MusicXML？） | ❓ | 同上；官方只写「sheet music with main melody and chords」 |
| 6 | Mureka 单价 | ❓ | FAQ 只说 stems 单独收费，无公开价目 |
| 7 | Music.ai「General Purpose Transcription」是否输出 MIDI | ⚠️ | 官方文档只列模块名与价格，未写输出格式；官网另一域名 musicai.ai 有 audio-to-midi，但**不是同一家** |
| 8 | Lyria 3 的 BPM / Duration / Intensity 控制字段名 | ⚠️ | 模型卡列了能力，但 REST 示例 body 只有 text/image |
| 9 | Stability AI 是否给音频打 C2PA | ❓ | 文档未提及；ElevenLabs 与 Lyria 明确有 |
| 10 | `amt`（SkyTNT）仓库 | ❓ | GitHub 404；作者现存仓库为 `SkyTNT/midi-model`（符号生成，非 AMT） |
| 11 | LALAL.AI 价格页货币单位 | ⚠️ | 页面本地化出现 `元` 符号；但 FAQ 的 top-up 是明确美元（$50/$190/$300），故用 FAQ |
| 12 | basic-pitch 的量化准确率数字 | ❓ | 官方 README 不给指标，只有论文（ICASSP 2022）；未做本机基准 |
| 13 | ACE-Step v1.5 是否新增 stems / 任务类型 | ❓ | README 提到 2026-01-28 发 v1.5，但主仓库 README 未更新其能力表 |
| 14 | Loudly 的 credit 单价与 stem 单次消耗 | ❓ | 官方只写「按 credit」，单价在定价页但未逐工具列 |
| 15 | demucs 在纯 CPU 上的实际 RTF | ❓ | 官方不给 CPU 基准；本机未装（遵守「不安装」约束） |

---

## 附录：本机现状（✅ 实测，供下一步动手参考）

```
ffmpeg      6.1.1-3ubuntu5   ✅  含 atempo + rubberband filter
rubberband  (CLI)            ❌  未装；但 ffmpeg filter 已覆盖需求
fluidsynth / sox             ❌  未装
demucs / basic-pitch         ❌  未装
librosa / torch / madmom     ❌  未装
soundfile 0.14.0 / mido      ✅  venv 内已有
GPU                          RTX 2060 6 GB（ACE-Step 官方最低 8 GB → 本机跑 v1 会吃紧，需 cpu_offload）
```

**本机的真实起点**：**不装任何东西**时，所有「AI 侧」步骤都能用 `curl` 直接完成（生成、分轨、反解 plan 都不需要 Python）。要跑「本地侧」，则需各自 `pip install`：链路 C 的 ②③④ 需要 `basic-pitch` + `pretty_midi`；链路 A 的 ③⑤ 需要 `librosa`（测拍点）；⑤ 的 rubberband 已经包含在 ffmpeg 里，**不需要额外装**。
