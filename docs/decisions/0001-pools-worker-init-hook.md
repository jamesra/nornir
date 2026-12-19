# 0001. Forked pool workers are initialised through a hook that `nornir_imageregistration` registers

Status: accepted
Date: 2026-12-16
Decision id: arch-pools-layer, nornir-improve-loop

## Context

`nornir_pools` has one guarded, lazy import of `nornir_imageregistration.computational_lib.ConfigureForkPoolWorker`
(`nornir-pools/nornir_pools/__init__.py`), used to configure forked workers. It is the only package-level import
cycle between packages (`nornir_imageregistration` and `nornir_pools`) and breaks the architecture rule "pools sit
below imageregistration". Options:

- Keep the import as an exemption cited by its decision record.
- Add a worker-init hook in `nornir_pools` that `nornir_imageregistration` registers (removes the cycle).
- Write no rule.

## Decision

Add a worker-init hook in `nornir_pools`; `nornir_imageregistration` registers its worker configuration with it, so
`nornir_pools` no longer imports `nornir_imageregistration`.

Answer recorded in the ledger as: "worker-init hook in nornir_pools that nornir_imageregistration registers (removes
the cycle, A4)". Source: review site q002070, 2026-12-16 (the user's exact words were not stored).

## Consequences

- An Architecture (A4) wake implements the hook, and a regression test checks that forked workers still receive the
  imageregistration configuration.
- After the hook lands, the package graph has no cycle and the rule "pools below imageregistration" can be enforced
  with no exemption.
- Until then the lazy import stays; it is the one known violation.
