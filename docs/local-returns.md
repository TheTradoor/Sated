# Seven strict finance operation wins on sBPF v2

The complete Sated dispatcher beats Rootbit v3.5 preview on every rent transition, vesting, pump purchase, swap and liquidity pair on both seeds. Seven other operations still have losses. Relative to [previous production](modular-finance.md), the selected build retains every prior win and matches pooled P95 on both seeds. Its 9,736-byte ELF is 48 bytes larger than previous production and 1,344 bytes larger than Rootbit.

| Operation on seed 350035 | Rootbit mean / P95 CU | Sated mean / P95 CU | Sated wins | Ties | Losses |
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

On independent seed 3763404382, Sated used 130.32426 mean CU and 310 P95 against 139.83076 and 359. The 140,000 matched pairs produced 70,511 wins, 227 ties and 69,262 losses. Rent used 54.2931 mean CU and 57 P95 against 59.7601 and 60. The [full CSV](local-return-results.csv) covers both seeds, each candidate, all operations and earlier winning pairs lost. Leader priority regressed on the primary seed from 100 to 101 mean CU, against Rootbit at 87.

## Which cost changed

The right-subtree control computes one effective rate for both sizes and compares thresholds in the eligibility check. Its rent success path jumps unconditionally to a block that sets the return value to zero and exits. Copying those two instructions at the jump saved one CU on every rent transaction, clearing 558 primary and 586 independent ties. The original label remains available to other predecessors. The pass runs after register allocation. The assembler resolves jump offsets after the replacement.

The single-instruction limit left the rent ties. The two-instruction limit was the smallest build meeting the promotion criteria. The four- and eight-instruction limits produced the same 9,784-byte ELF, primary mean 130.31033 and identical pooled P95 and win/tie/loss counts. Failures and rollback were tested separately with 1,956 boundary and malformed transactions per build. Lean's `rent_eligibility` proves the equivalence of the threshold-equality predicate to the size-equality predicate, including zero rate. `rent_threshold` establishes the bounds and grouping of the two checked products.

## Reproduce

Use Python 3.12, Anza platform-tools v1.57 on Linux x86-64, Rust 1.100.1 and Lean 4.19.0. With SATED_PLATFORM_TOOLS set to the extracted toolchain, run the following commands.

```sh
python -m sated build examples/solana/finance.sated dispatch --target sbpf-v2 --first-tag 9 --leaf-tag 11 --return-limit 2 -o finance.so
sha256sum finance.so
```

Expected SHA-256 is `3588850146cfd8c2ddee91f5adcc668bc718531b454865a2630b133ff372594d`. For the five-way experiment, use the [pinned workflow](https://github.com/TheTradoor/Sated/blob/a9d105b7068fddeb4d99ef46df58a39b15b10236/.github/workflows/conformance.yml) and its final Solana step. The runner uses the unchanged 8,392-byte Rootbit v3.5 preview ELF at ec5fd4d and the locked LiteSVM 0.18.1 configuration. Each seed has 10,000 matched inputs per operation. The runner checks the oracle's six output words before reporting transaction CU. P95 is nearest rank and each strict win requires lower CU for the same input. Both Rootbit CU logs and corpora matched the production replay byte for byte.

Extract the [experiment artifact](https://github.com/TheTradoor/Sated/actions/runs/50982542210/artifacts/17516485172) to `returns-ci` and the [prior production artifact](https://github.com/TheTradoor/Sated/actions/runs/50955655110/artifacts/17505145375) to `modular-ci`. Recompute the per-operation table with the following commands.

```sh
python tools/audit_finance_replays.py modular-ci/wrap returns-ci > observed.csv
cmp observed.csv docs/local-return-results.csv
```
