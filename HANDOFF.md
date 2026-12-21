# Sated development handoff

## Checkpoint
Branch `perf/bounded-decimal-square` starts at [b2f40dd](https://github.com/TheTradoor/Sated/commit/b2f40dd611c1cd4ded634ecddb9fe0a3ffd73399) following PR #28.

## Changes
Specialize an unbiased, constant-scale decimal square with one exact overflow cutoff. Split once at one billion, double the cross term and keep both floor divisions. Reject at or above 2^32 times the radix. All smaller inputs and the doubled cross term fit the word calculation. Add a Lean identity and square transactions checked against Rust u128, including rollback at the first unrepresentable quotient.

## Verification
Built the finance dispatcher with Anza v1.57 using `python3 -m sated build examples/solana/finance.sated dispatch --target sbpf -o /tmp/decimal-square.so`. It occupies 10,136 bytes. Compared 30,015 host executions of the generated helper with Python integer division, including the first overflow at 4294967296000000000. All matched. Prior [paired receipts](https://github.com/TheTradoor/Sated/actions/runs/50911658590/artifacts/17486112737) supply the frozen comparison.

## Blockers
The compact VM fixture selects the square through a call arm so it exercises shared-ratio lowering. The separate generic fixture retains its original operation selectors. The first candidate passed the square VM cases but missed the existing full-width liquidity P95 gate. This revision restores the original general helper code generation. Current-head LiteSVM, Lean and release gates await CI. Private website benchmark updates from the preceding handoff remain outstanding.

## Next
Join both seed-350035 replays on all 140,000 inputs and inspect case 9401, mode-specific costs, nearest-rank P95, linear regressions and ELF size. Require exact outcomes and unchanged rejection gates before merge.
