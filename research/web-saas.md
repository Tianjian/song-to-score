# 网页端（SaaS）音乐生成 / 编辑 / 母带工具及其 API —— 对 AI coding agent 的可调用性调研

> 调研时间：2026-12（本机时区 Asia/Shanghai）。所有"价格/端点"以本文写作时各厂商**官方文档或官方定价页**为准；凡未能抓到官方原文的，标注为 ⚠️（第三方来源）或 ❓（未查证），不猜、不补。
> 证据等级：✅ 官方页面直读 ｜ ⚠️ 第三方页面（转售商/媒体/SDK 文档）｜ ❓ 未查证
> 调研方法：仅 `web_search` / `web_fetch` / `curl` 读取公开文档与定价页；**未注册账号、未登录任何站点、未调用任何付费 API**。

---

## 0. 一页结论（给赶时间的人）

1. **"有没有官方 REST + API key"这件事，2026 年已经把音乐生成市场劈成两半。**
   - 有正经官方 API 的：**ElevenLabs Music、Stability Stable Audio（3.0 / 2.5）、Google Lyria 3（Gemini API / Vertex AI）、Mureka、Soundraw、Loudly（还额外给了托管 MCP）、Mubert、LANDR（母带）**。
   - 没有的：**Suno**（2026-07 才开"合作方 API"申请表，至今无自助 API）、**Udio**（无公开开发者 API）、**AIVA / Lemonaide / eMastered / Splice / 海绵音乐**、以及 **BandLab**（只有私有内部 API）。
2. **Suno 是当前 agent 化最大的坑。** 官方无 API，第三方（kie.ai 等）转售 + 自建 Playwright/Cookie 方案都属于"账号级灰色"，且 kie.ai 已对中国大陆 IP 做合规封禁（2026-12-31 起全面停止 CN 访问）。**任何依赖 Suno 网页的流水线，都要按"会挂"来设计。**
3. **成本差 1~2 个数量级。** 同一首 3 分钟歌：ElevenLabs Music ≈ **$0.45**；Stability Stable Audio 3.0 一次生成（≤380 s）flat **$0.08**；Lyria 3 Pro 整首 **$0.08**；Mureka V9.5 **$0.5/首**（国内 ¥3/首）；Replicate MusicGen p50 **$0.047/次**。母带反而常常比生成贵：**LANDR $2.50/轨起**。
4. **对 agent 最友好的不是模型最好听的那家，而是"异步任务 + 状态查询 + webhook + 文档机器可读"的那家。** fal（Queue API + webhook + SSE + 定价元数据 API）和 LANDR（OpenAPI spec + webhook）在工程形态上最干净；Loudly 直接给了托管 MCP server（`https://mcp.loudly.com`），是唯一"插上就能当工具用"的。
5. **浏览器自动化清单（脆弱，明确标注）**：Suno 网页、Udio 网页、AIVA 网页、eMastered、CloudBounce、Splice、海绵音乐、BandLab、Adobe Podcast Enhance 网页版。这些**只能靠 Playwright/登录态**，不建议进生产。

---

## A. 生成式（text-to-music）

### A1. Suno

| 项 | 内容 |
|---|---|
| 官方 API? | **N（截至 2026-12，无自助公开 API）** |
| 认证方式 | 无（官方）；第三方用 API key；自建方案用网页 Cookie / `studio-api-prod.suno.com` 会话 |
| 关键端点 | 官方无。第三方转售（kie.ai 等）自定义端点；开源方案 `gcui-art/suno-api`（Playwright + Cookie） |
| 计费 | 官方仅网页订阅；第三方按首计费（各转售商不同，未逐一核验） |
| 输出格式 | mp3 / wav（网页导出）；第三方多为 mp3 + 封面图 |
| 商用授权 | 付费订阅可商用，免费档仅个人非商用（以 suno.com 条款为准，本次未抓到条款原文；❓条款原文核验） |
| agent 可用性 | **1 / 5** |
| 文档 | 无官方开发者文档。合作方 API 意向表由 CPO 于 2026-07-01 在 LinkedIn 公布：<https://www.musicbusinessworldwide.com/suno-explores-developer-api-seeking-apps-that-unlock-experiences-generative-music-makes-possible-for-the-first-time/> ；行业速报：<https://www.digitalmusicnews.com/2026/07/03/suno-is-opening-an-api-partner-program/> |

**2026 年 Suno 官方 API 状态（要点）**
- 2026-07-01：CPO Jack Brody 公布"**探索开发者 API**"，先做**curated 合作方**，收 intake 表单；定位是"partner-powered model"的前置。→ **有官方意图，但没有公开端点、没有定价、没有 SLA。**
- 独立数据集成目录（dltHub，2026-11 更新）明确写：Suno "**不提供公开、自助的 REST API**；官方开发者访问限于 curated partner program；网上所谓 Suno API 均为非官方封装"。✅（<https://dlthub.com/context/source/suno-api>）
- **网页端是否可抓**：技术上可以（网页自己调 `studio-api-prod.suno.com`），但需要登录态 + 验证码 + 频繁变更的签名参数。社区项目自述"captcha/auth forks 是主要维护负担"（⚠️ <https://github.com/sandraschi/suno-mcp>）。**结论：能抓，但不该抓。**

**第三方非官方 API 的风险清单（写进设计文档用）**
- 账号风险：转售商本质是"用它的账号池替你生成"，你的作品血缘、版权归属、下架风险都转移给了对方。
- 合规风险：kie.ai 已声明**仅面向非中国大陆市场**，并"2026-12-31 起全面停止中国 IP 访问"（✅ 抓自 kie.ai/suno-api 的区域限制弹窗）——**对中国团队的流水线等于随时断供**。
- 稳定性风险：验证码/风控升级即失效；无 SLA、无版本化、无 webhook。
- 法务风险：绕过网页前端通常违反 ToS 的自动化访问条款（同类条款在 BandLab 已有明确判例式描述，见 B/BandLab）。

> **给 agent 的判断**：Suno 只适合"人在环"（人用网页生成 → agent 拿成品文件做后续处理）。**不要**把 Suno 放进无人值守流水线。

---

### A2. Udio

| 项 | 内容 |
|---|---|
| 官方 API? | **N**（截至 2026-05 的独立 API 画像确认"不发布公开开发者 API"） |
| 认证方式 | 无 |
| 关键端点 | 无。社区有 `udiowrapper`（PyPI）之类**逆向封装**，需自备网页 Authorization token |
| 计费 | 仅网页订阅 |
| 输出格式 | mp3 / wav（网页下载；2025-10 与 UMG 和解后下载能力曾短暂调整，**具体以账号页面为准**，❓官方条款未逐条核验） |
| 商用授权 | 订阅制，商用范围以 Udio 条款为准（❓未核验原文） |
| agent 可用性 | **1 / 5** |
| 文档 | 无官方文档。第三方 API 画像：<https://github.com/api-evangelist/udio> ；逆向封装示例：<https://pypi.org/project/udio_wrapper/> |

**结论**：和 Suno 同类，且比 Suno 更封闭（连"合作方 API"计划都没有公开）。**只能浏览器自动化，脆弱。**

---

### A3. ElevenLabs Music（本报告认为"综合最稳"的商用 API）

| 项 | 内容 |
|---|---|
| 官方 API? | **Y（✅ 一等公民）** |
| 认证方式 | HTTP header `xi-api-key: <API_KEY>`；官方 SDK（Python/JS）封装 |
| 关键端点 | `POST https://api.elevenlabs.io/v1/music`（**同步返回音频文件**，不是异步任务）；`POST /v1/music/plan`（生成 composition plan，**不计费**但受限流）；另有 `POST /v1/music/detailed`、inpainting 相关端点（`store_for_inpainting`） |
| 模型 | `music_v2_5`（最新）/ `music_v2` / `music_v1`（**2027-01-31 下线**） |
| 关键参数 | `prompt` 或 `composition_plan`（二选一）；`music_length_ms` **3000–600000**；`force_instrumental`；`seed`；`sign_with_c2pa`；`finetune_id`；`output_format`（mp3 44.1k/48k 最高 320k、pcm 8k–48k、opus、ulaw/alaw） |
| 计费 | ✅ 官方定价页 FAQ：**"Eleven Music is $0.15 per minute plus $1.50 per finetune"**（另有 1,000 credits/min 的订阅侧折算） |
| 输出格式 | mp3（44.1 kHz 128–192 kbps 起，可选 48 kHz/320 kbps）、WAV/PCM、Opus、μ-law/A-law |
| 商用授权 | ✅ "cleared for nearly all commercial uses — film/TV, podcasts, social, ads, gaming"；**Free 档仅个人使用**；影视/厂牌级需 Enterprise；支持 **Zero Retention Mode**（仅 Enterprise）与 **C2PA 签名**；条款：<https://elevenlabs.io/music-terms> |
| 限流 | 按套餐的**并发**限制（Music 并发：Free 0、Starter 2、Creator 2、Pro 2、Scale/Business 5、Enterprise 最高）；超限排队 |
| agent 可用性 | **5 / 5** |
| 文档 | API：<https://elevenlabs.io/docs/api-reference/music/compose> ；能力说明：<https://elevenlabs.io/docs/overview/capabilities/music> ；定价：<https://elevenlabs.io/pricing/api> |

**agent 工程提示**
- **同步接口**（一次 POST 拿二进制）对 agent 极友好：无需轮询，但**长歌会长时间占用连接**，必须设大超时（10 分钟歌 ≈ 可能 60 s+）。
- `composition_plan` 是差异化能力：可以先让 LLM 产出"段落结构 + 每段风格/歌词/时长"，再一次性提交，**可控性远高于纯 prompt**（v2/v2.5 用 `chunks` 结构，v1 用 `sections`）。
- 生成结果的 `song_id` 在**响应头**里，做 inpainting 时要取。
- 想要"纯 BGM"务必显式 `force_instrumental: true`，否则 prompt 里出现"vocal"字样就可能出人声。

---

### A4. Stability AI — Stable Audio 3.0 / 2.5

| 项 | 内容 |
|---|---|
| 官方 API? | **Y** |
| 认证方式 | `Authorization: Bearer sk-...`；可选 `stability-client-id` / `-user-id` / `-version` 头（用于排障与用户级归因） |
| 关键端点 | `POST https://api.stability.ai/v2beta/audio/stable-audio/text-to-audio`（**异步**：202 + `{"id": ...}`）→ `GET https://api.stability.ai/v2beta/audio/results/{id}` 轮询（202=处理中，200=音频字节） |
| 关键参数 | `model=stable-audio-3`、`prompt`（≤10000 字符）、`duration` **1–380 s**（默认 190）、`steps` 4–8、`cfg_scale` 1–25、`seed`、`output_format` mp3/wav |
| 其它端点 | audio-to-audio、inpaint（同一命名空间） |
| 计费 | ✅ 官方定价：**1 credit = $0.01**；**Stable Audio 3.0 与 2.5 均 flat 8 credits（= $0.08）/ 次成功生成**；失败不计费；新账号 25 free credits |
| 输出格式 | mp3 / wav，44.1 kHz stereo |
| 商用授权 | 训练数据为授权库（AudioSparx，3.0 另加 Freesound）；API 输出可商用，具体以 Stability API Terms 为准（❓逐条未核验）；有内容审核（403 content_moderation，命中不计费） |
| 限流 | ✅ **150 req / 10 s**，超限 429 且**封 60 s** |
| agent 可用性 | **5 / 5** |
| 文档 | 端点：<https://docs.stability.ai/api-reference/stable-audio/text-to-audio> ；定价：<https://docs.stability.ai/pricing> ；结果查询：`/api-reference/audio-results/fetch-audio-result` |

**注意点**
- 官方营销说"up to six minutes"，但**API 的 `duration` 上限是 380 s**（≈6:20 的说法与实际参数不完全一致，以 schema 为准）。
- 轮询返回的是**音频字节**（`accept: audio/*`）或 base64 JSON（`accept: application/json`）——agent 里要做"字节落盘 vs JSON 解码"分支。
- 成本几乎与时长无关（flat 8 credits），**所以"一次生成尽量长、再本地切片"是最省的用法**，比按分钟计费的 ElevenLabs 更适合大批量 BGM。

---

### A5. Google Lyria 3 / Lyria 2 / MusicFX

| 项 | 内容 |
|---|---|
| 官方 API? | **Y（Lyria 3 已在 Vertex AI 与 Gemini API 公开预览）**；MusicFX 是消费级实验产品（AI Test Kitchen），**无公开 API** |
| 认证方式 | Gemini API：`x-goog-api-key`；Vertex AI：GCP 服务账号 / ADC + 项目配额 |
| 关键端点 | Gemini API 模型 id：**`lyria-3-clip-preview`（30 s，可带人声与定时歌词）**、**`lyria-3-pro-preview`（整首，最长 184 s ≈ 3 min）**；Vertex AI 同族模型走 `generateContent`/predict 形态；旧版 `lyria-002`（30 s 器乐）仍在 |
| 计费 | ✅ Gemini API 定价页：**Lyria 3 Clip $0.04 / 首（30 s）**、**Lyria 3 Pro $0.08 / 首（整首）**；免费档不可用；Vertex 侧价格以 Model Garden 定价页为准（数值一致：$0.04 / $0.08 per count） |
| 输出格式 | 音频（WAV/MP3，44.1/48 kHz 视模型） |
| 商用授权 | Vertex/Gemini 商业条款；**所有输出带 SynthID 水印**（不可见，用于溯源）；Google Cloud 侧通常含生成式 AI 赔偿条款（❓具体 indemnity 条款未逐条核验） |
| 限流 | 预览模型有更严格的 rate limit + 区域可用性限制（预览期模型"可能变更/下线"） |
| agent 可用性 | **4 / 5** |
| 文档 | Vertex 公告：<https://cloud.google.com/blog/products/ai-machine-learning/lyria-3-and-lyria-3-pro-on-vertex-ai> ；模型页：<https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/lyria/lyria-3> ；定价：<https://ai.google.dev/gemini-api/docs/pricing> |

**判断**：**单价最低（$0.04/30 s、$0.08/整首）**，适合"量大、要求不极致"的配乐；但 (a) 是 preview 模型，(b) GCP 项目/结算/配额门槛高，(c) 输出带 SynthID（做"隐形来源标记"没问题，做"完全无痕"不行）。
> ⚠️ 另注：2026 年下半年已有 **Lyria 3.5** 出现在 Flow Music 等消费产品中（⚠️ 第三方汇总），但**未在 Gemini API / Vertex 定价页看到独立 model id**，故本报告不把它列为可调用模型。

---

### A6. Meta MusicGen / MAGNeT 的托管版

**先纠正一个常见误解**：HuggingFace 的 **Inference Providers 目前并不托管 MusicGen**。
✅ 实测 HF Hub API：`facebook/musicgen-large`、`facebook/musicgen-small` 的 `pipeline_tag = text-to-audio`，但 `inferenceProviderMapping = {}`（空）。
→ 也就是说 **HF 只能走 "Inference Endpoints 自托管"**（按 GPU 小时计费），或自己 `transformers` 跑；**不存在"HF 一键 REST 调 MusicGen"**。

#### A6-1. Replicate（`meta/musicgen`）

| 项 | 内容 |
|---|---|
| 官方 API? | Y（托管第三方模型） |
| 认证方式 | `Authorization: Bearer <REPLICATE_API_TOKEN>`；官方 SDK `replicate.run()` |
| 端点 | `POST https://api.replicate.com/v1/predictions`（或 `POST /v1/models/{owner}/{name}/predictions`）；`GET /v1/predictions/{id}` 轮询；`Prefer: wait` 可同步等最多 60 s |
| 模型 id | **`meta/musicgen`**（`musicgen-large` 在 Replicate 上并入同一 model 的 version 选择；`facebook/musicgen-large` 这个路径返回 404） |
| 计费 | ✅ 模型页：**`$0.0014 per second`（A100 80GB 计算时间），p50 `$0.047` / 次** |
| 输出格式 | wav/mp3（模型 output 为准） |
| 商用授权 | 模型权重 **CC-BY-NC-4.0（非商用）**！Replicate 只是算力方，**不能改变权重许可**（✅ 模型页 License 指向 `facebookresearch/audiocraft` 的 LICENSE_weights）。→ **商用必须换模型** |
| 限流 | 按 token 的并发/速率限制（见 docs） |
| agent 可用性 | **4 / 5**（工程形态满分，但"非商用"是硬伤） |
| 文档 | <https://replicate.com/meta/musicgen> ；计费：<https://replicate.com/docs/topics/billing> ；webhook：<https://replicate.com/docs/topics/webhooks> |

#### A6-2. fal.ai

| 项 | 内容 |
|---|---|
| 官方 API? | Y |
| 认证方式 | `Authorization: Key $FAL_KEY` |
| 端点 | **Queue API**：`POST https://queue.fal.run/{owner}/{app}` → 返回 `request_id` + status/result/cancel URL；`GET .../requests/{id}/status`、`GET .../requests/{id}`；支持 **`fal_webhook`** 回调、**SSE 状态流**、取消、`fal_max_queue_length` |
| 音乐模型举例 | **`fal-ai/stable-audio-25/text-to-audio`**（$0.2/次，≤190 s）、`fal-ai/ace-step`、`fal-ai/elevenlabs/music` 等（模型库随上架变动，调用前用 `GET /v1/models/pricing?endpoint_id=...` 取实时价） |
| 计费 | ✅ 模型页 `Pricing`：**$0.2 per audio**（Stable Audio 2.5）；多数模型"按产出"计费，少数按 GPU 秒 |
| 输出格式 | 多为 wav（返回 `audio.url`） |
| 商用授权 | 取决于底层模型（Stable Audio 商用 OK；MusicGen 系仍受 CC-BY-NC 约束） |
| agent 可用性 | **5 / 5** |
| 文档 | 模型页：<https://fal.ai/models/fal-ai/stable-audio-25/text-to-audio> ；Queue 规范：<https://fal.ai/docs/api-reference/inference-api/queue/submit> ；定价元数据 API：<https://fal.ai/docs/platform-apis/v1/models/pricing> ；每个模型页末尾加 `/llms.txt` 可拿到**机器可读的 schema + pricing**（对 agent 极友好） |

#### A6-3. HuggingFace Inference Providers / Inference Endpoints

| 项 | 内容 |
|---|---|
| 官方 API? | **音乐生成：无托管**（见上，`inferenceProviderMapping` 为空）；自托管走 Inference Endpoints（Y） |
| 认证方式 | `Authorization: Bearer hf_...` |
| 端点 | Endpoints：`POST https://<endpoint-id>.<region>.aws.endpoints.huggingface.cloud`（标准 TGI/自定义 handler）；Hub 推理 API：`POST https://api-inference.huggingface.co/models/{id}`（MusicGen 无 provider 路由，实际不可用） |
| 计费 | ✅ 官方 pricing：Inference Endpoints **按小时**（CPU 最低约 `$0.03/hr` 起；GPU 型号另行标价）；PRO `$9/月`、Team `$20/月` |
| 输出格式 | 取决于 handler（audio/flac、wav） |
| 商用授权 | = 模型权重许可（MusicGen 系 CC-BY-NC） |
| agent 可用性 | **2 / 5**（要自己搭） |
| 文档 | <https://huggingface.co/pricing> ；模型页 <https://huggingface.co/facebook/musicgen-large> |

**MAGNeT**：Meta 的 MAGNeT（非自回归掩码生成）在 Replicate/fal 上**没有稳定的官方托管入口**，主要为研究代码 + 社区 Space；**不建议作为流水线依赖**（❓未查到官方托管）。

---

### A7. 中文产品：Mureka / 天工 SkyMusic / 海绵音乐 / ACE Music

#### A7-1. Mureka（昆仑万维）—— 中文阵营里 API 最正规的一家

| 项 | 内容 |
|---|---|
| 官方 API? | **Y**（海外 `api.mureka.ai`，国内 `platform.mureka.cn` 同路径） |
| 认证方式 | `Authorization: Bearer $MUREKA_API_KEY`（服务端保存） |
| 关键端点 | `POST /v1/files/upload`（`purpose=remix` → `upload_audio_id`）、`POST /v1/song/remix`（`model=mureka-9.5`）、**`GET /v1/song/query/{task_id}`**（轮询）；另有"歌词生成歌曲""提示词生成歌曲""纯音乐生成""分轨""音轨生成""音乐转谱"等接口（见 changelog） |
| 关键参数 | `model`（`mureka-9.5` / `mureka-8`）、`lyrics`、`prompt`、`n`（默认 2，最多 3）、`duration`（9.5 支持 2–5 分钟目标时长）、`vocal_gender`、`audio_start/audio_end` |
| 计费 | ✅ 官方 blog：**Remix V9.5 海外 $0.5/首、国内 ¥3/首**；V8 仍为 **$0.2 / ¥1.5**；`n>1` 按首数叠加 |
| 输出格式 | mp3 / wav / flac（转售商 schema 标注三者皆可） |
| 商用授权 | 平台条款；国内需实名与内容合规（❓版权归属条款原文未核验） |
| 限流 | 文档未公开明确 QPS（❓） |
| agent 可用性 | **4 / 5** |
| 文档 | 开发者文档：<https://platform.mureka.ai/docs/>（**对本机 UA 返回 403，反爬**，需人工浏览器打开）；更新日志（可抓）：<https://platform.mureka.cn/docs/cn/changelog.html> ；Remix 流程详解：<https://www.mureka.ai/blog_en/create-multiple-versions-with-mureka-remix-api.html> |

> 第三方转售（WaveSpeedAI）价格可作为"备份通道"参考：`generate-song` / `generate-bgm` **$0.225/首**、`prompt-to-song` **$0.75/首**（⚠️ <https://wavespeed.ai/blog/audio-and-voice-models/mureka-v9-5-music-api/>）。转售比官方便宜不一定成立，但**多一条通道**对 agent 有冗余价值。

#### A7-2. 天工 SkyMusic（昆仑万维，Mureka 的前身产品线）

- **官方 API**：❓**未查证到官方开发者文档**。产品库页面称"2025 年迭代的 SkyMusic 2.0 … 并开放 API 服务"（⚠️ <https://www.pconline.com.cn/ai/product/638.html>），但**没有可访问的官方 endpoint / 定价页**。
- 现实路径：SkyMusic 的能力已并入 **Mureka** 平台（模型版本 Mureka V6→V9.5），**要 API 就直接用 Mureka**，不要指望 SkyMusic 独立 API。
- agent 可用性：**2 / 5**（如果能找到 Mureka 关系就用 Mureka，否则只能网页）。

#### A7-3. 海绵音乐（字节系）

- **官方 API**：**N**。官方站点无开发者/API 页面（❓未查到官方文档）。
- 现状：生态里出现的是**第三方"技能"封装**（如 lexuan.club 的 `haimian-music` skill，走 `aimv` CLI + API Key，作品回写海绵音乐账号）。⚠️ 这类封装是**非官方**、且要求用户网页登录后贴 Key，**不适合生产**。
- agent 可用性：**1 / 5**（只能浏览器自动化 / 第三方壳）。

#### A7-4. ACE Music / ACE Studio

- **官方 API**：**N**（ACE Studio 未发布推理端点，仅消费级产品）。
- 可用路径：**第三方转售** Ace Data Cloud —— `POST https://api.acedata.cloud/acemusic/audios`，`Authorization: Bearer`，模型 `acemusic-v1.1` / `acemusic-v1`，每次返回**2 首候选**；生成/翻唱/融合分别计费（⚠️ <https://docs.acedata.cloud/en/guides/acemusic/acemusic_audios>）。
- 商用授权：随转售商条款，血缘不透明。
- agent 可用性：**2 / 5**。

---

### A8. 其它"主打 API"或"只有网页导出"的产品

#### Mubert（API 主打）

| 项 | 内容 |
|---|---|
| 官方 API? | **Y**（Mubert 的 API 是主产品线，含 text-to-music、image-to-music、webhook、stem、白标） |
| 认证方式 | API key（申请制） |
| 端点/SDK | 官方 API 文档与 dashboard 提供；套餐页明确列出 **Webhooks**、**Lossless 质量**、**Stems**、**Audio Branding**、**自定义音乐** |
| 计费 | API 套餐分档（Test / Startup / Scale / Custom），按"每月生成曲目数 + 流媒体分钟数"计；官网 `/api/plans` 为**动态渲染且按区域本币显示**（抓到的葡语页为 R$199/月 起、100 生成 + 100 流媒体分钟），**美元单价 ❓未核验**。Render 订阅侧官方价：Creator $11.67、Pro $32.49、Ultra $62.50（月，年付折算） |
| 输出格式 | mp3 / WAV（Lossless 档） |
| 商用授权 | ⚠️ **重要限制**（官方 Render 定价页原文）：曲目**不得转售或商业分发**、**不得发布到 Spotify/Apple Music 等流媒体**、**不得注册 Content ID**、**不得上传到音乐库/素材站**、**不得作为独立音乐内容再分发**。→ 适合"App/游戏内 BGM"，不适合"发歌" |
| agent 可用性 | **4 / 5** |
| 文档 | <https://mubert.com/api/plans> ；<https://mubert.com/render/pricing> |

#### AIVA

- **官方 API**：**N**（官网只有产品/定价/下载，无开发者入口；搜到的 `getaiva.ai` 是**另一家同名商户 API 产品**，与 AIVA（aiva.ai）无关，别混）。❓但 AIVA 历史上曾对 Enterprise 提供定制集成，需商务谈。
- 商用授权：**Pro 订阅可获得生成曲目的完整版权**（官网原文）；免费档非商用。
- 输出格式：mp3 / wav / MIDI / PDF 总谱（网页导出）。
- agent 可用性：**1 / 5**（只能浏览器自动化）。
- 文档：<https://www.aiva.ai/>

#### Soundraw

| 项 | 内容 |
|---|---|
| 官方 API? | **Y**（API 是独立售卖的计划） |
| 认证方式 | API key（`API Plan` 申请制） |
| 端点 | ✅ 异步两段式：`POST https://soundraw.io/api/v3/` → `{ request_id }`；`GET https://soundraw.io/api/v3/...` 轮询到 `status` 完成（⚠️ 端点形态来自官方 blog 示例，完整参数需签计划拿文档） |
| 计费 | ✅ 官方 API 页：**$29.99/月，最多 100 首/月**；**$300/月，最多 1,000 首/月**（≈$0.30/首） |
| 输出格式 | mp3 / wav（含 stems，视计划） |
| 商用授权 | Royalty-free、可商用（含 monetization），授权随订阅有效；**取消订阅后已生成曲目的授权期限需核验**（❓） |
| agent 可用性 | **4 / 5** |
| 文档 | <https://soundraw.io/api> ；异步模式说明：<https://soundraw.io/blog/post/add-copyright-free-music-react-app-ai-music-api> |

#### Beatoven.ai

- **官方 API**：**Y**（有 API Key + dashboard，但**官方文档站抓不到**：`docs.beatoven.ai` 解析失败、`beatoven.ai/api` 返回的是被挂马/错配的无关页面）。
- 端点（⚠️ 第三方 SDK 文档）：`POST /api/v1/tracks/compose` + 状态轮询，异步，单轨最长 5 分钟，输出 mp3/wav。
- 计费：❓未核验（订阅 + 按轨）。
- 商用授权：royalty-free（其定位就是 background/brand music）。
- agent 可用性：**3 / 5**（有 API 但文档不可靠，需商务确认）。
- 文档：<https://www.beatoven.ai/> ；⚠️ <https://github.com/juspay/neurolink/blob/main/docs/getting-started/providers/beatoven.md>

#### Loudly（agent 友好度黑马）

| 项 | 内容 |
|---|---|
| 官方 API? | **Y + 官方托管 MCP server** |
| 认证方式 | API key；MCP 侧直接连 `https://mcp.loudly.com`（Claude / ChatGPT / Claude Code / Cursor / VS Code 均可挂） |
| 能力 | REST：text-to-music、parameter music generator、song catalog（3,500 首）、AI playlists、AI radio、**stems 分离**、sample packs、lossless WAV；MCP 工具：`generate_track`、`remix_track`、`split_stems`、mastering |
| 计费 | 商务定制（按企业规模 / 月曲目量 / 授权档 Basic vs Premium 阶梯），**单价 ❓未公开** |
| 输出格式 | lossless WAV、stems |
| 商用授权 | Royalty-free、perpetual、全球、可 monetize、含"legal guarantee"（官方表述） |
| agent 可用性 | **5 / 5**（唯一"零胶水"接入） |
| 文档 | <https://www.loudly.com/music-api> ；<https://www.loudly.com/mcp> |

#### Tuney

- **官方 API**：**Y（面向 B 端）**：**FlexTrack API**（把任意歌曲变成"可自适应任意时长/叙事弧"的版本）、**Music Replacement API**（替换过期/侵权音乐）、Music Library API。⚠️ 自助 API 文档未公开，走商务。
- 计费：❓（订阅侧有 Free / $8.25 起的档位，⚠️ 第三方比价站）。
- 商用授权：B 端授权（sync/替换场景）。
- agent 可用性：**3 / 5**。
- 文档：<https://tuney.io/for-business>

#### Lemonaide

- **官方 API**：**N**（官网只有插件/桌面产品，无开发者页面）。
- 定位：MIDI/loop 创意辅助（不是成品音频），**即使有 API 也不产出可交付音频**。
- agent 可用性：**1 / 5**。
- 文档：<https://www.lemonaide.ai/>

---

## B. 编辑 / 后期 / 母带 SaaS

### B1. LANDR（母带 API —— 本报告唯一"工程级"的后期 API）

| 项 | 内容 |
|---|---|
| 官方 API? | **Y** |
| 认证方式 | **Api Key**（OpenAPI `securitySchemes: Api Key`） |
| 端点（✅ 直读官方 OpenAPI spec） | `POST /v1/master/single`（提交母带任务）→ `GET /v1/master/single/{id}/status` → `GET /v1/master/single/{id}/download`；另有 `POST /v1/preview/single` + status/download（试听档）；**`POST/PUT/GET /v1/webhook`、`POST /v1/webhook/secret`（webhook 回调 + 签名密钥）** |
| Base URL | `https://api.landr.com` |
| 计费 | ✅ 官方页：**$2.50/轨 起，量大可谈折扣** |
| 输出格式 | WAV / MP3（按档位；母带强度/风格可选） |
| 商用授权 | 母带是对**你的音频**做处理，LANDR 不对输出主张版权（常规服务条款；❓逐条未核验） |
| 限流 | spec 未标（❓） |
| agent 可用性 | **5 / 5**（OpenAPI + webhook + 明确单价，是本文档里最"可编排"的后期服务） |
| 文档 | 产品页：<https://www.landr.com/pro-audio-mastering-api/> ；**OpenAPI spec**：<https://api.landr.com/mastering/openapi/v1/openapi.json> ；Redoc：<https://api.landr.com/mastering/openapi_redoc/index.html> |

### B2. eMastered

- **官方 API**：**N**（官网/帮助中心明确只提供网页应用，无插件、无 API；第三方评测亦标注 "API Availability: No"）。
- agent 可用性：**1 / 5**（只能浏览器自动化，脆弱）。
- 文档：<https://emastered.com/>

### B3. CloudBounce

- **官方 API**：**N**（未见公开 API）。
- 现状：约 $4/轨 或 ~$11/月 档；⚠️ 有第三方调研称平台处于 "sunsetting" 状态（❓**运营状态未在官方页确认**，接入前必须先确认服务是否还在）。
- agent 可用性：**1 / 5**。
- 文档：<https://www.cloudbounce.com/>

### B4. Soundtrap

- **官方 API**：**部分（只有 Import API）**。✅ 官方开发者页只提供 `GET https://www.soundtrap.com/publicapi/import/audio1/`（把外部音频/MIDI 一键导入 Soundtrap 工程，需公开可访问 URL + CORS）。**没有渲染/导出/生成 API**。
- agent 可用性：**2 / 5**（能做"把素材塞进 DAW 给人编辑"，不能做"自动出成品"）。
- 文档：<https://www.soundtrap.com/developers>

### B5. BandLab

- **官方 API**：**N**。BandLab 不发布公开 API、无开发者计划、无 OpenAPI spec。
- 现实：社区 MCP（`bandlab-mcp`）逆向使用其**私有 JSON API** `https://www.bandlab.com/api/v1.3`，其 README 自述：**与 BandLab 使用条款冲突（§4.2.7 禁止自动化/机器人/脚本访问），端点随时可能破裂**。
- agent 可用性：**1 / 5**（**只能浏览器自动化或私有 API，脆弱且违约**）。
- 文档：无官方；⚠️ <https://www.npmjs.com/package/bandlab-mcp>

### B6. Splice

- **官方 API**：**N**（Splice 是采样订阅市场，无公开内容 API）。
- 注意：搜 "Splice API" 会大量命中 **splice-cad.com**（线束设计软件，同名不同公司）——**不要混淆**。
- agent 可用性：**1 / 5**。
- 文档：<https://splice.com/>

### B7. Adobe Podcast Enhance（Enhance Speech）

- **官方 API**：**半个**。Adobe **没有**公开的 REST + 自助 API key，但 2026 年官方在 `adobe/skills` 仓库发布了**面向 agent 的工具集**（`adobe-cleanup-audio` skill），其中核心工具 **`media_enhance_speech`** 是官方 agent 工具（异步：`status: "working"` 表示 pending，完成后自动回传），配套 `asset_initialize_file_upload` / `asset_finalize_file_upload` / `video_render` / `video_export` 等。
- 能力边界（官方 skill 原文）：**只处理语音**——分离出 speech / background / reverb 三轨，**输出只含语音**；"不要用于音乐混音、加音乐/音效、转写"。
- 计费：❓（随 Adobe 订阅/额度）。
- agent 可用性：**3 / 5**（官方 agent 工具可用，但不是通用 REST，且只做语音降噪）。
- 文档：<https://github.com/adobe/skills>（`plugins/creative-cloud/adobe-for-creativity/skills/adobe-cleanup-audio/SKILL.md`）

---

## C. 平台型 API（agent 调 AI 音乐的通用入口）

| 平台 | 定位 | 认证 | 调用形态 | 计费 | webhook/异步 | agent 分 |
|---|---|---|---|---|---|---|
| **Replicate** | 托管社区模型（MusicGen、Stable Audio 等） | `Authorization: Bearer <token>` | `POST /v1/predictions` + `GET /v1/predictions/{id}`；`Prefer: wait` 同步等 60 s | ✅ **按计算时间**（`$0.0014/s` @A100；Stable Audio 2.5 `$0.20/产出`） | ✅ 官方 webhook（含签名校验） | **5** |
| **fal.ai** | 托管 + Serverless，音频模型多 | `Authorization: Key $FAL_KEY` | `POST https://queue.fal.run/{owner}/{app}` → status/result/cancel URL；`fal_webhook`；SSE 状态流；每模型 `/llms.txt` 给 schema+价格 | ✅ 按产出为主（Stable Audio 2.5 `$0.2/次`）；有 **pricing 元数据 API + cost estimate API** | ✅✅ 最强（队列 + webhook + SSE + 取消 + 优先级） | **5** |
| **HuggingFace** | 模型 hub；Inference Providers **不托管 MusicGen** | `Bearer hf_...` | Inference Endpoints（自建 handler）或本地 `transformers` | ✅ Endpoints 按小时（CPU `$0.03/hr` 起；GPU 另计） | 自建 | **2** |
| **RunPod** | GPU 租赁 / Serverless | API key | Pod（长驻）或 Serverless endpoint（`/runsync`、`/run`、`/status/{id}`） | ✅ 4090 社区云 **$0.34/hr 起**；H100 档 ~$2–3/hr（❓逐型号未核验） | Serverless 有 `/status` 轮询；webhook 需自建 | **3** |
| **Modal** | Serverless GPU（Python 原生） | token（`modal token`） | `@app.function(gpu=...)` + `.spawn()`/`.remote()`；可 `webhook` 装饰器 | ✅ **按秒**计费（GPU `$3/GPU-hr`、`$3.95/GPU-hr` 档；❓型号映射未逐项核验） | ✅ 原生 `.spawn()` + `.get()` 异步句柄 | **3** |

**怎么选（给 agent 的决策规则）**
- 要**现成模型 + 最低胶水** → fal（队列语义最完整、每模型有 llms.txt、可查实时价）。
- 要**模型最多 + 社区生态** → Replicate（但注意 MusicGen 系权重是 **CC-BY-NC，禁商用**）。
- 要**自己改模型/加后处理（如自动切片、响度归一、风格 LoRA）** → Modal（Python 原生、按秒）或 RunPod（便宜、但要自己管生命周期）。
- **HF Inference Providers 不是音乐生成的入口**——它没有 text-to-audio 的托管路由，别在这一层浪费时间。

---

## D. 关键判断维度（横向对照）

### D1. 是否有公开 REST API + API key

| 有（自助/可申请） | 没有（或只有私有/逆向） |
|---|---|
| ElevenLabs、Stability、Google（Gemini/Vertex）、Mureka、Soundraw、Loudly、Mubert、Tuney、Beatoven（文档差）、LANDR、Replicate、fal、RunPod、Modal、HF Endpoints | **Suno、Udio、AIVA、Lemonaide、eMastered、CloudBounce、Splice、海绵音乐、天工 SkyMusic、BandLab、ACE Music（官方）** |

### D2. 异步任务 / 轮询 / webhook

| 形态 | 产品 |
|---|---|
| **同步返回文件** | ElevenLabs Music（`POST /v1/music` 直接回音频） |
| **异步 + 轮询** | Stability（202 + `/results/{id}`）、Mureka（`/v1/song/query/{task_id}`）、Soundraw（`request_id`）、Beatoven（compose + status） |
| **异步 + 轮询 + webhook** | **LANDR**（`/v1/webhook` + `/v1/webhook/secret`）、**fal**（`fal_webhook` + SSE）、**Replicate**（webhook + 签名校验）、Mubert（API 套餐含 webhooks） |
| **异步 + agent 工具回调** | Adobe（`media_enhance_speech` 的 `status: working` → 完成后自动送达） |

**工程建议**：优先选**"提交 → 立即返回 id → webhook 回调"**的产品；只有轮询时，退避策略写死（如 2s→4s→8s→…上限 30s，总超时 ≥ 生成时长的 2 倍），并且**轮询失败不要重提交**（Stability 成功才计费，但重复提交会重复扣费）。

### D3. 单次成本（同一"3 分钟成品"口径，✅ 官方价）

| 产品 | 单价 | 3 分钟一首的估算 | 备注 |
|---|---|---|---|
| **Google Lyria 3 Pro** | $0.08/首 | **$0.08** | 最便宜；preview 模型 |
| **Google Lyria 3 Clip** | $0.04/30 s | $0.04（30 s） | 只能 30 s |
| **Stability Stable Audio 3.0** | $0.08/次（≤380 s，flat） | **$0.08** | 与时长无关，越长越划算 |
| **Replicate MusicGen** | $0.0014/s（p50 $0.047/次） | ≈$0.05 | **权重 CC-BY-NC，禁商用** |
| **fal Stable Audio 2.5** | $0.2/次（≤190 s） | $0.20（190 s 内） | 转售加价 |
| **Replicate Stable Audio 2.5** | $0.20/产出 | $0.20 | |
| **ElevenLabs Music** | **$0.15/min** | **$0.45** | 人声/结构控制最强 |
| **Mureka V9.5** | **$0.5/首**（国内 ¥3/首） | $0.50 | 中文人声强 |
| **Soundraw API** | ≈$0.30/首（$300/1000 档） | $0.30 | 含 stems |
| **LANDR（母带）** | **$2.50/轨 起** | +$2.50 | **通常是全链路最贵的一项** |

> 结论：**生成已经很便宜，贵在母带与人工返工**。100 首的月度预算里，母带（$250）往往 > 生成（$8–45）。

### D4. 商用授权（版权归属 / 训练 / 商用）

| 产品 | 输出可商用 | 版权归属 | 训练/授权要点 |
|---|---|---|---|
| ElevenLabs Music | ✅ 几乎全场景（影视/广告/游戏）；**Free 档仅个人** | 用户获商用许可；影视级需 Enterprise | 与厂牌/出版方合作训练；提供 C2PA 签名；ZRM 仅 Enterprise |
| Stability Stable Audio | ✅ | 用户（API Terms） | 训练数据为授权库（AudioSparx/Freesound） |
| Google Lyria | ✅（按 GCP 条款） | 用户 | **输出带 SynthID 水印** |
| Mureka | ✅（平台条款） | 以平台条款为准（❓未核验原文） | 国内需实名/合规 |
| **Mubert** | ⚠️ 有限：**禁转售、禁上流媒体、禁 Content ID、禁入素材库** | 授权使用，非买断 | 适合 App/游戏内 BGM，不适合"发歌" |
| Soundraw | ✅ royalty-free + monetization | 订阅期内授权 | 取消订阅后的存续期 ❓ |
| Loudly | ✅ perpetual + 全球 + 可 monetize | 用户 | 含 legal guarantee |
| AIVA | ✅ 仅 **Pro** 档可"拥有完整版权" | Pro 档转移 | 免费档非商用 |
| **Meta MusicGen（Replicate/fal/HF 自托管）** | ❌ **CC-BY-NC-4.0** | — | **任何商用流水线都必须换掉** |
| LANDR | ✅（对输出不主张版权） | 用户 | 常规服务条款 |
| Suno | 付费可商用（条款 ❓未核验原文） | 以条款为准 | 免费档非商用 |

### D5. 速率限制（已核验的）

- **Stability**：150 req / 10 s；超限 429 + 封 60 s。✅
- **ElevenLabs**：按套餐的**并发**（Music：Free 0 / Starter 2 / Creator 2 / Pro 2 / Scale 5 / Business 5 / Enterprise 最高）；响应头带 `current-concurrent-requests` / `maximum-concurrent-requests`。✅
- **fal**：队列默认无长度上限（可用 `fal_max_queue_length` 自限），有优先级参数与重试配置。✅
- **Replicate**：按 token 的速率/并发限制（docs 有专页，❓具体数值未抄录）。
- **Lyria**：预览模型限流更严 + 区域限制（❓具体 QPM 未抄录）。

### D6. **"只能靠浏览器自动化（Playwright），脆弱"清单**

> 以下产品**没有**可用 API；任何 agent 接入都必须驱动浏览器 + 登录态。**明确标注：脆弱，不建议生产。**

| 产品 | 为什么脆弱 |
|---|---|
| **Suno** | 无官方 API；网页需登录 + 验证码 + 动态签名；第三方转售随时断供（kie.ai 已封 CN IP） |
| **Udio** | 无 API；且有版权诉讼/和解带来的功能波动 |
| **AIVA** | 无 API，仅网页导出 |
| **eMastered** | 无 API，仅网页 |
| **CloudBounce** | 无 API；且平台运营状态存疑 |
| **Splice** | 无内容 API |
| **海绵音乐** | 无官方 API，只有第三方壳 |
| **BandLab** | 私有 API + ToS 明文禁止自动化 |
| **Adobe Podcast Enhance（网页版）** | 网页路径脆弱；官方 agent 工具（`media_enhance_speech`）才是正路 |

---

## 汇总表

> 评分 = **agent 可用性**（1 不可用 → 5 开箱即用）。价格均为"每首/每次/每分钟"官方口径。

| 产品 / 模型 | 官方 API | 认证 | 关键端点 / SDK 形态 | 计费 | 输出 | 商用 | agent |
|---|---|---|---|---|---|---|---|
| Suno | ❌（2026-07 起仅合作方意向表） | — | 无；第三方 kie.ai / 自建 Playwright | 网页订阅；第三方按首 | mp3/wav | 付费可商用（❓条款） | **1** |
| Udio | ❌ | — | 无；社区逆向封装 | 网页订阅 | mp3/wav | 订阅制 | **1** |
| **ElevenLabs Music** | ✅ | `xi-api-key` | `POST /v1/music`（同步）、`/v1/music/plan` | **$0.15/min** + $1.50/finetune | mp3/pcm/opus | ✅ 近全商用 | **5** |
| **Stability Stable Audio 3.0 / 2.5** | ✅ | `Bearer sk-...` | `POST /v2beta/audio/stable-audio/text-to-audio` → `GET /v2beta/audio/results/{id}` | **8 credits = $0.08/次** | mp3/wav 44.1k | ✅ | **5** |
| Google Lyria 3 Clip / Pro | ✅（preview） | `x-goog-api-key` / GCP ADC | `lyria-3-clip-preview`、`lyria-3-pro-preview`（Gemini API / Vertex） | **$0.04 / $0.08 每首** | 音频（SynthID） | ✅ | **4** |
| Google MusicFX | ❌ | — | 消费级 App | 免费 | — | — | **1** |
| Replicate `meta/musicgen` | ✅ | `Bearer <token>` | `POST /v1/predictions` + 轮询 + webhook | $0.0014/s（p50 $0.047） | wav/mp3 | ❌ **CC-BY-NC** | **4** |
| Replicate `stability-ai/stable-audio-2.5` | ✅ | 同上 | 同上 | $0.20/产出 | 音频 | ✅ | **5** |
| fal `fal-ai/stable-audio-25/text-to-audio` | ✅ | `Key $FAL_KEY` | `POST queue.fal.run/{owner}/{app}` + webhook/SSE | **$0.2/次** | wav | ✅ | **5** |
| HF Inference Providers（MusicGen） | ⚠️ 不托管 | `Bearer hf_` | 无 text-to-audio 路由（`inferenceProviderMapping` 空） | — | — | 随权重 | **2** |
| HF Inference Endpoints | ✅（自托管） | `Bearer hf_` | 自定义 handler URL | 按小时（CPU $0.03/hr 起） | 自定义 | 随权重 | **2** |
| **Mureka V9.5** | ✅ | `Bearer` | `/v1/files/upload`、`/v1/song/remix`、`GET /v1/song/query/{task_id}` | **$0.5/首；¥3/首**（V8 $0.2/¥1.5） | mp3/wav/flac | ✅ | **4** |
| 天工 SkyMusic | ❓ | — | 能力已并入 Mureka | ❓ | — | ❓ | **2** |
| 海绵音乐 | ❌ | — | 第三方 skill 壳 | ❓ | mp3 | ❓ | **1** |
| ACE Music（官方） | ❌ | — | 仅第三方 Ace Data Cloud `/acemusic/audios` | 转售计费 | mp3 | 随转售 | **2** |
| Mubert | ✅ | API key | 官方 API（text/image-to-music、stems、webhooks） | API 套餐（$ ❓）；Render $11.67–$62.50/月 | mp3/WAV | ⚠️ **禁上流媒体/禁 Content ID** | **4** |
| AIVA | ❌ | — | 网页 | Pro 订阅 | mp3/wav/MIDI/PDF | ✅ 仅 Pro 拥有版权 | **1** |
| Soundraw | ✅ | API key | `POST https://soundraw.io/api/v3/` → `request_id` 轮询 | **$29.99/100 首；$300/1000 首** | mp3/wav + stems | ✅ royalty-free | **4** |
| Beatoven.ai | ✅（文档差） | API key | `POST /api/v1/tracks/compose` + 轮询（⚠️） | ❓ | mp3/wav | ✅ royalty-free | **3** |
| **Loudly** | ✅ + **官方 MCP** | API key / MCP | REST + `https://mcp.loudly.com`（`generate_track`/`remix_track`/`split_stems`/mastering） | 商务定制（❓） | lossless WAV + stems | ✅ perpetual | **5** |
| Tuney | ✅（B 端） | API key | FlexTrack API / Music Replacement API | ❓ | 音频 | ✅ B 端授权 | **3** |
| Lemonaide | ❌ | — | 插件/桌面 | 订阅 | MIDI | ❓ | **1** |
| **LANDR** | ✅ | Api Key | `POST /v1/master/single` → `/status` → `/download`；`/v1/webhook` | **$2.50/轨 起** | WAV/MP3 | ✅ | **5** |
| eMastered | ❌ | — | 网页 | 订阅/按轨 | WAV/MP3 | ❓ | **1** |
| CloudBounce | ❌ | — | 网页 | ~$4/轨 | WAV | ❓ | **1** |
| Soundtrap | ⚠️ 仅 Import API | 无（公开 GET） | `GET /publicapi/import/audio1/` | 订阅 | 工程内 | — | **2** |
| BandLab | ❌（私有 API） | Cookie/token | `bandlab.com/api/v1.3`（逆向，违约） | 免费/订阅 | — | ❓ | **1** |
| Splice | ❌ | — | — | 订阅 | 采样 | 授权随订阅 | **1** |
| Adobe Enhance Speech | ⚠️ 官方 agent 工具 | Adobe 账号 | `media_enhance_speech`（异步，自动回传） | ❓ | speech 轨 | 随 Adobe 条款 | **3** |
| Replicate（平台） | ✅ | `Bearer` | predictions + webhook | 按计算时间 | 任意 | 随模型 | **5** |
| fal.ai（平台） | ✅ | `Key` | queue + webhook + SSE + 定价 API | 按产出/按 GPU 秒 | 任意 | 随模型 | **5** |
| RunPod | ✅ | API key | Pod / Serverless `/runsync` `/status` | **$0.34/hr 起**（4090） | 任意 | 随模型 | **3** |
| Modal | ✅ | token | `@app.function` + `.spawn()` | 按秒（$3–$3.95/GPU-hr 档） | 任意 | 随模型 | **3** |

---

## 如果只能用网页 SaaS / 云 API 搭一条 agent 自动配乐流水线：2026 年当下最稳的 3 个组合

> 前提：**无人值守**（agent 自己跑完，不要人点网页）。因此排除 Suno / Udio / AIVA / eMastered / 海绵音乐 / BandLab。
> 成本口径：**每 100 条成品 / 月**，成品时长 2–3 分钟；母带按 LANDR $2.50/轨（如不需要母带，把该项删掉即可）。

### 组合 1（推荐给"商用交付 + 人声/结构可控"）：**ElevenLabs Music → LANDR API**

- **流水线**：LLM 产出 `composition_plan`（段落/风格/歌词/时长）→ `POST /v1/music`（同步拿 mp3/wav）→ LANDR `POST /v1/master/single` → webhook 回调 → 落库 + 响度校验。
- **为什么最稳**：唯一"官方 API + 明确商用授权文案 + 结构可控 + 有并发配额 + C2PA/ZRM"的组合；同步接口少一层轮询，故障面最小。
- **成本**（100 首 × 3 min）：
  - 生成：100 × 3 × $0.15 = **$45**
  - 母带：100 × $2.50 = **$250**
  - **合计 ≈ $295 / 月**（不做母带则 $45）
- **风险**：母带成本占 85%；长歌同步请求要设 ≥180 s 超时；并发只有 2（Starter/Creator/Pro），批量要排队。

### 组合 2（推荐给"大批量 BGM / 极致低成本"）：**Stability Stable Audio 3.0 →（可选）LANDR**

- **流水线**：prompt 模板化（场景 + 情绪 + BPM + 乐器）→ `POST /v2beta/audio/stable-audio/text-to-audio`（`duration=380` 一次拉满）→ 轮询 `/results/{id}` → 本地按段落切片/淡入淡出（ffmpeg）→ 需要精修才送 LANDR。
- **为什么最稳**：**flat $0.08/次，与时长无关**——这是全表最抗"时长通胀"的定价；异步 + 轮询语义简单；150 req/10 s 的限流对 agent 完全够用；训练数据为授权库，商用干净。
- **成本**（100 条）：
  - 生成：100 × $0.08 = **$8**
  - 抽样母带 20 条：20 × $2.50 = **$50**
  - **合计 ≈ $58 / 月**
- **兜底**：把 fal `fal-ai/stable-audio-25/text-to-audio`（$0.2/次）作为**第二通道**，Stability 直连 429/5xx 时切过去；代价是单价 2.5 倍。
- **风险**：人声弱（基本当器乐/BGM 用）；`duration` 上限 380 s；轮询拿到的是字节流要正确落盘。

### 组合 3（推荐给"中文歌 / 人声为主"）：**Mureka V9.5 → LANDR API**

- **流水线**：歌词/风格 → `POST /v1/song/remix` 或歌词生成歌曲接口（`n=2` 出双候选）→ `GET /v1/song/query/{task_id}` 轮询 → 选优 → LANDR 母带。
- **为什么最稳**：中文人声是硬需求时，Mureka 是**唯一有正规 Bearer API + 异步任务 + 明确按首计价**的中文产品；国内走 `platform.mureka.cn`（¥3/首），海外走 `api.mureka.ai`（$0.5/首），**双区域互为备份**。
- **成本**（100 首，海外价）：
  - 生成：100 × $0.5 = **$50**（国内 ¥3/首 ≈ ¥300）
  - 母带：100 × $2.50 = **$250**
  - **合计 ≈ $300 / 月**（不做母带 $50）
- **风险**：官方文档站反爬（403），**集成前必须人工打开文档确认参数**；版权归属条款需法务过一遍；分轨/转谱等附加接口按需另计。

### 备选（成本极限档，不适合当主力）

**Google Lyria 3 Pro（$0.08/整首）+ 自建响度归一**：100 首 = **$8**，是全表最低价。但它是 **preview 模型**、有区域/配额门槛、输出带 SynthID，**只适合"内部草稿/批量试听"**，不适合对外交付。

---

## 落地建议（给写代码的 agent）

1. **抽象一层 `MusicProvider`**：`submit(prompt|plan) -> job_id` / `poll(job_id)` / `fetch(url)`，把"同步"（ElevenLabs）和"异步"（Stability/Mureka/LANDR）都包成同一种形态；否则换供应商要重写流水线。
2. **幂等键**：提交时带自己的 `request_id` 落库，重试只重试"提交失败"，**绝不重试"已受理"**（Stability 成功才计费，但重复提交=重复扣费；Mureka `n=2` 会一次扣两首）。
3. **成本护栏**：每次生成前先算预估（ElevenLabs = 分钟数 × 0.15；Stability = 0.08；Mureka = 首数 × 0.5），超预算直接拒；月度累计写进日志。
4. **版权记账**：把 `provider / model / 生成时间 / 授权条款版本 / C2PA 或 SynthID 标记` 写进资产元数据——2026 年这是交付物的一部分（ElevenLabs 支持 C2PA，Google 强制 SynthID）。
5. **禁用清单写进代码**：`meta/musicgen`（CC-BY-NC）、Suno/Udio/BandLab 的浏览器自动化路径，**在 provider 注册表里标 `commercial_ok=false` 或 `stable=false`**，防止某个 agent 图省事接进去。

---

## 未查证 / 需人工确认清单（诚实标注）

| 项 | 状态 |
|---|---|
| Suno 服务条款中"自动化访问/抓取"的原文 | ❓ 未抓到（suno.com/terms 返回异常内容） |
| Udio 条款原文、UMG 和解后下载能力现状 | ❓ 未核验 |
| Mureka 版权归属条款、限流数值 | ❓ 官方文档站 403，仅拿到 blog/changelog |
| Beatoven 官方 API 文档（端点/计费） | ⚠️ 仅第三方 SDK 文档，官方站不可用 |
| Mubert API 美元单价 | ❓ 定价页动态渲染 + 区域本币 |
| Loudly / Tuney / Mubert API 具体单价 | ❓ 商务定制，未公开 |
| CloudBounce 是否仍在运营 | ❓ |
| 天工 SkyMusic 独立 API | ❓ 未找到官方开发者页面 |
| RunPod / Modal 各 GPU 型号精确小时价 | ❓ 页面动态渲染，只核验到档位量级 |
| Lyria 3.5 是否有公开 model id | ❓ 仅消费级产品出现 |
| MAGNeT 官方托管 | ❓ 未查到 |
| Stability / LANDR / Google 的 indemnity 逐条条款 | ❓ 未逐条核验 |
