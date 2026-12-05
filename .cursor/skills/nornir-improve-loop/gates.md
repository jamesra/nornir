# Gates: Nornir deltas

Read by the implementer and the reviewer, after [core/gates-core.md](core/gates-core.md), which holds the gates every loop shares (acceptance list, bug fixes, math and precision, test coverage, baselines, executable doc checks, mutation check, benchmarks, commit, decisions). This file adds what is specific to Nornir; where the two disagree, this file wins. Protected areas: [protected.md](protected.md). Port wakes also apply the port gates in [metadata-port.md](metadata-port.md). Documentation: [docs.md](docs.md) with [core/docs-standard.md](core/docs-standard.md).

Run all commands with `$PY` (SKILL.md Environment) and `NORNIR_HEADLESS=1` ([nornir-headless-unit-tests](../nornir-headless-unit-tests/SKILL.md)). Test artifacts go under `TESTOUTPUTPATH`, logs follow the [Unified-Logging-Convention](../../rules/Unified-Logging-Convention.mdc), scratch notes go under `.cursor/issue-handoff/`; never in the repository root.

Tests, benchmarks, and port checks never write into `TESTINPUTPATH` fixtures or real volumes; copy what a run must modify to `TESTOUTPUTPATH` first. On a network share, write only in a new scratch folder the wake created, and delete it after. Stop what the wake started: remove detached `HEAD` worktrees (create them under `TESTOUTPUTPATH`; `git worktree remove`, then `git worktree prune`), temporary mutmut config and `mutants/`, and any background pyperf, pytest, or container process.

## Acceptance, for Python and this monorepo

In addition to the core acceptance list:

- **Net simpler.** A lower complexity grade alone does not count; a category 9 extraction must remove a copy or make the function easier to understand, per categories.md 9 (user decisions 2026-10-20 and 2026-10-29).
- **Structural, not cosmetic.** Quote style and annotation-only edits are cosmetic too. A docs change is structural as core/docs-standard.md says (a removed mismatch or duplication, a fixed doc check, a filled required doc, or a new verified worked example or figure); bringing code docs, package READMEs or docstrings into line with [nornir-documentation](../nornir-documentation/SKILL.md) and [Documentation-and-monodoc](../../rules/Documentation-and-monodoc.mdc) counts on the same terms.
- **Docs move with the code.** A change to an environment variable, `[project.scripts]` entry point, CLI option, pipeline argument, or Pyre control that `docs/` or a package README names updates that doc in the same commit (grep for the name).
- **Complexity does not grow** (replaces the core gate's `complexity` list). A touched function graded C or worse by `radon cc -s` before the change does not get a worse grade or a longer body (compare before and after, as for ruff and pyright counts). The gate never requires a split: a function may grow by a few lines when the only way to keep it under is a split that neither removes a copy nor reads more easily (categories.md 9).
- **No new warnings** (replaces the core gate's `warningBaseline`): `ruff check` and `pyright` counts on every touched file, before and after (Before commit and commit).
- **Architecture holds:** `$PY -I <skill folder>/architecture.py check` (categories.md Architecture). Exit 2 (import-linter not installed) or 3 (no `.importlinter` yet) skips the gate; record `architecture: not run (<reason>)` in the commit's ledger entry.
- **Semantics traps checked** for each caller, as applicable:
  - a generator replacing a list is lazy and single-use;
  - a dataclass gains `__eq__` and, if frozen, `__hash__` (check dict keys, sets, `==`, identity checks);
  - a mutable default or shared module-level object now shared;
  - numpy view versus copy, dtype promotion, C versus F order;
  - a NumPy/CuPy change that silently pulls arrays to the host or promotes dtype;
  - `functools.cache` on a method keeps `self` alive;
  - import-time side effects, circular imports, pickling across `nornir_pools` process pools.
- **Output parity on stable paths.** For importers, image I/O, coordinates, and transforms, follow [Stable-path-output-parity](../../rules/Stable-path-output-parity.mdc): compare outputs before and after on real data, not just unit tests. No real data on this machine: write a proposal instead of editing.
- **Nornir rules respected.** Apply the glob-scoped rules matching the touched files (indexed in [AGENTS.md](../../../AGENTS.md)): [python-standards](../../rules/python-standards.mdc), [Numpy-CuPy-compatibility](../../rules/Numpy-CuPy-compatibility.mdc), [Pyre-host-array-boundary](../../rules/Pyre-host-array-boundary.mdc), [Streaming-and-memory-bounded-processing](../../rules/Streaming-and-memory-bounded-processing.mdc), [Serial-batched-primitives](../../rules/Serial-batched-primitives.mdc), [Refine-grid-trust-questions](../../rules/Refine-grid-trust-questions.mdc), [Pyre-STOS-rigid-transform-UI](../../rules/Pyre-STOS-rigid-transform-UI.mdc), [Pyre-coordinate-spaces](../../rules/Pyre-coordinate-spaces.mdc), [Performance-evidence](../../rules/Performance-evidence.mdc). A change that would violate a rule's `must not` or `do not` is a decision, not a commit.
- **Works wherever it is used** (Nornir's "builds everywhere"; there is no compile step outside the Pyre installer at Publish). A change to a shared package (`nornir-shared`, `nornir-pools`, `nornir-imageregistration`) runs the covering tests of every package importing the changed names (grep first). CuPy-guarded paths must still import without CuPy.
- **Comments.** Keep comments stating a contract, threading rule, or edge case. Edited functions keep or gain PEP 257 docstrings per [python-standards](../../rules/python-standards.mdc). Never delete a correct comment; if unsure one is still correct, prefix it with `?? AI Changed Code after comment ??`.

## Bug fixes

Core Bug fixes applies; "real data" here means real volume data and real pipeline runs (Python checklist in [categories.md](categories.md)). Nornir's procedure, which replaces the core steps where they overlap ([nornir-review-issue-fixing](../nornir-review-issue-fixing/SKILL.md) in short):

1. Treat the suspicion as an unproven hypothesis. Reproduce it first with a test that fails on current code, preferably a Hypothesis property test generating the triggering inputs. Not reproducible on this machine: write a proposal, leave it unfixed, and file it ([tracker.md](tracker.md) Filing).
2. **The regression test must fail against the old behavior.** Verify by running it in a detached `HEAD` worktree (never `git stash`; the checkout is shared); record the count ("3 of 3 fail against the old code") in the commit message. Commit the test only after it passes with the fix.
3. Before attributing any suite failure to the change, re-run it on a `HEAD` worktree baseline and compare failure sets across repeats; several suites carry known failures and flaky tests.
4. Make the smallest fix that turns the test green; fix only the defect. If it would change user-visible behavior beyond removing the defect (UI flow, defaults, what gets saved), add it to `decisions` instead.
5. Prefer warn over raise when the degraded state still gives correct results and the defect is only silence; throttle the warning on hot calls.
6. For a bug a Pyre user could notice, add a bullet to `nornir-pyre/pyre/CHANGELOG.user.md` under its newest `## X.Y.Z — …` section in the same commit (bold skim lead + detail; **user-changelog** rule).
7. Bug in a protected area, or not reproducible outside a GUI, a GPU, or a live service: write a proposal with the evidence and likely fix, and file it on the tracker with the version info ([tracker.md](tracker.md) Filing).
8. **Sweep for siblings.** Name the defect's pattern in one line (Bug patterns in [categories.md](categories.md)). Search the whole scope (umbrella, every `nornir-*` submodule, `dm4`; not protected areas) with `rg` and add each hit to `deferred` as `{ path, line, pattern, category: 13, issue }`; file one tracker issue per pattern listing the hits, and set its number on each hit. Fix only this wake's instance; each hit later needs its own reproducing test. A new pattern goes to `$LOOP_ROOT/BUG-PATTERNS.md` (never this skill folder); reports list new patterns for the user to fold into categories.md.

## Math and precision, for this code

Core Math and precision applies. Check types against the data they hold: tile and mosaic coordinates reach hundreds of thousands of pixels, section numbers run into the thousands, and values are later converted to physical units. Nornir specifics:

- numpy integer overflow (products of image dimensions in `uint16`/`int32`, unsigned subtraction wrap-around); `np.round` versus `round`;
- swapped x/y or row/column order: see `nornir-imageregistration/docs/flip_flop_mosaic_coordinates.md`; coordinate spaces are tile, mosaic, section, volume and screen;
- long sums: `math.fsum`, pairwise `np.sum`, or float64 accumulation; squared distances that overflow float32;
- **precision round trips:** a value narrowed (float64 to float32, int64 to int32) for one function, then widened again by the caller or next step, losing precision for nothing and paying time plus an array copy per conversion. Match the pathway's precision instead. Narrow once, at the true boundary where lower precision is consumed (GPU upload, file write, OpenGL texture), clamping there when the value can exceed the target's range. Implicit promotion by mixed-dtype arithmetic and Python scalars counts. The serial/batched skill documents measured examples; do not reintroduce an unconditional float64 upcast.

Precision of types:

- **Under-precise:** float32 for mosaic-space coordinates, accumulated transforms, or long sums, where about 7 significant digits lose sub-pixel accuracy at real magnitudes. Use float64 for geometry and measurement; image data and GPU-bound arrays may stay float32.
- **Overly precise:** float64 for inherently coarse data (pixel intensities, tile indices). Narrow only with a measurement and a test showing results stay within the data's real resolution, and only if pathway neighbors would not cast back up.
- **Cost of changing precision:** count conversions added or removed along the whole pathway, not just the edited function; prefer fewer. When precision and speed conflict, keep precision unless real-data measurements show the gain matters and a test shows the loss stays within the data's resolution.
- **Comparisons:** `np.isclose`/`math.isclose` with a relative tolerance sized to the data (core rule).

## Test coverage, with Hypothesis

Core Test coverage applies; the property-test library is Hypothesis ([hypothesis-testing](../hypothesis-testing/SKILL.md)). Nornir specifics:

1. **Hypothesis property tests** by default. Good properties: round trips (serialize/parse, transform/inverse), invariants (bounds contain every point, area never negative), old-versus-new equivalence on generated inputs for refactors, agreement with a slow obviously correct reference, and for numeric code, equality across chunk sizes and across NumPy/CuPy backends where CuPy is available. For numerical code:
   - build valid inputs directly (`st.builds`, `st.composite`, `hypothesis.extra.numpy`) instead of filtering with `assume`/`.filter`, which wastes the rejection budget;
   - generate values across the real magnitude range, not only small numbers;
   - include near-degenerate cases (collinear points, tiny or huge extents, near-singular transforms) and `NaN` or infinity where inputs can contain them;
   - assert with tolerances derived from the data's precision, or against a higher-precision reference (float64 for float32 code).
2. **Example tests** when a property would only restate the code, or for one known regression input; keep each regression input as a named `@example` next to the property that generalizes it.
3. **`unittest` fixtures:** `setUp` runs once per test method while `@given` runs many examples inside it; do not share directories, files, or channels across examples.
4. **CrossHair `diffbehavior`** for old-versus-new equivalence of a small pure function with typed arguments (`crosshair diffbehavior old.mod.func new.mod.func`), only where it terminates in reasonable time; a timeout is not evidence either way.
5. **Every member of a closed set gets classified.** When code depends on a fixed list (`Pipelines.xml` stage functions, `Enum` members, transform type names the `.stos`/`.mosaic` factories accept, `NORNIR_*` flags), the test enumerates the whole set from its source and fails for any member not placed in a named group or not resolvable. Reading a protected file in a test is fine; editing it is not.
6. **Documented guarantees are tested.** A docstring promising "never raises", "thread-safe", "in place", "returns a copy", "atomic" or "order-preserving" needs a test that fails if the promise breaks (hostile Hypothesis inputs, concurrent callers or pool workers, an interrupted write). If the promise is false and cannot be kept, fix the docstring in the same commit.
7. **Batch and boundary inputs.** A function taking a list (tiles, control points, sections, transforms, containers) is tested with empty, one item, a repeated or closing item, one invalid item in a valid batch (it behaves as its contract says), and the largest size real volumes reach.

Category 14 (test-only wakes): shared packages rank with hotspots (core: test-only wakes and publish).

## Test baseline

At launch and with each daily report, run the tiers once and record failing tests in `baselineFailures`. Re-run failures once; a test passing on the re-run goes in `flaky`. "Green" = no failure outside `baselineFailures` and `flaky`. Do not fix baseline failures unless one is the wake's chosen candidate. Exception: a Tier A module that fails to import or collect (other than a missing optional dependency, which is `skipped: <reason>`) is a category 13 candidate ranked above other work, because it hides every later break in that module.

- **Tier A, every package, every baseline:** the A-class test list in `.github/workflows/unit-tests.yml` ("Run A-class unit tests"), from the umbrella root with an empty `TESTINPUTPATH`; read the list from the workflow at run time so it never goes stale. Also run the own `tests/` of packages that workflow skips (`nornir-pyre`, `nornir-builddashboard`, `nornir-volumemodel`, `nornir-web`) when they import here; an import failure from a missing optional dependency is `skipped: <reason>`, not a failure.
- **Tier B, only for the package a wake touches:** the workflow's B-class list plus tests needing `TESTINPUTPATH` fixtures, when the change touches pipeline, image, or transform paths. Fixtures absent: record `tierB: not run (no fixtures)` in the commit's ledger entry and treat the change as unverified on those paths; low-risk categories proceed only if the change cannot reach them, otherwise write a proposal.
- **Long suites:** the full buildmanager pipeline suite with real volumes takes hours. Never run it in a wake; run the focused tests covering the changed code and leave the full run to the user.

Known pre-existing failures belong in `baselineFailures` (current list: the known-failures table in `.cursor/skills/nornir-verify-change/SKILL.md`; `TestBasicTileAlignment` is flaky). An error value byte-identical to one recorded earlier is a known failure, not a new one.

The other core baselines, for Nornir: **builds** none (Python; the Pyre installer builds only at Publish), so no `buildBaseline`; **warnings** are per-file ruff and pyright counts taken in the wake, so no `warningBaseline`; **docs checks** per [docs.md](docs.md) Doc checks into `docsBaseline`; **architecture**: `architecture.py graph $LOOP_ROOT/.loop/architecture-graph.json` and `architecture.py check` into `architecture` (categories.md Architecture).

## Mutation check, with mutmut

Core Mutation check applies; the tool is mutmut 3, run per `mutationMode`.

- **`mutationMode: native` (loop in the container) or `container` (loop on Windows):** run mutmut 3 where `os.fork` exists: `native` runs `$PY -m mutmut` directly; `container` runs it in the `cursor-dev` container against the bind-mounted checkout ([nornir-docker-devcontainer](../nornir-docker-devcontainer/SKILL.md)), since mutmut does not run on native Windows. Scope it to the changed production file and its covering tests with a temporary `[tool.mutmut]` config (`paths_to_mutate`, `tests_dir`, `process_isolation = "forkserver"` when tests import CuPy, OpenGL, or Qt). Never commit or leave the config or mutmut's `mutants/` output in the repo; delete them after the run. Run only on a tree with no other uncommitted changes in that package.
- **Triage every surviving mutant on a changed line:** real test gap (write a stronger test); equivalent mutant (list it in the commit message with one line of reasoning, or `# pragma: no mutate` only with a comment saying why); dead code (delete it if that passes the other gates); untestable I/O (note it).
- **Fallback, `mutationMode: manual`:** break each changed line by hand (flip a comparison, change a constant, drop a branch), confirm a test fails, restore; list every mutant (line, change, result) in the commit message and record `mutation: manual: <killed> of <total>`. Same fail-on-old-code check as the bug-fix procedure.
- If a run passes about 15 minutes, stop it and record `mutation: not run (time)`. If mutmut shows no progress for 5 minutes (e.g. stuck in its stats phase), selects no mutants, or cannot import the code under test (PyQt6 is not in the container), stop it and use the manual fallback at once; do not retry it in the same wake.
- **Reviewer rerun.** The reviewer of a high-risk commit reruns the check on the changed lines without relying on the implementer's results (same 15-minute cap). A mutant reported killed that survives is a gate violation; the follow-up adds the missing test.

## Benchmarking performance changes, with pyperf

Core Benchmarking applies, with these Nornir rules. State the configuration (sizes, dtype, backend, repeats, median or mean) and the cost of any added work; never call added work free. Measure the changed layer in isolation: a larger overlapping cost can hide a smaller one and make a correct fix look ineffective. First establish the noise floor by varying only the seed or repeat on unchanged code; stochastic code can differ inside its own spread.

1. **Micro-benchmarks use pyperf.** Put each accepted benchmark in `nornir-<pkg>/benchmarks/bench_<name>.py` (create the folder on first need; not a package, not installed). Run old and new code to separate JSON files (`$PY bench_x.py -o old.json`, adding `--copy-env` on Windows, then new), then `python -m pyperf compare_to old.json new.json --table`. Setup runs outside the timed function; no hand-written timing loops. Write the JSON to `TESTOUTPUTPATH`, not the repo.
2. Use realistic inputs: `TESTINPUTPATH` fixtures, captured tiles, sizes seen in real volumes (full-section tile sets, real mesh sizes); not tiny synthetic inputs that flatter the change.
3. **Accept** only if pyperf reports the change significantly faster and time improves at least 5%, or peak memory (`tracemalloc` for host allocations, the CuPy memory pool's `used_bytes`/`total_bytes` for device) drops at least 20%, with no regression on the other metric. Re-run a 5-10% result with `--processes 20`; if still marginal, do not commit.
4. **Pipeline-level changes** (phase-correlation, refine-grid, assemble, or Pyre registration paths): PhaseProfiler per [nornir-debug-profiling](../nornir-debug-profiling/SKILL.md); the serial/batched verification matrix and 100-tile sign-off per [nornir-serial-batched-primitives](../nornir-serial-batched-primitives/SKILL.md); for Pyre registration, the interactivity check in [pyre-registration-performance](../pyre-registration-performance/SKILL.md). If the sign-off rig does not apply (e.g. slice-to-slice code consumes no tiles), say so; never claim a sign-off that was not run.
5. Record the `environment` (and GPU, if CuPy was used) with every benchmark. Host and container numbers are not comparable; one change's before and after runs must come from the same environment and session. Note in the ledger whether a build, test run, or other agent was loading the machine; a result taken under load gets one re-run before acceptance.
6. **Rejected performance candidates** are appended to `.cursor/issue-handoff/optimization-loop-rejections.md` in its existing format (date, package, candidate, benchmark, baseline, candidate result, quality check, and a "do not retry unless" line). Read it before choosing a performance candidate; skip anything listed.
7. If a realistic benchmark needs a live service, a GPU frame loop, UI interaction, or more setup than fits one wake, do not edit; write a proposal (see [categories.md](categories.md)) with the suspected cost, the evidence, and the benchmark that would prove it, and file it ([tracker.md](tracker.md) Filing).

## Before commit and commit

Read the full diff once as a reviewer: callers still import and behave the same, no correct comment lost, nothing outside scope or in Protected areas changed. Run `ruff check` and `pyright` on **every** touched file, test files included, and compare with their counts before the change; add no new findings (do not fix unrelated ones). A new file, test or production, has zero ruff findings; run `ruff check --fix --select I <file>` on it before staging (unsorted imports in new tests were the most common reviewer finding on 2026-10-29). Run the covering tests, the mutation check, the doc checks that apply ([docs.md](docs.md) Doc checks), the architecture check when imports changed, and for performance changes the benchmark.

Commit only when green, per [Monorepo-submodule-changes](../../rules/Monorepo-submodule-changes.mdc):

1. **Inside the owning submodule**, stage only this wake's files, by path; never `git add -A` or `git add .`. If a file the candidate needs already has uncommitted edits the loop did not make, choose a different candidate so they never land in a loop commit. A new characterization test may be its own commit just before the change it protects; the pair counts as one change. Right before staging, re-run `git status --short` on the candidate's files: if one changed in a way this wake did not make (another session), do not stage, commit, or revert it; add a `deferred` entry, raise a decision naming the files, and end the wake. If `.git/index.lock` exists, retry a few times; never delete it. A change to a file that declares itself a copy of one outside scope ("keep identical") appends `{ sha, file, twin }` to `mirrorPending`; the loop never edits the twin, and reports list them.
2. The message states what improved, the category (or port stage), the line delta (plus the benchmark summary for performance changes, the regression-test failure count for bug fixes), names the tracker issue when the candidate came from one (`(nornir-review#<n>)`, then [tracker.md](tracker.md) Resolving), and ends with the trailer `Improvement-Loop: <category number>` so later wakes can find loop commits (port stages: `Improvement-Loop: 15`). Generate the facts instead of typing them: after staging, take the line delta from `git diff --cached --shortstat` (production versus test from `git diff --cached --numstat`; test = paths under `tests/` or named `test_*.py`) and add the trailer with `git commit --trailer "Improvement-Loop: <n>"` (plus the attribution trailer the session requires), not in the body. Record the same numbers in the ledger `lineDelta`. Before the pointer bump, `git log -1 --format="%(trailers:key=Improvement-Loop)"` must print the trailer.
3. **Bump the umbrella pointer in a second commit**, staging only that submodule path: `git add nornir-<pkg>` then `git commit -m "Update nornir-<pkg>: <why>"`, with no other staged work or unrelated pointer changes. Changes to the umbrella's own files (rules, skills, docs, scripts) are committed directly in the umbrella with the same trailer. If the recorded pointer is behind commits the loop did not make (the user's or another session's), a bump would carry them, so do not bump ([Shared-checkout-safety](../../rules/Shared-checkout-safety.mdc)): record `pointerBump: owed` in the commit's ledger entry and add the package and the foreign shas to this run's single decision `pointer-bumps` (created at launch, SKILL.md Launch step 2; update it, never raise one per commit). Once the user answers yes for a package, bump it, naming the foreign commits it carries in the message.
4. Run `git submodule status`. A `+` on the package just committed means the bump is missing. A `+` on a package the loop did not touch is the user's; leave it and mention it in the report.
5. On failure, revert and log it; the wake does not count toward publish. Reverting a loop commit that has a pointer bump reverts both.

Never push. The user pushes later, and [CI-hygiene](../../rules/CI-hygiene.mdc) requires submodule commits on their remotes before the umbrella pointer bump, otherwise CI fails with `upload-pack: not our ref`. The publish message says so.

## Publish

Count only commits this loop creates (submodule and umbrella-owned commits; a pointer bump belongs to its submodule commit and is not counted again), in one total, `countsSincePublish`.

On the 6th commit, in order, then set the count to 0:

1. Post the commits to the user, grouped by package: package, short sha, category, summary, pointer-bump sha, with the reminder to push each submodule before the umbrella.
2. If any touched `nornir-pyre` or a package the Pyre installer bundles (`nornir-imageregistration`, `nornir-shared`, `nornir-pools`): when `environment` is not `windows`, append `{date, commits, result: "skipped: not Windows"}` to `pyreBuilds` and tell the user a build is owed on the host. Otherwise build the Windows installer locally per [nornir-bump-version](../nornir-bump-version/SKILL.md): from `nornir-pyre/packaging/windows`, run `.\build-freeze.ps1`, `.\validate-frozen.ps1`, then `.\build-installer.ps1`, and record `{date, commits, result, installerPath}` in `pyreBuilds`. If a step fails, record it and tell the user; retry at most once, and do not revert over a failed build unless a commit caused it.
3. Do **not** bump any version, edit `release/package-versions.yaml` or `VERSION`, add a tag, run `release/publish_pyre_windows_release.ps1`, or push; those are the user's call. Build artifacts stay out of git; check `git status` afterwards.
4. Publish finishes before the next sleep is armed.
