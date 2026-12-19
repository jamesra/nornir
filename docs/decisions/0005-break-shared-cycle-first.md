# 0005. Break the `nornir_shared` `prettyoutput`/`mqtt_telemetry` cycle before adding an acyclic contract

Status: accepted
Date: 2026-12-16
Decision id: arch-acyclic-nornir_shared, nornir-improve-loop

## Context

`nornir_shared` has one import cycle, between `prettyoutput` and `mqtt_telemetry`. An `acyclic_siblings`
import-linter contract would fail today. Options:

- Break the cycle first (A4), then add the contract.
- Write no rule.

## Decision

Break the cycle in an A4 wake, then add the `acyclic_siblings` contract for the package.

Answer recorded in the ledger as: "break it first (A4), then add the contract". Source: review site q002074,
2026-12-16 (the user's exact words were not stored).

## Consequences

- `nornir_shared` is imported by every package, so the A4 wake runs the covering tests of the importing packages.
- The contract is added in the commit that removes the cycle, with no exemption.
