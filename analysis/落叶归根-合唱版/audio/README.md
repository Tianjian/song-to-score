# 合成音频：合唱 + 钢琴

由 [`score/choir_score.musicxml`](../score/choir_score.musicxml) 渲染，源文件是音频分析的转录谱。

| 文件 | 内容 | 时长 | 说明 |
|---|---|---|---|
| [`choir_piano.mp3`](choir_piano.mp3) | **合唱 + 钢琴混音** | 5:32 | −14 LUFS 母带，256 kbps |
| [`choir_piano.wav`](choir_piano.wav) | 同上（无损） | 5:32 | 48 kHz / 24-bit，−13.5 LUFS / TP −1.5 dB |
| [`choir.mp3`](choir.mp3) | 合唱分轨 | 5:32 | SATB 四声部 → Choir Aahs |
| [`piano.mp3`](piano.mp3) | 钢琴分轨 | 5:32 | 缩编伴奏 |
| [`wave.png`](wave.png) | 波形图 | — | 前 16 s 只有钢琴（声部休止） |

## 怎么出的声

```
MusicXML（+ 同名 MIDI）
  → score_to_audio.py：按轨生成 3 个变体 MIDI（full / choir / piano），
    给 SATB 分配 Choir Aahs(GM 53)、钢琴分配 Acoustic Grand(GM 1)，
    并继承原曲 tempo（否则会按 120 BPM 播成 145 s）
  → MuseScore 4.7.8 无头渲染（MS Basic 音源）
  → ffmpeg 混音（合唱 0 dB + 钢琴 −3 dB）+ loudnorm −14 LUFS
```

复现：

```bash
cd demo
./score_to_audio.sh ../analysis/落叶归根-合唱版/score/choir_score.musicxml \
  ../analysis/落叶归根-合唱版/audio
```

## 想要"唱出歌词"怎么办

当前是 MuseScore 的合唱 "aah" 音色，**不带歌词**。要 AI 演唱，把 MusicXML 导入：

| 工具 | 类型 | 中文 | 成本 |
|---|---|---|---|
| **ACE Studio** | SaaS | ✅ | 订阅 |
| **Synthesizer V Studio Pro** | 商业本地 | ✅ | $89 起 |
| **DiffSinger / OpenUtau** | 开源本地 | ✅ | 免费（需配模型） |
| Suno / ElevenLabs Music | 生成式 | ✅ | 按次，但不跟谱面 |

混合流程：AI 歌手唱合唱声部（导出干声）→ 本地音源出钢琴 → 统一混音/母带。
