"""Talk to the review service: submit a batch, read answers, withdraw, finalize, describe volumes and projects.

usage:
  review_client.py submit <batch folder | batch.json>          upload {"file"} images, submit; writes ids.json
  review_client.py answers [--since N] [--batch B] [--volume V] [--project P] [--owner O] [--wait] [--context]
                                                               --context: each answer with its question's payload
  review_client.py mine <owner> [--all]                         answered (not yet applied) and open questions
  review_client.py applied <owner> <qid> ... [--note N]         mark answers applied, so no session applies them twice
  review_client.py status <batch>                              open / answered counts and each latest answer
  review_client.py withdraw <qid> ...
  review_client.py finalize <volume> <transform kind> <transform name> --sections 11[,12]   (--sections "" volume-wide)
  review_client.py volume <name> <title> <description>
  review_client.py project <name> <title> <goal> [--volume V] [--done]
  review_client.py pyre-stos <local .stos>                     name its images by web address, upload the .stos; print "pyre"
  review_client.py stos-answer <qid> <out .stos>               write the registered .stos with your own paths again

Register in Pyre: a question with "pyre": {"file": "<local .stos>"} in a submitted batch (or the object pyre-stos
prints) gets an "Open in Pyre" link. Images and masks are named by the volume's own web address (SERVED_ROOTS), never
uploaded as blobs (James, 2026-12-02); only the .stos text is uploaded. Pyre downloads the .stos, images and masks, and File > Submit to Review answers
"registered" with the .stos. stos-answer maps its URLs back to the paths recorded in pyre.paths.

The server is REVIEW_KIT_URL, default http://192.168.0.6:8097 (the workstation's LAN address; review.codepharm.net
once it resolves). Hosts that can't reach it (build2) use the storage2 relay instead: copy the batch folder to
claude-transfer/review/inbox/<batch>/, write READY last, and read
http://rogue1.codepharm.net/_nornir_work/review-relay/<batch>.json (errors: <batch>.error.txt).
Formats: https://github.com/jamesra/agent-hub/blob/main/review-kit/README.md (agent-hub repo).
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

SERVER = os.environ.get("REVIEW_KIT_URL", "http://192.168.0.6:8097").rstrip("/")
CONTENT_TYPES = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".gif": "image/gif",
                 ".webp": "image/webp", ".svg": "image/svg+xml", ".pdf": "application/pdf",
                 ".tif": "image/tiff", ".tiff": "image/tiff"}
STOS_ROLES = {0: "control image", 1: "mapped image", 8: "control mask", 9: "mapped mask"}
# Local volume roots and the web address that serves them (James, 2026-12-02: volume data has a web address; the
# volume's about.xml or the identity server name it). /storage4 is Y:\Volumes inside the build containers.
SERVED_ROOTS = [(r"^[A-Za-z]:[\\/]Volumes[\\/]", "http://rogue1.codepharm.net/"),
                (r"^/storage4/", "http://rogue1.codepharm.net/"),
                (r"^[\\/]{2}(storage2[^\\/]*|10\.227\.66\.232)[\\/]Data[\\/]Volumes[\\/]", "https://storage2.connectomes.pitt.edu/")]


def served_url(path: str) -> str:
    """The web address of a file under a served volume root; SystemExit for any other path."""
    for pattern, base in SERVED_ROOTS:
        m = re.match(pattern, path)
        if m:
            return base + urllib.parse.quote(path[m.end():].replace("\\", "/"))
    raise SystemExit(f"{path} is not under a served volume root ({', '.join(b for _, b in SERVED_ROOTS)}); "
                     "put the images where a volume web server serves them, not in blobs")


MAX_BLOB = 64 * 1024 * 1024  # agent-hub review-kit/server/review_service.py MAX_BLOB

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
    except urllib.error.URLError as e:
        raise SystemExit(f"{SERVER} unreachable ({e.reason}); from build2 use the storage2 relay (see the usage)") from e


def stos_path_lines(lines: list[str]) -> list[int]:
    """Indexes of a .stos file's image and mask lines (as nornir_imageregistration StosFile.Load reads them)."""
    if len(lines) < 7:
        raise SystemExit("not a .stos file (fewer than 7 lines)")
    out = [0, 1]
    if len(lines) > 9 and lines[7].strip() == "two_user_supplied_masks:":
        out += [8, 9]
    elif len(lines) > 8:
        out += [8] + ([9] if len(lines) > 9 else [])
    return out


def pyre_stos(local_stos: str) -> dict:
    """Name a .stos's images and masks by their web address, upload that copy; return the question's "pyre".

    pyre.paths maps each URL to the file's absolute local path, for stos_answer().
    """
    local_stos = os.path.abspath(local_stos)
    with open(local_stos, encoding="utf-8") as f:
        lines = f.read().splitlines()
    paths: dict[str, str] = {}
    for i in stos_path_lines(lines):
        path = os.path.normpath(os.path.join(os.path.dirname(local_stos), lines[i].strip()))
        if not os.path.isfile(path):
            raise SystemExit(f"{STOS_ROLES[i]} {path}: no such file")
        url = served_url(path)
        lines[i] = url
        paths[url] = path
    blob = call("/api/blobs", ("\n".join(lines) + "\n").encode("utf-8"), ctype="application/x-stos")["blob"]
    name = re.sub(r"[^A-Za-z0-9._\-]+", "_", os.path.basename(local_stos))[:200]
    return {"stos": {"blob": blob, "name": name}, "paths": paths}


def stos_answer(qid: str, out: str) -> None:
    """Write the .stos of a "registered" answer with each image and mask URL replaced by the asking session's path.

    Paths are written relative to the output folder when they can be (as Pyre and StosFile.Save do).
    """
    q = call(f"/api/questions/{qid}")
    latest = q.get("latest") or {}
    if latest.get("answer") != "registered":
        raise SystemExit(f"{qid}: latest answer is {latest.get('answer')!r}, not 'registered'")
    paths = (q.get("pyre") or {}).get("paths") or {}
    lines = latest["data"]["stos"].splitlines()
    out = os.path.abspath(out)
    for i in stos_path_lines(lines):
        url = lines[i].strip()
        if url not in paths:
            raise SystemExit(f"{qid}: the {STOS_ROLES[i]} {url} is not in pyre.paths; map it by hand")
        try:
            lines[i] = os.path.relpath(paths[url], os.path.dirname(out))
        except ValueError:  # another drive
            lines[i] = paths[url]
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    print(f"{qid}: wrote {out} (from {latest.get('data', {}).get('via', 'pyre')}, {latest.get('at')})")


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
                    size = os.path.getsize(os.path.join(folder, name))
                    if size > MAX_BLOB:
                        # the service refuses it before reading, which shows up here only as a broken pipe
                        raise SystemExit(f"{name} is {size >> 20} MB; the review service takes images up to "
                                         f"{MAX_BLOB >> 20} MB. Render it coarser (larger ds) or crop it.")
                    with open(os.path.join(folder, name), "rb") as fh:
                        ctype = CONTENT_TYPES[os.path.splitext(name)[1].lower()]
                        uploaded[name] = call("/api/blobs", fh.read(), ctype=ctype)["blob"]
                q["images"][key] = {"blob": uploaded[name]}
        if "file" in (q.get("pyre") or {}):
            q["pyre"] = pyre_stos(os.path.join(folder, q["pyre"]["file"]))
    r = call("/api/batch", batch)
    with open(os.path.join(folder, "ids.json"), "w", encoding="utf-8") as f:
        json.dump(r["ids"], f)
    print(f"{len(r['ids'])} questions, {len(uploaded)} images uploaded; ids in {os.path.join(folder, 'ids.json')}")
    for qid, url in zip(r["ids"], r["urls"], strict=True):
        print(f"  {qid}  {SERVER}{url}")
    # the service supersedes older open questions whose tiles a new one covers; partial overlaps are yours to resolve
    for qid, old in (r.get("superseded") or {}).items():
        print(f"  {qid} supersedes {', '.join(old)}")
    for qid, olds in (r.get("overlaps") or {}).items():
        for old, items in olds.items():
            print(f"  WARNING {qid} shares {len(items)} tile(s) with open {old} ({', '.join(items[:5])}); "
                  f"withdraw or supersede one so James isn't asked twice")
    if not isinstance(batch, list):
        names = {q.get("project") for q in questions}
        for name in sorted(n for n in names if n):
            print(f"answer in order: {SERVER}/next?project={name}")


def answers(args: argparse.Namespace) -> None:
    """Print answers after a cursor as JSON lines; with --wait, until every question of --batch is closed."""
    filters = "".join(f"&{k}={urllib.parse.quote(getattr(args, k))}" for k in ("batch", "volume", "project", "owner") if getattr(args, k))
    if args.context:
        filters += "&context=1"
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


def mine(owner: str, show_all: bool = False) -> None:
    """A session's queue: its answered questions not yet applied (to act on), then its open ones.

    Run at session start (rule Review-queue-on-start). Mark each answer done with `applied` once acted on; an applied
    question comes back when James answers it again. --all also lists the applied ones.
    """
    qs = call(f"/api/questions?owner={urllib.parse.quote(owner)}")["questions"]
    todo = lambda q: show_all or not q.get("applied") or q["applied"]["stale"]
    done = sum(1 for q in qs if q["status"] == "answered" and not todo(q))
    answered = [q for q in qs if q["status"] == "answered" and todo(q)]
    open_qs = [q for q in qs if q["status"] == "open"]
    print(f"{owner}: {len(answered)} answered to act on, {done} applied, {len(open_qs)} open ({sum(q['held'] for q in open_qs)} held)")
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
    a.add_argument("--context", action="store_true", help="include each question's payload")
    sub.add_parser("status").add_argument("batch")
    m = sub.add_parser("mine")
    m.add_argument("owner", help="this session's name, as ListAgents shows it")
    m.add_argument("--all", action="store_true", help="also the answers already marked applied")
    ap = sub.add_parser("applied")
    ap.add_argument("owner", help="this session's name")
    ap.add_argument("ids", nargs="+")
    ap.add_argument("--note", help="what was done (e.g. the commit or layout file)")
    sub.add_parser("withdraw").add_argument("ids", nargs="+")
    f = sub.add_parser("finalize")
    for k in ("volume", "kind", "name"):
        f.add_argument(k)
    # transform names repeat across sections (Grid.mosaic everywhere): finalize only the given sections' questions
    f.add_argument("--sections", required=True, help='comma-separated section numbers; "" for a volume-wide transform')
    v = sub.add_parser("volume")
    for k in ("name", "title", "description"):
        v.add_argument(k)
    pr = sub.add_parser("project")
    for k in ("name", "title", "goal"):
        pr.add_argument(k)
    pr.add_argument("--volume")
    pr.add_argument("--done", action="store_true")
    sub.add_parser("pyre-stos").add_argument("stos")
    sa = sub.add_parser("stos-answer")
    sa.add_argument("qid")
    sa.add_argument("out")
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
        mine(args.owner, args.all)
    elif args.cmd == "applied":
        for qid in args.ids:
            print(call(f"/api/questions/{qid}/applied", {"by": args.owner, **({"note": args.note} if args.note else {})}))
    elif args.cmd == "withdraw":
        for qid in args.ids:
            print(call(f"/api/questions/{qid}/withdraw", {}))
    elif args.cmd == "finalize":
        sections = [int(x) for x in args.sections.split(",") if x.strip()]
        print(call("/api/finalize", {"volume": args.volume, "sections": sections,
                                     "transform": {"kind": args.kind, "name": args.name}}))
    elif args.cmd == "pyre-stos":
        print(json.dumps({"pyre": pyre_stos(args.stos)}, indent=1))
    elif args.cmd == "stos-answer":
        stos_answer(args.qid, args.out)
    elif args.cmd == "volume":
        print(call(f"/api/volumes/{args.name}", {"title": args.title, "description": args.description}, "PUT"))
    elif args.cmd == "project":
        body = {"title": args.title, "goal": args.goal, "status": "done" if args.done else "active"}
        if args.volume:
            body["volume"] = args.volume
        print(call(f"/api/projects/{args.name}", body, "PUT"))


if __name__ == "__main__":
    main()
