#!/usr/bin/env python3
"""Write the Slack announcement of a published Pyre release (James, 2026-12-24).

Layout (James): a brief top-level post saying there is a new Pyre, its version and the link; then exactly one
threaded reply holding the changelog and any further details (the release notes body).

The nornir Slack bot posts it on the publisher's behalf (James, 2026-12-24): the publishing session sends the bot
this script's output, and the bot posts the top message in its captures channel and the reply in that thread.
Procedure: the ``nornir-bump-version`` skill, "Slack announcement".

Example:
    gh release view pyre-1.8.20 --json body -q .body > notes.md
    python release/announce_pyre_release.py --tag pyre-1.8.20 --notes-file notes.md
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from sync_pyre_user_changelog import _without_html_comments

REPO_URL = "https://github.com/jamesra/nornir"
REPLY_SEPARATOR = "\n\n--- thread reply ---\n"
_TAG = re.compile(r"^pyre-(\d+\.\d+\.\d+)$")


def version_from_tag(tag: str) -> str:
    match = _TAG.match(tag)
    if not match:
        raise SystemExit(f"'{tag}' is not a Pyre release tag (pyre-X.Y.Z)")
    return match.group(1)


def release_url(tag: str) -> str:
    return f"{REPO_URL}/releases/tag/{tag}"


def top_post_text(version: str, url: str) -> str:
    return f"New Pyre release: version {version}. {url}"


def markdown_to_slack(markdown: str) -> str:
    """Release notes markdown to Slack mrkdwn: no maintainer comments, *bold*, <url|text> links, headings bold."""
    text = _without_html_comments(markdown)
    text = re.sub(r"\[([^\]]+)\]\((https?://[^)\s]+)\)", r"<\2|\1>", text)
    text = re.sub(r"(?m)^(\s*)[-*] ", r"\1• ", text)
    text = re.sub(r"\*\*(.+?)\*\*", r"*\1*", text)
    text = re.sub(r"(?m)^#{1,6}\s+(.+?)\s*$", r"*\1*", text)
    text = re.sub(r"(?m)^---\s*$", "", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--tag", required=True, help="Release tag, pyre-X.Y.Z")
    parser.add_argument("--notes-file", required=True, type=Path, help="The release's notes (markdown)")
    args = parser.parse_args(argv)

    top_text = top_post_text(version_from_tag(args.tag), release_url(args.tag))
    reply_text = markdown_to_slack(args.notes_file.read_text(encoding="utf-8"))
    sys.stdout.reconfigure(encoding="utf-8")
    print(top_text, reply_text, sep=REPLY_SEPARATOR)
    return 0


if __name__ == "__main__":
    sys.exit(main())
