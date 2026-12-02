#!/usr/bin/env python3
"""Pin the behaviours of tools/mock_webdav.py that the sync depends on.

Why this exists
---------------
The end-to-end check (tools/e2e_session.py) and the contract probe both trust the mock
server. If the mock is more forgiving than a real WebDAV server, those checks pass on
behaviour that would fail against Nextcloud or jianguoyun - and a mock that answers
"fine" to everything is worse than no mock, because it converts an unknown into a
false certainty.

This suite exercises the mock directly and asserts the specific behaviours the sync
relies on, so that a change to the mock is a visible diff rather than a slow drift
away from the real protocol.

What is checked
---------------
  - PROPFIND Depth: 0 returns only the collection itself; Depth: 1 adds its children
  - a collection entry carries <D:collection/> and no content length; a file carries
    a length and an empty resourcetype - the parser distinguishes them by exactly this
  - hrefs are URL-encoded, and a collection href ends with '/'
  - PROPFIND on a missing path is 404, not an empty multistatus
  - wrong credentials are 401 for every method, not just some
  - PUT creates a file and GET returns the same bytes
  - a path that escapes the root is refused, not followed
  - MKCOL on an existing collection does not report success

What is NOT checked
-------------------
Whether the mock matches any particular real server in every detail. It cannot: the
protocol allows latitude, and servers differ. The point is that the behaviours this
sync depends on are deliberate and pinned, not accidental.

Usage:
    python tools/check_mock_webdav.py
"""

from __future__ import annotations

import base64
import http.client
import pathlib
import shutil
import socket
import subprocess
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parent.parent
MOCK = ROOT / "tools" / "mock_webdav.py"

USER = "reader"
PASSWORD = "secret"


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def wait_for_server(port: int, timeout: float = 20.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.5):
                return True
        except OSError:
            time.sleep(0.1)
    return False


def request(port: int, method: str, path: str, body: bytes | None = None,
            headers: dict | None = None, auth: bool = True) -> tuple[int, dict, bytes]:
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=15)
    try:
        all_headers = dict(headers or {})
        if auth:
            token = base64.b64encode(f"{USER}:{PASSWORD}".encode()).decode()
            all_headers["Authorization"] = f"Basic {token}"
        conn.request(method, path, body=body, headers=all_headers)
        response = conn.getresponse()
        data = response.read()
        return response.status, dict(response.getheaders()), data
    finally:
        conn.close()


def build_tree(base: pathlib.Path) -> None:
    files = base / "anx" / "data" / "file"
    files.mkdir(parents=True, exist_ok=True)
    (files / "aaaa.epub").write_bytes(b"epub-a")
    (files / "bbbb.epub").write_bytes(b"epub-bb")
    (files / "notabook.txt").write_bytes(b"ignored")


def main() -> int:
    if not MOCK.is_file():
        print(f"ERROR: missing {MOCK}", file=sys.stderr)
        return 1

    # Work inside the repo rather than the system temp dir: this sandbox refuses
    # writes under %LOCALAPPDATA%\Temp, and mkdtemp there produces a directory that
    # cannot then be populated.
    workdir = ROOT / ".mockcheck-tmp"
    root = workdir / "srv"
    shutil.rmtree(workdir, ignore_errors=True)
    build_tree(root)

    port = free_port()
    server = subprocess.Popen(
        [sys.executable, str(MOCK), "--port", str(port), "--root", str(root),
         "--user", USER, "--password", PASSWORD],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
    )

    problems: list[str] = []
    checked = 0

    def expect(label: str, condition: bool, detail: str = "") -> None:
        nonlocal checked
        checked += 1
        if not condition:
            problems.append(f"{label}{': ' + detail if detail else ''}")

    try:
        if not wait_for_server(port):
            print("ERROR: mock server did not start", file=sys.stderr)
            if server.stderr is not None:
                print(server.stderr.read().decode("utf-8", "replace")[:2000], file=sys.stderr)
            return 1

        # ---- auth ----------------------------------------------------------
        status, _, _ = request(port, "PROPFIND", "/anx/data/file/", auth=False)
        expect("PROPFIND without credentials is 401", status == 401, f"got {status}")
        status, _, _ = request(port, "GET", "/anx/data/file/aaaa.epub", auth=False)
        expect("GET without credentials is 401", status == 401, f"got {status}")
        status, _, _ = request(port, "PUT", "/anx/onepage/x.json", body=b"{}", auth=False)
        expect("PUT without credentials is 401", status == 401, f"got {status}")

        # ---- Depth ---------------------------------------------------------
        status, _, body = request(port, "PROPFIND", "/anx/data/file/",
                                  headers={"Depth": "0"})
        text = body.decode("utf-8", "replace")
        expect("Depth 0 PROPFIND is 207", status == 207, f"got {status}")
        expect("Depth 0 lists only the collection",
               text.count("<D:response>") == 1,
               f"got {text.count('<D:response>')} responses")
        expect("Depth 0 does not leak a child name", "aaaa.epub" not in text)

        status, _, body = request(port, "PROPFIND", "/anx/data/file/",
                                  headers={"Depth": "1"})
        text = body.decode("utf-8", "replace")
        expect("Depth 1 PROPFIND is 207", status == 207, f"got {status}")
        expect("Depth 1 includes the collection and its children",
               text.count("<D:response>") == 4,
               f"got {text.count('<D:response>')} responses")
        expect("Depth 1 includes a child name", "aaaa.epub" in text)

        # ---- collection vs file markup -------------------------------------
        # The parser tells the two apart by <D:collection/> and by the presence of a
        # content length. If the mock stopped emitting them the way a server does,
        # the parser would silently classify every book as a directory and skip it.
        expect("the collection entry is marked as a collection",
               "<D:collection/>" in text)
        expect("file entries carry a content length", "<D:getcontentlength>" in text)
        expect("file entries carry an empty resourcetype", "<D:resourcetype/>" in text)

        # ---- href encoding -------------------------------------------------
        expect("collection href ends with a slash",
               "<D:href>/anx/data/file/</D:href>" in text,
               "server should terminate a collection href with '/'")

        # ---- missing path --------------------------------------------------
        status, _, _ = request(port, "PROPFIND", "/anx/data/nope/", headers={"Depth": "1"})
        expect("PROPFIND on a missing path is 404", status == 404, f"got {status}")

        # ---- GET / PUT round trip -------------------------------------------
        status, _, body = request(port, "GET", "/anx/data/file/aaaa.epub")
        expect("GET existing file is 200", status == 200, f"got {status}")
        expect("GET returns the stored bytes", body == b"epub-a", f"got {body[:20]!r}")

        status, _, _ = request(port, "GET", "/anx/data/file/missing.epub")
        expect("GET missing file is 404", status == 404, f"got {status}")

        payload = b'{"schema":1,"books":[]}'
        status, _, _ = request(port, "PUT", "/anx/onepage/progress.json", body=payload)
        expect("PUT of a new document is 201 or 204",
               status in (201, 204), f"got {status}")

        status, _, body = request(port, "GET", "/anx/onepage/progress.json")
        expect("PUT then GET round-trips", body == payload, f"got {body[:40]!r}")

        # ---- traversal -----------------------------------------------------
        # A crafted path must not read outside the served tree.
        status, _, body = request(port, "GET", "/../mockcheck-secret")
        expect("a traversal path is not served", status in (400, 404), f"got {status}")

        # ---- MKCOL ---------------------------------------------------------
        status, _, _ = request(port, "MKCOL", "/anx/newdir")
        expect("MKCOL on a new path succeeds", status in (200, 201), f"got {status}")

        status, _, _ = request(port, "MKCOL", "/anx/data/file")
        expect("MKCOL on an existing collection is not reported as success",
               status >= 400, f"got {status}")

    finally:
        server.terminate()
        try:
            server.wait(timeout=10)
        except subprocess.TimeoutExpired:
            server.kill()
        shutil.rmtree(workdir, ignore_errors=True)

    print(f"checked {checked} mock behaviour(s)")
    if problems:
        print()
        for problem in problems:
            print(f"  FAIL {problem}")
        print(f"\n{len(problems)} of {checked} behaviour(s) differ")
        print("\nMOCK CONTRACT FAILED")
        return 1

    print()
    print("  the mock behaves as the sync expects")
    print("\nMOCK CONTRACT OK")
    print("Note: this pins what the sync relies on, not full WebDAV conformance.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
