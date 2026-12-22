# Vault coverage on the complete finance dispatcher

Promoting vault to the first dispatch position reduced its cost from 59 to 54 CU. Rootbit used 50 CU. Every candidate lost all 10,000 vault pairs on each seed, so the production dispatcher retains its seven complete operation wins. Its ELF is 9,736 bytes versus Rootbit's 8,392. Production pooled mean / P95 is 130.52461 / 311 CU on seed 350035 and 130.32426 / 310 CU on independent seed 3763404382. Rootbit's corresponding results are 139.96325 / 359 and 139.83076 / 359. [Production results](local-returns.md).

## Experiments

The twelve builds combine four debit forms with three layouts. Sequential subtraction checks each liability before subtracting it. Interleaving computes the two balances in alternating steps. Checked-sum tests word additions before a single debit for each balance. Wide-sum represents each liability sum in a 128-bit word before subtracting and narrowing. A sum above a word must exceed the balance. Lean's `vault_debits` proves that three sequential debit guards are equivalent to testing the total and that the admitted results agree. The expanded VM suite covers intermediate underflow, totals above a word and exact exhaustion on either balance.

Each build used the same complete 14-operation dispatcher, runner, independent oracle and unchanged Rootbit ELF. Each seed contains 10,000 admitted cases per operation. Wins require strictly lower transaction CU on matching instruction bytes and account state. The runner checks all six output words. P95 is nearest rank. The separate 1,968-transaction suite checks rejection and rollback. The [complete comparison CSV](vault-results.csv) includes every operation on each seed, both ELF sizes, ties, losses and prior production wins lost.

| Arithmetic | First / leaf tag | ELF bytes | Vault mean / P95 CU, primary | Pooled mean / P95 CU, primary | Primary wins / ties / losses | Prior wins lost |
|---|---:|---:|---:|---:|---:|---:|
| checked-sum | 10 / 11 | 9,720 | 54 / 54 | 130.36167 / 311 | 60,518 / 215 / 79,267 | 10,000 |
| checked-sum | 9 / 10 | 9,728 | 59 / 59 | 130.29999 / 310 | 68,721 / 1,454 / 69,825 | 1,797 |
| checked-sum | 9 / 11 | 9,728 | 58 / 58 | 130.45319 / 311 | 70,518 / 215 / 69,267 | 0 |
| interleave | 10 / 11 | 9,720 | 54 / 54 | 130.36167 / 311 | 60,518 / 215 / 79,267 | 10,000 |
| interleave | 9 / 10 | 9,736 | 60 / 60 | 130.37141 / 310 | 68,721 / 1,454 / 69,825 | 1,797 |
| interleave | 9 / 11 | 9,736 | 59 / 59 | 130.52461 / 311 | 70,518 / 215 / 69,267 | 0 |
| sequential | 10 / 11 | 9,720 | 54 / 54 | 130.36167 / 311 | 60,518 / 215 / 79,267 | 10,000 |
| sequential | 9 / 10 | 9,736 | 60 / 60 | 130.37141 / 310 | 68,721 / 1,454 / 69,825 | 1,797 |
| sequential | 9 / 11 | 9,736 | 59 / 59 | 130.52461 / 311 | 70,518 / 215 / 69,267 | 0 |
| wide-sum | 10 / 11 | 9,984 | 83 / 83 | 132.71881 / 312 | 59,960 / 773 / 79,267 | 10,558 |
| wide-sum | 9 / 10 | 10,032 | 93 / 93 | 132.79999 / 310 | 68,721 / 1,454 / 69,825 | 1,797 |
| wide-sum | 9 / 11 | 10,064 | 90 / 90 | 132.73890 / 311 | 70,518 / 215 / 69,267 | 0 |

With the production dispatch layout, checked addition saved exactly one mean CU on vault and reduced the ELF by eight bytes while retaining every former win. Its 58-CU vault cost still lost all 20,000 pairs across the two seeds. Promoting vault to the first position lost all 10,000 former vesting wins on each seed. Widening the sums increased vault cost on every layout.

## Where the nine CU went

For vault case 0 of seed 350035, the Sated register trace contains 59 guest instructions. Rootbit's locked runner measured 50 CU. The Rootbit deployment ELF lacks a section table, and the register tracing mode could not load it. Its counts below come from reconstructing the successful path in the unchanged ELF. Its tag comparison selects vault immediately. All six balance comparisons fall through for this input. The first 50 instructions run through the first exit and write the same six oracle words. The artifact contains the Sated PC and instruction trace and disassembly of the exact Rootbit ELF.

| Instructions on this path | Sated, traced | Rootbit, reconstructed |
|---|---:|---:|
| Loads | 21 | 21 |
| Conditional branches | 19 | 15 |
| Subtractions | 6 | 6 |
| Output stores | 6 | 6 |
| Moves | 4 | 1 |
| Stack-pointer adjustment | 1 | 0 |
| Metadata mask | 1 | 0 |
| Exit | 1 | 1 |
| Total | 59 | 50 |

Sated tests five tag conditions on this path versus one for Rootbit. Both perform six underflow branches. Three extra moves, one frame adjustment and Sated's packed check of both the duplicate-account marker and writability account for the other five instructions. Moving vault first also changes register allocation, so its measured five-CU saving exceeds the four tag comparisons alone. All account checks and failure behavior remain in the comparison.

## Next experiment

Receipt claim's two most frequent primary deficits are 53 CU (2,363 pairs) and 32 CU (2,357 pairs). The 53-CU group requires two products wider than a word. In the 32-CU group the first product is wide and the refund numerator is zero because used equals raised. The respective counts on the independent seed are 2,362 and 2,390. Trace one claim from each group and compare an early zero-refund branch with the production formula. Check that the first ratio still executes, retain denominator and narrowing checks, then replay both complete corpora and audit every prior winner.

## Reproduction

The [experimental checkout](https://github.com/TheTradoor/Sated/blob/c8e3ecaec223301b120809b67269080d19c15e91/.github/workflows/conformance.yml) pins Anza v1.57, Rust 1.100.1, Python 3.12, Lean 4.19.0, oracle d9db059 and Rootbit v3.5 preview ec5fd4d with locked LiteSVM 0.18.1. Use the Solana workflow through the v2 production replay to build the runners and prepare the corpora. Then execute its final vault step from that checkout.

```sh
python tools/replay_vault.py "$RUNNER_TEMP/platform-tools" "$RUNNER_TEMP/range35-v2" "$RUNNER_TEMP/finance/target/release" "$RUNNER_TEMP/finance/edges.csv" "$RUNNER_TEMP/vault"
```

Extract the [vault artifact](https://github.com/TheTradoor/Sated/actions/runs/50994082225/artifacts/17520576230) into `vault-ci` and the [prior production comparison](https://github.com/TheTradoor/Sated/actions/runs/50982542210/artifacts/17516485172) into `returns-ci`. The `pair` build is the byte-identical seven-operation production ELF. From the checkout containing this report run the following commands.

```sh
python tools/audit_finance_replays.py returns-ci/pair vault-ci > observed.csv
cmp observed.csv docs/vault-results.csv
```
