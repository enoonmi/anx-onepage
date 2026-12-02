#!/usr/bin/env python3
"""Cross-compile lib/AnxSync for the ESP32-C61 with the real RISC-V toolchain.

Why this exists
---------------
For 25 rounds the firmware side was "written, not compiled": PlatformIO cannot run
here because it unpacks packages into `.pio-core/.cache/tmp/pkg-installing-*`, and
this sandbox refuses those writes (WinError 5, reproducible from a clean cache, and
it leaves read-only directories behind that need elevated removal). That blocked the
whole build, not just the interesting part.

But the platform archive, the Arduino framework and the riscv32-esp-elf GCC 14.2.0
toolchain can all be fetched and unpacked by plain Python - no subprocess, no
PlatformIO installer. With the toolchain on disk, lib/AnxSync compiles directly:

    riscv32-esp-elf-g++ -march=rv32imc_zicsr_zifencei -mabi=ilp32 ...

so at least the pure-logic half of this feature is checked against the real target
compiler and the real target ABI.

What this proves
----------------
- the code compiles for RISC-V, not just for MSVC on the host
- the headers are self-contained (the first run caught AnxHttpDate.h using size_t
  without <cstddef>: fine on x64, a hard error here)
- -Wall -Wextra is clean

What it does NOT prove
----------------------
- that the whole firmware links: the IO layer and Activity need esp_http_client,
  Arduino and the display stack, which need a full PlatformIO build
- that anything runs on hardware

Usage:
    python tools/crosscompile_anx.py
"""

from __future__ import annotations

import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
FIRMWARE = ROOT / "firmware"
LIB = FIRMWARE / "lib" / "AnxSync"
OUT = ROOT / ".riscv-obj"
TOOLCHAIN = ROOT / ".pio-core" / "packages" / "toolchain-riscv32-esp" / "bin"

# ESP32-C61 is RV32IMC with the Zicsr/Zifencei extensions, ilp32 ABI.
MARCH = "rv32imc_zicsr_zifencei"
MABI = "ilp32"


def find_gxx() -> pathlib.Path | None:
    for name in ("riscv32-esp-elf-g++.exe", "riscv32-esp-elf-g++"):
        candidate = TOOLCHAIN / name
        if candidate.is_file():
            return candidate
    return None


def elf_machine(path: pathlib.Path) -> int | None:
    """Read e_machine straight from the ELF header.

    objdump is avoided on purpose: this toolchain's objdump shells out to readelf
    and the sandbox blocks that. The header is 20 bytes in and needs no tooling.
    """
    try:
        data = path.read_bytes()[:20]
    except OSError:
        return None
    if len(data) < 20 or data[:4] != b"\x7fELF":
        return None
    return data[18] | (data[19] << 8)


def main() -> int:
    gxx = find_gxx()
    if gxx is None:
        print("SKIP: riscv32-esp-elf-g++ not found under .pio-core/packages/")
        print("      See tools/README.md for how the toolchain is fetched.")
        return 0

    sources = sorted(LIB.glob("*.cpp"))
    if not sources:
        print(f"ERROR: no sources in {LIB}", file=sys.stderr)
        return 1

    OUT.mkdir(parents=True, exist_ok=True)
    failures: list[str] = []
    warnings: list[str] = []

    print(f"toolchain: {gxx.name}")
    print(f"target:    -march={MARCH} -mabi={MABI}")
    print(f"sources:   {len(sources)} file(s)\n")

    for src in sources:
        obj = OUT / f"{src.stem}.o"
        result = subprocess.run(
            [
                str(gxx),
                "-std=gnu++2a",
                f"-march={MARCH}",
                f"-mabi={MABI}",
                "-Os",
                "-Wall",
                "-Wextra",
                "-c",
                str(src),
                f"-I{LIB}",
                "-o",
                str(obj),
            ],
            capture_output=True,
            text=True,
            timeout=300,
        )
        output = (result.stdout or "") + (result.stderr or "")
        if result.returncode != 0:
            failures.append(src.name)
            print(f"  FAIL {src.name}")
            for line in output.splitlines()[:6]:
                print(f"       {line.strip()}")
        elif "warning:" in output:
            warnings.append(src.name)
            print(f"  WARN {src.name}")
            for line in output.splitlines():
                if "warning:" in line:
                    print(f"       {line.strip()}")
        else:
            machine = elf_machine(obj)
            arch = "RISC-V" if machine == 243 else f"e_machine={machine}"
            print(f"  ok   {src.name}  ({obj.stat().st_size} B, {arch})")

    print()
    if failures or warnings:
        print(f"{len(failures)} failure(s), {len(warnings)} file(s) with warnings")
        print("\nCROSS-COMPILE FAILED")
        return 1

    print(f"  {len(sources)} file(s) compiled for ESP32-C61, no warnings")
    print("\nCROSS-COMPILE OK")
    print("Note: lib/AnxSync only. The IO layer and Activities need the full")
    print("      Arduino/ESP-IDF stack, which still requires a PlatformIO build.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
