# Sated development handoff

## Checkpoint
Branch `perf/finance-v35-dispatch` starts at [9d7d339](https://github.com/TheTradoor/Sated/commit/9d7d339049a487d5ab4e9192fb6efc55684f6893). The previous sBPF v3 replay lost 132,065 of 140,000 comparisons.

## Changes
Add an opt-in sBPF v2 target using the ISA's unsigned high-half multiply and section-based ELF loading. Inline the word product, retain checked narrowing and share the two-word division. Compare the complete dispatcher against the pinned v3.5 preview ELF in the unchanged locked runner.

## Verification
Built both targets locally with Anza v1.57. The default v3 ELF matched its existing digest. The first v2 candidate completed all 140,000 oracle-checked transactions on seed 350035 at 137.51046 mean CU and 314 P95 versus Rootbit's 139.96325 and 359. All 30,000 add-liquidity, remove-liquidity and pump-purchase inputs were strict wins. Other operations still lost individual pairs. The v2 ELF was 10,248 bytes. The new CI lane repeats the coupled replay, arithmetic cases, and rejection checks.

The refined v2 word carry uses unsigned wrap comparison, preserves constant-folded checks, and avoids materializing an overflow flag on sBPF. The decimal unit short-circuits a left identity, and the compact ratio suite checks both operand orders around the new limb cutoff. On the primary seed, the refined ELF used 132.00202 mean CU and 311 P95, with 50,203 wins, 315 ties and 89,482 losses. All 50,000 cases in operations 3–7 won. The 9,776-byte ELF also passed an independent 140,000-case joint replay on seed 3763404382 (131.80782 versus 139.83076 CU). Run `python tools/score_rootbit35.py RESULTS --require-overall --require-wins 3 4 5 6 7` to reproduce the gate.

## Blockers
Current-head CI and publication of the full comparison are pending. The previous handoff's private website updates remain outstanding.

## Next
Review the v2 arithmetic and rejection receipts and the per-operation comparison. Profile the remaining receipt claim, fee schedule and short dispatch paths. Measure all 14 operations and report every tie and loss.
