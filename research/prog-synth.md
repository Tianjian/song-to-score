# Linux/Ubuntu 上「用代码生成音乐」的引擎与库 —— 对 AI coding agent 的友好度调研

> 调研目标：给定一台 Ubuntu 机器，agent 能否只靠「写文本 → 跑命令 → 得到 .wav」，完全离线、无 GUI、无实时音频设备、可复现。
> 撰写时间：2026-12。所有命令均来自官方文档/源码核对；**本机未安装任何音频软件**（任务禁止 `apt install` / `pip install`），故凡未在本机跑过的命令标〔需实测〕。

---

## 0. 一句话结论（先看这个）

1. **真正「一条命令出 WAV」的是**：`csound`、`fluidsynth`、`timidity`、`sfizz_render`、`chuck --silent`（配合 `WvOut`）、`pd -batch`（配合 `writesf~`）。
2. **真正「Python 里调 API 就出 WAV」的是**：`pedalboard`、`DawDreamer`、`soundfile` + `numpy/scipy`。这三个是 agent 的最优解，全部 `pip install` 可装、无需音频设备、无需 X11。
3. **live-coding 系（Tidal / Sonic Pi / Strudel / Orca / VCV Rack / Surge XT CLI）本质是「驱动一个实时音频后端」**，不是渲染器。要出文件得额外录音或搭 OSC 桥，agent 友好度普遍 1–3 分。
4. **本地 AI 音乐（MusicGen / Stable Audio Open / ACE-Step / YuE）能出 60 秒音乐，但不幂等、吃显存、装起来最脆**。本机 RTX 2060 **6 GB** 只够跑 MusicGen-small / ACE-Step(优化后) / RAVE，YuE2 要 24 GB，直接排除。
5. 若目标是「纯代码做 60 秒可复现 BGM」：**首选 Csound（单文件 .csd）**，次选 **Python(numpy) + pedalboard**，第三 **DawDreamer + 内联 Faust**。见 §9。

---

## 1. 本机环境快照与评分口径

### 1.1 实测到的环境（这些是本次真实探测结果）

| 项 | 值 |
|---|---|
| OS | Ubuntu 24.04.5 LTS (noble) |
| CPU | i7-1165G7，8 线程 |
| RAM | 15 GB |
| GPU | RTX 2060，**6144 MiB**，驱动 575.57.08 / CUDA 12.9 |
| 音频栈 | pipewire + wireplumber 已装，`/dev/snd` 存在（controlC0-C2） |
| Python | 3.12.3 系统级；`~/.local` 里 numpy **2.4.1**，scipy 1.17.0 |
| 已装 CLI | ffmpeg 6.1.1；**csound/scsynth/chuck/pd/fluidsynth/faust/lilypond/sox 全部未装** |
| 包管理器 | 已装 uv（`~/.local/bin/uv`）、pipx 无、conda 无 |

**本机已踩到的第一个坑（真实复现）**：系统 `numpy` 是 2.4.1（`~/.local` 覆盖），而发行版 `matplotlib` 是针对 numpy 1.x 编译的，`import matplotlib` 直接抛
`A module that was compiled using NumPy 1.x cannot be run in NumPy 2.4.1`。
→ 音频项目**必须**用独立虚拟环境（`uv venv`），不要往系统 Python 里混装。

### 1.2 已核对可装版本（`apt-cache policy` / `pip index versions`，非安装）

| 包 | 渠道 | 候选版本 |
|---|---|---|
| csound | apt | **6.18.1**（1:6.18.1+dfsg-1ubuntu4） |
| python3-csound (ctcsound) | apt | 6.18.1；PyPI `ctcsound` **6.17.1** |
| supercollider / supercollider-server | apt | 3.13.0 |
| sc3-plugins | apt | 3.9.1 |
| chuck | apt | 1.5.2.1 |
| puredata | apt | 0.54.1 |
| sonic-pi | apt | 3.2.2（不是 4.x） |
| fluidsynth | apt | 2.3.4 |
| fluid-soundfont-gm（GM 音源） | apt | 3.1 |
| timidity | apt | 2.14.0 |
| faust | apt | 2.70.3 |
| lilypond / musescore3 | apt | 2.24.3 / 3.2.3 |
| ghc / cabal-install | apt | 9.4.7 / 3.8.1.0 |
| jackd2 / lilv-utils(含 lv2apply) | apt | 1.9.21 / 0.24.22 |
| **vcvrack / cardinal / surge-xt / sfizz** | apt | **无此包**（必须下载 release 或自行编译） |
| pedalboard | PyPI | 0.9.26 |
| dawdreamer | PyPI | 0.9.0 |
| librosa / soundfile / pydub | PyPI | 1.0.1 / 0.14.0 / 0.25.1 |
| mido / pretty_midi / miditoolkit | PyPI | 1.3.3 / 0.2.11 / 1.0.1 |
| music21 / abjad / pyloudnorm | PyPI | 10.5.2 / 3.31 / 0.2.0 |
| audiocraft / stable-audio-tools / acids-rave | PyPI | 1.3.0 / 0.0.19 / (acids-rave) |
| ddsp / magenta-rt | PyPI | 3.7.0 / 2.0.3 |
| acestep | PyPI | **不存在**（需 clone 仓库 `pip install -e .`） |

### 1.3 评分口径（1–5）

| 分 | 含义 |
|---|---|
| 5 | 一条命令/pip 一个包 → 确定性地得到 WAV；无需音频设备、无 GUI、无后台进程；错误信息清晰 |
| 4 | 同上，但要写 10–40 行脚本，或要额外装一个数据/音源文件 |
| 3 | 能跑通，但需要拼接两三个组件、或产物质量/参数需要人工听检 |
| 2 | 必须常驻进程/实时设备/GUI 辅助；agent 只能间接驱动 |
| 1 | 图形界面驱动、闭源、或根本无法无人值守运行 |

---

## 2. 经典可编程合成环境

### 2.1 Csound ★★★★★

- **定位**：1986 年至今的「音频编程语言 + 离线渲染器」，`.csd` 是纯文本（XML 包住 orchestra/score），天生就是「代码 → wav」。
- **headless**：✅ 完全。默认 `-o file.wav` 就是**离线、比实时快**地渲染，不需要声卡；`-odac` 才走声卡。
- **安装**：`sudo apt install csound`（6.18.1）。
  想要 7.0.0：官方 release 提供 `csound-linux-minimal-x86_64-7.0.0.zip`（GitHub `csound/csound` latest release 资产，已核实存在），解压即用；`csound` 命令名不变。
- **最小示例**（可直接存成 `bgm.csd`）：

```xml
<CsoundSynthesizer>
<CsOptions>
-o bgm.wav
</CsOptions>
<CsInstruments>
sr     = 44100
ksmps  = 32
nchnls = 2
0dbfs  = 1

instr pad
  icps  = cpsmidinn(p5)
  kenv  linsegr 0, 1.5, 1, p3-3, 1, 1.5, 0
  a1    poscil p4, icps
  a2    poscil p4, icps*1.004          ; 轻微失谐做宽
  aL    = (a1+a2)*0.5*kenv
  aR    = (a1*0.9+a2*1.1)*0.5*kenv
  aRL, aRR reverbsc aL*0.35, aR*0.35, 0.72, 6000
  outs  aL+aRL, aR+aRR
endin
</CsInstruments>
<CsScore>
t 0 60
i "pad"  0 6 0.12 48
i "pad"  6 6 0.12 55
i "pad" 12 6 0.12 60
i "pad" 18 6 0.12 63
i "pad" 24 6 0.12 55
i "pad" 30 6 0.12 60
i "pad" 36 6 0.12 65
i "pad" 42 6 0.12 63
i "pad" 48 6 0.12 58
i "pad" 54 6 0.12 60
</CsScore>
</CsoundSynthesizer>
```

```bash
csound -d -o bgm.wav bgm.csd        # -d = 不弹曲线窗口
```

- **Python 绑定**：`ctcsound`（PyPI 6.17.1，配 csound 6.x）或 apt `python3-csound`；`ctcsound.Csound().compileCsd(...)` + `perform()`，可拿 float 数组自己写 wav。Csound 7 的绑定仍在演进〔需实测〕。
- **坑**：
  - 6.x 与 7.x 的 opcode/语法有少量不兼容（老工程未必能直接在 7 上跑）；
  - `CsOptions` 里若写死 `-odac`，会被命令行 `-o` 覆盖（命令行优先），但容易被忽略；
  - 采样率/`nchnls` 写在 orchestra 头部，改错会静默出单声道；
  - 大量 opcode 名字古老（`poscil`/`oscil`/`foscil`），模型容易记混参数顺序。
- **链接**：<https://csound.com> ・ 手册 <https://csound.github.io/docs/manual/index.html>（`CommandFlags.html` 是命令行权威） ・ <https://github.com/csound/csound>
- **agent 友好度：5/5**（单文件、单命令、确定性、错误信息可读）。唯一门槛是「要会写 Csound 语法」，而这正是 LLM 相对擅长的。

### 2.2 SuperCollider（sclang + scsynth + NRT）★★★★☆

- **定位**：Smalltalk 风格的实时合成语言 + 独立音频服务器 `scsynth`（OSC 控制）。**离线渲染靠 NRT 模式**。
- **headless**：✅ 两种路子
  1. **NRT（推荐给 agent）**：`scsynth` 用 `-N` 启动，不连网络、不走声卡，只读一个二进制 OSC「score」文件，**以尽可能快的速度**算完写 wav。官方文档明确：`-N` 模式下服务器只从 OSC 命令文件读、无网络、无交互、速度只取决于负载。
  2. 常规：`scsynth -u 57110` 起服务器，`sclang` 通过 OSC 推命令（实时，要声卡或 JACK dummy）。
- **安装**：`sudo apt install supercollider supercollider-server sc3-plugins`（3.13）。
- **最小示例 A —— 纯 NRT（一个 .scd，sclang 直接跑完退出）**：

```supercollider
// nrt.scd  ——  sclang nrt.scd
(
var server = Server(\nrt, options: ServerOptions.new.numOutputBusChannels_(2));
var score, synth;
score = Score([
    [0.0, ['/d_recv', SynthDef(\pad, { |out, freq = 220, amp = 0.2|
        var env = EnvGen.kr(Env.linen(1.5, 57, 1.5), doneAction: 2);
        Out.ar(out, Splay.ar(SinOsc.ar(freq * [1, 1.005]) * amp * env))
    }).asBytes]],
    [0.0, (synth = Synth.basicNew(\pad, server, 1000)).newMsg(args: [freq: 220])],
    [58.0, synth.freeMsg]
]);
score.recordNRT(
    outputFilePath: "/home/toby/Desktop/LinuxMusic/research/nrt.wav".standardizePath,
    headerFormat: "wav", sampleFormat: "int16",
    options: server.options, duration: 60,
    action: { 0.exit }        // 渲染完退出，否则 sclang 会挂着
);
)
```

```bash
sclang nrt.scd          # 非交互执行脚本〔需实测：无 0.exit 会挂住〕
```

- **最小示例 B —— 实时路线 + OSC**：
  `scsynth -u 57110 -a 2 -i 0`（服务器）→ 另开进程发 OSC `/s_new`；或用 `python-osc`（PyPI 1.10.3）从 Python 控制。
- **坑（这是 SC 最大的 agent 门槛）**：
  - `sclang` 是**交互式解释器**，脚本末尾不 `0.exit` 就永远不退出 → agent 会超时；
  - `SynthDef` 必须先 `/d_recv` 到服务器，否则 NRT score 里 `/s_new` 无声（静默失败，只有 0 字节/静音 wav）；
  - `Score.recordNRT` 的 `duration` 小于音符长度会截断；
  - 服务器启动时若打不开声卡会报错退出（NRT 模式不打开声卡，所以不受影响）；
  - SC 语法与主流语言差异大，LLM 常在 `{ }` vs `( )`、`~var`、`|args|` 上出错。
- **链接**：<https://supercollider.github.io> ・ NRT 指南 <https://doc.sccode.org/Guides/Non-Realtime-Synthesis.html>
- **agent 友好度：4/5**（NRT 这条路非常好，但脚本模板必须背下来，且退出逻辑要写对）。

### 2.3 ChucK ★★★★☆

- **定位**：强时间语义（`now`/`1::second`）的实时合成语言，`.ck` 纯文本；离线渲染靠 `WvOut` 写文件 + `--silent` 关掉声卡。
- **headless**：✅ `--silent`（`-s`）在源码里就是把 `g_enable_realtime_audio` 置 FALSE（`src/host/chuck_main.cpp` 已核对），即不打开音频设备。默认 `vm_halt=TRUE`，最后一个 shred 结束就退出。
- **安装**：`sudo apt install chuck`（1.5.2.1；最新 1.5.4 需自行编译）。ChuGins（扩展 UGen 包）**不在 apt**，要单独编译/下载〔需实测〕。
- **最小示例**（`render.ck`）：

```chuck
// chuck --silent render.ck
WvOut w => blackhole;               // 只写文件，不出声
"/home/toby/Desktop/LinuxMusic/research/chuck.wav" => w.wavFilename;

SinOsc s => w;
220.0 => s.freq;
0.15 => s.gain;

60::second => now;                  // 推进虚拟时间 = 渲染 60 秒
w.closeFile();
```

```bash
chuck --silent render.ck            # 需实测：是否以「快于实时」的速度跑完
```

- **坑**：
  - `WvOut` 是**把 UGen 接到它上面**（`SinOsc s => w;`），不是 `w => dac` 那种写法，容易写反；
  - 立体声要用 `WvOut2` 并显式给左右声道；
  - `--silent` 下没有 `dac`，任何 `=> dac` 都变成黑洞（不报错、只是没输出）；
  - apt 版本 1.5.2.1 比官方 1.5.4 旧，部分新特性（如某些 chugin）缺失；
  - `WvOut` 写文件是「一次成型」，中途 kill 会留下半截 wav。
- **链接**：<https://chuck.stanford.edu> ・ <https://github.com/ccrma/chuck>
- **agent 友好度：4/5**（语法极简、`--silent` + `WvOut` 组合稳定；比 SC 好写，但生态/文档比 Csound 少）。

### 2.4 Pure Data（pd）★★★☆☆

- **定位**：Miller Puckette 的图形化数据流环境，但 `.pd` 文件**本身是纯文本**，可以程序生成。
- **headless：能，但要说清楚「哪种能」**（已读 `src/s_main.c` 源码核实）：
  - `pd -batch` 官方帮助原文是 **"run off-line as a batch process"**，并且源码里 `if (sys_batch)` 会**强制关掉 GUI、实时优先级、音频输入输出设备、MIDI**。
    → 所以 `-batch` 是**真离线**：不需要声卡，DSP 图照样跑，但**只能靠 `writesf~` 写文件**（`dac~` 被禁用）。
  - `pd -nogui` 只是不起 tk 界面，**仍然会打开音频设备**（源码注释也提到 `-nogui` 下 pd~ 子进程会先打开音频设备的问题）。
  - `-send "msg"` 是「加载完 patch 之后，在启动时发一条消息」，用来触发播放：`-send "pd dsp 1"`。
  - 结论：**headless 可行，但只有 `-batch` + `writesf~` 这一条路是可靠的**。
- **安装**：`sudo apt install puredata`（0.54.1），扩展 `pd-cyclone`、`pd-else`、`pd-zexy`（apt 有 cyclone）。
- **最小示例**：

```bash
# patch 里必须有: loadbang -> "start" 消息 -> writesf~ 打开文件; 以及 adc~ 或振荡器 -> writesf~
pd -batch -nogui -open render.pd -send "pd dsp 1"
```

- **坑**：
  - `.pd` 文本格式是 `#N canvas` / `#X obj x y 类名 参数` / `#X connect a b c d` 的坐标+索引结构，**手写极易错位**（连线索引写错就静默无声）；建议「模板 patch + 只改参数」或改用 libpd；
  - `-batch` 下没有实时时钟，`writesf~` 何时结束、进程何时退出需要 patch 内自己 `pd quit`，否则会挂住；
  - `writesf~` 的采样率跟随 `-samplerate`，与 patch 内 `block~` 设置不匹配时会变速；
  - `-batch` 模式下 stdout 只剩错误，调试靠 `-verbose`。
- **链接**：<https://puredata.info> ・ <https://github.com/pure-data/pure-data>
- **agent 友好度：3/5**（能无人值守出 wav，但 patch 是「图」不是「代码」，生成难度高，属于 agent 的弱项）。

### 2.5 Sonic Pi ★★☆☆☆（官方无 CLI）

- **定位**：面向教学的 Ruby DSL live-coding 环境（Ruby 前端 + Erlang/Elixir 调度 + SuperCollider 后端）。**没有官方命令行接口**。
- **headless**：⚠️ 只能靠第三方。
  - 官方从 3.x 到 4.x 都没有 `sonic-pi --cli` 这种选项；apt 里只有 3.2.2 的桌面版。
  - **第三方** `sonic-pi-tool`（Rust 版 by lpil；**Python 重写版 by emlyn**，已读其 README）：通过 OSC 与 Sonic Pi 服务器通信，**默认端口 4557（命令）/ 4560（OSC cue）**；命令有 `check / start-server / eval / eval-file / eval-stdin / run-file / osc / record / stop / shutdown`。
    其中 **`start-server` 可以在不启动 GUI 的情况下拉起 Sonic Pi 服务器进程**，`record` 可以把声音录成 wav —— 这是 Sonic Pi 唯一现实的 headless 路径。
  - 另有 `sonic-pi-cli`（Python，社区维护）思路相同，能力更少。
- **安装**：

```bash
sudo apt install sonic-pi            # 3.2.2，很旧
# 4.x 用官网 .deb / AppImage / Flathub
pip install click oscpy psutil       # 第三方 sonic-pi-tool 的依赖
```

- **最小示例**（第三方工具，〔需实测〕）：

```bash
sonic-pi-tool.py start-server
sonic-pi-tool.py eval-file song.rb
sonic-pi-tool.py record --duration 60 out.wav
sonic-pi-tool.py shutdown
```

- **坑**：
  - 没有官方支持，**版本一改（尤其 4.x 换了 Elixir/端口握手方式）第三方工具就断**；
  - 需要 Ruby + Erlang + SuperCollider 三套运行时，apt 版 3.2.2 与 4.x 的 `sonic-pi` 目录结构不同；
  - Ruby DSL 的「时间」是实时推进的，**没有离线渲染模式**，只能「边播边录」；
  - 首次运行要下载 sample 包，离线机器会卡住。
- **链接**：<https://sonic-pi.net> ・ <https://github.com/sonic-pi-net/sonic-pi> ・ <https://github.com/emlyn/sonic-pi-tool>
- **agent 友好度：2/5**（教学生态很好，但作为「代码→wav」的自动化组件，它是最差的一档：无官方 CLI、只能实时录音、依赖三套运行时）。

---

## 3. 现代 live-coding

### 3.1 TidalCycles ★★☆☆☆

- **定位**：Haskell 写的 pattern DSL（`d1 $ s "bd*4"`），**本身不发声**，把事件通过 OSC 发给 SuperDirt（SuperCollider 里的采样器/合成器）。
- **headless**：⚠️ 半。Tidal 侧（GHC）完全 headless；**发声必须有 scsynth 在跑**（实时）。要离线出文件：`SuperDirt` 里 `s.record` 录音，或把 pattern 查询成事件表再自己渲染 —— **官方没有「Tidal → wav」的一步命令**。
- **安装**（apt 三件套 + cabal，官方 Linux 文档路径）：

```bash
sudo apt install git jackd2 qjackctl zlib1g-dev gcc g++ ghc cabal-install
sudo apt install supercollider sc3-plugins
cabal update && cabal install tidal --lib
# 然后 sclang 里装 SuperDirt（Quark）：
#   Quarks.install("SuperDirt","v1.7.4"); thisProcess.recompile;
```

- **最小示例**：

```bash
# 1) 起音频服务器（无桌面的机器用 JACK dummy 或 ALSA null）
jackd -d dummy -r 48000 &            # 〔需实测：jack2 dummy driver〕
sclang -D superdirt_boot.scd &        # 里面 SuperDirt.start
# 2) 起 Tidal
ghci -XOverloadedStrings
> :script /home/toby/.cabal/share/x86_64-linux-ghc-9.4.7/tidal-1.10.0/BootTidal.hs
> d1 $ s "bd*4" # speed 1.2
```

- **坑**：
  - **GHC 版本**：发行版 ghc 9.4.7，Tidal 1.10.0 的 `tested-with` 列到 `GHC == 9.4.8 / 9.8.2`，9.4.7 可用但属于「擦边」；再新/再旧的 Tidal 常要求 ghcup 装指定 GHC；
  - `cabal install tidal` 首次编译要 10–30 分钟、吃 2–4 GB；
  - SuperDirt 的 default sample 包几百 MB，离线机器要先下好；
  - 没有声卡时 scsynth 起不来 → 必须 JACK dummy / `snd-dummy` 内核模块；
  - 时间相关：`cps` 改了会影响录音长度。
- **链接**：<https://tidalcycles.org> ・ <https://github.com/tidalcycles/Tidal>
- **agent 友好度：2/5**（对「现场演出」极好，对「批处理出文件」很别扭：三套运行时 + 实时时钟 + 手动录音）。

### 3.2 Strudel ★★★☆☆

- **定位**：TidalCycles 的 JavaScript 移植（`@strudel/core` 是 pattern 引擎），默认在浏览器里跑（WebAudio 合成）。
- **重要事实**：GitHub 上的 `tidalcycles/strudel` README 已声明 **开发迁到 Codeberg（`codeberg.org/uzu/strudel`）**，GitHub 只剩指路。
- **headless：分层看，这点必须说清**：
  - **pattern 计算 ✅ 完全 headless**：`@strudel/core`（Codeberg 上 1.2.6，`main: index.mjs`，`engines.node >=18`）+ `@strudel/mini` 可在 Node 里 `queryArc` 出 `{begin, end, value}` 事件表 —— 这已经足够「pattern → 事件 → 用任何合成器渲染」。
  - **音频渲染 ⚠️**：默认引擎 `@strudel/superdough` 建在 **WebAudio** 上，Node 里没有原生 WebAudio（要 `node-web-audio-api` 之类 shim，〔需实测〕）。
  - **官方给出的 headless 桥是 OSC**：`@strudel/osc`（npm 最新 **1.3.2**，`bin: ./server.js`）是个 Node 服务，把 Strudel 的 pattern 通过 **OSC 发给 SuperDirt/SuperCollider**。`npx @strudel/osc` 即起桥；但它的输入是 websocket（给浏览器 REPL 用的），要纯脚本驱动需自己连 ws。
- **安装**：

```bash
# 只用 pattern 引擎
npm i @strudel/core @strudel/mini
# OSC 桥
npm i @strudel/osc && npx strudel-osc        # 或 node node_modules/@strudel/osc/server.js
```

- **最小示例**（pattern → 事件表，Node，〔需实测 API 名〕）：

```js
import { sequence, note } from '@strudel/core';
const pat = note("c3 e3 g3 b3").fast(2);
for (const hap of pat.queryArc(0, 8)) {
  console.log(hap.whole.begin.valueOf(), hap.value.note ?? hap.value);
}
```

- **坑**：
  - 包版本分裂（npm 上 `@strudel/*` 1.3.x，Codeberg 主干 `core` 1.2.6），混装容易 API 不匹配；
  - `@strudel/osc` 的 server 是「浏览器 REPL 的转发器」，不是「跑一个 .mjs 出 wav」的 CLI；
  - WebAudio 的 `AudioContext` 在 Node 里不存在，别指望 `superdough` 直接跑；
  - 文档主要在 <https://strudel.cc> 的交互式教程里，机器不易抓。
- **链接**：<https://strudel.cc> ・ <https://codeberg.org/uzu/strudel>
- **agent 友好度：3/5**（pattern 层很好用、纯文本；但「出 wav」这一步要自己补合成器或搭 SC 桥）。

### 3.3 Orca ★★☆☆☆

- **定位**：hundredrabbits 的「二维网格 esoteric 音序器」——每个字母是一个 operator，程序就是一张字符网格。README 明确写着：**"This application is not a synthesizer, but a livecoding environment"**，只负责发 **MIDI / OSC / UDP** 给外部合成器（Ableton、VCV Rack、SuperCollider…）。
- **headless**：⚠️ 终端版（C 语言，`git.sr.ht/~rabbits/orca`）是 **ncurses TUI**；官方没有「批处理渲染」模式。要自动化只能：跑 TUI + 抓它发出的 OSC/MIDI〔需实测是否有非交互开关〕。
- **安装**：

```bash
# 终端版（推荐，无 Electron）
git clone https://git.sr.ht/~rabbits/orca && cd orca && make
# 或 Electron 版
git clone https://github.com/hundredrabbits/Orca && cd Orca/desktop && npm install && npm start
```

- **最小示例**：`.orca` 文件就是纯文本网格，例如

```
..D4........
..*....*....
..C4..:03...
```

  （用 `C` clock 驱动 `D` delay 触发音符 —— 具体 grid 语义见官方 operator 列表）
- **坑**：
  - 纯文本**可生成**，但语义是「位置敏感的 2D 网格」，模型很难一次写对；
  - 没有音频输出、没有渲染器，必须配一个合成器后端；
  - 终端版需要真 tty（pty），在纯 CI/无 pty 环境要 `script`/`expect` 兜着。
- **链接**：<https://github.com/hundredrabbits/Orca> ・ <https://git.sr.ht/~rabbits/orca>
- **agent 友好度：2/5**（程序是文本，但没有非交互渲染路径；属于「人机现场」工具，不是「构建产物」工具）。

---

## 4. 模块化 / 插件式合成

> 这一类的共性：**它们是插件或 GUI 应用，agent 的最佳用法是「当成 LV2/VST3 被宿主调用」，而不是自己跑 GUI**。
> 关键工具：`lv2apply`（apt `lilv-utils`，官方描述 "Apply an LV2 plugin to an audio file"）、`DawDreamer`、`pedalboard`、`jalv`（LV2 宿主）。

### 4.1 VCV Rack ★★☆☆☆（有 `-h`，但不是渲染器）

- **定位**：Eurorack 模块化合成器模拟器。
- **headless：有官方开关，但语义有限**（已核对官方 Installing 手册）：

```
-h / --headless : Launches the autosaved patch with no window.
                  Great for generative patches in museum exhibits.
```

  → 它是「**无窗口跑起来 + 继续实时出声**」，**不是离线渲染**：没有 `-o out.wav`，没有「渲染 N 秒后退出」。要出文件只能靠 patch 里的 **Recorder 模块实时录**。
- **安装**：不在 apt（`apt-cache policy vcvrack` 为空）。官网下载 zip，解压后 `./Rack`；**手册明确要求 Linux 装 `zenity`**。
- **最小示例**（〔需实测〕）：

```bash
cd ~/Rack && ./Rack -h                 # 无窗口，加载 autosave 里的 patch
# 前提：patch 里有一个 VCV Recorder 模块设置好输出路径，且 autosave.vcv 就是它
# 想指定 patch：文档只保证「加载 autosave」，其他用法需实测
```

- **坑**：
  - `-h` 只认 autosave，不能直接 `./Rack -h mypatch.vcv`（需实测，文档没写）；
  - 仍需要 GL 上下文 → 无 X 的服务器可能要 `xvfb-run`〔需实测〕；
  - 实时推进：60 秒音乐要真等 60 秒；
  - 免费版不能当 plugin 用（Pro 才有 VST）；
  - `.vcv` patch 是 **JSON 纯文本**（这点对 agent 友好：理论上可程序生成 patch），但模块参数是 moduleId/paramId 的数组索引，没有 schema 文档，逆向成本高。
- **链接**：<https://vcvrack.com/manual/Installing> ・ <https://github.com/VCVRack/Rack>
- **agent 友好度：2/5**（能无窗口，但「出文件」要人先在 GUI 里搭 patch + 架 Recorder）。

### 4.2 Cardinal（VCV Rack 的 fork/插件化版本）★★★☆☆

- **定位**：把 VCV Rack 整个塞进一个自包含插件（LV2 / VST3 / CLAP / AU / Standalone），不含 Rack 商店、不带 VCV 品牌。Linux 有官方构建（armhf/arm64/i686/riscv64/x86_64）。
- **headless**：✅ 间接 —— 因为它是**标准 LV2/VST3**，所以可以完全 headless 地被渲染：

```bash
# 用 LV2 形态 + lv2apply 离线渲染（lilv-utils 提供）
lv2apply -i drums.wav -o out.wav  "https://distrho.github.io/Cardinal"   # 插件 URI 需实测
```

- **安装**：不在 apt。GitHub Releases 下 Linux 构建（含 `.lv2` / `.vst3` / standalone）。
- **坑**：
  - 插件 URI / 预设路径要实测；
  - patch（模块图 + 连线）存在插件 state 里（自有 JSON），**没有公开 schema**，程序生成困难；
  - 另外它有 **Cardinal Mini** 变体，主打「DSP/UI 分离」（DSP 跑在远端、UI 走浏览器），理念适合自动化，但只选了很少的模块。
- **链接**：<https://github.com/DISTRHO/Cardinal>
- **agent 友好度：3/5**（作为 LV2 被 headless 调用这条路成立；但「写 patch」仍是要人手搭）。

### 4.3 Surge XT ★★★☆☆（有 `surge-xt-cli`，但它是**实时播放器**）

- **定位**：开源混合合成器（GPL3），Linux 有 VST3 / LV2 / CLAP / standalone。
- **`surge-xt-cli` 到底是什么**（已读源码 `src/surge-xt/cli/cli-main.cpp` 核实）：
  它的自我描述是 **"Surge XT CLI - Command Line player for Surge XT"**，选项有
  `-l/--list-devices`、`--audio-interface`、`--audio-ports`、`--midi-input`、`--all-midi-inputs`、`--osc-in-port/--osc-out-port`、`--sample-rate`、`--buffer-size`、`--init-patch`、`--no-stdin`（daemon 用）、`--mpe-enable`。
  → **它要求一个真实音频设备（`--list-devices` 列 ALSA/JACK），没有 `-o out.wav`，不渲染文件**。
- **要离线出音频，正确姿势是「当插件用」**：

```bash
# 1) 装 release 包（.deb 或 .tar.xz），插件会落到 /usr/lib/lv2/surge-xt.lv2 、/usr/lib/vst3/Surge XT.vst3
# 2) 离线渲染（LV2）：把 .fxp 预设烘进 plugin state 后跑 lv2apply〔需实测：需要 preset→state 的 .ttl 操作〕
# 3) 或用 Python 宿主：
python -c "
import dawdreamer as daw
e = daw.RenderEngine(48000, 512)
p = e.make_plugin_processor('surge', '/usr/lib/vst3/Surge XT.vst3/Contents/x86_64-linux/Surge XT.so')
p.load_preset('/path/to/preset.fxp')      # API 名需实测
e.load_graph([(p, [])]); e.render(60.0); e.get_audio()
"
```

- **安装**：apt **无**；官网/ GitHub Releases 有 Linux `.deb`/`.tar.xz`；也可 CMake 自编译（依赖 JUCE7）。
- **坑**：
  - `surge-xt-cli` 极其容易被误认为渲染器（名字太像），**实际是实时演奏用**；
  - 预设是二进制 `.fxp`，agent 无法「文本化」生成音色；但 Surge 有 **OSC 参数控制**（CLI 里 `--osc-in-port`），可作为「程序调节音色」的接口；
  - 首次启动要扫 plugin/写 `~/.local/share/Surge XT`。
- **链接**：<https://surge-synthesizer.github.io> ・ <https://github.com/surge-synthesizer/surge>
- **agent 友好度：3/5**（有 CLI 但只能实时播；真渲染要走插件宿主，多一层）。

### 4.4 Vital ★☆☆☆☆

- **定位**：频谱变形波表合成器，音色极好，Linux 有 VST3，**闭源**（有免费版）。
- **headless**：❌ 没有 CLI。只能在宿主里无界面实例化（DawDreamer/pedalboard 加载 VST3），预设是 `.vital`（JSON 的二进制封装），程序化改参数靠 VST3 参数 ID〔需实测〕。
- **安装**：官网下载 `.vst3`（Linux x86_64），拷到 `~/.vst3/`。
- **坑**：闭源、无 headless 文档；`.vital` 预设格式未公开；免费版有功能限制；渲染前要激活。
- **链接**：<https://vital.audio>
- **agent 友好度：1/5**。

### 4.5 ZynAddSubFX / Yoshimi ★★☆☆☆

- **定位**：老牌加法/减法/共振峰合成器（ZynAddSubFX 是上游，Yoshimi 是优化 fork）。
- **headless**：⚠️ ZynAddSubFX 有 `-U/--no-gui`（"Run ZynAddSubFX without user interface"，man page 已核实），还有 `-O/--output=engine` 选输出引擎。能否 `-O wav -F preset.xmz` 直接出文件**需实测**（不同构建的输出引擎集合不同）。
- **安装**：`sudo apt install zynaddsubfx yoshimi`（3.0.6 / 2.3.2）。
- **最小示例**（〔需实测〕）：

```bash
zynaddsubfx -U -O wav -F /usr/share/zynaddsubfx/banks/... .xmz   # 参数组合需实测
```

- **坑**：Yoshimi 基本是 GUI-only；Zyn 的 `-O` 引擎名依赖编译选项；两者都需要 ALSA/JACK 才能实时出声。
- **链接**：<https://zynaddsubfx.sourceforge.io> ・ <https://yoshimi.sourceforge.io>
- **agent 友好度：2/5**（Zyn 略有希望，Yoshimi 基本不行）。

### 4.6 sfizz（SFZ 采样器）★★★★☆

- **定位**：SFZ 格式（纯文本采样器格式）的 C++ 实现 + 插件 + **一个真正的离线渲染 CLI `sfizz_render`**。
- **headless**：✅ `sfizz_render` 的定位就是 "Render a midi file through an SFZ file using the sfizz library"，且它内部用 `enableFreeWheeling()`（离线、比实时快），**不需要音频设备**。
- **安装**：apt **无**（`sfizz` 包不存在）。两条路：
  1. GitHub Releases / OBS（`home:sfztools:sfizz`）拿预编译包；
  2. 源码编译，`cmake -DSFIZZ_RENDER=ON`（CMake 选项已核实：`SFIZZ_RENDER "Enable renderer of SMF files" ON`）。
- **最小示例**（选项名逐个来自 `clients/sfizz_render.cpp` 源码）：

```bash
sfizz_render --sfz Piano.sfz --midi bgm.mid --wav bgm.wav \
             --samplerate 48000 --polyphony 64 --quality 2
# 可选：-b/--blocksize、--use-eot（按 MIDI End-of-Track 结束）、-v/--verbose、--log file
```

- **坑**：
  - 必须自己准备 `.sfz` + 采样（如 Salamander Piano、Virtual Playing Orchestra 之类免费库），**默认没有任何音源**；
  - `--wav` 目标已存在会被**直接覆盖**（源码里只打印一句 info）；
  - 项目 2023 年拆成 `sfizz`(库) 与 `sfizz-ui`(插件) 两个仓库，找 release 别找错；
  - 输出默认 48 kHz，跟工程其他部件不一致时要显式 `--samplerate`。
- **链接**：<https://sfztools.github.io/sfizz/> ・ <https://github.com/sfztools/sfizz>
- **agent 友好度：4/5**（有专用 CLI、离线、参数清晰；扣分在「要自备 SFZ 音源 + 不在 apt」）。

### 4.7 FluidSynth ★★★★★（一条命令渲染，agent 最友好之一）

- **定位**：SoundFont2 (`.sf2`) 软件合成器 + MIDI 渲染器。**它就是「MIDI 文件 → wav」的标准答案**。
- **headless**：✅ `-F/--fast-render=file` 官方定义就是 "Render MIDI file to raw audio data and store in [file]"，配合 `-T/--audio-file-type`、`-O/--audio-file-format` 指定 wav/采样格式；`-ni` = 不要 shell、不要 MIDI 输入。全程不碰声卡。
- **安装**：

```bash
sudo apt install fluidsynth fluid-soundfont-gm     # 2.3.4 + GM 音源
# 音源路径：/usr/share/sounds/sf2/FluidR3_GM.sf2
```

- **最小示例**：

```bash
fluidsynth -ni -F bgm.wav -T wav -O s16 -r 44100 -g 0.8 \
           /usr/share/sounds/sf2/FluidR3_GM.sf2 bgm.mid
```

  （`-T wav -O s16` 建议显式给，否则 `-F` 的默认可能是裸 PCM〔需实测确认默认值〕）
- **坑**：
  - `-F` 的**参数顺序**在不同版本里有讲究（soundfont 与 midi 必须作为位置参数给全），建议照上面这行固定；
  - 没有音源 → 报错或静音（`fluid-soundfont-gm` 一定要装）；
  - GM 音色听起来「90 年代电子琴」，做背景音乐够用但不好听；要好听得换 `.sf2`（如 GeneralUser GS、MuseScore_General）；
  - 不支持 SFZ（那是 sfizz 的活）。
- **链接**：<https://www.fluidsynth.org> ・ <https://github.com/FluidSynth/fluidsynth>
- **agent 友好度：5/5**（apt 一装、一行命令、离线确定）。

### 4.8 TiMidity++ ★★★★☆

- **定位**：老牌 MIDI→音频渲染器（SoundFont/GUS patch）。
- **headless**：✅ `-Ow`（"Generate RIFF WAVE format output"）+ `-o file`（man page 已核实）。
- **安装**：`sudo apt install timidity fluid-soundfont-gm`（2.14.0）。
- **最小示例**：

```bash
timidity -Ow -o bgm.wav bgm.mid
```

- **坑**：
  - 默认 `/etc/timidity/timidity.cfg` 可能指向 freepats（未装）→ 静音/报错；需要手工指到 `FluidR3_GM.sf2`；
  - 输出格式靠 `-O` 系列（`-Ow` wav / `-Or` raw / `-Or1sl` 16bit PCM）；
  - 项目基本停止维护，音质/性能不如 FluidSynth。
- **链接**：<https://timidity.sourceforge.net>
- **agent 友好度：4/5**（同 FluidSynth 的路子，但配置更容易坏）。

---

## 5. 音频 DSP 编程（Python 生态是 agent 的主战场）

### 5.1 FAUST ★★★☆☆

- **定位**：函数式 DSP 语言，`.dsp` 纯文本 → C++ / Rust / wasm / LLVM / JAX 等；数学表达力强、写振荡器/滤波器极短。
- **headless**：✅ 编译器和生成的代码都 headless；**「离线出 wav」这一步要额外工具**：
  - `faust2sndfile`（官方工具列表里的条目，usage 原文：`faust2sndfile [Faust options] <file.dsp>`，Require: libsndfile，"Process audio files with Faust DSP"）—— 生成的可执行文件的具体参数〔**需实测**〕；
  - 更稳的两条：`faust2api` 生成 `dsp` 类自己写 `main`；或 **DawDreamer 的 `make_faust_processor` + `set_dsp_string`**（见 5.3，完全离线、无需 faust 二进制）。
- **安装**：`sudo apt install faust`（2.70.3，只有编译器；`faust2*` 脚本要额外依赖 libsndfile/gtk/jack 等）。
- **最小示例**：

```bash
# 只编译成 C++
faust -lang cpp synth.dsp -o synth.cpp
# 生成独立离线渲染器（需要 libsndfile）
faust2sndfile synth.dsp            # 〔需实测：生成物参数与文件读写方式〕
# 或者最快：交给 DawDreamer 内联执行
```

```faust
// synth.dsp
import("stdfaust.lib");
freq = hslider("freq", 220, 20, 2000, 1);
gain = hslider("gain", 0.2, 0, 1, 0.01);
process = os.sawtooth(freq) * gain * en.adsr(0.01, 0.2, 0.7, 1.0, 1.0, gate)
        <: si.bus(2);
```

- **坑**：
  - `faust2*` 脚本对系统依赖很挑（缺 gtk/gtkmm 会编译失败），错误信息不友好；
  - `import("stdfaust.lib")` 的库路径随包版本变动；
  - DSP 里没有「时间/长度」概念，渲染多长由宿主决定 → 必须自己搭宿主；
  - 学习曲线陡（但 LLM 对它的语法意外地熟）。
- **链接**：<https://faust.grame.fr> ・ 工具列表 <https://faustdoc.grame.fr/manual/tools/> ・ <https://github.com/grame-cncm/faust>
- **agent 友好度：3/5**（语言 5 分，出文件链路 2 分，平均 3）。

### 5.2 JUCE ★★☆☆☆

- **定位**：C++ 音频应用/插件框架（VST3/AU/LV2/AAX + standalone）。DawDreamer 的底座。
- **headless**：✅ 技术上（`juce::AudioProcessor` 可以不开 GUI 直接 render），但**要自己写 CMake + C++ + 一个 render 循环**，编译一次几分钟，交叉依赖多。
- **安装**：`git clone juce` + CMake；Linux 需要 `libasound2-dev libx11-dev libfreetype6-dev libcurl4-openssl-dev` 等。
- **最小示例**：无「一行命令」；正确姿势是照 `examples/Plugins` 改。
- **坑**：编译重；agent 在这个层面 debug 成本极高；**除非要做插件产品，否则用 DawDreamer 代替**。
- **链接**：<https://juce.com> ・ <https://github.com/juce-framework/JUCE>
- **agent 友好度：2/5**（是基础设施，不是工具）。

### 5.3 DawDreamer ★★★★★（Python 驱动 JUCE，headless 跑 VST3/渲染）

- **定位**：**"Digital Audio Workstation with Python"** —— 用 Python 搭音频处理器图，离线渲染，能加载 VST3 乐器/效果、也能内联跑 FAUST。
- **headless**：✅ 完全。README 明确支持 Linux/macOS/Windows/Google Colab/**Ubuntu Dockerfile**；渲染是 `engine.render(seconds)` 主动推进，不需要声卡、不需要显示器（GUI 只是可选的插件编辑器）。
- **安装**：`pip install dawdreamer`（PyPI 0.9.0；Linux 要求 x86_64/aarch64 + **Python 3.11–3.14**）。
- **最小示例**（README 原文可跑）：

```python
import dawdreamer as daw
from scipy.io import wavfile

SR = 48000
engine = daw.RenderEngine(SR, 512)
f = engine.make_faust_processor("lead")
f.set_dsp_string("""
    declare name "Lead";
    freq = hslider("freq", 220, 20, 2000, 1);
    gain = hslider("vol[unit:dB]", -12, -60, 6, 0.1) : ba.db2linear;
    process = os.sawtooth(freq) * gain * en.adsr(0.01,0.2,0.7,0.6,1.0,1.0,gate) <: si.bus(2);
""")
engine.load_graph([(f, [])])
f.set_parameter("/Lead/freq", 220.0)
engine.set_bpm(90)
engine.render(60.0)                # 渲染 60 秒，比实时快
audio = engine.get_audio()         # shape (2, N)
wavfile.write("bgm.wav", SR, audio.T)
```

  加载 VST3 乐器并喂 MIDI：

```python
p = engine.make_plugin_processor("surge", "/usr/lib/vst3/Surge XT.vst3/Contents/x86_64-linux/Surge XT.so")
midi = engine.make_midi_processor_from_file("bgm.mid")   # API 名需实测
engine.load_graph([(p, [midi])])
engine.render(60.0)
```

- **坑**：
  - 包体积大（打包了 JUCE + libfaust），首次 import 慢；
  - 需要 Python 3.11+，且与 numpy 版本有一定绑定；
  - 插件 `.so` 路径写错时报错信息一般；
  - 参数用 **FAUST 的 `/Name/param` 或 VST3 参数索引**，不是友好名称；
  - 多轨混音要自己搭 `add_midi` + `make_playback_processor`，有一定心智负担。
- **链接**：<https://github.com/DBraun/DawDreamer> ・ API <https://dbraun.github.io/DawDreamer/>
- **agent 友好度：5/5**（pip 一行、纯 Python、离线、能内联 Faust，**这是「用代码做出接近商业质感音乐」的最短路径**）。

### 5.4 pedalboard（Spotify）★★★★★

- **定位**：Spotify Audio Intelligence Lab 出的 Python 音频效果/IO 库；`pip install` 即用，自带 Chorus/Reverb/Delay/Compressor/Limiter/EQ/PitchShift/Convolution 等，**也能 `load_plugin` 加载 VST3**。
- **headless**：✅ 纯离线，无设备依赖；README 强调「up to 300x faster than pySoX」、释放 GIL 可多核。
- **安装**：`pip install pedalboard`（0.9.26；Linux manylinux/musllinux，x86_64 与 aarch64；**x86_64 轮子需要 AVX**）。
- **最小示例**：

```python
import numpy as np, soundfile as sf
from pedalboard import Pedalboard, Reverb, Compressor, Limiter, HighpassFilter
from pedalboard.io import AudioFile

sr = 48000
x = np.sin(2*np.pi*220*np.arange(sr*60)/sr).astype(np.float32)     # 你的合成器输出
board = Pedalboard([
    HighpassFilter(cutoff_frequency_hz=80),
    Compressor(threshold_db=-18, ratio=3.0),
    Reverb(room_size=0.6, damping=0.4, wet_level=0.25),
    Limiter(threshold_db=-1.0),
])
y = board(x, sr, reset=True)          # (channels, N) 或 (N,) 都可以
with AudioFile("bgm.wav", "w", sr, 1) as f:
    f.write(y)
```

- **坑**：
  - **没有 MIDI 事件 API**：`load_plugin` 能加载乐器类 VST3，但文档里没有「发 MIDI 音符」的接口（〔需实测〕）——要「MIDI → 乐器发声」请用 DawDreamer；pedalboard 的强项是「效果 + 文件 IO + 内置 DSP」；
  - `process()` 的 `reset` 参数决定是否重置内部状态，分块处理时写错会有咔哒声；
  - VST3 在 Linux 上对 glibc 有要求（README: glibc > 2.27）；
  - 需要 AVX 的老 CPU 会 `Illegal instruction`。
- **链接**：<https://spotify.github.io/pedalboard> ・ <https://github.com/spotify/pedalboard>
- **agent 友好度：5/5**（pip 一行 + 20 行代码 = 有混响有母带的成品 wav）。

### 5.5 分析/工具链（每个都很小，但组合起来决定「能不能自动验收」）

| 库 | 一句话 | 安装 | headless | 用途 | 友好度 |
|---|---|---|---|---|---|
| **soundfile** | libsndfile 的 Python 绑定，读写 wav/flac/ogg | `pip install soundfile`（需系统 `libsndfile1`） | ✅ | 所有产物的最终落盘/读回 | 5 |
| **librosa** | 音乐分析（onset、beat、chroma、mel、tempo） | `pip install librosa`（1.0.1，依赖 numba/llvmlite） | ✅ | **自动 QA**：检查响度/是否有声/节拍是否合理 | 4 |
| **pydub** | ffmpeg 的薄封装（切片、拼接、淡入淡出、格式转换） | `pip install pydub` + 系统 `ffmpeg` | ✅ | 快速拼接/裁切/转 mp3 | 3（API 松散、异常处理差） |
| **mido** | 最底层的 MIDI 消息/端口库 | `pip install mido` | ✅（不用 port 就纯解析） | 生成 `MidiFile`/`Message` | 5 |
| **pretty_midi** | 高层 MIDI：`Note`/`Instrument`/鼓轨、tempo、和弦 | `pip install pretty_midi` | ✅ | **写 MIDI 最省事**（音符 = (pitch, start, end, velocity)） | 5 |
| **miditoolkit** | 另一个高层 MIDI（偏向 token 化/研究） | `pip install miditoolkit`（1.0.1） | ✅ | 需要 tempo map/多轨精细控制时 | 4 |
| **music21** | 符号音乐学框架（音阶、和弦、和声分析、MusicXML） | `pip install music21`（10.5.2） | ✅ | 乐理约束下的作曲（能算「这个和弦接得对不对」） | 4 |
| **Abjad** | 精确排版驱动的乐谱 DSL（LilyPond 后端） | `pip install abjad`（3.31）+ `apt install lilypond` | ✅ | 生成乐谱 PDF/做严格记谱 | 3（学习曲线陡） |
| **pyloudnorm** | ITU-R BS.1770 响度归一化（LUFS） | `pip install pyloudnorm`（0.2.0） | ✅ | **交付前统一到 -16 LUFS**，避免「生成的声音忽大忽小」 | 5 |
| **matplotlib** | 波形/频谱图 | `pip install matplotlib` | ✅（`Agg` 后端） | 人看波形检查削波 | 4（本机 distro 版与 numpy 2.x ABI 冲突，见 §1.1） |
| **ffmpeg / sox** | 命令行瑞士军刀 | apt | ✅ | `ffmpeg -i in.wav -filter:a loudnorm out.wav`、转 mp4 配视频 | 5 |

**这一层的组合价值**：agent 想「自我验收」一首 BGM，标准套路是
`pretty_midi 生成 → FluidSynth/DawDreamer 渲染 → librosa 检查时长/是否静音/节拍 → pyloudnorm 归一 → soundfile 落盘`。
整条链**没有一个环节需要 GUI 或声卡**。

---

## 6. 本地 AI 音乐生成（2025–2026）

> 先给结论：**本机 6 GB 显存 + 16 GB 内存，只适合 MusicGen-small / RAVE / ACE-Step（8 GB 优化版边缘）**。
> 并且——AI 生成**不幂等**（同 prompt 不同 seed/不同 torch 版本结果不同），与「可复现」目标天然冲突。

### 6.1 Meta AudioCraft / MusicGen ★★★☆☆

- **定位**：文本（或旋律）→ 音乐的 transformer 模型族；`musicgen-small/medium/melody/large`。
- **headless**：✅ 纯 Python 推理。
- **安装**：

```bash
python -m pip install 'torch==2.1.0'
python -m pip install -U audiocraft          # PyPI 1.3.0
```

- **最小示例**：

```python
from audiocraft.models import MusicGen
import torchaudio
m = MusicGen.get_pretrained('facebook/musicgen-small')
m.set_generation_params(duration=30)          # 单次上限 30s（要 60s 需拼接/续写）
wav = m.generate(['calm ambient piano, 70 bpm, warm'])   # (1, 1, T)
torchaudio.save('ai.wav', wav[0].cpu(), m.sample_rate)
```

- **坑（很多）**：
  - README 要求 **Python 3.9 + torch 2.1.0**；torch 2.1 **没有 cp312 轮子** → 必须 `uv venv --python 3.10` 另起环境（本机系统 3.12，直接装会失败）；
  - 官方文档：**medium（~1.5B）需要 ≥16 GB 显存**，小显卡只能 `small` 或缩短序列；6 GB 跑 small 可以，跑 medium 会 OOM；
  - 单次 `duration` 上限 30 秒，**60 秒要两段拼接**（可以给定前一段做 continuation，但接缝要处理）；
  - 模型权重有几百 MB~GB 级下载，首次跑要联网；
  - 生成的音频常带「AI 味」的糊/低频轰，需要 pedalboard 后处理。
- **链接**：<https://github.com/facebookresearch/audiocraft>
- **agent 友好度：3/5**（API 简单，但环境钉死旧版本 + 显存门槛 + 不幂等）。

### 6.2 Stable Audio Open ★★★☆☆

- **定位**：Stability 的开源音频生成（`stable-audio-open-1.0`，44.1 kHz 立体声，最长 ~47 秒）。
- **headless**：✅ Python/diffusers。
- **安装**：`pip install "stable-audio-tools[train]"`（PyPI 0.0.19；README 要求 **PyTorch 2.5+**，开发用 Python 3.10）+ HF 权重（`stabilityai/stable-audio-open-1.0`，需在 HF 上同意许可）。
- **最小示例**（〔需实测〕—— 0.x 版本 API 变动频繁）：

```python
import torch, torchaudio
from stable_audio_tools import get_pretrained_model
from stable_audio_tools.inference.generation import generate_diffusion_cond
model, cfg = get_pretrained_model("stabilityai/stable-audio-open-1.0")
model = model.to("cuda").eval()
out = generate_diffusion_cond(model, steps=100, cfg_scale=7,
        conditioning=[{"prompt": "lofi hiphop, warm, 80 bpm", "seconds_start": 0, "seconds_total": 45}],
        sample_size=cfg["sample_size"], device="cuda")
torchaudio.save("ai.wav", out["predicted_audio"][0].cpu(), cfg["sample_rate"])
```

- **坑**：
  - **模型是 gated**：必须登录 HF、点同意、配 token，否则 401；
  - 8 GB 显存级（6 GB 需 `--half` + 降低 `sample_size`，很可能 OOM〔需实测〕）；
  - 生成慢（diffusion，几十秒到几分钟一首）；
  - `stable-audio-tools` 0.0.x 的 API 半年内改过多次，教程代码经常跑不通。
- **链接**：<https://github.com/Stability-AI/stable-audio-tools> ・ <https://huggingface.co/stabilityai/stable-audio-open-1.0>
- **agent 友好度：3/5**（能跑，但许可/版本/显存三重门槛）。

### 6.3 RAVE（IRCAM）★★★☆☆

- **定位**：实时变分自编码器（VAE），做**音色转换/神经合成**；模型极小，CPU 都能实时跑。
- **headless**：✅ `acids-rave` 有 `rave train / rave export / rave generate`。
- **安装**：

```bash
pip install "torch>=2.6" "torchaudio>=2.6" torchcodec
pip install acids-rave
```

- **最小示例**（〔需实测〕）：

```bash
rave generate pretrained.ts --out out.wav --duration 60 --lum2
```

- **坑**：
  - **必须有 .ts 预训练模型**（自己训要 8 GB 显存起，官方说明：continuous 模型最小 8 GB，改进版 16 GB）；
  - 它擅长「音频的风格化重建」，**不擅长「凭空作曲」**——你要先给它一段输入或噪声控制信号；
  - torch 版本要求新（≥2.6），与 audiocraft 环境冲突。
- **链接**：<https://github.com/acids-ircam/RAVE> ・ <https://acids-ircam.github.io/rave_models_download>
- **agent 友好度：3/5**（轻、快，但用途窄）。

### 6.4 Magenta（RT-2 / DDSP）★☆☆☆☆

- **定位**：Google 的机器学习音乐项目（Melody RNN、Performance RNN、MusicVAE、DDSP、MT3，以及 2025 的 Magenta RT-2 实时生成）。
- **现状（已核实）**：**`magenta/magenta` 主仓库已 archived**（`"archived": true`）——原版 `pip install magenta` 在 Python 3.12 上基本装不动。
- **可用的替代品**：
  - `pip install ddsp`（PyPI **3.7.0**）：可微数字信号处理（谐波加性合成 + 滤波器），适合「用少量参数生成可控音色」，**CPU/小显存友好**；
  - `pip install magenta-rt`（PyPI **2.0.3**）：Magenta RT 实时音乐生成，但官方定位是「实时流式生成」，需要较强 GPU，且是 2025 新东西，文档少〔需实测〕。
- **坑**：主仓库归档 → 老教程全部失效；DDSP 需要配套的 `.gin` 配置 + 训练好的 checkpoint；RT-2 的依赖钉得很死。
- **链接**：<https://magenta.tensorflow.org> ・ <https://github.com/magenta/magenta>（archived） ・ <https://github.com/magenta/ddsp>
- **agent 友好度：1–2/5**（历史价值 > 实用价值）。

### 6.5 ACE-Step ★★★☆☆（2025 年的开源新秀）

- **定位**：2025 年开源的「音乐基础模型」，diffusion + DCAE + 线性 transformer，可做 text2music / lyric2vocal / remix / 音轨生成；论文宣称 A100 上 4 分钟音乐 20 秒出。
- **headless**：✅ 纯 Python 推理脚本（无 GUI 依赖）。
- **安装**：**PyPI 上没有**（`pip index versions acestep` → no matching distribution），必须 clone + `pip install -e .`，**官方要求 Python 3.10**，NVIDIA GPU + CUDA：

```bash
git clone https://github.com/ace-step/ACE-Step
cd ACE-Step && conda create -n ace_step python=3.10 && conda activate ace_step
pip install -e .
# 或 docker（仓库内提供）〔需实测镜像名〕
```

- **显存**：README 的 **2025.05.10 Memory Optimization** 明确写「**Reduced Max VRAM to 8GB**」。
  → 本机 6 GB **仍在门槛以下**，需要降分辨率/缩短时长/开 offload 才可能跑〔需实测〕。
- **最小示例**（〔需实测，参数名随版本变〕）：

```bash
python infer.py --prompt "warm lofi background, 80bpm, no vocals" --audio_duration 60 --output_path out.wav
```

- **坑**：
  - 仓库迭代极快，README 里的命令经常落后于代码；
  - 需要下几 GB 权重（HuggingFace）；
  - 依赖里带 `triton`（Linux 专用），Windows 要另装；
  - 60 秒是「模型支持」，但**质量在 30 秒左右最稳**。
- **链接**：<https://github.com/ace-step/ACE-Step> ・ <https://ace-studio.stepfun.com>
- **agent 友好度：3/5**（值得关注，但环境搭建比 MusicGen 还脆）。

### 6.6 YuE（YuE2）★☆☆☆☆

- **定位**：歌词 → 完整歌曲（人声 + 伴奏），2025 年的开源「Suno 平替」；2026 的 YuE2 在 WildSongBench 上对标 Suno v5/v6。
- **headless**：✅ 纯 Python。
- **硬门槛（README 原文级别）**：**Linux · Python 3.12 · NVIDIA GPU with BF16 support and 24 GB VRAM**，输出 48 kHz 立体声。
- **安装**：`git clone` + `pip install .`，权重从 HF 首次下载（很大）。
- **坑**：24 GB 显存 → 本机 2060 6 GB **直接不可用**；即使够显存，一首歌也要几分钟到十几分钟；仓库有 experimental 低显存路径（`docs/hardware.md`），但官方标注为实验性。
- **链接**：<https://github.com/multimodal-art-projection/YuE>
- **agent 友好度：1/5（本机）**，硬件够的话 3/5。

### 6.7 AI 生成对本机的可行性小结

**docker / pip 可行性（补充）**

| 模型 | pip 可行 | docker 可行 | 说明 |
|---|---|---|---|
| MusicGen | ✅（但要 py3.9/3.10 + torch2.1） | ✅ 社区镜像多 | 官方无 Dockerfile，社区镜像质量参差 |
| Stable Audio Open | ✅（py3.10 + torch2.5+） | ⚠️ 需自己打包（要带 HF token） | 模型 gated，镜像里不能预置权重 |
| RAVE | ✅ | ⚠️ | 依赖 torch≥2.6，与其他 AI 包冲突，建议一模型一镜像 |
| ACE-Step | ✅（clone + `-e .`，py3.10） | ✅ 仓库内提供 Docker 方案 | 三条里最省心的 docker 路线 |
| YuE | ✅（py3.12） | ⚠️ | 24 GB VRAM 门槛主要卡在宿主机，镜像大小 20 GB+ |

**通用 docker 建议**：AI 音乐镜像普遍 10–20 GB（CUDA 基础镜像 + torch + 权重），且首次运行还要联网拉权重 —— 与「离线」目标矛盾。若要「离线可复现」，必须**把权重烘进镜像**并把 `torch.manual_seed` / `--seed` 固定。
另外：docker 里跑 GPU 需要 `--gpus all` + 宿主机 nvidia-container-toolkit（本机驱动 575 / CUDA 12.9 已具备）。

| 模型 | 可行？ | 依据 |
|---|---|---|
| MusicGen-small | ✅ 可以（慢） | 官方建议 16 GB 是给 medium；small 显著更小 |
| MusicGen-medium | ❌ | 官方：medium ~1.5B 需 ≥16 GB 显存 |
| Stable Audio Open 1.0 | ⚠️ 边缘 | 通常 8 GB 起；6 GB 需半精度 + 短片段 |
| RAVE | ✅ | 推理极轻（可 CPU）；但需预训练 .ts |
| ACE-Step | ⚠️ 边缘 | README：优化后 max VRAM 8 GB |
| Magenta RT-2 | ⚠️ 未知 | 新、文档少、需较强 GPU〔需实测〕 |
| YuE / YuE2 | ❌ | 24 GB VRAM + BF16 |

**建议**：在这台机器上，AI 生成适合「当素材/当参考」，不适合当「可复现构建步骤」。
真正的可复现 BGM 请用 §2/§5 的程序化方案，AI 只做局部（例如生成一段 pad 采样再拼进去）。

---

## 7. 关键判断：谁能「完全离线 + 无 GUI + 幂等」地代码 → 音频文件

### 7.1 三个维度先定义清楚

- **完全离线**：不联网也能跑（不含「首次下载模型/采样」）。
- **无 GUI / 无音频设备**：不打开窗口、不打开 `/dev/snd`。
- **幂等/可复现**：同输入重复跑 → **逐字节相同**的 wav。

### 7.2 第一档：能，而且干净（agent 首选）

| 工具 | 离线 | 无GUI | 无设备 | 逐字节可复现 | 备注 |
|---|---|---|---|---|---|
| **Csound** | ✅ | ✅ | ✅ | ✅（噪声 opcode 有固定种子） | `csound -o x.wav x.csd` |
| **FluidSynth** | ✅ | ✅ | ✅ | ✅ | `-F` 快渲染 |
| **TiMidity++** | ✅ | ✅ | ✅ | ✅ | `-Ow -o` |
| **sfizz_render** | ✅ | ✅ | ✅ | ✅ | freewheeling |
| **ChucK** | ✅ | ✅ | ✅ | ✅（避免 `Math.random`） | `--silent` + `WvOut` |
| **Pure Data** | ✅ | ✅ | ✅（`-batch`） | ✅ | 必须用 `writesf~` |
| **pedalboard** | ✅ | ✅ | ✅ | ✅ | 纯确定性 DSP |
| **DawDreamer** | ✅ | ✅ | ✅ | ✅（固定 block size/seed；插件本身可能带随机） | 可内联 Faust |
| **soundfile + numpy/scipy** | ✅ | ✅ | ✅ | ✅（固定 seed） | 最底层、最可控 |
| **pretty_midi / mido** | ✅ | ✅ | ✅ | ✅ | 产物是 MIDI |
| **ffmpeg / sox** | ✅ | ✅ | ✅ | ✅ | 后处理/交付 |
| **FAUST**（faust2sndfile 或嵌入宿主） | ✅ | ✅ | ✅ | ✅ | 语言本身确定 |
| **LV2 插件 + lv2apply** | ✅ | ✅ | ✅ | ✅ | 任何 LV2（含 Cardinal/Surge）的通用离线通道 |

### 7.3 第二档：要一个「实时后端」，必须搭桥或录音

| 工具 | 为什么 |
|---|---|
| **SuperCollider（实时模式）** | 要 scsynth 跑；但 NRT(`-N`) 把它拉回第一档 —— **这是 SC 唯一的自动化路线** |
| **TidalCycles** | 必须有 scsynth + SuperDirt；无渲染器，只能录音 |
| **Sonic Pi** | 官方无 CLI；靠第三方 OSC 驱动常驻服务器，只能实时录音 |
| **Strudel** | 音频在 WebAudio（浏览器）；Node 里只有 pattern 引擎 + OSC 桥 |
| **Orca** | 只发 MIDI/OSC，不发声 |
| **VCV Rack** | `-h` 只是「无窗口实时跑」，出文件靠 Recorder 实时录 |
| **Surge XT CLI** | 明确是 "Command Line **player**"，开音频设备实时播 |

### 7.4 第三档：必须 GUI / 无法无人值守

| 工具 | 说明 |
|---|---|
| **Vital** | 闭源、无 CLI，只能在宿主里无界面实例化 |
| **Yoshimi** | 实质 GUI-only |
| **VCV Rack 的 patch 制作** | 虽然 `-h` 能跑，但 patch 要在 GUI 里搭（`.vcv` 是 JSON 但 schema 不公开） |
| **Sonic Pi 4.x 桌面** | GUI 是主入口 |
| **MuseScore** | GUI 应用（要命令行排版用 `mscore -o out.pdf in.mscz`，但那是 GUI 程序的 CLI 模式，需 X） |

### 7.5 「幂等」的 5 个隐形杀手（写报告时最容易被忽略）

1. **随机种子**：ChucK `Math.random`、SC `RandSeed`/`thisThread.randSeed`、numpy `np.random.default_rng(seed)`、torch `torch.manual_seed`。
2. **时间/时钟**：任何「实时推进」的引擎（SC 实时、Rack、Tidal、Sonic Pi）产物长度依赖机器负载。
3. **浮点/版本**：Csound/FAUST 版本不同，舍入与 opcode 实现会变；AI 模型的 torch/cuDNN 版本会改结果。
4. **外部采样库**：FluidSynth 换 `.sf2`、sfizz 换 SFZ 采样，音色完全不同（要 pin 住文件 hash）。
5. **响度/母带**：不做归一化的话，拼接两段生成的音量不匹配；建议固定 `pyloudnorm` 到 −16 LUFS。

---

## 8. 汇总表

| # | 名称 | 类别 | headless | 离线出 wav | 需声卡 | 安装 | agent 友好度 |
|---|---|---|---|---|---|---|---|
| 1 | **Csound** | 可编程合成 | ✅ | ✅ 一行 | ❌ | `apt install csound` | **5** |
| 2 | SuperCollider | 可编程合成 | ✅(NRT) | ✅ 需脚本 | ❌(NRT) | `apt install supercollider` | 4 |
| 3 | ChucK | 可编程合成 | ✅ | ✅ `WvOut` | ❌(`--silent`) | `apt install chuck` | 4 |
| 4 | Pure Data | 可编程合成 | ⚠️(`-batch`) | ✅ `writesf~` | ❌(`-batch`) | `apt install puredata` | 3 |
| 5 | Sonic Pi | live-coding | ❌ 官方 | ⚠️ 录音 | ✅ | apt 3.2.2 / 官网 4.x | 2 |
| 6 | TidalCycles | live-coding | ⚠️ | ❌ | ✅ | ghc+cabal+SC+SuperDirt | 2 |
| 7 | Strudel | live-coding | ⚠️ | ⚠️(OSC 桥) | ✅(SC) | `npm i @strudel/core` | 3 |
| 8 | Orca | live-coding | ⚠️(TUI) | ❌ | ✅ | 源码/Electron | 2 |
| 9 | VCV Rack | 模块化 | ⚠️(`-h`) | ⚠️ 实时录 | ✅ | 官网 zip | 2 |
| 10 | Cardinal | 模块化 | ✅(LV2) | ✅ `lv2apply` | ❌ | GitHub release | 3 |
| 11 | Surge XT | 合成器 | ⚠️(CLI=播放器) | ⚠️ 走宿主 | ✅(CLI) | release .deb | 3 |
| 12 | Vital | 合成器 | ❌ | ⚠️ 走宿主 | ❌ | 官网 .vst3 | 1 |
| 13 | ZynAddSubFX | 合成器 | ⚠️(`-U`) | ⚠️ 需实测 | ⚠️ | `apt install zynaddsubfx` | 2 |
| 14 | Yoshimi | 合成器 | ❌ | ❌ | ✅ | `apt install yoshimi` | 1 |
| 15 | **sfizz** | 采样器 | ✅ | ✅ 一行 | ❌ | release/源码(`SFIZZ_RENDER=ON`) | 4 |
| 16 | **FluidSynth** | 采样器/MIDI | ✅ | ✅ 一行 | ❌ | `apt install fluidsynth` + sf2 | **5** |
| 17 | TiMidity++ | MIDI 渲染 | ✅ | ✅ 一行 | ❌ | `apt install timidity` | 4 |
| 18 | FAUST | DSP 语言 | ✅ | ⚠️ 需工具链 | ❌ | `apt install faust` | 3 |
| 19 | JUCE | DSP 框架 | ✅ | ⚠️ 要写 C++ | ❌ | 源码 + CMake | 2 |
| 20 | **DawDreamer** | Python DAW | ✅ | ✅ API | ❌ | `pip install dawdreamer` | **5** |
| 21 | **pedalboard** | Python 效果 | ✅ | ✅ API | ❌ | `pip install pedalboard` | **5** |
| 22 | librosa | 分析 | ✅ | ❌(分析) | ❌ | `pip install librosa` | 4 |
| 23 | soundfile | I/O | ✅ | ✅ | ❌ | `pip install soundfile` | 5 |
| 24 | pydub | 编辑 | ✅ | ✅(需 ffmpeg) | ❌ | `pip install pydub` | 3 |
| 25 | mido / pretty_midi | MIDI | ✅ | ✅(MIDI) | ❌ | pip | 5 |
| 26 | music21 / Abjad | 乐谱/作曲 | ✅ | ⚠️(需 LilyPond/合成器) | ❌ | pip (+lilypond) | 4 / 3 |
| 27 | pyloudnorm | 母带 | ✅ | ✅ | ❌ | `pip install pyloudnorm` | 5 |
| 28 | matplotlib | 可视化 | ✅(Agg) | ❌ | ❌ | pip（注意 numpy ABI） | 4 |
| 29 | MusicGen | AI | ✅ | ✅ | ❌ | `pip install audiocraft`(py3.9/3.10) | 3 |
| 30 | Stable Audio Open | AI | ✅ | ✅ | ❌ | `pip install stable-audio-tools` | 3 |
| 31 | RAVE | AI | ✅ | ✅ | ❌ | `pip install acids-rave` | 3 |
| 32 | Magenta / DDSP | AI | ✅ | ⚠️ | ❌ | `pip install ddsp` / `magenta-rt` | 1–2 |
| 33 | ACE-Step | AI | ✅ | ✅ | ❌ | clone + `pip install -e .`(py3.10) | 3 |
| 34 | YuE / YuE2 | AI | ✅ | ✅ | ❌ | clone + `pip install .`(24G VRAM) | 1（本机） |

---

## 9. 纯代码做 60 秒 BGM：三种「最省事且可复现」的技术栈

> 前提：全部离线、无 GUI、无音频设备、同输入同输出。
> 三种按「依赖重量」从轻到重排列，任选其一即可交付。

### 方案 A（首选，最轻最稳）：**Csound 单文件 .csd**

**为什么**：一个 apt 包、一个文本文件、一条命令。没有 Python 环境问题，没有音源文件问题，没有版本地狱。渲染 60 秒通常几秒完成（远快于实时），且逐字节可复现。

**命令序列**：

```bash
# 0) 一次性
sudo apt install csound                      # 6.18.1

# 1) 写文件（内容见 §2.1 的 bgm.csd，或按下面这份 60s 版本）
mkdir -p ~/Desktop/LinuxMusic/research/stack-a && cd ~/Desktop/LinuxMusic/research/stack-a
cat > bgm.csd <<'CSD'
<CsoundSynthesizer>
<CsOptions>
-o bgm.wav
</CsOptions>
<CsInstruments>
sr=44100
ksmps=32
nchnls=2
0dbfs=1

; 和弦垫：4 音叠加 + 失谐 + 混响
instr pad
  icps = cpsmidinn(p5)
  kenv linsegr 0, 1.5, 1, p3-3, 1, 1.5, 0
  a1 poscil p4,     icps
  a2 poscil p4*0.7, icps*2.003
  a3 poscil p4*0.5, icps*1.498
  aL = (a1 + a2*0.6 + a3*0.5) * kenv
  aR = (a1*0.9 + a2*0.7 + a3*0.4) * kenv
  aRL, aRR reverbsc aL*0.35, aR*0.35, 0.72, 6000
  outs aL + aRL, aR + aRR
endin

; 低频脉冲：给节奏感
instr pulse
  icps = cpsmidinn(p5)
  kenv linsegr 0, 0.01, 1, p3-0.03, 1, 0.02, 0
  a1 poscil p4, icps
  outs a1*kenv, a1*kenv
endin
</CsInstruments>
<CsScore>
t 0 60
; 10 个和弦，每个 6 秒（C - G - Am - F 循环）
i "pad"  0 6 0.10 48
i "pad"  6 6 0.10 55
i "pad" 12 6 0.10 57
i "pad" 18 6 0.10 53
i "pad" 24 6 0.10 48
i "pad" 30 6 0.10 55
i "pad" 36 6 0.10 57
i "pad" 42 6 0.10 53
i "pad" 48 6 0.10 48
i "pad" 54 6 0.10 55

; 每 2 秒一个低音
i "pulse"  0 0.6 0.16 36
i "pulse"  2 0.6 0.16 36
i "pulse"  4 0.6 0.16 43
i "pulse"  8 0.6 0.16 36
i "pulse" 10 0.6 0.16 36
i "pulse" 12 0.6 0.16 43
i "pulse" 16 0.6 0.16 36
i "pulse" 18 0.6 0.16 36
i "pulse" 20 0.6 0.16 43
i "pulse" 24 0.6 0.16 36
i "pulse" 26 0.6 0.16 36
i "pulse" 28 0.6 0.16 43
i "pulse" 32 0.6 0.16 36
i "pulse" 34 0.6 0.16 36
i "pulse" 36 0.6 0.16 43
i "pulse" 40 0.6 0.16 36
i "pulse" 42 0.6 0.16 36
i "pulse" 44 0.6 0.16 43
i "pulse" 48 0.6 0.16 36
i "pulse" 50 0.6 0.16 36
i "pulse" 52 0.6 0.16 43
i "pulse" 56 0.6 0.16 36
i "pulse" 58 0.6 0.16 43
</CsScore>
</CsoundSynthesizer>
CSD

# 2) 渲染（-d 关掉波形窗口；离线、比实时快）
csound -d -o bgm.wav bgm.csd

# 3) 验活（必须做，防「0 字节/全静音」）
ffprobe -v error -show_entries format=duration,size -of default=nw=1 bgm.wav
ffmpeg -i bgm.wav -af "volumedetect" -f null - 2>&1 | grep -E "mean_volume|max_volume"
# 期望：duration≈60，mean_volume 明显大于 -91 dB（-91 就是全静音）
```

**复现性**：把 `bgm.csd` 提交进货仓即可；`csound` 版本写进 README（`apt-cache policy csound`）。
**注意**：`reverbsc` 的尾音会超过 60 秒一两秒，若不想要，把 `t 0 60` 后面加 `f 0 62`（让文件多留 2 秒再截断，或直接 `-o` 后用 ffmpeg `-t 60` 裁）。

---

### 方案 B（最灵活，Python 生态）：**numpy 合成 + pedalboard 母带**

**为什么**：所有东西都在一个 venv 里，纯 pip；能精确控制每一个采样点；加效果链（压缩/混响/限幅）只多两行；`pyloudnorm` 统一响度；整条链是「纯函数」，天然可复现。**适合需要跟视频/时长对齐的场景**。

**命令序列**：

```bash
# 0) 一次性（注意：一定用独立 venv，别污染系统 python —— 本机系统 numpy 2.4.1 已与 distro matplotlib 冲突）
cd ~/Desktop/LinuxMusic/research
uv venv --python 3.12 .venv-music
uv pip install --python .venv-music/bin/python numpy pedalboard soundfile pyloudnorm

# 1) 生成脚本
mkdir -p stack-b && cd stack-b
cat > gen_bgm.py <<'PY'
import numpy as np, soundfile as sf, argparse
from pedalboard import Pedalboard, Reverb, Compressor, Limiter, HighpassFilter, Chorus
import pyloudnorm as pyln

SR = 48000
CH = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}

def midi(name):                      # "C3" -> midi number
    return 12 * (int(name[-1]) + 1) + CH[name[0]]

def tone(f, dur, amp=0.2, detune=1.003):
    n = int(dur * SR); t = np.arange(n) / SR
    env = np.minimum(1, np.minimum(t / 1.2, (dur - t) / 1.2)).clip(0, 1) ** 1.5
    v = (np.sin(2*np.pi*f*t) + 0.6*np.sin(2*np.pi*f*detune*t)
         + 0.35*np.sin(2*np.pi*2*f*t)) / 2.0
    return (amp * env * v).astype(np.float32)

def build(seconds=60, seed=7):
    rng = np.random.default_rng(seed)
    buf = np.zeros(int(seconds * SR) + SR, dtype=np.float32)
    # 和弦进行：C - G - Am - F
    prog = [["C3","E3","G3"], ["G2","B2","D3"], ["A2","C3","E3"], ["F2","A2","C3"]]
    bar = 6.0
    for i in range(int(seconds // bar)):
        chord = prog[i % 4]
        for j, nm in enumerate(chord):
            f = 440.0 * 2 ** ((midi(nm) - 69) / 12)
            seg = tone(f, bar + 2.0, amp=0.12 / (j + 1))
            s = int(i * bar * SR)
            seg = seg[: max(0, len(buf) - s)]      # 防越界（最后一小节会超出）
            buf[s:s+len(seg)] += seg
    # 简单低音鼓点
    for k in range(int(seconds // 2)):
        s = int(k * 2 * SR); n = int(0.25 * SR)
        t = np.arange(n) / SR
        buf[s:s+n] += (0.25 * np.exp(-18*t) * np.sin(2*np.pi*55*t)).astype(np.float32)
    return buf

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--seconds", type=float, default=60)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--out", default="bgm.wav")
    a = ap.parse_args()

    x = build(a.seconds, a.seed)[: int(a.seconds * SR)]
    board = Pedalboard([
        HighpassFilter(cutoff_frequency_hz=45),
        Chorus(rate_hz=0.3, depth=0.25, mix=0.15),
        Compressor(threshold_db=-20, ratio=3.0),
        Reverb(room_size=0.65, damping=0.45, wet_level=0.22),
        Limiter(threshold_db=-1.0),
    ])
    y = board(x, SR, reset=True)
    if y.ndim == 1:
        y = np.stack([y, y])
    # 统一到 -16 LUFS（短视频/播客常用）
    meter = pyln.Meter(SR)
    loud = meter.integrated_loudness(y.T)
    y = pyln.normalize.loudness(y.T, loud, -16.0).T
    sf.write(a.out, y.T, SR, subtype="PCM_24")
    print(f"wrote {a.out}: {a.seconds}s @ {SR}Hz, loudness {loud:.1f} -> -16 LUFS")
PY

# 2) 跑
../.venv-music/bin/python gen_bgm.py --seconds 60 --seed 7 --out bgm.wav

# 3) 验活
ffprobe -v error -show_entries format=duration,size -of default=nw=1 bgm.wav
ffmpeg -i bgm.wav -af "ebur128=peak=true" -f null - 2>&1 | tail -12
```

**复现性**：`seed` 固定 + `uv lock` 锁版本 → 逐字节一致（`PCM_24` 无时间戳元数据；若用 mp3 会有编码器差异）。
**升级点**：想更像「配乐」，把 `tone()` 换成采样（`sf.read` 一个钢琴采样）+ `pedalboard` 的 `Convolution` 加 IR 混响。

---

### 方案 C（音质上限最高）：**DawDreamer 多轨 + 内联 Faust**

**为什么**：真正的「DAW in Python」——可以给每个乐器单独的处理器、按拍（BPM）渲染、加 VST3（如 Surge XT）音色，最后 mixdown。仍然是纯 Python、离线、无设备。
**代价**：pip 包较大，首次 import 慢，CPU 渲染 60 秒多轨大概几十秒到一两分钟〔需实测〕。

**命令序列**：

```bash
cd ~/Desktop/LinuxMusic/research
uv pip install --python .venv-music/bin/python dawdreamer scipy soundfile pyloudnorm

mkdir -p stack-c && cd stack-c
cat > render.py <<'PY'
import dawdreamer as daw, numpy as np, soundfile as sf, pyloudnorm as pyln

SR, BLOCK, BPM = 48000, 512, 90
engine = daw.RenderEngine(SR, BLOCK)
engine.set_bpm(BPM)

PAD = """
declare name "Pad";
freq = hslider("freq", 220, 40, 2000, 0.01);
vol  = hslider("vol[unit:dB]", -18, -60, 6, 0.1) : ba.db2linear;
partial = os.sawtooth(freq) + 0.5 * os.sawtooth(freq * 1.004) + 0.3 * os.sawtooth(freq * 2);
process = (partial * vol) : si.smoo <: si.bus(2);
"""
SUB = """
declare name "Sub";
freq = hslider("freq", 55, 30, 200, 0.01);
vol  = hslider("vol[unit:dB]", -20, -60, 6, 0.1) : ba.db2linear;
process = (os.sine(freq) * vol) : si.smoo <: si.bus(2);
"""

pad = engine.make_faust_processor("pad"); pad.set_dsp_string(PAD)
sub = engine.make_faust_processor("sub"); sub.set_dsp_string(SUB)
engine.load_graph([(pad, []), (sub, [])])          # 两个并行处理器，输出自动相加

# 逐段渲染：10 × 6 秒（4 个和弦循环）
prog = [48, 55, 57, 53]      # C3 G3 A3 F3 （midi）
out = []
for i in range(10):
    m = prog[i % 4]
    pad.set_parameter("/Pad/freq", 440.0 * 2 ** ((m - 69) / 12))
    sub.set_parameter("/Sub/freq", 440.0 * 2 ** ((m - 12 - 69) / 12))
    engine.render(6.0)                      # 每次 render 重新渲染这 6 秒
    out.append(engine.get_audio().T.copy())  # get_audio(): (2, N) —— 若某版本是累积的，改成取最后 6*SR 点〔需实测〕
y = np.concatenate(out, axis=0)
y /= max(1.0, np.abs(y).max() / 0.95)

m = pyln.Meter(SR)
y = pyln.normalize.loudness(y, m.integrated_loudness(y), -16.0)
sf.write("bgm.wav", y, SR, subtype="PCM_24")
print("wrote bgm.wav", y.shape, y.shape[0] / SR, "s")
PY

../.venv-music/bin/python render.py
ffprobe -v error -show_entries format=duration -of default=nw=1:nk=1 bgm.wav
```

**扩展**：想用真音色就把两行 `make_faust_processor` 换成
`engine.make_plugin_processor("surge", "/usr/lib/vst3/Surge XT.vst3/Contents/x86_64-linux/Surge XT.so")`
＋ `make_midi_processor_from_file("bgm.mid")`（MIDI 由 `pretty_midi` 生成），其余不变。

---

### 三方案对比

| | A: Csound | B: numpy+pedalboard | C: DawDreamer+Faust |
|---|---|---|---|
| 依赖重量 | 1 个 apt 包 | ~50 MB pip | ~200 MB+ pip |
| 上手成本 | 要会 Csound 语法 | 要会 numpy | 要会 Faust/DAW 概念 |
| 首跑速度 | 秒级 | 秒级 | 数十秒级〔需实测〕 |
| 音质上限 | 中（够用） | 中（效果链补齐） | 高（可接 VST3） |
| 逐字节可复现 | ✅ | ✅ | ✅（固定 seed/block） |
| 适合谁 | 「我只要一个能听的 wav」 | 「我要跟视频对齐、要母带」 | 「我要听起来像人做的」 |

**给本项目的建议**：先落地 **方案 A**（把 `bgm.csd` 当源码、`csound` 当构建工具），再视需要把某几个声部换成 **方案 B**（Python 生成 → 用 pedalboard 加混响）。
AI 生成（§6）只作为「灵感素材」，不进构建链——它不满足「同输入同输出」。

---

## 10. 附录

### 10.1 本次调研的方法与边界（重要，别把「核对」当「实测」）

- ✅ **真正在本机跑过的**：`apt-cache policy`（全部版本号）、`pip index versions`（全部 PyPI 版本）、`nvidia-smi`、`nproc`/`free`、`/dev/snd` 列表、`python3 -c "import ..."`（发现 matplotlib/numpy ABI 冲突）、`ffmpeg -version`。
- 📖 **读官方文档/源码核对的**：Csound 命令行手册（`CommandFlags.html`）、Pd `s_main.c`（`-batch` 语义）、ChucK `chuck_main.cpp`（`--silent` 等价于关实时音频）、SuperCollider NRT 指南、VCV Rack Installing 手册、Surge XT `cli-main.cpp`、sfizz `sfizz_render.cpp` 与 CMake 选项、FluidSynth `fluidsynth.1`、TiMidity manpage、FAUST tools 文档、pedalboard / DawDreamer README、各 AI 模型 README。
- ⚠️ **标〔需实测〕的**：所有「需要安装后才能验证的」具体行为，尤其是：`faust2sndfile` 生成物的参数、`zynaddsubfx -O wav` 是否可用、`lv2apply` 对 Cardinal/Surge 的 URI、`pd` patch 的退出时机、`chuck --silent` 是否真的快于实时、AI 模型在 6 GB 上的实际 OOM 边界。

### 10.2 给 agent 的「防呆」清单（写进 AGENTS.md 那种）

1. **先验活，再交付**：任何渲染后必查 `ffprobe -show_entries format=duration` 与 `ffmpeg -af volumedetect`（`mean_volume` 若是 `-91 dB` 就是全静音）。
2. **永远用 venv**：`uv venv` + `uv pip install`；本机系统 numpy 已污染 matplotlib。
3. **固定采样率**：全链路 48 kHz（或 44.1），别混。
4. **固定 seed**：numpy/torch/SC 都要显式设。
5. **别在系统 Python 装 AI 包**：audiocraft 要 py3.9/3.10 + torch2.1，和系统 3.12 冲突。
6. **别指望 `apt install` 拿到 Rack/Cardinal/Surge/sfizz**：四个都不在 Ubuntu noble 仓库里。
7. **交付前归一化到 −16 LUFS**（`pyloudnorm` 或 `ffmpeg loudnorm`），否则「这段音乐比上一段响一倍」。
8. **`ffmpeg` 是唯一必装的胶水**（本机已装 6.1.1）：转 mp4/mp3、裁时长、测响度、拼视频都靠它。

### 10.3 官方链接速查

| 项目 | 链接 |
|---|---|
| Csound | <https://csound.com> ・ <https://csound.github.io/docs/manual/index.html> |
| SuperCollider | <https://supercollider.github.io> ・ NRT <https://doc.sccode.org/Guides/Non-Realtime-Synthesis.html> |
| ChucK | <https://chuck.stanford.edu> |
| Pure Data | <https://puredata.info> |
| Sonic Pi | <https://sonic-pi.net> ・ 第三方 <https://github.com/emlyn/sonic-pi-tool> |
| TidalCycles | <https://tidalcycles.org> |
| Strudel | <https://strudel.cc> ・ <https://codeberg.org/uzu/strudel> |
| Orca | <https://github.com/hundredrabbits/Orca> |
| VCV Rack | <https://vcvrack.com/manual/Installing> |
| Cardinal | <https://github.com/DISTRHO/Cardinal> |
| Surge XT | <https://surge-synthesizer.github.io> |
| sfizz | <https://sfztools.github.io/sfizz/> |
| FluidSynth | <https://www.fluidsynth.org> |
| FAUST | <https://faust.grame.fr> ・ 工具 <https://faustdoc.grame.fr/manual/tools/> |
| DawDreamer | <https://github.com/DBraun/DawDreamer> |
| pedalboard | <https://spotify.github.io/pedalboard> |
| librosa | <https://librosa.org> |
| pretty_midi | <https://github.com/craffel/pretty-midi> |
| music21 | <https://www.music21.org> |
| pyloudnorm | <https://github.com/csteinmetz1/pyloudnorm> |
| AudioCraft | <https://github.com/facebookresearch/audiocraft> |
| Stable Audio Tools | <https://github.com/Stability-AI/stable-audio-tools> |
| RAVE | <https://github.com/acids-ircam/RAVE> |
| ACE-Step | <https://github.com/ace-step/ACE-Step> |
| YuE | <https://github.com/multimodal-art-projection/YuE> |
| Magenta（archived） | <https://github.com/magenta/magenta> |
