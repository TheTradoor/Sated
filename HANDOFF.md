# Sated development handoff

## Checkpoint
Branch `perf/bounded-decimal-square` starts at [b2f40dd](https://github.com/TheTradoor/Sated/commit/b2f40dd611c1cd4ded634ecddb9fe0a3ffd73399) following PR #28.

## Changes
Specialize an unbiased, constant-scale decimal square when its operand fits the decimal unit. Split once at one billion, double the cross term and keep both floor divisions. Larger inputs use the existing checked helper. Use size-oriented code generation for the shared general ratio helper. Add a Lean identity and square transactions checked against Rust u128, including rollback at the first unrepresentable quotient.

## Verification
Built the finance dispatcher with Anza v1.57 using `python3 -m sated build examples/solana/finance.sated dispatch --target sbpf -o /tmp/decimal-square.so`. It occupies 10,160 bytes. Compared 20,015 host executions of the generated helper with Python integer division, including the first overflow at 4294967296000000000. All matched. Prior [paired receipts](https://github.com/TheTradoor/Sated/actions/runs/50911658590/artifacts/17486112737) supply the frozen comparison.

## Blockers
The compact VM fixture selects the square through a call arm so it exercises shared-ratio lowering. The separate generic fixture retains its original operation selectors. Current-head LiteSVM, Lean and release gates await CI. Private website benchmark updates from the preceding handoff remain outstanding.

## Next
Join both seed-350035 replays on all 140,000 inputs and inspect case 9401, mode-specific costs, nearest-rank P95, linear regressions and ELF size. Require exact outcomes and unchanged rejection gates before merge.
