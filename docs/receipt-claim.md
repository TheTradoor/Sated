# Receipt claim on the complete finance dispatcher

The production dispatcher wins every matched pair for seven of the 14 operations on both seeds. Across both seeds, the fastest experimental divider reduced mean receipt cost by more than 7 CU but added no strict wins and grew the ELF by 144 bytes. The zero-refund source guard lost prior wins. All results below use a single complete dispatcher per build.

## Workload and results

Each build takes the same 14 operations through one complete finance dispatcher. Both seeds use 10,000 cases per operation under the locked LiteSVM 0.18.1 runner, with the unchanged 8,392-byte Rootbit v3.5 preview ELF. Accepted transaction CU is recorded after checking the six output words. P95 is nearest rank. A strict win requires lower CU for the same case. The promotion test requires more strict claim wins on both seeds, no previous winning pair lost and no increase in claim or pooled mean or P95. The [full CSV](claim-results.csv) includes all 210 per-operation and pooled results.

| Candidate | Seed | ELF bytes | Claim mean / P95 CU | Claim W / T / L | All mean / P95 CU | All W / T / L | Prior wins lost |
|---|---:|---:|---:|---:|---:|---:|---:|
| control | 350035 | 9,736 | 142.4468 / 177 | 518 / 215 / 9,267 | 130.52461 / 311 | 70,518 / 215 / 69,267 | 0 |
| guard | 350035 | 9,752 | 141.5136 / 179 | 122 / 81 / 9,797 | 130.45796 / 311 | 70,122 / 81 / 69,797 | 396 |
| simple | 350035 | 9,728 | 141.5031 / 179 | 122 / 81 / 9,797 | 130.45721 / 311 | 70,122 / 81 / 69,797 | 396 |
| endpoints | 350035 | 9,776 | 143.2570 / 181 | 14 / 15 / 9,971 | 130.58249 / 311 | 70,014 / 15 / 69,971 | 504 |
| bounded | 350035 | 10,032 | 152.8005 / 183 | 0 / 0 / 10,000 | 131.33559 / 311 | 70,000 / 0 / 70,000 | 518 |
| split | 350035 | 10,056 | 148.3365 / 186 | 0 / 0 / 10,000 | 131.01674 / 311 | 70,000 / 0 / 70,000 | 518 |
| both | 350035 | 10,424 | 156.9886 / 182 | 0 / 14 / 9,986 | 131.63474 / 311 | 70,000 / 14 / 69,986 | 518 |
| control | 3763404382 | 9,736 | 142.4584 / 177 | 511 / 227 / 9,262 | 130.32426 / 310 | 70,511 / 227 / 69,262 | 0 |
| guard | 3763404382 | 9,752 | 141.4976 / 179 | 131 / 60 / 9,809 | 130.25564 / 310 | 70,131 / 60 / 69,809 | 380 |
| simple | 3763404382 | 9,728 | 141.4871 / 179 | 131 / 60 / 9,809 | 130.25489 / 310 | 70,131 / 60 / 69,809 | 380 |
| endpoints | 3763404382 | 9,776 | 143.2404 / 181 | 20 / 11 / 9,969 | 130.38012 / 310 | 70,020 / 11 / 69,969 | 491 |
| bounded | 3763404382 | 10,032 | 152.8079 / 183 | 0 / 0 / 10,000 | 131.13494 / 310 | 70,000 / 0 / 70,000 | 511 |
| split | 3763404382 | 10,056 | 148.2899 / 186 | 0 / 0 / 10,000 | 130.81223 / 310 | 70,000 / 0 / 70,000 | 511 |
| both | 3763404382 | 10,424 | 156.9820 / 182 | 0 / 20 / 9,980 | 131.43309 / 310 | 70,000 / 20 / 69,980 | 511 |

## What changed in the claim

All forms keep the original raised, paid and used preconditions and compute the payout. Lean's `refund_endpoints` proves that a positive raise refunds zero when fully used and the entire paid amount when unused. The guard returns zero for a fully used raise. The simple form uses the existing wide ratio directly on the remaining path. The endpoints form also returns the paid amount when used is zero. The bounded form splits the refund product at 16 bits when raised is below 2^40. Split adds the zero guard to that form. Both also decomposes the payout multiplier into its quotient and remainder by the raised amount before applying the bounded calculation. The VM suite includes word endpoints, both sides of the 40-bit cutoff, invalid claims and unchanged account bytes on rejection.

For seed 350035 the register trace uses case 4 (fully used) and case 0 (partly used). Each trace accounts for the accepted transaction instruction count. Rootbit values come from the unchanged runner measurement.

| Build | Case 4 CU | Case 0 CU |
|---|---:|---:|
| Rootbit | 70 | 81 |
| control | 102 | 134 |
| guard | 92 | 136 |
| simple | 92 | 136 |
| endpoints | 93 | 138 |
| bounded | 120 | 145 |
| split | 93 | 148 |
| both | 117 | 168 |

The zero-refund guard saves 10 CU on case 4 but costs 2 CU on case 0. On seed 350035 it loses 396 previous winning pairs and raises claim P95 by 2 CU. The independent run loses 380 previous winners. None of the six source variants qualifies.

## Compiler experiment

In the production trace, case 0 calls the dynamic two-word division helper twice. Each call executes 31 instructions from entry to exit. Case 4 calls it once. For a low digit of width `k`, a numerator with high word below 2^k has a word-sized prefix after removing the digit. With a positive divisor at most 2^(64−k), appending that digit to the remainder also fits. Two native quotient operations then produce the exact floor quotient. The existing high-word overflow check still runs. Lean's `bounded_digit_exact` proves the prefix bound and the quotient/remainder identity under these guards. LiteSVM checks the emitted programs and account behavior separately.

Of the 2,357 primary claims trailing by 32 CU, all were fully used and 2,330 payouts qualified for the 24-bit digit. Of the 2,363 claims trailing by 53 CU, 2,332 payouts and all 2,363 refunds qualified. The corresponding independent counts were 2,358 of 2,390 payouts and 2,338 payouts plus all 2,362 refunds. These counts include only divisions with a nonzero high word and a divisor above the 32-bit fast path.

The 24-bit and 20-bit builds insert the new test after the existing 32-bit divisor path. The early build places the 24-bit check first inside the sub-48-bit branch. Reversing the two guard conditions produced the same ELF as the 24-bit build. All fallback paths use the existing divider. The [per-operation compiler results](claim-division-results.csv) cover both seeds for all five builds.

| Build | Seed | ELF bytes | Claim mean / P95 CU | Claim W / T / L | All mean / P95 CU | All W / T / L | Prior wins lost |
|---|---:|---:|---:|---:|---:|---:|---:|
| baseline | 350035 | 9,736 | 142.4468 / 177 | 518 / 215 / 9,267 | 130.52461 / 311 | 70,518 / 215 / 69,267 | 0 |
| digit24 | 350035 | 9,888 | 136.5856 / 177 | 518 / 215 / 9,267 | 130.61524 / 311 | 70,518 / 215 / 69,267 | 0 |
| digit20 | 350035 | 9,888 | 139.6756 / 177 | 518 / 215 / 9,267 | 130.76151 / 311 | 70,518 / 215 / 69,267 | 0 |
| early | 350035 | 9,880 | 135.1151 / 177 | 518 / 215 / 9,267 | 130.07666 / 311 | 70,518 / 215 / 69,267 | 0 |
| high-first | 350035 | 9,888 | 136.5856 / 177 | 518 / 215 / 9,267 | 130.61524 / 311 | 70,518 / 215 / 69,267 | 0 |
| baseline | 3763404382 | 9,736 | 142.4584 / 177 | 511 / 227 / 9,262 | 130.32426 / 310 | 70,511 / 227 / 69,262 | 0 |
| digit24 | 3763404382 | 9,888 | 136.6064 / 177 | 511 / 227 / 9,262 | 130.41924 / 310 | 70,511 / 227 / 69,262 | 0 |
| digit20 | 3763404382 | 9,888 | 139.7224 / 177 | 511 / 227 / 9,262 | 130.57064 / 310 | 70,511 / 227 / 69,262 | 0 |
| early | 3763404382 | 9,880 | 135.1393 / 177 | 511 / 227 / 9,262 | 129.88085 / 310 | 70,511 / 227 / 69,262 | 0 |
| high-first | 3763404382 | 9,888 | 136.6064 / 177 | 511 / 227 / 9,262 | 130.41924 / 310 | 70,511 / 227 / 69,262 | 0 |

| Traced build on seed 350035 | Case 4 CU | Case 0 CU |
|---|---:|---:|
| baseline | 102 | 134 |
| digit24 | 94 | 128 |
| digit20 | 94 | 128 |
| early | 92 | 125 |
| high-first | 94 | 128 |

The early test reduces the primary claim mean from 142.4468 to 135.1151 CU and the independent mean from 142.4584 to 135.1393. Its ELF is 9,880 bytes against 9,736 in production and 8,392 for Rootbit. Case 4 still trails by 22 CU and case 0 by 44. The primary 518 wins and 215 ties and independent 511 wins and 227 ties remain unchanged. All four compiler candidates miss the additional-win requirement.

The next experiment is a guarded pair of ratios sharing one denominator and multiplicand. For `raised < 2^42`, split the common `paid` operand once into 21-bit limbs. Reduce the payout multiplier modulo `raised` before the fractional product and share the split with the refund. Prove the partial-product and sum bounds, preserve the current full-width fallback, and replay both complete corpora. All previous claim wins had two full-width-divisor paths on both seeds. Test the two traced cases and every prior winning pair before considering a production change.

## Production results

The table reports accepted transaction CU on seed 350035. The [full results](claim-division-results.csv) include the independent per-operation rows.

| Operation | Rootbit mean / P95 CU | Sated mean / P95 CU | Sated wins | Ties | Losses |
|---|---:|---:|---:|---:|---:|
| Wallet allowance | 56.43090 / 59 | 68.54740 / 70 | 0 | 0 | 10,000 |
| Receipt claim | 119.20970 / 169 | 142.44680 / 177 | 518 | 215 | 9,267 |
| Input-fee swap | 200.63530 / 211 | 170.33220 / 181 | 10,000 | 0 | 0 |
| Output-fee swap | 202.37960 / 213 | 164.26970 / 178 | 10,000 | 0 | 0 |
| Add liquidity | 360.14800 / 384 | 283.87670 / 334 | 10,000 | 0 | 0 |
| Remove liquidity | 190.35070 / 204 | 154.69850 / 178 | 10,000 | 0 | 0 |
| Pump purchase | 309.03820 / 314 | 242.34560 / 246 | 10,000 | 0 | 0 |
| Fee schedule | 154.22740 / 358 | 196.57880 / 508 | 0 | 0 | 10,000 |
| Vesting | 51.30930 / 56 | 49.25470 / 54 | 10,000 | 0 | 0 |
| Vault coverage | 50.00000 / 50 | 59.00000 / 59 | 0 | 0 | 10,000 |
| Rent transition | 59.74370 / 60 | 54.29370 / 57 | 10,000 | 0 | 0 |
| Compute budget | 66.16330 / 72 | 76.15270 / 81 | 0 | 0 | 10,000 |
| Leader priority | 87.00000 / 88 | 101.00000 / 102 | 0 | 0 | 10,000 |
| Block admission | 52.84940 / 55 | 64.54780 / 66 | 0 | 0 | 10,000 |
| All | 139.96325 / 359 | 130.52461 / 311 | 70,518 | 215 | 69,267 |

### Why Rootbit is cheaper on the two traced claims

The unchanged Rootbit ELF checks `raised < 2^42` and splits the common multiplicand `paid` into two 21-bit limbs once. It reduces the payout multiplier modulo the denominator, computes the fractional payout from the limbs and reuses them for the refund. A fully used raise exits after writing zero. The reconstructed paths cover offsets 0x0–0xd8 and 0x190–0x2c0 inclusive, followed by 0x2c8–0x2d8 for case 4 or 0x2e0–0x348 for case 0. Counting the instructions gives 70 and 81, matching the two LiteSVM measurements. Evaluating those paths reproduces all six oracle words. These offsets come from static disassembly. The Sated paths in this report were traced in the VM.

Use Anza v1.57 to inspect the measured Rootbit ELF.

```sh
"$SATED_PLATFORM_TOOLS/llvm/bin/llvm-objdump" -d claim-ci/control/350035/bin/rootbit/full.so
```

## Reproduce

Use the [experimental workflow](https://github.com/TheTradoor/Sated/blob/d380f59b2eeb10e1982b2ef31dfa382b57054eec/.github/workflows/conformance.yml) with Anza platform-tools v1.57, Python 3.12, Rust 1.100.1, Lean 4.19.0, Rootbit ec5fd4d and oracle d9db059. After building the runners and corpora through the v2 production replay, run the final measurement step in that checkout.

```sh
python tools/replay_claim.py "$RUNNER_TEMP/platform-tools" "$RUNNER_TEMP/range35-v2" "$RUNNER_TEMP/finance/target/release" "$RUNNER_TEMP/finance/edges.csv" "$RUNNER_TEMP/claim"
```

Extract the [claim artifact](https://github.com/TheTradoor/Sated/actions/runs/51000810211/artifacts/17522849363) to `claim-ci` and the [production comparison](https://github.com/TheTradoor/Sated/actions/runs/50982542210/artifacts/17516485172) to `returns-ci`. From the checkout containing this report run the following commands.

```sh
python tools/audit_finance_replays.py returns-ci/pair claim-ci > observed.csv
cmp observed.csv docs/claim-results.csv
```

The compiler experiment uses the [second measured revision](https://github.com/TheTradoor/Sated/blob/3d799ca0cc5a1554ace3779b96030bcf67feb658/tools/replay_claim.py) with the same workflow command. Extract its [raw CU logs, corpora, ELFs and traces](https://github.com/TheTradoor/Sated/actions/runs/51002728454/artifacts/17524256750) to `claim2-ci` and compare the recomputed results.

```sh
python tools/audit_finance_replays.py returns-ci/pair claim2-ci > observed-division.csv
cmp observed-division.csv docs/claim-division-results.csv
```
