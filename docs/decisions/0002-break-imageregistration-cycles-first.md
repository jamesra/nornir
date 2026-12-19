# 0002. Break the `nornir_imageregistration` subpackage cycles before adding an acyclic contract

Status: accepted
Date: 2026-12-16
Decision id: arch-acyclic-nornir_imageregistration, nornir-improve-loop

## Context

`nornir_imageregistration` has import cycles between subpackages: `batched_phase_correlation` and `refine_shared`,
`grid_subdivision` and `transforms`, `settings` and `refine_shared`, plus cycles inside `refine_shared` and
`spatial`. An `acyclic_siblings` import-linter contract would fail today. Options:

- Break the cycles first as A4 wakes, then add the contract.
- Write no rule.

## Decision

Break the cycles first, one A4 wake per cycle, then add the `acyclic_siblings` contract for the package.

Answer recorded in the ledger as: "break the cycles first as A4 wakes, then add the contract". Source: review site
q002071, 2026-12-16 (the user's exact words were not stored).

## Consequences

- A4 cycle-breaking wakes for this package come before the contract; each must keep the import-linter check green.
- The contract is added in the commit that removes the last cycle, with no exemption.
