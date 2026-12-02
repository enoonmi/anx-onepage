#!/usr/bin/env python3
"""Type-check the real Dart merge file against stub packages.

Why this shape
--------------
`dart analyze` and `dart compile` both spawn a child process (the LSP analysis
server and gen_kernel_aot respectively), and this environment refuses to create
child processes. `dart run` executes in a single process, so it works - and it runs
the same compiler front end, which means a full type check of every statement it
reaches.

So the harness is: copy the REAL merge file into a minimal package whose dependencies
are stubs with the same signatures, plus a main() that imports and calls it. `dart run`
then compiles the real file for real. A wrong argument type, a renamed method or a
missing field is a compile error with a line number.

Why stubs and not the real package
----------------------------------
The real dependencies reach Flutter: pub get cannot run here (it shells out to
`cmd /c git`), and flutter/material has no host build. The stubs are written from the
real signatures, so they cannot be more permissive than the real thing - the same rule
tests/host/stubs follows on the C++ side.

What this cannot catch
----------------------
Anything depending on the real implementation's body: if BookDao.updateReadingProgress
silently did nothing, this would not notice. It checks the shape of the contract, not
that the contract is honoured.

Usage:
    python tools/run_dart_typecheck.py
"""

from __future__ import annotations

import pathlib
import shutil
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
HARNESS = ROOT / "tools" / "dart_typecheck"
REAL_MERGE = ROOT / "anx-reader" / "lib" / "service" / "sync" / "onepage_progress_merge.dart"
STAGED_MERGE = HARNESS / "lib" / "service" / "sync" / "onepage_progress_merge.dart"


def find_dart() -> pathlib.Path | None:
    for candidate in (
        ROOT / ".dart-sdk" / "dart-sdk" / "bin" / "dart.exe",
        ROOT / ".dart-sdk" / "dart-sdk" / "bin" / "dart",
    ):
        if candidate.is_file():
            return candidate
    on_path = shutil.which("dart")
    return pathlib.Path(on_path) if on_path else None


def main() -> int:
    dart = find_dart()
    if dart is None:
        print("SKIP: no Dart SDK found (see tools/README.md)")
        print("      This check is optional; the switches below still run without it.")
        return 0

    if not REAL_MERGE.is_file():
        print(f"ERROR: missing {REAL_MERGE}", file=sys.stderr)
        return 1

    # Stage the real file next to the stubs. Deleting it afterwards keeps the
    # harness honest: the copy is never a place to edit.
    STAGED_MERGE.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(REAL_MERGE, STAGED_MERGE)

    try:
        result = subprocess.run(
            [str(dart), "run", "lib/typecheck_main.dart"],
            cwd=HARNESS,
            capture_output=True,
            text=True,
            timeout=300,
        )
    finally:
        STAGED_MERGE.unlink(missing_ok=True)

    output = (result.stdout or "") + (result.stderr or "")

    if result.returncode != 0:
        print(output.strip()[:4000])
        print("\nDART TYPECHECK FAILED")
        return 1

    for line in output.splitlines():
        if "checks," in line or "TYPECHECK" in line:
            print(f"  {line.strip()}")

    print("\nDART TYPECHECK OK")
    print("Note: stubs, not the real dependencies. Proves the call shapes type-check,")
    print("      not that the real implementations behave as declared.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
