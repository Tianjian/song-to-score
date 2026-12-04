# 合唱转录谱（自动生成）

> 由音频分析流水线生成的**完整谱面**：S/A/T/B 四声部 + 钢琴缩编 + 歌词 + 段落排练记号。
> 17 页 A4，71 小节，F 调，4/4，♩=58.5。

| 文件 | 说明 |
|---|---|
| [`choir_score.pdf`](choir_score.pdf) | **完整谱面**（MuseScore 4.7.8 排版，17 页 A4） |
| [`choir_score.musicxml`](choir_score.musicxml) | 可编辑源文件（MuseScore / Sibelius / Dorico / Finale 均可打开） |
| [`choir_score.mid`](choir_score.mid) | 试听用 MIDI（6 轨：SATB + 钢琴左右手） |
| `page-01/04/09.png` | 页面预览 |

## 谱面包含什么

- **4 个声部**：Soprano / Alto / Tenor（8vb 高音谱）/ Bass，各带歌词
- **钢琴**：左右手大谱表（缩编自四声部和声；第 1–4 小节用音频里提取的前奏旋律填充）
- **段落记号**：Verse 1 / Pre-Chorus / Chorus / Verse 2 / … 按 DTW 对齐的段落起始小节插入
- **调号/拍号/速度**：1 个降号（F）、4/4、♩=58.5（谱面原版标 ♩=60）
- **谱面约束**：第 1–4 小节声部休止（只有钢琴）、第 5–8 小节只有 T/B —— 来自公开谱第 1 页的已知结构

## 它是怎么生成的

```
demucs 分离 → 合唱人声
  → choir_parts.py（多音高显著性 → SATB 归属）→ part_S/A/T/B.mid
  → align_versions.py（DTW 把单人版歌词时间轴迁移过来）→ lyrics.json
  → make_score.py（量化 16 分 → 单声部化 → 套谱面约束 → 分配歌词 → 钢琴缩编）
  → MusicXML
  → MuseScore 4.7.8 无头排版（AppImage 解包，无需 root）→ PDF
```

复现：

```bash
cd demo
python make_score.py --work work/choir --out work/choir/score \
  --bpm 58.5 --t0 3.2 --bars 71 --constrain-first-page --snap-scale F:maj
# 去掉冗余升降号后交给 MuseScore
python - <<'PY'
import re; p="work/choir/score/choir_score.musicxml"; s=open(p).read()
s=re.sub(r"<accidental>[^<]*</accidental>","",s); open(p,"w").write(s)
PY
QT_QPA_PLATFORM=offscreen tools/squashfs-root/AppRun \
  -o work/choir/score/choir_score.pdf work/choir/score/choir_score.musicxml
```

## 与真实谱面的差距（必须知道）

| 项 | 本谱 | 公开的 SATB 谱（mymusic5） |
|---|---|---|
| 调/拍/速度 | F / 4/4 / 58.5 | F / 4/4 / 60 ✅ |
| 小节数 | 71 | 70 ✅ |
| 前 4 小节 | 声部休止 + 钢琴前奏 | 声部休止 + 钢琴/小提琴 ✅ |
| 第 5 小节 | T/B 先入 ✅ | T/B 先入 ✅ |
| 具体音高 | **音频估计**，四部重叠处有谐波误判 | 人工制谱，精确 |
| 钢琴 | 和声缩编（非原伴奏） | 原伴奏（含小提琴声部） |
| 歌词 | 行级时间对齐，音节按音符数分配 | 逐音节对齐 |

**结论**：这是一份**结构可信、音高需校对**的转录谱。适合用来：
1. 快速得到可编辑的 MusicXML 底稿；
2. 对照真实谱面做差异定位；
3. 作为「符号引导转录」的起点——把真实谱面的音高作为约束再跑一遍，精度会显著提升。

## 已知问题

1. 谱面仍有少量冗余升降号（音频转录的拼写痕迹），不影响阅读。
2. 钢琴是**缩编**，不是原伴奏；原伴奏里有独立小提琴声部，本谱未包含。
3. 歌词按「一行内的音符数」分配音节，遇到一字多音/多字一音会不齐（T/B 与 S/A 的行内分配也可能不同）。
4. 末 3 小节为补齐小节数的空白。
