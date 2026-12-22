# Sated development handoff

## Checkpoint

[PR 41](https://github.com/TheTradoor/Sated/pull/41), branch `perf/budget-bounds`, starts at [df909e8](https://github.com/TheTradoor/Sated/commit/df909e8ddeed68694d109af2fd3a1e121bc917ee).

## Changes

Split the compute-budget tip paths, preserve the checked and modulo operations, and specialize the saturated output. Change general v2 dispatcher splitting and LLVM branch simplification. Add fourteen oracle edge vectors and an axiom-free proof of the fee saturation property.

## Verification

The public CLI reproduced the selected 9,776-byte ELF. The locked decisions runner matched both reference logs byte for byte. Both full local replays passed with 78,793 and 78,765 strict wins and zero previous winning pairs lost. Both targets passed 2,008 VM account transactions each. Lean 4.19.0 checked 24 fixed-scale theorems at trust level zero with the repository axiom allowlist. The first CI attempt found an unwanted axiom in the new proof. A constructive proof now passes the local audit.

All applicable [current-head CI](https://github.com/TheTradoor/Sated/actions/runs/51030207684) jobs passed. The [paired v2 artifact](https://github.com/TheTradoor/Sated/actions/runs/51030207684/artifacts/17533889435) matched the two local corpora, reference logs, Rootbit ELF, Sated ELF and Sated CU logs byte for byte. Regenerating its 30 per-operation rows reproduced the selected rows in [the published CSV](docs/compute-budget-results.csv). See the [report](docs/compute-budget.md) for reproduction commands and remaining limitations.

## Blockers

Seed 350035 has 88 ties and 61,119 losses. Seed 3763404382 has 79 ties and 61,156 losses. Sated is 1,384 bytes larger than Rootbit. Fee-schedule P95 is 508 versus 358 CU on the primary seed.

The [private site](https://sated-language.bollish-eth.chatgpt.site) returned HTTP 401 and the editable project list contains no Sated site. No site build or deployment ran. Update the Solana build and benchmark pages with the selected v2 build, both seed rows, ELF size and per-operation evidence from the [report](docs/compute-budget.md) while retaining private access.

## Next

Trace fixed-mode compute-budget inputs against both complete ELFs, beginning with the first opcode 12 row whose mode is 1 on seed 350035. Test a shorter mode-specific validation or saturation path. Cover invalid modes and saturating tips, then replay both seeds. Require more strict wins on each seed, zero previous wins lost and no pooled P95 regression.
