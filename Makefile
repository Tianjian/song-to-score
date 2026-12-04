# 落叶归根分析流水线（命令速查 + 环境自检）
# 全部假设在仓库根目录执行；音频素材不在仓库里，需自备。
PY      := .venv-audio/bin/python
# check 目标用可用的解释器（新克隆没有 venv 时退回系统 python3）
PY_CHECK := $(shell [ -x .venv-audio/bin/python ] && echo .venv-audio/bin/python || echo python3)
PYMIX   := .venv/bin/python
MS      := demo/tools/squashfs-root/AppRun
WORK    ?= demo/work/roots
CHOIR   ?= demo/work/choir

.PHONY: help check list clean env separate structure lyrics score score-pdf audio vocal mix

help:
	@echo "make check      # 语法自检（python/sh）"
	@echo "make list       # 列出仓库内文件"
	@echo "make env        # 检查依赖是否就绪"
	@echo ""
	@echo "make separate   # demucs 分离（WORK=$(WORK)）"
	@echo "make structure  # BPM/段落/和弦"
	@echo "make lyrics     # 歌词对齐"
	@echo "make score      # MusicXML"
	@echo "make score-pdf  # MuseScore 排版 PDF"
	@echo "make audio      # 传统音源出声（合唱 aah + 钢琴）"
	@echo "make vocal      # DiffSinger 人声"
	@echo "make mix        # 人声 + 钢琴混音"

check:
	@for f in demo/*.py; do $(PY_CHECK) -m py_compile "$$f" || exit 1; done
	@for f in demo/*.sh; do bash -n "$$f" || exit 1; done
	@echo "✓ python/sh 语法检查通过"

list:
	@git ls-files | sed 's/^/  /'

env:
	@echo "python(audio): $(PY)"; $(PY) -c "import torch, demucs, librosa, music21; print('  ok')" 2>/dev/null || echo "  ✗ 缺依赖"
	@echo "python(mix):   $(PYMIX)"; $(PYMIX) -c "import pedalboard, soundfile; print('  ok')" 2>/dev/null || echo "  ✗ 缺依赖"
	@echo "fluidsynth:    $$(command -v fluidsynth || echo '缺（make setup-localroot）')"
	@echo "musescore:     $$([ -x $(MS) ] && echo ok || echo '缺（见 docs/PIPELINE.md §0）')"

separate:
	cd demo && $(PY) -m demucs -n htdemucs -j 4 -o ../$(WORK)/sep ../$(WORK)/song.wav

structure:
	cd demo && $(PY) analyze_structure.py ../$(WORK)/instrumental.wav --json ../$(WORK)/structure.json --bpm-div 2

lyrics:
	cd demo && $(PY) transcribe_vocals.py ../$(WORK)/sep/htdemucs/song/vocals.wav --out ../$(WORK)/whisper.json
	cd demo && $(PY) align_lyrics.py ../$(WORK)/lyrics.txt ../$(WORK)/whisper.json --out ../$(WORK)/lyrics.json --lrc ../$(WORK)/lyrics.lrc

score:
	cd demo && $(PY) make_score.py --work ../$(WORK) --out ../$(WORK)/score --bpm 58.5 --bars 71

score-pdf:
	QT_QPA_PLATFORM=offscreen $(MS) -o $(WORK)/score/score.pdf $(WORK)/score/choir_score.musicxml

audio:
	demo/score_to_audio.sh $(WORK)/score/choir_score.musicxml demo/out/score_audio

vocal:
	cd demo && $(PY) score_to_vocal.py ../$(WORK)/score/score_notes.json --out ../$(WORK)/vocal --singer Chiaki --parts SATB

mix:
	$(PYMIX) demo/mix_vocal_piano.py $(WORK)/vocal/vocal.wav demo/work/score_synth/piano_new.wav --out demo/out/mix
