# Sated development handoff

## Checkpoint

Branch `perf/checked-refund-ratio` builds on [PR 46 at 70d67cb](https://github.com/TheTradoor/Sated/commit/70d67cbe99a9082a565229bb2f20dc8c84119a11). The wallet PR is the only predecessor. See [PR 47](https://github.com/TheTradoor/Sated/pull/47) for the refund and quotient-digit changes.

## Changes

The sBPF v2 compiler lowers two equivalent refund expressions to one checked wide ratio. It matches both literal bounds, proves their product fits a word, and requires identical ordered operands and divisor. A regression test covers changed bounds, operands, divisors, and a call with a budget charge. The v2 divider also loads UINT32_MAX with one zero-extending MOV32 at each quotient-digit clamp. The new Lean theorem covers the product and quotient bounds. See the [report](docs/refund-ratio.md) and [per-operation results](docs/refund-ratio-results.csv).

## Verification

Built the [documented v2 dispatcher](docs/sbpf.md) using Anza v1.57. It is byte-identical to the independently assembled two-clamp prototype and has SHA-256 `e7aa0d7ebdf73eecdb1a584056c7b58b78e48066ac4968d03683e0f6dabade43`. The v3 build kept its pinned SHA-256. Locked LiteSVM 0.18.1 checked all six expected words. Two complete replays using seed 350035 and seed 3763404382 produced 93,634/926/45,440 and 93,617/928/45,455 wins/ties/losses. The case-by-case comparison found zero lost wins on both seeds. Relative to the wide-only build, the clamp improves 33,679/33,684 pairs and raises no CU. Pooled P95 falls to 293/292 versus Rootbit's 359 on both seeds. The 10,016-byte ELF is 1,624 bytes larger than Rootbit.

`sated_accounts finance.so edges.csv` passed all 2,008 account, rejection and rollback cases. The new matcher unittest, 4,779 checked division transactions and twenty muldiv boundary transactions passed. Lean 4.19.0 and the full conformance workflows require CI. Run `python3 .github/check_handoff.py origin/main HEAD` after committing.

## Blockers

Receipt claim still has 5,440/5,455 losses. Fee schedule, vault coverage, leader priority and block admission lose all inputs on both seeds. Compute budget has 875/877 ties. Fee schedule P95 is 507/358 and 505/355. On December 22 the editable-site list did not include the [private Sated site](https://sated-language.bollish-eth.chatgpt.site). Its finance benchmark table needs the [new data](docs/refund-ratio-results.csv) and the green Solana replay artifact for this revision. Preserve the private audience.

## Next

Trace a partially used receipt with a denominator below 2^42. All 5,000 small-denominator claims in each predecessor corpus lost. Count both divider calls, then test a two-digit bounded division fast path against both full replays. Require additional strict wins on both seeds, zero previous wins lost, all 2,008 account checks and pooled P95 at most 293/292.
