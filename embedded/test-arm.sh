#!/bin/bash
# Cross-compile in a temporary directory. Never emit a device update package.
set -euo pipefail
cd "$(dirname "$0")"
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
build() {
    arm-none-eabi-gcc -std=c11 -ffreestanding -Wall -Wextra -Werror -Os -mcpu=cortex-m3 \
        -mthumb -nostdlib -T virtual.ld "$2" controller.c -o "$tmp/$1.elf"
    arm-none-eabi-objcopy -O binary "$tmp/$1.elf" "$tmp/$1.bin"
}
build baseline -DTF_MONITOR_ONLY
build trial -UTF_MONITOR_ONLY
build stalled -DTF_STALLED
PYTHONPATH="../tour-control${PYTHONPATH:+:$PYTHONPATH}" /usr/bin/python3 -B simulate.py "$tmp"
