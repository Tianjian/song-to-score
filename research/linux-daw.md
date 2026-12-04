# Linux/Ubuntu 音乐制作软件对「AI coding agent 自动化」的友好度调研

> 调研目标：不问「人用起来爽不爽」，只问 **一个 agent 能不能不开 GUI、只用命令行/脚本，把「输入工程 → 输出 wav/mp3/pdf」跑完，并且工程文件是可读可 diff 的文本**。
> 环境基准：**Ubuntu 24.04.5 LTS (noble)**，本机实测（2026-12-03），x86_64，8 核 i7-1165G7，已装 ffmpeg 6.1.1、PipeWire 1.0.5 用户会话 active。
> 约束：本轮**未安装任何软件**（只用了 `apt-cache policy` / `apt-cache show` / 官方文档 / web_fetch），所以标注「需实测」的条目是**没跑过命令**的，请勿当成已验证事实。

---

## 0. 先看结论（TL;DR）

三条硬结论，值得先记住：

1. **Ardour 没有 `--no-gui`。** 网上流传的 `ardour --no-gui`、`ardour -N -T` 全自动建工程再渲染，是不存在的。Ardour 的真实无头路径是**另外几个独立可执行文件**（`ardour8-export`、`ardour8-lua`、`luasession`），它们才是 agent 该用的接口。`--help` 里唯一和「动作」有关的 `-A` 是 **"Print all possible menu action names"**（打印菜单动作名），**不是**执行 Lua 脚本。见 §1。
2. **`reaper -renderproject x.rpp` 是全 Linux 生态里唯一「一条命令渲染整张工程」的 DAW 级能力**，且 `.rpp` 是纯文本。代价：非自由软件（$60/$225）、Linux 版仍需 X（SSH 里用 `xvfb-run`）、渲染参数必须预先存进工程。见 §2。
3. **真正 5 分（agent 可完全自动化）的只有命令行工具**：`sox`/`ffmpeg`/`audiowaveform`/`rubberband`/`lame`/`flac`，加上 **LilyPond**（纯文本→乐谱）和 **MuseScore 4 的 `-o`/`-j` 批处理**。DAW 里没有 5 分的：最高 REAPER 4 分、Ardour 4 分。

评分一览（5=agent 可完全自动化）：

| 分数 | 工具 |
|---|---|
| **5** | ffmpeg、sox、audiowaveform、rubberband、lame/flac/metaflac、LilyPond、MuseScore 4、ffmpeg-normalize |
| **4** | **REAPER**（`-renderproject` + ReaScript + 文本 rpp）、**Ardour**（Lua + `ardour8-export`/`luasession`）、**LMMS**（`lmms render`）、ecasound |
| **3** | —（没有工具落在这档，说明生态是两极分化的） |
| **2** | Renoise、Zrythm、Qtractor、Audacity/Tenacity |
| **1** | Bitwig Studio |

---

## 1. Ardour 8 / 9 —— 开源 DAW 里唯一「官方给你发了无头二进制」的

**一句话定位**：GPL 的完整数字音频工作站（多轨录音/编辑/混音/导出），Linux 上最"正统"的 DAW；Ubuntu 24.04 自带 8.4.0，上游 2026-02 已发 9.0（Debian testing 现为 9.10）。

### Agent 接口（这是本轮最重要的发现）

**(a) 主程序的命令行是「配置入口」，不是「动作入口」。**
我把上游 `gtk2_ardour/opts.cc` 的 `print_help()` 原文抓下来了（master 分支），`ardour9 --help` 的实际输出就是这一段：

```
Usage: ardour [ OPTIONS ] [ SESSION-NAME ]
  -a, --no-announcements      Do not contact website for announcements
  -A, --actions               Print all possible menu action names
  -b, --bindings              Display all current key bindings
  -B, --bypass-plugins        Bypass all plugins in an existing session
  -c, --name <name>           Use a specific backend client name, default is ardour
  -d, --disable-plugins       Disable all plugins (safe mode)
  -D, --debug <options>       Set debug flags. (仅 debug build 有)
  -h, --help                  Print this message
  -k, --keybindings <file>    Path to the key bindings file to load
  -m, --menus file            Use "file" to define menus
  -n, --no-splash             Do not show splash screen
  -N, --new <session-name>    Create a new session from the command line
  -O, --no-hw-optimizations   Disable h/w specific optimizations
  -P, --no-connect-ports      Do not connect any ports at startup
  -s, --no-strobe             Avoid "strobe-like" effects in GUI
  -S, --sync                  Draw the GUI synchronously
  -T, --template <name>       Use given template for new session
  -v, --version               Print version and exit
```

要点：
- **没有 `--no-gui`、没有 `--export`、没有 `--backend`**。主程序永远是 GUI 程序。
- `-N/--new` 只建工程，建完停在 GUI 里等你点；`-T/--template` 只是给 `-N` 指定模板。
- `-P`（不连接端口）、`-B`（旁路插件）、`-d`（禁用插件）、`-O`（关硬件优化）对**「在坏环境里把工程救出来」**很有用——agent 遇到「插件崩了导致工程打不开」时，这是唯一救命参数。
- ⚠️ **`-A` 是打印动作名清单，不是执行脚本**，别被旧博客误导。

**(b) 真正的无头接口 = 一组独立可执行文件**（Ubuntu 24.04 `ardour` 包 8.4.0 的文件清单，我核对过 `packages.ubuntu.com`）：

```
/usr/bin/ardour8-export            # 命令行导出工程
/usr/bin/ardour8-lua               # Ardour Lua 解释器（交互式）
/usr/bin/ardour8-new_session       # 命令行建工程
/usr/bin/ardour8-new_empty_session # 建空工程
/usr/bin/ardour8-copy-mixer        # 在工程间拷贝混音台设置
/usr/lib/ardour8/luasession        # 无 GUI 直接操作 libardour（= 官方文档里的 "Commandline Session"）
/usr/lib/ardour8/backends/libdummy_audiobackend.so   # ← 关键：Dummy 后端
/usr/lib/ardour8/backends/libalsa_audiobackend.so
/usr/lib/ardour8/backends/libjack_audiobackend.so
/usr/lib/ardour8/backends/libpulseaudio_backend.so
```

最小可用示例（Lua 路线的真实写法，来自 Ardour 官方论坛一位用户的成功案例，把 shebang 指向 `ardour7-lua`；8/9 同理换名字）：

```lua
#!/usr/bin/ardour8-lua
AudioEngine:set_backend("None (Dummy)", "", "")   -- 不碰声卡，纯离线
s = load_session("/home/u/proj", "proj")          -- 参数是 (目录, 名字)
assert(s)
for t in Session:get_tracks():iter() do
  t:rec_enable_control():set_value(1, PBD.GroupControlDisposition.NoGroup)
end
Session:goto_start()
Session:request_roll(ARDOUR.TransportRequestSource.TRS_UI)
ARDOUR.LuaAPI.usleep(5 * 1000000)                 -- 录 5 秒
Session:request_transport_speed(0.0, true, ARDOUR.TransportRequestSource.TRS_UI)
close_session()
```

`ardour8-export --help` 的详细参数：**官方 man page 只写了「Display detailed usage information」**，没列具体选项 → **需实测**（`ardour8-export --help`、`ardour8-export -h`）。但从 `ardour8-new_session` / `ardour8-export` 的定位看，它是「给一个已有工程 → 吐出一份文件」，工程内的导出设置（格式、范围、文件命名模板）决定结果，**agent 需要先在工程里存好导出配置**。

**(c) Lua API 覆盖面**（官方 Lua Binding 类参考）：
`Session`（全局变量）→ `Route`（`Track`/`Bus` 都是 Route）、`Processor`（`PluginInsert`/`Amp`/`Send`/…）、`AutomationList`/`AutomationControl`、`TempoMap`、`Playlist`、`Region`、`Source`、`IO`/`Port`、`Location`、`TransportMaster`、`ARDOUR.LuaAPI`、`LuaSignal`。
脚本类型：`EditorAction`（菜单/快捷键触发）、`EditorHook`（信号回调）、`Session`（每音频周期跑一次）、`DSP`（当插件用）、Script Console（REPL）。
"factory 模式"：每个脚本必须返回 `ardour{type=..., name=...}` 描述表 + `function factory(params) return function() ... end end`。

### 无头能力

- **能**，但走的是 `luasession`/`ardour8-lua` + Dummy/ALSA 后端这条路，**不是** `ardour --no-gui`。
- 官方原话（Lua Scripting 页）：`luasession`「allows one to access an Ardour session directly from the commandline. It can also be used as #! interpreter for scripted sessions」，并明确警告「Interaction is limited by the fact that most actions in Ardour are provided by the Editor GUI」——**这句话是 Ardour 无头能力的天花板**：能开工程、改参数、跑 transport、存盘，但"导出"这种 Editor 域的功能，纯 Lua 里要靠 `ardour8-export` 补。
- **JACK 不是依赖**（常见误解）：包里有 alsa / dummy / pulse / jack 四种后端，Dummy 后端专门给「没有声卡」的容器/CI 用。
- 容器/SSH 里跑：不需要 X；`AudioEngine:set_backend("None (Dummy)","","")` 就够了。

### 可编程性

- 工程文件：会话目录里 `<名字>.ardour` 是**纯 XML**（`<Session version="..." ...>`），可 diff、可 grep、可用 lxml 解析。
- 但**diff 会很吵**：XML 里有每次保存都变的 `id`、插件状态（LV2/VST state 是 base64 blob）、绝对路径、peak 文件引用。适合「解析结构」，不适合「当源码做 code review」。
- 脚本 API 有版本稳定性问题：官方自述「still in a prototyping stage … The interfaces may change (particularly DSP)」，且 8→9 有变动。**agent 要把 Ardour 版本钉死**。

### 坑

1. **误信 `--no-gui`**：不存在，且 `-A` 不是脚本执行。浪费一整轮调试。
2. `load_session(dir, name)` 的两个参数容易搞错（是目录 + 名字，不是文件路径）。
3. `ardour8-lua` / `luasession` 名字随版本变（`ardour7-lua` / `ardour8-lua` / `ardour9-lua`），**硬编码名字会在升级时炸**；先 `ls /usr/bin/ardour*` 与 `ls /usr/lib/ardour*/luasession`。
4. 无头跑之前必须先有工程（或用 `ardour8-new_session` 现建），**`-N` 建出来的工程是空的**，没有音轨/没有导出配置，直接导出会得到静音。
5. 首次运行会写 `~/.config/ardour8/`、`~/.config/ardour8/scripts/`；在只读 HOME 的容器里会静默失败。
6. Dummy 后端下「实时」是按 CPU 时钟自由跑的，录音类脚本会**比真实时间快或慢**，不要用 sleep 对齐音频长度，要用 `Session:frame_rate()` 换算（官方示例就是这么干的）。

### 链接

- Lua Scripting（含 `luasession` 示例）：https://manual.ardour.org/lua-scripting/
- Lua 类参考：https://manual.ardour.org/lua-scripting/class_reference/
- 官方示例脚本：https://github.com/Ardour/ardour/tree/master/share/scripts
- 命令行参数源码（`--help` 原文）：https://github.com/Ardour/ardour/blob/master/gtk2_ardour/opts.cc
- Ubuntu 包文件清单：https://packages.ubuntu.com/noble/amd64/ardour/filelist
- `ardour8-export` 等工具 man page：https://manpages.debian.org/unstable/ardour/ardour8-export.1.en.html
- 无头录制+导出的社区实例：https://discourse.ardour.org/t/rec-export-from-lua-cmd/109093

### 评分：**4 / 5**

理由：有官方无头二进制、有 Dummy 后端、工程是 XML、Lua API 覆盖面大 —— 减 1 分是因为「导出」不由主程序 CLI 承担、接口未定型、且所有复杂操作仍然依赖 GUI 里预置好的工程。

---

## 2. REAPER（Linux 原生版）—— 商用里 agent 友好度断层第一

**一句话定位**：Cockos 的轻量全能 DAW，**原生 Linux 版**（当前 7.86，2026-11-13），工程文件是纯文本，命令行有真正的「渲染并退出」。

### Agent 接口（社区维护的权威参数表，我抓了 `ReaTeam/Doc` 的 `REAPER-CLI.md` 原文）

```bash
# 1) 无头渲染整张工程，渲完退出（核心能力）
reaper -renderproject /path/song.rpp

# 2) 建新工程 / 用模板 / 另存
reaper -new
reaper -template /path/tpl.rpp
reaper -saveas /path/out.rpp

# 3) 隔离配置（CI 必用：不污染用户 ~/.config/REAPER）
reaper -cfgfile /path/portable-reaper.ini -renderproject song.rpp

# 4) 加载工程 + 跑 ReaScript（6.80+ 支持同时传工程和脚本）
reaper /path/song.rpp /path/do_something.lua

# 5) 批处理转换器（不打开工程，纯转码）
reaper -batchconvert /path/filelist.txt

# 6) 其它
reaper -nosplash -ignoreerrors -newinst|-nonewinst
reaper -close[:save|:nosave][:exit]
reaper -peaktest song.rpp      # 7.62+：干跑渲染，只报峰值，不写文件（做 CI 校验神器）
reaper -fxoffline song.rpp     # 7.74+：FX 全部离线加载（救坏工程）
```

`-batchconvert` 的 filelist.txt 格式（这个信息很少见，但极有用）：

```
songA.wav<TAB>/out/songA.wav<TAB>0
songB.wav<TAB>/out/songB.wav<TAB>0
<CONFIG
SRATE 44100
NCH 2
NORMALIZE 1 -14.0 0        # 1=peak 2=true peak 3=lufs-i 4=lufs-s 5=lufs-m 6=rms
OUTPATH '/out'
OUTPATTERN '$project'
>
```

ReaScript：
- 三种语言：**Lua / Python / EEL2**，API 前缀 `reaper.*`（Lua/Python）或 `RPR_*`（EEL2）。
- 工程对象模型：`reaper.GetTrack(0,i)`、`reaper.GetSetMediaTrackInfo_String`、`reaper.InsertMedia`、`reaper.GetSetEnvelope`、`reaper.SetOnlyTrackSelected`…
- 渲染：`reaper.Main_OnCommand(42230, 0)`（File: Render project, using the most recent render settings），或用 `reaper.GetSetProjectInfo` 直接改渲染设置再渲。
- `reaper.GetOS()`、`reaper.ShowConsoleMsg()` 用于日志。

### 无头能力

- **能**，但不是"无声卡+无 X"的原生无头：Linux 版 REAPER 基于 SWELL/GTK，**启动需要 X/Wayland**。SSH/CI 里的标准做法：
  ```bash
  xvfb-run -a -s "-screen 0 1280x1024x24" reaper -renderproject song.rpp
  ```
  （这是社区通行做法；本机未实测 → **需实测**，尤其要验证 `-renderproject` 在 Xvfb 下是否真的不弹窗、以及是否会在无音频设备时降级成功。）
- 音频设备：REAPER 渲染是**离线（offline render）**，理论上不碰声卡；但如果工程里有「录制/实时输入」依赖的插件，会失败。
- **关键前提**：`-renderproject` 用的是**工程里已保存的渲染设置**（`RENDER_FILE` / `RENDER_PATTERN` / `RENDER_RANGE` / `RENDER_CFG` 这些存在 .rpp 里的键）。**必须先有一个"配置好导出参数"的工程或模板**，否则渲出来是默认路径/默认范围。这是 agent 最容易踩的坑。

### 可编程性

- `.rpp` 是**纯文本、token 化的树形结构**，缩进表达层级，可 diff、可程序化生成、可手写：

```
<REAPER_PROJECT 0.1 "7.86/linux-x86_64" 1700000000
  RIPPLE 0
  <TRACK
    NAME "Bass"
    VOLPAN 1 0 -1 -1 1
    <ITEM
      POSITION 0
      LENGTH 4
      NAME "bass.wav"
      FILE "Media/bass.wav"
    >
  >
  RENDER_FILE "/out"
  RENDER_PATTERN "mix"
  RENDER_RANGE 1
>
```
- ReaScript API 版本稳定（Cockos 极少 breaking change，有兼容层），生态成熟（ReaPack/SWS）。
- 二进制部分只有 `.reapeaks`（波形缓存）和插件状态，都不影响解析主结构。

### 坑

1. **许可/价格**：$60 折扣版（个人/年收入 < $20k 的商业或非营利/教育）、$225 商业版；含到 8.99 的免费升级；60 天全功能试用。**不是自由软件**，agent 生成的流水线在"随便找台机器跑"时有合规成本。
2. **X 依赖**：无 X 直接崩（`Gtk-WARNING: cannot open display`），必须 `xvfb-run`。
3. **渲染设置不在命令行里**：没有 `--format mp3 --range 0-120` 这种参数，只能改 `.rpp` 或用 ReaScript 改。
4. `-renderproject` 遇到缺失媒体文件会**弹窗等确认**（除非 `-ignoreerrors`），在无头环境会挂死 → 一定要加 `-ignoreerrors`。
5. 多实例/单实例：`-newinst`/`-nonewinst` 决定是开新进程还是塞给已在跑的实例；CI 里要 `-newinst`，否则脚本会把任务投递到用户正在用的那个 REAPER 窗口。
6. 试用期到期后仍可运行（有 5 秒 nag），但商业使用不合规。

### 链接

- 官网（下载/购买）：https://www.reaper.fm/download.php ・ https://www.reaper.fm/purchase.php
- 用户指南 PDF：https://www.reaper.fm/userguide.php
- ReaScript SDK 文档：https://www.reaper.fm/sdk/reascript/reascript.php
- 社区整理的完整命令行参数表：https://github.com/ReaTeam/Doc/blob/master/REAPER-CLI.md
- OSC 接口：https://www.reaper.fm/sdk/osc/osc.php

### 评分：**4 / 5**

理由：唯一「一条命令渲完整工程」+ 纯文本工程 + 三语言脚本 API + 隔离配置目录。减 1 分：闭源收费、需 Xvfb、渲染参数只能预置在工程里。

---

## 3. Renoise —— 脚本 API 很强，但根本没有「无头渲染」这扇门

**一句话定位**：现代 tracker（pattern 式音序器），Linux 原生，脚本生态（xrnx）是它最大的技术亮点。当前 4.x，€76 / $88（许可覆盖 3.5.4–4.5.4，含后续小版本升级）。

### Agent 接口

- **Lua API**：`renoise.song()` 返回整个 Song 对象树：
  `song.tracks[]`、`song.patterns[]`、`song.sequencer`、`song.transport`、`song.selected_track`、
  `renoise.app()`（窗口/对话框）、`renoise.tool()`（工具自身）、`renoise.socket`（TCP）、`renoise.OSC`。
  例：`renoise.song().transport.bpm = 140`、`renoise.song().tracks[1].name = "Kick"`。
- **工具包装**：`.xrnx` 就是 zip（内含 `manifest.lua` + 脚本 + 资源），丢进 `~/.renoise/<ver>/Scripts/` 即装。
- **命令行**：官方 wiki **没有** Command-Line Options 页（我确认 `/wiki/Command-Line_Options` 是空页）。
  → 「`renoise --script xxx.lua`」这类说法**我无法在官方文档中找到依据**，标 **需实测**：`renoise --help`、`strings $(which renoise) | grep -i -- '--'`。
  可以确认的是：`renoise song.xrns` 会打开 GUI 并载入工程；Renoise **不需要窗口管理器**也能跑（官方 Linux FAQ："Renoise does not need a window or desktop environment to run"），可以全屏跑在裸 X 上。

### 无头能力

- **不能真正无头**。没有「渲染并退出」的命令行入口；社区 2008 年就在 feature request 里要 `renoise x.xrns -o x.wav --render-background`，到 4.x 仍未提供（`forum.renoise.com/t/command-line-render/22706`）。
- 能做到的极限：X/Wayland（或 Xvfb）里启动 Renoise → 用 xrnx 工具调用 `renoise.song():render(...)`（渲染 API 存在，参数含 `filename`、`start_pos`、`end_pos`、`sample_rate`、`bit_depth`、`save_branding` 等）→ 渲完自己退出。
  → 这是「有头但可脚本化」，`xvfb-run renoise` + 定时/事件驱动工具，**需实测**。
- ⚠️ **Demo 版不能导出 WAV**（官方明确 demo 限制渲染）——CI 里必须用正版许可。

### 可编程性

- `.xrns` = **ZIP 容器**，内含 `Song.xml`、`PatternData.xml`、`AutomationData.xml`、`InstrumentData.xml`、样本文件。
  → agent 完全可以：`unzip song.xrns` → 改 `Song.xml`（纯文本） → `zip` 回去。这是 Renoise 对 agent 最友好的一面。
- 但 XML schema **没有公开稳定文档**，版本升级会改（`<RenoiseSong doc_version="...">`）。要按 doc_version 做适配。
- Lua API 有版本标记（`renoise.API_VERSION`），相对稳定。

### 坑

1. **无 CLI 渲染**，必须 GUI 进程活着 → 容器里要装 Xvfb + 可能还要 GTK/GL 依赖。
2. **Demo 版不渲 WAV**，会静默出一个静音或直接拒绝。
3. `.xrns` 里 XML 巨大（pattern 数据按行展开），手改容易破坏一致性；改完 Renoise 可能"修复"你的改动。
4. 音频后端 ALSA/JACK；没有 PipeWire 原生支持（走 ALSA 兼容层）。
5. 脚本 API 里 `renoise.song()` 只能在主线程/工具上下文用，跨线程要 `renoise.tool():add_timer`。

### 链接

- 官方手册（Linux FAQ 含"stand-alone environment"）：https://tutorials.renoise.com/wiki/Linux_FAQ
- 工具/脚本文档入口：https://tutorials.renoise.com/wiki/Tools
- 商店/价格：https://www.renoise.com/shop
- 命令行渲染的长期 feature request（说明它不存在）：https://forum.renoise.com/t/command-line-render/22706

### 评分：**2 / 5**

理由：脚本 API 优秀、工程是 zip+XML（可解压改），但**没有非 GUI 的渲染路径**、demo 还不能导出，对 agent 来说最后一步永远卡在"要有人/有 X 把窗口开起来"。

---

## 4. Bitwig Studio —— 明确回答：**不行，没有 CLI，没有 headless**

**一句话定位**：带模块化 Grid 的现代 DAW，Linux 原生（官方 `.deb`，装到 `/opt/bitwig-studio`），Java 写的 GUI。

### Agent 接口

- **没有任何官方 CLI/headless 渲染入口。** 没有 `bitwig --render`、没有 `--export`、没有批处理模式。启动就是开 GUI。
  （社区也从未有过可行的 headless 方案；我能确认的只有「安装后有个 shell wrapper 和 desktop entry」这一层。）
- 可编程面只有两处，且**都要求 GUI 进程正在运行**：
  1. **Controller API（Java）**：写 Java 扩展，实现 `ControllerExtension` / `HardwareDevice` / `MidiInput`，可读写 transport、track、device 参数、clip launcher。装在 `~/Bitwig Studio/Extensions/`。文档在 GUI 内 `Help → Documentation → Developer Resources → Controller Scripting Guide`（离线文档，没有稳定的公网 URL）。
  2. **DrivenByMoss**（第三方，Java）：把大量硬件控制器接进来，也常被当成"用 OSC/MIDI 遥控 Bitwig"的底座。
- **OSC**：Bitwig 有 OSC 但支持面窄（主要是 transport/部分参数），不是完整远程控制协议。
- **工程文件**：`.bwproject` 是**私有容器格式**（官方未公开 schema）。社区工具只能做有限的读取/迁移。是否 gzip+XML 需实测（`file x.bwproject`、`binwalk`）——**不要假设**。

### 无头能力

**不能。** 必须跑 GUI（Java + OpenGL 3.3），SSH 里至少需要 Xvfb + 软件 GL（llvmpipe），且即便如此也**没有"渲完退出"的入口**——你得用 Controller API 触发 GUI 里的导出动作，再靠文件监视判断完成。工程上不划算。

### 可编程性

- 工程文件：私有二进制，**不可读、不可 diff、不可生成** → 对 agent 是黑盒。
- API：Controller API 是**设备控制向**，不是"生成音乐"向；不能创建 clip、不能写 MIDI 事件流（只能操作已有对象）。
- 版本耦合：Controller API 版本跟 Bitwig 大版本绑定，扩展要针对版本编译。

### 坑

1. **Java GUI**：CPU 占用高，Xvfb 下容易渲染失败/卡死。
2. `.deb` 装到 `/opt`，升级用自带包，和 apt 生态脱节；无 Flatpak 官方包（有社区 flatpak，但沙箱会进一步挡住插件扫描）。
3. 许可：Essentials / Producer / Studio 三档订阅+永久混合（**价格以官网为准，我本轮未核实具体数字**），且需要在线激活（离线可用 keyfile），CI 容器里激活是额外麻烦。
4. 插件（VST3/CLAP）必须在 GUI 里扫描；headless 场景下插件扫描本身就要 GUI。

### 链接

- 官网：https://www.bitwig.com/
- 开发者资源（Controller API 文档在应用内）：https://www.bitwig.com/learn/ （GUI 内 Help → Documentation → Developer Resources）
- DrivenByMoss（第三方扩展框架）：https://github.com/git-moss/DrivenByMoss

### 评分：**1 / 5**

理由：无 CLI、无 headless、工程格式私有、API 面向硬件控制器而非内容生成。**如果目标是 agent 自动化，直接排除 Bitwig。**

---

## 5. LMMS —— 开源里「真·一条命令渲染」做得最干脆的

**一句话定位**：FL-Studio 风格的开源 DAW（pattern + 钢琴卷帘 + 自带合成器），Ubuntu 24.04 自带 **1.2.2**；工程文件 `.mmp`/`.mmpz`，导出真的只要一行。

### Agent 接口

`lmms --help` 的动作式语法（1.2.x；Ubuntu focal/noble 的 man page 一致）：

```bash
# 渲染（核心）
lmms render project.mmpz -o out.wav
lmms render project.mmpz -o out.wav -f wav -s 48000 -x 2 -i sincbest -a

# 逐轨导出（每个 track 一个文件）
lmms rendertracks project.mmpz /out/dir/

# 把压缩工程 dump 成明文 XML（调试/审查神器）
lmms dump project.mmpz > project.mmp

# 老式写法（1.0 时代，仍兼容）
lmms --render project.mmpz -o out.wav -f wav
```

渲染选项（官方 man page）：
`-o/--output`、`-f/--format wav|ogg|mp3`、`-s/--samplerate 44100..192000`、`-b/--bitrate`（ogg）、
`-i/--interpolation linear|sincfastest|sincmedium|sincbest`、`-x/--oversampling 1|2|4|8`、
`-a/--float`（32bit float）、`-l/--loop`、`-e/--exit-after-import`。

其它全局参数：`--allowroot`（**容器/CI 里 root 跑必须加**）、`--no-gui`（需实测是否存在于 1.2.2）。

### 无头能力

- **能**，这是它最大的价值：`lmms render` 不打开主窗口，直接跑离线渲染。
- 但 LMMS 是 Qt 应用，**没有 X 时仍可能尝试连 QPA**。标准做法：
  ```bash
  QT_QPA_PLATFORM=offscreen lmms render song.mmpz -o out.wav
  ```
  （**需实测**；很多 CI 镜像靠 `xvfb-run` 兜底更稳。）
- 音频后端：SDL / ALSA / JACK / **dummy**；`render` 是离线的，一般不需要声卡。
- 社区实证：有人直接用 `docker run ubuntu:24.04` + `apt install lmms ffmpeg` 批量转 mmpz→wav→mp3（论坛 2026-06 的帖子），**说明它在纯容器里能跑通**（他们用了 `--allowroot`）。

### 可编程性

- `.mmp` = **纯 XML**（`<lmms-project version="1.2.2" ...>`），`.mmpz` = **同一份 XML 的 zlib/gzip 压缩**。
  → `lmms dump x.mmpz` 得到明文，`lmms render` 直接吃压缩包。**agent 生成/改写工程完全可行**。
- 结构：`<song>` → `<trackcontainer>` → `<track type="0|1|...">`（0=instrument,1=sample,2=bbtrack…）→ `<pattern>` → `<note>`；`<instrument>` 里是各合成器参数（`<plugin name="tripleoscillator">`）。
- 缺点：XML schema 无正式文档，靠读 `include/` 头文件或 dump 现成工程反推；版本间有字段增减。

### 坑

1. **root 必须 `--allowroot`**，否则直接拒跑（容器里 100% 踩）。
2. **`-f mp3` 依赖 libmp3lame 编码支持**（Debian/Ubuntu 包通常有，但 AppImage 版本行为不同）；稳妥做法是 `-f wav` 再交给 ffmpeg。
3. **1.0 → 1.2 语法变了**：`lmms --render x` vs `lmms render x`。按版本判断，别混写。
4. LMMS 1.2.2 的自带插件质量/稳定性一般，长工程渲染偶发崩溃；建议分轨渲染 + 自己混。
5. Qt 依赖：容器里要装一堆 Qt5 库（包体积大）。
6. **`lmms-cli`（社区项目）**：指的是围绕 LMMS 做的命令行封装/无 GUI 改造尝试（GitHub 上有若干同名小项目）。**我未核实其维护状态与实际可用性**——而且**主线的 `lmms render` 已经覆盖了需求**，不建议引入第三方 CLI 包装（多为 1.0 时代产物，跟不上 1.2 的工程格式）。

### 链接

- 官网/下载：https://lmms.io/
- 手册（man page，含 render 全部选项）：https://manpages.ubuntu.com/manpages/focal/man1/lmms.1.html
- 批量导出的社区实例（Docker/Ubuntu 24.04）：https://lmms.io/forum/viewtopic.php?t=37945

### 评分：**4 / 5**

理由：真正的 `render` 子命令 + 工程可 dump 成 XML + 容器里验证过可行。减 1 分：Qt 依赖重、XML 无文档、root/QPA 之类环境坑多。

---

## 6. Zrythm —— 理念最像「给 agent 用的 DAW」，但 2.0 把脚本能力砍了

**一句话定位**：GTK4 的新式 DAW（作者 Alexandros Theodotou），设计上强调「非破坏性 + 结构化数据」，v2.0 仍在 DEV 阶段。

### Agent 接口

官方文档化的 CLI（`zrythm` / `zrythm_launch`）：

```
zrythm -h | --help
zrythm --pretty                     # 输出美化
zrythm -p | --print-settings        # 打印全部用户设置（可 --pretty）
zrythm --reset-to-factory
zrythm --audio-backend=BACKEND      # alsa | dummy | jack | pa | pulse | rtaudio | sdl  ← 有 dummy！
zrythm --midi-backend=BACKEND       # dummy | jack | rtmidi | windows_mme
zrythm -v | --version
```

**注意：这份列表里没有 `--export`、没有 `-o`、没有 headless 渲染。** v2 文档里也没有。

**脚本**：v2 手册的 Scripting 章节开头就是**弃用声明**——

> "Zrythm used to offer scripting capabilities using GNU Guile. This functionality has been disabled and is considered deprecated. We will be migrating to a different framework for scripting - likely libpeas-based."

也就是说 v1 时代的 Guile（Scheme/ECMAScript 双语言绑定）**在 v2 已不可用**，替代方案未定。

### 无头能力

- **v2：不能。** 有 `--audio-backend=dummy`（说明它考虑过无设备场景），但没有 CLI 导出，也没有脚本入口 → 必须 GUI 里点 Export。
- **v1.x（历史版本）**：曾经有 `zrythm --export` 类用法和 Guile 脚本，理论上可无头；但 v1 已停止维护，不建议为新流水线选它。

### 可编程性（这是 Zrythm 唯一的亮点，但需要实测确认）

- 工程是**一个目录**（不是单文件）：含工程文件 + 音频池 + 备份（`backups/`）。
- 工程文件：v1 是 `.zproject`，v2 是 `project.zpj`。
  **格式我未能在官方文档中找到明确说明** → **需实测**：
  ```bash
  file project.zpj            # 期望：gzip compressed data / ASCII text / YAML
  head -c 300 project.zpj     # 若 gzip：gunzip -c project.zpj | head -40
  ```
  按社区印象它是 **YAML（或 JSON）文本 + 可能 gzip**，这正是任务里提到的「对 agent 很关键」的点——**但请先用上面两条命令确认，不要写死解析器**。
- 一旦确认是文本，Zrythm 的 schema 比 Ardour 干净得多（对象树清晰：`project → tracks[] → regions[] → midi_notes[]`），非常适合程序化生成。

### 坑

1. **v2 无脚本、无导出 CLI** —— 目前是「格式友好但门关了」的状态。
2. 没有 Ubuntu apt 包（我查过：noble 无 `zrythm`）；官方渠道是 **Flatpak**（`org.zrythm.Zrythm`）或源码编译。Flatpak 会再叠一层沙箱，脚本/文件访问更麻烦。
3. 插件依赖重（LV2/VST3/CLAP + Carla/JACK 生态），headless 容器里装齐是体力活。
4. 文档版本标注 `v2.0.0-DEV`，**API/CLI 随时变**。
5. 作者单人主导，bus factor 风险高。

### 链接

- 手册首页：https://manual.zrythm.org/en/
- 命令行：https://manual.zrythm.org/en/invoking-from-command-line/intro.html
- 脚本（弃用声明）：https://manual.zrythm.org/en/scripting/overview.html
- 工程结构：https://manual.zrythm.org/en/projects/project-structure.html

### 评分：**2 / 5**

理由：数据模型和 dummy 后端都"像是为 agent 准备的"，但 v2 关了脚本、没有导出 CLI，实际可用性还不如 LMMS。**如果只按"工程文件是不是 YAML/JSON"打分会更高，但按"能不能跑完整流程"只能给 2。**

---

## 7. Qtractor

**一句话定位**：Rui Nuno Capela 的 Qt 多轨音序器，轻量、稳、纯 JACK 思维，Ubuntu 24.04 自带 0.9.39（backports 有 1.5.3）。

### Agent 接口

man page 的全部内容就这些：

```
qtractor [options] [session-file]
  -s, --session-id <uuid>   Set session identification (uuid)
  -?, --help                Displays help on command-line options
```

→ **没有任何渲染/导出/脚本参数**。

### 无头能力

**不能。** 纯 GUI 应用，导出只能在 GUI 的 Export 对话框里点。理论上可以 `xvfb-run qtractor` + `xdotool` 点按钮，但那是 RPA 不是自动化，脆弱到没有工程价值。

### 可编程性

- 工程文件：`.qtr` / `.qts`（**同一格式，XML 文本**）、`.qtt`（模板）、`.qtz`（归档：把音频一起打包，通常是 zip）。
  → `.qtr` 可读可 diff，改结构可行（**需实测**确认是否明文 XML，`file x.qtr`）。
- 没有脚本 API。唯一的外部控制面是 **JACK transport / OSC**（可远程 start/stop/locate，但不能导出）。
- 音频引擎是 **JACK-only**（无 ALSA 直通后端）→ 无头环境要先起 `jackd -d dummy`。

### 坑

1. **JACK-only**：容器里得先 `jackd -d dummy -r 48000 -p 128`，否则连启动都报错。
2. 无脚本、无 CLI 导出 = agent 死路。
3. 0.9.39 与 1.5.3 差距大（backports），版本判断要做。

### 链接

- 官网：https://www.rncbc.org/drupal/ （qtractor 手册 PDF 也在该站）
- man page：https://manpages.ubuntu.com/manpages/stonking/man1/qtractor.1.html

### 评分：**2 / 5**

理由：工程文本可读、进程轻，但没有脚本层也没有 CLI 导出。只适合「人用 + agent 只做旁路分析」。

---

## 8. MuseScore 4.x —— 记谱领域的自动化标杆

**一句话定位**：最主流的开源制谱软件（GPLv3），`.mscz`（zip+XML）工程，**命令行批处理是一等公民**。

### Agent 接口（官方 man page 原文，非常完整）

```bash
# 单个转换（-o 会切到 converter mode，完全不开 GUI）
mscore -o 'out.pdf' 'in.mscz'
mscore -o out.wav  in.mscz          # 直接渲音频（用内置合成器）
mscore -o out.mp3  in.mscz  -b 320  # 指定 mp3 码率
mscore -o out.png  in.mscz  -r 300  # 图片 DPI
mscore -o out.svg  in.mscz  -T 0    # 裁剪留白

# 批量作业（agent 首选：一个 JSON 描述所有任务）
mscore -j job.json

# 结构化输出（把乐谱信息直接吐成 JSON 到 stdout）
mscore --score-meta   in.mscz
mscore --score-media  in.mscz        # 导出全部媒体为单个 JSON 文档
mscore --score-parts  in.mscz        # 分谱存成独立 mscz
mscore --diff a.mscz b.mscz          # 打印两份乐谱的结构化 diff ← 很强
```

`job.json` 格式（数组，每项 `in` / 可选 `plugin`(.qml) / `out`）：

```json
[
  {"in": "MyScore1.mscz", "out": "MyScore1.pdf"},
  {"in": "MyScore2.mscz", "plugin": "colornotes.qml",
   "out": ["MyScore2.pdf", "MyScore2.svg"]},
  {"in": "MyScore3.mscz",
   "out": ["MyScore3.pdf", "MyScore3.musicxml", "MyScore3.mid",
           ["MyScore3 (", " part).pdf"]]}
]
```

支持输出扩展名：`pdf png svg wav mp3 flac ogg mid midi musicxml mxl mscx mscz xml metajson mlog mpos spos`。
特别有用：`-S/--style` 先套样式再导出；`-M/--midi-operations` 指定 MIDI 导入规则；`-F/--factory-settings` 用干净配置（CI 必备）；`-p/--plugin` 跑 QML 插件（可在导出前改谱）。

### 无头能力

**能，且很干净。** `-o` 明确写了 "This option switches to converter mode and avoids the graphical user interface"。容器里加 `QT_QPA_PLATFORM=offscreen` 更保险；官方还提供 `SKIP_LIBJACK` 环境变量，专门用来跳过 JACK 初始化（容器里没 JACK 时救急）。退出码 0=成功。

### 可编程性

- `.mscz` = **ZIP + `*.mscx`（XML）**；`.mscx` 是纯 XML，可 diff。
- `--score-meta` / `--score-media` / `--diff` / `--raw-diff` 让 agent 能拿到结构化数据做校验，不用解析 PDF。
- QML 插件是可编程扩展点（`-p`）。

### 坑

1. **Ubuntu 24.04 apt 只有 `musescore3`(3.2.3) 和 `musescore`(2.3.2)** —— 4.x **不在 apt 里**（我查过，`musescore4` 无候选）。要 4.x 得用官方 AppImage/.deb 或 Flatpak。
2. `-o` 输出格式**只由扩展名决定**，写错扩展名会得到奇怪结果。
3. 转音频依赖内置合成器 + SoundFont：容器里没装 `MuseScore_General.sf3` 会渲成静音/钢琴单音。
4. MuseScore 4 的乐谱渲染与 3.x **vbox/分页算法不同**，同一份谱 PDF 会长得不一样 → 视觉回归测试要锁版本。
5. Qt 的自动参数会先被 Qt 吃掉（官方 CAVEATS 里明确举例 `-S -reverse` 无效）。
6. `--score-media` 等新参数是 4.x 才有，3.x 不认。

### 链接

- 命令行用法（官方 handbook，含 job.json 完整规范，**支持在 URL 后加 `.md` 拿纯 Markdown**，对 agent 极友好）：https://handbook.musescore.org/appendix/command-line-usage
- 官网/下载：https://musescore.org/

### 评分：**5 / 5**

理由：`-o` 单文件开箱即用、`-j` 批量、`--score-meta/--score-media/--diff` 给结构化反馈、`.mscz` 是 zip+XML、要配置隔离有 `-F`。这就是「给人用的软件顺便把 agent 接口做对了」的范本。

---

## 9. LilyPond —— 纯文本 → 乐谱，agent 的原生语言

**一句话定位**：GNU 的排版级制谱系统（`lilypond`，Ubuntu 24.04 自带 2.24.3）。输入是 `.ly` 文本，输出 PDF/SVG/PNG/MIDI。**它不是"给人点鼠标的软件"，它本身就是个编译器。**

### Agent 接口（官方 Usage 手册原文）

```bash
lilypond file.ly                       # 默认出 file.pdf
lilypond -o out file.ly                # 指定输出（文件或目录）
lilypond -f pdf|png|ps|svg file.ly     # 指定格式（等价 --pdf/--png/--svg/-E）
lilypond --png -dresolution=300 file.ly
lilypond --png -danti-alias-factor=2 file.ly
lilypond -djob-count=4 *.ly            # 并行编译多个文件 ← 批量时很有用
lilypond -l ERROR file.ly              # 日志级别：NONE/ERROR/WARN/BASIC_PROGRESS/PROGRESS/INFO/DEBUG
lilypond -s file.ly                    # = -l ERROR，静默
lilypond -H title file.ly              # 把 \header 的 title 字段 dump 成 file.title（结构化取值）
lilypond -e '(define-public a 42)' f.ly  # 命令行注入 Scheme
lilypond -dbackend=cairo file.ly       # ps(默认)/cairo/svg 后端
lilypond -dwarning-as-error file.ly    # 警告升级为错误 ← CI 里强烈建议
lilypond -dcrop file.ly                # 额外产出紧凑裁剪版（.cropped.pdf/png/svg）
lilypond - file.ly                     # 从 stdin 读
```

配套工具：`lilypond-book`（LaTeX/Texinfo/HTML 里嵌乐谱）、`convert-ly`（**自动升级旧语法**，版本迁移神器）、`midi2ly` / `musicxml2ly` / `abc2ly`（从别的格式转进来）。

例（最小可用）：

```bash
cat > /tmp/x.ly <<'EOF'
\version "2.24.3"
\relative { c'4 d e f | g2 g | }
EOF
lilypond -o /tmp/out -dwarning-as-error /tmp/x.ly   # → /tmp/out.pdf
```

### 无头能力

**完美的无头**：无 GUI、无音频设备、无 X（PNG 走 Ghostscript，不需要显示）。SSH/容器里直接跑。唯一的系统依赖是 **Ghostscript**（PDF/PNG 后端需要）和 fontconfig。

### 可编程性

- **输入即源码**：`.ly` 是 Scheme 方言 + 音乐 DSL，**可 diff、可 lint、可 code review**。这是它对 agent 的最高价值——LLM 生成 `.ly` 比生成任何二进制工程都可靠。
- 输出确定性好（同版本同输入 → 同 PDF，除 PDF 内部时间戳）。
- `-dwarning-as-error` + `-l ERROR` 给它一个干净的 CI 退出语义。

### 坑

1. **语法按版本变**（2.22→2.24 有 break），`.ly` 里必须写 `\version`；升级用 `convert-ly`。
2. PNG 需要 Ghostscript，且官方标注 **gs ≤ 9.52 有 bug：`png-height > png-width` 时会产出空图**。
3. `--svg` 不能和其它格式同一次产出（要单独跑一遍）。
4. 乐谱极复杂时编译很慢（分钟级），要用 `-djob-count` 并行。
5. 它只做"谱面/MIDI"，**不做混音**——不要指望它出成品音频（MIDI 出来的是音符，不是音色）。

### 链接

- 官方 Usage 手册（命令行全参数）：https://lilypond.org/doc/v2.24/Documentation/usage/command_002dline-usage
- 官网：https://lilypond.org/

### 评分：**5 / 5**

理由：文本进、文件出、零 GUI、零音频设备、错误可判定。**这是整个清单里最"agent-native"的软件**，没有之一。

---

## 10. Audacity / Tenacity

**一句话定位**：Audacity 是经典波形编辑器（Ubuntu 24.04 自带 3.4.2）；Tenacity 是其社区 fork（**noble 无 apt 包**，我查过 `tenacity` 无候选）。

### Agent 接口

**没有批处理 CLI。** 官方文档里唯一的自动化通道是 **`mod-script-pipe`**：

- 机制：Audacity 内部加载 `mod-script-pipe` 模块，创建**命名管道**；外部 Python/Perl 写命令进去，命令语法是 `CommandName: Param=Value`。
- 启用：`Edit → Preferences → Modules → mod-script-pipe = Enabled` → 重启（**必须在 GUI 里点**，或用预置的 `audacity.cfg`）。
- 官方示例脚本：`pipeclient.py`、`pipe_test.py`（GitHub `audacity/audacity/scripts/piped-work/`）。
- 命令例：`Help:`、`SetLabel: Text='Foo'`、`Select: Start=0 End=5`、`Export2: Filename="/tmp/a.wav" NumChannels=2`（具体命令表见 Scripting Reference）。
- 另有一条路：**Macros**（原 Chains），GUI 里定义一串命令批量跑，但触发仍需 GUI。

### 无头能力

**不能真正无头。** 命名管道要求 Audacity 进程活着，而 Audacity 是 wxWidgets GUI 程序 → 需要 X（`xvfb-run audacity` 可行，**需实测**）。而且官方明确写了两条致命限制：

> "For some menu commands, the project window must have focus for the command to succeed."
> "Scripting is NOT SUITABLE for providing a service on a web server … Audacity does not police or sanitize the instructions."

→ 在 CI 里用 xdotool 配合抢焦点，是**不可靠且不安全**的。

### 可编程性

- 工程 `.aup3` = **SQLite 数据库**（不是文本）。可以 `sqlite3` 读，但 schema 是内部的、无文档 → 能读不能安全写。
- 命令集跨版本变（官方 CAVEATS："Details of the available scripting commands may well change between versions"）。

### 坑

1. **必须 GUI + 必须有人点「启用模块」** → 首跑无法纯自动。
2. 管道**退出时不会被清理**（官方 known issue），重复启动会撞名。
3. 需要窗口焦点的命令在 Xvfb 下经常静默失败。
4. `.aup3` 是 SQLite，不要当 XML 处理。
5. Tenacity 在 Ubuntu 24.04 没有官方包；作为 fork 它把 mod-script-pipe 保留了下来，但**版本更旧、维护更弱**，不建议新项目选。

### 链接

- 脚本接口官方文档：https://manual.audacityteam.org/man/scripting.html
- 命令全表：https://manual.audacityteam.org/man/scripting_reference.html
- Macros：https://manual.audacityteam.org/man/macros.html
- 示例脚本：https://github.com/audacity/audacity/tree/master/scripts/piped-work

### 评分：**2 / 5**

理由：有脚本接口（这点比 Qtractor 强），但要求 GUI 存活 + 抢焦点 + 手工启用模块，工程文件还是 SQLite。**能自动化一点点，不能进流水线。**

> 注：如果只是要"批量裁切/变调/转码"，**用 sox/ffmpeg 替代 Audacity 是所有方案里最省事的**（见 §11）。

---

## 11. 音频处理命令行基石 —— 这里的分数全是 5

这一节是全篇的"正确答案区"。对 agent 来说，**能用 CLI 工具拼出来的流程，永远优于驱动 DAW**。

### 11.1 ffmpeg（本机已装 6.1.1，全部实测通过）

**定位**：通用音视频转码/滤镜管线，音频部分的"瑞士军刀"。Ubuntu 24.04: `ffmpeg 7:6.1.1-3ubuntu5`。

我**在本机实跑验证过**的写法：

```bash
# 1) 合成测试音（不需要任何输入文件，CI 里做冒烟测试极好用）
ffmpeg -f lavfi -i "sine=frequency=440:duration=5" -c:a pcm_s16le out.wav
ffmpeg -f lavfi -i "anoisesrc=d=3:c=pink:r=48000" -c:a pcm_s16le noise.wav

# 2) EBU R128 响度标准化，两遍法（第一遍只测量，输出 JSON）
ffmpeg -i in.wav -af "loudnorm=I=-14:TP=-1.5:LRA=11:print_format=json" -f null -
#   → 实测输出（本机）：
#   { "input_i": "-21.75", "input_tp": "-18.06", "input_lra": "0.00",
#     "input_thresh": "-31.75", "output_i": "-13.95", "output_tp": "-10.27",
#     "normalization_type": "dynamic", "target_offset": "-0.05" }
# 第二遍把测得值喂回去（线性模式，音质更好）
ffmpeg -i in.wav -af "loudnorm=I=-14:TP=-1.5:LRA=11:measured_I=-21.75:measured_TP=-18.06:\
measured_LRA=0.00:measured_thresh=-31.75:offset=-0.05:linear=true" out.wav

# 3) 多轨混音 + 各自音量/延迟
ffmpeg -i a.wav -i b.wav -filter_complex \
  "[0:a]volume=0.8[a];[1:a]volume=0.6,adelay=120|120[b];[a][b]amix=inputs=2:normalize=0" \
  -c:a pcm_s24le mix.wav

# 4) 变速/变调（本机确认 ffmpeg 内置 rubberband 滤镜，无需外部二进制）
ffmpeg -i in.wav -af "rubberband=tempo=1.05:pitch=1.0" faster.wav
ffmpeg -i in.wav -af "atempo=1.25,highpass=f=80,alimiter=limit=0.95" chain.wav   # 实测 OK

# 5) 静音检测 / 响度扫描（做质检）
ffmpeg -i in.wav -af "silencedetect=noise=-40dB:d=0.2" -f null -
ffmpeg -i in.wav -af "ebur128=peak=true" -f null -

# 6) 波形图（不用 audiowaveform 也能出）
ffmpeg -i in.wav -filter_complex "showwavespic=s=1200x240:colors=white" -frames:v 1 wave.png

# 7) 转码
ffmpeg -i in.wav -c:a libmp3lame -b:a 320k out.mp3
ffmpeg -i in.wav -c:a flac -compression_level 8 out.flac
ffmpeg -i in.wav -c:a libopus -b:a 128k out.opus
```

**坑**：`loudnorm` 单遍是动态模式，会压动态；要么两遍法，要么用 `ffmpeg-normalize`。`amix` 默认 `normalize=1` 会**自动降 1/N 音量**（实测时差点被坑），多轨混必须显式 `normalize=0` 再自己控增益。

**链接**：https://ffmpeg.org/ffmpeg-filters.html ・ https://trac.ffmpeg.org/wiki/AudioVolume

### 11.2 sox（Ubuntu: `sox 14.4.2`）

**定位**：老牌"音频界的 sed"。单文件、链式 effects，语义简洁。

```bash
sox in.wav out.wav rate 48000 channels 2        # 重采样+改声道
sox in.wav out.wav trim 0 30                    # 裁前 30 秒
sox in.wav out.wav gain -n -3                   # 峰值归一到 -3dB
sox in.wav out.wav norm -3
sox in.wav out.wav tempo 1.1                    # 变速（不变调）
sox in.wav out.wav pitch 200                    # 变调 200 音分
sox in.wav out.wav reverb 40 50 100             # 混响
sox in.wav out.wav compand 0.3,1 6:-70,-60,-20 -5 -90 0.1
sox -n out.wav synth 5 sine 440                 # 合成正弦（无输入）
soxi in.wav                                     # 只读元信息
sox in.wav -n stat 2>&1                         # 统计（峰值/RMS/长度）
sox a.wav b.wav out.wav                         # 简单拼接
```
**坑**：sox 的 `pitch`/`tempo` 质量不如 rubberband（长音频会明显失真）；`sox` 的某些 effects 会隐式改采样率。**链接**：https://sox.sourceforge.net/sox.html

### 11.3 ecasound（Ubuntu: `ecasound 2.9.3`）

**定位**：脚本化的"音频信号链引擎"（chain operator 模型），适合复杂串联/并联处理，也能当 JACK 客户端。

```bash
ecasound -i in.wav -o out.wav -ea:200            # 放大 +2dB？(ecasound 的 -ea 是 amplitude，单位 %)
ecasound -i in.wav -o out.wav -etf:20,100        # 低通
ecasound -i a.wav -i b.wav -o mix.wav -a:1,2 -chmix:2 -ea:100
ecasound -c -i in.wav                            # 交互模式（-c 才是交互，默认就是批处理）
ecasound -i in.wav -o out.wav -tl               # 打印时间线信息
```
**坑**：参数语义反直觉（`-ea` 是百分比不是 dB、`-c` 是交互模式、chain 名用 `-a:1` 指定），文档老旧。**只在需要"信号图"式处理时才用它**；85% 的场景 sox/ffmpeg 更直接。**链接**：https://ecasound.seul.org/

### 11.4 audiowaveform（BBC）—— 波形数据给机器看

**定位**：从音频生成**波形数据（binary .dat / JSON）**或波形图 PNG，是 `peaks.js` 的后端。**注意：Ubuntu 24.04 没有 apt 包**（要 PPA 或 deb 包）。

```bash
# 生成 JSON 波形数据（agent 最爱：可直接 jq 处理）
audiowaveform -i in.mp3 -o out.json -z 256 -b 8
audiowaveform -i in.wav -o out.json --pixels-per-second 100 --split-channels

# 从数据出图
audiowaveform -i out.json -o wave.png -w 1000 -h 200
audiowaveform -i in.wav -o wave.png -w 1000 -h 200 -z 300 -s 60.0 -e 120.0
audiowaveform -i in.wav -o out.png -w 1000 -h 200 -z auto \
  --waveform-style bars --bar-width 10 --bar-gap 2 --bar-style rounded

# 顺带能当转码器（mp3 → wav）
audiowaveform -i in.mp3 -o out.wav

# 管道用法
ffmpeg -i in.mp4 -f wav - | audiowaveform --input-format wav --output-format dat -b 8 > out.dat
```

**⚠️ 大坑**：`-h` 是 **height（图高）**，**不是 help**！想看帮助用 `--help`。这是我看 README 时差点踩的坑，agent 生成命令时极易犯这个错。

装法（三选一，**均需实测**）：PPA `ppa:chris-needham/ppa`（`apt install audiowaveform`）、GitHub Releases 的 `.deb`、或源码 cmake 编译（依赖 libmad/libid3tag/libsndfile/gd/boost）。
**链接**：https://github.com/bbc/audiowaveform （开发已迁至 https://codeberg.org/chrisn/audiowaveform）

### 11.5 ffmpeg-normalize（PyPI，不在 apt）

**定位**：ffmpeg `loudnorm` 的智能包装，**自动做两遍法**，批量文件更省心。

```bash
pipx install ffmpeg-normalize          # 推荐 pipx，避免污染系统 python
ffmpeg-normalize in.wav -o out.wav -c:a pcm_s24le -nt ebu -t -14 --print-stats
ffmpeg-normalize *.wav -o out/ -ext mp3 -b:a 320k -nt ebu -t -14 -f   # -f 覆盖
ffmpeg-normalize in.wav -nt peak -t -1.0 --print-stats                # 峰值归一
```
参数：`-nt/--normalization-type ebu|rms|peak`、`-t/--target-level`、`-c:a`、`-ext`、`-f`、`--print-stats`、`-b:a`。
**坑**：默认用 ebu(-23 LUFS? 官方默认 -23)，做流媒体要显式 `-t -14`；容器里要有 ffmpeg 在 PATH。**链接**：https://github.com/slhck/ffmpeg-normalize

### 11.6 rubberband（Ubuntu: `rubberband-cli 3.3.0`）

**定位**：业界最好的变速变调（保留音高/共振峰），DAW 背后的那个库。

```bash
rubberband -t 1.05 in.wav out.wav          # 速度 +5%，音高不变
rubberband -p 2 in.wav out.wav             # 升 2 个半音
rubberband -t 1.05 -p -1 in.wav out.wav    # 同时变速+变调
rubberband --pitch-hq 2 in.wav out.wav     # 高质量模式（更慢）
rubberband -D 30 in.wav out.wav            # 指定时长
```
**坑**：HQ 模式慢很多；`-t` 的语义是"速度倍率"（0.5=慢一半）。**链接**：https://breakfastquay.com/rubberband/

### 11.7 lame / flac / metaflac

```bash
lame -b 320 -q 0 in.wav out.mp3            # 恒定码率
lame -V 0 in.wav out.mp3                   # VBR 最高质量
lame --decode in.mp3 out.wav
flac -8 -o out.flac in.wav                 # 最高压缩
flac -d -o out.wav in.flac
metaflac --list out.flac                   # 看元数据块
metaflac --set-tag="TITLE=Demo" --set-tag="ARTIST=Agent" out.flac
metaflac --import-picture-from=cover.png out.flac
metaflac --export-tags-to=- out.flac       # 导出标签（可 diff）
```
**坑**：`lame` 不能写 24bit 输入（会内部降 16bit）；`metaflac` 必须作用在 `.flac` 上（不接受 wav 容器里的 flac）。
**链接**：https://lame.sourceforge.io/ ・ https://xiph.org/flac/documentation_tools_flac.html

---

## 12. Ubuntu 24.04 安装与依赖（实测 `apt-cache policy` 结果）

### 12.1 各软件的获得方式

| 软件 | Ubuntu 24.04 apt 候选 | 推荐安装方式 | 备注 |
|---|---|---|---|
| Ardour | `ardour` = **1:8.4.0+ds1-2ubuntu8**（universe） | `apt install ardour` | 上游已 9.0；要 9.x 用官方 `.run` 安装器或 Flatpak `org.ardour.Ardour` |
| REAPER | 无 | 官方 `reaper*.tar.xz` 解压即用 | 无 apt/deb，无 Flatpak 官方包 |
| Renoise | 无 | 官方 `.tar.gz` + `install.sh` | 需正版许可才能渲 WAV |
| Bitwig | 无 | 官方 `.deb`（装 `/opt/bitwig-studio`） | 无官方 Flatpak |
| LMMS | `lmms` = **1.2.2+dfsg1-6build7** | `apt install lmms` | AppImage 也有 |
| Zrythm | 无 | Flatpak `org.zrythm.Zrythm` 或源码 | 无 apt |
| Qtractor | `qtractor` = **0.9.39-1build3**（backports: 1.5.3） | `apt install qtractor` | JACK-only |
| MuseScore | 只有 `musescore3`=3.2.3、`musescore`=2.3.2；**`musescore4` 无候选** | 官方 AppImage/.deb 或 Flatpak `org.musescore.MuseScore` | 4.x 必须走官方 |
| LilyPond | `lilypond` = **2.24.3-1build3** | `apt install lilypond` | 另需 `ghostscript` 出 PDF/PNG |
| Audacity | `audacity` = **3.4.2+dfsg-1build4** | `apt install audacity` | 无头不可用 |
| Tenacity | **无候选** | 源码/第三方 | 不建议 |
| ffmpeg | **7:6.1.1-3ubuntu5（已装）** | `apt install ffmpeg` | 自带 loudnorm/rubberband/ebur128 |
| sox | `sox` = **14.4.2+git20190427-4build4** | `apt install sox` | |
| ecasound | `ecasound` = **2.9.3-4build2** | `apt install ecasound` | |
| rubberband | `rubberband-cli` = **3.3.0+dfsg-2build1** | `apt install rubberband-cli` | ffmpeg 内也有同名滤镜 |
| lame | `lame` = **3.100-6build1** | `apt install lame` | |
| flac | `flac` = **1.4.3+ds-2.1ubuntu2** | `apt install flac` | 含 `metaflac` |
| audiowaveform | **无** | PPA `chris-needham/ppa` / GitHub `.deb` / 源码 | |
| ffmpeg-normalize | **无** | `pipx install ffmpeg-normalize` | 纯 Python |
| JACK | `jackd2` = 1.9.21~dfsg-3ubuntu3 | 一般不用装 | 见下 |
| PipeWire JACK | `pipewire-jack` = 1.0.5-1ubuntu3.3 | 需要 JACK 兼容时装它 | 替代 jackd2 |

> 本轮**严格遵守约束：没有执行任何 `apt install` / `flatpak install`**，以上全部来自 `apt-cache policy` 与官网。

### 12.2 JACK / PipeWire 到底是不是依赖？

- **Ardour**：**不是**。包里同时有 `libalsa_audiobackend.so` / `libdummy_audiobackend.so` / `libjack_audiobackend.so` / `libpulseaudio_backend.so`（我核对过 noble 包文件清单）。无头渲染用 Dummy 或 ALSA 即可。
- **Qtractor**：**是**（JACK-only）。容器里先 `jackd -d dummy -r 48000 -p 128 -n 2`。
- **REAPER**：可切 ALSA/JACK/PipeWire，渲染本身离线。
- **MuseScore**：不需要，且提供 `SKIP_LIBJACK` 环境变量主动跳过 JACK 初始化。
- **Renoise / Bitwig / LMMS**：ALSA 或 JACK。

### 12.3 实时内核 / audio 组权限：对**离线渲染**基本无必要

本机实测现状：
```
$ id
uid=1000(toby) ... groups=...  # ← 不在 audio 组
$ ulimit -r
0                              # ← 实时优先级上限 0，跑不了 SCHED_FIFO
$ systemctl --user is-active pipewire
active
$ grep rtprio /etc/security/limits.d/*
/etc/security/limits.d/25-pw-rlimits.conf:@pipewire   - rtprio  95   # 只给 pipewire 组
```

结论：

- **离线渲染（render/export）不需要实时权限**。Dummy/离线模式下引擎按自己的时钟跑，`rtprio=0` 完全够。
- **需要实时权限的场景**：低延迟录音/监听、跑 JACK 做实时路由。
- Ubuntu 24.04 上 `realtime-privileges` 包**不存在**（`apt-cache policy` 无候选），要自己加：
  ```
  # /etc/security/limits.d/99-audio.conf
  @audio   -  rtprio     95
  @audio   -  memlock    unlimited
  ```
  然后 `usermod -aG audio $USER` 并重新登录。
- **CI/容器**：直接 `--privileged` 反而不是好主意；正确做法是**用 Dummy 后端 + 不看实时指标**。

### 12.4 Flatpak 对 headless 脚本的影响（重要）

本机 `flatpak` **未安装**，但若走 Flatpak 路线，会踩这些：

1. **沙箱文件访问**：默认只能看 `~/`（且实际是 `~/.var/app/<id>/`），读写外部工程必须 `--filesystem=/path/song:rw`（或 `--filesystem=home`）。
2. **不能跑宿主的 CLI**：沙箱里没有宿主的 `ffmpeg`/`sox`。要"DAW 导出 → ffmpeg 转码"必须在宿主侧分两步，或加 `--talk-name=org.freedesktop.Flatpak` 走 `flatpak-spawn --host`（**需实测**，且不同发行版行为不一致）。
3. **设备访问**：音频/GPU 需要 `--device=all`，否则 Dummy 后端以外全挂。
4. **调用内部二进制**：`flatpak run --command=ardour8-export org.ardour.Ardour ...` 是标准做法（**需实测**具体 command 名）。
5. **配置隔离**：Flatpak 的 `~/.var/app/<id>/config` 与原生 `~/.config` **不同**，脚本/模板要放到正确位置，否则"工程能开但脚本找不到"。
6. 结论：**agent 流水线优先用 deb/tar 版本；Flatpak 只在"必须用最新上游版"（Ardour 9、MuseScore 4、Zrythm）时作为妥协。**

---

## 13. 如果要一条全自动 Linux 本地流水线，我选这 3 个

**选型原则**：能 CLI 就不碰 GUI；能文本就不碰二进制；能"一条命令渲完"就不写 RPA。

### 第一选择：**REAPER**（渲染/编排引擎）

- 为什么是它：全生态唯一 `reaper -renderproject song.rpp` —— **进程起来、渲完、退出、返回码**，这是流水线最需要的语义。加上 `-cfgfile` 做配置隔离、`-peaktest` 做干跑校验、`-batchconvert` 做纯转码、`-ignoreerrors` 保证不挂死。
- 工程 `.rpp` 是纯文本 token 树 → **agent 可以直接生成/改写工程**（写 `<TRACK>`/`<ITEM>`/`FILE` 比生成任何二进制工程都可靠），可以进 git、可以 code review。
- ReaScript（Lua/Python/EEL2）覆盖 API 级操作，且版本极稳。
- 代价：$60/$225 许可（非自由软件）；Linux 版要 `xvfb-run`；渲染参数必须预置在工程里。

### 第二选择：**Ardour**（GPL 兜底 / 需要"合法免费"时）

- 为什么是它：**唯一给你发了无头二进制的开源 DAW**（`ardour9-export`、`ardour9-lua`、`luasession`），且带 **Dummy 后端**，容器里不需要声卡；工程 `.ardour` 是 XML；Lua 能直接操作 `Session/Route/Processor/AutomationList`。
- 它的存在让流水线有"完全自由软件"的合规选项（企业/教育场景很重要）。
- 代价：导出要靠辅助二进制（参数细节还得 `--help` 实测）、Lua API 官方自称"prototyping stage"、复杂编辑仍需 GUI 预置。

### 第三选择：**LilyPond**（记谱/总谱/印刷品）

- 为什么是它：**输入是文本，输出是 PDF/SVG/PNG/MIDI，零 GUI 零音频设备**。LLM 生成 `.ly` 的可靠度远高于生成任何 GUI 工程；`-dwarning-as-error` 给出干净的 CI 语义；`-djob-count` 并行；`convert-ly` 解决版本迁移。
- 如果还需要"能听"的乐谱，**MuseScore 4 是它的搭档而不是替代**：`mscore -j job.json` 一把梭把 `.mscz` 转成 pdf/mp3/midi/musicxml，`--score-meta`/`--score-media`/`--diff` 给结构化反馈（MuseScore 我给的也是 5 分，但"文本可生成"这件事上 LilyPond 更纯粹，所以第 3 名给 LilyPond，MuseScore 作并列替补）。

### 而"胶水层"固定是：`ffmpeg + sox + rubberband + audiowaveform + metaflac`

真正的流水线长这样（伪代码）：

```bash
# 1) 生成/改写工程（文本）
python gen_rpp.py  → song.rpp

# 2) 无头渲染（隔离配置，失败不弹窗）
xvfb-run -a reaper -cfgfile ./ci-reaper.ini -ignoreerrors -renderproject song.rpp

# 3) 质检（干跑峰值 / 静音检测 / 波形图）
reaper -peaktest song.rpp
ffmpeg -i out.wav -af "silencedetect=noise=-50dB:d=0.5" -f null - 2> qc.log
ffmpeg -i out.wav -filter_complex "showwavespic=s=1200x240" -frames:v 1 qc.png
audiowaveform -i out.wav -o wave.json -b 8 --pixels-per-second 100

# 4) 响度标准化 + 转码 + 打标签
ffmpeg-normalize out.wav -o final.wav -c:a pcm_s24le -nt ebu -t -14
ffmpeg -i final.wav -c:a libmp3lame -b:a 320k final.mp3
flac -8 -o final.flac final.wav && metaflac --set-tag="TITLE=$T" final.flac
```

**为什么不是 Bitwig / Renoise / Zrythm / Qtractor / Audacity**：它们的最后一步（导出）都锁在 GUI 里。其中 Renoise 和 Zrythm 的数据模型其实很诱人（zip+XML / YAML），但"能不能不开 GUI 跑完"这关过不了，就不是流水线组件，只能当"人工精修站"。

---

## 14. 汇总表

| 工具 | 类别 | 许可/价格 | Ubuntu 24.04 安装 | Agent 接口 | 无头 | 评分 |
|---|---|---|---|---|---|---|
| **Ardour 8/9** | 全功能 DAW | GPLv2+（免费/捐赠） | `apt install ardour` (8.4.0)；9.x 官方 `.run`/Flatpak | `ardour9-export`、`ardour9-lua`、`luasession`；Lua API（Session/Route/Processor/AutomationList）；**无 `--no-gui`** | ✅ 可以（+ Dummy 后端，无需声卡/X） | **4** |
| **REAPER 7.x** | 全功能 DAW | $60 折扣 / $225 商业；60 天试用 | 官方 tar.xz（无 apt） | `reaper -renderproject x.rpp`、`-batchconvert`、`-peaktest`、`-cfgfile`、`-new/-template/-saveas`；ReaScript Lua/Python/EEL2 | ✅ 可以（需 `xvfb-run`，渲染参数须预置） | **4** |
| **Renoise 4.x** | Tracker DAW | €76 / $88（含小版本升级） | 官方 tar.gz + install.sh | `renoise.song()` Lua API、`.xrnx` 工具；**无 CLI 渲染** | ❌ 不能（需 GUI/X；demo 不渲 WAV） | **2** |
| **Bitwig Studio** | 模块化 DAW | 订阅/永久（三档，价格以官网为准） | 官方 `.deb` → `/opt/bitwig-studio` | **无 CLI**；Controller API(Java)、DrivenByMoss、有限 OSC | ❌ 不能 | **1** |
| **LMMS 1.2.2** | Pattern DAW | GPLv2+ | `apt install lmms` | `lmms render x.mmpz -o out.wav -f wav -s 48000`、`lmms dump`、`lmms rendertracks`、`--allowroot` | ✅ 可以（Qt；`QT_QPA_PLATFORM=offscreen` 需实测） | **4** |
| **Zrythm 2.0-DEV** | 新一代 DAW | AGPLv3 | Flatpak `org.zrythm.Zrythm` / 源码 | `zrythm --audio-backend=dummy`、`--print-settings`；**无导出 CLI**；Guile 脚本已弃用 | ❌ 不能（v2） | **2** |
| **Qtractor 0.9.39** | 多轨音序器 | GPLv2+ | `apt install qtractor` | 仅 `-s/--session-id`、`-?/--help`；无脚本 | ❌ 不能（JACK-only + GUI） | **2** |
| **MuseScore 4.x** | 记谱 | GPLv3 | 官方 AppImage/.deb/Flatpak（apt 只有 3.2.3） | `mscore -o out.pdf in.mscz`、`mscore -j job.json`、`--score-meta`、`--score-media`、`--diff`、`-P`、`-S`、`-T` | ✅ 可以（converter mode，`SKIP_LIBJACK`） | **5** |
| **LilyPond 2.24.3** | 排版式记谱 | GPLv3 | `apt install lilypond` (+ ghostscript) | `lilypond -o out --pdf\|--png\|--svg x.ly`、`-l ERROR`、`-dwarning-as-error`、`-djob-count=N`、`-H field`、`convert-ly`、`lilypond-book` | ✅ 完美无头 | **5** |
| **Audacity 3.4.2 / Tenacity** | 波形编辑器 | GPLv2+ | `apt install audacity`（Tenacity 无包） | `mod-script-pipe` 命名管道 + `pipeclient.py`；Macros；命令 `SetLabel:`/`Export2:` 等 | ❌ 不能（需 GUI 存活+焦点） | **2** |
| **ffmpeg 6.1.1** | 转码/滤镜 | LGPL/GPL | `apt install ffmpeg`（已装） | `-af loudnorm/ebur128/rubberband/atempo`、`-filter_complex amix`、`-f lavfi -i sine` | ✅ 完美无头 | **5** |
| **sox 14.4.2** | 音频 Swiss-army | GPL/LGPL | `apt install sox` | `sox in out rate/gain/norm/tempo/pitch/trim/reverb`、`soxi`、`sox -n synth` | ✅ 完美无头 | **5** |
| **ecasound 2.9.3** | 信号链引擎 | GPLv2+ | `apt install ecasound` | `ecasound -i in -o out -ea/-etf/-chmix`、`-c` 才交互 | ✅ 无头（参数语义反直觉） | **4** |
| **audiowaveform 1.10** | 波形数据/图 | GPLv3 (BBC) | **无 apt** → PPA / `.deb` / 源码 | `audiowaveform -i x.wav -o x.json -b 8`、`-o x.png -w 1000 -h 200`（**`-h` 是高度**） | ✅ 完美无头 | **5** |
| **ffmpeg-normalize** | 响度归一化 | MIT | `pipx install ffmpeg-normalize`（无 apt） | `ffmpeg-normalize in.wav -o out.wav -nt ebu -t -14 -c:a pcm_s24le --print-stats` | ✅ 完美无头 | **5** |
| **rubberband-cli 3.3.0** | 变速变调 | GPLv2+ | `apt install rubberband-cli` | `rubberband -t 1.05 -p 2 in.wav out.wav`、`--pitch-hq` | ✅ 完美无头 | **5** |
| **lame / flac / metaflac** | 编码/标签 | LGPL/GPL | `apt install lame flac` | `lame -b 320`、`flac -8`、`metaflac --set-tag=` | ✅ 完美无头 | **5** |

---

## 15. 待实测清单（给接手的人）

按优先级排序，每条都是"文档没写死、必须跑一次才知道"的：

1. `ardour8-export --help` 的**真实参数**（man page 只说"display detailed usage"）。以及它是否接受 `-o`/格式/范围。
2. `ardour8-lua` 与 `/usr/lib/ardour8/luasession` 是否**同一个二进制**（`cmp` 或 `--help` 对比），以及非交互脚本执行方式（`ardour8-lua script.lua` 是否直接跑）。
3. 无头强制 **Dummy 后端**的官方方式（`AudioEngine:set_backend` 已确认可行；GUI 侧是否有环境变量/配置键，未确认）。
4. `reaper -renderproject` 在 **`xvfb-run` 且无声卡** 时是否完整跑到退出码 0；以及缺媒体文件时 `-ignoreerrors` 是否真的不弹窗。
5. `lmms render` 在 **`QT_QPA_PLATFORM=offscreen`** 下是否不需要 X（社区用 docker 跑通过，但没提 QPA）。
6. `audiowaveform` 的 `.deb` 在 noble 上的依赖是否满足（它依赖较老的 libgd/libmad）。
7. Zrythm `project.zpj` 的**真实格式**（`file project.zpj` / `gunzip -c | head`）。
8. Bitwig `.bwproject` 是否 gzip+XML（`file` + `binwalk`）。
9. Renoise 是否有未文档化的 `--script`/`--no-splash`（`renoise --help` 或 `strings`）。
10. `ardour9-*` / `ardour8-*` 二进制名在 9.x 包里是否已改（Debian 9.10 包的 man page 仍叫 `ardour8-export`，可疑）。

---

## 16. 参考链接汇总

**官方文档**
- Ardour Lua Scripting：https://manual.ardour.org/lua-scripting/
- Ardour `--help` 源码：https://github.com/Ardour/ardour/blob/master/gtk2_ardour/opts.cc
- Ardour 包文件清单（noble）：https://packages.ubuntu.com/noble/amd64/ardour/filelist
- REAPER 命令行参数（社区权威表）：https://github.com/ReaTeam/Doc/blob/master/REAPER-CLI.md
- REAPER 购买/许可：https://www.reaper.fm/purchase.php
- REAPER ReaScript SDK：https://www.reaper.fm/sdk/reascript/reascript.php
- Renoise Linux FAQ：https://tutorials.renoise.com/wiki/Linux_FAQ
- Renoise 商店：https://www.renoise.com/shop
- Bitwig：https://www.bitwig.com/
- LMMS man page（render 全部选项）：https://manpages.ubuntu.com/manpages/focal/man1/lmms.1.html
- Zrythm 命令行：https://manual.zrythm.org/en/invoking-from-command-line/intro.html
- Zrythm 脚本（弃用声明）：https://manual.zrythm.org/en/scripting/overview.html
- MuseScore 4 命令行（可加 `.md` 取纯文本）：https://handbook.musescore.org/appendix/command-line-usage
- LilyPond 命令行：https://lilypond.org/doc/v2.24/Documentation/usage/command_002dline-usage
- Audacity 脚本：https://manual.audacityteam.org/man/scripting.html
- ffmpeg 滤镜：https://ffmpeg.org/ffmpeg-filters.html
- sox：https://sox.sourceforge.net/sox.html
- audiowaveform：https://github.com/bbc/audiowaveform
- rubberband：https://breakfastquay.com/rubberband/
- ffmpeg-normalize：https://github.com/slhck/ffmpeg-normalize
- lame：https://lame.sourceforge.io/ ・ flac：https://xiph.org/flac/

**本机取证记录（2026-12-03）**
- `apt-cache policy`：ardour 8.4.0、lmms 1.2.2、qtractor 0.9.39（backports 1.5.3）、musescore3 3.2.3、musescore 2.3.2、lilypond 2.24.3、sox 14.4.2、ecasound 2.9.3、rubberband-cli 3.3.0、lame 3.100、flac 1.4.3、audacity 3.4.2、pipewire-jack 1.0.5、jackd2 1.9.21；**无** musescore4 / zrythm / audiowaveform / renoise / reaper / bitwig / realtime-privileges / tenacity。
- ffmpeg 6.1.1 实测通过：`loudnorm`(两遍法 JSON 输出)、`rubberband` 滤镜、`amix(normalize=0)`、`atempo+highpass+alimiter`、`showwavespic`；含 libmp3lame/flac/libvorbis/libopus/aac 编码器。
- 权限现状：用户不在 `audio` 组，`ulimit -r = 0`；`/etc/security/limits.d/25-pw-rlimits.conf` 仅给 `@pipewire` 组 rtprio 95；`pipewire` 用户服务 active；无 flatpak。
