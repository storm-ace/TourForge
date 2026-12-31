#!/bin/bash
# Cross-compile in a temporary directory. Never emit a device update package.
set -euo pipefail
cd "$(dirname "$0")"
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
arm-none-eabi-gcc -std=c11 -ffreestanding -Wall -Wextra -Werror -Os -mcpu=cortex-m3 \
    -mthumb -nostdlib -T virtual.ld controller.c -o "$tmp/virtual.elf"
arm-none-eabi-objcopy -O binary "$tmp/virtual.elf" "$tmp/virtual.bin"
PYTHONPATH="../tour-control${PYTHONPATH:+:$PYTHONPATH}" /usr/bin/python3 -B simulate.py "$tmp/virtual.bin"
