# Sated development handoff

## Checkpoint

Branch `perf/checked-refund-ratio` builds on [PR 46 at 70d67cb](https://github.com/TheTradoor/Sated/commit/70d67cbe99a9082a565229bb2f20dc8c84119a11). The wallet PR is the only predecessor. Merge it before this change.

## Changes

The sBPF v2 compiler lowers two equivalent refund expressions to one checked wide ratio. It matches both literal bounds, proves their product fits a word, and requires identical ordered operands and divisor. A regression test covers changed bounds, operands, divisors, and a call with a budget charge. The new Lean theorem covers the product and quotient bounds. See the [report](docs/refund-ratio.md) and [per-operation results](docs/refund-ratio-results.csv).

## Verification

Built the [documented v2 dispatcher](docs/sbpf.md) using Anza v1.57. It is byte-identical to the independently built wide-source candidate and has SHA-256 `ee95a11baa629e06bf74ff373b463b75c27d13504944198a0265a820b6ee7064`. The v3 build kept its pinned SHA-256. Locked LiteSVM 0.18.1 checked all six expected words. Two complete replays using seed 350035 and seed 3763404382 produced 93,290/949/45,761 and 93,259/951/45,790 wins/ties/losses. The case-by-case comparison found zero lost wins and no CU changes outside receipt claim. Pooled P95 stayed at 301/300 versus Rootbit's 359 on both seeds. The 10,032-byte ELF is 1,640 bytes larger than Rootbit.

`sated_accounts finance.so edges.csv` passed all 2,008 account, rejection and rollback cases. The new matcher unittest passed. Lean 4.19.0 and the full conformance workflows require CI. Run `python3 .github/check_handoff.py origin/main HEAD` after committing.

## Blockers

Receipt claim still has 5,761/5,790 losses. Fee schedule, vault coverage, leader priority and block admission lose all inputs on both seeds. Compute budget has 875/877 ties. Fee schedule P95 is 507/358 and 505/355. On December 22 the editable-site list did not include the [private Sated site](https://sated-language.bollish-eth.chatgpt.site). Its finance benchmark table needs the [new data](docs/refund-ratio-results.csv) and the green Solana replay artifact for this revision. Preserve the private audience.

## Next

Trace a partially used receipt with a denominator below 2^42. All 5,000 small-denominator claims in each predecessor corpus lost. Count both divider calls, then test a two-digit bounded division fast path against both full replays. Require additional strict wins on both seeds, zero previous wins lost, all 2,008 account checks and pooled P95 at most 301/300.
