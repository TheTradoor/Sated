# A sixth complete finance sweep on sBPF v2

Checking the high word of a dynamic unsigned product and dispatching vesting first made all 20,000 vesting inputs cheaper than Rootbit across the two seeds. Five earlier operation sweeps and every individual production win survived. The lowest-mean six-sweep candidate still costs more on average than production Sated. We kept the production compiler and recorded the implementations at the three measured commits below.

| Implementation | Seed | Mean CU | P95 CU | Strict wins / ties / losses against Rootbit | ELF bytes |
|---|---:|---:|---:|---|---:|
| Rootbit v3.5 preview | 350035 | 139.96325 | 359 | Reference | 8,392 |
| Production Sated | 350035 | 132.00202 | 311 | 50,203 / 315 / 89,482 | 9,776 |
| Vesting first, lower midpoint, high-word check | 350035 | 132.21538 | 311 | 60,203 / 315 / 79,482 | 9,760 |
| Rootbit v3.5 preview | 3763404382 | 139.83076 | 359 | Reference | 8,392 |
| Production Sated | 3763404382 | 131.80782 | 310 | 50,191 / 320 / 89,489 | 9,776 |
| Vesting first, lower midpoint, high-word check | 3763404382 | 132.01383 | 310 | 60,191 / 320 / 79,489 | 9,760 |

The winning operations are input-fee swap, output-fee swap, add liquidity, remove liquidity, pump purchase and vesting. Primary vesting mean fell from 54.2995 to 49.2547 CU and P95 fell from 60 to 54. Rootbit used 51.3093 mean CU and 56 P95. Vault coverage rose from 54 to 60 CU and fee schedule from 195.5564 to 198.5882 mean CU. At 9,760 bytes, the candidate saves 16 bytes on production Sated and exceeds Rootbit by 1,368 bytes. [All operations, both seeds and every layout](selector-results.csv).

## What the experiments isolated

1. Replacing the selector argument with its known constant at singleton leaves produced a byte-identical production-order ELF. Moving vesting to the first branch made the primary vesting result 7,237 wins and 2,763 ties. Every tie took the path where elapsed periods were at or below the cap, including 41 equality cases.
2. For unsigned 64-bit operands the product fits in one word exactly when the upper half of the full product is zero. The experimental backend kept the existing constant checks and used sBPF v2's unsigned high multiply on the dynamic path. Each previously tied vesting input then won by at least one CU. The fault returns before writing the account.
3. Moving the comparison midpoint or changing which functions LLVM inlined traded average cost against individual wins. The 128-node threshold gave 60,733 primary wins and retained prior wins, but averaged 132.34381 CU with a 9,920-byte ELF. The 80-node threshold lost 853 previous wins on the primary seed. None met the production acceptance gate.

## Evidence and reproduction

Each run used the [production methodology and toolchain](sbpf-v2-rootbit35.md), one complete dispatcher, the same Rootbit ELF, and the locked LiteSVM 0.18.1 decisions runner. Both implementations executed all 140,000 inputs per seed and checked the six output words against the pinned oracle. Each candidate separately passed 1,886 account, rejection, rollback and arithmetic edge transactions. Lean coverage of the production compiler stayed unchanged. There is no new whole-program equivalence proof for these candidates.

| Experiment | Sated source revision | CI artifact |
|---|---|---|
| Selector and dispatch order | [cfbc402](https://github.com/TheTradoor/Sated/commit/cfbc402e7db958b4352f14da3d8f396143fc67e1) | [50945700570](https://github.com/TheTradoor/Sated/actions/runs/50945700570/artifacts/17499038883) |
| High-word check | [c68ad58](https://github.com/TheTradoor/Sated/commit/c68ad58531c1d8ba268768197a1fb94cf63f6be5) | [50947206149](https://github.com/TheTradoor/Sated/actions/runs/50947206149/artifacts/17499319318) |
| Inlining thresholds | [69df58d](https://github.com/TheTradoor/Sated/commit/69df58d2e07d740389aa6e9d6adf9b6a029a325a) | [50948313483](https://github.com/TheTradoor/Sated/actions/runs/50948313483/artifacts/17501192141) |

From a checkout of the corresponding measured revision, after the Solana workflow's production v2 replay has completed, run the command below using a fresh output directory. The script rebuilds each experimental ELF and checks that the entire Rootbit CU log matches the production reference on both seeds.

```sh
python tools/replay_selector.py "$RUNNER_TEMP/platform-tools" "$RUNNER_TEMP/range35-v2" "$RUNNER_TEMP/finance/target/release" "$RUNNER_TEMP/finance/edges.csv" "$RUNNER_TEMP/selector"
```

The candidate ELF SHA-256 for vesting-lower-high is `cd7bd377371c1983d9bc9a8627c04f027313cb1743e66984cbcb26538768457b`. The archived inputs, Rootbit ELFs and Rootbit logs were compared byte for byte with the [production artifact](https://github.com/TheTradoor/Sated/actions/runs/50926992499/artifacts/17492646102). An independent join on operation and case ID reproduced 330 summary rows and counted previously winning pairs that tied or lost. The CSV uses nearest-rank P95 within each operation and a pooled P95 for the All row.
