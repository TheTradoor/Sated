# Rootbit v3.5 preview and Sated finance

The [upstream preview](https://github.com/SrMessiSOL/rootbit/blob/ec5fd4d5fce63b28d5b73841d6b2885266edd277/compare/RANGE35.md) reports 139.96 CU for the full, 14-operation accepted finance suite. The frozen two-program replay uses Sated finance from `3aae3f8` and builds both ELFs from source. Rootbit's original Sated entry used revision `6dd8765` and a different ELF.

## Workload and measurement

Seed 350035 generates 10,000 accepted inputs per operation. Both programs receive the same ten little-endian words and one writable 48-byte account initialized to all ones. Rootbit's unchanged `decisions --full` runner uses locked LiteSVM 0.18.1 with signature verification disabled. It simulates each transaction and checks all six resulting words against the independent Lean-Rattle oracle before recording transaction CU. The measured boundary excludes signing, network communication and client wall-clock time. Rejections and rollback are outside this accepted corpus. No new equivalence theorem is claimed.

Each Sated win means lower CU on the same operation and case index. P95 is nearest rank over the stated population. The overall P95 uses all 140,000 observations. ELF size covers the complete 14-operation binary.

For the subsequent optimization and the same 10,000 fee inputs grouped by mode and period, see [the fee profile](fee-range35.md).

## Results

Rootbit averaged 139.96325 CU and Sated averaged 171.92220 CU (22.83% more). Rootbit used fewer CU on average for all 14 operations. Sated won individual cases in four operations. Fee schedule had the largest mean gap and the largest P95 gap. Rootbit’s ELF was 8,392 bytes and Sated’s was 10,112 bytes.

| Operation | Rootbit mean CU | Sated mean CU | Rootbit P95 CU | Sated P95 CU | Sated wins | Ties | Sated losses |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Wallet allowance | 56.43090 | 70.54740 | 59 | 72 | 0 | 0 | 10,000 |
| Receipt claim | 119.20970 | 202.08960 | 169 | 234 | 0 | 0 | 10,000 |
| Input-fee swap | 200.63530 | 253.03100 | 211 | 263 | 0 | 0 | 10,000 |
| Output-fee swap | 202.37960 | 254.95580 | 213 | 268 | 0 | 0 | 10,000 |
| Add liquidity | 360.14800 | 400.69670 | 384 | 448 | 3,338 | 0 | 6,662 |
| Remove liquidity | 190.35070 | 216.69050 | 204 | 238 | 394 | 0 | 9,606 |
| Pump purchase | 309.03820 | 318.06920 | 314 | 322 | 1,328 | 63 | 8,609 |
| Fee schedule | 154.22740 | 269.00210 | 358 | 746 | 0 | 0 | 10,000 |
| Vesting | 51.30930 | 57.33110 | 56 | 65 | 2,812 | 0 | 7,188 |
| Vault coverage | 50.00000 | 53.00000 | 50 | 53 | 0 | 0 | 10,000 |
| Rent transition | 59.74370 | 61.56000 | 60 | 65 | 0 | 0 | 10,000 |
| Compute budget | 66.16330 | 79.38960 | 72 | 85 | 0 | 0 | 10,000 |
| Leader priority | 87.00000 | 108.00000 | 88 | 109 | 0 | 0 | 10,000 |
| Block admission | 52.84940 | 62.54780 | 55 | 64 | 0 | 0 | 10,000 |
| All | 139.96325 | 171.92220 | 359 | 427 | 7,872 | 63 | 132,065 |

The [CI run](https://github.com/TheTradoor/Sated/actions/runs/50906961513/job/157141516627) rebuilt and executed both programs. The [raw artifact](https://github.com/TheTradoor/Sated/actions/runs/50906961513/artifacts/17484990042) contains full.csv, both per-case CU logs, the ELFs and summary.csv. Its ZIP SHA-256 is `f93af9788ced209311cb56daa691e585fe8585ae4d914556ac5d7e44c2be747e`. The Rootbit CU log matched the published preview digest exactly. A separate SQL join of all 140,000 case keys reproduced every mean, P95 and win/tie/loss count.

## Reproduce

To reproduce the table above, use Sated revision `15edc18`. Use Linux x86-64, Python 3.12, Cargo/Rust 1.100.1 and Anza platform-tools v1.57. From the Sated checkout with `SATED_PLATFORM_TOOLS` pointing to the extracted toolchain, run:

```sh
git clone https://github.com/SrMessiSOL/rootbit.git /tmp/range35-rootbit
git -C /tmp/range35-rootbit checkout ec5fd4d5fce63b28d5b73841d6b2885266edd277
git clone https://github.com/Lean-Client/lean-rattle.git /tmp/range35-oracle
git -C /tmp/range35-oracle checkout d9db05979dbe443e50ad96aaa45c0f5a1b36365a
python -m sated build examples/solana/finance.sated dispatch --target sbpf -o /tmp/range35-sated.so
bash tools/replay_rootbit35.sh /tmp/range35-rootbit /tmp/range35-oracle /tmp/range35-sated.so /tmp/range35-results
cat /tmp/range35-results/summary.csv
```

Use a fresh results directory. The script checks the input and both ELF digests. It requires the entire Rootbit measurement CSV to match the preview digest before executing Sated. Recompute the summary with `python tools/score_rootbit35.py /tmp/range35-results`.
