---
name: nornir-improve-loop
description: >-
  Claude Code launcher for the Nornir improvement loop: a timed loop over the whole
  monorepo that makes one refactoring, bug-fix, test, performance, docs, architecture,
  or XML-to-SQLite metadata-port change per wake, gated by tests and benchmarks,
  committed in the owning submodule when green with the umbrella pointer bumped, and
  dated review reports. Formats read outside Nornir are proposal-only. Only for when
  the user runs /nornir-improve-loop; never start it for another task.
disable-model-invocation: true
argument-hint: "[run length, e.g. 12h] [sleep between wakes, e.g. 10m]"
---

# Nornir improvement loop (Claude Code stub)

Arguments given: `$ARGUMENTS`

The loop is single-sourced in `D:\src\git\nornir\.cursor\skills\nornir-improve-loop\`. Read its `SKILL.md` in full and follow it; its section **Claude Code** replaces the Cursor mechanics (Launch steps 1 and 7, the subagent mechanics in **Each wake**, and **Model routing**). Every other file the loop names (`protected.md`, `categories.md`, `gates.md`, `docs.md`, `core/`, ...) is in that folder. A prompt that names this folder as `Skill folder:` means that one.

This is a stub, not an adapter or a copy: Claude Code needs a `SKILL.md` here for the slash command, and a junction is not used because git follows junctions (it would track the target's files twice) and the Linux dev container cannot resolve one. Keep Claude-specific text in the `.cursor` files, not here.

Drift check: the sections named above (Claude Code, Launch, Each wake, Model routing) must exist in that `SKILL.md`.
