#!/usr/bin/env python3
"""Check the Dart merge code still honours the invariants the firmware relies on.

Why this exists
---------------
The OnePage progress sync is two codebases in two languages that never share a
compiler:

  firmware/  C++   writes anx/onepage/progress.json
  anx-reader/ Dart  reads it and merges into tb_books

tools/verify_contract.py proves the *data* survives the crossing: it runs a C++
probe and compares field names, types and the boundary percentage. What it cannot
check is the Dart side's *behaviour*.

A Dart SDK is now available locally (see tools/README.md), which makes two things
possible that were not before: `dart format` parses the file, tools/run_dart_typecheck.py
type-checks it against stubs, and tools/dart_merge_tests.dart executes the merge
decisions. All three found real defects on first use. What none can do is
`dart analyze` over the whole package - pub get needs to spawn `cmd /c git`, which
the sandbox blocks.

So this file stays: it reads the Dart source and asserts the specific decisions that
make the merge safe, as a fast guard against a refactor quietly dropping one. Those
decisions are small, load-bearing, and each fails silently:

  1. Only `reading_percentage` is written. `last_read_position` (the EPUB CFI) must
     never be touched - the e-reader has no DOM and cannot produce a valid one.
  2. An entry is applied only when strictly newer, and an unparseable timestamp is
     skipped rather than applied.
  3. The near-equal check exists, so an unchanged position does not bump
     update_time and ping-pong between device and phone forever.
  4. The write preserves the incoming timestamp instead of stamping "now".
  5. The merge is reachable from the sync flow at all. Twice in this project a
     capability existed and nothing called it.

This is a source-shape check, not a type check. It can prove that a future edit which
drops one of these guards fails loudly here instead of silently on a user's phone.

Usage:
    python tools/check_dart_invariants.py
"""

from __future__ import annotations

import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
MERGE = ROOT / "anx-reader" / "lib" / "service" / "sync" / "onepage_progress_merge.dart"
SYNC_PROVIDER = ROOT / "anx-reader" / "lib" / "providers" / "sync.dart"
BOOK_MODEL = ROOT / "anx-reader" / "lib" / "models" / "book.dart"


def strip_comments(text: str) -> str:
    """Remove // and /* */ comments so prose cannot satisfy a check."""
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.DOTALL)
    text = re.sub(r"//[^\n]*", "", text)
    return text


class Checker:
    def __init__(self) -> None:
        self.problems: list[str] = []
        self.checked = 0

    def require(self, box: str, condition: bool, message: str) -> None:
        self.checked += 1
        if not condition:
            self.problems.append(f"{box}: {message}")

    def report(self) -> int:
        if self.problems:
            for problem in self.problems:
                print(f"  FAIL {problem}")
            print(f"\n{len(self.problems)} of {self.checked} invariant(s) broken")
            return 1
        print(f"  {self.checked} invariant(s) hold")
        print("\nDART INVARIANTS OK")
        print("Note: source-shape only. It does not prove the Dart compiles or runs.")
        return 0


def main() -> int:
    for path in (MERGE, SYNC_PROVIDER, BOOK_MODEL):
        if not path.is_file():
            print(f"ERROR: missing {path}", file=sys.stderr)
            return 1

    merge_raw = MERGE.read_text(encoding="utf-8", errors="replace")
    merge = strip_comments(merge_raw)
    sync = strip_comments(SYNC_PROVIDER.read_text(encoding="utf-8", errors="replace"))
    model = strip_comments(BOOK_MODEL.read_text(encoding="utf-8", errors="replace"))

    c = Checker()

    # ---- 1. The CFI must never be written --------------------------------------
    #
    # `last_read_position` is a foliate-js CFI. The e-reader cannot produce one, so
    # writing anything here would move the phone's precise position to a spot the
    # renderer may not even resolve. The merge must only touch the percentage.
    c.require(
        "cfi",
        "lastReadPosition" not in merge,
        "the merge must not mention lastReadPosition at all - the CFI belongs to "
        "foliate-js and the device cannot produce one",
    )
    c.require(
        "cfi",
        "readingPercentage" in merge,
        "the merge must write readingPercentage, otherwise it does nothing",
    )

    # ---- 2. Strictly-newer timestamp guard ------------------------------------
    #
    # The guard is two checks: reject an unparseable timestamp, then require the
    # parsed one to be strictly newer. Both matter.
    #
    # Strictness: `!isAfter` skips equal AND older. Loosen it to `>=` and a device
    # left in a drawer rewrites the phone backwards on every sync.
    #
    # Rejecting unparseable values: this used to be
    # `if (updatedAt != null && !updatedAt.isAfter(...))`, which let a null through.
    # A malformed `updated_at` - a float, a stray string - therefore disabled the
    # protection entirely and applied whatever percentage arrived. Verified with a
    # real Dart run: "garbage", null and 1.5 all evaluated to apply=true.
    c.require(
        "timestamp",
        "isAfter" in merge,
        "the timestamp guard must use isAfter (strictly newer)",
    )
    c.require(
        "timestamp",
        re.search(r"if\s*\(\s*updatedAt\s*==\s*null\s*\)\s*\{\s*\+\+skipped", merge) is not None,
        "an unparseable updated_at must be skipped, not applied - otherwise the "
        "timestamp guard is bypassed by sending a malformed value",
    )
    c.require(
        "timestamp",
        re.search(r"if\s*\(\s*!\s*updatedAt\.isAfter", merge) is not None,
        "after the null check the guard must be `!updatedAt.isAfter(book.updateTime)`",
    )
    # The old shape must be gone: a null-permissive guard reintroduces the bypass.
    c.require(
        "timestamp",
        re.search(r"updatedAt\s*!=\s*null\s*&&", merge) is None,
        "the null-permissive form `updatedAt != null && ...` must not come back",
    )

    # ---- 3. Near-equal guard ---------------------------------------------------
    #
    # Without this, applying a percentage that is already stored still bumps
    # update_time, which makes the book look modified to the firmware on its next
    # scan, which re-uploads, forever.
    c.require(
        "no-op",
        re.search(r"\.abs\(\)\s*<\s*0\.001", merge) is not None,
        "the near-equal guard (abs() < 0.001) must survive, or sync ping-pongs",
    )

    # ---- 3b. The write must preserve the device's timestamp -------------------
    #
    # BookDao.updateBook() sets `book.updateTime = DateTime.now()` before writing,
    # so using it here would
    #   - make every merged book look freshly modified, reordering the library
    #     (selectBooks orders by update_time DESC), and
    #   - leave the phone's entry looking newer than the device's on the next
    #     exchange, so the device's position could never win again.
    #
    # The merge must call the purpose-built writer instead.
    c.require(
        "timestamp",
        "updateReadingProgress" in merge,
        "the merge must write through updateReadingProgress, which preserves the "
        "device timestamp",
    )
    c.require(
        "timestamp",
        "updateBook(" not in merge,
        "the merge must not call updateBook(), which stamps updateTime = now()",
    )

    # ---- 4. Percentage is clamped ---------------------------------------------
    #
    # A device writing 1.5 or -0.2 must not put an out-of-range value in the DB.
    c.require(
        "clamp",
        "clamp(0.0, 1.0)" in merge or "clamp(0, 1)" in merge,
        "the incoming percentage must be clamped to [0,1]",
    )

    # ---- 5. Type guards on the JSON -------------------------------------------
    #
    # The document comes off a network and may be anything. Dart is dynamically
    # typed at this boundary, so each field needs an explicit type test.
    c.require(
        "types",
        re.search(r"entry\['reading_percentage'\]", merge) is not None
        and re.search(r"percentage\s+is!\s+num", merge) is not None,
        "reading_percentage must be type-checked as num before use",
    )
    c.require(
        "types",
        re.search(r"filePath\s+is!\s+String", merge) is not None,
        "file_path must be type-checked as String before use",
    )
    c.require(
        "types",
        re.search(r"books\s+is!\s+List", merge) is not None,
        "the books field must be type-checked as List",
    )

    # ---- 6. The merge is actually called ---------------------------------------
    #
    # Twice in this project a fully written capability had no caller and the
    # feature silently did nothing. The merge must be reachable from the sync
    # flow, and its failure must not abort the rest of the sync.
    c.require(
        "wiring",
        "OnepageProgressMerge.mergeFromClient" in sync,
        "the merge must be called from the sync provider, or it never runs",
    )
    c.require(
        "wiring",
        re.search(r"try\s*\{[^}]*OnepageProgressMerge", sync, re.DOTALL) is not None,
        "the call must be inside a try block so a bad document cannot fail the sync",
    )

    # ---- 7. Field names match the model ---------------------------------------
    #
    # These are the three fields the merge reads or writes on Book. If the model
    # renames one the merge breaks, and the type-check harness only sees the stub.
    for field in ("filePath", "readingPercentage", "updateTime"):
        c.require(
            "model",
            re.search(rf"\b{field}\b", model) is not None,
            f"Book must still have a {field} field",
        )

    # ---- 8. The remote path matches the firmware's ----------------------------
    c.require(
        "path",
        re.search(r"remotePath\s*=\s*'anx/onepage/progress\.json'", merge) is not None,
        "the remote path must stay anx/onepage/progress.json",
    )

    # ---- 9. The result type is top-level --------------------------------------
    #
    # Dart forbids a class declaration inside a class body, and this file shipped
    # with exactly that ("class Result" nested in OnepageProgressMerge). A parser
    # catches it; this check catches it earlier and with a clearer message.
    #
    # The indent pattern uses [ \t], not \s: stripping // comments leaves blank
    # lines behind, and \s{2,} matched straight across them, so a top-level class
    # sitting under a doc comment looked nested. Caught by this check failing on
    # correct code.
    c.require(
        "syntax",
        re.search(r"^[ \t]{2,}class[ \t]+\w+", merge, re.MULTILINE) is None,
        "no class may be declared inside another class (Dart forbids it)",
    )
    c.require(
        "syntax",
        "class OnepageMergeResult" in merge,
        "the result type must exist at the top level as OnepageMergeResult",
    )

    return c.report()


if __name__ == "__main__":
    raise SystemExit(main())
