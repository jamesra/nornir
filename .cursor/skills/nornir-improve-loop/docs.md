# Documentation: Nornir deltas

Read by the implementer on every wake that edits code, scripts, or docs, and by the scout on Docs wakes, after
[core/docs-standard.md](core/docs-standard.md) (the Diátaxis reader model, the rules for every page, the Docs-track
candidates). This file adds what is specific to Nornir; where the two disagree, this file wins. Policy stays in
[nornir-documentation](../nornir-documentation/SKILL.md) (build and deploy) and
[Documentation-and-monodoc](../../rules/Documentation-and-monodoc.mdc) (monodoc layout, RST vs MyST, short package
READMEs, Pyre in-app help); this file only links to them.

## Code documentation

Python: PEP 257 docstrings per [python-standards](../../rules/python-standards.mdc) (Sphinx autodoc reads them for
`docs/api/`). PowerShell: comment-based help per [powershell-scripts](../../rules/powershell-scripts.mdc). Pipelines:
each `Pipelines.xml` pipeline's `Help` text is what `nornir-build <Name> --help` prints; `Pipelines.xml` is protected,
so a missing or wrong help text is a proposal.

## Readers and where pages live

Readers are lab members who build volumes (TEM operators), Pyre users who fix registrations, operators who deploy
build hosts and containers, and developers of the `nornir-*` packages.

**New tutorial, how-to and explanation pages go on the umbrella docs site**, not in `docs/` (James, 2026-12-05, via
the docs editor session): repo `jamesra/connectomes-docs` (`D:\src\git\connectomes-docs`, branch `main`, served at
https://connectomes.pitt.edu/), under `source/`, each with `page-kind:` front matter. Reference (package API,
Pipelines.xml, CLI, deploy configuration) and `docs/decisions/` stay in nornir next to the code. Moving an existing
page is one change: remove it from `docs/`, leave a link to its new place, and update
`source/reference/what-lives-where.md` in connectomes-docs. The tables below list where existing pages are today.

| Kind | Where |
|------|-------|
| Tutorial | new: connectomes-docs `source/`; existing, now on connectomes-docs (`D:\src\git\connectomes-docs\source\how-to\`): [Get started with Nornir](https://connectomes.pitt.edu/how-to/get-started-with-nornir.html), [Build a volume](https://connectomes.pitt.edu/how-to/build-a-volume.html) (a first volume end to end, on a fixture volume); `docs/start.rst` and `docs/guides/build_volume.rst` are stubs |
| How-to | new: connectomes-docs `source/`; existing: connectomes-docs `source/how-to/` ([how-to index](https://connectomes.pitt.edu/how-to/index.html), one task per page; Nornir guides there are stubs in `docs/guides/`), `docs/deployment/` (one host or stack task per page) |
| Reference | `docs/pipelines.rst` (pipeline catalogue), `docs/api/` (autodoc), `docs/packages/` (one page per package), `docs/deployment/configuration_reference.rst`, `docs/docker/` |
| Explanation | new: connectomes-docs `source/`; existing: `docs/concepts.rst` (glossary), `docs/overview_alignment_theory.rst`, `docs/performance/`; the architecture component page `docs/architecture.rst` stays here, C4 context and container pages are on connectomes-docs (categories.md Architecture); `docs/decisions/` (decision records) stays here |

Add a file only when none of these fits. Index pages say which kind each linked page is. Package `README.md` files
stay short landing pages (the rule); never grow them into guides.

## Terms

The glossary in `docs/concepts.rst` is the source: block, section (slice), channel, filter, tile, mosaic, pyramid
level, prune, slice-to-slice (STOS), blob, grid (mesh), center section, slice-to-volume, VikingXML. Use each in that
sense only; a new term gets a glossary entry in the same commit.

## Decision records

`docs/decisions/NNNN-short-slug.md` (MyST; `docs/conf.py` already loads `myst_parser`), listed by the glob toctree in
`docs/decisions/index.md`, per [core/decision-records.md](core/decision-records.md). Create the folder and `index.md`
with the first record and link the index from the root toctree in `docs/index.rst`. A decision about an algorithm,
formula, or measurement also gets its entry in `docs/publication_notes.md` (the user-level `publication-notes` skill).

## Doc checks

From `$ROOT`, with the Sphinx stack from `docs/requirements.txt` in `$PY` (absent: skip and record
`docs: not run (no Sphinx)`). Output goes under `$TESTOUTPUTPATH`, never `docs/_build` in a wake:

- **Build:** `$PY -m sphinx -b html -q docs <out>/html`; compare the warning lines that name changed pages before and
  after: no new warning.
- **Links:** `$PY -m sphinx -b linkcheck docs <out>/linkcheck`; record failures in `docsBaseline`. Links into hosts the
  workstation cannot reach (lab VLAN, storage servers) are recorded once as unreachable, not as failures.
- **Doctest:** `sphinx.ext.doctest` is not enabled in `docs/conf.py`. Docstring examples (`>>>`) in a touched module
  run with `$PY -m pytest --doctest-modules <file>`. Enabling the Sphinx builder is a candidate when a page gains
  runnable Python.
- **Commands:** every `nornir-build`, `nornir-*` entry point, or script command a change adds or edits runs once
  against a `TESTINPUTPATH` fixture volume copied to `$TESTOUTPUTPATH` (gates.md: never write into fixtures or real
  volumes). A command that needs a real volume, a GPU, the NAS, or a deployed host is marked in the page as not checked
  by the loop, with the reason.

## Nornir Docs-track candidates

Categories 20-22 in [categories.md](categories.md):

- **20, pipeline or CLI with no worked example** (core candidate 5): a pipeline in `docs/pipelines.rst` or
  `Pipelines.xml`, or a `[project.scripts]` entry point, with no complete example anywhere in `docs/`. The example is
  the exact command on a fixture volume, run in the wake, with what it produced (files, a short log excerpt).
- **21, pipeline stage with no before/after figure** (core candidate 6): a stage whose effect on images is described
  only in prose (prune, mosaic, assemble, blob, section alignment, slice-to-volume). The figure is generated by a
  script kept next to it under `docs/_static/figures/<stage>/` from fixture data, so a wake can regenerate it; keep
  each image small (a few hundred KB) and never use real-volume data the lab has not published.
- **22, other Docs-track candidates:** the rest of the core list, plus: Pyre controls in `nornir-pyre/pyre/README.txt`
  that differ from the Pyre how-to [Correct a registration in Pyre](https://connectomes.pitt.edu/how-to/correct-a-registration-in-pyre.html) (source `D:\src\git\connectomes-docs\source\how-to\correct-a-registration-in-pyre.md`); `NORNIR_*` environment variables read in code but documented nowhere,
  or documented in two places; package READMEs that grew past a landing page.
