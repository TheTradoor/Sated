# Prepare the divisor once on sBPF v2

The selected v2 dispatcher wins 73,409 of 140,000 matched pairs on seed 350035 and 73,418 on seed 3763404382. It retains every previous winning pair. Overall P95 falls from 311 to 303 CU on the primary seed and from 310 to 302 on the independent seed. The 9,720-byte ELF is 16 bytes smaller than previous production and 1,328 bytes larger than Rootbit. Seven of the fourteen operations still have losses.

The full-width division helper uses the upper 32 bits of its denominator to select a division path and estimate two quotient digits. Keeping this value in a register avoids rebuilding the test threshold and extracting the high digit again. The empty register constraint emits no guest instruction. This optimization applies across v2 programs. The two ratios in a receipt still call the divider separately. Lean's `divisor_prefix` proves the two size tests and the alternative quotient clamp test. The VM suite includes the inputs immediately below, at and above the divisor prefix for four different high digits.

## Paired results

Each seed contains 10,000 admitted inputs per operation. One complete 14-operation dispatcher runs each lane under the locked LiteSVM 0.18.1 configuration. The decisions runner checks the six oracle outputs and records accepted transaction CU. P95 is nearest rank. The 8,392-byte Rootbit v3.5 preview ELF, input corpora and reference CU logs match the previous replay byte for byte. Rootbit averages 139.96325 and 139.83076 CU respectively, with pooled P95 359 for both. Rejection, account validation and rollback run separately.

The trace column shows primary claim 3 or independent claim 7. Rootbit uses 164 CU on each. The [complete CSV](prepared-divisor-results.csv) reports means, P95 and paired wins, ties and losses for each operation, seed and build.

| Build | Seed | Bytes | Claim mean / P95 CU | Claim W / T / L | Overall mean / P95 CU | Overall W / T / L | Prior wins lost | Traced claim CU |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| control | 350035 | 9,736 | 142.4468 / 177 | 518 / 215 / 9,267 | 130.52461 / 311 | 70,518 / 215 / 69,267 | 0 | 165 |
| digits | 350035 | 9,720 | 140.4433 / 173 | 3,409 / 63 / 6,528 | 129.68608 / 303 | 73,409 / 63 / 66,528 | 0 | 161 |
| prefix | 350035 | 9,776 | 149.1972 / 189 | 0 / 0 / 10,000 | 133.45239 / 334 | 64,691 / 227 / 75,082 | 5,827 | 177 |
| both | 350035 | 9,752 | 144.8269 / 183 | 0 / 0 / 10,000 | 131.57276 / 319 | 68,842 / 1,146 / 70,012 | 1,676 | 170 |
| cached | 350035 | 9,712 | 139.8727 / 174 | 3,390 / 51 / 6,559 | 129.36898 / 303 | 73,390 / 51 / 66,559 | 0 | 161 |
| inline | 350035 | 17,536 | 164.1797 / 219 | 0 / 0 / 10,000 | 140.22461 / 359 | 52,685 / 2,837 / 84,478 | 17,833 | 207 |
| control | 3763404382 | 9,736 | 142.4584 / 177 | 511 / 227 / 9,262 | 130.32426 / 310 | 70,511 / 227 / 69,262 | 0 | 165 |
| digits | 3763404382 | 9,720 | 140.4541 / 173 | 3,418 / 80 / 6,502 | 129.48561 / 302 | 73,418 / 80 / 66,502 | 0 | 161 |
| prefix | 3763404382 | 9,776 | 149.2098 / 189 | 0 / 0 / 10,000 | 133.25245 / 332 | 64,553 / 225 / 75,222 | 5,958 | 177 |
| both | 3763404382 | 9,752 | 144.8469 / 183 | 0 / 0 / 10,000 | 131.37156 / 318 | 68,802 / 1,174 / 70,024 | 1,709 | 169 |
| cached | 3763404382 | 9,712 | 139.8911 / 174 | 3,395 / 65 / 6,540 | 129.16919 / 302 | 73,395 / 65 / 66,540 | 0 | 161 |
| inline | 3763404382 | 17,536 | 164.1967 / 219 | 0 / 0 / 10,000 | 140.02741 / 350 | 52,640 / 2,867 / 84,493 | 17,871 | 207 |

The prefix variant tests the dividend prefix before clamping the estimated digit. Both combines that comparison with the upper-word optimization. Cached additionally keeps the low divisor word in a register. Inline embeds the resulting divider at its call sites. The digits and cached builds pass the promotion gate on both seeds. Cached is eight bytes smaller and wins on mean CU, but digits wins 19 more primary pairs and 23 more independent pairs. The strict paired-win objective selects digits.

## Reproduction

Use Python 3.12, Anza platform-tools v1.57, Rust 1.100.1, Lean 4.19.0, Rootbit ec5fd4d and oracle d9db059. With SATED_PLATFORM_TOOLS pointing at the extracted platform toolchain, build from the Sated checkout.

```sh
python -m sated build examples/solana/finance.sated dispatch --target sbpf-v2 --first-tag 9 --leaf-tag 11 --return-limit 2 -o finance.so
sha256sum finance.so
```

Expected SHA-256 is `d37484abddd9f0ae07493caa6fb21f2e70e0c6c3a38a31f52b2b5a74e8d185a1`. The [experimental checkout](https://github.com/TheTradoor/Sated/blob/6862e44382b282cbc5f6e322eb2748b7d0bc7d11/.github/workflows/conformance.yml) reproduces the six builds in the Solana job. Extract its [raw logs, ELFs, corpora and traces](https://github.com/TheTradoor/Sated/actions/runs/51022578927/artifacts/17532625652) to `prepared-ci` and the [previous production comparison](https://github.com/TheTradoor/Sated/actions/runs/50982542210/artifacts/17516485172) to `returns-ci`. Recompute the per-operation table.

```sh
python tools/audit_finance_replays.py returns-ci/pair prepared-ci > observed.csv
cmp observed.csv docs/prepared-divisor-results.csv
```

For subsequent experiments on compatible Linux x86-64 hosts, the Solana CI job also publishes the exact `decisions` and `sated_accounts` executables as `finance-replay-runners-linux-x86_64`. Restore the executable bit after extracting the archive. Verify a new local setup by reproducing both measured CU logs from the same run.
