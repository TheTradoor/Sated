# Rent transition on the complete finance dispatcher

The experiment starts from [production Sated e88898f](https://github.com/TheTradoor/Sated/commit/e88898f71c13b8d1818c4c09362b7f7715d1cd70). On seed 350035, Sated used 63.4513 mean CU and 66 P95 for rent transition. Rootbit used 59.7437 and 60. Sated lost all 10,000 rent cases. The 7,985 funded or zero-balance cases cost three extra CU. Each of the other 2,015 cost four or seven extra CU.

## Workload and acceptance

Each build contains the complete fourteen-operation dispatcher. Rootbit v3.5 preview, the LiteSVM 0.18.1 runner, the 48-byte writable account and the accepted transaction boundary follow the [production comparison](modular-finance.md). Each seed has 10,000 matched inputs per operation. The runner checks all six output words against the independent oracle. P95 is nearest rank within the specified population. A win requires strictly fewer CU on the same case. The production gate requires every rent pair to win, every prior production win to survive, and no increase in pooled mean or P95 on either seed.

The independent replay checks exact input bytes, Rootbit ELF bytes and raw Rootbit CU logs against production. The [complete experiment CSV](rent-results.csv) records per-operation means, P95, wins, ties, losses, both ELF sizes and prior wins lost, including candidates that regressed.

## Arithmetic and rollback

The original source multiplies each length plus 128 by the base rate, then by the multiplier. Computing the effective rate once saves one CU on each of the 20,000 rent inputs over both seeds in the isolated change. Lean's `rent_threshold` theorem shows that both groupings give the same threshold and their intermediate products fit in a word for every permitted length, rate and multiplier. The account adapter still validates its inputs before executing the rule.

The VM suite adds 64 successful transactions at balance, length and rate boundaries plus six invalid instructions. It compares the complete output or checks rejection and unchanged account contents. In the threshold-equality variants, a zero effective rate makes every new balance funded. At a positive effective rate, equal thresholds imply equal lengths. Splitting the multiplier branch allows one admitted path to use the input rate and the other to double it while preserving rejection of other multipliers.

## Results

None of the 45 variants met all three promotion conditions on both seeds. The production compiler and finance source retain their measured six-operation result. Every candidate passed the separate 1,956-transaction VM suite. The 45 ELFs built locally matched their respective measured ELFs byte for byte.

The branch-weight candidate `weighted-right` improved pooled mean and matched the production P95 on both seeds. It won every rent pair but converted 4,727 vesting wins to ties on the primary seed and 4,619 on the independent seed. Moving size validation to the threshold calculation did not produce a seventh sweep. The `right` candidate preserved every production win and had zero rent losses but left rent ties and raised pooled P95 by one CU on each seed.

| Seed | Complete dispatcher | ELF bytes | Rent mean / P95 CU | Rent W / T / L | All mean / P95 CU | All W / T / L | Prior wins lost |
|---:|---|---:|---:|---:|---:|---:|---:|
| 350035 | production | 9,688 | 63.4513 / 66 | 0 / 0 / 10,000 | 131.67966 / 311 | 60,203 / 315 / 79,482 | 0 |
| 350035 | single-second | 9,696 | 51.2937 / 54 | 10,000 / 0 / 0 | 132.34107 / 313 | 65,273 / 0 / 74,727 | 4,930 |
| 350035 | right | 9,664 | 55.2937 / 58 | 9,442 / 558 / 0 | 131.31126 / 312 | 69,645 / 873 / 69,482 | 0 |
| 350035 | weighted-right | 9,616 | 54.2937 / 57 | 10,000 / 0 / 0 | 131.16841 / 311 | 65,476 / 5,042 / 69,482 | 4,727 |
| 3763404382 | production | 9,688 | 63.4629 / 66 | 0 / 0 / 10,000 | 131.47811 / 310 | 60,191 / 320 / 79,489 | 0 |
| 3763404382 | single-second | 9,696 | 51.2931 / 54 | 10,000 / 0 / 0 | 132.14330 / 312 | 65,381 / 0 / 74,619 | 4,810 |
| 3763404382 | right | 9,664 | 55.2931 / 58 | 9,414 / 586 / 0 | 131.10884 / 311 | 69,605 / 906 / 69,489 | 0 |
| 3763404382 | weighted-right | 9,616 | 54.2931 / 57 | 10,000 / 0 / 0 | 130.96599 / 310 | 65,572 / 4,939 / 69,489 | 4,619 |

Rootbit's complete ELF occupies 8,392 bytes. Its rent mean / P95 was 59.7437 / 60 CU on seed 350035 and 59.7601 / 60 on seed 3763404382. Across all operations the corresponding values were 139.96325 / 359 and 139.83076 / 359 CU.

In the `right` layout, every rent tie had multiplier two. The primary ties comprised 291 changes of length, 129 formerly funded accounts and 138 increases of an underfunded balance under the cohort classification. Checking the multiplier within the arithmetic branch and dispatching rent second (`single-second`) beat Rootbit on every rent input but lost 4,727 previously winning vesting pairs and 203 receipt claims on the primary seed. The independent replay lost 4,619 vesting pairs and 191 receipt claims.

The next experiment is a bounded shift for the two-valued multiplier. Require the range check before the shift and preserve the arithmetic bounds and rollback checks. The evidence above singles out multiplier two on every remaining tie in the right-subtree layout.

## Reproduction and raw evidence

Each row below pins the workflow, variant generator and output for that round. The Solana job builds the locked Rust 1.100.1 LiteSVM harness and uses Python 3.12, Anza platform-tools v1.57 and Lean 4.19.0. It builds the same Rootbit preview at ec5fd4d and checks the oracle at d9db059. Use the linked workflow at the selected revision to prepare the runners, corpus and edge CSV. From that checkout, run the same final step with a fresh output directory.

```sh
python tools/replay_rent.py "$RUNNER_TEMP/platform-tools" "$RUNNER_TEMP/range35-v2" "$RUNNER_TEMP/finance/target/release" "$RUNNER_TEMP/finance/edges.csv" "$RUNNER_TEMP/rent"
```

| Experiment | Source and workflow | Raw measurements and ELFs |
|---|---|---|
| Factored rate and predicate order | [70aacd9](https://github.com/TheTradoor/Sated/blob/70aacd9dc8a0b67f2cc1303f483ab0cab0503e60/tools/replay_rent.py) · [workflow](https://github.com/TheTradoor/Sated/blob/70aacd9dc8a0b67f2cc1303f483ab0cab0503e60/.github/workflows/conformance.yml) | [Run 50964740716](https://github.com/TheTradoor/Sated/actions/runs/50964740716/artifacts/17508431867) |
| Eligibility from threshold equality | [8769848](https://github.com/TheTradoor/Sated/blob/8769848c8f336a0d5383feae1a9c759184c0b27e/tools/replay_rent.py) · [workflow](https://github.com/TheTradoor/Sated/blob/8769848c8f336a0d5383feae1a9c759184c0b27e/.github/workflows/conformance.yml) | [Run 50965396395](https://github.com/TheTradoor/Sated/actions/runs/50965396395/artifacts/17507289950) |
| Checked multiplier cases and vesting | [b14d35f](https://github.com/TheTradoor/Sated/blob/b14d35fe5c74aa23f3e662b2a8b70fa9a6e4121f/tools/replay_rent.py) · [workflow](https://github.com/TheTradoor/Sated/blob/b14d35fe5c74aa23f3e662b2a8b70fa9a6e4121f/.github/workflows/conformance.yml) | [Run 50966279854](https://github.com/TheTradoor/Sated/actions/runs/50966279854/artifacts/17508368739) |
| Dispatch comparisons and return sharing | [02bd809](https://github.com/TheTradoor/Sated/blob/02bd809085b466a5d854b92af71f09ead90000f6/tools/replay_rent.py) · [workflow](https://github.com/TheTradoor/Sated/blob/02bd809085b466a5d854b92af71f09ead90000f6/.github/workflows/conformance.yml) | [Run 50966609841](https://github.com/TheTradoor/Sated/actions/runs/50966609841/artifacts/17508229496) |
| Upper-subtree promotion | [2d16b79](https://github.com/TheTradoor/Sated/blob/2d16b794c004974cfcb1ab0088ad4524d2563070/tools/replay_rent.py) · [workflow](https://github.com/TheTradoor/Sated/blob/2d16b794c004974cfcb1ab0088ad4524d2563070/.github/workflows/conformance.yml) | [Run 50967697994](https://github.com/TheTradoor/Sated/actions/runs/50967697994/artifacts/17509174081) |
| Branch weights | [50fee4e](https://github.com/TheTradoor/Sated/blob/50fee4ea1aa3f9cc352774a36e2241f2e9bf94f6/tools/replay_rent.py) · [workflow](https://github.com/TheTradoor/Sated/blob/50fee4ea1aa3f9cc352774a36e2241f2e9bf94f6/.github/workflows/conformance.yml) | [Run 50968297203](https://github.com/TheTradoor/Sated/actions/runs/50968297203/artifacts/17510041605) |
| Validation at each threshold | [f44fa0e](https://github.com/TheTradoor/Sated/blob/f44fa0ee5abe869cad8b3224f994b3f9eca98a9c/tools/replay_rent.py) · [workflow](https://github.com/TheTradoor/Sated/blob/f44fa0ee5abe869cad8b3224f994b3f9eca98a9c/.github/workflows/conformance.yml) | [Run 50968896849](https://github.com/TheTradoor/Sated/actions/runs/50968896849/artifacts/17509074072) |

To reproduce the published comparison, extract the seven archives into `rent-ci1` through `rent-ci7` in table order. Extract the [production archive](https://github.com/TheTradoor/Sated/actions/runs/50955655110/artifacts/17505145375) into `modular-ci`. From the checkout containing this report, run the following commands with Bash. The audit checks input, reference ELF and reference CU logs byte for byte, validates case counts and recomputes every metric from transaction observations.

```sh
python tools/audit_finance_replays.py modular-ci/wrap rent-ci{1..7} > observed.csv
cmp docs/rent-results.csv observed.csv
```
