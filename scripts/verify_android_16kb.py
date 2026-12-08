#!/usr/bin/env python3
"""Verify Android AAB/APK 64-bit native libraries satisfy Google Play's 16 KB page-size policy.

Checks every arm64-v8a and x86_64 ELF shared library (.so) inside an .aab or .apk:
  1. Every PT_LOAD program header must have p_align >= 16384 (0x4000).
  2. Fails with exit code 1 if any 64-bit .so is 4 KB aligned (0x1000).
"""
from __future__ import annotations

import argparse
import pathlib
import struct
import sys
import zipfile

PAGE_16KB = 16384
ELF_MAGIC = b"\x7fELF"
ELFCLASS64 = 2
PT_LOAD = 1


def inspect_elf64_min_load_align(data: bytes) -> int | None:
    if len(data) < 64 or data[:4] != ELF_MAGIC:
        return None
    if data[4] != ELFCLASS64:
        return None
    endian = "<" if data[5] == 1 else ">"
    e_phoff = struct.unpack_from(f"{endian}Q", data, 32)[0]
    e_phentsize = struct.unpack_from(f"{endian}H", data, 54)[0]
    e_phnum = struct.unpack_from(f"{endian}H", data, 56)[0]
    aligns: list[int] = []
    for idx in range(e_phnum):
        off = e_phoff + idx * e_phentsize
        if off + 56 > len(data):
            continue
        p_type = struct.unpack_from(f"{endian}I", data, off)[0]
        if p_type == PT_LOAD:
            p_align = struct.unpack_from(f"{endian}Q", data, off + 48)[0]
            aligns.append(p_align)
    return min(aligns) if aligns else None


def verify_artifact(artifact_path: pathlib.Path) -> int:
    if not artifact_path.is_file():
        print(f"ERROR: artifact not found: {artifact_path}", file=sys.stderr)
        return 2

    passed: list[tuple[str, int]] = []
    failed: list[tuple[str, int]] = []
    compressed_warning: list[str] = []

    with zipfile.ZipFile(artifact_path, "r") as zf:
        for info in zf.infolist():
            name = info.filename
            if not name.endswith(".so"):
                continue
            if "/arm64-v8a/" not in name and "/x86_64/" not in name and not name.startswith(("arm64-v8a/", "x86_64/")):
                continue
            min_align = inspect_elf64_min_load_align(zf.read(name))
            if min_align is None:
                continue
            if min_align >= PAGE_16KB:
                passed.append((name, min_align))
            else:
                failed.append((name, min_align))
            if artifact_path.suffix.lower() == ".apk" and info.compress_type != zipfile.ZIP_STORED:
                compressed_warning.append(name)

    print(f"=== 16 KB ELF Alignment Check: {artifact_path} ===")
    print(f"  64-bit .so verified: {len(passed) + len(failed)} (pass={len(passed)}, fail={len(failed)})")

    if compressed_warning:
        print(f"  WARNING: {len(compressed_warning)} compressed .so entries in APK (useLegacyPackaging should be false):")
        for n in compressed_warning[:10]:
            print(f"    - {n}")

    if failed:
        print("  ERROR: Non-16KB (4 KB) aligned 64-bit native libraries found:", file=sys.stderr)
        for name, align in sorted(failed):
            print(f"    ❌ align={hex(align):8s} {name}", file=sys.stderr)
        return 1

    print("  ✅ ALL 64-bit native libraries are 16 KB page-size aligned (>= 0x4000).")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify Android 16 KB ELF alignment for AAB/APK.")
    parser.add_argument("--artifact", required=True, help="Path to .aab or .apk file")
    args = parser.parse_args()
    return verify_artifact(pathlib.Path(args.artifact))


if __name__ == "__main__":
    raise SystemExit(main())
