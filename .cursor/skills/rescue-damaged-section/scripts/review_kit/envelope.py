"""The review.question/1 envelope and batch file, shared by the question builders (layout_merge_batch.py,
piece_overlap_batch.py, build_questions.py), so the subject items the service supersedes by are made one way.
"""
from __future__ import annotations

MAX_ITEMS = 200  # the question schema's limit on subject.items


def subject_items(names: list[str], tiles: list[int] | None = None) -> list[str]:
    """Subject items: the names, then "tile N" for every tile (the service supersedes older questions by these)."""
    return ([str(n) for n in names] + [f"tile {int(t)}" for t in (tiles or [])])[:MAX_ITEMS]


def envelope(spec: dict, qtype: str, prompt: str, description: str, items: list[str],
             transform: dict | None = None, sections: list[int] | None = None) -> dict:
    """A question's envelope from a builder spec (batch, volume, section, project, owner, dispatcher_item, by)."""
    if not description:
        raise SystemExit(f"question {items[:3]}: 'description' is required (what it asks and why)")
    project = spec["project"]["name"] if isinstance(spec["project"], dict) else spec["project"]
    subject: dict = {"volume": spec["volume"],
                     "sections": [int(s) for s in (sections if sections is not None else [spec["section"]])],
                     "items": items}
    if transform:
        subject["transform"] = transform
    q = {"schema": "review.question/1", "type": qtype, "project": project, "batch": spec["batch"],
         "by": spec.get("by", "rescue-damaged-section"), "owner": spec.get("owner"),
         "dispatcher_item": spec.get("dispatcher_item"), "subject": subject, "prompt": prompt,
         "description": description}
    return {k: v for k, v in q.items() if v is not None}


def batch_file(spec: dict, questions: list[dict]) -> dict:
    """batch.json for review_client.py submit: the questions plus the project (title, goal, volume)."""
    out: dict = {"questions": questions}
    if isinstance(spec["project"], dict):
        p = spec["project"]
        out["projects"] = {p["name"]: {k: v for k, v in p.items() if k != "name"} | {"volume": spec["volume"]}}
    return out
