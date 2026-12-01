"""Upload a built question set folder to the review-kit container and print its URL.

usage: publish_set.py <set folder> <set path>
  <set folder>  output of build_questions.py (its "out")
  <set path>    where it lives on the server, e.g. MosaicRecovery/RC2/11/2026-12-01-placement

The server is REVIEW_KIT_URL, default http://192.168.0.6:8097 (the workstation's LAN address; the container is bound
to it only, so localhost and host.docker.internal do not reach it). A set path that already has answers is refused:
publish under a new one. Read answers back with: curl "http://192.168.0.6:8097/_review/answers?set=<set path>"
"""
from __future__ import annotations

import io
import json
import os
import sys
import urllib.error
import urllib.request
import zipfile

LAN_URL = "http://192.168.0.6:8097"


def default_server() -> str:
    """REVIEW_KIT_URL, else the workstation's LAN address."""
    return os.environ.get("REVIEW_KIT_URL", LAN_URL).rstrip("/")


def zip_folder(folder: str) -> bytes:
    """The folder's top-level files as a zip."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_STORED) as z:
        for name in sorted(os.listdir(folder)):
            path = os.path.join(folder, name)
            if os.path.isfile(path) and not name.startswith("answers"):
                z.write(path, name)
    return buf.getvalue()


def main() -> None:
    """Upload and report the URL James opens."""
    folder, set_path = sys.argv[1], sys.argv[2].strip("/")
    server = default_server()
    req = urllib.request.Request(f"{server}/_review/sets/{set_path}", data=zip_folder(folder), method="PUT",
                                 headers={"Content-Type": "application/zip"})
    try:
        with urllib.request.urlopen(req, timeout=300) as r:
            reply = json.load(r)
    except urllib.error.HTTPError as e:
        raise SystemExit(f"upload refused ({e.code}): {e.read().decode('utf-8', 'replace')}") from e
    print(f"{reply['files']} files -> {server}/{set_path}/")


if __name__ == "__main__":
    main()
