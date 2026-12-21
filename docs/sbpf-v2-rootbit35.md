# Solana finance dispatcher on sBPF v2

The opt-in Sated target uses native unsigned high-half multiplication, a compact carry check and a shared wide-division fallback. The default sBPF v3 compiler still emits the same 10,136-byte finance ELF. Both Sated builds and the Rootbit v3.5 preview use the same locked LiteSVM 0.18.1 runner. The v2 result measures the complete dispatcher with all 14 operations.

Seed 350035 supplies 10,000 accepted transactions per operation. Each pair uses identical instruction bytes and account state. The runner checks the six resulting words against the Lean-Rattle oracle before recording transaction CU. Each win requires strictly fewer CU than Rootbit for that input. P95 uses nearest rank. The overall P95 pools individual transactions. Separate rejection tests check account state after a failure.

| Operation | Rootbit mean CU | Sated mean CU | Rootbit P95 CU | Sated P95 CU | Wins | Ties | Losses |
|---|---:|---:|---:|---:|---:|---:|---:|
| Wallet allowance | 56.43090 | 68.54740 | 59 | 70 | 0 | 0 | 10,000 |
| Receipt claim | 119.20970 | 143.45030 | 169 | 178 | 203 | 315 | 9,482 |
| Input-fee swap | 200.63530 | 171.33220 | 211 | 182 | 10,000 | 0 | 0 |
| Output-fee swap | 202.37960 | 164.26970 | 213 | 178 | 10,000 | 0 | 0 |
| Add liquidity | 360.14800 | 283.87690 | 384 | 334 | 10,000 | 0 | 0 |
| Remove liquidity | 190.35070 | 155.69850 | 204 | 179 | 10,000 | 0 | 0 |
| Pump purchase | 309.03820 | 245.34560 | 314 | 249 | 10,000 | 0 | 0 |
| Fee schedule | 154.22740 | 195.55640 | 358 | 505 | 0 | 0 | 10,000 |
| Vesting | 51.30930 | 54.29950 | 56 | 60 | 0 | 0 | 10,000 |
| Vault coverage | 50.00000 | 54.00000 | 50 | 54 | 0 | 0 | 10,000 |
| Rent transition | 59.74370 | 63.45130 | 60 | 66 | 0 | 0 | 10,000 |
| Compute budget | 66.16330 | 76.15270 | 72 | 81 | 0 | 0 | 10,000 |
| Leader priority | 87.00000 | 107.50000 | 88 | 109 | 0 | 0 | 10,000 |
| Block admission | 52.84940 | 64.54780 | 55 | 66 | 0 | 0 | 10,000 |
| All | 139.96325 | 132.00202 | 359 | 311 | 50,203 | 315 | 89,482 |

The independent joint seed 3763404382 gave mean CU of 131.80782 for Sated and 139.83076 for Rootbit, and P95 of 310 and 359 respectively. Sated won 50,191 pairs, tied 320 and lost 89,489. Both seeds produced strict wins on every input for both swaps, both liquidity operations and pump purchase. Sated's ELF was 9,776 bytes, 1,384 bytes larger than Rootbit's 8,392-byte ELF.

### Decimal arithmetic and linear fees

Exponential fee case 9401 fell from 924 CU with default Sated v3 to 903 with v2. Rootbit used 616. It remains the largest paired fee loss. Across 3,256 linear fees, total CU fell from 393,885 to 390,663 and P95 fell from 123 to 122. Rootbit used 365,646 total CU and 115 P95. The artifact includes the breakdown by mode and period in fee-profile.csv. See the [previous decimal-square trace](decimal-square35.md) for the square and multiply counts.

The bounded decimal fast path checks both operands before multiplying limbs. The wide fallback retains floor division and checked narrowing. The fixed-scale Lean audit, compact-ratio VM tests, direct carry and rollback cases, wide arithmetic replay and account validation exercise different parts of this implementation. The benchmark measures accepted transactions only.

### Evidence and reproduction

[Compiler revision cbb6829](https://github.com/TheTradoor/Sated/commit/cbb6829e170e8070ed17ab6bc54ab83e3108419c) · [Solana CI job](https://github.com/TheTradoor/Sated/actions/runs/50925535079/job/157204667254) · [Download the paired evidence](https://github.com/TheTradoor/Sated/actions/runs/50925535079/artifacts/17492271840)

The ZIP digest is `877c764dc991a06c3067f6fd19c2a0e716cb63cba665e4b25ee643619b96e9ae`. Each seed directory includes the input corpus, raw CU logs for both programs, both ELFs, hashes and the summary. The primary Rootbit CU log matches the upstream preview digest.

Use Linux x86-64, Anza platform-tools v1.57, Python 3.12, Rust 1.100.1 and Lean 4.19.0. The [Solana CI workflow](../.github/workflows/conformance.yml) builds the pinned tools and runners from source. Its v3.5 replay uses Rootbit `ec5fd4d5fce63b28d5b73841d6b2885266edd277` and the oracle `d9db05979dbe443e50ad96aaa45c0f5a1b36365a`. After the preceding Solana job steps, repeat the v2 replay from the Sated checkout with a fresh output directory:

```sh
bash tools/replay_sbpf_v2.sh "$RUNNER_TEMP/range35" "$RUNNER_TEMP/finance/edges.csv" "$RUNNER_TEMP/v2-repeat" .sbpf-ci/range35 .sbpf-ci/oracle
```

To check the two result tables independently, extract the evidence ZIP, then pass its directory as RESULTS:

```sh
python tools/score_rootbit35.py "$RESULTS" --require-overall --require-wins 3 4 5 6 7
python tools/score_rootbit35.py "$RESULTS/holdout" --require-overall --require-wins 3 4 5 6 7
```
