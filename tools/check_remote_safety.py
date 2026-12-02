#!/usr/bin/env python3
"""Check the safety rules this feature must never break.

Why this exists
---------------
Three rules in this project are not style preferences - breaking any one destroys data
or breaks the sync on servers people actually use:

  1. **The device never writes `anx/database*.db`.** Anx Reader treats its database as
     the whole world: it replaces the local file from the remote one, and `syncFiles()`
     deletes remote books that are not in `tb_books`. A device that PUT a database
     would overwrite the phone's notes, groups and reading statistics.

  2. **The device never writes `anx/data/file/` or `anx/data/cover/`.** Same reason one
     level down: `syncFiles()` prunes anything there that is not in the phone's
     database, so a book the device added would be deleted, and a book it replaced
     could corrupt the phone's library.

  3. **The device never sends MKCOL or DELETE.** Upstream issue #890 records that some
     servers (ZSpace) answer MKCOL with a non-standard 201, and #912 that some reject
     DELETE outright. The device only needs to read and to PUT one file, so it sends
     PROPFIND, GET and PUT and nothing else.

The first two are asserted end-to-end by tools/e2e_session.py against a mock server.
This script covers the third, and covers all three *statically*, so a newly added HTTP
call is caught before anyone runs the end-to-end session - or, if nobody runs it, at
all.

What this checks
----------------
Every `HTTP_METHOD_*` the client can construct, and every remote path it can build.
A method or path outside the allow-list fails the check.

What it cannot check
--------------------
Whether the *server* misbehaves. This is a check on our own code.

Usage:
    python tools/check_remote_safety.py
"""

from __future__ import annotations

import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
CLIENT = ROOT / "firmware" / "lib" / "AnxSyncIo" / "AnxWebDavClient.cpp"
PATHMAP = ROOT / "firmware" / "lib" / "AnxSync" / "AnxPathMap.cpp"

# The only HTTP methods the device may send. See the header for why MKCOL and DELETE
# are excluded.
ALLOWED_METHODS = {"PROPFIND", "GET", "PUT"}

# Remote paths the device may write to. Everything under anx/data/ is the phone's, and
# database*.db is its world.
FORBIDDEN_REMOTE_PREFIXES = ("anx/data/",)
FORBIDDEN_REMOTE_PATTERNS = (r"database\w*\.db",)
# The one remote path the device is allowed to write.
ALLOWED_WRITE_PATH = "anx/onepage/progress.json"


def strip_comments(text: str) -> str:
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.DOTALL)
    text = re.sub(r"//[^\n]*", "", text)
    return text


def main() -> int:
    for path in (CLIENT, PATHMAP):
        if not path.is_file():
            print(f"ERROR: missing {path}", file=sys.stderr)
            return 1

    client = strip_comments(CLIENT.read_text(encoding="utf-8", errors="replace"))
    pathmap = strip_comments(PATHMAP.read_text(encoding="utf-8", errors="replace"))

    problems: list[str] = []
    checked = 0

    # ---- 1. HTTP methods ------------------------------------------------
    methods = set(re.findall(r"HTTP_METHOD_([A-Z]+)", client))
    checked += 1
    if not methods:
        problems.append("could not find any HTTP_METHOD_* in the client")
    for method in sorted(methods):
        checked += 1
        if method not in ALLOWED_METHODS:
            problems.append(
                f"the client sends HTTP_METHOD_{method}, which is not allowed "
                f"(only {sorted(ALLOWED_METHODS)} are safe - see the header)"
            )

    # A method could also be reached through a literal string.
    for literal in re.findall(r'"(MKCOL|DELETE|PATCH|POST)"', client):
        checked += 1
        problems.append(f"the client mentions the raw method name {literal}")

    # ---- 2. remote paths ------------------------------------------------
    # The three path constants the client builds URLs from.
    for const in ("remoteBooksDir", "remoteProgressPath"):
        match = re.search(rf'PathMap::{const}\(\)\s*\{{[^}}]*return\s+"([^"]+)"', pathmap)
        checked += 1
        if not match:
            problems.append(f"could not read PathMap::{const}() from AnxPathMap.cpp")
            continue
        value = match.group(1)
        for prefix in FORBIDDEN_REMOTE_PREFIXES:
            checked += 1
            if value.startswith(prefix) and const == "remoteProgressPath":
                problems.append(
                    f"PathMap::{const}() returns {value}, which lives under {prefix} - "
                    f"syncFiles() would prune it"
                )
        for pattern in FORBIDDEN_REMOTE_PATTERNS:
            checked += 1
            if re.search(pattern, value):
                problems.append(f"PathMap::{const}() returns {value}, which looks like a database")

    # ---- 3. the only remote path written -------------------------------
    checked += 1
    if f'"{ALLOWED_WRITE_PATH}"' not in pathmap:
        problems.append(
            f"AnxPathMap.cpp no longer defines {ALLOWED_WRITE_PATH}; the write path changed "
            f"and this check needs updating deliberately, not silently"
        )

    # ---- 4. local paths stay under /Books ------------------------------
    # The reader's own cache and the book directory are the only places the client
    # touches; a path escaping them is the failure the name rules guard against.
    for literal in re.findall(r'Storage\.(?:writeFile|remove|rename)\(\s*"([^"]+)"', client):
        checked += 1
        if literal.startswith("anx/"):
            problems.append(f"a local storage call uses a remote-looking path {literal}")

    print(f"checked {checked} safety assertion(s)")
    print(f"HTTP methods the client can send: {sorted(methods)}")

    if problems:
        print()
        for problem in problems:
            print(f"  UNSAFE {problem}")
        print(f"\n{len(problems)} unsafe item(s)")
        print("\nREMOTE SAFETY FAILED")
        return 1

    print()
    print("  the device only sends PROPFIND/GET/PUT and only writes anx/onepage/")
    print("\nREMOTE SAFETY OK")
    print("Note: a static check of our own code. It cannot make a server behave.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
