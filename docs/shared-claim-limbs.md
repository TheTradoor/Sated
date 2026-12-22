# Shared multiplicand in receipt claims

Neither source change qualifies for production. The seven-operation sweep and the 9,736-byte production ELF remain the baseline. Production beats Rootbit on pooled mean and P95 for both seeds, but still loses 69,267 primary pairs and 69,262 independent pairs. Rootbit uses 139.96325 mean CU with P95 359 on the primary seed and 139.83076 with P95 359 on the independent seed.

When the validated raised amount is below 2^42, split the paid amount into two base-2^21 limbs once and use both for the payout and refund. For a fractional multiplier at most the denominator, divide the high-limb product first, then append the low-limb product to its scaled remainder. For payout, separate whole multiples of the denominator before this step. The `shared` build uses this expression twice. The `zero` build additionally returns zero immediately for a fully used raise after calculating payout. Both retain checked operators and the existing full-width fallback.

`shared_fraction21` proves the two products and scaled remainder sum fit a word and the floor quotient agrees with exact arithmetic. `shared_payout` proves that restoring whole units yields the exact payout and stays within the original word-sized units. Account validation and rollback are tested by LiteSVM separately.

Each build runs all fourteen operations in one dispatcher. Each seed uses 10,000 accepted inputs per operation against the unchanged 8,392-byte Rootbit v3.5 preview ELF. The runner verifies all six output words before reporting transaction CU. P95 is nearest rank. Promotion requires additional strict claim wins on both seeds, retention of every prior winning pair, and no increase in claim or pooled mean or P95. The [per-operation data](shared-limb-results.csv) include all 90 rows, both ELFs, CU and counts for each build.

| Build | Seed | Bytes | Claim mean / P95 CU | Claim W / T / L | All mean / P95 CU | All W / T / L | Prior wins lost |
|---|---:|---:|---:|---:|---:|---:|---:|
| control | 350035 | 9,736 | 142.4468 / 177 | 518 / 215 / 9,267 | 130.52461 / 311 | 70,518 / 215 / 69,267 | 0 |
| shared | 350035 | 10,264 | 141.2540 / 180 | 29 / 93 / 9,878 | 130.43941 / 311 | 70,029 / 93 / 69,878 | 489 |
| zero | 350035 | 10,280 | 136.2828 / 180 | 29 / 93 / 9,878 | 130.08433 / 311 | 70,029 / 93 / 69,878 | 489 |
| control | 3763404382 | 9,736 | 142.4584 / 177 | 511 / 227 / 9,262 | 130.32426 / 310 | 70,511 / 227 / 69,262 | 0 |
| shared | 3763404382 | 10,264 | 141.2852 / 180 | 31 / 100 / 9,869 | 130.24046 / 310 | 70,031 / 100 / 69,869 | 480 |
| zero | 3763404382 | 10,280 | 136.2708 / 180 | 31 / 100 / 9,869 | 129.88229 / 310 | 70,031 / 100 / 69,869 | 480 |

| Seed 350035 | Partly used claim, case 0 CU | Fully used claim, case 4 CU |
|---|---:|---:|
| Rootbit | 81 | 70 |
| control | 134 | 102 |
| shared | 112 | 112 |
| zero | 114 | 90 |

## Why the lower mean did not add wins

The zero-refund candidate saves 20 CU on case 0 and 12 on case 4. Both still lose to Rootbit. In contrast, its wide-denominator fallback costs exactly 3 CU more than production on all 5,000 such claims on each seed. The lower mean masks 489 previous wins lost on the primary seed and 480 on the independent seed. Claim P95 rises by 3 CU. The zero-refund ELF is 544 bytes larger than production and 1,888 bytes larger than Rootbit.

The production wide-denominator cohort has 2,891 primary and 2,907 independent pairs tied or behind by at most 3 CU. Next, trace a one-CU deficit (primary case 3 and independent case 7) and inspect both calls to the full-width divider for repeated divisor preparation. Test sharing that preparation between the two ratios, keeping the existing denominator and overflow checks. Even a four-CU reduction could turn these close pairs into strict wins if it reaches each path. Measure both complete corpora before drawing that conclusion.

## Reproduction

Use the [pinned experimental workflow](https://github.com/TheTradoor/Sated/blob/3a03add0aad10a722cfb998038024a67f5d99141/.github/workflows/conformance.yml) and its Solana job. It builds with Anza platform-tools v1.57, Rust 1.100.1 and Python 3.12. The runner uses Rootbit ec5fd4d, oracle d9db059 and locked LiteSVM 0.18.1. After the production replay, run the experimental step from that checkout.

```sh
python tools/replay_claim.py "$RUNNER_TEMP/platform-tools" "$RUNNER_TEMP/range35-v2" "$RUNNER_TEMP/finance/target/release" "$RUNNER_TEMP/finance/edges.csv" "$RUNNER_TEMP/claim"
```

Extract the [experiment artifact](https://github.com/TheTradoor/Sated/actions/runs/51012607706/artifacts/17526618894) into `limbs-ci` and the [production comparison](https://github.com/TheTradoor/Sated/actions/runs/50982542210/artifacts/17516485172) into `returns-ci`. Recompute the table from both raw transaction lanes.

```sh
python tools/audit_finance_replays.py returns-ci/pair limbs-ci > observed.csv
cmp observed.csv docs/shared-limb-results.csv
```
