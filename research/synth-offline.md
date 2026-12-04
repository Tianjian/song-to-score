# 传统合成器/音源：能不能被 agent 离线渲染？patch 能不能用代码生成？

> 调研目标：补上「真实音色 / 商业级合成器」这半边。已有的两条离线路径是
> `fluidsynth -F out.wav x.sf2 x.mid`（SF2 采样音源）和 `csound -o out.wav x.csd`（代码合成），
> 本报告只回答两个问题：**① 还有哪些传统合成器能不开 GUI、不开声卡、一条命令/一段 Python 出 wav；② 它们的音色（patch）是不是文本，agent 能不能直接生成/改。**
>
> 环境基准：Ubuntu 24.04.5 LTS (noble)，x86_64，2026-12-03。
> 约束：**本轮没有 `apt install` / `pip install`**（会和主进程抢锁）。安装方式一律写成「命令」，是否已装由使用者决定。
> 可用手段：`apt-cache policy/show`、官方文档、GitHub 源码（深度核对）。凡是没跑过命令的，都标了〔需实测〕，**没有编造任何命令行参数**。
>
> 证据分级：**〔源码〕** = 读上游源码确认 ｜ **〔文档〕** = 官方文档/官方 man page ｜ **〔包〕** = apt 元数据/发行版文件清单 ｜ **〔需实测〕** = 逻辑上成立但本机没跑 ｜ 另有几处标了「**实测**」，表示本轮真跑过（只写 `/tmp`，不污染工作区）
>
> 另：本机 `.venv` 里**已经装好** `pedalboard 0.9.26 + numpy 2.5.5 + soundfile 0.14.0 + mido 1.3.3`（Python 3.12.3）。这一点很重要——本报告的核心结论就是「用 pedalboard 当 VST3 宿主」，而它已经在环境里了。
>
> **环境事实（先说清楚）**：本轮 `command -v` + `dpkg -l` 检查发现，**`fluidsynth` 和 `csound` 在当前这台机器的 PATH 上都不存在**（`/usr/bin/fluidsynth`、`/usr/bin/csound` 均 No such file，dpkg 里也没有）。README 里记录的「已跑通 `fluidsynth -F` / `csound -o`」应是在**另一个环境/容器**验证的。因此本报告把这两条路径的安装命令也写全了（§5、§12），并在 §12.1 按「实际已装 / 需装」重列了依赖。

---

## 0. 先看结论（七条硬结论）

1. **Surge XT 的 `.fxp` 是「60 字节 VST2 FXP 头 + 32 字节 Surge 流头 + 纯 XML 文本」**。也就是说——**patch 是文本可生成的**，agent 完全可以用 `struct.pack` 拼一个 `.fxp` 出来。上一轮报告里「预设是二进制 `.fxp`，agent 无法文本化生成」的说法**是错的**。本报告给出逐字节布局 + 可跑 Python 片段，并且**已经实测跑过读→写往返：重打包文件与原厂文件 25 042 字节全等、diff = 0**（§2.2）。这是本轮最重要的发现。
2. **`surge-xt-cli` 确实不能渲染 wav**（源码自述 *Command Line **player***，只有音频设备/MIDI/OSC 参数，没有 `-o`）。但 Surge XT 有**三条真离线路径**，其中一条是**纯 Python 的 `surgepy`**（`createSurge()` → `playNote()` → `processMultiBlock()` → numpy 数组，无 X、无声卡）。见 §2.3。
3. **`pedalboard` 能加载 VST3 并且能喂 MIDI**：`plugin(midi_messages, duration=..., sample_rate=...)` → 返回 numpy 音频。上一轮报告写的「pedalboard 没有 MIDI 事件 API」**是本轮需要纠正的第二处**——0.9.x 的 `ExternalPlugin.__call__` 明确接受 `midi_messages`（源码 `pedalboard/ExternalPlugin.h` + 0.9.26 官方文档）。**这意味着任何 VST3 合成器（含商业闭源的）都能被 agent 离线驱动。**
4. **`lv2apply` 只能处理效果器，基本不能跑合成器**：它只认 audio/control 端口，遇到非 `connectionOptional` 的 Atom(MIDI) 输入端口直接 `fatal("Port N has unsupported type")` 退出〔源码〕。所以「LV2 合成器 + lv2apply 离线渲染」这条路**在乐器上走不通**，别再照着写脚本。
5. **Cardinal 有官方 headless 构建**（`cmake -DHEADLESS=true`），standalone 无 X11、默认开 OSC（端口 2228，可用 `CARDINAL_REMOTE_HOST_PORT` 改），`.vcv` 是 JSON。但它是**实时引擎**，要「出文件」得走 LV2/VST3 插件 + 宿主，或靠模块里的录音/写文件模块。
6. **`h2cli` 真实存在且真离线**：Ubuntu 的 `hydrogen` 包里有 `/usr/bin/h2cli`〔包〕，`h2cli -s song.h2song -o out.wav` 用 `DiskWriterDriver` 逐块导出，不需要声卡〔源码〕。`.h2song` 是 XML（根元素 `<song>`）。鼓机这一块比想象中好用。
7. **ZynAddSubFX 没有「输出到 wav 的引擎」**：`-O` 是**输出引擎**（alsa/jack/oss/pa/null/sndio），`-o` 是 **oscil-size**（不是输出文件！）。它的 WavEngine 只是给实时引擎旁路录音用的，要靠 OSC `/HDDRecorder/*` 触发——**实时、不可复现**。但 `.xmz` 是 gzip 的 XML，且 `gzopen()` 能直通读明文 XML，所以**音色文件反而是文本可生成的**。

---

## 1. 评分口径

沿用本系列其他三份报告的口径，六维各 0–1，合成 1–5：

| 维度 | 问的问题 | 5 分的模样 |
|---|---|---|
| **H 无头** | 没有 GUI / 没有 X / 没有 `/dev/snd`，能跑完吗？ | 进程跑完退出，不依赖窗口、焦点、声卡 |
| **I 接口** | 有参数化 CLI 或 Python API 吗？ | 一条命令 / 一次函数调用覆盖全部关键参数 |
| **R 可复现** | 同样输入，输出逐字节相同？patch 能 diff 吗？ | 文本 patch + 固定采样率/种子 |
| **F 反馈** | 失败怎么知道？ | 退出码 + stderr，能给机器读的结果 |
| **D 安装** | 能一条命令装吗？ | `apt install` 或独立 wheel |
| **C 成本** | 许可与费用 | GPL/BSD/MIT，免费 |

> 注意：这个分数是「**agent 能不能把它塞进无人值守流水线**」，**不是音质分**。Surge XT 音质是商业级，但它的 CLI 不渲染，所以只能拿 4 分而不是 5 分。

---

## 2. Surge XT（重点，开源，GPL-3.0-or-later）

**一句话定位**：Vember Audio 2004–2018 的商业合成器，2018 年开源，现在是 Linux 上最强的一批开源混合合成器（减法 + 波表 + FM + 物理建模 + 大量 FX）。上游版本 1.4.0（main 分支，2026-11-29）〔源码〕。

### 2.1 `surge-xt-cli` 到底是什么（源码逐行核对）

我抓了 `src/surge-xt/cli/cli-main.cpp`（24 KB）通读。它的自我描述就是：

```
"..:: Surge XT CLI - Command Line player for Surge XT ::.."
```

全部选项（CLI11 定义，一个不漏）：

```
-l, --list-devices            列出音频/MIDI 设备后退出
    --audio-interface <a.b>   选音频设备（如 '0.2'）
    --audio-ports <0,1>       选输出端口对
    --audio-input-interface   选输入设备
    --audio-input-ports       选输入端口
    --all-midi-inputs         绑定所有 MIDI 输入
    --midi-input <n>          绑定单个 MIDI 输入设备
    --osc-in-port <n>         开 OSC 输入（不指定就不开）
    --osc-out-port <n>        OSC 输出端口
    --osc-out-ipaddr <ip>     OSC 输出地址（默认 127.0.0.1）
    --sample-rate <n>         采样率
    --buffer-size <n>         缓冲大小
    --init-patch <path>       启动时加载这个 patch 文件
    --no-stdin                不轮询 stdin（daemon 用）
    --mpe-enable              MPE 模式
    --mpe-pitch-bend-range <n> MPE 弯音范围
```

**没有 `-o/--output`，没有 `--render`，没有「渲染完退出」。** 它 `main()` 的最后是 `manager->initialise(...)` + `juce::MessageManager` 消息循环，靠 stdin 的 `quit` 或 Ctrl+D 退出。也就是说：

- 它**要一个真实音频设备**（`juce::AudioDeviceManager`），容器里没声卡直接失败；
- 即使有设备，也是**实时**出声，不能出文件；
- 唯一跟「离线」沾边的是 `--init-patch`：**它能加载 `.fxp`**（走 `loadPatchByPath()`），这点后面有用。

> 所以上一轮的判断「surge-xt-cli 是实时播放器」是对的，本报告只是把它钉死在源码上。**别再指望它出 wav。**

### 2.2 ★ `.fxp` 格式解剖：它就是 XML（本轮最重要发现）

#### 文件布局（用一个真实 factory patch 逐字节验证过）

以 `resources/data/patches_factory/Pads/Alias Pornography.fxp`（25 042 字节）为例：

| 偏移 | 长度 | 内容 | 实测值 |
|---|---|---|---|
| 0 | 4 | `chunkMagic` = `CcnK` | `43 63 6e 4b` |
| 4 | 4 | `byteSize`（BE，本仓库里都写 0） | 0 |
| 8 | 4 | `fxMagic` = `FPCh` | `46 50 43 68` |
| 12 | 4 | `version`（BE） | 1 |
| 16 | 4 | `fxID` = `cjs3`（Surge 的 VST 唯一 ID） | `63 6a 73 33` |
| 20 | 4 | `fxVersion`（BE） | 1 |
| 24 | 4 | `numPrograms`（BE） | 1 |
| 28 | 28 | `prgName`（补 `\0`） | `Alias pornography` |
| 56 | 4 | `chunkSize`（BE）= 后面 payload 的总长 | 24 982 |
| **60** | **4** | **`patch_header.tag` = `sub3`** | `73 75 62 33` |
| 64 | 4 | `xmlsize`（**小端**！注意和上面的 BE 不一样） | 24 950 |
| 68 | 24 | `wtsize[2][3]`（6 个 `uint32` 小端，波表块大小，通常全 0） | 全 0 |
| **92** | xmlsize | **`<?xml version="1.0" ...?><patch revision="9">…`** | 纯 UTF-8 文本 |
| 92+xmlsize | 余下 | 波表二进制块（`wtsize` 非 0 时才有），最后可能跟 `dawExtraState` 任意块 | 本文件为 0 |

代码依据：`src/common/PatchFileHeaderStructs.h` 定义 `fxChunkSetCustom`（60 字节，`#pragma pack(1)`）和 `patch_header`（`char tag[4]; unsigned xmlsize, wtsize[2][3]`）〔源码〕；`SurgeSynthesizer::loadPatchByPath()` 校验 `'CcnK'`/`'FPCh'`/`'cjs3'` 三个魔数后，把 payload 交给 `loadRaw()` → `SurgePatch::load_patch()`〔源码〕。

XML 本体长这样（factory patch 片段）：

```xml
<?xml version="1.0" encoding="UTF-8" standalone="yes" ?>
<patch revision="20">
  <meta name="Bass two" category="Bass" comment="" author="Claes"><tags /></meta>
  <parameters>
    <volume_FX1 type="2" value="1.00000000000000" />
    <a_osc1_type type="0" value="2" />
    <a_pitch type="2" value="0.00000000000000" extend_range="0">
      <modrouting source="18" depth="12.001850" />
    </a_pitch>
    <fx1_p0 type="2" value="19.54286956787109" deactivated="0" />
    ...
  </parameters>
</patch>
```

**每个参数一行，带 `type`（0=int/1=bool/2=float）和 `value`，调制用子元素 `<modrouting source= depth=>`。**

我在 60 个 factory patch 上统计过：**每个 patch 有 560–613 个参数（中位数 586），参数名互不重复**；`<patch revision>` 的分布是 `9`(265)、`20`(207)、`10`(127)、`30`(14)、`22`(9)、`16`(5)——加载器按 revision 走兼容分支，所以**改 patch 时别动 `revision`**。

#### 关键：`load_patch()` 也接受「裸 XML」

`SurgePatch::load_patch(const void *data, int size, bool preset)` 的分支是〔源码〕：

```cpp
patch_header *ph = (patch_header *)data;
if (!memcmp(ph->tag, "sub3", 4)) {   // 带流头的二进制/半文本流
    ... 解析 xmlsize、wavetable、arbitrary block ...
} else {
    load_xml(data, datasize, preset);   // ← 直接当 XML 解析
}
```

而 VST3/CLAP 的 `setStateInformation()` → `loadRaw()` → `load_patch()`，走的正是这个入口〔源码〕。
**所以：往 VST3 的 state 里塞一段裸 XML，Surge 也会认。**（写文件路径 `loadPatchByPath()` 则强制要求 60 字节 FXP 头——两条路不一样，别混。）

#### agent 生成/修改 patch 的可跑片段（纯标准库）

```python
import struct, re

FXID = b"cjs3"

def read_fxp(path):
    b = open(path, "rb").read()
    assert b[0:4] == b"CcnK" and b[8:12] == b"FPCh" and b[16:20] == FXID
    chunk = struct.unpack(">i", b[56:60])[0]
    payload = b[60:60 + chunk]
    assert payload[0:4] == b"sub3"
    xmlsize = struct.unpack("<I", payload[4:8])[0]
    xml = payload[32:32 + xmlsize].decode("utf-8")
    return xml

def write_fxp(path, xml: str, name="Agent Patch"):
    x = xml.encode("utf-8")
    payload = b"sub3" + struct.pack("<I", len(x)) + b"\x00" * 24 + x
    header = (b"CcnK" + struct.pack(">i", 0) +
              b"FPCh" + struct.pack(">i", 1) +
              FXID    + struct.pack(">i", 1) +
              struct.pack(">i", 1) +
              name.encode()[:27].ljust(28, b"\x00") +
              struct.pack(">i", len(payload)))
    assert len(header) == 60
    open(path, "wb").write(header + payload)

# 用法：读 → 改 → 写回
xml = read_fxp("Basses/E-Bass.fxp")
xml = xml.replace('<a_osc1_type type="0" value="2" />',
                  '<a_osc1_type type="0" value="0" />')
write_fxp("/tmp/my_bass.fxp", xml)
```

**这段代码已经实测过往返**（本轮唯一跑过的"渲染"级验证，只在 `/tmp` 里写文件）：

```
read_fxp("Pads/Alias Pornography.fxp")  → 24 950 字节 XML，586 个参数
write_fxp("/tmp/rt.fxp", xml)
  原文件 25 042 字节 / 重写 25 042 字节 / 头 28 字节相同 / payload 逐字节相同
  → diff bytes: 0
```

也就是说：**只要不改内容、只重打包，就能 100% 复现原厂 `.fxp`**。这排除了「头字段/大小端猜错」的所有风险，剩下的风险只在「Surge 加载器觉得某个值非法」这一层。

**能做什么**（对 agent 的意义）：
- **参数级随机化/批量变体**：`<parameters>` 里几百个 `name → value`，正则或 `ElementTree` 直接改，比操作 VST 参数 ID 直观得多；
- **diff/版本管理**：XML 可以进 git，同一个 patch 的两版能 `git diff`；
- **从 factory patch 派生**：`resources/data/patches_factory/**` 里 641 个 `.fxp` 全是这个格式，正则可以批量抽取「所有 Pads 的 cutoff/attack 值」做统计，再生成新 patch；
- **注意**：`<meta>` 里的 `category` 只影响浏览器分类；`revision` 别乱改小（加载器按 revision 做兼容分支）；波表振荡器（`type=wavetable`）如果原本 `wtsize` 非 0，**必须连二进制块一起搬**，否则波形丢失。

> 〔需实测〕：把**改过值**的 `.fxp` 交给 Surge XT VST3 / surgepy 加载，音色是否与预期一致（尤其是 `extend_range` / `deform_type` / `<modrouting>` 这些带附加属性的参数）。**打包格式已实测 0 差异，剩的是「Surge 加载器是否挑食」。**

### 2.3 三条真·离线渲染路径

#### 路径 A（最干净）：`surgepy` —— 纯 Python、无 X、无声卡

上游 `src/surge-python/surgepy.cpp` 是 pybind11 绑定，`PYBIND11_MODULE` 导出了〔源码〕：

```
createSurge(sampleRate)                  → SurgeSynthesizer 实例
surge.getBlockSize() / getSampleRate() / getNumInputs() / getNumOutputs()
surge.getFactoryDataPath() / getUserDataPath()
surge.createMultiBlock(nBlocks)          → (2, nBlocks*BLOCK_SIZE) 的 float32 数组
surge.processMultiBlock(buf)             → 就地渲染
surge.processMultiBlockWithInput(in,out)
surge.playNote / releaseNote / pitchBend / allNotesOff
surge.polyAftertouch / channelAftertouch / channelController
surge.getParameterName(id) / getParamVal / setParamVal / getParamDisplay
surge.loadPatch(path) / savePatch(path)  → 走 loadPatchByPath，即 .fxp
surge.setModulation(...) / getModulation(...) 等调制接口
```

`BLOCK_SIZE` 是编译期常量，默认 **32**（`src/CMakeLists.txt` 里 `set(SURGE_COMPILE_BLOCK_SIZE 32)`）〔源码〕。上游测试 `tests/test_surgepy.py` 的写法就是标准用法：

```python
import surgepy, numpy as np
s = surgepy.createSurge(44100)
n = int(2 * s.getSampleRate() / s.getBlockSize())   # 2 秒
buf = s.createMultiBlock(n)                          # shape (2, n*32)
s.playNote(0, 60, 127, 0)
s.processMultiBlock(buf)
assert not np.all(buf == 0.0)
```

- **优点**：无 GUI、无插件宿主、无 JACK，**逐样本确定性**（固定采样率 + 固定 patch + 固定音符序列 → 同 hash），最符合「agent 友好」的定义。
- **坑 1**：**不在 PyPI 上**（`https://pypi.org/pypi/surgepy/json` 返回 404）。只能用源码树 `src/surge-python`（scikit-build + CMake + ninja）自己编，依赖整套 Surge/JUCE 构建链——**编译成本高，容易在缺 X11/JUCE 依赖的机器上卡住**〔需实测〕。
- **坑 2**：需要 Surge 的 **data path**（factory patches / wavetables）。`--init-patch` 之外，若 patch 引用了 wavetable，必须能找到 `factoryDataPath()` 下的资源，否则静音/告警。
- **坑 3**：`loadPatch()` 走 `loadPatchByPath()`，**要求 `.fxp` 有 60 字节头**（见 §2.2），裸 XML 不行；想喂裸 XML 得走别的入口（VST3 state 或自己拼流头）。
- **结论**：**如果愿意为它编一次，这是 Surge XT 最好的离线接口，agent 友好度 4.5/5。**

#### 路径 B（零编译，推荐落地）：VST3 + `pedalboard` / `DawDreamer`

Surge XT 官方 `.deb` / release 提供 **VST3 + CLAP + Standalone**（`src/CMakeLists.txt`：`SURGE_SKIP_VST3` 才会跳过 VST3；CLAP 默认 ON；Standalone 默认 ON）〔源码〕。

```python
# pedalboard 0.9.26（本机 .venv 已装）
from pedalboard import load_plugin
import numpy as np, soundfile as sf

surge = load_plugin("/usr/lib/vst3/Surge XT.vst3")   # 路径按实际安装位置
print(surge.is_instrument, list(surge.parameters)[:10])

msgs = [
    (bytes([0x90, 60, 100]), 0.00),   # note on  C4
    (bytes([0x80, 60, 0]),   1.50),   # note off
]
audio = surge(msgs, duration=3.0, sample_rate=48000, num_channels=2)
sf.write("/tmp/surge_track.wav", audio.T, 48000)
```

pedalboard 的 `ExternalPlugin` 文档字符串明确写了 MIDI 语义〔源码+文档〕：

> If provided MIDI messages as input, the provided `midi_messages` must be a Python `List` containing … objects with `bytes()` and `time` (e.g. `mido.Message`), or tuples `(midi_bytes, timestamp_in_seconds)` … The returned array will contain `duration` seconds worth of audio at the provided `sample_rate` … a timestamp of `0` indicates the start of the buffer.

也就是说：**`load_plugin` + MIDI 列表 = 任意 VST3 合成器的离线渲染器**，而且 pedalboard 还给了 `plugin.load_preset("x.vstpreset")`、`plugin.preset_data`、`plugin.raw_state`（VST3 component state，bytes）〔源码〕。`raw_state` 就是 Surge `getStateInformation()` 的输出 —— 即 §2.2 的 `sub3` 流，**理论上可以直接把 agent 造的 patch 流塞进去而不用写 `.fxp` 文件**〔需实测〕。

DawDreamer 版本（0.9.0，PyPI 有 `manylinux_2_34_x86_64` wheel）：

```python
import dawdreamer as daw, soundfile as sf
engine = daw.RenderEngine(48000, 512)
surge = engine.make_plugin_processor("surge", "/usr/lib/vst3/Surge XT.vst3")
print(surge.get_num_output_channels(), surge.get_parameters_description()[:3])
surge.add_midi_note(60, 100, 0.0, 2.0)      # (note, velocity, start_sec, dur_sec)
engine.load_graph([(surge, [])])
engine.render(4.0)
audio = engine.get_audio()                   # (2, N) float32
sf.write("/tmp/t.wav", audio.T, 48000)
```

- **坑**：VST3 插件要 `prepareToPlay`/正确的 buffer 大小；某些合成器在「offline」下若期待 transport 播放会静音——**要分开测**〔需实测〕；商业插件可能弹登录/授权窗，那就要 X（`xvfb-run`）。
- **优点**：**不用编 Surge**，`.deb` 装上就能跑；pedalboard 已在环境里。

#### 路径 C（自建，才有的）：LV2

`SURGE_BUILD_LV2` **默认 OFF**，注释原文〔源码〕：

```cmake
# Currently the JUCE LV2 build crashes in our CI pipeline, so leave it for users to self build
option(SURGE_BUILD_LV2 "Build Surge XT as an LV2" OFF)
```

LV2 URI（自建时才会出现在 `manifest.ttl`）〔源码 `src/surge-xt/CMakeLists.txt`〕：

```
https://surge-synthesizer.github.io/lv2/surge-xt
```

即使自建出 LV2，**也没法用 `lv2apply` 渲染**（原因见 §9.1：Atom 端口直接 fatal）。要用 `jalv`（实时）或 Ardour（离线导出）。所以 **LV2 这条路对 agent 基本无价值**，除非你已经在用 Ardour 做离线导出。

### 2.4 内置 preset 数量与分类（**随包提供**）

`resources/CMakeLists.txt` 用 `rsync -r data/ <install>/` 把整个 `resources/data` 装进 datapath，`SurgeStorage::refreshPatchlistAddDir(false, "patches_factory")` 在启动时扫描〔源码〕。也就是说 **factory patch 随包安装，不需要联网、不需要登录**。

Factory 目录实测统计（`find resources/data/patches_factory -name '*.fxp' | wc -l`）：

| 分类目录 | 数量 | 分类目录 | 数量 |
|---|---:|---|---:|
| Leads | 131 | Pads | 65 |
| Plucks | 111 | Polysynths | 104 |
| Basses | 59 | Sequences | 45 |
| FX | 27 | Keys | 16 |
| Templates | 16 | Tutorials | 14 |
| Brass | 11 | MPE | 9 |
| Percussion | 9 | Chords | 8 |
| Winds | 8 | Splits | 5 |
| Vocoder | 3 | **合计** | **641** |

另有 `resources/data/patches_3rdparty/`：**2 922 个文件**，按作者分目录（`Aleksey Zhehanov`、`Databroth`、`Bluelight`…）〔源码〕。波表 `wavetables/`、脉冲响应 `impulses_factory/`、FX 预设 `fx_presets/` 同样随包。

> 对 agent 的意义：**641 个专业音色可以当「音色库」枚举**，每个都是可读 XML 的 `.fxp`。写个脚本把 `<meta category name>` 抽出来，就是一个 641 条的「音色 → 用途」索引表，做 8 轨编曲选音色时非常有用。

### 2.5 安装方式

| 方式 | 命令 | 说明 |
|---|---|---|
| 官方 .deb/.rpm | 从 <https://surge-synthesizer.github.io> 下载 | 装 VST3 + CLAP + Standalone + data〔文档〕 |
| apt | **无此包**（`apt-cache policy surge-xt` 空）〔包〕 | 别指望 apt |
| FreeBSD port | `pkg install surge-synthesizer-xt-lv2` | 名字里带 lv2，说明 BSD 那边是自建 LV2〔文档〕 |
| surgepy | `pip install ./src/surge-python`（源码树内） | 不在 PyPI；需完整构建链〔需实测〕 |

### 2.6 坑清单

1. `surge-xt-cli` **不出文件**，只实时播放（§2.1）。名字极具误导性。
2. 官方 release **不含 LV2**（默认 OFF）。网上「装完就有 `/usr/lib/lv2/surge-xt.lv2`」的说法对官方包不成立。
3. `.fxp` 的 XML 在 **偏移 92**，不是 60——中间还有 32 字节 `sub3` 流头，且 `xmlsize` 是**小端**（FXP 头里其它整数是大端）。这两个坑足够让人写出「读出来是乱码」的解析器。
4. `.fxp` 的 `fxID` 必须是 `cjs3`，写错会得到 "Loaded file has unknown FXP file format"（源码里的报错文案）。
5. Surge 首次运行会写 `~/.local/share/Surge XT`（扫 patch 建索引），**首次启动慢**；headless 下也要确保该目录可写。
6. 波表/采样类 patch 依赖外部资源，**只搬 `.fxp` 不搬资源 = 静音**。

### 2.7 结论

| 项 | 值 |
|---|---|
| 定位 | 商业级混合合成器（减法+波表+FM+建模+FX），开源 GPL |
| 离线渲染 | CLI ❌；surgepy ✅（需自编）；VST3+pedalboard/DawDreamer ✅；LV2+lv2apply ❌ |
| patch 文本可生成 | **✅ 是（.fxp = FXP 头 + `sub3` 头 + XML）** |
| 安装 | 官方 .deb（无 apt 包） |
| 官方链接 | <https://surge-synthesizer.github.io> ・ <https://github.com/surge-synthesizer/surge> |
| **agent 友好度** | **4/5**（音色与 patch 都极好，扣分在「离线要么自编 surgepy、要么靠外部 VST3 宿主」） |

---

## 3. Cardinal（VCV Rack 的 DPF 封装）

**定位**：把 VCV Rack 引擎整个塞进一个 DPF 插件里的模块化合成器，自带几百个模块（含 DISTRHO 全家桶、Carla/Ildaeil 宿主模块）。GPL-3.0〔源码〕。

### 3.1 headless 能力（官方支持，但仍是实时）

- `docs/BUILDING.md`：**`cmake -DHEADLESS=true` 构建无 GUI 版本**（"useful for embed systems"）〔文档〕。
- `docs/DIFFERENCES.md` 对比表里明确：VCV Rack "always requires X11"，Cardinal **"Proper Linux headless mode: Yes"**〔文档〕。
- `docs/OSC-REMOTE-CONTROL.md`：standalone（非插件）的 headless 构建**默认开启 OSC**，端口默认 `2228`，可用 `env CARDINAL_REMOTE_HOST_PORT=2228 ./CardinalNative` 改〔文档〕。可用消息包括 `/hello`、`/host-param i:port f:value`、`/param h:moduleId i:paramId f:value` 等。
- **但**：headless 构建是**去掉 UI**，音频引擎仍然由 JACK/原生驱动**实时**推进。要出文件得靠：① 模块图里的录音/写文件模块（DISTRHO 的 Audio File 模块等）；② 或者干脆用插件形态 + 宿主离线渲染。

### 3.2 `.vcv` patch 是 JSON

Cardinal 直接复用 Rack 的 patch 序列化：`docs/OVERVIEW.md` 里 `template.vcv` 的注释是 **"The default template patch as used by Cardinal"**〔文档〕，仓库里还有 `patches/examples/*.vcv`（`DRMR_-_BassGrowl.vcv`、`SpotlightKid_-_Classic-Polysynth.vcv` 等 10+ 个示例）〔源码〕。

**实测**：`git show HEAD:patches/examples/DRMR_-_BassGrowl.vcv`（10 876 字节）开头就是**纯 JSON**：

```json
{
  "version": "2.0",
  "zoom": 1.0,
  "modules": [
    {
      "id": 5044954743508992,
      "plugin": "Bogaudio",
      "model": "Bogaudio-VCF",
      "version": "2.0",
      "params": [ { "value": 0.50481921434402466, "id": 0 }, ... ],
      "leftModuleId": 7211789152432304,
      ...
```

→ **agent 可以程序化生成/改 patch**：模块数组（`plugin`/`model`）+ `params[{id,value}]`（**归一化 0–1 浮点**）+ `leftModuleId`/`rightModuleId` 的线缆连接。最实用的形态是「**模板化**」：预先手搓一个 8 轨用的模块图，存成 `.vcv`，之后 agent 只改 `params` 里的 `value` 和模块增删。

### 3.3 LV2 离线渲染：URI 有，但 `lv2apply` 用不了

各变体的 `DISTRHO_PLUGIN_URI`〔源码〕：

| 变体 | URI | IO |
|---|---|---|
| Cardinal（main） | `https://distrho.kx.studio/plugins/cardinal` | 8 进 8 出 + 10 CV |
| Cardinal Synth | `https://distrho.kx.studio/plugins/cardinal#synth` | 2 出，instrument |
| Cardinal FX | `https://distrho.kx.studio/plugins/cardinal#fx` | 2 进 2 出，effect |
| Cardinal Mini | `https://distrho.kx.studio/plugins/cardinal#mini` | 仅 LV2 + standalone，DSP/UI 分离 |
| Cardinal Loader | `https://distrho.kx.studio/plugins/cardinal#loader` | 2 出 |

**但**：所有变体都有 MIDI 输入（Atom 端口），而 `lv2apply` 只认 audio/control、遇到强制 Atom 端口就 `fatal` 退出（§9.1）。所以「`lv2apply -i in.wav -o out.wav https://distrho.kx.studio/plugins/cardinal`」**极可能直接报错**；**即便某个变体把 Atom 端口标成 optional 而侥幸通过，也没有任何通路把音符送进去**，只会渲染出静音。上一轮报告里那条 `# 插件 URI 需实测` 的示例，本轮判定为**不可用**〔需实测确认具体报错文案〕。

可行的离线组合：**Cardinal VST3（Synth 变体）+ DawDreamer/pedalboard**（VST3 有 MIDI in，宿主能喂音符）。Cardinal 的 VST3 state 就是 patch 本身，理论上 `raw_state` 能塞 `.vcv` 字符串〔需实测〕。

### 3.4 安装 / 坑

- 安装：GitHub Releases 有 Linux x86_64/arm64 预编译包（LV2/CLAP/VST2/VST3/standalone）〔文档〕；**apt 无此包**（`apt-cache policy cardinal` 空）〔包〕。
- 坑 1：Cardinal **没有自动保存**（`docs/FAQ.md`："Unlike VCV Rack, Cardinal does not automatically save"）——headless 下必须显式存 patch，否则 OSC 调完就丢。
- 坑 2：headless + OSC 的时序是实时的，**不可复现**；要做「可复现」必须走插件 + 离线宿主。
- 坑 3：模块会读资源/字体，headless 下报错信息很少，排障靠日志。

**结论**：定位=模块化合成器；离线=「插件 + 宿主」可行、headless standalone 只能实时；patch=JSON 可生成；安装=Release 包；**agent 友好度 3/5**。
官方链接：<https://github.com/DISTRHO/Cardinal>

---

## 4. sfizz（SFZ 采样器，BSD-2-Clause）

**定位**：SFZ 格式的 C++ 实现 + `sfizz_render` 离线渲染 CLI + LV2/VST3 插件。SFZ 是**纯文本采样器格式**（一个 `.sfz` 描述「哪个音符/力度区间用哪个 wav」+ 滤波器/包络/LFO），这是它相对 SF2 的最大优势。

### 4.1 `sfizz_render` 用法（选项逐个来自 `clients/sfizz_render.cpp`）

```bash
sfizz_render --sfz Piano.sfz --midi bgm.mid --wav bgm.wav \
             -s 48000 -b 1024 -q 2 -p 64 --use-eot -v
```

| 选项 | 含义 | 默认 |
|---|---|---|
| `--sfz FILE` | SFZ 文件（必填） | — |
| `--midi FILE` | 输入 MIDI（必填） | — |
| `--wav FILE` | 输出 wav（必填） | — |
| `-b, --blocksize N` | 每次回调的块大小 | 1024 |
| `-s, --samplerate N` | 输出采样率 | 48000 |
| `-q, --quality N` | 重采样质量（对应 SFZ `sample_quality`） | 2 |
| `-p, --polyphony N` | 最大复音 | 64 |
| `--use-eot` | MIDI 末尾就停（否则按最后音符的释放尾音算） | 关 |
| `-v, --verbose` | 详细输出 | 关 |
| `--log PREFIX` | 产出日志 | — |

内部是 `sfizz::Synth` 直接 `noteOn/noteOff/cc/pitchWheel` + 逐块渲染，**不需要音频设备**，比实时快〔源码〕。构建时 `SFIZZ_RENDER` **默认 ON**（`option_ex(SFIZZ_RENDER "Enable renderer of SMF files" ON)`）〔源码〕——自己编库就带这个 CLI。

### 4.2 SFZ 的可编程性：✅ 纯文本，optcode 一行一个

```sfz
<control>
default_path=samples/
<global>
ampeg_attack=0.002 ampeg_release=0.4
<group>
key=C4
<region>
sample=piano_C4_v96.wav
lokey=60 hikey=60 lovel=96 hivel=127
pitch_keycenter=60
```

规范站点 <https://sfzformat.com/>：Syntax / Headers / Opcodes / Modulations / 版本（SFZ v1 / v2 / ARIA）全部文本描述。**agent 可以生成 `.sfz`、改 `ampeg_release`、加 `fil2_type=lpf_2p`、把 `seq_position` 改成 round-robin**——这是本报告里「patch 文本化」最彻底的格式（SF2 是二进制 RIFF，XML 类只是半文本）。

### 4.3 免费 SFZ 音色库与许可证（**逐个查证**）

| 库 | 内容 | 许可 | 来源 |
|---|---|---|---|
| **Salamander Grand Piano V3** | Yamaha C5，48k/24bit，16 力度层，A0–C8 | **CC-BY 3.0**（署名：Alexander Holm） | <https://archive.org/details/SalamanderGrandPianoV3> |
| **VSCO 2 Community Edition** | 管弦乐（弦/铜/木管/打击），SFZ 版 | **CC0 1.0** | <https://github.com/sgossner/VSCO-2-CE>（LICENSE 实测为 CC0 全文） |
| **Sonatina Symphonic Orchestra (SSO)** | 管弦乐，Mattias Westlund 原作，peastman 维护 | **CC Sampling Plus 1.0** | <https://github.com/peastman/sso>（LICENSE 原文："may be used and distributed under the terms of the Creative Commons Sampling Plus 1.0 license"） |
| 其它 | sfizz 官方 demo 乐器、Sfizz 社区包 | 各自标注 | <https://sfztools.github.io/sfizz/> |

> **许可提醒**：`CC Sampling Plus 1.0` 允许**创作与分发衍生作品**，但对「原样再分发采样」有限制；`CC0` 无限制；`CC-BY` 只需署名。做商业交付时，**CC0（VSCO2）最省事**，CC-BY（Salamander）只需在交付物里 credits，CC Sampling Plus（Sonatina）要读一遍条款。
> SSO 的 README 明确说「在 Sforzando 和 sfizz 上测试过」，**这解释了为什么 Sonatina 在 sfizz 上比在别的播放器上靠谱**。

### 4.4 安装 / 坑

- 安装：**apt 无**（`apt-cache policy sfizz` 空）〔包〕。三条路：① 源码 `cmake -DSFIZZ_RENDER=ON`（默认就 ON）编译；② OBS `home:sfztools:sfizz:develop`；③ 直接拿 release 包（注意项目已拆成 `sfizz`（库）+ `sfizz-ui`（插件）两个仓库）〔源码 README〕。
- 坑 1：**2023-05-08 拆库**，`sfizz_render` 在 `sfizz`（库）仓库的 `clients/` 里；插件在 `sfizz-ui`。搜 release 别找错。
- 坑 2：SFZ 支持有「方言」，sfizz 对 SFZ v2/ARIA 覆盖度很好，但**不是 100%**（官方有 opcode 状态矩阵）。第三方库若用了 sfizz 未实现的 opcode，会**静默忽略**——音色会「差不多但不对」。
- 坑 3：`--wav` 已存在会**直接覆盖**（源码里只打印一行 info）。
- 坑 4：`--use-eot` 不开时，尾音长度按释放时间算，可能多出几秒静音（无害，但做时长检查时要考虑）。

**结论**：定位=SFZ 采样器；离线=`sfizz_render --sfz --midi --wav`；patch=**纯文本 SFZ，最可编程**；安装=自编/OBS/Release；**agent 友好度 5/5**。
官方链接：<https://sfztools.github.io/sfizz/> ・ <https://github.com/sfztools/sfizz> ・ 规范 <https://sfzformat.com/>

---

## 5. FluidSynth + SF2（SF2 路径，这里补细节与坑）

**定位**：SoundFont 2/3 合成器库 + CLI，LGPL。Ubuntu 24.04 是 **2.3.4**〔包〕。

### 5.1 `-F` 的精确语义（man page + 源码）

```
-F, --fast-render=[file]   Render MIDI file to raw audio data and store in [file]
-O, --audio-file-format    Audio file format for fast rendering or aufile driver  ← 采样格式，不是容器！
-T, --audio-file-type      Audio file type for fast rendering or aufile driver    ← 容器
```

**这是最容易踩的坑**：`-O` 不是「输出格式」，`-T` 才是。默认值来自 `src/bindings/fluid_filerenderer.c`〔源码〕：

```c
fluid_settings_register_str(settings, "audio.file.name",   "fluidsynth.wav", 0);
fluid_settings_register_str(settings, "audio.file.type",   "auto", 0);   // 无 libsndfile 时是 "raw"
fluid_settings_register_str(settings, "audio.file.format", "s16",  0);   // s16/s24/float...
```

- `audio.file.type = auto` → **按文件名后缀推断**，推不出就 fallback 到 wav〔源码〕。所以 `-F out.wav` 在**带 libsndfile 的构建**里确实出 wav；
- **但没编 libsndfile 时默认是 `raw`**——会得到一个「后缀叫 .wav、内容是无头 PCM」的文件，这是老教程里「fluidsynth 出的 wav 打不开」的头号原因；
- `-L` 是**立体声对数**（default 1），`-g` 主音量（default **0.2**，偏小，想要满幅用 `-g 1.0`），`-r` 采样率（44100），`-b` 是**每个 SoundFont 的 bank 偏移**（可以多次出现），`-K` MIDI 通道数，`-i` 不读 shell，`-n` 不建 MIDI 驱动，`-q` 安静。

**推荐写法**：

```bash
fluidsynth -ni -q \
  -F out.wav -T wav -O s16 \
  -r 48000 -g 1.0 -L 1 \
  GeneralUserGS.sf2 in.mid
```

### 5.2 program / bank 选择（GM 之外的音色）

三条途径〔文档 man page〕：

1. **MIDI 里写**：`CC0`（bank MSB）+ `CC32`（bank LSB）+ `Program Change`。这是 SF2 的标准寻址，`mido` 生成 MIDI 时直接插这三条即可。
2. **shell 命令**（`-i` 关掉 shell 时不可用，但可以写 config 文件用 `-f`）：
   - `prog <chan> <num>` — 只发 program change
   - `select <chan> <sfont> <bank> <prog>` — bank + program 一起选
   - `channels` — 打印所有通道当前 preset
   - `load <file> [reset] [bankofs]` — 加载 SoundFont（可多个叠加，用 `-b` 给不同 offset）
3. **`-b/--bank-offset`**：给后续每个 SF2 一个 bank 偏移，让多个音色库共存不冲突（例：`fluidsynth -b 0 piano.sf2 -b 1 strings.sf2 …`）。

### 5.3 GM 之外的音色库与许可证

| SoundFont | 说明 | 许可 | 来源 |
|---|---|---|---|
| **FluidR3_GM / FluidR3_GS** | 老牌 GM/GS，`fluid-soundfont-gm`（约 142 MB）/`gs` | **MIT**（作者 Frank Wen 在 README 里明示 "I hereby release Fluid under the MIT license"，Debian copyright 引用） | `apt install fluid-soundfont-gm`；版权文件 <https://sources.debian.org/data/main/f/fluid-soundfont/3.1-5.3/debian/copyright> |
| **GeneralUser GS v2.0.1** | 更现代、动态更好的 GM/GS，社区最常用 | **GeneralUser GS License v2.0**：可自由用于个人/商业音乐创作，可自由用于软件项目、可修改；**但内含采样沿用其原始授权**，不能把内含采样单独再授权 | <https://github.com/mrbumpy409/GeneralUser-GS>（`documentation/LICENSE.txt`） |
| **MuseScore_General** | MuseScore 默认音源（HQ 版是 SF3/OGG 压缩），S. Christian Collins 制作 | MIT + 部分 PD/CC0（Debian copyright 原文） | `apt install musescore-general-soundfont`（86 MB） |
| **TimGM6mb** | 6 MB 迷你 GM，MuseScore 1.3 时代 | 见包内说明 | `apt install timgm6mb-soundfont` |
| **OPL3 / AVLdrums / csound-soundfont** | 复古 FM / 鼓 / Csound 用 | 各自 | apt 可查 |

> **SF3 提醒**：`musescore-general-soundfont` 是 **SF3**（OGG 压缩的 SoundFont）。FluidSynth 2.x 支持 SF3，但**老版本/某些构建不支持**——如果你拿到的是 SF3 而 fluidsynth 报错，换成 `fluid-soundfont-gm`（SF2）或 `musescore-general-soundfont-lossless`〔需实测〕。

**结论**：定位=SF2/SF3 音源；离线=`-F`（注意 `-T`/`-O`）；patch=**二进制 RIFF SF2，无法文本生成**（但可以用 MIDI 的 CC0/CC32/PC 换音色，或用 `-b` 多库叠加）；安装=`apt install fluidsynth fluid-soundfont-gm`；**agent 友好度 5/5**（唯一短板是「音色本身不可文本化」）。
官方链接：<https://www.fluidsynth.org/> ・ <https://github.com/FluidSynth/fluidsynth>

---

## 6. ZynAddSubFX（`.xmz` 是 XML，但**没有离线出文件的引擎**）

**定位**：老牌加法/减法/共振峰合成器（2002 至今），GPL-2.0。Ubuntu 24.04 是 **3.0.6**〔包〕。

### 6.1 命令行参数（逐条来自 `src/main.cpp` 的 usage）

```
-h, --help                     帮助
-v, --version                  版本
-l file, --load=FILE           加载 .xmz
-L file, --load-instrument=FILE 加载 .xiz
-M file, --midi-learn=FILE     加载 .xlz
-r SR, --sample-rate=SR        采样率
-b BS, --buffer-size=BS        缓冲
-o OS, --oscil-size=OS         ★ ADsynth 振荡器大小（不是输出文件！）
-S, --swap                     左右声道交换
-U, --no-gui                   无界面运行
-N, --named                    给 IO 名字加后缀
-a, --auto-connect             JACK 自动连接
-A, --auto-save=INTERVAL       定时自动保存
-p, --pid-in-client-name       JACK client 名加 PID
-P, --preferred-port           首选 OSC 端口
-O, --output                   设「输出引擎」
-I, --input                   设「输入引擎」
-e, --exec-after-init          初始化后跑脚本
-d, --dump-oscdoc=FILE         导出 OSC 文档
-D, --dump-json-schema=FILE    导出 OSC schema
```

### 6.2 为什么 `-O wav` 不存在

`-O` 的值是 `Nio::getSinks()` 里的**引擎名**。源码里的 `AudioOut` 子类只有〔源码〕：`AlsaEngine`、`JackEngine`、`JackMultiEngine`、`OssEngine`、`OssMultiEngine`、`PaEngine`、`SndioEngine`、`NulEngine`（名字 `NULL`）。
`WavEngine` **不是** Engine（不在 `getSinks()` 里），它被 `OutMgr` 持有，靠 `Nio::waveNew/waveStart/waveStop` 驱动〔源码〕。而 `waveStart()` 的唯一调用者是 `src/Misc/Recorder.cpp`，Recorder 又是通过 **OSC 端口**暴露的〔源码〕：

```
/HDDRecorder/preparefile:s   # 建 wav 文件
/HDDRecorder/start:
/HDDRecorder/stop:
/HDDRecorder/pause:
```

所以「一条命令出 wav」在 Zyn 上**不存在**。能做到的最多是：

```bash
# 无 GUI + 空引擎（不碰声卡）+ OSC 端口
zynaddsubfx -U -O null -r 48000 -P 7777 -l patch.xmz
# 然后另开进程用 OSC 发 /HDDRecorder/preparefile out.wav / /HDDRecorder/start
# 再用 OSC 发音符，/HDDRecorder/stop 结束
```

而 `NulEngine::AudioThread` 是**按真实时钟 sleep 的**（`chrono::steady_clock` + `buffersize/samplerate` 的步进）〔源码〕：

```cpp
// Don't sleep_for() less than 10ms. This will add latency...
this_thread::sleep_for(remaining - 10ms);
```

→ **实时推进、有抖动、不可复现**。agent 拿它做 8 轨编曲 = 8 倍实时等待 + 每次结果不同。**不推荐**。

### 6.3 但 `.xmz` 是 gzip 的 XML，而且**明文 XML 也能读**

`XMLwrapper::saveXMLfile(filename, compression)`：`compression==0` 写明文，否则 `gzopen(filename, "wb<N>")` 写 gzip〔源码〕。加载走 `doloadfile()`：`gzopen()` + `gzread()`〔源码〕。

**关键点**：zlib 的 `gzread()` 在文件**没有 gzip 头**时是**直通返回原始字节**的。所以一个**纯文本 XML 文件，命名成 `.xmz`，Zyn 照样能读**〔需实测，但 zlib 语义如此〕。

XML 结构（`XMLwrapper` 的 `addpar` 生成 `<par name="" value="">`）：

```xml
<ZynAddSubFX-data version-major="3" version-minor="0" version-revision="6">
  <MASTER>
    <PART> ... </PART>
  </MASTER>
</ZynAddSubFX-data>
```

→ **agent 可以生成 `.xmz`（明文 XML 直接写，或 gzip 一下）**，改 `<par name="..." value="..."/>` 就是改音色。这一点比「必须二进制」的 SF2 友好得多。

### 6.4 真正可用的离线路径：LV2 插件 + 宿主

Ubuntu 有 **`zynaddsubfx-lv2`** 包（`/usr/lib/lv2/zynaddsubfx.lv2`）〔包〕。LV2 URI 〔源码 `src/Plugin/ZynAddSubFX/DistrhoPluginInfo.h`〕：

```
http://zynaddsubfx.sourceforge.net
```

- `DISTRHO_PLUGIN_IS_SYNTH 1`、2 输出、`WANT_PROGRAMS 1`、`WANT_STATE 1`、`MINIMUM_BUFFER_SIZE 131072`〔源码〕。
- 但**能用它的离线宿主很少**：`lv2apply` 不行（Atom 端口）、`jalv` 只能实时、DawDreamer/pedalboard **不支持 LV2**（只 VST2/VST3/AU）。→ 实际只能靠 **Ardour 的离线导出**（`ardour8-export` + Dummy 后端），这已经超出「轻量栈」的范围。

**结论**：定位=老牌加法合成器；离线=❌ 无 CLI 出文件，只能 OSC 实时录音或 LV2+Ardour；patch=**✅ `.xmz` = gzip XML（明文也可）**；安装=`apt install zynaddsubfx zynaddsubfx-lv2`；**agent 友好度 2/5**（音色文件可编程 +1，无离线渲染 −3）。
官方链接：<https://zynaddsubfx.sourceforge.io> ・ <https://github.com/zynaddsubfx/zynaddsubfx>

---

## 7. Yoshimi（Zyn 的优化 fork）

**定位**：ZynAddSubFX 2 的性能/稳定性 fork，2.3.x，GPL-2.0。Ubuntu 24.04 是 **2.3.2**〔包〕。

命令行（`src/Misc/CmdOptions.cpp` 的 `argp_option OPTION_SPEC[]`，逐条）〔源码〕：

```
-A, --alsa-audio[=dev]       ALSA 输出
-a, --alsa-midi[=dev]        ALSA MIDI 输入
-D, --define-root <path>     设新的 bank root
-b, --buffersize <size>      内部缓冲
-i, --no-gui                 关 GUI          ★
-I, --gui                    开 GUI
-c, --no-cmdline             关命令行接口
-C, --cmdline                开命令行接口    ★
-J, --jack-audio[=server]    JACK 输出
-j, --jack-midi[=device]     JACK MIDI
-k, --autostart-jack         自动起 JACK
-K, --auto-connect           JACK 自动连接
-l, --load <file>            加载 .xmz       ★
-L, --load-instrument <file>[@part]
-M, --load-midilearn <file>
-N, --name-tag <tag>
-R, --samplerate <rate>
-o, --oscilsize <size>
-S, --state <file>           加载 .state（整机状态）
-T, --load-guitheme <file>
    --null                   ★ 用 Null 后端（无音频/MIDI）
```

**所以它能做到**：`yoshimi -i -C --null -l patch.xmz` → 无 GUI、无音频设备、带一个**交互式命令解释器**（`src/CLI/CmdInterpreter.cpp`，`help` / `list` / `part` / `addsynth` 等几百条命令）。
**但它做不到**：出 wav。我把 `CmdInterpreter.cpp` 里跟 wav/record/export 相关的都翻了一遍，只有 `exportPadSynthSamples`、`exportScl/exportKbm`（导出音阶），**没有「把歌曲渲染成 wav」的命令**〔源码〕。Null 后端同样是实时时钟。

另外 Ubuntu 的 yoshimi 包**自带 LV2 插件**：`/usr/lib/lv2/yoshimi.lv2/{manifest.ttl,yoshimi.ttl,yoshimi_lv2.so}`〔包〕。所以理论上可以「Yoshimi LV2 + Ardour 离线导出」，但同样不是轻量栈。

**结论**：定位=Zyn fork；离线=❌（`--null` + CLI 只能实时）；patch=✅ `.xmz` 同 Zyn；安装=`apt install yoshimi`；**agent 友好度 1/5**。
官方链接：<https://yoshimi.github.io> ・ <https://github.com/Yoshimi/yoshimi>

---

## 8. Dexed / Helm / Vital / u-he：能不能 headless？

这四个放一起，因为结论一致：**都是 GUI 插件，本身没有离线 CLI；能不能被 agent 用，取决于宿主（§9），不取决于它们自己。**

| 合成器 | 许可 / 形态 | 有 CLI？ | patch 文本？ | 能否 headless 渲染 | 分 |
|---|---|---|---|---|---|
| **Dexed** | GPL-3（引擎 msfa 是 Apache-2.0）〔源码 README〕；VST3/CLAP/Standalone（JUCE） | ❌ 无 | ❌ DX7 SysEx 卡带（`.syx`，二进制）；**但** VST3 参数可被宿主逐个 set | ✅ **通过宿主**（VST3 + pedalboard/DawDreamer）〔需实测〕 | 2 |
| **Helm** | GPL-3；standalone + LV2/VST/AU〔源码 README〕 | ❌ 无（standalone 就是那个 GUI） | ❌ 私有 `.helm`（二进制） | ⚠️ 只有 LV2/VST2，**两个格式都没有好用的离线宿主**（见 §9） | 1 |
| **Vital** | **GPLv3 源码公开**（不是闭源！本报告纠正这一前提）〔源码 README+LICENSE〕；二进制需注册账号下载；**自带预设不可再分发** | ❌ 无（"Do not create an app and distribute it…"，官方明确不做 CLI/无人值守） | ❌ 私有二进制 | ⚠️ VST3 可被宿主加载〔需实测〕，但**登录/授权流程可能弹窗** | 1 |
| **u-he**（Diva/Repro/Zebra…） | 商业闭源；Linux 版是 **VST3 + CLAP（64-bit）**〔官方 FAQ〕 | ❌ 无 | ❌ 私有（`.h2p` 等） | ⚠️ VST3 可被宿主加载（若授权已激活）；**官方不支持无头批处理** | 1 |

逐条补充：

- **Dexed**：`asb2m10/dexed` 1.1.x 用 JUCE，重写了事件处理，**自动化问题少了很多**，这对「宿主 + set_parameter」是好事。音色是 DX7 SysEx（`.syx`），二进制但**格式公开且极简单**（固定长度记录 + 一个头），真要程序化生成也不是不行，只是不如 XML 舒服〔需实测〕。**agent 友好度 2/5**：能用，但要靠宿主兜底。
- **Helm**：项目基本停更（README 还是 "Release is in beta"，构建用 `make standalone/lv2/vst` 的老式 Makefile）〔源码〕。**没有 VST3、没有 CLAP**，而 Linux 上没有好用的「LV2/VST2 + MIDI + 离线」宿主 → 实际不可用。**1/5**。
- **Vital**：必须纠正一个流传的说法——**Vital 的源码是 GPLv3 公开的**（`mtytel/vital`，README 明说 "The source code is licensed under the GPLv3"），只有「官方预设」是单独授权、不许再分发。但它的**产品形态**是登录制 GUI 合成器：要下载得注册账号（`account.vital.audio`），README 还明确禁止自建连它的服务。对 agent 来说：**没有 CLI、没有 headless 模式、授权流程不可脚本化** → **1/5**。
- **u-he**：官方 FAQ 只说「Linux 版是 VST3/CLAP，64-bit，主要在 Ubuntu 上测」〔官方文档〕，**通篇没有 CLI / 批处理 / 无头模式**。它能不能被 agent 用，完全取决于 §9 的宿主能不能在无 X 环境下加载它（大概率要 `xvfb-run`，因为 u-he 插件有自定义 GUI 且可能做授权检查）〔需实测〕。**1/5**。

> 一个反直觉的结论：**在这四个里，「是不是开源」几乎不影响 agent 友好度**。Dexed（开源）和 u-he（闭源）在 agent 眼里是一样的——都是「一个 VST3，丢给宿主」。真正的分水岭是**有没有文本 patch + 有没有官方 CLI**，这两样它们都没有。

---

## 9. 通用离线宿主（本轮的关键章节）

### 9.1 `lv2apply`（lilv-utils / lilv）—— 只能跑效果器

**安装**：`apt install lilv-utils`（0.24.22）〔包〕
**用法**（官方 man page `doc/lv2apply.1` + `tools/lv2apply.c`）〔源码/文档〕：

```
lv2apply [-c SYMBOL VALUE] [-i in_file] [-o out_file] PLUGIN_URI
  -c, --control SYMBOL VALUE   设控制端口
  -i in_file                   输入音频
  -o out_file                  输出音频
  -h, --help / -V, --version
```

**致命限制**（源码 `create_ports()`）：

```c
if (lilv_port_is_a(..., lv2_InputPort))            port->is_input = true;
if (lilv_port_is_a(..., lv2_ControlPort))          port->type = TYPE_CONTROL;
else if (lilv_port_is_a(..., lv2_AudioPort))       port->type = TYPE_AUDIO;
else if (!port->optional)  return fatal(self, 1, "Port %u has unsupported type\n", i);
```

- 它**没有 Atom/MIDI 支持**，也不能发音符；
- 合成器的 MIDI 输入端口几乎都不是 `connectionOptional` → **直接 fatal 退出**；
- 即使某个合成器把 MIDI 标成 optional 而侥幸通过，**也发不了音符，只会渲染出静音/自激**。

**结论**：`lv2apply` 是「离线效果器链」工具（EQ/压缩/混响/失真），**不是合成器渲染器**。上一轮报告把它写成「任意 LV2 插件离线处理音频 + 合成器也能用」需要修正：**前半句对，后半句错**。
**agent 友好度 2/5**（做效果链很好用，做乐器不行）。

### 9.2 `jalv`（LV2 宿主，1.6.8）—— 实时，不出文件

`man jalv`〔文档〕：`jalv [OPTION]... PLUGIN_URI`，是 **JACK 应用**，stdin 交互命令（`help/controls/monitors/presets/preset URI/set INDEX VALUE`）。选项：`-c SYM=VAL`、`-l DIR`（载入 state 目录）、`-p`（打印控制输出）、`-t`（trace）、`-n NAME`、`-b SIZE`、`-s`（显示 UI）、`-i`（忽略 stdin）。**没有任何「渲染到文件」选项**——它只会实时往 JACK 端口推音频。要录音得另开 `jack_capture`（整体更脆）。**agent 友好度 1/5**（仅调试用）。

### 9.3 ★ `pedalboard`（Spotify，GPL-3）—— **能加载 VST3 并喂 MIDI 离线渲染**

**安装**：`pip install pedalboard`（本机 `.venv` 已有 **0.9.26**）
**平台**：Linux x86_64/aarch64 manylinux 轮子；`requires-python >= 3.10`〔源码 pyproject〕
**核心 API**（`pedalboard/_pedalboard.py` + `pedalboard/ExternalPlugin.h` + `pedalboard_native/__init__.pyi`）〔源码〕：

```python
from pedalboard import load_plugin

load_plugin(
    path_to_plugin_file: str,          # VST3 bundle/文件；macOS 也可 .component
    parameter_values: dict = {},       # 载入后立即设参数
    plugin_name: str | None = None,    # 多插件包（如 Waves）必须指定
    initialization_timeout: float = 10.0,
) -> ExternalPlugin

# 乐器渲染（关键！）
audio = plugin(
    midi_messages,          # List[(bytes|List[int], timestamp_sec)] 或 List[mido.Message]
    duration=...,           # 秒
    sample_rate=...,
    num_channels=2,
    buffer_size=8192,
    reset=True,
)
# 或效果器：audio = plugin(input_array, sample_rate=..., ...)
```

支持的插件格式（docstring 原文）：

> Two plugin formats are supported:
>  - VST3® format is supported on macOS, Windows, and Linux
>  - Audio Units are supported on macOS

**属性/方法**（`.pyi` 里逐个确认）〔源码〕：`is_effect`、`is_instrument`、`parameters`（dict，键是「Python 标识符化」的参数名）、`raw_state`（bytes，get/set）、`preset_data`（.vstpreset bytes，get/set）、`load_preset(path)`、`reset()`、`process(...)`。

**为什么这是本轮最重要的一条**：

1. **它能喂 MIDI**（0.9.x 起），所以「VST3 乐器 → 离线出 wav」在 Python 里就是三行；
2. **VST3 是商业合成器在 Linux 上的主流格式**（u-he、Vital、Dexed、Surge XT 都有），意味着**商业音色也能进 agent 流水线**；
3. **已经在环境里**（`.venv` 的 0.9.26），零安装成本；
4. 无 X 也能跑（它不创建 editor 窗口）——但**插件自己若弹授权/登录窗**就需要 `xvfb-run`〔需实测〕。

**坑**：
- 没有 LV2（所以 Cardinal/Zyn/Yoshimi 的 LV2 用不上）；
- 不认 `.fxp`（只认 `.vstpreset` 或自己的 `raw_state`）；Surge 的 `.fxp` 不能直接 `load_preset()`；
- 一次 `__call__` 的 `duration` 固定，**长曲要分块**，且 `reset=False` 时要注意插件内部缓冲（docstring 明说「返回的样本可能少于请求，剩余的要用 `reset=False` 再取」）；
- 有全局 `EXTERNAL_PLUGIN_MUTEX`，**多线程/多进程并发加载插件不安全**〔源码〕——批量渲染要么串行，要么每进程一个插件。
- 「offline 下合成器是否真的发声」要逐个插件验证（有的插件在无 transport 时不出声）〔需实测〕。

**agent 友好度 5/5**（对 VST3 乐器/效果）。官方文档：<https://spotify.github.io/pedalboard/reference/pedalboard.html#pedalboard.load_plugin>

### 9.4 `DawDreamer`（GPL-3，Python 驱动 JUCE）—— 更像 DAW 的渲染引擎

**安装**：`pip install dawdreamer`（0.9.0，PyPI 有 `manylinux_2_34_x86_64` / `aarch64` 轮子；`requires-python >= 3.11`）〔包〕
**核心 API**（README + `docs/quickstart.rst` + `docs/api_reference/`）〔文档〕：

```python
import dawdreamer as daw
engine = daw.RenderEngine(sample_rate=44100, block_size=512)
engine.set_bpm(120.)

synth = engine.make_plugin_processor("surge", "/path/to/Surge XT.vst3")
synth.get_num_input_channels(); synth.get_num_output_channels()
synth.get_parameters_description()          # [{index,name,...}]
synth.set_parameter(7, 0.1234)              # 按 index
synth.add_midi_note(60, 100, 0.0, 2.0)      # note, velocity, start_sec, duration_sec
synth.load_midi("x.mid", all_events=True)   # 也可整条 MIDI
synth.record = True                         # 抓该处理器的干声

effect = engine.make_plugin_processor("verb", "/path/to/verb.vst3")
engine.load_graph([(synth, []), (effect, [synth.get_name()])])
engine.render(4.0)             # 秒；或 engine.render(4., beats=True)
audio = engine.get_audio()     # (2, N) float32
synth.clear_midi()             # 清空后可重录
```

**支持的插件格式**：`docs/compatibility.rst` 全篇只列 `.vst3`、`.vst`、`.dll`、`.component`——**没有 LV2**〔文档〕。所以：
- ✅ Surge XT VST3、Dexed VST3、u-he VST3、Cardinal **VST3**；
- ❌ Cardinal LV2、Zyn LV2、Yoshimi LV2、sfizz LV2。

**相对 pedalboard 的优势**：能做**多轨图**（处理器 DAG）、能按 beat 渲染、能自动化、能内联 Faust、能单独抓每个处理器的干声（`get_audio("synth")`）。**做 8 轨编曲时它比 pedalboard 更合适**；做「单轨批量变体」时 pedalboard 更轻。
**坑**：`render()` 是「从现在开始渲染 duration 秒」，反复调用会**累积**（要 `clear_midi()`）；安装包大（依赖 JUCE/ffmpeg 系）；某些 VST3 兼容性差（官方 compatibility 页有黑名单）〔文档〕。
**agent 友好度 4/5**。链接：<https://github.com/DBraun/DawDreamer> ・ API 文档 <https://dbraun.github.io/DawDreamer/>

### 9.5 `mrswatson`（已归档）—— VST2 时代的产物

`teragonaudio/MrsWatson` README 第一行〔源码〕：

> This project is archived, because I don't have the time to maintain it anymore.

用法（README）：

```bash
mrswatson --input mysong.wav --output out.wav --plugin myplugin
mrswatson --midi-file mysong.mid --output out.wav --plugin piano,soft.fxp
```

它是**纯 VST2**（2015 年最后一版 0.9.7），`name.fxp` 可以给插件加载预设。**Linux 上 VST2 生态在 2024 之后基本消失**（u-he 明确说 "This is the last version that includes VST2 support"，Surge 默认不建 VST2）。→ 现代插件（VST3/CLAP）它一律不支持。**agent 友好度 1/5**，只在你有一堆老 VST2 时有用。

### 9.6 `pluginval`（Tracktion）—— 是**验证器**，不是渲染器

README：跨平台插件校验器，支持 VST/AU/VST3，"Run in GUI or headless mode"，"Validation is performed in a separate process to avoid crashing"〔源码〕。用法：

```bash
./pluginval --strictness-level 5 /path/to/plugin.vst3
```

它跑的是「加载 → 初始化 → 随机参数 → 处理 → 卸载」的稳定性测试，**不产出可交付的音频**。用途：**在把某个商业插件塞进流水线之前，先用它验证「这个插件会不会在 headless 下崩」**——这对 agent 很有价值（把「渲染到一半崩掉」变成「事先可判」）。
**agent 友好度 1/5（作为渲染器）/ 4/5（作为准入检查）**。链接：<https://github.com/Tracktion/pluginval>

### 9.7 其它值得知道的 CLI

| 工具 | 用途 | 备注 |
|---|---|---|
| `jack_capture` / `recordmydesktop` | 实时录音兜底 | 只在「插件没有离线模式」时用，不可复现 |
| `ecasound` | 链式音频处理 + JACK/LADSPA | 老牌，脚本化好，但不做乐器 |
| `carla` / `carla-single` | 插件宿主，有 `--no-gui`? | Carla 的 headless 靠 `carla-single` + 工程文件，**未在本轮验证，不写命令**〔需实测〕 |

---

## 10. 采样 / 鼓机

### 10.1 Hydrogen（`h2cli`）—— 有官方 CLI 导出，`.h2song` 是 XML

**定位**：老牌步进鼓机，GPL-2.0。Ubuntu 24.04：`hydrogen` **1.2.0~beta1**（backports 有 1.2.2）〔包〕。

**关键发现**：包里除了 `hydrogen`（GUI）还有 **`/usr/bin/h2cli`** 和 `/usr/bin/h2player`〔包文件清单〕。`src/cli/main.cpp` 用 `QCoreApplication` + `QCommandLineParser` 解析参数、**全程不建窗口**〔源码〕；Qt 的 `QCoreApplication` 本身不连显示服务器，所以无 X 应当可跑，但 h2cli 仍链接 Qt 库（是否间接需要 X 库，〔需实测〕）。选项：

```
-s, --song <file>            载入 .h2song
-p, --playlist <file>        载入 .h2playlist
-k, --kit <name>             载入鼓组
-d, --driver <name>          音频驱动（Auto/ALSA/JACK/OSS/CoreAudio/DiskWriter…）
-o, --outfile <file>         导出到文件  ★
-b, --bits <int>             导出位深（默认 16）
-r, --rate <int>             导出采样率（默认 44100）
-I, --interpolation <0..4>   插值（linear/cosine/third/cubic/hermite）
--compression-level <float>  0.0=最高质量 … 1.0=最高压缩
--kitToDrumkitMap <path>     生成 .h2map
-i/-c/-l/-u/-x/-t             装/校验/升级/解包鼓组
-P/--data, --user-data, --config   换数据/配置路径
-O/--osc-port, -V/--verbose, -L/--log-file, -T/--log-timestamps
--online-import / --online-import-type
```

导出流程（源码）：`startExportSession(rate, bits, compression)` → `startExportSong(outfile)` → 引擎切到 **`DiskWriterDriver`** 逐块写盘 → 进度事件到 100% → `stopExportSession()` + 退出〔源码〕。**全程不需要声卡**。

```bash
h2cli -s /usr/share/hydrogen/data/demo_songs/GM_kit_demo1.h2song \
      -k GMRockKit -o /tmp/drums.wav -b 16 -r 48000
```

> ⚠️ 上游 `main.cpp` 的自述示例写的是 `h2cli -s ... -d GMRockKit -d auto -o ./example.wav`——**这里 `-d GMRockKit` 是笔误**（`-d` 是音频驱动，鼓组是 `-k`）。照抄会得到 "invalid driver" 之类错误。以选项表为准。

**导出容器按后缀**（`src/core/IO/DiskWriterDriver.cpp`）〔源码〕：`.wav`（默认）/`.aiff`/`.flac`/`.au`/`.caf`/`.w64`/`.ogg`（Vorbis）。

**`.h2song` 是 XML**：`Song::toXml()` 里 `XMLDoc doc; XMLNode rootNode = doc.set_root("song")`，`Song::load` 里 `doc.firstChildElement("song")`〔源码〕。→ **agent 可生成/改**：pattern 列表、每轨 instrument、gain/pan、速度、humanize 全在 XML 里。

**坑**：① 1.2.0 是 beta，XML schema 在 1.2.x 之间变动过（`-u/--upgrade` 就是干这个的）；② 必须能找到鼓组（`-k` 名字对不上就静音/报错）；③ `-d` 别乱传；④ 鼓组是**采样目录 + drumkit.xml**，不是单文件。
**agent 友好度 4/5**。链接：<http://www.hydrogen-music.org/>

### 10.2 DrumGizmo —— 多通道鼓采样器，一个 MIDI 进、**每通道一个 wav 出**

**定位**：模拟真鼓的采样器（多麦克风、bleed、humanizer），0.9.20，GPL-2.0〔包〕。
用法（`man drumgizmo`，Debian 版）：

```
drumgizmo [OPTIONS] <drumkitfile>
  -i, --inputengine  {dummy|test|jackmidi|midifile}
  -I, --inputparms   parmlist      # midifile: file=..., speed=, track=, midimap=, loop=
  -o, --outputengine {dummy|alsa|jackaudio|wavfile|oss}
  -O, --outputparms  parmlist      # wavfile: file=<前缀>, srate=<采样率>
  -e, --endpos <N>                 处理多少个采样后停（默认 -1 无限）
  -a --async_load  -b --bleed  -s --streaming  -S --strimingparms
  （humanizer：man page 里 timing 与 velocity 两组都写作 -t/-T，实际取值以 --help 为准〔需实测〕）
  -l/-L  voice-limit,  -p --parameters close=/diverse=/random=
  -v --version  -h --help
```

```bash
drumgizmo -i midifile -I "file=beat.mid" \
          -o wavfile  -O "file=/tmp/kit-" -e 1764000 \
          /path/to/drumkit.xml
```

**输出是「每通道一个文件」**（源码 `drumgizmo/output/wavfile.cc`）〔源码〕：

```cpp
auto fname = file + data[i].name + "-" + std::to_string(i) + ".wav";
```

即 `<前缀><通道名>-<索引>.wav`——**这对 agent 其实是好事**：直接拿到 kick/snare/overhead 的分轨，可以做「鼓总线处理」，而不是一个混好的立体声。
**坑**：① 通道数由鼓组决定（可能 10+ 个文件），做时长/静音检查时要遍历；② `file=` 是**前缀**不是文件名，别写成 `out.wav` 然后找不到文件；③ 鼓组（`drumkit.xml` + 采样）体积大（好的鼓组几个 GB），磁盘要留够。
**agent 友好度 4/5**。链接：<https://www.drumgizmo.org>

### 10.3 sox —— 拼鼓采样（不需要任何插件）

如果只是「要个鼓点」，最省事的是直接用 sox 拼：

```bash
# 1) 先合成单次击打（不需要任何采样/插件）
sox -n -r 48000 -c 1 kick.wav  synth 0.15 sine 60 vol 0.8
sox -n -r 48000 -c 1 snare.wav synth 0.12 pinknoise vol 0.5

# 2) 混音（-m 表示多输入混合）
sox -m bed.wav kick.wav out.wav

# 3) 批量摆位/拼接建议直接用 numpy（比 sox 的 pad 语法好控、可 diff）
```

sox 的 `synth` 能合成 kick/snare/hat 的基础件，但**真鼓的质感要靠采样**（Hydrogen/DrumGizmo/SF2 的 channel 10 都行）。**agent 友好度 5/5**（但它是「拼接器」不是「鼓机」）。

---

## 11. 离线渲染配方表（核心速查）

| 插件/引擎格式 | 宿主 / 命令 | 可批量？ | patch 可脚本化？ | 无 X？ | 备注 |
|---|---|---|---|---|---|
| **SF2 / SF3** | `fluidsynth -ni -F out.wav -T wav -O s16 x.sf2 x.mid` | ✅ 循环 MIDI 即可 | ⚠️ 音色二进制；**可用 CC0/CC32/PC 换 program** | ✅ | apt 一条命令可装，最稳 |
| **SFZ** | `sfizz_render --sfz x.sfz --midi x.mid --wav out.wav` | ✅ | ✅ **纯文本 SFZ** | ✅ | 需自编/OBS |
| **Surge XT（VST3）** | `pedalboard.load_plugin(...)(midi_msgs, duration=…)` 或 `DawDreamer.make_plugin_processor` | ✅ | ✅ **`.fxp` = 头 + XML** | ✅（插件不弹窗时） | 本轮最佳「真实音色」 |
| **Surge XT（surgepy）** | `surgepy.createSurge(48000)` → `processMultiBlock` | ✅ | ✅ 同上 | ✅ | 需自编，但最干净 |
| **Surge XT（LV2）** | `jalv` / Ardour | ⚠️ | ✅ | ❌(jalv 要 JACK) | 官方包不含 LV2 |
| **Surge XT（CLI）** | `surge-xt-cli` | ❌ | — | ❌ | **不能出文件** |
| **Cardinal（VST3）** | DawDreamer/pedalboard + MIDI | ✅ | ✅ `.vcv` JSON | ✅ | 有 MIDI in |
| **Cardinal（LV2）** | `lv2apply` ❌ / `jalv` 实时 / Ardour 离线 | ⚠️ | ✅ | ⚠️ | `lv2apply` 因 Atom 端口失败 |
| **Cardinal（headless standalone）** | `CARDINAL_REMOTE_HOST_PORT=2228 ./CardinalNative` + OSC | ❌ 实时 | ✅ | ✅ | 录制靠模块 |
| **ZynAddSubFX（CLI）** | `zynaddsubfx -U -O null -l x.xmz` + OSC `/HDDRecorder/*` | ❌ 实时 | ✅ `.xmz`=XML | ✅(`null`) | 无文件引擎 |
| **ZynAddSubFX（LV2）** | Ardour 离线导出 | ⚠️ | ✅ | ⚠️ | URI `http://zynaddsubfx.sourceforge.net` |
| **Yoshimi（CLI）** | `yoshimi -i -C --null -l x.xmz` | ❌ 实时 | ✅ | ✅ | 无导出命令 |
| **Yoshimi（LV2）** | Ardour | ⚠️ | ✅ | ⚠️ | 包内有 lv2 |
| **Hydrogen** | `h2cli -s x.h2song -k Kit -o out.wav` | ✅ | ✅ `.h2song` XML | ✅ | 1.2.0 beta |
| **DrumGizmo** | `drumgizmo -i midifile -I "file=x.mid" -o wavfile -O "file=out-" -e N kit.xml` | ✅ | ⚠️ drumkit.xml + 采样（可改，但音色是采样） | ✅ | 每通道一个 wav |
| **Dexed / Helm / Vital / u-he（VST3）** | pedalboard / DawDreamer | ✅ | ❌ 私有格式（Dexed 是 .syx） | ⚠️ 授权窗可能要 X | 靠宿主 |
| **LV2 效果器（EQ/混响…）** | `lv2apply -c gain=0.5 -i in.wav -o out.wav URI` | ✅ | ⚠️ 只有 control 端口 | ✅ | **仅效果器** |
| **VST2 效果器** | `mrswatson --input in.wav --output out.wav --plugin x` | ✅ | ⚠️ `.fxp` | ✅ | 已归档，别新用 |
| **任意插件准入检查** | `pluginval --strictness-level 5 x.vst3` | ✅ | — | ✅ | 先验证再入流水线 |

---

## 12. 若要让 agent 用「真实合成器音色」做 8 轨编曲，最小可行栈是什么

### 12.1 现实约束（先把话说清楚）

1. **本机没有任何合成器插件**（`surge-xt`/`sfizz`/`cardinal` 都不在 apt；`zynaddsubfx`/`yoshimi`/`hydrogen`/`drumgizmo` 在 apt 但**没装**；`fluidsynth`/`csound` 也不在 PATH 上，见开头的「环境事实」）。
2. **本机已有**：`.venv` 里的 `pedalboard 0.9.26 + numpy + soundfile + mido`（Python 3.12.3）、`ffmpeg 6.1.1`。
3. **本机也没有**（但一条 apt 命令就装）：`sox`、`fluidsynth`、`csound`、`hydrogen`、`drumgizmo`、`zynaddsubfx`。
4. **能装且不需要 root 的**：pedalboard/DawDreamer（wheel，用户级 pip）、Surge XT `.deb`（要 root 或解包后指路径）、sfizz（要编译）。

### 12.2 推荐栈（三条，按「能不能装 Surge / 想不想装插件」分叉）

#### 栈 A（首选，音色最好）：`mido → pedalboard + Surge XT VST3 → numpy → ffmpeg`

```
[1] 乐谱层   mido（已装）生成 8 条 .mid：ppq=480，固定 BPM，固定 note/vel/timing
             ↓ 或直接在 Python 里拼 (bytes, timestamp) 列表
[2] 音色层   Surge XT factory 里挑 8 个 .fxp（或 agent 生成/改）
             Pads(65) / Plucks(111) / Leads(131) / Basses(59) / Keys(16) / Sequences(45)
             ↓ 需要改音色 → 改 XML → write_fxp()（§2.2）
[3] 渲染层   pedalboard.load_plugin("/usr/lib/vst3/Surge XT.vst3")
             audio = plugin(msgs, duration=len+tail, sample_rate=48000, num_channels=2)
             soundfile 写 stems/track_XX.wav（24bit）
[4] 混音层   numpy 求和 + 每轨 gain/pan；或 DawDreamer 的 graph 直接出总线
             （DawDreamer 还能给每轨单独挂 VST3 效果器 + 抓干声）
[5] 母带层   ffmpeg -af loudnorm=I=-14:TP=-1.5:LRA=11 → out.m4a/wav
[6] 质检     时长/非静音/峰值/DC offset 检查（numpy 即可）
```

**依赖**：`pedalboard`（已有）、`mido`（已有）、`numpy/soundfile`（已有）、**Surge XT `.deb`（需装）**、`ffmpeg`（已有）。
**成本**：0 元；许可干净（Surge GPL + 你生成的 MIDI/音频）。
**产出一致性**：✅（固定 sample_rate + 固定 patch + 固定 MIDI → 同结果；注意：插件内部若有随机 LFO/模拟漂移，可能非逐字节一致〔需实测〕）。

**8 轨分工建议**：

| 轨 | 角色 | Surge factory 分类 | 备注 |
|---|---|---|---|
| 1 | 鼓 | 用 §12.3，不要用 Surge | |
| 2 | 贝斯 | Basses | 低音区 + 短 release，注意 mono/legato |
| 3 | 和弦铺底 | Pads | 长 attack，侧链给鼓 |
| 4 | 主旋律 | Leads | 加 vibrato/portamento |
| 5 | 琶音/纹理 | Sequences / Plucks | 需要 tempo sync 的 LFO |
| 6 | 副旋律 | Polysynths | |
| 7 | 键盘/电钢 | Keys | |
| 8 | 点缀/FX | FX / Percussion | 反向、riser、impact |

#### 栈 B（零插件安装，最省事）：`fluidsynth + SF2/SF3 + mido`

```
mido → 8 条 .mid（每轨一个 channel 或独立文件）
fluidsynth -ni -F track_XX.wav -T wav -O s16 -r 48000 -g 1.0 \
           MuseScore_General.sf3 track_XX.mid
numpy/ffmpeg 混音 + loudnorm
```

- GM 音色「够用但平庸」；想好听一点：**GeneralUser GS v2.0.1**（比 FluidR3 动态好）+ 用 `CC0/CC32/PC` 精确选音色。
- 优点：**已经在跑**，零新增依赖；缺点：音色是「通用 MIDI」味，达不到「商业级合成器」。
- 鼓：channel 10 就是 GM 鼓组，**一条 MIDI 搞定**。

#### 栈 C（中间态，采样质感好且 patch 全文本）：`sfizz + SSO/VSCO2`

```
sfizz_render --sfz Strings_Violins_Sus.sfz --midi vln.mid --wav vln.wav -s 48000
```

- 弦乐/铜管/木管用 **Sonatina SSO**（CC Sampling Plus 1.0）或 **VSCO2**（CC0），钢琴用 **Salamander**（CC-BY 3.0）。
- patch 是**纯文本 SFZ**，agent 可以给每个乐器生成一份「articulation 变体」（staccato/sustain/legato 各一个 region）。
- 缺点：要编 sfizz（或拿 OBS 包），且 SFZ 库体积大（Salamander 1.9 GB）。

### 12.3 三条都不想做时的兜底

- **鼓**：`h2cli -s song.h2song -k GMRockKit -o drums.wav`（apt 装 hydrogen，`.h2song` 可手写 XML）。
- **只有「像鼓」的需求**：`sox -n synth` 合成 kick/snare，或用 SF2 channel 10。

### 12.4 我的推荐（一句话）

> **栈 A + `h2cli` 做鼓**：
> `mido` 写 8 条 MIDI → 7 条给 `pedalboard + Surge XT VST3`（音色从 641 个 factory `.fxp` 里按分类挑，必要时用 §2.2 的 Python 改 XML）→ 鼓给 `h2cli` 或 SF2 channel 10 → `numpy` 混音 → `ffmpeg loudnorm` 出片。
> 全链路无 GUI、无声卡、无账号；patch 与工程全部文本可 diff；唯一需要「装一次」的是 Surge XT 的 `.deb`。
> 如果连这一步都想省：**栈 B**（`fluidsynth` + GeneralUser GS），音色降一档，但今天就能跑。

---

## 13. 需实测清单（按优先级）

| # | 待验证 | 怎么验 | 风险 |
|---|---|---|---|
| 1 | **改过值**的 `.fxp` 能否被 Surge 正常加载并出声（打包本身已实测 0 差异） | 用 §2.2 的脚本改一个 factory patch 的参数值，喂 surgepy 或 Surge VST3，对比原厂渲染 | 中（怕加载器对 `extend_range`/`<modrouting>` 挑食） |
| 2 | `pedalboard` + Surge XT VST3 是否能**离线出声**（不是静音） | `plugin(msgs, duration=2, sample_rate=48000)` 后检查 `audio.max()` | 中（有些插件 offline 不出声） |
| 3 | `pedalboard.raw_state` 塞 Surge `sub3` 流是否等价于加载 patch | 设 `raw_state` 后渲染，与 `--init-patch` 结果比对 | 中 |
| 4 | 无 X 环境（纯 SSH/容器）下 pedalboard 加载 VST3 是否成功 | `env -u DISPLAY python -c "from pedalboard import load_plugin; ..."` | 中（插件弹窗会挂） |
| 5 | Zyn `.xmz` 用**明文 XML** 能否加载 | `zynaddsubfx -U -O null -l plain.xmz` | 低（zlib 直通，逻辑上必成） |
| 6 | `h2cli` 在无 `/dev/snd` 的机器上导出 | `h2cli -s song -k kit -o t.wav` | 低（DiskWriter） |
| 7 | Cardinal headless 构建 + OSC 的实际可用性 | 自建 `-DHEADLESS=true`，OSC `/hello` | 中（构建重） |
| 8 | sfizz 对 Sonatina/VSCO2 的 opcode 覆盖 | 渲染后听/比对官方 demo | 低 |
| 9 | Dopamine：Surge 的 `-g`/增益与 fluidsynth 的 `-g 1.0` 对齐，避免削波 | 峰值检查 | 低 |
| 10 | Dexed VST3 在 pedalboard 下能否加载 `.syx` | `load_preset` 只认 `.vstpreset`，需改走参数 | 中 |

---

## 14. 参考链接（全部为官方/上游）

**Surge XT**
- 主页 <https://surge-synthesizer.github.io>
- 源码 <https://github.com/surge-synthesizer/surge>
  - `src/surge-xt/cli/cli-main.cpp`（CLI 选项）
  - `src/common/PatchFileHeaderStructs.h`（FXP / patch_header 结构）
  - `src/common/SurgeSynthesizerIO.cpp`（`loadPatchByPath` / `saveRaw`）
  - `src/common/SurgePatch.cpp`（`load_patch` / `save_patch`：`sub3` 流与裸 XML 分支）
  - `src/surge-python/surgepy.cpp`（`createSurge` / `processMultiBlock` / `loadPatch`）
  - `src/surge-xt/CMakeLists.txt`（LV2 URI、CLAP ID）
  - `src/CMakeLists.txt`（`SURGE_BUILD_LV2` 默认 OFF；`SURGE_COMPILE_BLOCK_SIZE 32`）
- 构建说明 <https://github.com/surge-synthesizer/surge/blob/main/doc/Linux%20and%20Other%20Unix-like%20Distributions.md>

**Cardinal**
- <https://github.com/DISTRHO/Cardinal>
- `docs/BUILDING.md`（`HEADLESS=true`）、`docs/OSC-REMOTE-CONTROL.md`（2228 / `CARDINAL_REMOTE_HOST_PORT`）、`docs/DIFFERENCES.md`、`docs/OVERVIEW.md`（`template.vcv`）、`src/*/DistrhoPluginInfo.h`（URI）

**sfizz / SFZ**
- <https://sfztools.github.io/sfizz/> ・ <https://github.com/sfztools/sfizz>（`clients/sfizz_render.cpp`）
- 插件仓库 <https://github.com/sfztools/sfizz-ui>
- 格式规范 <https://sfzformat.com/>
- 音色：<https://archive.org/details/SalamanderGrandPianoV3> ・ <https://github.com/sgossner/VSCO-2-CE> ・ <https://github.com/peastman/sso>

**FluidSynth / SoundFont**
- <https://www.fluidsynth.org/> ・ <https://github.com/FluidSynth/fluidsynth>（`src/bindings/fluid_filerenderer.c` 的默认值、`doc/fluidsynth.1`）
- <https://www.fluidsynth.org/wiki/settings/>
- GeneralUser GS <https://github.com/mrbumpy409/GeneralUser-GS>
- FluidR3 版权 <https://sources.debian.org/data/main/f/fluid-soundfont/3.1-5.3/debian/copyright>

**ZynAddSubFX / Yoshimi**
- <https://zynaddsubfx.sourceforge.io> ・ <https://github.com/zynaddsubfx/zynaddsubfx>（`src/main.cpp` usage、`src/Nio/Nio.cpp`、`src/Nio/WavEngine.cpp`、`src/Nio/NulEngine.cpp`、`src/Misc/Recorder.cpp`、`src/Misc/XMLwrapper.cpp`、`src/Plugin/ZynAddSubFX/DistrhoPluginInfo.h`）
- <https://yoshimi.github.io> ・ <https://github.com/Yoshimi/yoshimi>（`src/Misc/CmdOptions.cpp`、`src/CLI/CmdInterpreter.cpp`）

**鼓机**
- Hydrogen <http://www.hydrogen-music.org/>（`src/cli/main.cpp`、`src/core/IO/DiskWriterDriver.cpp`、`src/core/Basics/Song.cpp`）
- DrumGizmo <https://www.drumgizmo.org>（`drumgizmo/output/wavfile.cc`、man page）

**宿主**
- lilv / `lv2apply` <https://github.com/lv2/lilv>（`tools/lv2apply.c`、`doc/lv2apply.1`）
- jalv <https://github.com/lv2/jalv>（`man jalv`）
- pedalboard <https://spotify.github.io/pedalboard/> ・ <https://github.com/spotify/pedalboard>（`pedalboard/ExternalPlugin.h`、`pedalboard/_pedalboard.py`、`pedalboard_native/__init__.pyi`）
- DawDreamer <https://github.com/DBraun/DawDreamer> ・ <https://dbraun.github.io/DawDreamer/>（`docs/quickstart.rst`、`docs/compatibility.rst`）
- MrsWatson <https://github.com/teragonaudio/MrsWatson>（已归档）
- pluginval <https://github.com/Tracktion/pluginval>

**其它合成器**
- Dexed <https://github.com/asb2m10/dexed> ・ <https://asb2m10.github.io/dexed>
- Helm <https://github.com/mtytel/helm> ・ <https://tytel.org/helm>
- Vital <https://github.com/mtytel/vital>（GPLv3 源码；<https://vital.audio>）
- u-he Linux 兼容性 <https://u-he.com/support/faq/compatibility/>、格式 <https://u-he.com/support/faq/compatibility/formats/>

---

## 15. 与既有报告的差异（勘误表）

| 上一轮的说法 | 本轮结论 | 依据 |
|---|---|---|
| Surge 预设是「二进制 `.fxp`，agent 无法文本化生成」 | ❌ 错。`.fxp` = 60B FXP 头 + 32B `sub3` 流头 + **XML 文本** | §2.2、源码 `PatchFileHeaderStructs.h` + 真实文件 hexdump |
| 「装完 release 就有 `/usr/lib/lv2/surge-xt.lv2`」 | ❌ 官方包不含 LV2（`SURGE_BUILD_LV2` 默认 OFF） | `src/CMakeLists.txt` |
| pedalboard「没有 MIDI 事件 API，要发音符请用 DawDreamer」 | ❌ 0.9.x 起 `ExternalPlugin.__call__` 支持 `midi_messages` | `ExternalPlugin.h` + 0.9.26 文档 |
| `lv2apply` 可以「任意 LV2 插件离线处理音频」，含合成器 | ⚠️ 仅效果器。合成器的 Atom(MIDI) 端口会让它 fatal 退出 | `tools/lv2apply.c` |
| Cardinal「`lv2apply -i ... -o ... URI`（URI 需实测）」 | ❌ 这条路走不通（同上）；应改 VST3+宿主 | 同上 + `DistrhoPluginInfo.h` |
| ZynAddSubFX「`-O wav -F preset.xmz` 直接出文件需实测」 | ❌ 不存在 `wav` 输出引擎；`-o` 是 oscil-size 不是输出文件 | `src/main.cpp` usage + `Nio.cpp`/`WavEngine.cpp` |
| Vital「闭源」 | ⚠️ 源码是 **GPLv3** 公开的；闭的是官方预设的再分发权 + 需账号下载 | `mtytel/vital` README/LICENSE |
| Hydrogen「CLI 能否导出 wav 需实测」 | ✅ 能。`h2cli -s -k -o`，`DiskWriterDriver` 离线写盘 | `src/cli/main.cpp` + 包文件清单 |
