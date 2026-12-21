# Sated development handoff

## Checkpoint
Branch `perf/fee-schedule-range35` starts at [main 15edc18](https://github.com/TheTradoor/Sated/commit/15edc182e5ab830700bfda357543927e59cb060e) after PR #27. No open issues or PRs were listed at start.

## Changes
Profile all 10,000 seed-350035 fee schedules by mode, exact effective period count and bit length. The exponential mode contributed 1,037,910 of 1,147,747 excess CU. Extend the existing fixed-point fold exit to pure index-independent Boolean combinations and use word remainder for the decimal ratio helper's low limbs. Arithmetic checks and the metered fold budget remain in force.

## Verification
Locally recomputed the baseline from the [raw PR #27 receipts](https://github.com/TheTradoor/Sated/actions/runs/50906961513/artifacts/17484990042). Case 9401 (exponential, k=21887) measured 1,238 versus 616 CU. The new 10,176-byte ELF was built locally with pinned Anza v1.57. Eleven fold and native tests passed, including index dependency, short-circuiting and budget checks. [CI](https://github.com/TheTradoor/Sated/actions/runs/50911658590/job/157157618969) passed full VM, rejection, rollback and proof gates. Independently joined all 140,000 pairs, reconciled 3,632 exact (mode, k) groups and verified the downloaded ZIP checksum. [Report](docs/fee-range35.md): mean fee 269.0021 to 236.2632 CU, P95 746 to 651, linear mode +5 CU each.

## Blockers
The [private site](https://sated-language.bollish-eth.chatgpt.site/) returned HTTP 401. No deployment was made. Add the fee profile, linear regression and ELF growth to its Solana benchmark page using [the matched artifact](https://github.com/TheTradoor/Sated/actions/runs/50911658590/artifacts/17486112737). Prior editor and stock page updates remain outstanding.

## Next
Profile a bounded square specialization on case 9401. Check the rounding and fallback boundaries against exact arithmetic before rerunning the complete seed. Require a reduction in the traced helper cost, report the linear-mode and ELF-size tradeoffs, and keep all existing rejection gates.
