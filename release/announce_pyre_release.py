#!/usr/bin/env python3
"""Announce a published Pyre release in Slack as the nornir bot (James, 2026-12-24).

Layout (James): a brief top-level post saying there is a new Pyre, its version and the link; then exactly one
threaded reply holding the changelog and any further details (the release notes body).

Run by ``.github/workflows/pyre-release-announce.yml`` after every ``pyre-*`` release. Needs the bot token in
``SLACK_BOT_TOKEN`` (scopes ``chat:write`` and ``channels:history``) and the channel id in ``--channel``.
A release already announced in the channel (same top-level text from this bot) is not posted again, so re-running
the workflow is safe. ``--dry-run`` prints both messages and posts nothing.

Example:
    gh release view pyre-1.8.20 --json body -q .body > notes.md
    python release/announce_pyre_release.py --tag pyre-1.8.20 --notes-file notes.md --channel C0123 --dry-run
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from sync_pyre_user_changelog import _without_html_comments

REPO_URL = "https://github.com/jamesra/nornir"
SLACK_API = "https://slack.com/api/"
_TAG = re.compile(r"^pyre-(\d+\.\d+\.\d+)$")
# Messages read back when checking for an earlier announcement. Slack's conversations.history page maximum is
# 1000; releases are a few per week in a channel of capture notices, so one page covers weeks.
HISTORY_LOOKBACK_MESSAGES = 200
HTTP_TIMEOUT_S = 30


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


def _slack(method: str, token: str, payload: dict, form: bool = False) -> dict:
    """Call a Slack Web API method; read methods such as conversations.history take form fields, not JSON."""
    if form:
        body, content_type = urllib.parse.urlencode(payload).encode("utf-8"), "application/x-www-form-urlencoded"
    else:
        body, content_type = json.dumps(payload).encode("utf-8"), "application/json; charset=utf-8"
    request = urllib.request.Request(SLACK_API + method, data=body,
                                     headers={"Content-Type": content_type, "Authorization": f"Bearer {token}"})
    with urllib.request.urlopen(request, timeout=HTTP_TIMEOUT_S) as response:
        reply = json.load(response)
    if not reply.get("ok"):
        raise SystemExit(f"Slack {method} failed: {reply.get('error')}")
    return reply


def already_announced(token: str, channel: str, top_text: str) -> bool:
    """True when this bot already posted *top_text* among the channel's recent messages."""
    history = _slack("conversations.history", token, {"channel": channel, "limit": HISTORY_LOOKBACK_MESSAGES},
                     form=True)
    return any(m.get("text") == top_text and m.get("bot_id") for m in history.get("messages", []))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--tag", required=True, help="Release tag, pyre-X.Y.Z")
    parser.add_argument("--notes-file", required=True, type=Path, help="The release's notes (markdown)")
    parser.add_argument("--channel", required=True, help="Slack channel id")
    parser.add_argument("--dry-run", action="store_true", help="Print the two messages; post nothing")
    args = parser.parse_args(argv)

    version = version_from_tag(args.tag)
    top_text = top_post_text(version, release_url(args.tag))
    reply_text = markdown_to_slack(args.notes_file.read_text(encoding="utf-8"))
    if args.dry_run:
        print(top_text, reply_text, sep="\n\n--- thread reply ---\n")
        return 0

    token = os.environ.get("SLACK_BOT_TOKEN", "")
    if not token:
        raise SystemExit("SLACK_BOT_TOKEN is not set (repository secret NORNIR_SLACK_BOT_TOKEN)")
    if already_announced(token, args.channel, top_text):
        print(f"Pyre {version} is already announced in the channel; nothing posted")
        return 0
    top = _slack("chat.postMessage", token, {"channel": args.channel, "text": top_text, "unfurl_links": False})
    _slack("chat.postMessage", token, {"channel": args.channel, "thread_ts": top["ts"], "text": reply_text,
                                        "unfurl_links": False})
    print(f"Announced Pyre {version} (thread {top['ts']})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
