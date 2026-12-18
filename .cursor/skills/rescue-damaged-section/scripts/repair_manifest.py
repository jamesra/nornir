"""Keep the accepted-files table inside a section's RepairNotes.md in step with the files.

usage: repair_manifest.py init <RepairNotes.md> --base FOLDER             add the empty table block and Base line
       repair_manifest.py add <RepairNotes.md> <file> --role ROLE --why TEXT   add a row (or replace the row of that file)
       repair_manifest.py update <REPAIR.md> [file ...]                   rehash the named rows (all rows if none named)
       repair_manifest.py verify <REPAIR.md> [--role ROLE ...] [--installed ROLE=PATH ...] [--xml CHANNEL_VolumeData.xml]
       repair_manifest.py unlisted <REPAIR.md> <folder>                   list files in folder that are not in the table

RepairNotes.md has a line "Base: <folder>" and one table between the markers below; paths in the table are relative to
Base. `verify` exits 1 if a listed file is missing or its SHA-256 differs from the table (run it before an install),
and with --installed also checks that the installed file's hash equals the accepted file's. With --xml (needs the
nornir venv) each translated / grid / prune row is compared with the channel VolumeData.xml node of that name: it
prints "installed" when the node's Checksum equals nornir's checksum of the accepted file, else "NOT INSTALLED" (the
XML stays the live record of node files; the table holds what the XML cannot). `unlisted` only lists; it
never deletes (delete non-authoritative files by exact path)."""
import argparse
import datetime
import hashlib
import os
import re
import sys
import xml.etree.ElementTree as ET

BEGIN, END = "<!-- repair-files:begin -->", "<!-- repair-files:end -->"
HEADER = ["File", "Role", "SHA-256", "Updated", "Why"]


def sha256(path: str) -> str:
    """SHA-256 of a file, read in chunks."""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def load(path: str) -> tuple[str, str, list[list[str]], str]:
    """Return (text before the table, Base folder, rows, text after the table)."""
    text = open(path, encoding="utf-8", newline="").read()
    m = re.search(re.escape(BEGIN) + r"\r?\n(.*?)" + re.escape(END), text, re.S)
    if not m:
        sys.exit(f"{path}: no {BEGIN} ... {END} block")
    base = re.search(r"^Base:\s*(.+?)\s*$", text, re.M)
    if not base:
        sys.exit(f"{path}: no 'Base: <folder>' line")
    rows = []
    for line in m.group(1).splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) == 5 and cells[0] not in ("File", "---") and not set(cells[0]) <= {"-"}:
            rows.append(cells)
    return text[:m.start()], base.group(1), rows, text[m.end():]


def save(path: str, before: str, rows: list[list[str]], after: str) -> None:
    """Rewrite the table block; everything else in the file is left byte for byte."""
    nl = "\r\n" if "\r\n" in before + after else "\n"  # keep the file's own line endings
    lines = [BEGIN, "| " + " | ".join(HEADER) + " |", "|" + "---|" * len(HEADER)]
    lines += ["| " + " | ".join(r) + " |" for r in sorted(rows, key=lambda r: (r[1], r[0]))]
    open(path, "w", encoding="utf-8", newline="").write(before + nl.join(lines) + nl + END + after)


def init(path: str, base: str) -> None:
    """Append the table block and Base line to a notes file that has none; the rest of the file is untouched."""
    text = open(path, encoding="utf-8", newline="").read() if os.path.exists(path) else ""
    if BEGIN in text:
        sys.exit(f"{path}: already has the accepted-files block")
    nl = "\r\n" if "\r\n" in text else "\n"
    block = nl.join(["", "## Accepted files", f"Base: {base}", BEGIN, "| " + " | ".join(HEADER) + " |",
                     "|" + "---|" * len(HEADER), END, ""])
    open(path, "w", encoding="utf-8", newline="").write(text.rstrip("\r\n") + nl + block)
    print("added the accepted-files block to", path)


def main() -> None:
    """Dispatch the subcommand."""
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    i = sub.add_parser("init"); i.add_argument("md"); i.add_argument("--base", required=True)
    a = sub.add_parser("add"); a.add_argument("md"); a.add_argument("file"); a.add_argument("--role", required=True); a.add_argument("--why", required=True)
    u = sub.add_parser("update"); u.add_argument("md"); u.add_argument("files", nargs="*")
    v = sub.add_parser("verify"); v.add_argument("md"); v.add_argument("--role", action="append"); v.add_argument("--installed", action="append", default=[]); v.add_argument("--xml")
    n = sub.add_parser("unlisted"); n.add_argument("md"); n.add_argument("folder")
    args = p.parse_args()
    if args.cmd == "init":
        init(args.md, args.base); return
    before, base, rows, after = load(args.md)
    today = datetime.date.today().isoformat()
    if args.cmd == "add":
        rel = os.path.relpath(os.path.join(base, args.file) if not os.path.isabs(args.file) else args.file, base).replace("\\", "/")
        rows = [r for r in rows if r[0] != rel] + [[rel, args.role, sha256(os.path.join(base, rel)), today, args.why]]
        save(args.md, before, rows, after); print("added", rel)
    elif args.cmd == "update":
        todo = {f.replace("\\", "/") for f in args.files}
        for r in rows:
            if not todo or r[0] in todo:
                new = sha256(os.path.join(base, r[0]))
                if new != r[2]:
                    print("updated", r[0], r[2][:12], "->", new[:12]); r[2], r[3] = new, today
        save(args.md, before, rows, after)
    elif args.cmd == "verify":
        bad = 0
        for r in rows:
            if args.role and r[1] not in args.role:
                continue
            f = os.path.join(base, r[0])
            if not os.path.exists(f):
                print("MISSING", r[0]); bad += 1
            elif sha256(f) != r[2]:
                print("MISMATCH", r[0], "table", r[2][:12], "file", sha256(f)[:12]); bad += 1
        for spec in args.installed:
            role, path = spec.split("=", 1)
            want = {r[2] for r in rows if r[1] == role}
            got = sha256(path)
            if got not in want:
                print("INSTALLED DIFFERS", role, path, got[:12]); bad += 1
        if args.xml:
            from nornir_imageregistration.files.mosaicfile import MosaicFile  # lazy: the other commands need no nornir venv
            node_name = {"translated": ("Translated_Prune", "Translated_Stage"), "grid": ("Grid",), "prune": ("Prune",)}
            nodes = {t.get("Name"): t.get("Checksum") for t in ET.parse(args.xml).getroot().iter("Transform")}
            for r in rows:
                if r[1] in node_name and (not args.role or r[1] in args.role):
                    node = next((n for n in node_name[r[1]] if n in nodes), None)
                    got = MosaicFile.LoadChecksum(os.path.join(base, r[0]))
                    print(("installed" if node and nodes[node] == got else "NOT INSTALLED"), r[1], r[0], "node", node)
        print("verify:", "FAILED" if bad else "ok"); sys.exit(1 if bad else 0)
    elif args.cmd == "unlisted":
        listed = {os.path.normpath(os.path.join(base, r[0])) for r in rows}
        for root, _, files in os.walk(args.folder):
            for name in sorted(files):
                full = os.path.normpath(os.path.join(root, name))
                if full not in listed:
                    print(full)


if __name__ == "__main__":
    main()
