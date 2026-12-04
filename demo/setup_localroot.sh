#!/usr/bin/env bash
# 无 root 安装音频工具到本地前缀（Ubuntu/Debian）
# 用法: ./setup_localroot.sh   —— 需要网络，不需要 sudo
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
PKG="$HERE/pkgs"; ROOT="$HERE/localroot"
mkdir -p "$PKG" "$ROOT"
cd "$PKG"

# 只取运行所需的最小集合
apt-get download sox libsox3 libsox-fmt-all \
                 fluidsynth libfluidsynth3 libinstpatch-1.0-2 \
                 fluid-soundfont-gm \
                 csound libcsound64-6.0 \
                 rubberband-cli librubberband2 2>&1 | tail -3

for d in *.deb; do dpkg-deb -x "$d" "$ROOT"; done

echo "已解包到: $ROOT"
echo "使用方式:"
echo "  export LD_LIBRARY_PATH=$ROOT/usr/lib/x86_64-linux-gnu:$ROOT/usr/lib"
echo "  $ROOT/usr/bin/sox --version"
echo "  $ROOT/usr/bin/fluidsynth -ni -F out.wav $ROOT/usr/share/sounds/sf2/FluidR3_GM.sf2 in.mid"
