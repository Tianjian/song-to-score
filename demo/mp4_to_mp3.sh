#!/usr/bin/env bash
# mp4/mkv/mov/webm → mp3（批量、保留元数据、可校验）
#
# 用法:
#   ./mp4_to_mp3.sh 输入视频...            # 输出到与源同目录
#   ./mp4_to_mp3.sh -o out/ a.mp4 b.mkv    # 指定输出目录
#   ./mp4_to_mp3.sh -b 320k a.mp4          # 固定码率（默认 VBR V2 ≈190kbps）
#   ./mp4_to_mp3.sh -f wav a.mp4           # 转 wav（再交给分离/分析流水线）
#
# 退出码: 0 全部成功 / 1 有失败 / 2 该文件没有音频流
set -uo pipefail

OUTDIR=""
BITRATE=""
QUALITY="-q:a 2"
FORMAT="mp3"
FILES=()

while [ $# -gt 0 ]; do
  case "$1" in
    -o|--out)     OUTDIR="$2"; shift 2 ;;
    -b|--bitrate) BITRATE="$2"; QUALITY=""; shift 2 ;;
    -f|--format)  FORMAT="$2"; shift 2 ;;
    -h|--help)    sed -n '2,12p' "$0"; exit 0 ;;
    *)            FILES+=("$1"); shift ;;
  esac
done

[ ${#FILES[@]} -gt 0 ] || { echo "用法: $0 [-o outdir] [-b 320k] [-f mp3|wav|flac] 视频文件..." >&2; exit 2; }

fail=0; ok=0; skip=0
for src in "${FILES[@]}"; do
  [ -f "$src" ] || { echo "跳过（不存在）: $src" >&2; fail=$((fail+1)); continue; }

  n_audio=$(ffprobe -v error -select_streams a -show_entries stream=index -of csv=p=0 "$src" 2>/dev/null | wc -l)
  if [ "$n_audio" -eq 0 ]; then
    echo "跳过（没有音频流）: $src" >&2; skip=$((skip+1)); continue
  fi

  dir="${OUTDIR:-$(dirname "$src")}"
  mkdir -p "$dir"
  base="$(basename "${src%.*}")"
  dst="$dir/$base.$FORMAT"

  # -vn/-sn/-dn 丢掉视频/字幕/数据；-map 0:a:0 只要第一条音轨
  # -map_metadata 0 保留元数据；-id3v2_version 3 兼容性最好（mp3）
  if [ "$FORMAT" = "mp3" ]; then
    extra=(-c:a libmp3lame ${QUALITY} ${BITRATE:+-b:a "$BITRATE"} -id3v2_version 3
           -metadata major_brand= -metadata minor_version= -metadata compatible_brands=)
  elif [ "$FORMAT" = "wav" ]; then
    extra=(-c:a pcm_s24le -ar 44100)
  else
    extra=(-c:a flac)
  fi

  echo "→ $src  ($n_audio 条音轨, 取第 1 条)  ⇒  $dst"
  if ffmpeg -y -hide_banner -loglevel error -stats -i "$src" \
      -map 0:a:0 -vn -sn -dn -map_metadata 0 "${extra[@]}" "$dst"; then
    dur_src=$(ffprobe -v error -show_entries format=duration -of default=nw=1:nk=1 "$src")
    dur_dst=$(ffprobe -v error -show_entries format=duration -of default=nw=1:nk=1 "$dst")
    size=$(du -h "$dst" | cut -f1)
    printf '   ok  %ss → %ss  %s\n' "${dur_src%.*}" "${dur_dst%.*}" "$size"
    ok=$((ok+1))
  else
    echo "  失败: $src" >&2; fail=$((fail+1))
  fi
done

echo "完成：成功 $ok，失败 $fail，跳过 $skip"
[ "$fail" -eq 0 ]
