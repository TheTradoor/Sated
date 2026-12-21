# Sated development handoff

## Checkpoint
Branch `perf/fee-schedule-range35` starts at [main 15edc18](https://github.com/TheTradoor/Sated/commit/15edc182e5ab830700bfda357543927e59cb060e) after PR #27. No open issues or PRs were listed at start.

## Changes
Profile all 10,000 seed-350035 fee schedules by mode, exact effective period count and bit length. The exponential mode contributed 1,037,910 of 1,147,747 excess CU. Extend the existing fixed-point fold exit to pure index-independent Boolean combinations and use word remainder for the decimal ratio helper's low limbs. Arithmetic checks and the metered fold budget remain in force.

## Verification
Locally recomputed the baseline from the [raw PR #27 receipts](https://github.com/TheTradoor/Sated/actions/runs/50906961513/artifacts/17484990042). Case 9401 (exponential, k=21887) measured 1,238 versus 616 CU. The new 10,176-byte ELF was built locally with pinned Anza v1.57. Eleven fold and native tests passed, including index dependency, short-circuiting and budget checks. Fresh VM and rejection runs are assigned to CI, not run locally.

## Blockers
Await current-head CI and paired receipts. The private website and earlier outstanding updates are tracked in the preceding handoff.

## Next
Compare both full raw CU logs with the frozen baseline, reconcile every fee group to all 10,000 cases, inspect the before/after guest traces and publish gains and regressions with artifact links before merging.
