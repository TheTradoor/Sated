# Sated development handoff

## Checkpoint

[PR #39](https://github.com/TheTradoor/Sated/pull/39), branch `perf/shared-claim-limbs`, starts at [d58743b](https://github.com/TheTradoor/Sated/commit/d58743bc73ff6f615fab77a7c3ba6d2a2e83cb09). Production wins seven complete operations and 70,518/140,000 primary pairs. Its ELF is 9,736 bytes versus 8,392 for Rootbit.

## Changes

Measured two shared 21-bit multiplicand splits in the full dispatcher. Both source variants failed the promotion criteria. Production stays at the same binary. Added two Lean theorems for the checked partial products, scaled remainder, floor quotient and payout bound. Added nine oracle cases at the 21-bit limb and 42-bit denominator boundaries. See the [report and per-operation data](docs/shared-claim-limbs.md).

## Verification

The [experimental job](https://github.com/TheTradoor/Sated/actions/runs/51012607706/job/157492409016) passed 1,985 VM boundary, rejection and rollback transactions per build. It measured both 140,000-input corpora under locked LiteSVM 0.18.1. Verified [artifact](https://github.com/TheTradoor/Sated/actions/runs/51012607706/artifacts/17526618894) digest, three locally built ELFs, corpora, reference binaries and per-case Rootbit CU logs against production. Ran `python tools/audit_finance_replays.py returns-ci/pair limbs-ci` and separately recomputed all 90 rows. The local mathematical reconstruction matched the oracle on all 5,000 narrow claims per seed.

Locally passed 134 tests with `python -m unittest discover -s tests`. Lean 4.19.0 compiled FixedScale.lean at trust level zero with warnings as errors and all 22 theorems passed the repository axiom audit. Generated 1,979 oracle rows with `python tools/sbpf_edges.py`. The final VM integration and remaining backends run in [current-head CI](https://github.com/TheTradoor/Sated/pull/39/checks); these integrations were not run locally.

## Blockers

The zero-refund candidate lowers primary mean claim cost from 142.4468 to 136.2828 CU, but claim P95 rises from 177 to 180. The wide fallback costs 3 CU more on every one of 5,000 cases per seed. Primary strict wins fall by 489 and independent wins by 480. Production retains 215 ties and 69,267 losses on the primary seed and 227 ties and 69,262 losses on the independent seed.

The [private site](https://sated-language.bollish-eth.chatgpt.site) returned HTTP 401 and the connected Sites workspace has no editable Sated project. No deployment occurred. Update the Solana build and benchmark pages with the [production command and scores](docs/local-returns.md), and link the [vault](docs/vault-coverage.md), [receipt divider](docs/receipt-claim.md) and [shared-limb](docs/shared-claim-limbs.md) studies as experimental results. Preserve the private audience.

## Next

Trace the full-width receipt divider on primary case 3 and independent case 7. Both trail Rootbit by one CU. Test sharing repeated divisor preparation across payout and refund. Replay both complete seeds and preserve every prior winning pair. Require increased strict claim wins and no increase in claim or pooled mean or P95 on either seed. Publish per-operation results and size.
