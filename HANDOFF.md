# Sated development handoff

## Checkpoint

Branch `perf/shared-proportion` starts at [389762d on PR 55](https://github.com/TheTradoor/Sated/pull/55/commits/389762d2237c65c5afaac501867387c0509fc3a2). The [parent CI](https://github.com/TheTradoor/Sated/actions/runs/51151894598) covers the preceding basis-point optimization. The [baseline paired archive](https://github.com/TheTradoor/Sated/actions/runs/51147831965/artifacts/17586122296) supplies both locked corpora and the unchanged Rootbit ELF.

## Changes

The v2 backend recognizes a two-field record holding two unbiased, checked word ratios with the same named factor and divisor. All operands must already be evaluated. The new helper admits the proportional case when the common factor and the second amount are at most the nonzero divisor. Other inputs execute the original checked ratios in order. With a divisor below 2^40, an estimate at scale 2^24 puts the exact residual within one word. For a wider divisor a shared scale-2^64 multiplier yields an underestimate of at most one. At divisors of at least 2^63 the correction compares full-width products. An equal factor and divisor return the original amounts. Receipt claim exposes the pair through an ordinary source record. The CLI, ABI validation and transaction rollback semantics stay compatible.

## Verification

The [v2 build command](docs/sbpf.md) produced a 14,904-byte complete dispatcher with SHA-256 `3a190b361efce0e3b5b1e9de3ad437414f99c249b05953bf982fcde9de9852aa`. Rootbit remains 8,392 bytes at its pinned v3.5 preview revision. Both lanes replayed the same 140,000 accepted inputs per seed in locked LiteSVM 0.18.1 and returned all six expected words. Rebuilt Rootbit receipts were byte-identical to the reference.

| Seed | Sated mean / P95 CU | Rootbit mean / P95 CU | Sated wins / ties / losses |
|---|---:|---:|---:|
| 350035 | 113.665 / 253 | 139.963 / 359 | 130,000 / 0 / 10,000 |
| 3763404382 | 113.546 / 253 | 139.831 / 359 | 130,000 / 0 / 10,000 |
| 411350035 | 113.546 / 253 | 139.819 / 359 | 130,000 / 0 / 10,000 |

Every receipt claim now wins. Its primary mean/P95 improved to 99.659/133 versus 119.210/169. Independent results are 99.643/133 versus 119.208/169. Every non-vault operation wins on all three seeds. The [per-operation CSV](docs/shared-proportion-results.csv) includes mean, P95 and paired outcomes for both targets. The 10,184-byte v3 ELF has SHA-256 `f649849457405d7ab53b463baff0f1664a738a9232d45d466ee3e7e9fe2d199d`.

Both dispatchers passed `sated_accounts full.so edges.csv` (2,008 transactions each). A separate v2 two-output test wrapped the generic pair in the six-word ABI and passed 21,359 boundary, deterministic random and account transactions against Python integer division, including failure rollback. CI separately builds the actual four-argument, two-output entry and checks 1,344 boundary transactions with an independent Rust u128 oracle. The matcher regression and v2 build passed locally. Lean 4.19 is unavailable locally. CI must verify the new `small_share_correction` and `wide_share_correction` proofs, the axiom audit and all replay gates before merge. Reproduce both seeds with [replay_sbpf_v2.sh](tools/replay_sbpf_v2.sh). Run `python3 .github/check_handoff.py origin/main HEAD` after committing.

## Blockers

The [first CI run](https://github.com/TheTradoor/Sated/actions/runs/51153078230) identified a missing unfolding step in the small-share proof and a code-generation test that also searched the shared C runtime. The proof now unfolds the local quotient. The regression checks the emitted function code after the runtime definition.

Vault coverage still costs 55 CU versus 50 on every matched input. It is the only remaining v2 P95 loss. The v2 ELF is 6,512 bytes larger than Rootbit. The default v3 ELF has additional CU losses documented in the CSV. This account has no editor access to the [private site](https://sated-language.bollish-eth.chatgpt.site). Its finance benchmark page needs this branch's paired CI evidence, the new receipt numbers, the size comparison and the remaining vault deficit. No deployment was made.

## Next

Trace the successful vault instruction path. Try a common-case account metadata check with a fully validating fallback, then test selector layout and retained wins across both full corpora. Preserve all owner comparisons, all six checked subtractions, rejected inputs and rollback. A vault win requires at most 49 CU with the same dispatcher retaining the other 130,000 winners.
