"""Offline inspection for the archived JBL Tour One M2 2085 release only.

Python 3.9+ with standard library LZMA. Reads a local folder or stock ZIP.
No extraction, network connections, Bluetooth activity or device access.
"""
import argparse
import hashlib
import json
import lzma
from pathlib import Path
import re
import struct
import zipfile

STEM = "JBL-Tour-One-M2-2085-6.8.0"
BINARY = "JBL_Tour_One_2_App_V6.8.0_lzma.bin"
CONFIG = "ota_config.json"
FILES = {
    CONFIG: (4350, "986ba5dc0ab400d87e83bf1be0ddd875b1877161ac157da8ad5cdaebf44e74f6"),
    BINARY: (2241575, "da24fef74c60c48d48ce3b716140ad41c887ceda055ff1d53f36e134f4d4c1db"),
}
EXHIBIT = "489ab2efaf0d0e982167f5c34d40918a736a882d4c9fa3b784b0f75d376bae64"
FIELDS = ("CHIP", "CHIP_SUBSYS", "KERNEL", "BUILD_DATE", "REV_INFO", "HW_VERSION",
          "FLASH_SIZE", "OTA_CODE_OFFSET", "AUD_SEC_SIZE", "USER_SEC_SIZE", "FACT_SEC_SIZE", "NV_REC_DEV_VER", "CRASH_DUMP_SIZE")
LABELS = (
    "charging_mcu_get_fw_version", "charging_mcu_uart_rx_dma_handler", "charging_mcu_update",
    "CG_BT_POWER_OFF", "CG_BT_DFU_MODE", "CG_BT_OTA_START", "CG_BT_OTA_END",
    "receive temperature anomaly, need power off", "pmu_volt2temperature",
    "app_battery_pluginout_debounce_handler", "ota_ble_rx", "OTA_COMMAND_RESUME_VERIFY",
    "_combo_bin_breakpoint_recovery", "app_update_ota_boot_info",
)


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def read_folder(folder):
    """Use only the two fixed names, never a path taken from untrusted JSON."""
    out = {}
    for name, (size, _) in FILES.items():
        path = folder / name
        require(path.is_file() and not path.is_symlink(), "Missing or nonregular " + name)
        require(path.stat().st_size == size, "Unexpected size for " + name)
        with path.open("rb") as stream:
            out[name] = stream.read(size + 1)
    return out


def read_zip(path):
    require(path.is_file() and path.stat().st_size <= 4_000_000, "Expected the original stock ZIP.")
    out = {}
    with zipfile.ZipFile(path) as archive:
        for name, (size, _) in FILES.items():
            items = [i for i in archive.infolist() if i.filename == STEM + "/" + name]
            require(len(items) == 1, "Missing or duplicate " + name)
            require(items[0].file_size == size, "Unexpected size for " + name)
            with archive.open(items[0]) as member:
                out[name] = member.read(size + 1)
    return out


def read_stock(path):
    out = read_folder(path) if path.is_dir() else read_zip(path)
    for name, (size, sha) in FILES.items():
        data = out[name]
        require(len(data) == size and hashlib.sha256(data).hexdigest() == sha,
                "SHA-256 mismatch for " + name)
    cfg = json.loads(out[CONFIG])
    fw = cfg["firmware"]
    require((cfg["pid"], cfg["name"], fw["version"], fw["bin"]) ==
            ("2085", "JBL TOUR ONE M2", "6.8.0", BINARY), "Unexpected manifest identity.")
    data = out[BINARY]
    require(hashlib.md5(data, usedforsecurity=False).hexdigest() == fw["md5"],
            "Vendor MD5 mismatch.")
    print("MATCH   JBL TOUR ONE M2 / 2085 / 6.8.0")
    for name, (size, sha) in FILES.items():
        print(f"SHA256  {sha}  {name} ({size:,} bytes)")
    print("MD5     " + fw["md5"] + "  as listed in the matching vendor manifest")
    return data


def inspect(data):
    require(data.startswith(b"\xff" * 4), "Unexpected header.")
    offset = 4
    body = bytearray()
    for _ in range(16):
        require(offset + 4 <= len(data), "Missing part length.")
        size, = struct.unpack_from(">I", data, offset)
        offset += 4
        require(0 < size <= len(data) - offset, "Invalid part size.")
        decoder = lzma.LZMADecompressor(format=lzma.FORMAT_ALONE, memlimit=64 << 20)
        block = decoder.decompress(data[offset:offset + size], max_length=1 << 20)
        require(decoder.eof and len(block) + len(body) <= 4_102_084, "Invalid LZMA part.")
        body.extend(block)
        offset += size
    require(len(body) == 4_102_084 and re.fullmatch(rb"CRC32_OF_IMAGE=0x[0-9a-fA-F]{8}\n",
            data[offset:]), "Unexpected payload or trailer format.")
    print(f"READ    16 LZMA parts, {len(body):,} bytes in memory")
    matches = list(re.finditer(rb"CHIP=best1600\n", body))
    require(len(matches) == 2, "Unexpected build count.")
    for m in matches:
        field_map = dict(re.findall(rb"^([A-Z_]+)=([\x20-\x7e]{1,90})",
                                    body[m.start():m.start()+460].split(b"\0", 1)[0], re.M))
        require(all(k in field_map for k in (b"CHIP", b"BUILD_DATE", b"REV_INFO", b"FLASH_SIZE")),
                "Missing build information.")
        print("\nBuild settings")
        for field in FIELDS:
            if field.encode() in field_map:
                print(f"  {field}={field_map[field.encode()].decode('ascii')}")
    print("\nFlash settings describe the build. Physical capacity and free space are unknown.")
    print("\nStatic labels in the release")
    for label in LABELS:
        require(label.encode() in body, "Expected label absent.")
        print("  " + label)
    print("\nThese strings cannot establish what ran on a headset or why it disconnected.")
    print("These checks cover the two matched files only. Device signatures,")
    print("internal CRC semantics, hardware compatibility and recovery remain untested.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", nargs="?", type=Path,
                        help="Folder with the two original files or a stock ZIP",
                        default=Path(__file__).with_name(STEM + "-Stock-OTA.zip"))
    parser.add_argument("--fcc", type=Path, help="Optional original 21-page FCC internal photos PDF")
    args = parser.parse_args()
    try:
        if args.fcc is not None:
            require(args.fcc.is_file() and args.fcc.stat().st_size <= 3_000_000 and
                    hashlib.sha256(args.fcc.read_bytes()).hexdigest() == EXHIBIT,
                    "FCC photo PDF differs from the reference exhibit.")
            print("MATCH   FCC exhibit 6130048  " + EXHIBIT)
        inspect(read_stock(args.source))
    except (ValueError, OSError, RuntimeError, EOFError, zipfile.BadZipFile, lzma.LZMAError) as exc:
        parser.exit(1, f"Check failed — {exc}\n")


if __name__ == "__main__":
    main()
