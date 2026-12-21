# Sated development handoff

## Checkpoint

[PR #30](https://github.com/TheTradoor/Sated/pull/30), branch `perf/finance-v35-dispatch`, starts at [9d7d339](https://github.com/TheTradoor/Sated/commit/9d7d339049a487d5ab4e9192fb6efc55684f6893). [cbb6829](https://github.com/TheTradoor/Sated/commit/cbb6829e170e8070ed17ab6bc54ab83e3108419c) contains the measured compiler. The final checkpoint adds a carry theorem, runtime checks and documentation.

## Changes

Add an opt-in sBPF v2 target, unsigned high-half multiplication, checked carry and bounded decimal fast paths. Preserve the default v3 ELF and shared wide fallback. Add paired gates for mean, P95 and five complete operations across two seeds. Publish all 14 rows, both ELF sizes, fee case 9401 and the linear-mode change in the [benchmark report](docs/sbpf-v2-rootbit35.md).

## Verification

Ran `bash tools/replay_sbpf_v2.sh` using the pinned checkouts and the existing v3 replay. The primary corpus had 50,203 wins, 315 ties and 89,482 losses. Holdout had 50,191 wins, 320 ties and 89,489 losses. Rootbit used 139.96325 CU on average on the primary seed and Sated used 132.00202. Both swaps, both liquidity operations and pump purchase passed all 100,000 paired comparisons across the two seeds. [Compiler CI evidence](https://github.com/TheTradoor/Sated/actions/runs/50925535079/artifacts/17492271840).

Ran the wide arithmetic and account rejection replays, 42 carry/rollback checks, six Python sBPF tests, Lean 4.19.0 on formal/FixedScale.lean and the fixed-scale VM audit (3,705 cases, 1,462 rejected). See the [PR checks](https://github.com/TheTradoor/Sated/pull/30/checks) for the final head. Non-Solana runtime suites run in CI.

## Blockers

Nine operations still have losses. Sated's ELF exceeds Rootbit's by 1,384 bytes. The [private website](https://sated-language.bollish-eth.chatgpt.site) returned HTTP 401 and this account has no editable project. No deployment was made. The site editor should add the v2 build option to the Solana setup page and publish the paired comparison, including all losses and both ELF sizes, on the Solana benchmark page using the [named artifact](https://github.com/TheTradoor/Sated/actions/runs/50925535079/artifacts/17492271840). Preserve owner-only access.

## Next

Trace the six vesting outcomes and their instruction paths against Rootbit on both seeds. Optimize the common checked dispatch path and rerun the paired gate with operation 9 added. Accept a sixth sweep only if all existing winning pairs remain strict wins, aggregate mean and P95 hold or improve, and the arithmetic and rollback suites still pass. Record ELF size and all remaining ties and losses.
