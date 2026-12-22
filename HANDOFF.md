# Sated development handoff

## Checkpoint

Branch `perf/basis-point-power` follows the reviewed priority and division checkpoint [ade4d76 in PR 54](https://github.com/TheTradoor/Sated/pull/54/commits/ade4d7658290072bd0025da90763a308c9d5cd1c). The [PR 54 paired CI archive](https://github.com/TheTradoor/Sated/actions/runs/51147831965/artifacts/17586122296) matched the local input files, ELFs, per-case receipts and summaries byte for byte on both locked seeds.

## Changes

The fee schedule computes its first two exponent bits from the exact first four powers of a basis-point rate. The remaining binary steps preserve each floor in the original square-and-multiply recurrence. The last odd digit only multiplies the factor. The short-price cases avoid an unnecessary conversion at zero and one period. An explicitly outlined v2 scalar helper now requests Clang loop unrolling for literal bounds from 2 through 16. All arithmetic and admission checks remain enabled. The general scaled-power entry is still covered by the arbitrary-base arithmetic replay. Lean's `basis_point_powers` covers the exact first four powers and `decimal_ratio` covers the limb products.

## Verification

Built both dispatchers with the commands in [docs/sbpf.md](docs/sbpf.md). The 14,304-byte v2 ELF has SHA-256 `38d5032661dacd529fbf0adf40da50153119404c8a1339e7f8815928bdc48284`. The 10,184-byte default v3 ELF has SHA-256 `0a0d638122bf1f2058d1687dd9261451720c7f4afdc99054fbace47b641c2a5b`. The unchanged Rootbit v3.5 preview ELF is 8,392 bytes. Each seed has 10,000 accepted transactions per operation and six checked output words. Both decision lanes used the same locked LiteSVM 0.18.1 runner. Replayed Rootbit receipts matched the pinned reference.

| Seed | Sated mean / P95 CU | Rootbit mean / P95 CU | Sated wins / ties / losses |
|---|---:|---:|---:|
| 350035 | 115.686 / 253 | 139.963 / 359 | 124,979 / 0 / 15,021 |
| 3763404382 | 115.568 / 253 | 139.831 / 359 | 124,977 / 0 / 15,023 |
| 411350035 | 115.560 / 253 | 139.819 / 359 | 124,981 / 0 / 15,019 |

Fee schedule won every one of the 10,000 pairs on each seed. Its primary mean/P95 was 131.503/304 versus 154.227/358. Linear mode won all 3,256 primary pairs at 95.648/99 versus 112.299/115. The independent fee P95 was 303 versus 355. Joining by operation and case found zero previous winners lost on each seed. The [per-operation CSV](docs/basis-point-power-results.csv) also includes the slower default v3 results. Reproduce both locked v2 corpora with [the CI replay](tools/replay_sbpf_v2.sh). The strict gate now covers twelve operations including fee schedule.

Both ELFs passed `sated_accounts full.so edges.csv` (2,008 validation, rejection and rollback transactions per ELF). Both locked seeds passed `tools/score_rootbit35.py` with overall, fixed, linear and twelve strict operation gates. The two new Python regressions passed, including 184 comparisons with the generic scaled-power implementation. Lean 4.19 is unavailable locally. The full Lean axiom audit, wide VM suite and platform jobs must pass on the PR head. Run `python3 .github/check_handoff.py origin/main HEAD` after committing.

The [first PR 55 CI run](https://github.com/TheTradoor/Sated/actions/runs/51150014026/job/157967743253) passed the fixed-scale Lean audit but caught the default ELF exceeding the legacy 10,216-byte Rootbit v2.3 budget. Increasing the v3 dispatcher inline threshold from 80 to 90 reduced the release ELF to 10,184 bytes. Both legacy release and development corpora retained every strict win, with vault at most 54 CU and full-width liquidity P95 of 447 CU. The previous and ELF-derived holdouts also retained every win. Both current v3.5 comparison seeds were replayed for the final default ELF.

## Blockers

All 10,000 vault cases and 5,021 primary receipt claims still lose. Receipt claim has a lower P95 at 151 versus 169 CU, but loses on mean at 126.940 versus 119.210. Vault uses 55 versus 50 CU. The selected v2 ELF exceeds Rootbit by 5,912 bytes. This account cannot edit the [private site](https://sated-language.bollish-eth.chatgpt.site). The finance benchmark page needs the fee results, size tradeoff, remaining losses and the paired CI artifact from this branch. No deployment was made.

## Next

Trace receipt claim with the checked-in build. Test a bounded pair of multiply/divides sharing a denominator below 2^42, then replay both full corpora. Retain all prior strict winners and compare the 5,021 primary claim losses individually. Keep the wider fallback and verify rejected inputs and rollback.
