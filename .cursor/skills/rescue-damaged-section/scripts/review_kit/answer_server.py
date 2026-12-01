"""Answer endpoint for review question sets: the page POSTs its answers, this writes answers.json next to them.

usage: answer_server.py [--root \\\\192.168.0.199\\Data\\Volumes] [--port 8095] [--host 0.0.0.0]

Runs on the workstation; the rogue1 proxy (Nginx Proxy Manager, proxy host rogue1.codepharm.net) forwards
/_review/ here, so the page and the endpoint share an origin.
  GET  /_review/answers?set=<path>   -> {"answers": {...}} (empty when none yet)
  POST /_review/answers  {"set": "<path>", "answers": {<question id>: {...}}}
<path> is the set folder relative to the served root (e.g. MosaicRecovery/RC2/11/questions/2026-12-01). Writes go
only to a folder under an allowed prefix that already holds a questions.json, only for that file's question ids,
as answers.json (replaced atomically) plus one line per save in answers.log.jsonl.
"""
from __future__ import annotations

import argparse
import datetime
import json
import os
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

ALLOWED_PREFIXES = ("MosaicRecovery/", "_nornir_work/")
SET_RE = re.compile(r"^[A-Za-z0-9_\-]+(/[A-Za-z0-9_.\-]+)+$")
MAX_BODY = 256 * 1024
MAX_LOG = 5 * 1024 * 1024
ANSWER_KEYS = {"type", "at", "answer", "offset", "note"}
ROOT = ""
_lock = threading.Lock()


class BadRequest(Exception):
    """The request names no valid question set or carries invalid answers."""


def set_folder(set_path: object) -> tuple[str, set[str]]:
    """Return the set's folder and its question ids, or raise BadRequest."""
    if not isinstance(set_path, str) or not SET_RE.match(set_path) or ".." in set_path.split("/"):
        raise BadRequest("bad set path")
    if not set_path.startswith(ALLOWED_PREFIXES):
        raise BadRequest("set is not under an allowed folder")
    folder = os.path.join(ROOT, *set_path.split("/"))
    try:
        with open(os.path.join(folder, "questions.json"), encoding="utf-8") as f:
            ids = {str(q["id"]) for q in json.load(f)["questions"]}
    except (OSError, ValueError, KeyError, TypeError) as e:
        raise BadRequest("no question set there") from e
    return folder, ids


def check_answers(answers: object, ids: set[str]) -> dict:
    """Return answers when every entry names a known question and has the expected small fields."""
    if not isinstance(answers, dict):
        raise BadRequest("answers must be an object")
    for qid, a in answers.items():
        if qid not in ids:
            raise BadRequest(f"unknown question {qid[:40]}")
        if not isinstance(a, dict) or not set(a) <= ANSWER_KEYS:
            raise BadRequest(f"bad answer for {qid}")
        if not isinstance(a.get("answer"), str) or len(a["answer"]) > 100:
            raise BadRequest(f"bad answer for {qid}")
        if "note" in a and (not isinstance(a["note"], str) or len(a["note"]) > 2000):
            raise BadRequest(f"bad note for {qid}")
        if "offset" in a and not (isinstance(a["offset"], list) and len(a["offset"]) == 2
                                  and all(isinstance(v, (int, float)) for v in a["offset"])):
            raise BadRequest(f"bad offset for {qid}")
    return answers


def save(folder: str, set_path: str, answers: dict, client: str) -> None:
    """Replace answers.json and append the save to answers.log.jsonl."""
    now = datetime.datetime.now(datetime.UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    with _lock:
        tmp = os.path.join(folder, "answers.json.tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"set": set_path, "saved": now, "answers": answers}, f, indent=1)
        os.replace(tmp, os.path.join(folder, "answers.json"))
        log = os.path.join(folder, "answers.log.jsonl")
        if not os.path.exists(log) or os.path.getsize(log) < MAX_LOG:
            with open(log, "a", encoding="utf-8") as f:
                f.write(json.dumps({"at": now, "client": client, "answers": answers}) + "\n")


class Handler(BaseHTTPRequestHandler):
    """GET and POST /_review/answers."""
    server_version = "nornir-review-answers"

    def _reply(self, code: int, body: dict) -> None:
        data = json.dumps(body).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:
        url = urlparse(self.path)
        if url.path != "/_review/answers":
            return self._reply(404, {"error": "not found"})
        try:
            folder, _ids = set_folder(parse_qs(url.query).get("set", [None])[0])
        except BadRequest as e:
            return self._reply(400, {"error": str(e)})
        try:
            with open(os.path.join(folder, "answers.json"), encoding="utf-8") as f:
                return self._reply(200, json.load(f))
        except FileNotFoundError:
            return self._reply(200, {"answers": {}})

    def do_POST(self) -> None:
        if urlparse(self.path).path != "/_review/answers":
            return self._reply(404, {"error": "not found"})
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0 or length > MAX_BODY:
            return self._reply(413, {"error": "body too large or empty"})
        try:
            body = json.loads(self.rfile.read(length))
            folder, ids = set_folder(body.get("set") if isinstance(body, dict) else None)
            answers = check_answers(body.get("answers"), ids)
        except (ValueError, BadRequest) as e:
            return self._reply(400, {"error": str(e)})
        client = self.headers.get("X-Real-IP") or self.client_address[0]
        save(folder, body["set"], answers, client)
        self._reply(200, {"saved": len(answers)})


def main() -> None:
    """Serve until killed."""
    global ROOT
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--root", default=r"\\192.168.0.199\Data\Volumes")
    p.add_argument("--port", type=int, default=8095)
    p.add_argument("--host", default="0.0.0.0")
    args = p.parse_args()
    ROOT = args.root
    print(f"review answers: {args.host}:{args.port} -> {ROOT}", flush=True)
    ThreadingHTTPServer((args.host, args.port), Handler).serve_forever()


if __name__ == "__main__":
    main()
