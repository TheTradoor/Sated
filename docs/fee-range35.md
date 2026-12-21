# Profiling the v3.5 fee schedule gap

The [baseline](rootbit35.md) and [optimized replay](https://github.com/TheTradoor/Sated/actions/runs/50911658590/job/157157618969) ran the same 140,000 accepted transactions through upstream LiteSVM 0.18.1. Sated's only compiler changes are the guarded-fold exit and decimal remainder lowering. The application source, frozen seed 350035, 8,392-byte Rootbit ELF and byte-for-byte Rootbit CU receipts are identical.

## Fee schedule

Each of the 10,000 opcode-8 inputs occurs once in the following mode totals. Effective period count `k` is the cap when the interval is zero or the clock precedes the start; otherwise it is the smaller of the cap and elapsed time divided by the interval, rounded down. Fixed mode and a zero interval bypass power evaluation. The full profile labels each input by its computed k, including those bypass paths.

| Mode | Cases | Rootbit mean CU | Sated before | Sated after | Rootbit P95 | Sated P95 before | Sated P95 after |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Fixed | 3,343 | 84.41 | 107.13 | 107.13 | 85 | 109 | 109 |
| Linear | 3,256 | 112.30 | 122.71 | 127.71 | 115 | 125 | 130 |
| Exponential | 3,401 | 262.99 | 568.17 | 467.12 | 385 | 818 | 713 |
| All fee schedules | 10,000 | 154.2274 | 269.0021 | 236.2632 | 358 | 746 | 651 |

The original Sated-minus-Rootbit gap was 1,147,747 CU in total. Exponential schedules contributed 1,037,910 CU (90.43%). The change reduced all 3,401 exponential observations, left all fixed observations unchanged and added exactly five CU on every linear observation. Rootbit won all 10,000 pairs before and after. P95 is nearest rank on each population.

## Effective period counts

| Exponential k | Cases | Rootbit mean CU | Sated before | Sated after |
| --- | ---: | ---: | ---: | ---: |
| 0 | 614 | 129.78 | 279.78 | 167.78 |
| 1 | 155 | 137.54 | 322.61 | 212.61 |
| 2–3 | 99 | 164.16 | 375.43 | 268.62 |
| 4–15 | 187 | 212.95 | 469.95 | 367.01 |
| 16–63 | 443 | 275.02 | 589.02 | 490.30 |
| 64–255 | 779 | 330.11 | 696.42 | 603.35 |
| 256–4,095 | 324 | 347.77 | 739.15 | 649.09 |
| 4,096–65,535 | 800 | 307.11 | 678.21 | 574.94 |

The [raw optimized artifact](https://github.com/TheTradoor/Sated/actions/runs/50911658590/artifacts/17486112737) includes fee-profile.csv. The `periods` rows give every observed (mode, exact k) group. The `bits` rows use the bit length of k. Each grouping separately reconciles to the full mode totals. Exponent width alone does not determine cost: the number of set bits controls factor multiplications and a base that rounds to zero stops further useful work.

## What the guest executed

In the original worst pair, case 9401, k was 21,887 and the reduction was 4 basis points. Binary exponentiation needed 14 squares, 11 factor multiplies and one final price ratio. Sated routed all 26 through the decimal ratio helper. That helper alone executed 728 guest instructions, exceeding Rootbit's entire 616-CU transaction. Rootbit inlines the bounded decimal square, reuses its cross product and can skip an identity factor multiply. The traces identify Sated's costs; they do not assign every CU of the inter-compiler difference to a single instruction.

| Case | Build | Entrypoint | Schedule arm | Decimal ratio helper | Total CU | Rootbit CU |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| 11, k = 0 | Before | 31 | 220 | 28 | 279 | 129 |
| 11, k = 0 | After | 31 | 112 | 24 | 167 | 129 |
| 9401, k = 21,887 | Before | 31 | 479 | 728 | 1,238 | 616 |
| 9401, k = 21,887 | After | 31 | 493 | 624 | 1,148 | 616 |

The old fold did all 16 guard tests even after the state stopped changing. The compiler now exits when a pure, index-independent compound guard selects the unchanged accumulator. Metered code charges the remaining iterations as before. In the fixed-scale multiply, two low decimal limbs now use native remainder instructions. Case 9401 saved four instructions per helper call (104 total) while spending 14 more in the arm, for a net saving of 90. It remains the largest gap at 532 CU. The traces and paired totals include this regression in arm cost.

## Whole-program tradeoff and reproduction

Mean CU across 140,000 cases fell from 171.92220 to 169.58371, and P95 fell from 427 to 425. Rootbit remained at 139.96325 mean CU and 359 P95. The other 130,000 Sated observations were unchanged. The whole-program win/tie/loss count against Rootbit remained 7,872/63/132,065. Sated's ELF grew from 10,112 to 10,176 bytes. CI also passed the separate rejection, rollback, arithmetic and proof gates.

Follow the [paired replay instructions](rootbit35.md#reproduce) at the desired Sated revision. For the original build use `15edc18`; for the optimized compiler use `fd2f163`. To audit both artifacts locally, extract the [original archive](https://github.com/TheTradoor/Sated/actions/runs/50906961513/artifacts/17484990042) to /tmp/before and the optimized archive to /tmp/after. From the optimized checkout, run:

```sh
cmp /tmp/before/full.csv /tmp/after/full.csv
cmp /tmp/before/rootbit.csv /tmp/after/rootbit.csv
python tools/profile_fee_range35.py /tmp/before
python tools/profile_fee_range35.py /tmp/after
```

The optimized archive also contains trace-before.json and trace-after.json. The trace replays rebuild each measured ELF, reconcile every visited instruction to its CU count, and use the same case keys as the complete replay.

The [decimal-square follow-up](decimal-square35.md) replays this corpus after specializing the 14 squares in case 9401.
