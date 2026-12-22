# Sated development handoff

## Checkpoint

Branch `perf/direct-stack` starts at the merged [PR 41](https://github.com/TheTradoor/Sated/pull/41) head [a7cced6](https://github.com/TheTradoor/Sated/commit/a7cced604e6f85db7e7718617ab1a04b2903e244); PR 41 merged to `main` as [afb1b6c](https://github.com/TheTradoor/Sated/commit/afb1b6cddb3e07f2bbe1fc2bef6a251d69054db7).

## Changes

Lower the exact source saturating-add idiom to three v2 machine instructions. Add a conservative v2 assembly pass that removes the entry frame adjustment only when it can rebase every static stack operand and derived stack pointer. Leave unsupported assembly unchanged. Rewrite the compute-budget mode guard to an equivalent shorter predicate and add Lean statements for the guard and saturating sum. Extend the assembly regression tests and publish both complete paired replays in [the report](docs/compute-budget.md) and [CSV](docs/compute-budget-results.csv).

## Verification

`python -m unittest discover -s tests` ran 136 tests: 99 passed and 37 proof-dependent tests could not start because Lean 4.19.0 is absent from this executor. The two new focused tests pass. `python tools/check_formal.py` is likewise blocked only by the missing Lean executable. CI passed both complete Python/Lean jobs. The Solana gate first required an explicit split of the saturating theorem's two `if` conditions, then its warning-as-error audit found that the resulting constructive proof did not need the `a < word` premise. Both the one-shot arithmetic proof and a `simp`-based exhaustive proof of `budget_mode_guard` introduced `Classical.choice`; the explicit constructive proof passed the audit. The next run exposed and locked the rebuilt v3 Sated ELF digest `761b2c7660511b5a1761f60d2e80b012c5ca5a36f8d68fe3e5a7cb600f05a9bc`; all validation and v3.5 replay steps then passed. The final v2 replay found its script still named a pre-candidate digest, so the current head locks the documented 9,736-byte candidate digest `c2fcdc8f99e4161efb7af256b055659c845d28518ec053d67420ff4c596a1d0f` and prints it before enforcement.

The public build command produced a 9,736-byte v2 ELF with SHA-256 `c2fcdc8f99e4161efb7af256b055659c845d28518ec053d67420ff4c596a1d0f`. The locked LiteSVM account runner passed 1,994 validation, rejection and rollback transactions. Both 140,000-pair replays use the unchanged 8,392-byte Rootbit ELF and locked corpora. Seed 350035 records 79,756 wins, 3,778 ties and 56,466 losses with mean/P95 127.25836/302 CU against 139.96325/359. Seed 3763404382 records 79,727/3,799/56,474 with 127.05778/301 against 139.83076/359. Seven operations remain strict all-pair wins. No previously winning pair regressed; every candidate delta against the merged predecessor is between -9 and 0 CU. The two score gates require strict pooled mean/P95 wins and all-pair wins for operations 3, 4, 5, 6, 7, 9 and 11, and both pass.

## Blockers

This is not an all-input win. Fixed-mode compute budget still has 410 primary and 392 independent 1-CU losses, plus 3,684 and 3,713 ties. Wallet, fee schedule, vault coverage, leader priority and block admission lose all pairs; receipt claim has 6,056 and 6,082 losses. The ELF remains 1,344 bytes larger than Rootbit, and primary fee-schedule P95 remains 508 versus 358 CU.

The [private site](https://sated-language.bollish-eth.chatgpt.site) remains inaccessible to this account: it returns HTTP 401 and no editable Sated project is listed. No site build or deployment ran. Publish the 9,736-byte build and both `direct-stack` rows from the report when an account with site access resumes, retaining private access.

## Next

Inspect the fixed-mode opcode 12 block at the `min64(x.b, 1400000)` branch. Test a general v2 lowering that removes at least two instructions from the capped path without adding an instruction to the uncapped path. Re-run invalid-mode and saturation edges, the 1,994 account transactions, and both frozen seeds. Accept only a candidate with zero previous wins lost, fewer than 410/392 compute-budget losses and no pooled P95 regression.
