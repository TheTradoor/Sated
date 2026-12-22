# Sated development handoff

## Checkpoint

Branch `perf/wallet-zero-path` starts from merged [PR 44](https://github.com/TheTradoor/Sated/pull/44), live main revision [fab3bc1](https://github.com/TheTradoor/Sated/commit/fab3bc1f1a9d14fb91558008bc4933ae2e5f11bd). Main had no open PR or issue when this work started. The local Git transport could not fetch through its self-signed certificate chain, so the checkout was reconciled against GitHub's recursive main tree; every blob matched and the one executable mode was aligned before development.

## Changes

Add conservative sBPF v2 terminal-store lowering. A Boolean materialized as zero or one is stored directly on its private terminal branches. When the Boolean immediately consumes unsigned saturating subtraction, store the original value before the split, compute a positive remainder in place, and write the saturated zero directly. Both rewrites require exact adjacent instruction and register patterns, a single incoming compiler label, one store per result, no live optimized register in the retained tail, and a branch-free tail ending in `exit`.

Add positive and rejection regressions plus Lean theorem `direct_boolean_store`. Publish both complete replay rows in [compute-budget-results.csv](docs/compute-budget-results.csv), update the [wallet report](docs/wallet-allowance.md), and pin the new ELF digest in the public replay script.

## Verification

The public build produces a 9,952-byte v2 ELF with SHA-256 `465bfb32898484f3645b569297d7df0c67e101c98fbd41f121693ece3e3abc79`. Both 140,000-pair replays use the unchanged 8,392-byte Rootbit ELF, locked LiteSVM 0.18.1 settings, identical transaction and account inputs, and seeds 350035 and 3763404382. Seed 350035 records 85,920 wins, 4,720 ties and 49,360 losses with Sated/Rootbit mean 125.9713/139.96325 CU and pooled P95 301/359. Seed 3763404382 records 85,867/4,756/49,377 with mean 125.77029/139.83076 and P95 300/359.

Wallet allowance improves to 2,945 wins, 3,751 ties and 3,304 losses with Sated/Rootbit mean 56.1723/56.4309 and P95 57/59 on the primary seed. The independent result is 2,912/3,793/3,295, mean 56.1708/56.4237 and P95 57/59. Exactly 10,000 transactions use fewer CU and none use more CU than the merged predecessor on each seed; all thirteen other operation rows are unchanged. Both score gates pass with strict wins required for operations 3, 4, 5, 6, 7, 9 and 11. The locked account runner checks all 2,008 validation, rejection and rollback transactions. Thirteen `tests.test_sbpf` tests pass; the sole remaining local failure is the proof-dependent test because Lean 4.19.0 is absent. `git diff --check` and the committed handoff check pass; current-head CI has not run yet.

## Blockers

This is not an all-input win. The zero-allowance wallet path still loses 3,304/3,295 pairs by one CU. Receipt claim retains 6,056/6,082 losses. Fee schedule, vault coverage, leader priority and block admission still lose every pair; compute budget retains 875/877 ties. The ELF is 1,560 bytes larger than Rootbit and 128 bytes larger than the predecessor, so the CU and wallet-P95 gains lose the size comparison. Primary fee-schedule P95 remains 507 versus 358 CU.

The [private site](https://sated-language.bollish-eth.chatgpt.site) is still unavailable to this account. On 22 December 2026 the editable-site list was empty and the only visible project was the unrelated owned `Ruang Kunci` Site. No site source, audience or deployment was changed. An account with Sated editor access should update the finance benchmark table from the eventual green `wallet-direct-store` artifact, including the 9,952-byte size loss and both seed rows, while preserving the private audience.

## Next

Remove the remaining one-CU zero-allowance loss without assuming a positive request: profile the `left == 0` result path and lower its `requested == 0` flag/store tail. Accept the next candidate only if both seeds have fewer than 3,304/3,295 wallet losses respectively, no previous strict win is lost, all 2,008 account checks pass and pooled P95 does not exceed 301/300.
