#!/usr/bin/env bash
# 用法：bash run_renode.sh [section.bin] [load_addr] [entry_addr(含thumb bit)]
# 前提：Renode 1.17.1 portable 在 ~/.hermes/cache/scratch/renode（或改 RN 路徑）
set -euo pipefail
RN=${RN:-$HOME/.hermes/cache/scratch/renode}
SEC=${1:-$HOME/.hermes/cache/scratch/fw_sections/sec01.bin}
BASE=${2:-0x200}
ENTRY=${3:-0x201}
cd "$RN"
timeout 60 ./renode --disable-gui -P -1 \
 -e 'mach create "band8"' \
 -e 'machine LoadPlatformDescription @platforms/cpus/ambiq-apollo4.repl' \
 -e "sysbus LoadBinary @$SEC $BASE" \
 -e 'sysbus WriteDoubleWord 0x0 0x10160000' \
 -e "sysbus WriteDoubleWord 0x4 $ENTRY" \
 -e 'cpu Reset' \
 -e 'emulation RunFor "0.02"' \
 -e 'cpu' \
 -e 'quit'
