#!/usr/bin/env python3
"""Check that every STR_ identifier used by the AnxSync code exists in english.yaml.

Why this exists
---------------
The firmware generates `I18nKeys.h` from the translation files, and `tr(STR_X)` only
compiles when STR_X was generated. A missing key is therefore a hard build failure -
but a build failure nobody in this environment would see, because the whole firmware
cannot be built here (see docs/07-toolchain-bootstrap.md). The AnxSync UI adds 13
keys of its own, and adding a `tr(STR_...)` call without the matching entry is an
easy mistake that would only surface on a machine with a full toolchain.

So the check is inverted from the usual direction: rather than asking "is every key in
the yaml used", it asks "is every key the code uses defined". The first is a tidiness
question; the second is a build break.

Scope: this deliberately covers only the identifiers that belong to this feature
(anything containing ANX, plus the handful of shared keys the settings screens borrow)
so that pre-existing firmware keys are not reported as this feature's problem.

Usage:
    python tools/check_i18n_keys.py
"""

from __future__ import annotations

import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
FIRMWARE = ROOT / "firmware"
TRANSLATIONS = FIRMWARE / "lib" / "I18n" / "translations"
ENGLISH = TRANSLATIONS / "english.yaml"

# Files that make up this feature. Listed explicitly rather than scanned wholesale so
# a key borrowed by unrelated firmware code is not blamed on this feature.
FEATURE_FILES = [
    FIRMWARE / "src" / "activities" / "settings" / "AnxSyncActivity.cpp",
    FIRMWARE / "src" / "activities" / "settings" / "AnxSyncSettingsActivity.cpp",
]

# Shared keys the AnxSync screens call tr() on. They belong to the wider firmware, but
# a rename there would break this feature, so they are checked too.
SHARED_KEYS = {
    "STR_ANX_SYNC",
    "STR_BACK",
    "STR_STATE_ON",
    "STR_STATE_OFF",
    "STR_ERROR_GENERAL_FAILURE",
    "STR_SYNC_PROGRESS",
}


def defined_keys(path: pathlib.Path) -> set[str]:
    text = path.read_text(encoding="utf-8", errors="replace")
    return set(re.findall(r"^(STR_[A-Z0-9_]+):", text, re.MULTILINE))


def used_keys(path: pathlib.Path) -> set[str]:
    text = path.read_text(encoding="utf-8", errors="replace")
    return set(re.findall(r"\b(STR_[A-Z0-9_]+)\b", text))


def main() -> int:
    if not ENGLISH.is_file():
        print(f"ERROR: missing {ENGLISH}", file=sys.stderr)
        return 1

    defined = defined_keys(ENGLISH)
    if not defined:
        print(f"ERROR: no STR_ keys parsed from {ENGLISH}", file=sys.stderr)
        return 1

    problems: list[str] = []
    checked = 0

    for path in FEATURE_FILES:
        if not path.is_file():
            problems.append(f"missing source file: {path.relative_to(ROOT)}")
            continue
        for key in sorted(used_keys(path)):
            checked += 1
            if key not in defined:
                problems.append(f"{path.name}: {key} is used but not defined in english.yaml")

    # Shared keys are checked once, not per file.
    for key in sorted(SHARED_KEYS):
        checked += 1
        if key not in defined:
            problems.append(f"shared key {key} is not defined in english.yaml")

    # Every AnxSync key in the yaml should be reachable; an unused one is a leftover
    # rather than a break, so this is reported separately and does not fail.
    anx_defined = {k for k in defined if "ANX" in k}
    anx_used = set()
    for path in FEATURE_FILES:
        if path.is_file():
            anx_used |= {k for k in used_keys(path) if "ANX" in k}
    unused = sorted(anx_defined - anx_used)

    print(f"english.yaml defines {len(defined)} keys, {len(anx_defined)} of them ANX")
    print(f"checked {checked} reference(s) across {len(FEATURE_FILES)} feature file(s)")

    if problems:
        print()
        for problem in problems:
            print(f"  MISSING {problem}")
        print(f"\n{len(problems)} undefined key(s) - the firmware would not compile")
        return 1

    if unused:
        print()
        for key in unused:
            print(f"  note: {key} is defined but unused (not a failure)")

    print("\n  every key the AnxSync UI uses is defined")
    print("\nI18N KEYS OK")
    print("Note: checks english.yaml only. Other languages fall back to English.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
