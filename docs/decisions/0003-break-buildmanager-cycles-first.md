# 0003. Break the `nornir_buildmanager` cycles before adding an acyclic contract

Status: accepted
Date: 2026-12-16
Decision id: arch-acyclic-nornir_buildmanager, nornir-improve-loop

## Context

`nornir_buildmanager` has import cycles between `importers` and `operations`, between `pipelinemanager` and
`pipelinemanager_iterate_filters`, and inside `importers` and `operations`. An `acyclic_siblings` import-linter
contract would fail today. Options:

- Break the cycles first as A4 wakes, then add the contract.
- Write no rule.

## Decision

Break the cycles first, one A4 wake per cycle, then add the `acyclic_siblings` contract for the package.

Answer recorded in the ledger as: "break the cycles first as A4 wakes, then add the contract". Source: review site
q002072, 2026-12-16 (the user's exact words were not stored).

## Consequences

- A4 cycle-breaking wakes for this package come before the contract; changes near `Pipelines.xml` stage resolution
  must leave the protected schema and stage names unchanged.
- The contract is added in the commit that removes the last cycle, with no exemption.
