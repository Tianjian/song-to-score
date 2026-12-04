#!/usr/bin/env bash
# 建二创流水线所需的两个 Python 环境（无 root）
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
cd "$HERE/.."

# 1) 主环境：编排 + 混音（轻量）
python3 -m venv .venv
.venv/bin/pip -q install --upgrade pip
.venv/bin/pip -q install mido numpy soundfile pedalboard

# 2) 分析/分离环境：librosa + demucs（含 CPU 版 torch，约 1 GB）
python3 -m venv .venv-audio
.venv-audio/bin/pip -q install --upgrade pip
.venv-audio/bin/pip -q install torch --index-url https://download.pytorch.org/whl/cpu
.venv-audio/bin/pip -q install demucs librosa soundfile
echo "完成。注意：本机 CPU 版 torch，分离 4 分钟歌约 2-4 分钟。"
