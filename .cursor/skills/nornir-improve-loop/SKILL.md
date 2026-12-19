---
name: nornir-improve-loop
description: >-
  Runs a timed improvement loop over the whole Nornir monorepo: one refactoring,
  bug-fix, test, performance, or metadata-port change per wake, gated by tests
  and benchmarks, committed in the owning submodule when green, with the umbrella
  pointer bumped and dated review reports. Alternates between the staged
  XML-to-SQLite volume-metadata port and a rotation of tracks (Python
  improvement categories, docs, architecture). File formats read outside
  Nornir are proposal-only. Use when the
  user launches this skill or a wake payload says to follow nornir-improve-loop.
disable-model-invocation: true
---

# Nornir improvement loop

Start the loop only when this skill is launched, not when this file is opened for another task. If `AGENT_LOOP_WAKE_nornir_improve` is already sleeping in this session, do not start a second copy.

Files (each subagent reads only its own, see Each wake; Task prompts carry the skill folder and ledger paths, never file bodies):

- [main-session.md](main-session.md): wake playbook for the **main** session only (context budget); after launch, main reads nothing else here.
- [protected.md](protected.md): areas the loop never edits.
- [categories.md](categories.md): hotspots, the categories (1-22 and Architecture A1-A4), the Architecture track's graph, rules and page, proposals.
- [gates.md](gates.md): this loop's deltas to the shared gates: Python traps, Hypothesis, mutmut, pyperf, test tiers, monorepo commit, publish.
- [docs.md](docs.md): this loop's deltas to the shared docs standard: readers, Sphinx page locations, terms, decision records, doc checks.
- [metadata-port.md](metadata-port.md): XML-to-SQLite metadata port stages and gates; port wakes only.
- [reports.md](reports.md): report format and learning from reverts.
- [tracker.md](tracker.md): the `jamesra/nornir-review` issue tracker: candidates from it, filing what the loop cannot fix (with version info and git heads), resolving fixed issues.
- [ledger_schema.json](ledger_schema.json): the ledger's top-level keys and the extra keys `brief` prints.
- [architecture.py](architecture.py): the import-graph extractor and `.importlinter` runner for the Architecture track.
- `core/`: GENERATED copies of the shared improvement-loop core (canonical in `D:\src\git\agent-config\improve-loop-core`; never edit here, re-sync with its `sync_improve_loop_core.py --target nornir`, `--check` reports drift):
  - [core/gates-core.md](core/gates-core.md): what every change must pass.
  - [core/docs-standard.md](core/docs-standard.md): Diátaxis reader model, rules for every page, Docs-track candidates.
  - [core/architecture.md](core/architecture.md): the Architecture track, candidates A1-A4.
  - [core/decision-records.md](core/decision-records.md): an answered decision becomes a record in the repo.
  - [core/over-engineering.md](core/over-engineering.md): finding and removing over-engineering. In nornir, look for pipeline stages, flags and Pipelines.xml arguments with one user or none, options nobody passes, helpers duplicated across `nornir-*` packages, and code for old volume formats (no legacy support is kept).
  - [core/ledger.py](core/ledger.py): the only way to read or edit the ledger (see Ledger).

The gates lean on [nornir-review-issue-fixing](../nornir-review-issue-fixing/SKILL.md), [hypothesis-testing](../hypothesis-testing/SKILL.md), [nornir-headless-unit-tests](../nornir-headless-unit-tests/SKILL.md), [nornir-debug-profiling](../nornir-debug-profiling/SKILL.md), [nornir-serial-batched-primitives](../nornir-serial-batched-primitives/SKILL.md), and the rules in [`.cursor/rules/`](../../rules/).

## Arguments

`/nornir-improve-loop [X] [Y]`: X = run length (default 24 hours), Y = sleep after each wake (default 10 minutes). Accept `30m`, `4h`, `1d`, or bare minutes. Deadline = launch time + X. Use America/Los_Angeles in messages to the user.

The deadline limits when a wake may **start**, not when it finishes. A wake that starts before the deadline picks a normal-sized candidate and runs it to the end, even past the deadline, including a publish (and Pyre installer build) its commit makes due; do not shrink candidates or skip wakes as the deadline nears. The first wake that starts after the deadline writes the `final` report.

## Environment

The loop runs on the **Windows host** or in the **Linux dev container** (`cursor-dev`, see [nornir-docker-devcontainer](../nornir-docker-devcontainer/SKILL.md)). At launch, record `environment` in the ledger: `container` if `/.dockerenv` exists or `NORNIR_WORKSPACE_STRATEGY` is set; `windows` if `$env:OS` is `Windows_NT`; anything else (native Linux or macOS) uses the `container` column, but `NORNIR_LOOP_ROOT` must be set.

Other files in this skill use these names instead of literal paths:

| Name | `windows` | `container` |
|------|-----------|-------------|
| `$ROOT`, the umbrella checkout | `d:\src\git\nornir` | `/workspace` |
| `$PY`, the Python to run tools and tests with | `$ROOT\venv\pyre314\Scripts\python.exe` | `python` from the image environment |
| `$LOOP_ROOT`, holds reports, `STEERING.md`, `.loop\ledger.json` | `$env:NORNIR_LOOP_ROOT`, else `d:\src\git\Nornir Automatic Improvement Reports` | `$NORNIR_LOOP_ROOT`, else `$TESTOUTPUTPATH/nornir-improve-loop` |
| Shell for commands | PowerShell | bash |
| Decision alert | Windows toast from PowerShell, plus chat | chat, plus a line appended to `$LOOP_ROOT/PENDING-DECISIONS.txt` |
| Mutation check | mutmut in the container if reachable, else manual | mutmut directly (`os.fork` works) |
| Pyre installer build | allowed (see gates.md Publish) | skipped and recorded as `skipped: not Windows` |

In both:

- `$LOOP_ROOT` must be outside every git repo and survive a container recreate. In the container, `$TESTOUTPUTPATH` (bind-mounted from host default `D:\nornir-test-output`) qualifies; `/workspace` and `/tmp` do not. If neither `NORNIR_LOOP_ROOT` nor `TESTOUTPUTPATH` is set, stop and raise a decision; never pick a path inside a repo. To share ledger and reports between host and container runs, set `NORNIR_LOOP_ROOT` to the same folder on both.
- **One runner per checkout.** The container bind-mounts the host checkout, so loops on both sides would edit the same files. The ledger holds `runner: { environment, host, startedAt, heartbeatAt, sleeperPid, sleeperShellId }` (the sleeper fields only with sleeper processes: Cursor's, or Claude Code's background-Bash fallback), refreshed every wake. At launch, if another runner's heartbeat is newer than `max(3 * Y minutes, 30 minutes)`, do not start; tell the user which runner holds it. A stopped loop clears `runner`.
- Prefer a **dedicated chat** so wake noise stays out of human-work threads.
- Never rely on user-level skills: `~/.cursor/skills*` is not mounted in the container (see Launch for the `loop` fallback).
- Commands are written once; translate path separators and shell syntax to the environment.
- In the container, do not change git configuration. If `git` reports `dubious ownership`, or `user.name`/`user.email` is unset, raise a decision (the user decides on `safe.directory` or an identity) and make no commits until answered.
- Host and container edits to one bind mount can show mass mode or line-ending changes. Record each repo's `git status --short` at launch as `launchDirty`; if the whole tree looks modified, stop with a decision rather than guess which edits are the loop's.

## Scope

In scope: the umbrella repo (`$ROOT`), every `nornir-*` submodule, and `dm4`, each on its checked-out branch (at the time of writing: `dev` for buildmanager, imageregistration, pyre, shared; `master` for pools, volumemodel, volumecontroller, web, dm4; `main` for docker, builddashboard). At launch the scout records each branch in the ledger and refuses to edit a submodule on a detached HEAD.

Do not edit generated files (`*.egg-info`, build output), comment code out to compile, push, or tag. Confirm the owning submodule's branch before the first edit in it. The only GitHub writes allowed are issues, comments, and labels on `jamesra/nornir-review`, as [tracker.md](tracker.md) describes.

A repo outside `$ROOT` (e.g. `D:\src\git\Sam2Trainer`) is in scope only for a run whose `STEERING.md` has a `focus:` line naming its path. The same gates apply; record it in `branches` and `launchDirty`; it commits without a pointer bump. No ledger key widens scope.

## Sync from the remote

Main runs Sync once at **Launch**; on **later wakes** the **scout** runs it, keeping fetch/merge output out of the long-lived chat. Write results to `lastSync` and `syncSkips`.

- Umbrella and each submodule: `git fetch origin`, then `git merge --ff-only @{u}` on the checked-out branch.
- Never run `git submodule update`; it detaches submodules at the umbrella-recorded pointers ([Monorepo-submodule-changes](../../rules/Monorepo-submodule-changes.mdc)).
- Fast-forward only. If a repo cannot (diverged history, or uncommitted local edits the incoming commits touch), leave it, work from the current tree, and record `{repo, reason, date}` in `syncSkips`, one entry per repo and reason (`ledger.py <ledger> upsert syncSkips repo=<r>,reason=<why> {...}` updates its date; divergence usually persists until the user reconciles it). Never stash, reset, rebase, force, or discard anything to make a pull succeed; never push.
- A branch with no upstream is skipped silently and noted once in `syncSkips`.
- If the pull touches the `candidate`'s files, the scout re-checks the candidate before the implementer runs.
- If a pull breaks a test or an import, do not fix it during Sync; it shows up at the next baseline.

## Time box

If a wake passes about 60 minutes of work without a candidate clearing the gates, revert, add it to `deferred`, and end the wake.

Long steps get their own caps (one run on 2026-10-29 took 116 minutes on a hung mutmut and a full test tier): run every test, mutation, and benchmark command in the foreground with a timeout; covering tests about 20 minutes, mutation 15 (gates.md Mutation check), a benchmark 15. Never run a package's whole test tier inside a wake; run the covering tests (the changed modules' tests plus modules importing the changed names). A command that hits its cap counts as not run, recorded as such; never re-run a hung command in the same wake.

## Launch

1. Detect the environment; check the one-runner rule. Read the `loop` skill once if available (`~/.cursor/skills-cursor/loop/SKILL.md`; absent in the container, so use the fallback below). Use the dynamic local schedule with sentinel `AGENT_LOOP_WAKE_nornir_improve`; never arm a fixed repeating sleeper.
2. Create `$LOOP_ROOT`, `.loop/ledger.json`, and `STEERING.md` if missing. If `ledger.json` is from an earlier run (`stop` is true, or `runner` is empty and its `deadline` has passed), rename it to `.loop/ledger.<startedAt date>.json` and start a fresh one, copying only `rejected`, `deferred`, `proposals`, `reworked`, `flaky`, `mirrorPending`, `countsSincePublish`, owed `pyreBuilds`, `trackerIssues`, and open `decisions` (with `answer`/`answerSource`); `wakeCount` restarts at 0. Earlier commits are found by the `Improvement-Loop:` trailer, not the old ledger. Run-specific scope or notes go in `STEERING.md`, not new ledger keys. Run Sync from the remote. Then, if `git submodule status` shows `+` for any package (checked-out commits the umbrella has not recorded), raise one decision `pointer-bumps`: list each such package and its unrecorded shas, and ask whether the loop's pointer bumps may carry them (gates.md Before commit step 3). The scout does not skip those packages; their loop commits wait for the answer before bumping.
3. Install missing dev tools into the `$PY` environment: `ruff`, `vulture`, `radon`, `pylint`, `pyright`, `pyperf`, `crosshair-tool`, `import-linter`, the Sphinx stack from `docs/requirements.txt` (doc checks, [docs.md](docs.md)), plus `mutmut` in the container. Never add them to a package `pyproject.toml` or constraints files. Container installs vanish on recreate; that is not a failure (the next launch reinstalls). Record the resolved commands in ledger `toolCommands` (test tiers, `ruff`/`pyright`/`radon`, the mutmut command, pyperf with `--copy-env` on Windows, where workers otherwise cannot import the venv; see [Performance-evidence](../../rules/Performance-evidence.mdc)); later wakes reuse them.
4. Tracker: check access to `jamesra/nornir-review`, set ledger `tracker`, create the `improve-loop` label if missing, and write the open-issue snapshot ([tracker.md](tracker.md) Access and Snapshot). No access is not a failure: run with `tracker.mode: none` and tell the user once.
5. Mutation check mode: in the container, confirm `$PY -m mutmut --version` works and set `mutationMode: "native"`. On Windows, check that the `cursor-dev` container is reachable (needed for mutmut, see [gates.md](gates.md) Mutation check); if not, set `mutationMode: "manual"` and tell the user once.
6. Build `hotspots` and the architecture graph (categories.md Architecture), run the baselines (core/gates-core.md and gates.md Test baseline: test tiers, doc checks into `docsBaseline`, architecture rules into `architecture.violations`), then run one wake immediately. Tell the user the deadline, the interval, the tracker mode, and that `STEERING.md` is read every wake (say so if it already contains `pause`).
7. Arm the next wake with:

```json
{"prompt":"Follow skill nornir-improve-loop.","deadline":"<ISO-8601>","intervalMinutes":<Y>}
```

**Fallback without the `loop` skill:** each turn, arm one one-shot background wake with `notify_on_output` matching `^AGENT_LOOP_WAKE_nornir_improve`; track its PID so stop can kill it:

```bash
sleep <seconds>
echo 'AGENT_LOOP_WAKE_nornir_improve {"prompt":"Follow skill nornir-improve-loop.","deadline":"<ISO-8601>","intervalMinutes":<Y>}'
```

On Windows PowerShell use `Start-Sleep -Seconds <seconds>` and `Write-Output` with the same line. Never leave two sleepers armed.

## Each wake

Main only schedules, relays, and talks to the user, per [main-session.md](main-session.md) (its only skill reading after launch). All work runs in fresh `generalPurpose` subagents (models per Model routing), foreground, one at a time, so main's context does not grow. Each subagent gets only the skill folder path and the ledger path and opens only the files named for its role below. **Never** paste wake history, open-decision lists, ledger JSON, or multi-paragraph "Context:" into the Task prompt; the ledger and `STEERING.md` are the memory.

1. Main: read the payload (not the `loop` skill or full `SKILL.md`); record chat decision answers into the ledger. **Do not Sync in main** after launch.
2. **Scout** (Syncs first; reads SKILL.md, protected.md, categories.md, core/over-engineering.md, tracker.md, the ledger, `STEERING.md`; metadata-port.md on port wakes; core/docs-standard.md and docs.md on Docs wakes; core/architecture.md on Architecture wakes; core/decision-records.md when `answeredWithoutRecord` is not empty; reports.md and the Baselines sections (core/gates-core.md, gates.md Test baseline) only when a report or baseline is due). Prompt exactly: `Run the scout step of skill nornir-improve-loop. Skill folder: <path>. Ledger: <path>.` In order:
   1. run Sync from the remote; write `lastSync` / `syncSkips`; refresh `runner.heartbeatAt`; close tracker issues whose fixing loop commit is now on the remote, and file up to the per-wake cap of `proposals`/`deferred` items still at `issue: null` ([tracker.md](tracker.md) Resolving and Filing; skipped when `tracker.mode` is `none`);
   2. run `core/ledger.py <ledger> brief`: it prints the wake state and the `$LOOP_ROOT/STEERING.md` directives, or `MISSING <path>` (recreate the template and treat it as no steering). Open `STEERING.md` itself only when `brief` reports guidance lines; `get` other ledger keys as needed;
   3. on `stop`, a wake starting after the deadline (`startedAfterDeadline`), or `emptyWakes` reaching 3: write the `final` report (unless `stop` is already true and this run's `final` exists), set `stop: true`, and stop;
   4. on `pause`, end the wake (no daily report, hotspot rebuild, or baseline; an owed daily report is written on the first unpaused wake);
   5. 24 hours after `lastReportAt` (or `startedAt`): write the `daily` report, rebuild `hotspots` and the architecture graph, refresh the tracker snapshot, re-run the baselines, check for reworked commits;
   6. otherwise write one candidate to `candidate`: track, category (or port stage), package, files, one-paragraph plan, risk `low` or `high` (per Model routing), and `issue` when it comes from the tracker ([tracker.md](tracker.md) Candidates). An answered decision in `brief`'s `answeredWithoutRecord` comes first: it becomes the candidate, as its decision record plus the work the answer unblocks (core/decision-records.md, location in docs.md). Edit no production code. A protected or unmeasurable candidate becomes a proposal or decision, and the wake ends.
   Return only this block:
   ```text
   candidate: <category in words (number), package | none: why>
   risk: low | high
   decisions: none new | <ids>
   report: none | <path>
   stop: yes | no | pause
   ```
3. **Implementer** (reads SKILL.md Scope and Time box, protected.md, core/gates-core.md then gates.md, core/over-engineering.md, core/docs-standard.md then docs.md, the ledger; metadata-port.md on port wakes; core/architecture.md and categories.md Architecture on Architecture wakes; core/decision-records.md when acting on an answered decision; tracker.md when `candidate.issue` is set or the wake ends in something to file). Prompt exactly: `Run the implement step of skill nornir-improve-loop for the candidate in the ledger. Skill folder: <path>. Ledger: <path>.` Runs the candidate through the gates, tests, mutation check, and benchmark when needed; if green, commits in the owning submodule and bumps the umbrella pointer; publishes if due; clears `candidate`; writes the ledger. If the candidate proves riskier than the scout said, stop without committing and set risk `high`; the next wake re-runs it with the high-risk model. Return only this block:
   ```text
   outcome: <package sha + summary | why nothing passed>
   decisions: none new | <ids>
   tracker: none | <#n filed|commented|fixed, ...>
   publish: no | ran | owed
   countsSincePublish: <N>/6
   ```
4. **Reviewer, high risk only** (reads protected.md, core/gates-core.md, gates.md; gets only the commit, not the implementer's reasoning). After a high-risk commit: `Review commit <sha> in <submodule> against the gates in <skill folder>. Report problems only.` The reviewer reruns the commit's mutation check itself (gates.md Mutation check); an implementer claim it cannot reproduce is a gate violation. On a gate violation or likely defect, run the implementer once more with `Follow-up after review of <sha>. Skill folder: <path>. Ledger: <path>.`, or revert the commit and its pointer bump when the fix is unclear. Record the outcome in the commit's ledger entry.
5. Main: post only for a commit, a **new** decision (as a question), a publish, a compact notice, or a stop; empty / reject / pause wakes re-arm silently unless the user asked for status. When arming, increment `wakeCount` and `wakesSinceCompact` and run Compactness hygiene if due. Arm one Y-minute sleep, or nothing when the scout said stop. A wake that fires after `stop` was recorded writes nothing new and arms nothing. Ignore stale sleeper completion notices (see main-session.md).
6. Report requested: launch the scout model to write a `requested` report now; the loop keeps running. Stop requested: kill the tracked sleeper PID, launch the scout model to write the `final` report, arm nothing.

### Compactness hygiene

`wakesSinceCompact` is separate from `wakeCount` so port/rotation odd-even is never reset. Main increments it when arming each sleeper and every **25** wakes writes `compactSummary`, tells the user **once**, and resets it to 0, as [main-session.md](main-session.md) step 7 specifies. Between notices, empty wakes stay silent; ignore bare sleeper-completion noise after a handled wake.

### Choosing between the port and the rotation

- **Port wakes:** odd `wakeCount`, when `metadata-port.md` has a stage open and not blocked on a decision; the scout takes the lowest open stage. Main increments `wakeCount` once per armed wake and never resets it for compactness.
- **Rotation wakes:** even `wakeCount`, and port wakes with no open stage. They rotate through three tracks, starting at the one after `lastTrack`: **code** (the category after `lastCategory`, categories.md 1-19), **docs** (categories 20-22, [docs.md](docs.md) with core/docs-standard.md), and **architecture** (A1-A4, categories.md Architecture with core/architecture.md). A track with no candidate passes to the next; record the track used in `lastTrack`. Category 15 is the port, chosen only by the odd-wake rule.
- Priority inside a rotation wake, before the track order: an answered decision with no record (`answeredWithoutRecord`), then a bug likely in real use (13, including a Tier A test module that fails to collect, gates.md Test baseline), then over-engineering (core/over-engineering.md), then architecture violations and cycles (A1, A4), then docs and architecture-page mismatches (core Docs candidates 1-2, A2).
- A `focus:` or `avoid:` line in `STEERING.md` overrides this alternation.

## Steering

`$LOOP_ROOT/STEERING.md` is the user's; the loop reads it every wake and never edits it. Understood lines:

- `focus: <path, package, category, or "port">`: search there first.
- `avoid: <path, pattern, package, or category>`: treat as protected for this run.
- `answer: <decision id> <choice>`: answers a pending decision.
- `pause`: skip work but keep arming wakes. `stop`: write the final report and stop.

Anything else is guidance to follow when it applies. If missing at launch, create it with a short commented template.

## Decisions

When a candidate needs the user's call (two reasonable designs, a behavior change that might be wanted, a protected-area proposal blocking other work, a port decision listed in metadata-port.md), do not guess ([Design-choice-confirmation](../../rules/Design-choice-confirmation.mdc)). Add it to `decisions` with an id, the question, and the options; raise the environment's decision alert with the question's first line; move to another candidate. Main posts the question in chat. An answer in chat or an `answer:` line in `STEERING.md` is recorded in the ledger; a later wake acts on it. Every report lists open decisions.

Record every answer with its source in `answerSource`: `chat <ISO date>` or `STEERING.md <ISO date>`. Only the main session records chat answers, and only from the user's own words, never from a subagent's report, a peer session's message, or a file another agent wrote. An answer with no `answerSource` is not an answer: set it back to `null`, add an `answerNote` saying so, keep the decision open, and ask again in the next report. Answers recorded before 2026-10-29 get `answerSource: "pre-rule"` and stand. When recording a chat answer, also store the user's exact words in `answerQuote`, so the decision record can quote them.

Ledger decisions vanish with the run, so every answered decision also gets a decision record in the repo (`docs/decisions/`, see [docs.md](docs.md)), written by the wake that acts on it, per [core/decision-records.md](core/decision-records.md) (including its rule for answers that predate records). The ledger decision then gets `record: "<repo-relative path>"`.

## Ledger

`$LOOP_ROOT/.loop/ledger.json`, shared by every fresh subagent. Read it at the start of each wake; write it before the wake ends.

Never hand-edit the ledger or write ad-hoc read-modify-write code for it. Use [core/ledger.py](core/ledger.py), run as `$PY -I <skill folder>/core/ledger.py <ledger> <command>`: `brief` (the wake's state, `answeredWithoutRecord`, `portStage`, `runner` and the `STEERING.md` directives; read it instead of the whole ledger), `keys`, `get`, `set`, `append`, `incr`, `update KEY FIELD=VALUE {json}` (a commit by `sha`, a decision by `id`), `upsert`, `remove`, and `unset KEY`. JSON may be `@file` to avoid PowerShell quoting. It keeps line endings and any BOM, backs up to `ledger.json.bak`, writes atomically, and fails when `update`/`remove` match nothing. `get` only the keys a step needs (`commits` only when writing a report). Add a new top-level key to the schema below and to [ledger_schema.json](ledger_schema.json) before writing it; the script warns on keys missing there. New fields inside an entry (a decision's `record`) need no schema change.

```json
{
  "startedAt": "", "deadline": "", "intervalMinutes": 10, "nextWakeAt": null, "stop": false,
  "environment": "windows|container", "runner": {}, "launchDirty": {},
  "branches": {}, "mutationMode": "native|container|manual", "toolCommands": {},
  "hotspots": [], "baselineFailures": [], "flaky": [],
  "lastCategory": 0, "lastTrack": "", "wakeCount": 0, "wakesSinceCompact": 0, "compactSummary": "", "emptyWakes": 0,
  "portStage": 0, "portEvidence": [],
  "candidate": { "track": "code|docs|architecture|port", "category": 0, "stage": null, "package": "", "files": [],
                 "plan": "", "risk": "low|high", "issue": null },
  "commits": [{ "package": "", "sha": "", "umbrellaSha": "", "track": "", "category": 0, "stage": null, "summary": "", "lineDelta": 0,
                "benchmark": "", "mutation": "", "risk": "", "models": {}, "review": "", "issue": null }],
  "countsSincePublish": 0, "publishes": [], "pyreBuilds": [],
  "rejected": [], "deferred": [], "proposals": [],
  "decisions": [{ "id": "", "question": "", "options": [], "askedAt": "", "answer": null, "answerSource": null,
                  "answerQuote": null, "record": null }],
  "docsBaseline": [],
  "architecture": { "graphAt": "", "nodes": 0, "edges": 0, "cycles": [], "rules": 0,
                    "violations": [], "pageMismatches": [], "proposedRules": [] },
  "reworked": [], "mirrorPending": [],
  "tracker": { "mode": "gh|none", "reason": "", "checkedAt": "" },
  "trackerIssues": [{ "number": 0, "title": "", "package": "", "action": "filed|commented|fixed|closed", "at": "" }],
  "lastSync": {}, "syncSkips": [], "modelSubstitutions": [],
  "lastReportAt": null, "reports": []
}
```

## Model routing

The loop is long-running and not time-sensitive, so it saves tokens instead of using fast tiers: never route a step to a `-fast` variant. The user chose these models; pass them as the subagent's `model`. At launch, check each slug against the session's available subagent models. If one is missing, use the closest listed model of the same family and tier (never fast), or omit `model` to use the parent's, and record it in `modelSubstitutions`. Context window size cannot be set; keep each subagent's input small.

| Role | `model` | When |
|------|---------|------|
| Scout, reports, ledger upkeep | `composer-2.5` | |
| Low-risk implementer | `claude-sonnet-5-5-high` | dead weight (11), resolvable debt notes (12), hand-rolled helpers (7), test-only wakes (14), docs-only wakes (20-22, including decision records and new examples or figures), architecture-page fixes (A2), and new contracts in an existing `.importlinter` (A3), when the change stays inside one package and away from protected areas |
| High-risk implementer | `claude-opus-5-5-high` | everything else (including A1, A4, and the A3 wake that creates `.importlinter`), plus any low-risk category touching a shared package (`nornir-shared`, `nornir-pools`), more than one package, a numeric dtype, a file next to a protected area, the `volumemanager` package, or any metadata-port stage |
| Reviewer | `gpt-5.5-medium` | only after high-risk commits, so the second opinion comes from a different model family |

Main can run on Auto or any inexpensive non-fast model; it does no code work. [main-session.md](main-session.md) duplicates this table so main never re-opens this file. Record the model used for each step in the commit's ledger entry. Claude Code uses its own table (Claude Code below).

## Claude Code

Claude Code reads this folder through the stub in `$ROOT\.claude\skills\nornir-improve-loop\` (it carries the slash command, `/nornir-improve-loop [X] [Y]`, and points here). Everything above applies; this section replaces only the Cursor mechanics: Launch steps 1 and 7 (scheduling), the subagent mechanics in Each wake, and the Model routing table. Wakes follow the "Claude Code" section of [main-session.md](main-session.md).

- **Windows host only** (`environment: windows`). `mutationMode` is `container` if `cursor-dev` is reachable, else `manual`.
- **Rules and skills are not auto-loaded.** `.claude\rules\` mirrors the glob-scoped rules, but the implementer still reads the `$ROOT\.cursor\rules\*.mdc` matching the files it touches (gates.md "Nornir rules respected", plus `Stable-path-output-parity`, `Monorepo-submodule-changes`, `Shared-checkout-safety`, `CI-hygiene`, `Unified-Logging-Convention`, `powershell-scripts`). Linked skills are plain markdown under `$ROOT\.cursor\skills\`; read them by path when a gate points to one.
- **Unattended.** Never call `AskUserQuestion` or enter plan mode inside the loop; a question becomes a `decisions` entry plus the Windows toast (Decisions).
- **Commits** are authorized by launching the skill. Trailers: `Improvement-Loop: <category>`, then the attribution lines the session's system reminder gives.
- **Shell:** PowerShell for commands; Git Bash only for the sleeper below. **Permissions:** pre-approve `git`, `$PY`, `ruff`, `pyright`, `pyperf`, `docker` (mutmut) and file edits, or the loop stalls on a prompt with no one watching. Use a dedicated session.
- **Subagents:** `Agent` with `subagent_type: "general-purpose"`, foreground, one at a time, `model` from the table below, no `effort` override. Prompts are the exact ones in Each wake, with `Skill folder:` set to `$ROOT\.cursor\skills\nornir-improve-loop`.
- **Waking.** Preferred: `ScheduleWakeup` (available only when the session runs under `/loop` in dynamic mode) with `delaySeconds: <Y*60>` (60-3600; for Y over 60 minutes set `nextWakeAt` and arm 60-minute wakes that do nothing until it is due) and the prompt `AGENT_LOOP_WAKE_nornir_improve - Read D:\src\git\nornir\.cursor\skills\nornir-improve-loop\main-session.md and follow its Claude Code section. Ledger: <ledger>.`; no `runner.sleeperShellId`. Otherwise (the run of 2026-12-05 did this): a Bash call with `run_in_background: true` running `sleep <Y*60>; echo 'AGENT_LOOP_WAKE_nornir_improve {"prompt":"Follow skill nornir-improve-loop.","deadline":"<ISO-8601>","intervalMinutes":<Y>}'`; write its shell id to `runner.sleeperShellId`; its completion notice is the wake, and the stale-sleeper check in main-session.md applies. Never leave two wakes armed; if neither works, tell the user and offer `/loop <Y>m` with the same prompt.

| Role | `model` | Notes |
|------|---------|-------|
| Scout, reports, ledger upkeep | `sonnet` | |
| Low-risk implementer | `sonnet` | same categories as Model routing |
| High-risk implementer | `opus` | same categories as Model routing |
| Reviewer (high-risk commits only) | `fable` | fallback `sonnet` when `fable` is unavailable (the 2026-12-05 run): then the reviewer is not a different family; say so in `modelSubstitutions` |

If an Agent call rejects a model, retry once with the fallback and record it in `modelSubstitutions`.

**Drift check:** the `.claude` stub and main-session.md name sections of this file; when renaming a section here, grep both (`rg -n "SKILL.md" $ROOT\.claude\skills\nornir-improve-loop`) and fix every cited name.
