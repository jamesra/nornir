"""Nornir's import-graph extractor and rule-check runner for the Architecture track (core/architecture.md).

Usage, with the umbrella venv's Python:

    python -I architecture.py graph <out.json>   # write the graph (.loop/architecture-graph.json); print a summary
    python -I architecture.py check              # run the umbrella's .importlinter contracts

Exit codes: 0 ok; 1 a contract is broken; 2 import-linter (grimp) is not installed; 3 the umbrella has no
``.importlinter`` yet (no rule check: an A3 candidate). On 2 or 3 the caller skips the gate with a note.

Nodes are the repo's own top-level packages: every folder with an ``__init__.py`` directly inside a ``nornir-*``
submodule or ``dm4``, except tests, scripts, benchmarks, docs and build output. Their folders go on ``sys.path`` so
packages not installed in the venv still resolve.
"""

from __future__ import annotations

import datetime
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

ROOT: Path = Path(__file__).resolve().parents[3]
CONFIG: Path = ROOT / ".importlinter"
NOT_PACKAGES: frozenset[str] = frozenset({"tests", "scripts", "benchmarks", "docs", "build"})
FILES_PER_EDGE: int = 5


def discover_packages() -> dict[str, Path]:
    """Return {top-level package: the submodule folder holding it} and put those folders on sys.path."""
    found: dict[str, Path] = {}
    for folder in sorted(ROOT.glob("nornir-*")) + [ROOT / "dm4"]:
        for init in sorted(folder.glob("*/__init__.py")):
            name = init.parent.name
            if name not in NOT_PACKAGES:
                found[name] = folder
        if str(folder) not in sys.path:
            sys.path.append(str(folder))
    return found


def module_file(module: str, folder: Path) -> str:
    """Return the umbrella-relative path of ``module``'s source file under ``folder``."""
    base = folder.joinpath(*module.split("."))
    path = base / "__init__.py" if base.is_dir() else base.with_suffix(".py")
    return path.relative_to(ROOT).as_posix()


def build_graph(packages: dict[str, Path]) -> dict[str, Any]:
    """Return nodes, package-level edges with referencing files, and package and subpackage cycles."""
    import grimp

    # Runtime imports only, matching exclude_type_checking_imports in .importlinter: an import under
    # `if TYPE_CHECKING:` never runs, so it cannot form a runtime cycle.
    graph = grimp.build_graph(*packages, include_external_packages=False, exclude_type_checking_imports=True,
                              cache_dir=None)
    counts: Counter[tuple[str, str]] = Counter()
    files: dict[tuple[str, str], set[str]] = defaultdict(set)
    sub_pairs: dict[str, set[tuple[str, str]]] = defaultdict(set)
    for module in graph.modules:
        src = module.split(".")
        for imported in graph.find_modules_directly_imported_by(module):
            dst = imported.split(".")
            if dst[0] != src[0]:
                counts[(src[0], dst[0])] += 1
                files[(src[0], dst[0])].add(module_file(module, packages[src[0]]))
            elif len(src) > 1 and len(dst) > 1 and src[1] != dst[1]:
                sub_pairs[src[0]].add((src[1], dst[1]))
    package_cycles = sorted([a, b] for a, b in counts if (b, a) in counts and a < b)
    subpackage_cycles = {
        pkg: sorted([f"{pkg}.{a}", f"{pkg}.{b}"] for a, b in pairs if (b, a) in pairs and a < b)
        for pkg, pairs in sorted(sub_pairs.items())
    }
    return {
        "graphAt": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
        "nodes": [
            {"name": p, "folder": f.relative_to(ROOT).as_posix(),
             "modules": sum(1 for m in graph.modules if m.split(".")[0] == p)}
            for p, f in sorted(packages.items())
        ],
        "edges": [
            {"from": s, "to": d, "imports": n, "files": sorted(files[(s, d)])[:FILES_PER_EDGE]}
            for (s, d), n in sorted(counts.items())
        ],
        "cycles": package_cycles,
        "subpackageCycles": {pkg: c for pkg, c in subpackage_cycles.items() if c},
    }


def main(argv: list[str]) -> int:
    """Run the ``graph`` or ``check`` command and return the exit code."""
    if len(argv) < 2 or argv[1] not in ("graph", "check") or (argv[1] == "graph" and len(argv) < 3):
        print(__doc__, file=sys.stderr)
        return 64
    try:
        import grimp  # noqa: F401
        from importlinter import cli
    except ImportError:
        print("SKIPPED: import-linter is not installed in this Python", file=sys.stderr)
        return 2
    packages = discover_packages()
    if argv[1] == "graph":
        result = build_graph(packages)
        out = Path(argv[2])
        tmp = out.with_suffix(out.suffix + ".tmp")
        tmp.write_text(json.dumps(result, indent=1) + "\n", encoding="utf-8")
        tmp.replace(out)
        print(json.dumps({"graphAt": result["graphAt"], "nodes": len(result["nodes"]), "edges": len(result["edges"]),
                          "cycles": result["cycles"]}))
        return 0
    if not CONFIG.exists():
        print(f"NO RULES: {CONFIG} does not exist yet (Architecture candidate A3)", file=sys.stderr)
        return 3
    return cli.lint_imports(config_filenames=(str(CONFIG),), no_cache=True, no_logo=True)


if __name__ == "__main__":
    sys.exit(main(sys.argv))
