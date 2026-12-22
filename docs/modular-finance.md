# Six finance operation wins on sBPF v2

On seed 350035 the complete Sated dispatcher uses 131.67966 mean CU and 311 P95 against Rootbit v3.5 preview's 139.96325 and 359. Sated wins every input for both swaps, both liquidity operations, pump purchase and vesting. Eight operations still have losses. The Sated ELF occupies 9,688 bytes, 1,296 more than Rootbit and 88 fewer than the previous production Sated ELF.

| Operation | Rootbit mean CU | Sated mean CU | Rootbit P95 CU | Sated P95 CU | Sated wins | Ties | Sated losses |
|---|---:|---:|---:|---:|---:|---:|---:|
| Wallet allowance | 56.43090 | 68.54740 | 59 | 70 | 0 | 0 | 10,000 |
| Receipt claim | 119.20970 | 143.45030 | 169 | 178 | 203 | 315 | 9,482 |
| Input-fee swap | 200.63530 | 171.33220 | 211 | 182 | 10,000 | 0 | 0 |
| Output-fee swap | 202.37960 | 164.26970 | 213 | 178 | 10,000 | 0 | 0 |
| Add liquidity | 360.14800 | 283.87690 | 384 | 334 | 10,000 | 0 | 0 |
| Remove liquidity | 190.35070 | 155.69850 | 204 | 179 | 10,000 | 0 | 0 |
| Pump purchase | 309.03820 | 244.34560 | 314 | 248 | 10,000 | 0 | 0 |
| Fee schedule | 154.22740 | 198.58820 | 358 | 514 | 0 | 0 | 10,000 |
| Vesting | 51.30930 | 49.25470 | 56 | 54 | 10,000 | 0 | 0 |
| Vault coverage | 50.00000 | 60.00000 | 50 | 60 | 0 | 0 | 10,000 |
| Rent transition | 59.74370 | 63.45130 | 60 | 66 | 0 | 0 | 10,000 |
| Compute budget | 66.16330 | 76.15270 | 72 | 81 | 0 | 0 | 10,000 |
| Leader priority | 87.00000 | 100.00000 | 88 | 101 | 0 | 0 | 10,000 |
| Block admission | 52.84940 | 64.54780 | 55 | 66 | 0 | 0 | 10,000 |
| All | 139.96325 | 131.67966 | 359 | 311 | 60,203 | 315 | 79,482 |

On independent seed 3763404382, mean CU was 131.47811 for Sated and 139.83076 for Rootbit. P95 was 310 and 359. Sated recorded 60,191 wins, 320 ties and 79,489 losses. On each seed the new dispatcher kept every previous production win, added 10,000 vesting wins and matched production P95. The [comparison CSV](modular-finance-results.csv) includes every operation on each seed for all three source builds and counts old wins lost.

## Changes and trade-offs

The dispatcher tests the vesting tag first. Dynamic checked word products on v2 now test the upper half of the unsigned product for overflow. Constant factors keep their existing checks. Against the previous five-sweep build, primary vesting fell from 54.2995 mean CU to 49.2547. Vault coverage rose from 54 to 60 and fee schedule from 195.5564 to 198.5882.

The source explicitly widens both word operands before addition, reduces the result modulo 2^64 and then narrows. Only the helper whose specification calls for wrapping uses this expression. Compared with the previous six-sweep control, this saved 75,000 CU in leader priority on seed 350035 and left compute-budget CU unchanged. Leader priority still lost all 10,000 comparisons. A separate widened priority-cost accumulation produced identical CU summaries and did not enter the release. Lean's `Sated.FixedScale.guarded_wrap_add` proves the two word-sum formulas agree for all pairs of unsigned words. VM tests separately check account validation, failure rollback and word boundaries.

## Build and reproduce

Use Linux x86-64 and Anza platform-tools v1.57, with SATED_PLATFORM_TOOLS pointing at the extracted directory. From this checkout run:

```sh
python -m sated build examples/solana/finance.sated dispatch --target sbpf-v2 --first-tag 9 -o finance.so
sha256sum finance.so
```

Expected SHA-256 is `499c638de265bba30ba2397638769b923c5dfb0d617b4e0408a44fdeffd2b2d4`. Omitting the layout hint uses the source's first tag. The updated finance source also builds for the v3 instruction target (10,040 bytes). Historical v3 measurements remain tied to the revision named in their reports.

The [experiment revision](https://github.com/TheTradoor/Sated/commit/0dd877124d48835d2e9077cfbe5cf100b70fec8f) rebuilt Rootbit at ec5fd4d and used the unchanged locked LiteSVM 0.18.1 runner, oracle d9db059 and matching instruction bytes and account state. Each transaction must produce the oracle's six expected output words before its CU enters the report. The two raw Rootbit logs and ELFs matched the prior artifact byte for byte. P95 is nearest rank across the indicated observations. Failures and rollback are tested separately. Every experimental build passed 1,886 separate account and edge transactions.

[Raw logs, corpora, summaries and ELFs](https://github.com/TheTradoor/Sated/actions/runs/50955655110/artifacts/17505145375) · [Experimental CI](https://github.com/TheTradoor/Sated/actions/runs/50955655110) · [Previous production](sbpf-v2-rootbit35.md)

The experiment archive SHA-256 is `dee63726e90a77d9eef2d000e02748ebc57cdc0ea8019e104f70a9334aeb7041`. The `wrap` directories contain the ELF reproduced by the build command above. The [Solana workflow](../.github/workflows/conformance.yml) builds the pinned runners and calls `tools/replay_sbpf_v2.sh` for the production replay.
