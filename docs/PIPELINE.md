# 流水线：从 mp4 到合唱谱与 AI 人声

> 每一步都对应仓库里的一个脚本，可以单独跑。整体假设：Ubuntu 24.04、无 root、CPU 8 核。
> 完整工具说明与踩坑见 [`../toolchain.md`](../toolchain.md)。

## 0. 环境

```bash
# 两个 Python 环境（分离/分析 vs 混音渲染）
python3 -m venv .venv       && .venv/bin/pip install mido numpy soundfile pedalboard
python3 -m venv .venv-audio && .venv-audio/bin/pip install torch --index-url https://download.pytorch.org/whl/cpu
.venv-audio/bin/pip install demucs librosa faster-whisper music21 soundfile pedalboard
# 或者：bash demo/setup_audio_env.sh

# 无 root 的音频工具（sox/fluidsynth/SF2/csound）
bash demo/setup_localroot.sh

# MuseScore（排版/出声）：官方 AppImage 解包
demo/tools/MuseScore.AppImage --appimage-extract
```

## 1. 提取音频

```bash
ffmpeg -i 输入.mp4 -map 0:a:0 -vn -c:a libmp3lame -q:a 2 输出.mp3
# 或：demo/mp4_to_mp3.sh -o out/ 输入.mp4
```

## 2. 分离

```bash
cd demo
python -m demucs -n htdemucs -j 4 -o work/roots/sep work/roots/song.wav
# 输出 work/roots/sep/htdemucs/song/{vocals,drums,bass,other}.wav
```

## 3. 结构 / 段落 / 和弦

```bash
python analyze_structure.py work/roots/instrumental.wav --json work/roots/structure.json --bpm-div 2
python analyze_song.py --work work/roots --stems work/roots/sep/htdemucs/song
```

## 4. 歌词

```bash
# 单版本（ASR + 官方歌词文本）
python transcribe_vocals.py work/roots/sep/htdemucs/song/vocals.wav --out work/roots/whisper.json
python align_lyrics.py work/roots/lyrics.txt work/roots/whisper.json --out work/roots/lyrics.json --lrc work/roots/lyrics.lrc

# 复音/合唱（用另一版本做 DTW 迁移，不跑 ASR）
python align_versions.py work/roots/song.wav work/choir/song.wav work/roots/lyrics.json \
  --out work/choir/lyrics.json --lrc work/choir/lyrics.lrc
```

## 5. 声部转录（合唱）

```bash
python choir_parts.py work/choir/sep/htdemucs/song/vocals.wav --out work/choir/parts --bpm 58.5 --max-peaks 4
```

## 5a. 强制对齐（MFA，拿逐字时间）

```bash
python make_mfa_corpus.py ../cases/01-solo-recording/stems/vocals.flac \
  ../cases/01-solo-recording/lyrics.json --out work/mfa/corpus
export MFA_ROOT_DIR=$PWD/tools/mfa-root
PATH=$PWD/tools/mfa-env/bin:$PATH mfa align work/mfa/corpus \
  $MFA_ROOT_DIR/pretrained_models/dictionary/mandarin_mfa.dict \
  $MFA_ROOT_DIR/pretrained_models/acoustic/mandarin_mfa.zip \
  work/mfa/out --clean --single_speaker
python mfa_to_syllables.py work/mfa/out work/mfa/corpus ../cases/01-solo-recording/lyrics.json \
  --out work/mfa/syllables.json
python attach_syllables.py work/melody_solo.json work/mfa/syllables.json --out work/melody_solo_lyrics.json
```

## 5c. 用歌词原文补齐（保证每个声部每句完整）

```bash
python complete_lyrics.py work/mfa/syllables.json work/version_map.json \
  ../cases/02-choir-performance/lyrics.json work/melody_choir.json \
  --structure work/choir/structure.json --out work/melody_complete.json
python harmonize.py work/melody_complete.json work/choir/structure.json work/activity.json \
  --out work/satb_notes.json --midi-dir work/harmonized/parts --bpm 58.5   # --full 默认开
python satb_score.py work/satb_notes.json work/choir/structure.json \
  ../cases/02-choir-performance/lyrics.json --out work/harmonized2/score.musicxml --bpm 58.5 --bars 71
```

## 5b. 乐理推断（复音素材推荐）

复音/合唱直接做多音高转录不可靠（声部重叠 + 谐波泄漏）。改用「单声部参考 + 声部存在性 + 乐理生成」：

```bash
# 1) 单声部参考版本提取旋律（独唱版最可靠）
python extract_melody.py ../cases/01-solo-recording/stems/vocals.flac --out work/melody_solo.json

# 2) 两版音频 DTW 映射（输出可复用的时间映射表，含移调估计）
python version_map.py work/mix_solo.wav work/mix_choir.wav --out work/version_map.json

# 3) 旋律搬到目标版时间轴（自动按 DTW 移调；只保留歌词窗内的音）
python map_melody.py work/melody_solo.json work/version_map.json   --ref-lyrics ../cases/01-solo-recording/lyrics.json   --target-lyrics ../cases/02-choir-performance/lyrics.json   --out work/melody_choir.json

# 4) 声部存在性（每小节各音域活跃度，不做分离）
python voice_activity.py ../cases/02-choir-performance/stems/vocals.flac   --out work/activity.json --bpm 58.483 --bars 71

# 5) 乐理推断 SATB（和弦音 + 避免平行五八度 + 级进 + 不交叉）
python harmonize.py work/melody_choir.json work/choir/structure.json work/activity.json   --out work/satb_notes.json --midi-dir work/harmonized/parts --bpm 58.5

# 6) 之后接第 6 步（谱面）即可
cp ../cases/02-choir-performance/lyrics.json work/harmonized/lyrics.json
python make_score.py --work work/harmonized --out work/harmonized/score --bpm 58.5 --bars 71

# 7) 质量对比（平行五八度/交叉/和弦音率）
python score_quality.py --parts work/harmonized/parts --structure work/choir/structure.json --label 乐理推断
```

## 6. 谱面

```bash
# 音符 + 歌词 → MusicXML/MIDI（含谱面约束、钢琴缩编、段落记号）
python make_score.py --work work/choir --out work/choir/score \
  --bpm 58.5 --t0 3.2 --bars 71 --constrain-first-page --snap-scale F:maj
# 去冗余升降号
python - <<'PY'
import re; p="work/choir/score/choir_score.musicxml"; s=open(p).read()
s=re.sub(r"<accidental>[^<]*</accidental>","",s); open(p,"w").write(s)
PY
# 排版成 PDF
QT_QPA_PLATFORM=offscreen demo/tools/squashfs-root/AppRun \
  -o work/choir/score/choir_score.pdf work/choir/score/choir_score.musicxml
```

## 7. 音频（两条路）

```bash
# A. 传统音源（无歌词，快速校对）
demo/score_to_audio.sh work/choir/score/choir_score.musicxml work/score_synth/out
# → choir.wav / piano.wav / choir_piano.wav

# B. AI 歌声（有歌词）
python assign_lyrics.py work/choir/score/score_notes.json work/choir/lyrics.json \
  --out work/score_synth/notes_lyric.json --bpm 58.5
python score_to_vocal.py work/score_synth/notes_lyric.json --out work/score_synth/vocal \
  --singer Chiaki --parts SATB --gender "S:0.30,A:0.10,T:-0.12,B:-0.30"

# 可选：和弦化（最清楚的吐字）
python make_chorale.py work/score_synth/notes_lyric.json --out work/score_synth --bars 71

# 伴奏
python make_piano.py work/choir/score/score_notes.json --out work/score_synth --bars 71 --bpm 58.5

# 混音
python mix_parts.py work/score_synth/piano_new.wav \
  --stems "S=.../vstem_S/vocal.wav,A=.../vstem_A/vocal.wav,T=.../vstem_T/vocal.wav,B=.../vstem_B/vocal.wav" \
  --out work/score_synth/mix
```

## 脚本一览

| 阶段 | 脚本 |
|---|---|
| 获取 | `demo/mp4_to_mp3.sh` |
| 分离 | demucs（外部） |
| 结构 | `analyze_structure.py`、`analyze_song.py` |
| 歌词 | `transcribe_vocals.py`、`align_lyrics.py`、`align_versions.py` |
| 声部 | `choir_parts.py`、`voice_parts.py`（近似转录）；`voice_activity.py` + `harmonize.py`（乐理推断） |
| 谱面 | `make_score.py` |
| 钢琴 | `make_piano.py` |
| 和弦化 | `make_chorale.py` |
| 歌声 | `score_to_vocal.py`（OpenUtau/DiffSinger） |
| 混音 | `mix_vocal_piano.py`、`mix_parts.py` |
| 传统出声 | `score_to_audio.py`、`make_music.py`、`hybrid_render.py` |

## 输出契约

| 文件 | 内容 |
|---|---|
| `structure.json` | bpm_fit / beats / sections / bars[].chord |
| `lyrics.json` | 每行 start/end/section/text + DTW 参数 |
| `score_notes.json` | 每音 part / start_q / dur_q / pitch / lyric |
| `choir_score.musicxml` | 完整谱面（SATB + 钢琴） |
| `vocal.wav` | AI 人声（DiffSinger） |
| `piano_new.wav` | 连续钢琴织体 |
