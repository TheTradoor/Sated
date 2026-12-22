# Guarded rate shifts on the complete finance dispatcher

Across three dispatch layouts and both seeds, replacing the guarded product with a variable shift saved exactly one CU for every rent input relative to its matched product control and reduced each ELF by eight bytes. None of the nine builds won all rent inputs. Production retains six operation sweeps and its [existing scores](modular-finance.md).

The right-subtree shift retained all prior production wins. On seed 350035 it won 7,985 rent pairs, tied 328 and lost 1,687. Its rent P95 was 62 CU versus 60 for Rootbit. On seed 3763404382 it won 7,967, tied 368 and lost 1,665. Pooled P95 exceeded production by one CU on both seeds. Rootbit's ELF occupied 8,392 bytes in every comparison. Its primary pooled mean / P95 was 139.96325 / 359 CU and its independent result was 139.83076 / 359 CU.

[Every operation, both seeds and all nine builds](rent-shift-results.csv) · [Raw observations, input corpora and ELFs](https://github.com/TheTradoor/Sated/actions/runs/50973700767/artifacts/17511949080) · [Solana CI](https://github.com/TheTradoor/Sated/actions/runs/50973700767/job/157365006878)

| Variant | Seed | ELF bytes | Rent mean / P95 CU | Rent W / T / L | All mean / P95 CU | All W / T / L | Prior wins lost |
|---|---:|---:|---:|---:|---:|---:|---:|
| normal-product | 350035 | 9,672 | 61.4513 / 64 | 0 / 0 / 10,000 | 131.53681 / 311 | 60,203 / 315 / 79,482 | 0 |
| normal-product | 3763404382 | 9,672 | 61.4629 / 64 | 0 / 0 / 10,000 | 131.33526 / 310 | 60,191 / 320 / 79,489 | 0 |
| normal-shift | 350035 | 9,664 | 60.4513 / 63 | 0 / 7,985 / 2,015 | 131.46538 / 311 | 60,203 / 8,300 / 71,497 | 0 |
| normal-shift | 3763404382 | 9,664 | 60.4629 / 63 | 0 / 7,967 / 2,033 | 131.26383 / 310 | 60,191 / 8,287 / 71,522 | 0 |
| pivot6-product | 350035 | 9,664 | 57.5600 / 61 | 8,313 / 0 / 1,687 | 132.28986 / 311 | 63,789 / 5,042 / 71,169 | 4727 |
| pivot6-product | 3763404382 | 9,664 | 57.5752 / 61 | 8,335 / 0 / 1,665 | 132.09306 / 310 | 63,907 / 4,939 / 71,154 | 4619 |
| pivot6-shift | 350035 | 9,656 | 56.5600 / 60 | 8,313 / 928 / 759 | 132.21843 / 311 | 63,789 / 5,970 / 70,241 | 4727 |
| pivot6-shift | 3763404382 | 9,656 | 56.5752 / 60 | 8,335 / 910 / 755 | 132.02163 / 310 | 63,907 / 5,849 / 70,244 | 4619 |
| right-product | 350035 | 9,696 | 59.5600 / 63 | 7,985 / 0 / 2,015 | 131.61600 / 312 | 68,188 / 315 / 71,497 | 0 |
| right-product | 3763404382 | 9,696 | 59.5752 / 63 | 7,967 / 0 / 2,033 | 131.41471 / 311 | 68,158 / 320 / 71,522 | 0 |
| right-shift | 350035 | 9,688 | 58.5600 / 62 | 7,985 / 328 / 1,687 | 131.54457 / 312 | 68,188 / 643 / 71,169 | 0 |
| right-shift | 3763404382 | 9,688 | 58.5752 / 62 | 7,967 / 368 / 1,665 | 131.34328 / 311 | 68,158 / 688 / 71,154 | 0 |

## Reproduction and safety

Each candidate uses the complete 14-operation dispatcher. The experiment rebuilds the pinned Rootbit v3.5 preview at ec5fd4d with the locked LiteSVM 0.18.1 runner. It compares 10,000 observations per operation on seed 350035 and seed 3763404382. CU is the runner's accepted-transaction measurement. Comparison requires the full six-word oracle output. W, T and L count strictly lower, equal and higher CU on matching inputs. P95 is nearest rank. Invalid inputs and rollback are checked in a separate 1,956-transaction suite for every build.

The product control validates the rate and multiplier in the same helper as the shift. It shares the threshold-equality predicate and layout with its paired shift build. Anza platform-tools v1.57 emits a variable left shift for the shifted form. With multiplier restricted to one or two, the shift count is zero or one. The existing length bounds remain in force. Lean 4.19.0 checks the equality and word bound in `bounded_rate_shift`. Using explicitly widened intermediate threshold products with checked narrowing produced identical ELF bytes to the ordinary shift on all three layouts.

At [the experimental revision](https://github.com/TheTradoor/Sated/blob/ef8d3cb7464c302c99064b38892ea08f81319423/.github/workflows/conformance.yml), run the Solana workflow through the v2 replay to prepare the pinned binaries and corpora. Run its final measurement step in that checkout.

```sh
python tools/replay_rent.py "$RUNNER_TEMP/platform-tools" "$RUNNER_TEMP/range35-v2" "$RUNNER_TEMP/finance/target/release" "$RUNNER_TEMP/finance/edges.csv" "$RUNNER_TEMP/rent"
```

Extract the experiment archive to `shift-ci` and the [production archive](https://github.com/TheTradoor/Sated/actions/runs/50955655110/artifacts/17505145375) to `modular-ci`. In the checkout containing this report, recompute the results from the raw CU logs.

```sh
python tools/audit_finance_replays.py modular-ci/wrap shift-ci > observed.csv
cmp observed.csv docs/rent-shift-results.csv
```

## Next experiment

The earlier right-subtree build with a separate branch for each multiplier still has the best rent result that retains all previous wins. It had 558 and 586 ties and zero rent losses. Its linked rent arm jumps to a shared success return after the last account store. Test duplicating short, side-effect-free return sequences at unconditional jumps after register allocation. For each replacement, copy the original return instructions exactly, retain the original target for other incoming branches and let the assembler recalculate jump offsets. Measure whether removing that jump also recovers pooled P95 and record the ELF-size cost. See the [earlier replay](rent-transition.md).
