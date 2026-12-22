# Sated development handoff

## Checkpoint

Branch `perf/constant-terminal-tail` starts at merged [PR 42](https://github.com/TheTradoor/Sated/pull/42), main revision [0d780df](https://github.com/TheTradoor/Sated/commit/0d780dfd86d5970174d33b005400e1da7c720cea).

## Changes

Add a general v2 final-assembly specialization for small terminal tails reached immediately after assigning a constant. Duplicate only tails of at most eight supported stores/moves ending in `exit`, replace the single register store with an immediate store, and reject function crossings, multiple uses, unsupported instructions and out-of-range immediates. Add regression coverage and publish both complete paired replays in the [report](docs/compute-budget.md) and [CSV](docs/compute-budget-results.csv).

## Verification

`python -m unittest tests.test_sbpf.MachineWords.test_constant_terminal_tail_specializes_one_store tests.test_sbpf.MachineWords.test_direct_stack_offsets_preserve_entry_addresses tests.test_sbpf.MachineWords.test_v2_saturating_sum_pattern` passed. Full `tests.test_sbpf` ran ten tests: nine passed and the proof-dependent test could not start because Lean 4.19.0 is absent. `git diff --check` passed. The locked LiteSVM account runner checked 2,008 validation, rejection and rollback transactions. Both existing score gates pass. A direct row comparison found 3,219 primary and 3,228 independent CU changes, all opcode 12 and all exactly -2 CU; no other operation changed.

The public build command produced a 9,784-byte v2 ELF with SHA-256 `3196976d4d587d97c8599aae91b35157d0941717b1ecdebffd0d1d7f86807be7`. Both 140,000-pair replays use the unchanged 8,392-byte Rootbit ELF and locked corpora. Seed 350035 records 82,975 wins, 969 ties and 56,056 losses with mean/P95 127.21238/302 CU against 139.96325/359. Seed 3763404382 records 82,955/963/56,082 with 127.01166/301 against 139.83076/359. Compute budget improves to 9,125/875/0 and 9,123/877/0. Every other operation is byte-for-byte identical to the predecessor CU log, so no previous win or P95 regresses. The [current-head Solana run](https://github.com/TheTradoor/Sated/actions/runs/51059130120) passed and its [paired artifact](https://github.com/TheTradoor/Sated/actions/runs/51059130120/artifacts/17547981041) has ZIP digest `a2b6bea90915272d12a754a9677732e9063231f4cb5a41afcfe82aae6a98042b`.

## Blockers

This is not an all-input win. Compute budget has no losses but retains 875/877 ties. Wallet, fee schedule, vault coverage, leader priority and block admission lose all pairs; receipt claim has 6,056 and 6,082 losses. The ELF remains 1,392 bytes larger than Rootbit, and primary fee-schedule P95 remains 508 versus 358 CU. Current-head CI has not run yet.

The [private site](https://sated-language.bollish-eth.chatgpt.site) remains inaccessible to this account: it returns HTTP 401 and no editable Sated project is listed. No site build or deployment ran. Publish the 9,784-byte build and both `terminal-tail` rows from the report when an account with site access resumes, retaining private access.

## Next

Trace the 10,000 wallet-allowance pairs through both complete ELFs and separate fixed overhead from input-dependent paths. Test one general lowering against the full dispatcher. Accept only a candidate with fewer than 10,000 wallet losses on both seeds, zero previous wins lost, all 2,008 account checks passing and no pooled P95 regression.
