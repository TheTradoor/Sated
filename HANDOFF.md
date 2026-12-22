# Sated development handoff

## Checkpoint

Branch `perf/defer-fee-periods` follows [fee cap PR 50](https://github.com/TheTradoor/Sated/pull/50) at [9c63259](https://github.com/TheTradoor/Sated/commit/9c63259e98a675d64e3c4446ca0a9aad38da5864). [PR 49](https://github.com/TheTradoor/Sated/pull/49) merged at 92dae2e. The branch incorporates [PR 50's shared digest lock](https://github.com/TheTradoor/Sated/commit/278515cfa2340ded1bcd75ada6dd81bba3bb6837). Both CI replays check the measured default v3 ELF digest. [PR 51](https://github.com/TheTradoor/Sated/pull/51) carries this work. Its measured source is [d9d275c](https://github.com/TheTradoor/Sated/commit/d9d275c33bc85e3070da09ca8d189ea763a0de43).

## Changes

Fixed schedules and zero-duration schedules use the validated base price directly. Only period-dependent prices call the elapsed-period helper. The original validated subtraction and division are still guarded. The Lean lemma `schedule_defer_periods` covers arbitrary period-dependent prices, including timestamps before the start. The CI scorer now requires every fixed fee case and every linear fee case to win on both seeds. The [per-operation table](docs/deferred-period-results.csv) includes mean CU, nearest-rank P95, paired wins, ties, losses and ELF bytes for each measured build and seed. Build settings and commands are in [the replay guide](docs/sbpf.md).

## Verification

Ran the complete locked LiteSVM lanes for Sated and Rootbit on seeds 350035 and 3763404382 and checked all six output words. The 10,376-byte v2 ELF (SHA-256 `42f75b4841efe0f8545aab45a1bfcd8e83e6c26af9089424481286df113bb87a`) earned 101,904/67/38,029 and 101,951/83/37,966 wins/ties/losses; pooled P95 was 286/285 versus 359/359. Case 4 went from 89 to 82 CU against 84. All 10,000 fee cases improved on each seed; the other 130,000 costs matched PR 50 exactly. The additional seed 411350035 scored 101,972/76/37,952. The default v3 ELF was 9,952 bytes and lost on aggregate mean and P95 on both locked seeds. Both binaries passed 2,008 account, rejection and rollback checks per build.

Ran `python3 tools/score_rootbit35.py DIR --require-overall --require-fixed-fee-wins --require-linear-fee-wins --require-wins 1 3 4 5 6 7 9 11 12` on each v2 replay. The new fixed gate rejected the predecessor on case 4. The local backend suite passed 18 tests; the nineteenth needs Lean 4.19.0 in CI. Use `python3 .github/check_handoff.py origin/main HEAD` after committing. The [paired CI archive](https://github.com/TheTradoor/Sated/actions/runs/51116349485/artifacts/17572995549) matched both ELFs and all 280,000 input and CU pairs byte for byte. Independent recalculation matched all 30 v2 table rows. Lean 4.19.0 checked the fee lemmas and matched 3,705 compact VM cases, including 1,462 rejections. See the [audit and archive digest](https://github.com/TheTradoor/Sated/pull/51#issuecomment-7960047306).

## Blockers

Exponential fees still lose on 2,787/2,744 cases; case 9401 costs 915 versus 616 CU. Fee P95 is 508/506 versus 358/355. Receipt claim has mixed results and vault coverage, leader priority and block admission still lose every pair. The selected ELF exceeds Rootbit's 8,392 bytes by 1,984. The private [Sated site](https://sated-language.bollish-eth.chatgpt.site) was unavailable in the editable-site list. Its finance benchmark table needs the v2 rows from the per-operation table and the paired CI archive linked above. Retain the existing audience.

## Next

Test branch-oriented lowering of conjunctions written to an output word in the complete dispatcher. The [block admission traces and 14 rejected variants](https://github.com/TheTradoor/Sated/pull/51#issuecomment-7959868835) identify three separately materialized boolean flags on case 1. Compare its emitted branches and moves against the measured 63 CU (Rootbit 51), and check case 0 at 60 CU (Rootbit 55). Require additional strict wins with no former wins lost, all fixed and linear fee inputs winning, pooled P95 at most 286/285 and passing proof, account and rollback checks.
