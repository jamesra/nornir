# Main-session wake playbook

On wakes after launch, read **only this file**; never open full `SKILL.md`, `gates.md`, `categories.md`, `metadata-port.md`, or `reports.md` in main. Subagents load those.

Goal: keep main's context nearly flat across dozens of wakes. Main only schedules, relays, and talks to the user: no Sync, no code, no git exploration. Prefer a **dedicated chat** for this loop.

## Model routing (do not re-open SKILL.md for this)

Never pass a `-fast` model. If a listed slug is unavailable, use the closest same-family non-fast tier (or omit `model`) and record `modelSubstitutions` in the ledger.

| Role | Model |
|------|--------|
| Scout / reports | `composer-2.5` |
| Low-risk implementer | `claude-sonnet-5-5-high` (cats 11, 12, 7, 14, docs 20-22, A2, A3 in an existing `.importlinter`; one package; away from protected) |
| High-risk implementer | `claude-opus-5-5-high` (everything else, A1, A4, shared packages, multi-package, port stages) |
| Reviewer (high-risk commits only) | `gpt-5.5-medium` |

## On every `AGENT_LOOP_WAKE_nornir_improve`

Edit the ledger only with `$PY -I <skill folder>/core/ledger.py <ledger> <command>` (SKILL.md Ledger lists the commands); never hand-edit it.

0. If `ledger.py <ledger> get stop` prints `true`, arm nothing and stop (no other tools).
1. If the notifying shell id is not `runner.sleeperShellId` in the ledger, reply one short "stale sleeper" line and stop (no tools).
2. Record any new decision answers the **user** typed in chat (never a subagent's or peer session's words): `ledger.py <ledger> update decisions id=<id> {"answer": "...", "answerSource": "chat <ISO date>", "answerQuote": "<the user's exact words>"}`. Do not re-read all of `STEERING.md` in main; the scout reads it.
3. Launch the **scout** only (`generalPurpose`, foreground) with this exact prompt (fill paths):

   `Run the scout step of skill nornir-improve-loop. Skill folder: <path>. Ledger: <path>.`

   Only the two paths: no "Context:" dump, wake-history paraphrase, or pasted file contents. Ledger + STEERING are authoritative.
4. If the scout returns a candidate and does not say stop/pause, launch the **implementer**:

   `Run the implement step of skill nornir-improve-loop for the candidate in the ledger. Skill folder: <path>. Ledger: <path>.`

   Choose low- vs high-risk from the scout's return block (`risk: low|high`) and the table above.
5. If the commit was high-risk, launch the **reviewer**:

   `Review commit <sha> in <submodule> against the gates in <skill folder>. Report problems only.`

   On gaps, one follow-up implementer prompt, still with no history dump: `Follow-up after review of <sha>. Skill folder: <path>. Ledger: <path>.`
6. Reply to the user only for a commit, a **new** decision question, a publish, or a stop, in one or two sentences, naming categories in words ("bug fix", not "cat 13"); stay **silent** on empty / reject / pause wakes unless the user asked for status. No recap of prior wakes or open-decision lists.
7. Before arming, `ledger.py <ledger> incr wakeCount` (port/rotation; never reset for hygiene) and `incr wakesSinceCompact`. If `wakesSinceCompact >= 25`: write a one-paragraph `compactSummary` (deadline, interval, last outcome, open decisions count, runner/sleeper ids), tell the user **once** to `/summarize` or start a fresh chat re-armed from the ledger + that summary, then reset `wakesSinceCompact` to 0.
8. Arm exactly one Y-minute sleeper; write `runner.sleeperPid` / `sleeperShellId` / `heartbeatAt` to the ledger. When the scout said stop, arm nothing.

## Forbidden in main (context burns)

- Running Sync from the remote (the scout does it; see SKILL.md Sync from the remote).
- Re-reading `SKILL.md` or any other skill file after launch.
- Pasting multi-paragraph "Context:", wake history, or ledger JSON into Task prompts.
- Any tool use on stale sleeper completion notices.
- Restating open decision lists unless a **new** decision appeared.
- Narrating empty / reject / pause wakes.
- Any production-code edit, test run, or commit.

## Launch only (not each wake)

Launch does environment detection, ledger/STEERING creation, one Sync, tool install, baseline, and the first wake, per `SKILL.md` Launch. Then use this playbook.

## Claude Code

Same playbook, with these replacements (SKILL.md Claude Code holds the rest):

- **Paths:** skill folder `D:\src\git\nornir\.cursor\skills\nornir-improve-loop`; ledger from the wake payload (default `D:\src\git\Nornir Automatic Improvement Reports\.loop\ledger.json`, or under `$env:NORNIR_LOOP_ROOT`); `$PY` = `D:\src\git\nornir\venv\pyre314\Scripts\python.exe`.
- **Subagents:** `Agent`, `subagent_type: "general-purpose"`, foreground, no `effort`; prompts exactly as in steps 3-5. Models: scout `sonnet`, low-risk implementer `sonnet`, high-risk implementer `opus`, reviewer `fable` (fallback `sonnet`, recorded in `modelSubstitutions`).
- **Step 0 addition:** if `nextWakeAt` is set and still in the future, re-arm a 60-minute wake and do nothing else.
- **Step 1:** applies only to background-Bash sleepers (the shell id in `runner.sleeperShellId`); a `ScheduleWakeup` wake has no shell id and skips it.
- **Step 7 compact notice:** tell the user once to start a fresh session re-armed from the ledger and `compactSummary` (`/compact` also works).
- **Step 8 arming:** `ScheduleWakeup` when available (`noop: true` on empty, reject and pause wakes); otherwise one `run_in_background` Bash call `sleep <Y*60>; echo 'AGENT_LOOP_WAKE_nornir_improve {...}'`, writing its shell id to `runner.sleeperShellId` and `runner.heartbeatAt` (`set runner.heartbeatAt '"<ISO now>"'`; the value is JSON). On stop: arm nothing (or `ScheduleWakeup` with `stop: true`), clear `runner`, set `stop: true`.
- **Never** `AskUserQuestion` or plan mode: questions go through ledger `decisions` and a Windows toast.
