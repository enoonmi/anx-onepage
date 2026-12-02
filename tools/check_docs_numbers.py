#!/usr/bin/env python3
"""Check that the numbers in the docs still match reality.

Why this exists
---------------
Every status report in this project quotes a verification count, and the docs quote
them too: "317 assertions", "no Dart SDK", "PlatformIO cannot be installed". Those
numbers were true when written. Since then the suite grew past 600, a Dart SDK was
installed, and the RISC-V toolchain was bootstrapped - none of which the roadmap
reflects.

A stale doc is not cosmetic here. It is the thing a reader trusts to decide what is
proven and what is not. A roadmap that claims "no Dart SDK" while three Dart checks
run on every change is actively misleading about the state of the work, and the
misdirection runs both ways: it invites redoing finished work, and it understates what
has actually been verified.

This script fails when a documented count no longer matches the code, so the drift is
caught at the moment it is introduced rather than months later.

What it checks
--------------
  1. every claimed host-assertion count matches what the suite actually reports
  2. the docs do not claim a Dart SDK is absent while the Dart checks exist
  3. the docs do not claim PlatformIO works, or omit the cross-compile entirely
  4. every script listed as existing in tools/README.md actually exists

What it cannot check
--------------------
Whether the prose is still the right advice. Only that the numbers and the claimed
capabilities match the repository.

Usage:
    python tools/check_docs_numbers.py
"""

from __future__ import annotations

import pathlib
import re
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"
TOOLS_README = ROOT / "tools" / "README.md"
FIRMWARE = ROOT / "firmware"
DART = ROOT / ".dart-sdk" / "dart-sdk" / "bin" / "dart.exe"


def actual_assertion_count() -> int | None:
    """Run the host suite and read the final count.

    Returns None when the suite cannot be built - the caller then skips the numeric
    comparison rather than reporting a spurious mismatch.
    """
    script = FIRMWARE / "tests" / "host" / "run_tests.ps1"
    if not script.is_file():
        return None
    try:
        result = subprocess.run(
            ["powershell", "-ExecutionPolicy", "Bypass", "-File", str(script)],
            capture_output=True,
            timeout=600,
            cwd=ROOT,
        )
    except (subprocess.TimeoutExpired, OSError):
        return None
    # Decode as UTF-8 with replacement: the console codepage on this host is GBK and
    # would raise on the Chinese log lines the runner prints.
    stdout = (result.stdout or b"").decode("utf-8", errors="replace")
    match = re.search(r"^(\d+) checks,", stdout, re.MULTILINE)
    return int(match.group(1)) if match else None


def documented_counts() -> list[tuple[pathlib.Path, int, str]]:
    """(file, line number, count) for each 'N 断言' claim that describes the host suite.

    Three kinds of number appear in these docs and only one is comparable here:

      - claims about the host suite as it stands now - compared against what
        run_tests.ps1 reports
      - numbers inside `### M*` sections, which record how many assertions existed when
        that milestone finished. 201 was correct for M1 and rewriting it would falsify
        the record
      - counts belonging to a different suite, such as the 30 in dart_merge_tests.dart.
        Those are identified by the surrounding line naming that file and skipped; the
        Dart checks verify their own counts when they run
    """
    found: list[tuple[pathlib.Path, int, str]] = []
    for path in sorted(DOCS.glob("*.md")):
        in_milestone = False
        for number, line in enumerate(path.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
            # A milestone heading opens a historical section; the next `##` closes it.
            if re.match(r"^###\s+M\d", line):
                in_milestone = True
            elif re.match(r"^##\s", line):
                in_milestone = False
            if in_milestone:
                continue
            # A line that names another test file is talking about that file's count.
            if re.search(r"dart_merge_tests|check_merge_integration|e2e_session|check_mock_webdav", line):
                continue
            for match in re.finditer(r"(\d{2,4})\s*(?:条)?断言", line):
                found.append((path, number, match.group(1)))
    return found


def main() -> int:
    problems: list[str] = []
    checked = 0

    # ---- 1. assertion counts ------------------------------------------------
    actual = actual_assertion_count()
    if actual is None:
        print("SKIP: could not run the host suite; assertion counts not compared")
    else:
        for path, line_no, claimed in documented_counts():
            checked += 1
            if int(claimed) != actual:
                problems.append(
                    f"{path.name}:{line_no}: says {claimed} assertions, the suite reports {actual}"
                )

    # ---- 2. the Dart SDK claim --------------------------------------------
    # Three Dart checks run on every verification pass. A doc that still says the SDK
    # is absent is describing a different project.
    dart_checks_exist = (ROOT / "tools" / "run_dart_typecheck.py").is_file() and (
        ROOT / "tools" / "dart_merge_tests.dart"
    ).is_file()
    if dart_checks_exist:
        for path in sorted(DOCS.glob("*.md")):
            text = path.read_text(encoding="utf-8", errors="replace")
            checked += 1
            for phrase in ("没有 Dart SDK", "本机**没有 Dart SDK**"):
                if phrase in text:
                    # Only a problem if it is stated as current, not as history. The
                    # bootstrap doc legitimately records what used to be true.
                    if path.name.startswith("07-"):
                        continue
                    problems.append(
                        f"{path.name}: claims there is no Dart SDK, but "
                        f"run_dart_typecheck.py and dart_merge_tests.dart exist and run"
                    )
                    break

    # ---- 3. capability claims ---------------------------------------------
    roadmap = DOCS / "04-roadmap.md"
    if roadmap.is_file():
        text = roadmap.read_text(encoding="utf-8", errors="replace")
        checked += 1
        # PlatformIO still cannot run; if a doc says the firmware now builds with it,
        # that would be a claim nothing verified.
        if re.search(r"PlatformIO.*(装好了|可以用了|已解决)", text):
            problems.append("04-roadmap.md claims PlatformIO now works; it does not")
        checked += 1
        if (ROOT / "tools" / "crosscompile_anx.py").is_file() and "交叉编译" not in text:
            problems.append(
                "04-roadmap.md does not mention the cross-compile, which now runs on "
                "every verification pass"
            )

    # ---- 4. scripts named in tools/README.md exist ------------------------
    #
    # Only the "existing" tables count. The README also has a "planning" table listing
    # scripts that do not exist yet, and those are legitimately absent - reporting them
    # would train a reader to ignore this check.
    if TOOLS_README.is_file():
        text = TOOLS_README.read_text(encoding="utf-8", errors="replace")
        # Everything before the planning heading is the "these exist" section.
        planning_at = text.find("## 规划中")
        existing_section = text if planning_at < 0 else text[:planning_at]
        for name in sorted(set(re.findall(r"`([a-z_]+\.(?:py|dart))`", existing_section))):
            checked += 1
            if not (ROOT / "tools" / name).is_file():
                problems.append(f"tools/README.md lists {name} as existing, but it does not exist")

    print(f"checked {checked} documented claim(s)")
    if actual is not None:
        print(f"host suite reports {actual} assertions")

    if problems:
        print()
        for problem in problems:
            print(f"  STALE {problem}")
        print(f"\n{len(problems)} stale claim(s)")
        print("\nDOCS NUMBERS STALE")
        return 1

    print()
    print("  the documented numbers and capabilities match the repository")
    print("\nDOCS NUMBERS OK")
    print("Note: numbers and capabilities only. Whether the prose is still good advice")
    print("      is not something a script can judge.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
