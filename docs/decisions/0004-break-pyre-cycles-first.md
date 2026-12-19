# 0004. Break the `pyre` subpackage cycles before adding an acyclic contract

Status: accepted
Date: 2026-12-16
Decision id: arch-acyclic-pyre, nornir-improve-loop

## Context

`pyre` has 18 top-level subpackage cycle edges plus cycles inside `controllers` and `ui`. An `acyclic_siblings`
import-linter contract would fail today. Options:

- Break the cycles first as A4 wakes, then add the contract.
- Write no rule.

## Decision

Break the cycles first, one A4 wake per cycle, then add the `acyclic_siblings` contract for the package.

Answer recorded in the ledger as: "break the cycles first as A4 wakes, then add the contract". Source: review site
q002073, 2026-12-16 (the user's exact words were not stored).

## Consequences

- A4 cycle-breaking wakes for this package come before the contract; with this many edges the work spans many wakes.
- Pyre registration paths keep their interactivity (no performance regression) and the persisted `settings.json`
  schema stays unchanged.
- The contract is added in the commit that removes the last cycle, with no exemption.
