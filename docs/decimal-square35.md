# Decimal square on Rootbit's v3.5 preview workload

[PR #29](https://github.com/TheTradoor/Sated/pull/29) compares Sated at `b2f40dd` and `57cd950` with Rootbit at `ec5fd4d`. The 140,000 accepted inputs and every Rootbit receipt were byte-identical across runs. The unchanged upstream LiteSVM 0.18.1 runner simulated each transaction and checked all six output words. P95 is nearest rank within each row. CU measures guest execution. ELF bytes cover the complete finance dispatcher.

| Population | Cases | Mean CU, Rootbit | Sated before | Sated after | P95 CU, Rootbit | Sated before | Sated after |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| All operations | 140,000 | 139.96325 | 169.58371 | 167.36971 | 359 | 425 | 384 |
| Fee schedule | 10,000 | 154.22740 | 236.26320 | 205.26720 | 358 | 651 | 533 |
| Fixed | 3,343 | 84.41430 | 107.12564 | 103.38678 | 85 | 109 | 105 |
| Linear | 3,256 | 112.29914 | 127.71468 | 120.97205 | 115 | 130 | 123 |
| Exponential | 3,401 | 262.99059 | 467.11908 | 386.11144 | 385 | 713 | 576 |

All 10,000 Sated fee schedules used fewer CU than before. All still cost more than Rootbit. Linear mode bypasses squaring but shares the compiled schedule arm. Its 2,418 seven-CU savings and 838 six-CU savings account for the entire linear change. All other 130,000 Sated transactions retained their previous CU. Sated's ELF shrank from 10,176 to 10,136 bytes. Rootbit's remained 8,392 bytes.

## Where the saving came from

Case 9401 has an effective exponent of 21,887. The 14 squares now use one radix split each and reuse the cross product. The 11 factor multiplications and final price ratio still go through the decimal helper. The trace charged the helper 624 CU before and 288 after. The schedule arm, which now contains the squares, rose from 493 to 605. Entry cost was 31 in both builds. The complete transaction fell from 1,148 to 924 CU, saving 224. Rootbit used 616. This case still had the largest fee gap, now 308 CU.

For radix R = 10⁹ and input x = hR + l, the compiler emits h² + floor((2hl + floor(l²/R))/R). The Lean theorem `Sated.FixedScale.decimal_square` proves that this equals floor(x²/R²) on natural numbers. The specialized path requires a known equal operand pair, zero bias and a fixed divisor of 10¹⁸. It rejects x ≥ 2³²R, exactly where the quotient stops fitting in u64. Below that cutoff, h < 2³², l < 10⁹, and the cross sum is below 2 × 2³² × 10⁹ + 10⁹, which fits u64. The final sum fits by the cutoff and the floor identity.

The compact-dispatch VM test ran 530 additional square transactions against Rust u128, checking exact output bytes or error code and rollback. Cases include both sides of the first overflow and of the decimal unit, radix boundaries, and seeded inputs. An earlier size-oriented variant missed the existing full-width liquidity P95 gate and was discarded. The measured build keeps that gate and the original general ratio helper.

## Per-operation paired results

| Operation | Rootbit mean CU | Sated mean CU | Rootbit P95 | Sated P95 | Sated wins | Ties | Losses |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Wallet allowance | 56.43090 | 70.54740 | 59 | 72 | 0 | 0 | 10,000 |
| Receipt claim | 119.20970 | 202.08960 | 169 | 234 | 0 | 0 | 10,000 |
| Input-fee swap | 200.63530 | 253.03100 | 211 | 263 | 0 | 0 | 10,000 |
| Output-fee swap | 202.37960 | 254.95580 | 213 | 268 | 0 | 0 | 10,000 |
| Add liquidity | 360.14800 | 400.69670 | 384 | 448 | 3,338 | 0 | 6,662 |
| Remove liquidity | 190.35070 | 216.69050 | 204 | 238 | 394 | 0 | 9,606 |
| Pump purchase | 309.03820 | 318.06920 | 314 | 322 | 1,328 | 63 | 8,609 |
| Fee schedule | 154.22740 | 205.26720 | 358 | 533 | 0 | 0 | 10,000 |
| Vesting | 51.30930 | 57.33110 | 56 | 65 | 2,812 | 0 | 7,188 |
| Vault coverage | 50.00000 | 53.00000 | 50 | 53 | 0 | 0 | 10,000 |
| Rent transition | 59.74370 | 61.56000 | 60 | 65 | 0 | 0 | 10,000 |
| Compute budget | 66.16330 | 79.38960 | 72 | 85 | 0 | 0 | 10,000 |
| Leader priority | 87.00000 | 108.00000 | 88 | 109 | 0 | 0 | 10,000 |
| Block admission | 52.84940 | 62.54780 | 55 | 64 | 0 | 0 | 10,000 |
| All | 139.96325 | 167.36971 | 359 | 384 | 7,872 | 63 | 132,065 |

## Reproduction and evidence

Use [the pinned setup and replay commands](rootbit35.md#reproduce) from revision `57cd950` for the optimized build and `b2f40dd` for its predecessor, with separate output directories. The replay rebuilds both ELFs with the pinned toolchains and checks the seed-350035 input digest and released Rootbit log. Run `cmp` on full.csv and rootbit.csv across the directories, and compare summary.csv, fee-profile.csv and the two case traces. The CI trace rebuild verifies that the symbol mapping belongs to each measured ELF.

[Solana job](https://github.com/TheTradoor/Sated/actions/runs/50918100092/job/157179602198) · [paired results and traces](https://github.com/TheTradoor/Sated/actions/runs/50918100092/artifacts/17487958727) · [preceding paired results](https://github.com/TheTradoor/Sated/actions/runs/50911658590/artifacts/17486112737) · [arithmetic and rejection evidence](https://github.com/TheTradoor/Sated/actions/runs/50918100092/artifacts/17487898800). Paired ZIP SHA-256 is `4f6a48864c6472e4b43665b7b490278e1530373368766854e696b3020264673b`. The measured Sated ELF SHA-256 is `68e43c93848710e25bf391f7997628fdd2bde2a476f12e0cfff5765d27696886`.
