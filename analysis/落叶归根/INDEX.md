# 成果文件索引：《落叶归根》分析

> 一次完整的多轨分离 + 段落识别 + 歌词对齐 + 配器分析。
> 全部离线完成（demucs + faster-whisper + librosa，CPU），无云端 API。

## 一眼看完

| 文件 | 大小 | 说明 |
|---|---|---|
| [`report.md`](report.md) | 7.5 KB | **主报告**：素材诊断、分轨结果、10 段结构、配器解读、复现命令 |
| [`arrangement.png`](arrangement.png) | 50 KB | **配器地图**：小节 × 音轨电平热图，标出段落边界 |
| [`spectrogram.png`](spectrogram.png) | 382 KB | 源音频频谱（解释为什么鼓/贝斯分不出来） |
| [`lyrics.lrc`](lyrics.lrc) | 1.7 KB | **48 行歌词时间轴**，标准 LRC，可直接拖进播放器 |
| [`lyrics.json`](lyrics.json) | 19 KB | 逐行 `start/end/section/whisper 原文`，供程序消费 |
| [`sections.json`](sections.json) | 7.4 KB | 10 个结构块 + 每段各音轨相对电平 + 和弦 |
| [`manifest.json`](manifest.json) | — | 全部文件的尺寸、时长、sha256（校验用） |
| `preview/stems_demo.mp3` | 769 KB | **试听样带**：同一段副歌的 4 条分轨顺序播放 |
| `stems/*.flac` | 68 MB | 4 轨分离结果（vocals / other / drums / bass） |
| `stems6/*.flac` | 24 MB | 6 轨模型额外给出的 piano / guitar |

## 试听顺序（preview/stems_demo.mp3，共 32 s）

同一段副歌（84–92 s）依次播放，**每段已单独归一化到 −18 LUFS，不代表真实比例**：

| 时间 | 内容 | 听感 |
|---|---|---|
| 0:00–0:08 | 人声 | 干净、可用 |
| 0:08–0:16 | 伴奏（钢琴+弦乐） | 干净、可用 |
| 0:16–0:24 | 鼓 | 稀薄/断续（源里几乎没有瞬态） |
| 0:24–0:32 | 贝斯 | 稀薄（源里几乎没有低频） |

## 数据结构（给程序用）

```jsonc
// sections.json
{
  "duration": 314.01, "bar_dur": 3.749, "bpm": 64.025, "key": "G#",
  "stems": ["vocals","drums","bass","other"],
  "sections": [{
    "index": 0, "name": "Verse 1",
    "start": 39.63, "end": 69.1, "vocal_end": 69.1,
    "bars": 7.86, "bars_vocal": 7.86,
    "levels": {"vocals": -2.3, "drums": -29.4, "bass": -32.2, "other": -5.4},
    "chords": ["Fm7","G#","Fm","A#m7"],
    "lyrics": ["举头望无尽灰云", "..."]
  }]
}
```

```jsonc
// lyrics.json（节选）
{"section": "Verse 1", "text": "举头望无尽灰云",
 "start": 39.63, "end": 42.39,
 "whisper": "巨頭望無盡迴韻", "similarity": 0.42}
```

## 复现

```bash
cd demo
python -m demucs -n htdemucs -j 4 -o work/roots/sep work/roots/song.wav
python transcribe_vocals.py work/roots/sep/htdemucs/song/vocals.wav --out work/roots/whisper.json
python align_lyrics.py work/roots/lyrics.txt work/roots/whisper.json \
  --out work/roots/lyrics.json --lrc work/roots/lyrics.lrc
python analyze_structure.py work/roots/instrumental.wav --json work/roots/structure.json --bpm-div 2
python analyze_song.py --work work/roots --stems work/roots/sep/htdemucs/song
```

## 已知限制

- 源为窄带现场录音（8 kHz 以上能量 0.09%），**drums/bass 两轨不可用**，仅作编配密度指示。
- 和弦为 chroma 模板匹配，只看走向；精确和弦需 chord-extractor / madmom。
- 速度按半速记谱 64 BPM（原始检测 129.2），小节 3.75 s。


---

> **关于音频文件**：`stems/*.flac` 与部分音频未纳入 git（体积原因），
> 可用 `demo/remix_pipeline.sh` 或 `make separate` 重新生成；表格与 JSON 结果均已入库。
