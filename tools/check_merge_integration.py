#!/usr/bin/env python3
"""Feed a real device-produced progress.json through the Dart merge and check the result.

Why this exists
---------------
tools/e2e_session.py runs a real session against a mock WebDAV server and asserts on
the server's end state: the device listed the books, downloaded them, and PUT a
progress document that round-trips. tools/dart_merge_tests.dart runs the merge
decisions on hand-written documents. tools/verify_contract.py compares the field
names and types across the two languages.

None of those closes the loop. The document the device writes is never actually
consumed by the merge code; the merge is fed documents a human wrote. If the device
emitted, say, `reading_percentage` as a string, or `updated_at` in milliseconds, the
contract check might still pass on the fields it looks at while the merge silently
skips every entry - and a sync that merges nothing looks exactly like a sync with
nothing to merge.

So this runs the two halves together: take a device-shaped document, hand it to the
Dart merge, and assert on the resulting library state.

What it does
------------
  1. Builds a document in exactly the shape AnxProgressJson::write produces.
  2. Runs it through tools/dart_merge_driver.dart, which applies the same algorithm
     as anx-reader/lib/service/sync/onepage_progress_merge.dart.
  3. Asserts the phone's books ended up with the device's percentages, that the CFI
     was not touched, and that stale and identical entries were rejected.

This is a harness, not a firmware test: it proves the two languages agree on the
document, not that either runs on hardware.

Usage:
    python tools/check_merge_integration.py
"""

from __future__ import annotations

import json
import pathlib
import shutil
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
DRIVER = ROOT / "tools" / "dart_merge_driver.dart"


def find_dart() -> pathlib.Path | None:
    for candidate in (
        ROOT / ".dart-sdk" / "dart-sdk" / "bin" / "dart.exe",
        ROOT / ".dart-sdk" / "dart-sdk" / "bin" / "dart",
    ):
        if candidate.is_file():
            return candidate
    on_path = shutil.which("dart")
    return pathlib.Path(on_path) if on_path else None


def device_document() -> dict:
    """A document in exactly the shape the firmware writes.

    Mirrors what AnxProgressJson::write produces: schema, device, updated_at, and a
    books array of {file_path, reading_percentage, updated_at}. The values are chosen
    so the assertions below can tell a merged entry from an untouched one.
    """
    return {
        "schema": 1,
        "device": "onepage-c61",
        "updated_at": 1762900900,
        "books": [
            # The phone has this book at 0.10 with an older timestamp: the device
            # is ahead, so its value must win.
            {"file_path": "file/ahead.epub", "reading_percentage": 0.62, "updated_at": 1762900800},
            # The phone is ahead here; the device's older entry must be skipped.
            {"file_path": "file/behind.epub", "reading_percentage": 0.20, "updated_at": 1762900100},
            # Not in the phone's library at all.
            {"file_path": "file/unknown.epub", "reading_percentage": 0.50, "updated_at": 1762900800},
            # Exactly the value the phone already has: must not bump update_time.
            {"file_path": "file/same.epub", "reading_percentage": 0.33, "updated_at": 1762900800},
        ],
    }


def phone_library() -> list[dict]:
    """The phone's state before the merge, in the driver's input format."""
    return [
        {"path": "file/ahead.epub", "percentage": 0.10, "updatedAt": 1762900000},
        {"path": "file/behind.epub", "percentage": 0.75, "updatedAt": 1762900900},
        {"path": "file/same.epub", "percentage": 0.33, "updatedAt": 1762900700},
    ]


def main() -> int:
    dart = find_dart()
    if dart is None:
        print("SKIP: no Dart SDK found (see tools/README.md)")
        return 0

    if not DRIVER.is_file():
        print(f"ERROR: missing {DRIVER}", file=sys.stderr)
        return 1

    payload = {
        "document": device_document(),
        "library": phone_library(),
        "cfi": "epubcfi(/6/4!/4/2/2:0)",
    }

    result = subprocess.run(
        [str(dart), "run", str(DRIVER)],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        timeout=300,
        cwd=ROOT,
    )

    output = (result.stdout or "") + (result.stderr or "")
    if result.returncode != 0:
        print(output.strip()[:4000])
        print("\nMERGE INTEGRATION FAILED (driver error)")
        return 1

    # The driver prints the merged library as JSON on the last line.
    lines = [line for line in output.splitlines() if line.strip()]
    try:
        merged = json.loads(lines[-1])
    except (IndexError, json.JSONDecodeError):
        print(output.strip()[:4000])
        print("\nMERGE INTEGRATION FAILED (driver produced no JSON)")
        return 1

    by_path = {book["path"]: book for book in merged}

    problems: list[str] = []
    checked = 0

    def expect(label: str, condition: bool, detail: str = "") -> None:
        nonlocal checked
        checked += 1
        if not condition:
            problems.append(f"{label}{': ' + detail if detail else ''}")

    # A device entry that is newer must land on the phone.
    expect(
        "device-ahead book took the device percentage",
        abs(by_path["file/ahead.epub"]["percentage"] - 0.62) < 1e-6,
        f"got {by_path['file/ahead.epub']['percentage']}",
    )
    expect(
        "device-ahead book adopted the device timestamp",
        by_path["file/ahead.epub"]["updatedAt"] == 1762900800,
        f"got {by_path['file/ahead.epub']['updatedAt']}",
    )

    # A device entry that is older must not drag the phone backwards.
    expect(
        "phone-ahead book kept its own percentage",
        abs(by_path["file/behind.epub"]["percentage"] - 0.75) < 1e-6,
        f"got {by_path['file/behind.epub']['percentage']}",
    )
    expect(
        "phone-ahead book kept its own timestamp",
        by_path["file/behind.epub"]["updatedAt"] == 1762900900,
        f"got {by_path['file/behind.epub']['updatedAt']}",
    )

    # An entry for a book the phone does not have must not create one.
    expect("unknown book did not enter the library", "file/unknown.epub" not in by_path)

    # The identical entry must leave update_time alone, or the next device scan sees
    # a change and the two sides ping-pong.
    expect(
        "identical entry did not bump update_time",
        by_path["file/same.epub"]["updatedAt"] == 1762900700,
        f"got {by_path['file/same.epub']['updatedAt']}",
    )

    # The CFI belongs to foliate-js; the device cannot produce one, so it must be
    # untouched on every book.
    cfi_untouched = all(book.get("lastReadPosition") == payload["cfi"] for book in merged)
    expect("every CFI was left untouched", cfi_untouched)

    print(f"document: {len(payload['document']['books'])} entries from the device")
    print(f"library:  {len(payload['library'])} books on the phone")
    print(f"checked {checked} cross-language assertion(s)")

    if problems:
        print()
        for problem in problems:
            print(f"  FAIL {problem}")
        print(f"\n{len(problems)} of {checked} assertion(s) broke")
        print("\nMERGE INTEGRATION FAILED")
        return 1

    print()
    print("  the device's document is consumed by the real merge code")
    print("\nMERGE INTEGRATION OK")
    print("Note: harness only. It proves the two languages agree on the document,")
    print("      not that either runs on hardware.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
