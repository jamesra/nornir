"""Review kit server: hosts question sets and stores James's answers. Runs in the internal-only review-kit container.

usage: review_server.py [--data /data] [--port 8097] [--host 0.0.0.0]

James (2026-12-01): "it perhaps should be its own container that is internal only". The container publishes this
port on the workstation's LAN address only (no proxy route, no public DNS, no port forward).

Layout under --data:
  sets/<set path>/      index.html, review.js, review.css, questions.json, images (uploaded by publish_set.py)
  answers/<set path>/   answers.json (replaced atomically on each save) and answers.log.jsonl (every save)

Routes:
  GET  /                                 list of question sets with answer counts
  GET  /<set path>/...                   the set's files (a folder URL serves its index.html)
  GET  /_review/answers?set=<set path>   {"set", "saved", "answers": {...}} ({"answers": {}} before the first save)
  POST /_review/answers                  {"set": "<set path>", "answers": {<question id>: {...}}} from the page
  PUT  /_review/sets/<set path>          a zip of a built set folder (publish_set.py); refused once answers exist
<set path> is 2+ segments of [A-Za-z0-9_.-], e.g. MosaicRecovery/RC2/11/2026-12-01-placement.
"""
from __future__ import annotations

import argparse
import datetime
import html
import io
import json
import mimetypes
import os
import re
import shutil
import threading
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlparse

SEGMENT = r"[A-Za-z0-9_\-][A-Za-z0-9_.\-]*"
SET_RE = re.compile(rf"^{SEGMENT}(/{SEGMENT})+$")
FILE_RE = re.compile(r"^[A-Za-z0-9_.\-]+\.(html|js|css|json|jpg|jpeg|png|gif)$")
MAX_BODY = 256 * 1024
MAX_SET_ZIP = 512 * 1024 * 1024
MAX_LOG = 5 * 1024 * 1024
ANSWER_KEYS = {"type", "at", "answer", "offset", "note"}
DATA = "/data"
_lock = threading.Lock()


class BadRequest(Exception):
    """The request names no valid question set or carries invalid data."""


def now() -> str:
    """UTC time stamp."""
    return datetime.datetime.now(datetime.UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def check_set_path(set_path: object) -> str:
    """Return set_path when it is a safe relative path of 2+ segments, else raise BadRequest."""
    if not isinstance(set_path, str) or not SET_RE.match(set_path) or ".." in set_path.split("/"):
        raise BadRequest("bad set path")
    return set_path


def set_dir(set_path: str) -> str:
    """Folder holding the set's pages."""
    return os.path.join(DATA, "sets", *set_path.split("/"))


def answers_dir(set_path: str) -> str:
    """Folder holding the set's answers."""
    return os.path.join(DATA, "answers", *set_path.split("/"))


def question_ids(set_path: str) -> set[str]:
    """Question ids of an existing set, or raise BadRequest."""
    try:
        with open(os.path.join(set_dir(set_path), "questions.json"), encoding="utf-8") as f:
            return {str(q["id"]) for q in json.load(f)["questions"]}
    except (OSError, ValueError, KeyError, TypeError) as e:
        raise BadRequest("no question set there") from e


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


def save_answers(set_path: str, answers: dict, client: str) -> None:
    """Replace answers.json and append the save to answers.log.jsonl."""
    folder = answers_dir(set_path)
    stamp = now()
    with _lock:
        os.makedirs(folder, exist_ok=True)
        tmp = os.path.join(folder, "answers.json.tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"set": set_path, "saved": stamp, "answers": answers}, f, indent=1)
        os.replace(tmp, os.path.join(folder, "answers.json"))
        log = os.path.join(folder, "answers.log.jsonl")
        if not os.path.exists(log) or os.path.getsize(log) < MAX_LOG:
            with open(log, "a", encoding="utf-8") as f:
                f.write(json.dumps({"at": stamp, "client": client, "answers": answers}) + "\n")


def install_set(set_path: str, body: bytes) -> int:
    """Unpack a zipped set folder into sets/<set path>; return the file count."""
    if os.path.exists(os.path.join(answers_dir(set_path), "answers.json")):
        raise BadRequest("this set already has answers; publish under a new set path")
    try:
        archive = zipfile.ZipFile(io.BytesIO(body))
    except zipfile.BadZipFile as e:
        raise BadRequest("body is not a zip") from e
    names = archive.namelist()
    if "questions.json" not in names or "index.html" not in names:
        raise BadRequest("zip lacks questions.json or index.html")
    for name in names:
        if not FILE_RE.match(name):
            raise BadRequest(f"unexpected file {name[:60]}")
    try:
        doc = json.loads(archive.read("questions.json"))
        if not isinstance(doc["questions"], list):
            raise TypeError("questions is not a list")
    except (ValueError, KeyError, TypeError) as e:
        raise BadRequest("questions.json is not a question set") from e
    target = set_dir(set_path)
    tmp = target + ".uploading"
    with _lock:
        shutil.rmtree(tmp, ignore_errors=True)
        os.makedirs(tmp)
        for name in names:
            with open(os.path.join(tmp, name), "wb") as f:
                f.write(archive.read(name))
        if os.path.exists(target):
            shutil.rmtree(target)
        os.replace(tmp, target)
    return len(names)


def list_sets() -> list[tuple[str, str, int, int]]:
    """(set path, title, questions, answered) for every set, newest folders first."""
    root = os.path.join(DATA, "sets")
    found = []
    for folder, _dirs, files in os.walk(root):
        if "questions.json" not in files:
            continue
        rel = os.path.relpath(folder, root).replace(os.sep, "/")
        try:
            with open(os.path.join(folder, "questions.json"), encoding="utf-8") as f:
                doc = json.load(f)
            title, n = str(doc.get("title", rel)), len(doc["questions"])
        except (OSError, ValueError, KeyError, TypeError):
            continue
        answered = 0
        try:
            with open(os.path.join(answers_dir(rel), "answers.json"), encoding="utf-8") as f:
                answered = len(json.load(f)["answers"])
        except (OSError, ValueError, KeyError):
            pass
        found.append((rel, title, n, answered, os.path.getmtime(folder)))
    found.sort(key=lambda s: -s[4])
    return [s[:4] for s in found]


class Handler(BaseHTTPRequestHandler):
    """Static set files, the set list, and the answers and upload endpoints."""
    server_version = "nornir-review-kit"

    def _send(self, code: int, data: bytes, content_type: str) -> None:
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def _json(self, code: int, body: dict) -> None:
        self._send(code, json.dumps(body).encode("utf-8"), "application/json")

    def _body(self, limit: int) -> bytes:
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0 or length > limit:
            raise BadRequest("body too large or empty")
        return self.rfile.read(length)

    def do_HEAD(self) -> None:
        self.do_GET()

    def do_GET(self) -> None:
        url = urlparse(self.path)
        path = unquote(url.path)
        try:
            if path == "/_review/answers":
                set_path = check_set_path(parse_qs(url.query).get("set", [None])[0])
                question_ids(set_path)
                try:
                    with open(os.path.join(answers_dir(set_path), "answers.json"), encoding="utf-8") as f:
                        return self._json(200, json.load(f))
                except FileNotFoundError:
                    return self._json(200, {"set": set_path, "answers": {}})
            if path == "/":
                return self._index()
            return self._static(path)
        except BadRequest as e:
            return self._json(404 if str(e) == "not found" else 400, {"error": str(e)})

    def _index(self) -> None:
        rows = "".join(f"<li><a href='/{html.escape(p)}/'>{html.escape(t)}</a> <small>{html.escape(p)} · "
                       f"{a} of {n} answered</small></li>" for p, t, n, a in list_sets())
        page = ("<!doctype html><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>"
                "<title>Review sets</title><style>body{font:15px/1.6 system-ui,sans-serif;margin:16px;"
                "color-scheme:light dark}small{color:gray}</style><h1>Review sets</h1><ul>"
                f"{rows or '<li>none yet</li>'}</ul>")
        self._send(200, page.encode("utf-8"), "text/html; charset=utf-8")

    def _static(self, path: str) -> None:
        parts = [p for p in path.split("/") if p]
        if ".." in parts:
            raise BadRequest("not found")
        whole = "/".join(parts)
        if not path.endswith("/") and SET_RE.match(whole) and os.path.isfile(os.path.join(set_dir(whole), "index.html")):
            self.send_response(301)
            self.send_header("Location", path + "/")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        if path.endswith("/"):
            parts.append("index.html")
        set_path, name = "/".join(parts[:-1]), parts[-1] if parts else ""
        if not SET_RE.match(set_path) or not FILE_RE.match(name):
            raise BadRequest("not found")
        file = os.path.join(set_dir(set_path), name)
        try:
            with open(file, "rb") as f:
                data = f.read()
        except OSError as e:
            raise BadRequest("not found") from e
        self._send(200, data, mimetypes.guess_type(name)[0] or "application/octet-stream")

    def do_POST(self) -> None:
        if urlparse(self.path).path != "/_review/answers":
            return self._json(404, {"error": "not found"})
        try:
            body = json.loads(self._body(MAX_BODY))
            if not isinstance(body, dict):
                raise BadRequest("body must be an object")
            set_path = check_set_path(body.get("set"))
            answers = check_answers(body.get("answers"), question_ids(set_path))
        except (ValueError, BadRequest) as e:
            return self._json(400, {"error": str(e)})
        save_answers(set_path, answers, self.client_address[0])
        self._json(200, {"saved": len(answers)})

    def do_PUT(self) -> None:
        path = unquote(urlparse(self.path).path)
        prefix = "/_review/sets/"
        if not path.startswith(prefix):
            return self._json(404, {"error": "not found"})
        try:
            set_path = check_set_path(path[len(prefix):].strip("/"))
            count = install_set(set_path, self._body(MAX_SET_ZIP))
        except BadRequest as e:
            return self._json(400, {"error": str(e)})
        self._json(200, {"set": set_path, "files": count, "url": f"/{set_path}/"})


def main() -> None:
    """Serve until stopped."""
    global DATA
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--data", default=os.environ.get("REVIEW_KIT_DATA", "/data"))
    p.add_argument("--port", type=int, default=int(os.environ.get("REVIEW_KIT_PORT", "8097")))
    p.add_argument("--host", default="0.0.0.0")
    args = p.parse_args()
    DATA = args.data
    os.makedirs(os.path.join(DATA, "sets"), exist_ok=True)
    os.makedirs(os.path.join(DATA, "answers"), exist_ok=True)
    print(f"review kit: {args.host}:{args.port}, data {DATA}", flush=True)
    ThreadingHTTPServer((args.host, args.port), Handler).serve_forever()


if __name__ == "__main__":
    main()
