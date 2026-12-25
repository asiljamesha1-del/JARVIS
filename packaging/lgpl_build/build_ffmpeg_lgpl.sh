#!/usr/bin/env bash
# Reproducible minimal audio-only LGPL-2.1+ FFmpeg build script for MSYS2 MinGW64.
# Do NOT run on a host without MSYS2/MinGW64 installed and approved source archives verified.

set -euo pipefail

FFMPEG_SRC_DIR="${1:-}"
INSTALL_PREFIX="${2:-/c/jarvis-lgpl-ffmpeg}"

if [[ -z "$FFMPEG_SRC_DIR" || ! -f "$FFMPEG_SRC_DIR/configure" ]]; then
  echo "Usage: $0 <path-to-verified-ffmpeg-source-dir> [install-prefix]" >&2
  exit 2
fi

cd "$FFMPEG_SRC_DIR"

./configure \
  --prefix="$INSTALL_PREFIX" \
  --disable-gpl \
  --disable-nonfree \
  --disable-version3 \
  --disable-static \
  --enable-shared \
  --disable-programs \
  --disable-doc \
  --disable-network \
  --enable-avutil \
  --enable-avcodec \
  --enable-avformat \
  --enable-swresample \
  --disable-avdevice \
  --disable-avfilter \
  --disable-swscale \
  --disable-everything \
  --enable-protocol=file,pipe \
  --enable-demuxer=wav,flac,ogg,matroska,mov,mp3,aac \
  --enable-parser=aac,flac,mpegaudio,opus,vorbis \
  --enable-decoder=pcm_s16le,pcm_s24le,pcm_s32le,pcm_f32le,pcm_u8,flac,mp3,mp3float,aac,vorbis,opus \
  --enable-zlib

make -j"$(nproc)"
make install

echo "Installed LGPL-only FFmpeg to: $INSTALL_PREFIX"
