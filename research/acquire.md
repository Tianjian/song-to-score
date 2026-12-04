# Linux/Ubuntu 音频「获取 → 入库 → 规范化」工具链对 AI coding agent 的友好度

> 目标：不问「人用起来爽不爽」，只问 **一个 agent 能不能无人值守地跑完「拿到音频文件 → 进库 → 统一格式/响度/标签」这一段，并且每一步都有可判定的成功/失败信号**。
> 环境基准：**Ubuntu 24.04.5 LTS (noble)**，本机实测（2026-12-03），Python 3.12.3，已装 **ffmpeg 6.1.1-3ubuntu5**（含 libmp3lame / libvorbis / libopus / flac / aac）。
> 约束：本轮**未安装任何软件、未登录任何账号、未下载任何版权内容**。对未安装的工具，证据来自 `apt-cache policy`、上游 README/源码、官方 API 文档，以及二手资料；所有推断都标了等级，**不要把 ⚠️/❓ 当成已验证事实**。
>
> 证据分级：✅ 本机实测 · 📄 官方文档/源码 · ⚠️ 二手资料或推断 · ❓ 未查证

---

## 0. 先看结论（TL;DR）

六条硬结论，值得先记住：

1. **「合法」和「全自动」在下载段几乎不重叠。** 有正经 API、能无人值守批量拉、许可条款允许商用的源，只有 **Jamendo（商用需挑 CC-BY 或另购授权）、Internet Archive（需逐条查 licenseurl）、Wikimedia Commons、ccMixter（只能挑 CC-BY）** 这四家。FMA 已关停 API 且禁止抓取，Pixabay 音乐没有 API 且明确禁止系统性批量下载，YouTube Audio Library 只能在 Studio 里手点。见 §A3。
2. **yt-dlp 仍是覆盖面最广的 CLI，但 2025-11 之后 YouTube 这条路变了。** 从 `2025.11.12` 起，完整 YouTube 支持需要**外部 JS 运行时**（推荐 Deno ≥ 2.0.0，Node ≥ 20）＋ `yt-dlp-ejs`；官方 wiki 明确写「YouTube 正在逐步强制 PO Token，yt-dlp 无法自行生成，必须外部提供」，并警告**用自己账号的 cookies 有被临时/永久封号的风险**。2026 年还要叠加 SABR／风控／`Sign in to confirm you're not a bot`。见 §A1。
3. **Ubuntu 仓库里的 yt-dlp 已经不能用于生产。** `apt-cache policy yt-dlp` 在 noble 上是 **2024.04.09-1**（backports 有 2025.08.11-1~bpo24.04.1），而上游稳定版是 **2026.11.23**。差两年半，YouTube 侧必坏。agent 必须用官方二进制或 `uv tool install yt-dlp`（README 甚至建议普通用户跟 nightly 通道）。见 §A1。
4. **入库段 beets 是唯一的 5 分选手，但它不吐 JSON。** `beet import -A -q` 可以完全无交互，`beet ls -f` 能输出任意分隔的字段，`beet info` 能 dump 任意文件的标签——但都是**文本/模板输出**，没有原生 JSON。而且 Ubuntu 仓库是 **1.6.0**，上游已到 **2.14.1**，差一个大版本。见 §B1。
5. **规范化段 ffmpeg 是 5 分，但它的退出码会骗人。** 本机实测：一个被截断的 FLAC，解码时报 `Decoding error: Invalid data found`，`ffmpeg -v error -i bad.flac -f null -` 仍然 **exit 0**；加 `-xerror` 也还是 **exit 0**；`ffprobe` 更是只看头部就返回 0。**agent 不能信 exit code，必须解析 stderr 或调用 `flac -t`。**见 §C3。
6. **所有「抓流媒体」工具给 agent 的默认策略都应该是「不做」。** streamrip / deemix 解密 Tidal/Qobuz/Deezer 的订阅流，违反订阅协议且可能触碰反规避条款；spotdl 从 YouTube 取音源且**码率上限 128 kbps**（YT Music Premium cookies 才 256）；music-dl 逆向国内平台接口。默认拒绝，只有人类明确确认「这是我有权使用的内容」才放行。见 §D3。

评分一览（5 = 可完全无人值守且默认合法；1 = 不该给 agent 用）：

| 分数 | 工具 |
|---|---|
| **5** | **ffmpeg / ffprobe**、**metaflac**、**rsgain**、**beets**、**Jamendo API** |
| **4** | yt-dlp、cyanrip、abcde、Internet Archive API、mutagen、id3v2、eyeD3、shntool、cuetools、lame/flac/opusenc |
| **3** | Wikimedia Commons API、ccMixter API、whipper、cdparanoia、fdupes、sox、you-get、bandcamp-dl |
| **2** | spotdl、FMA、Bandcamp 手动、Pixabay、mp3gain、scdl |
| **1** | streamrip、deemix、music-dl、MusicBrainz Picard、YouTube Audio Library、Uppbeat、Epidemic Sound |

---

## A. 下载 / 抓取

### A1. `yt-dlp`：能力最强，也是「对抗最前线」

**当前状态（2026-12-03）**：上游 stable **2026.11.23**（GitHub Releases API 实测），Unlicense，Python ≥ 3.11。发布通道分 stable / nightly / master；README 原话是 stable「often stale and prone to external breakage」，**nightly 才是推荐给普通用户的通道**。Ubuntu noble 仓库是 2024.04.09（backports 2025.08.11），不可用于 YouTube。

**核心命令**（选项均来自 README 原文）：

```bash
yt-dlp \
  -x --audio-format mp3 --audio-quality 0 \
  --embed-metadata --embed-thumbnail \
  -o '%(artist,uploader|Unknown)s/%(album,playlist_title|Singles)s/%(title)s [%(id)s].%(ext)s' \
  --download-archive archive.txt \
  --no-playlist \
  --limit-rate 2M --retries 10 --fragment-retries 10 --retry-sleep exp=1:30 \
  --print after_move:filepath \
  URL
```

- `-x --audio-format mp3`：`--audio-format` 支持 `best/aac/alac/flac/m4a/mp3/opus/vorbis/wav`；`--audio-quality` **0=最好、10=最差**（VBR），也可写 `128K` 这样的固定码率，默认 5。📄
- `--embed-metadata`：写入标题/艺人/日期等；`--embed-thumbnail`：内嵌封面（mp3 走 ffmpeg，m4a 可能还要 AtomicParsley）。两者在 README 的「Post-Processing」里；源码里 `EmbedThumbnail` 会自动打开 `writethumbnail`。📄
- `-o` 模板：字段如 `%(title)s`、`%(uploader)s`、`%(playlist_index)s`、`%(release_date>%Y)s`，支持 `,` 备选与 `|` 默认值。**取最终文件名要用 `--print after_move:filepath`**，因为后处理会改扩展名。📄
- 播放列表：默认整列表；`--no-playlist` 只取单条；`--download-archive FILE` 记录已下载 id，重复运行幂等；`--break-on-existing` / `--max-downloads` 控制断点。📄
- 限速/重试：`-r/--limit-rate`、`-R/--retries`（默认 10）、`--fragment-retries`、`--retry-sleep [http|fragment|extractor:]linear=…|exp=…`。📄
- cookies：`--cookies FILE`（Netscape 格式）或 `--cookies-from-browser chrome[:PROFILE]`，Linux 上 Chromium 系还要 keyring（`basictext/gnomekeyring/kwallet…`）；支持 brave/chrome/chromium/edge/firefox/opera/safari/vivaldi/whale。📄

**2025–2026 的平台对抗现状**（这段是本轮最重要的更新）：

| 时间 | 事实 | 来源 |
|---|---|---|
| 2025-11-12 | `yt-dlp 2025.11.12` 引入外部 JS 运行时；官方 issue #15012 宣布「完整 YouTube 支持需要 Deno ≥ 2.0.0 / Node ≥ 20 / QuickJS / Bun」；没有运行时则格式可用性受限且「expected to worsen」 | 📄 [issue #15012](https://github.com/yt-dlp/yt-dlp/issues/15012) |
| 2025-06（wiki 最后编辑） | 「YouTube 正在逐步强制 PO Token；**yt-dlp 无法生成，必须外部提供**」；默认会挑不需要 token 的 client，但部分格式/功能不可用；官方建议 `mweb` + PO Token；并警告**用账号 cookies 有被封号风险** | 📄 [Extractors wiki](https://github.com/yt-dlp/yt-dlp/wiki/Extractors) |
| 2026-11-23 | 该版本 changelog：新增 `ios_producer` client、临时 STS workaround、把 `web` 从默认 client 临时移除、`tv` 设为默认 player_js_variant——典型的「客户端轮换」对抗 | 📄 [release 2026.11.23](https://github.com/yt-dlp/yt-dlp/releases/tag/2026.11.23) |
| 2026（社区） | YouTube 从 DASH 迁往 **SABR**，部分 client 只返回 storyboard/图片或 403；社区对策是 `--extractor-args "youtube:player_client=tv,mweb"` | ⚠️ 二手博客/项目注释，未见官方文档 |

对应的 agent 命令要加两个开关（README 有 `--js-runtimes`、`--remote-components`）：

```bash
yt-dlp --js-runtimes deno --remote-components ejs:github \
       --extractor-args 'youtube:player_client=tv,mweb' … URL
```

⚠️ `ejs:github` 表示从 GitHub 拉取挑战求解脚本（可被墙/被限流）；`--remote-components ejs:npm` 是另一条路。本轮**没有实测**（本机无 yt-dlp）。

**对 agent 的返回值/退出码行为**（📄 源码 `yt_dlp/__init__.py` + `YoutubeDL.py`）：

| 退出码 | 含义 | agent 该怎么处理 |
|---|---|---|
| `0` | 全部成功 | 收 `--print after_move:filepath` 的路径 |
| `1` | 至少一条失败（`DownloadError`/`CookieLoadError`/`UnsafeExecExpansionError`）；**即使加了 `--ignore-errors`，只要有一条失败，最终仍是 1** | 当成「部分失败」，用 stderr/`--print` 逐条对账，不要整批重跑 |
| `2` | 参数错误（optparse） | 修命令，不要重试 |
| `100` | 自更新失败（`_download_retcode = 100`） | 换安装方式 |
| `101` | 下载被取消（`DownloadCancelled`，如 Ctrl-C/中断） | 可续跑，配合 archive |

**Agent 友好度**：`--dump-json`/`-J` 给结构化元数据，`--print after_move:filepath` 给最终路径，`--download-archive` 天然幂等，`--simulate` 可预检——**接口层面是 5 分**。扣到 4 分是因为：平台每天变、需要 JS runtime/PO token/cookies、失败原因高度非结构化（只能读 stderr 文本）。**合法性上它不是中立工具**：软件本身 Unlicense，但抓 YouTube 内容违反 YouTube ToS（见 §D3）。

---

### A2. 音乐专用下载器：逐个说清合法性风险与账号要求

> 统一前提：这些工具的技术共同点是「拿平台元数据 + 从另一个源取音频」，法律共同点是**几乎都同时违反两个平台的服务条款**。agent 默认策略见 §D3。

#### `spotdl`（Spotify 元数据 + YouTube 音源）

- 版本 **4.6.0**（2026-10-26，MIT）。`spotdl download URL`，支持 track/album/playlist/artist/搜索；`--user-auth` 仅用于「我保存的歌/我的歌单」。
- **音质硬上限：128 kbps**（YouTube 音源），只有 YT Music Premium 的 cookies 才能到 256 kbps（M4A/OPUS，需 `--cookie-file cookies.txt` + `--bitrate disable`）。README 明说「never downloads songs in a bitrate higher than 128kbps」。对「分离人声/伴奏」这种二创流水线，128 kbps 的码率会直接限制分离质量。
- 依赖 yt-dlp 抓 YouTube；README 也建议装 Deno（部分视频没有 Deno 会失败）。
- **账号要求**：公开 URL 不需要 Spotify 登录；「我的收藏」要 `--user-auth`。
- **合法性**：拿 Spotify 元数据 + 从 YouTube 下载音频，同时踩 Spotify ToS 和 YouTube ToS；README 自己写「Users are responsible for their actions… We do not support unauthorized downloading of copyrighted material」。**风险等级：高**。
- **评分 2**：CLI 很规整，但码率上限 + 双平台合规问题，不适合作为生产入口。

#### `streamrip`（Tidal / Qobuz / Deezer / SoundCloud）

- 版本 **2.1.0**（PyPI；GitHub 最新 release `v2.2.0`，2026-03-12，GPL-3.0），仍在维护（repo 5.1k stars，2026-08 有 push）。
- 能力：`rip url <qobuz/tidal/deezer URL>`、`rip search`、`rip lastfm <playlist>`；`--quality 0..4`（0=128k，2=CD 16/44.1，3=24/96，4=24/192）；内置数据库去重、并发限速、转码。
- **账号要求**：Tidal/Qobuz **必须 premium 订阅**（README 原文大写强调）；Deezer 免费号只能 128k。配置在 `rip config open`。
- **合法性**：它解密订阅流并落盘。这通常同时违反订阅协议（禁止下载/复制）与反规避条款（DMCA §1201 / 欧盟对应条款，因为绕过了 DRM 类保护）。**风险等级：极高**；常见后果是账号封禁、IP 封禁、支付方式被标记，情节严重可涉及民事。
- **评分 1**：技术上能跑，但「默认合法」为否，agent 不应调用。

#### `deemix`（Deezer ARL）

- 原项目（RemixDev）**2022-12 停止开发**，GitHub 原仓库现在 404；只剩社区 fork（`bambanah/deemix`、`DRAZY/deemix-remastered` 等）与第三方 Docker 镜像。⚠️
- 机制：粘贴 Deezer **ARL** cookie（等于账号凭证）→ 下载 128k/320k/FLAC（取决于账号）。
- **合法性**：同 streamrip，且**无人维护**意味着一旦 Deezer 改接口就坏，agent 会拿到不可诊断的失败。**风险等级：极高**。
- **评分 1**：默认拒绝；连「技术可用性」都不稳定。

#### `bandcamp-dl`

- PyPI 包名 `bandcamp-downloader`，版本 **0.0.17**，public domain。`bandcamp-dl URL`；`--artist` 可拉整张 discography；`--template`、`--embed-art`、`--embed-lyrics`、`--no-confirm`（自动确认，agent 友好）。
- **合法性要分情况**：
  - 艺人设置了 **name-your-price（含 0 元）** 或开启免费下载 → 下载是艺术家授权的，合法；
  - 付费专辑 → 工具抓的是页面上的流媒体/预览，**属于侵权**，也违反 Bandcamp 条款。⚠️（Bandcamp ToS 页面本轮被反爬挡住，未取到原文）
- **账号要求**：免费下载一般不需要登录。
- **评分 3**：技术上是好 CLI，但「这张专辑是否允许下载」必须逐张判断，agent 无法自行决定。

#### `you-get`

- 版本 **0.4.1743**（2025-01-04，MIT）。`you-get -i URL` 看格式，`--json` 输出摘要（README 明确说 **schema 不稳定**），`-o/-O` 控制目录/文件名，`-c cookies.txt` 传 cookie。
- 支持表里和音乐相关：**SoundCloud、Bandcamp、网易云音乐、酷狗、酷我、Mixcloud、Internet Archive、Freesound**。
- **合法性**：和 yt-dlp 同类——工具本身中立，抓什么由人决定。网易云/酷狗/酷我这些国内平台基本是**逆向接口**，风险更高。**评分 3**（仅限合法源；国内平台部分应按 1 分处理）。

#### `music-dl`（0xHJK，网易云/QQ/酷狗/咪咕…）

- GitHub 4.5k stars，MIT，最后一次 push 2025-08。中文 README：从网易云、QQ、酷狗、百度、虾米、咪咕搜索并下载。
- **合法性**：直接调用各平台未公开接口，绕过会员/DRM；**风险极高**，且虾米已停服、接口大面积失效。**评分 1**，agent 不使用。

#### SoundCloud 下载

- 路线一：`yt-dlp <soundcloud URL>`（支持，但同样违反 SoundCloud ToS）；
- 路线二：`scdl`（仓库已迁到 `scdl-org/scdl`）；
- **合法做法**：只下艺人**开启了官方 Download 按钮**的曲目（页面会显示 Download），此时是艺人授权；其余一律视为未授权。**评分 2**。

---

### A3. 合法/授权来源（这条是给 agent 的默认路径，重点）

> 判据不是「能不能下」，而是：**有没有 API、能不能批量、许可证字段是否机器可读、是否允许商用/改编**。对「二创」流水线，**ND（禁止演绎）必须直接排除**，因为二创本身就是演绎。

#### ① Jamendo —— 唯一「API + 许可证字段 + 商业授权通道」都齐的源

- API v3.0，`https://api.jamendo.com/v3.0/tracks/?client_id=…&format=json`。需要注册 app 拿 `client_id`；非商业 app **35,000 请求/月**，商业使用要走 [Jamendo Licensing](https://licensing.jamendo.com/)（API 里有 `prolicensing` / `probackground` 过滤）。📄
- 关键字段（官方文档原文）：`audiodownload`、**`audiodownload_allowed`**（2021-02 起返回，艺人可关掉下载）、`license_ccurl`、`audioformat` / `audiodlformat`（`mp31/mp32/ogg/flac`）、`include=licenses`。
- 批量：`limit` 最大 200/页，用 `offset` 翻页；返回 `headers.results_count`。
- **注意**：Jamendo 上大量曲目是 **CC BY-NC**（非商用）或 **CC BY-ND**（禁止演绎）。做二创必须客户端过滤：`ccnc=false` 且 `ccnd=false`。另外，`prolicensing=true` **只是筛出「可购买商业授权」的曲目，不等于你已经拿到授权**；真正商用仍要在 licensing.jamendo.com 购买对应的 single-track / background 授权。

```bash
# 只取「允许下载 + 允许商用 + 允许改编」的器乐轨
curl -sG 'https://api.jamendo.com/v3.0/tracks/' \
  --data-urlencode "client_id=$JAMENDO_CLIENT_ID" \
  --data-urlencode 'format=json' --data-urlencode 'limit=200' \
  --data-urlencode 'include=licenses' \
  --data-urlencode 'audioformat=mp32' --data-urlencode 'audiodlformat=flac' \
  --data-urlencode 'ccnc=false' --data-urlencode 'ccnd=false' \
  --data-urlencode 'vocalinstrumental=instrumental' \
| jq -r '.results[] | select(.audiodownload_allowed)
         | [.id, .name, .artist_name, .license_ccurl, .audiodownload] | @tsv'
```

⚠️ `ccnc` / `ccnd` 这类布尔过滤的**实际语义**（是「排除 NC」还是「只看 NC」）建议先 `limit=3&format=jsonpretty` 抽查确认，别直接拿一页结果当结论。

#### ② Internet Archive —— 量大、无需 key、许可证可查

- `advancedsearch.php` 支持 JSON、按 collection/licenseurl 过滤；`/metadata/<id>` 给逐文件清单与 `licenseurl`。无需 API key，但要克制频率。📄（本轮实测通了：`collection:audio_music AND licenseurl:*creativecommons*` 有 98,705 条）
- 风险点：**同一 item 里每首曲子的许可可能不同**，而且 `licenseurl` 可能缺失（缺失=未知=不可用）。很多现场录音（etree）是艺人授权可流通的，但商用仍要逐个看。

```bash
curl -s 'https://archive.org/advancedsearch.php?q=collection%3Aaudio_music+AND+licenseurl%3A%28*creativecommons.org*%29&fl%5B%5D=identifier&fl%5B%5D=licenseurl&rows=100&output=json' \
| jq -r '.response.docs[] | [.identifier, .licenseurl] | @tsv'
curl -s "https://archive.org/metadata/$ID" \
| jq -r '.metadata.licenseurl, (.files[] | select(.format=="Flac") | .name)'
```

#### ③ Wikimedia Commons —— 许可最干净，但「音乐」不是它的主项

- MediaWiki API：`action=query&generator=search&gsrnamespace=6&prop=imageinfo&iiprop=url|extmetadata`，`extmetadata` 里有 `LicenseShortName`、`LicenseUrl`、`Artist`、`Credit`。📄（本轮实测：`incategory:"Audio files" piano` 能搜到 wav/mid）
- 特点：Commons 只收自由许可（CC BY / CC BY-SA / CC0 / PD），所以**许可字段可信度高**；但曲库以「示例音频、历史录音、MIDI 转换」为主，不适合当商用配乐库。
- **坑**：CC BY-SA 有传染性（二创成果要同许可发布）；CC BY 要署名。**评分 3**。

#### ④ ccMixter —— 适合 remix，但要看清 ccPlus / NC

- 查询 API：`https://ccmixter.org/api/query?datasource=uploads&search=…&limit=20&f=json`（本轮实测返回 JSON）。📄
- 字段里有 `upload_tags`（含 `non_commercial`）、`upload_extra.ccplus`（**ccPlus = 可另购商业授权**），以及许可相关字段（`license_name` / `license_url`，实际字段名以响应为准）。
- 默认大量是 **CC BY-NC**：非商用可 remix，商用不行；要商用就找 `ccplus` 或逐个谈。**评分 3**。

#### ⑤ Free Music Archive（FMA）—— 已关 API，且明确禁止抓取

- 官方 App developers 页原文：**「FMA used to have an API … we unfortunately had to shut down our API」**；禁止 hotlink；未经批准**不允许把搜索请求转发到其搜索引擎、不允许 scrape 返回的 HTML**；允许的是「把音乐托管到你自己的服务器并遵守 CC 许可」。📄
- 结论：**不是 agent 可用的批量源**。只能人工下载后入库。**评分 2**。

#### ⑥ Bandcamp 免费下载 —— 没有 API，靠页面

- 艺人可设「name your price」并把价格填 0，此时页面提供免费下载（含 mp3/flac 选择）；这是**艺术家授权**。
- 没有公开 API；`bandcamp-dl` 能抓，但**无法区分「免费授权」与「付费专辑的流」**，所以必须人工确认每一张。**评分 2**（人工确认后才能用）。

#### ⑦ YouTube Audio Library —— 只能手点，且许可是「给 YouTube 视频用」

- 官方帮助：Audio Library **只在 YouTube Studio 内**（`youtube.com/audiolibrary`），点 Download 拿 MP3；部分曲目是 CC BY，**必须在视频描述里署名**；使用 Audio Library 音乐的视频会显示「此视频中的音乐」但不会被 Content ID 主张。📄
- **没有公开 API**，不能批量；许可范围也主要是「用在 YouTube 视频里」，不等于「可自由拿去做音乐发行/商用二创」。**评分 1**。

#### ⑧ Pixabay Music —— 有音乐，但 API 只覆盖图片/视频

- API 文档只有 `/api/`（images）和 `/api/videos/` 两个端点，**没有 music 端点**；文档还明确「**Systematic mass downloads are not allowed**」「API 是给人用的，不要发大量自动查询」。📄（本轮实测确认）
- 许可：Pixabay Content License，可商用、一般无需署名，但**禁止把原样内容再分发**（要改造）。**评分 2**：只能人工/半自动，且不能批量。

#### ⑨ Uppbeat / Epidemic Sound —— 订阅制，无公开 API

- Uppbeat：免费层要求**署名 + 回链**，付费层免署名；无公开 API（本轮被 Vercel 反爬挡住，未取到条款原文 ⚠️）。
- Epidemic Sound：订阅制，按频道/项目授权，**不提供公开下载 API**，且明确不允许把音乐单独再分发。⚠️
- 两者都**不适合 agent 自动化**，只能人工下载后进库。**评分 1**。

---

### A4. 本地抓轨（CD → FLAC）

> 前提：有光驱、有实体 CD。CI/无头服务器通常没有 `/dev/sr0`，这一段的「无人值守」是「有盘时无人值守」。

| 工具 | 定位 | agent 关键点 |
|---|---|---|
| **abcde** 2.9.3 | shell 脚本式全流程：查 CDDB/MusicBrainz → 抓 → 编码 → 打标 → 移动 → ReplayGain | `-N` 非交互、`-n` 不查 CDDB（用模板）、`-o flac,mp3`、`-a read,encode,tag,move,replaygain`、`-B` 内嵌封面；依赖 cdparanoia/icedax + 编码器 + `cd-discid`。**有 CD 时最像「一条命令跑完」** |
| **whipper** 0.10.0 | 精度优先：检测 offset、Test&Copy、AccurateRip 校验、MusicBrainz 元数据、批量 | `whipper drive analyze` / `whipper offset find` / `whipper cd rip`；但**元数据要人工确认**，配置 `unknown=True` 可减少交互；依赖 cd-paranoia + cdrdao + GObject 一堆依赖，安装最重 |
| **cyanrip** 0.9.2 | 现代 C 实现，一键抓轨 + 编码 + 打标 + AccurateRip/EAC CRC + ReplayGain + 封面 | 最像「给 agent 设计的抓轨器」：`-I` 只打印 CD 信息、`-J` 只出 CUE、`-o flac,mp3`、`-s <offset>`、`-N` 关 MB 查询、`-Q` 完成后弹盘；多 release 时用 `-R` 指定 |
| **cdparanoia** 3.10.2 | 最底层抓轨，只出 WAV | `cdparanoia -B -d /dev/sr0` 按轨切成 `track#.wav`；`-Z` 关掉全部校验（不要用）；`-w` 是输出 WAV（本来就是默认）；**不打标、不编码**，适合当 cyanrip/abcde 的后端 |

实测/文档要点：
- `cyanrip` 的 `-s` 是**采样点 offset**（与 EAC 相同），不是毫秒；拿不准就用 `-f` 自动找 offset（需要一张 AccurateRip 有记录的盘）。📄
- `abcde` 的 `-N` 只是「不问用户」，但 `-n`（不查 CDDB）会要求编辑模板；无人值守更稳的是配好 `CDDBMETHOD=musicbrainz` + `INTERACTIVE=n` + 一个固定的 `abcde.conf`，再跑 `abcde -N -o flac`。⚠️（未实测）
- 三个工具都**没有 JSON 输出**；可解析的是 cyanrip 的 `-I`/log、abcde 的 log、whipper 的 YAML log。**评分**：cyanrip 4、abcde 4、whipper 3、cdparanoia 3。

---

## B. 入库与元数据

### B1. `beets`：库管理的「事实标准」，但输出不是给机器看的

- 版本：上游 **2.14.1**（2026-09-17）；Ubuntu noble 仓库 **1.6.0-8**。差一个大版本，2.x 的配置/插件行为有变化，agent 脚本要锁版本。
- 核心命令（📄 [CLI 文档](https://beets.readthedocs.io/en/stable/reference/cli.html)）：

```bash
# 1) 不联网、不自动匹配，直接用现有标签入库（最快、最可预测）
beet import -A -q -C /incoming/album

# 2) 走 MusicBrainz 自动匹配，全程不问人；匹配不上就 as-is
beet import -q -l import.log --quiet-fallback asis /incoming/album

# 3) 隔离库（CI 里不要污染 ~/.config/beets）
beet -l /work/lib.db -d /work/music import -A -q /incoming
```

- `-A` = **don't autotag**（用现有标签）；`-q` = quiet，遇到本该询问的地方走 `quiet_fallback`（默认 `skip`，悲观）；`-C` = 不复制；`-W` = 不写标签；`-p/-P` = 自动回答「继续上次导入吗」。📄
- **模板重命名**：路径由配置里的 `paths:`（另有 `singleton_path`、`va_name` 等）决定，例如 `paths: $albumartist/$album%aunique{}/$track - $title`；导入时按模板落盘，之后改完标签用 `beet move` 重排。`beet modify -a` 改元数据 + `beet move` 是「先改后搬」的组合拳。📄
- 查询/导出：`beet ls -f '$artist | $title | $path'`（分隔符自己定，模板里用字面字符最稳）、`beet ls -a year:1990..1999`、`beet info -i title,mb_trackid file.flac`（`info` 是插件，支持 `-i` 过滤键、`-f` 模板、`-s` 汇总）。📄
- **没有 JSON**：`beet info` 的文档里没有 `-j`；要结构化只能自己用模板拼 TSV/JSON，或 `import beets.library` 写 Python。这是它从 5 分里唯一的缺口（但仍是入库段最高分）。
- 插件（对这条流水线有用的）：`fetchart`（抓封面）、`embedart`（写进文件）、`lyrics`（抓歌词）、`replaygain`（见 B3）、`duplicates`（查重）、`mbsync`（按 MBID 同步元数据）、`scrub`（清脏标签）、`zero`（清空）、`convert`（转码）。
- **MusicBrainz 限流**：官方按 User-Agent + 源 IP 限流（社区惯例约 1 req/s），大批量导入会明显变慢；beets 自身会排队。📄/⚠️
- 退出码：beets 对「有专辑被 skip」通常仍返回 0（只写日志），**agent 不能靠 exit code 判断导入完整性**，要解析 `-l` 日志或事后 `beet ls` 对账。⚠️（未实测）

**评分 5**（CLI 完整、可无交互、可隔离库、插件生态全；扣分项是没有 JSON，但可用模板弥补）。

### B2. 标签读写：`mutagen` / Picard / id3v2 / eyeD3 / metaflac

| 工具 | 形态 | 适用 | agent 要点 |
|---|---|---|---|
| **mutagen** 1.48.1 | Python 库（+ `mid3v2`/`mid3cp`/`mid3iconv`/`mutagen-inspect` CLI） | 任意格式、任意自定义帧 | 最适合写自定义 `LICENSE`/`SOURCE` 标签；`easy=True` 走通用键，`easy=False` 可写 TXXX/VC 任意帧；`mid3v2 -l` 列标签、`--picture` 加封面 |
| **MusicBrainz Picard** | GUI（Qt） | 人工精修、 AcoustID 指纹匹配 | **CLI 参数只用来「启动 GUI 并加载文件」**：`-e COMMAND` 是启动时执行脚本命令，不是无头批处理；2.9+ 还有单实例模式，多开会把文件转给已有窗口。无头服务器通常要 `xvfb-run` 或 `QT_QPA_PLATFORM=offscreen`，且不是稳定 API。**评分 1** |
| **id3v2** 0.1.12 | C CLI，只写 ID3 | MP3 | `id3v2 -l`、`-a/-t/-A/-y/-T`、`--add-image cover.jpg:FRONT_COVER`；快、无依赖，但只管 MP3 |
| **eyeD3** 0.9.9（Ubuntu 0.9.7） | Python CLI + 库 | MP3/ID3 | `eyeD3 -a Artist -A Album -t Title -n 2 f.mp3`；`--add-image`；**JSON 输出是插件**（`json` plugin），默认文本，需要显式启用 ⚠️ |
| **metaflac** 1.4.3 | C CLI，FLAC 专用 | FLAC | `--list --block-type=VORBIS_COMMENT`、`--show-tag=ARTIST`、`--set-tag=LICENSE=CC-BY-4.0`、`--import-picture-from=cover.jpg`、`--add-replay-gain`；**零依赖、退出码可靠**，FLAC 流水线首选 |

**评分**：metaflac 5、mutagen 4、id3v2 4、eyeD3 4、Picard 1。

### B3. 封面 / 歌词 / ReplayGain

- **封面（ffmpeg）**：mp3 走 ID3 APIC，flac 建议 `metaflac --import-picture-from`。ffmpeg 通用写法：

```bash
ffmpeg -i in.mp3 -i cover.jpg -map 0:a -map 1:v -c:a copy -c:v mjpeg \
  -id3v2_version 3 -metadata:s:v title='Album cover' -metadata:s:v comment='Cover (front)' out.mp3
```

- **歌词**：beets `lyrics` 插件（多后端）或直接写 `USLT`/`LYRICS` 标签；没有「官方歌词 API」，抓取有版权风险（歌词本身受版权保护，批量抓取要谨慎）。⚠️
- **`mp3gain` 1.6.2**：ReplayGain **1.0** 思路。默认只把推荐增益写进 MP3 的 **APE 标签**（播放器支持才生效）；只有加 `-r/-a/-g/-l` 才会**直接改 MP3 数据**（仍是无损、不解码重编码）。老代码有 CVE-2019-18359（beets 文档明确说 mp3rgain 修了它）。**不推荐给 agent**；Ubuntu 仍提供 1.6.2。**评分 2**。
- **`rsgain` 3.8（Ubuntu 3.4）**：ReplayGain **2.0**，**只写标签不动音频**，默认目标 -18 LUFS，`easy` 模式递归扫库，`-O` 输出 TSV 日志，`-S` 跳过已有标签，`-m MAX` 多线程，`custom` 模式给脚本用；Opus 有专门 `-o` 模式（R128 vs ReplayGain）。📄 [README](https://github.com/complexlogic/rsgain)

```bash
rsgain easy -m MAX -O /music/library     # 递归扫描，每目录写 replaygain.csv
rsgain custom -a -s i track1.flac track2.flac   # 脚本式，专辑增益
```

**评分**：rsgain 5、ffmpeg（封面）5、mp3gain 2。

### B4. 去重 / 校验 / 整轨分轨

- **`fdupes` 1:2.3.0**：`fdupes -r -S dir/` 列重复（带大小）；`-1` 是**单行输出**（`--sameline`，不是「只留第一个」）；`-d` 交互删除；`-dN` 保留每组第一个、其余**无提示删除（危险）**。**没有 JSON**，输出是文本块，agent 要自己解析。**评分 3**。
- **`shntool` 3.0.10**：`shntool info f.flac`、`shntool len *.flac`（校验时长/大小）、`shntool split -f album.cue -t '%n - %p - %t' -o flac album.flac`（整轨 → 单曲）、`shntool join`、`shntool md5`。需要 flac 等 helper 在 PATH。📄
- **`cuetools` 1.4.1（Ubuntu）**：**注意，这不是 Windows 的 CUETools 抓轨器**，而是 `cueconvert / cuebreakpoints / cueprint / cuetag` 这组 CUE 工具。📄（apt 描述原文）
  - 经典分轨组合：`cuebreakpoints disc.cue | shnsplit disc.flac`，再用 `cuetag disc.cue split-track*.flac` 回填标签。
  - 没有 JSON；`cueprint` 是文本。**评分 4**。
- **`flac -t`**：FLAC 完整性校验的黄金标准（解码全文件并报错），比 ffmpeg 的 exit code 可靠。**没有装**，但属于 `flac` 包。⚠️

---

## C. 转换与规范化

### C1. `ffmpeg`：编码与容器

本机实测可用编码器：`libmp3lame`、`libvorbis`、`libopus`、`flac`、`aac`（`ffmpeg -encoders`）。

| 目标 | 推荐命令 | 说明 |
|---|---|---|
| MP3 VBR | `ffmpeg -i in.flac -c:a libmp3lame -q:a 0 out.mp3` | `-q:a 0` = LAME `-V0`，约 220–260 kbps；`-q:a 2` 约 190 kbps |
| MP3 CBR | `ffmpeg -i in.flac -c:a libmp3lame -b:a 320k out.mp3` | 兼容性最好，体积大 |
| FLAC | `ffmpeg -i in.wav -c:a flac -compression_level 8 out.flac` | 无损；`-sample_fmt s16` 可固定 16bit |
| Opus | `ffmpeg -i in.wav -c:a libopus -b:a 160k -vbr on out.opus` | 低码率优于 MP3；`opusenc --bitrate 160` 等价 |
| Vorbis | `ffmpeg -i in.wav -c:a libvorbis -q:a 6 out.ogg` | `oggenc -q 6` 等价 |

**采样率/位深**：只在必要时重采样（`-ar 44100` / `-ar 48000`）；分离人声/伴奏建议保持源采样率，别为了「统一」把 48k 降到 44.1k。`-sample_fmt s16` 固定 16bit，`s32` 保留 24bit 源。**位深不要盲目升**：16→24 不会增加信息。

**元数据**（本机实测 ✅）：

```bash
# 转码并把源标签全带过去
ffmpeg -i out.flac -map_metadata 0 -c:a libmp3lame -q:a 0 out.mp3
# 只改容器、不重编码
ffmpeg -i in.flac -c:a copy -map_metadata 0 out.mka
# 清空元数据
ffmpeg -i in.flac -map_metadata -1 -c:a copy out.flac
```

实测结果：`-map_metadata 0` 把 `title/artist/album/date` 原样带进 mp3；ffprobe 读回一致。

**批量脚本**（对 agent 最稳的形态：逐文件、逐条 JSON 日志、失败不中断）：

```bash
#!/usr/bin/env bash
set -uo pipefail
in_dir=$1; out_dir=$2; log=$3
mkdir -p "$out_dir"
find "$in_dir" -type f \( -iname '*.flac' -o -iname '*.wav' -o -iname '*.mp3' \) -print0 |
while IFS= read -r -d '' f; do
  b=$(basename "${f%.*}")
  if ffmpeg -nostdin -hide_banner -loglevel error -y -i "$f" \
       -map_metadata 0 -c:a libmp3lame -q:a 0 "$out_dir/$b.mp3" 2>"$out_dir/$b.err"; then
    jq -nc --arg src "$f" --arg out "$out_dir/$b.mp3" --arg st ok \
      '{src:$src,out:$out,status:$st}' >> "$log"
  else
    jq -nc --arg src "$f" --arg err "$(cat "$out_dir/$b.err")" --arg st fail \
      '{src:$src,status:$st,err:$err}' >> "$log"
  fi
done
```

**评分 5**：参数稳定、格式覆盖全、`-f null -` 可做试运行；唯一缺点是退出码语义（见 C3）。

### C2. `loudnorm` 两遍法（响度规范化）

`loudnorm` 是 EBU R128 响度归一化滤镜，推荐两遍：第一遍测量（输出 JSON 到 stderr），第二遍带 `measured_*` 做线性归一化。

**第一遍（本机实测 ✅）**：

```bash
ffmpeg -hide_banner -nostats -i in.flac \
  -af loudnorm=I=-16:TP=-1.5:LRA=11:print_format=json -f null -
```

实测输出（3 秒 440Hz 正弦，音量 0.3）：

```json
{
  "input_i" : "-32.25", "input_tp" : "-28.52", "input_lra" : "0.00",
  "input_thresh" : "-42.25", "output_i" : "-15.95", "output_tp" : "-12.27",
  "output_lra" : "0.00", "output_thresh" : "-25.95",
  "normalization_type" : "dynamic", "target_offset" : "-0.05"
}
```

**第二遍（本机实测 ✅）**：

```bash
ffmpeg -i in.flac \
  -af "loudnorm=I=-16:TP=-1.5:LRA=11:measured_I=-32.25:measured_TP=-28.52:\
measured_LRA=0.00:measured_thresh=-42.25:offset=-0.05:linear=true:print_format=summary" \
  -ar 44100 -sample_fmt s16 out.flac
```

**两个实测坑**（很重要）：

1. **`loudnorm` 内部会升到 192 kHz**：第一遍的 null 输出显示 `pcm_s16le, 192000 Hz`；第二遍如果不写 `-ar 44100`，输出会变成 192k（或按编码器默认）。务必显式指定目标采样率。
2. **第二遍的 FLAC 变成了 24bit**（`bits_per_raw_sample: 24`）：loudnorm 输出 float，flac 编码器按 24bit 存。要 16bit 就显式 `-sample_fmt s16`。

**两条路线的区别**（agent 必须先选对）：

- `loudnorm` = **改音频**（不可逆），适合「交付母带/统一听感」；
- `rsgain` / ReplayGain = **只写标签**（播放器自己调音量），适合「入库保真、随时可回退」。
  「二创流水线」的素材入库建议 **只打 ReplayGain 标签，不改音频**；真正要交付的成品再做 loudnorm。

**评分 5**（但必须配 JSON 解析；`print_format=json` 走 stderr，不是 stdout）。

### C3. 时长 / 静音 / 损坏检测（以及「退出码不可信」这个坑）

**`ffprobe` JSON（本机实测 ✅）**：

```bash
ffprobe -v error -show_format -show_streams -of json in.flac
# 只要关键字段，避免大 JSON
ffprobe -v error -select_streams a:0 \
  -show_entries stream=codec_name,sample_rate,channels,bits_per_raw_sample:format=duration,bit_rate \
  -of json in.flac
```

**静音检测（本机实测 ✅）**：2 秒正弦 + 2 秒静音，`silencedetect=noise=-40dB:d=0.8` 输出：

```
[silencedetect @ …] silence_start: 1.99998
[silencedetect @ …] silence_end: 4 | silence_duration: 2.00002
```

可用于「结构识别切割」前的空白段修剪，或检测整轨是否为静音（`silence_duration ≈ duration` → 坏文件）。

**损坏检测：exit code 会骗人（本机实测 ✅，这是本轮最实用的发现）**：

| 场景 | 命令 | 退出码 |
|---|---|---|
| 截断的 FLAC，解码报 `Decoding error` | `ffmpeg -v error -i bad.flac -f null -` | **0** |
| 同上，加 `-xerror` | `ffmpeg -v error -xerror -i bad.flac -f null -` | **0** |
| 同上，加 `-err_detect +crccheck+bitstream+buffer` | 同上 | **0** |
| 文件不存在 | `ffmpeg -v error -i nope.flac -f null -` | **254** |
| 文件不存在 | `ffprobe -v error -show_format nope.flac` | **1** |
| 截断文件 | `ffprobe -v error -show_format bad.flac` | **0**（只读头） |

结论：**agent 必须同时看 stderr 和输出**，可靠做法：

```bash
# 1) 全解码 + 捕获 stderr，有任何 error 就判坏
err=$(ffmpeg -nostdin -v error -i "$f" -f null - 2>&1 >/dev/null) || true
[ -n "$err" ] && echo "BAD: $f :: $err"

# 2) FLAC 用 flac -t（更权威）
flac -t "$f"
```

**`sox stat`**：`sox file -n stat` 输出文本统计（Samples read / Length / Maximum amplitude / RMS amplitude / Rough frequency / Volume adjustment 等），适合做「响度/峰值/长度」的二次校验；**没有 JSON**，本机未装（`apt-cache policy sox` 有 14.4.2），未实测输出格式 ⚠️。

**评分**：ffprobe 5、ffmpeg 检测 4（要绕过 exit code）、sox 3。

---

## D. 关键判断

### D1. 总表：工具 | 用途 | 账号/cookie | 合法性风险 | 批量 | 退出码/JSON 反馈 | agent 评分

> 评分 = 「默认合法 + 可无人值守 + 反馈可解析」的综合分，不是纯技术分。
> 法律风险栏：低 = 公开授权源；中 = 取决于内容/平台；高 = 违反平台条款；极高 = 违反订阅协议/反规避。

| 工具 | 用途 | 账号/cookie | 合法性风险 | 批量 | 退出码/JSON 反馈 | 分 |
|---|---|---|---|---|---|---|
| **yt-dlp** 2026.11.23 | 通用下载/抽音频 | YouTube 常需 cookies；PO token 外部提供 | **高**（YouTube ToS + 版权） | 强（playlist + archive） | 0/1/2/100/101；`-J`/`--print` 结构化 | 4 |
| **spotdl** 4.6.0 | Spotify 元数据 + YouTube 音源 | 公开 URL 不需登录；收藏需 `--user-auth` | **高**（双平台 ToS），码率≤128k | 强（playlist/album/artist） | 文本进度；失败非结构化 | 2 |
| **streamrip** 2.1/2.2 | Tidal/Qobuz/Deezer 下载 | **必须 premium 订阅** | **极高**（解密订阅流） | 强（album/playlist/discography） | 文本；数据库去重 | 1 |
| **deemix** | Deezer（ARL） | **必须 Deezer 账号 ARL** | **极高**；原项目 2022-12 停更、仓库已下架 | 中（fork 质量不一） | 不可靠 | 1 |
| **bandcamp-dl** 0.0.17 | Bandcamp 下载 | 免费下载一般免登录 | **中**（免费=合法；付费专辑=侵权） | 强（`--artist` 全量） | 文本；`--no-confirm` 可自动 | 3 |
| **you-get** 0.4.1743 | 通用下载（含 SoundCloud/Bandcamp/网易云） | `-c cookies.txt` | **中–高**（看源；国内平台=高） | 中（无 archive 幂等） | `--json` 但 schema 不稳定 | 3 |
| **music-dl** | 网易云/QQ/酷狗… | 部分要登录 | **极高**（逆向接口） | 中 | 文本；接口常失效 | 1 |
| **scdl** | SoundCloud | 可选 cookie | **中**（仅官方 Download 曲目合法） | 中 | 文本 | 2 |
| **Jamendo API** | 合法音乐库 | `client_id`（免费注册） | **低**（CC/商业授权可查） | 强（200/页 + offset） | JSON + `license_ccurl` + `audiodownload_allowed` | 5 |
| **Internet Archive** | 公共领域/CC/现场录音 | 无 | **低–中**（逐条看 licenseurl） | 强（advancedsearch + metadata） | JSON | 4 |
| **Wikimedia Commons** | 自由许可音频 | 无 | **低**（自由许可） | 中（API 分页） | JSON（extmetadata） | 3 |
| **ccMixter API** | remix 素材 | 无 | **低–中**（NC/ccPlus 要看） | 中 | JSON | 3 |
| **FMA** | 独立音乐 | 无 | **中**（已关 API、禁止抓取） | 弱（人工） | 无 | 2 |
| **Bandcamp（手动）** | 免费/name-your-price | 无 | **中**（逐张确认） | 弱 | 无 | 2 |
| **YouTube Audio Library** | YouTube 视频配乐 | YouTube 账号 | **低**（但仅限 YouTube 用途） | 无 API（手点） | 无 | 1 |
| **Pixabay Music** | 免版税音乐 | API key（仅图片/视频） | **低**（禁止批量） | 无音乐 API | JSON（图片/视频） | 2 |
| **Uppbeat** | 免版税音乐 | 订阅 | **低**（署名/订阅） | 无 API | 无 | 1 |
| **Epidemic Sound** | 订阅音乐库 | 订阅 | **低**（订阅授权） | 无 API | 无 | 1 |
| **abcde** 2.9.3 | CD 抓轨全流程 | 无（CDDB 可选） | **低**（自购 CD） | 强（整盘） | 文本 log；exit 不可靠 ⚠️ | 4 |
| **whipper** 0.10.0 | 高精度 CD 抓轨 | 无 | **低** | 强（批量） | YAML log；交互确认多 | 3 |
| **cyanrip** 0.9.2 | 一键抓轨+编码+打标 | 无 | **低** | 强 | 文本 log；`-I`/`-J` 可预检 | 4 |
| **cdparanoia** 3.10.2 | 底层抓轨 | 无 | **低** | 中（按轨） | 文本 | 3 |
| **beets** 2.14.1 | 入库/匹配/重命名/插件 | 无（MusicBrainz 匿名） | **低** | 强（目录级） | 文本/模板；**无 JSON** | 5 |
| **mutagen** 1.48.1 | 标签读写库 | 无 | **低** | 强（代码级） | Python 对象/`mid3v2 -l` 文本 | 4 |
| **Picard** | GUI 标签精修 | 无 | **低** | 弱（无头难） | 无 | 1 |
| **id3v2** 0.1.12 | MP3 标签 | 无 | **低** | 强 | 文本；exit 可靠 | 4 |
| **eyeD3** 0.9.9 | MP3 标签/信息 | 无 | **低** | 强 | 文本；JSON 插件可选 | 4 |
| **metaflac** 1.4.3 | FLAC 标签/封面/RG | 无 | **低** | 强 | 文本；**exit 可靠** | 5 |
| **mp3gain** 1.6.2 | ReplayGain 1.0（默认写 APE 标签，可改数据） | 无 | **低**（但有 CVE-2019-18359） | 中 | 文本 | 2 |
| **rsgain** 3.8 | ReplayGain 2.0（只写标签） | 无 | **低** | 强（递归 + 多线程） | TSV 日志（`-O`） | 5 |
| **fdupes** 2.3.0 | 查重 | 无 | **低** | 强 | 文本块；无 JSON | 3 |
| **shntool** 3.0.10 | 整轨分轨/校验 | 无 | **低** | 强 | 文本 | 4 |
| **cuetools** 1.4.1 | CUE 解析/分轨点 | 无 | **低** | 强 | 文本（`cuebreakpoints`） | 4 |
| **ffmpeg / ffprobe** 6.1.1 | 转码/探测/检测 | 无 | **低** | 强 | ffprobe JSON；ffmpeg exit 会骗人 | 5 |
| **lame/flac/opusenc** | 专用编码器 | 无 | **低** | 强 | 文本；exit 可靠 | 4 |
| **sox** 14.4.2 | 统计/处理 | 无 | **低** | 强 | 文本（`stat`）；无 JSON | 3 |

### D2. 明确回答：agent 要「合法地」批量获取可商用素材，应该走哪些源、用什么命令、怎么记录许可证？

**走哪些源（按优先级）**：

1. **Jamendo（首选）**：唯一同时提供「目录 API + 机器可读许可证 + 商业授权通道」的源。商用二创必须过滤 `ccnc=false`、`ccnd=false`（留下 CC-BY / CC-BY-SA / CC0）；如果不想承担署名/SA 义务，再改成 `prolicensing=true` 筛出「可购买商业授权」的曲目，**并在 licensing.jamendo.com 实际购买授权**——过滤不等于授权。
2. **Internet Archive**：适合公共领域/CC/艺人授权的现场录音；必须逐 item 读 `licenseurl`，缺失即视为不可用。
3. **Wikimedia Commons**：适合 CC BY / CC BY-SA / CC0 的少量素材；注意 SA 的传染性与 BY 的署名。
4. **ccMixter**：适合 remix/采样；只挑 `license_url` 明确允许商用与演绎的（`ccplus` 或 CC BY），避开 `non_commercial`。
5. **自有/已购素材**：自己买的 Bandcamp 专辑、自己抓的 CD、自己录的现场——这条永远最干净。

**不走的源**：YouTube / Spotify / Tidal / Qobuz / Deezer / 网易云 / QQ 音乐 / 酷狗 / 酷我 / SoundCloud（除非艺人开了官方 Download）/ FMA（禁止抓取）/ Pixabay（禁止批量）。

**命令（端到端最小闭环）**：

```bash
#!/usr/bin/env bash
# 1) 拉 Jamendo 候选（只保留允许下载 + 允许商用 + 允许演绎）
curl -sG 'https://api.jamendo.com/v3.0/tracks/' \
  --data-urlencode "client_id=$JAMENDO_CLIENT_ID" \
  --data-urlencode 'format=json' --data-urlencode 'limit=200' \
  --data-urlencode 'include=licenses' \
  --data-urlencode 'audioformat=mp32' --data-urlencode 'audiodlformat=flac' \
  --data-urlencode 'ccnc=false' --data-urlencode 'ccnd=false' \
| jq -c '.results[] | select(.audiodownload_allowed) | {
      id, name, artist_name, duration,
      license: .license_ccurl, download: .audiodownload,
      share: .shareurl, pro: .prourl
  }' > candidates.jsonl

# 2) 逐条下载（限速 + 失败重试 + 保留来源页）
while IFS= read -r row; do
  url=$(jq -r .download <<<"$row")
  id=$(jq -r .id <<<"$row")
  curl -L --fail --retry 3 --limit-rate 2M -o "raw/$id.flac" "$url" || continue
  jq -c --arg file "raw/$id.flac" '. + {file:$file, fetched_at:(now|todate)}' <<<"$row" \
    >> licenses.jsonl
done < candidates.jsonl

# 3) 规范化（只打 ReplayGain 标签，不动音频）
rsgain easy -m MAX raw/

# 4) 入库（不自动匹配，保留来源标签）
beet -l work/lib.db -d work/music import -A -q raw/

# 5) 写许可证标签（FLAC）
while IFS= read -r row; do
  f=$(jq -r .file <<<"$row"); lic=$(jq -r .license <<<"$row")
  metaflac --set-tag="LICENSE=$lic" \
           --set-tag="LICENSE_URL=$(jq -r .license <<<"$row")" \
           --set-tag="SOURCE_URL=$(jq -r .share <<<"$row")" \
           --set-tag="SOURCE=Jamendo" "$f"
done < licenses.jsonl
```

**怎么记录许可证（agent 必须落盘的字段）**：

```json
{
  "file": "raw/1848357.flac",
  "source": "Jamendo",
  "source_url": "https://www.jamendo.com/track/1848357",
  "download_url": "https://prod-1.storage.jamendo.com/download/track/1848357/mp32/",
  "artist": "fankel",
  "title": "mañana será tarde",
  "license_id": "CC-BY-4.0",
  "license_url": "https://creativecommons.org/licenses/by/4.0/",
  "commercial_ok": true,
  "derivatives_ok": true,
  "share_alike": false,
  "attribution": "「Track Title」by Artist (Jamendo), licensed under CC BY 4.0",
  "proof": "snapshots/1848357.html",
  "fetched_at": "2026-12-03T15:30:00+08:00"
}
```

规则：

- **无许可证 = 不可用**（不要默认「应该没事」）；
- **NC = 不可商用**；**ND = 不可二创**（这条最容易被忽略，二创本身就是演绎）；
- **SA = 你的成品要用同一许可证发布**；
- 每条素材都要留 **attribution 文本** + **许可页快照**（`proof`），并汇总成 `ATTRIBUTION.md` 随成品交付；
- 标签里至少写 `LICENSE`、`LICENSE_URL`、`SOURCE_URL` 三个字段，方便下游按标签过滤。

### D3. 明确警告：抓 YouTube / 流媒体，各自违反什么、封什么、agent 默认该怎么做

**yt-dlp 抓 YouTube 音乐**

- **违反什么**：YouTube 服务条款原文（本轮抓取）：「You are not allowed to: access, reproduce, download, distribute, transmit, broadcast, display, sell, license, alter, modify or otherwise use any part of the Service or any Content except: (a) as expressly authorized by the Service; or (b) with prior written permission from YouTube and, if applicable, the respective rights holders」。音乐内容另外还涉及录音/词曲版权。
- **可能封什么**：**账号**（官方 wiki 明说「you run the risk of it being banned (temporarily or permanently)」，用自己 Google 账号的 cookies 尤其危险）；**IP**（403 / `Sign in to confirm you're not a bot` / 限速）；**设备/会话**（PO token 与 client 指纹被标记后，同一环境持续失败）。
- **agent 默认策略**：**人工确认后做**，且只用于「人类明确声明拥有权利/已获授权」的内容。默认不做；不要用主账号 cookies；不要在无人值守循环里重试到被封。

**streamrip / deemix 抓 Tidal/Qobuz/Deezer**

- **违反什么**：订阅协议（禁止下载/复制/再分发）＋ 反规避条款（解密受保护流，DMCA §1201 一类）。这不是「版权模糊地带」，是**明确的合同违约 + 可能的违法**。
- **可能封什么**：**订阅账号**（永久封禁、不退费）、**IP**、**支付方式**（被标记后无法再注册）；部分平台会向版权方报告。
- **agent 默认策略**：**绝对不做**。即使用户说「我订阅了」，也只能由人类自己操作；agent 不持有 ARL/token，不调用。

**spotdl / you-get / music-dl / scdl**

- spotdl：YouTube 音源 + Spotify 元数据，双平台 ToS；128k 码率对二创不够用；默认**人工确认**。
- you-get / scdl：视源而定；SoundCloud 只下「官方 Download」；默认**人工确认**。
- music-dl：国内平台逆向接口，**默认不做**。

**一句话策略**：给 agent 的下载器只开放「有许可证字段的 API 源」（Jamendo/IA/Commons/ccMixter）；yt-dlp 这类工具放在**人工确认**分支，且默认禁用 cookies 持久化；streamrip/deemix/music-dl 直接**从工具白名单里删掉**。

> 免责声明：以上是工程判断，不是法律意见；具体项目的授权范围请以许可证原文/平台条款/律师意见为准。agent 能做的是「把许可证信息原样记录 + 按规则拒放行」，不能替人判断 fair use。

---

## E. 汇总表、三条推荐路径、未查证清单

### E1. 评分总览（按「能不能交给 agent 无人值守」排序）

| 档位 | 工具 | 一句话 |
|---|---|---|
| **5** | ffmpeg、ffprobe、metaflac、rsgain、beets、Jamendo API | 接口稳定、可脚本化、默认合法或中性 |
| **4** | yt-dlp、cyanrip、abcde、Internet Archive、mutagen、id3v2、eyeD3、shntool、cuetools、lame/flac/opusenc | 能用，但要处理平台对抗/交互/输出解析 |
| **3** | Commons、ccMixter、whipper、cdparanoia、fdupes、sox、you-get、bandcamp-dl | 需要人工判断或额外解析 |
| **2** | spotdl、FMA、Bandcamp 手动、Pixabay、mp3gain、scdl | 码率/许可/维护性有明显短板 |
| **1** | streamrip、deemix、music-dl、Picard、YT Audio Library、Uppbeat、Epidemic | 默认不合法、或根本没有 API/无头能力 |

### E2. 「合法优先」的三条推荐路径

**路径 A：全自动商用素材（首选）**

```
Jamendo API（ccnc=false + ccnd=false；要免署名/免 SA 时再 prolicensing=true 并购买授权）
  → curl + jq 落 candidates.jsonl / licenses.jsonl
  → ffmpeg 转 mp3/flac（保留源采样率）
  → rsgain easy -m MAX（只打标签）
  → beet import -A -q（隔离库）
  → metaflac --set-tag LICENSE/LICENSE_URL/SOURCE_URL
  → 产出 ATTRIBUTION.md + 每首 sidecar JSON
```

**路径 B：公共领域 / CC 素材（低成本）**

```
Internet Archive advancedsearch（licenseurl 过滤）+ Wikimedia Commons API + ccMixter（避开 NC）
  → 逐条校验 licenseurl / extmetadata / license_url
  → 许可门禁：commercial_ok && derivatives_ok 才放行
  → ffmpeg + rsgain + beets（同路径 A）
```

**路径 C：自有/已购素材（最干净）**

```
自有 CD → cyanrip -d /dev/sr0 -s <offset> -o flac（或 abcde -N -o flac）
  或 自己买的 Bandcamp 下载 / 自己录的现场
  → ffmpeg 统一格式（保持 44.1/48k，不盲目升位深）
  → rsgain 打标签 → beets 入库
  → 在 sidecar 里写「self-owned / purchased / recorded」，无需外部许可证
```

三条路径的共同点：**只碰有明确许可或自有权利的源；下载与转码分离；许可证先于文件落盘；ReplayGain 只打标签，loudnorm 只用于最终交付。**

### E3. 未查证清单（⚠️/❓，不要当事实用）

1. **SABR 的具体机制与 2026 年底现状**：官方 README/wiki 未把 SABR 写成稳定接口；「只返回 storyboard / 403」来自社区博客与项目注释，未见官方说明。❓
2. **PO Token provider 的推荐实现**：官方 wiki 说「必须外部提供」，但本轮没实测任何 provider 插件（如 bgutil 类）；`--remote-components ejs:github` 的实际可用性未验证。❓
3. **yt-dlp `--extractor-args "youtube:player_client=tv,mweb"` 在 2026-12 是否仍有效**：来自社区，未实测。⚠️
4. **spotDL 4.6 是否需要自备 Spotify client id/secret**：文档未明示（只提 `--user-auth`），未实测。❓
5. **streamrip 2.2 的实际可用性**：未安装、未登录，未验证 Tidal/Qobuz 当前是否仍可解。❓
6. **deemix 的具体下架原因**：原仓库 404，作者 2022-12 停更是公开事实；「因 DMCA 下架」是推断。⚠️
7. **Bandcamp ToS 原文**：页面被反爬挡住，未取到「禁止下载付费内容」的原文条款。⚠️
8. **Uppbeat / Epidemic Sound 条款细节**：站点反爬，未取到原文；署名/订阅范围是行业通行说法。⚠️
9. **beets 的退出码语义**（导入被 skip 时是否仍为 0）：未实测。⚠️
10. **cyanrip 在多 release 时是否阻塞等待选择**：`-R` 可指定，但默认行为未实测；无头环境建议显式 `-R`。⚠️
11. **mp3gain 在 Ubuntu 24.04 是否已打 CVE-2019-18359 补丁**：包仍是 1.6.2，补丁状态未查。⚠️
12. **sox `stat` 的确切输出字段**：本机未装 sox，未实测。⚠️
13. **MusicBrainz 限流的确切阈值**：官方只说明按 UA + IP 限流，具体 req/s 未在抓到的页面里给出。⚠️
14. **YouTube Audio Library 的下载码率与许可范围**：帮助页只说明「MP3」「部分 CC BY 需署名」「用于 YouTube 视频」，未给码率与站外使用条款。⚠️
15. **`flac -t` 的具体退出码**：本机未装 flac，未实测（按惯例 0/1）。⚠️
16. **FMA 是否仍允许「经批准」的批量访问**：页面说需联系审批，未验证流程。❓

---

*本报告只写入了 `research/acquire.md` 一个文件；未安装任何软件、未登录任何账号、未下载任何版权内容。所有 ✅ 均可在本机复现，命令见对应小节。*
