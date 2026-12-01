"""Talk to the review service: submit a batch, read answers, withdraw, finalize, describe volumes and projects.

usage:
  review_client.py submit <batch folder | batch.json>          upload {"file"} images, submit; writes ids.json
  review_client.py answers [--since N] [--batch B] [--volume V] [--project P] [--owner O] [--wait]
  review_client.py status <batch>                              open / answered counts and each latest answer
  review_client.py withdraw <qid> ...
  review_client.py finalize <volume> <transform kind> <transform name>
  review_client.py volume <name> <title> <description>
  review_client.py project <name> <title> <goal> [--volume V] [--done]

The server is REVIEW_KIT_URL, default http://192.168.0.6:8097 (the workstation's LAN address; review.codepharm.net
once it resolves). Hosts that can't reach it (build2) use the storage2 relay instead: copy the batch folder to
claude-transfer/review/inbox/<batch>/, write READY last, and read
http://rogue1.codepharm.net/_nornir_work/review-relay/<batch>.json (errors: <batch>.error.txt).
Formats: nornir-docker/review-kit/README.md.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

SERVER = os.environ.get("REVIEW_KIT_URL", "http://192.168.0.6:8097").rstrip("/")
CONTENT_TYPES = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".gif": "image/gif",
                 ".webp": "image/webp", ".svg": "image/svg+xml", ".pdf": "application/pdf"}


def call(path: str, body: object = None, method: str | None = None, ctype: str = "application/json") -> dict:
    """JSON request to the server; exit with its error message on failure."""
    data = body if isinstance(body, bytes) or body is None else json.dumps(body).encode("utf-8")
    req = urllib.request.Request(SERVER + path, data=data, headers={"Content-Type": ctype},
                                 method=method or ("POST" if data is not None else "GET"))
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        raise SystemExit(f"{method or 'POST' if data else 'GET'} {path}: {e.code} {e.read().decode('utf-8', 'replace')[:500]}") from e


def submit(target: str) -> None:
    """Upload the batch's file images as blobs, submit it, and save the ids next to batch.json."""
    folder = target if os.path.isdir(target) else os.path.dirname(os.path.abspath(target))
    with open(os.path.join(folder, "batch.json"), encoding="utf-8") as f:
        batch = json.load(f)
    questions = batch if isinstance(batch, list) else batch["questions"]
    uploaded: dict[str, str] = {}
    for q in questions:
        for key, ref in (q.get("images") or {}).items():
            if "file" in ref:
                name = ref["file"]
                if name not in uploaded:
                    with open(os.path.join(folder, name), "rb") as fh:
                        ctype = CONTENT_TYPES[os.path.splitext(name)[1].lower()]
                        uploaded[name] = call("/api/blobs", fh.read(), ctype=ctype)["blob"]
                q["images"][key] = {"blob": uploaded[name]}
    r = call("/api/batch", batch)
    with open(os.path.join(folder, "ids.json"), "w", encoding="utf-8") as f:
        json.dump(r["ids"], f)
    print(f"{len(r['ids'])} questions, {len(uploaded)} images uploaded; ids in {os.path.join(folder, 'ids.json')}")
    for qid, url in zip(r["ids"], r["urls"], strict=True):
        print(f"  {qid}  {SERVER}{url}")
    if not isinstance(batch, list):
        names = {q.get("project") for q in questions}
        for name in sorted(n for n in names if n):
            print(f"answer in order: {SERVER}/next?project={name}")


def answers(args: argparse.Namespace) -> None:
    """Print answers after a cursor as JSON lines; with --wait, until every question of --batch is closed."""
    filters = "".join(f"&{k}={getattr(args, k)}" for k in ("batch", "volume", "project", "owner") if getattr(args, k))
    since = args.since
    while True:
        r = call(f"/api/answers?since={since}{filters}")
        for a in r["answers"]:
            print(json.dumps(a))
        since = r["cursor"]
        if not args.wait:
            print(f"# next cursor: {since}", file=sys.stderr)
            return
        left = [q for q in call(f"/api/questions?batch={args.batch}")["questions"] if q["status"] == "open"]
        if not left:
            return
        time.sleep(60)


def status(batch: str) -> None:
    """Counts and latest answers of a batch."""
    qs = call(f"/api/questions?batch={batch}")["questions"]
    by: dict[str, int] = {}
    for q in qs:
        state = "held" if q["held"] and q["status"] == "open" else q["status"]
        by[state] = by.get(state, 0) + 1
        latest = q["latest"]
        text = "" if not latest else f"{latest['answer']} {json.dumps(latest.get('data', ''))} {latest.get('note', '')}"
        print(f"{q['id']} {state:10} {q['prompt'][:60]:60} {text}")
    print(by)


def mine(owner: str) -> None:
    """A session's queue: its answered questions still on the site (to act on), then its open ones.

    Run at session start (rule Review-queue-on-start). Answered questions stay listed until finalize or 7 days.
    """
    qs = call(f"/api/questions?owner={urllib.parse.quote(owner)}")["questions"]
    answered = [q for q in qs if q["status"] == "answered"]
    open_qs = [q for q in qs if q["status"] == "open"]
    print(f"{owner}: {len(answered)} answered, {len(open_qs)} open ({sum(q['held'] for q in open_qs)} held)")
    for q in answered:
        a = q["latest"] or {}
        data = f" {json.dumps(a['data'])}" if a.get("data") else ""
        note = f"\n    note (verbatim): {a['note']}" if a.get("note") else ""
        print(f"  answered {q['id']} [{q['batch']}] {q['prompt'][:70]}: {a.get('answer')}{data} at {a.get('at')}{note}")
    for q in open_qs:
        print(f"  {'held' if q['held'] else 'open'}     {q['id']} [{q['batch']}] {q['prompt'][:70]}")


def main() -> None:
    """Command line entry point."""
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("submit").add_argument("target")
    a = sub.add_parser("answers")
    a.add_argument("--since", type=int, default=0)
    for k in ("batch", "volume", "project", "owner"):
        a.add_argument("--" + k)
    a.add_argument("--wait", action="store_true")
    sub.add_parser("status").add_argument("batch")
    sub.add_parser("mine").add_argument("owner", help="this session's name, as ListAgents shows it")
    sub.add_parser("withdraw").add_argument("ids", nargs="+")
    f = sub.add_parser("finalize")
    for k in ("volume", "kind", "name"):
        f.add_argument(k)
    v = sub.add_parser("volume")
    for k in ("name", "title", "description"):
        v.add_argument(k)
    pr = sub.add_parser("project")
    for k in ("name", "title", "goal"):
        pr.add_argument(k)
    pr.add_argument("--volume")
    pr.add_argument("--done", action="store_true")
    args = p.parse_args()
    if args.cmd == "submit":
        submit(args.target)
    elif args.cmd == "answers":
        if args.wait and not args.batch:
            raise SystemExit("--wait needs --batch")
        answers(args)
    elif args.cmd == "status":
        status(args.batch)
    elif args.cmd == "mine":
        mine(args.owner)
    elif args.cmd == "withdraw":
        for qid in args.ids:
            print(call(f"/api/questions/{qid}/withdraw", {}))
    elif args.cmd == "finalize":
        print(call("/api/finalize", {"volume": args.volume, "transform": {"kind": args.kind, "name": args.name}}))
    elif args.cmd == "volume":
        print(call(f"/api/volumes/{args.name}", {"title": args.title, "description": args.description}, "PUT"))
    elif args.cmd == "project":
        body = {"title": args.title, "goal": args.goal, "status": "done" if args.done else "active"}
        if args.volume:
            body["volume"] = args.volume
        print(call(f"/api/projects/{args.name}", body, "PUT"))


if __name__ == "__main__":
    main()
