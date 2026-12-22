# Sated development handoff

## Checkpoint

Branch `perf/prepared-divisor` starts at 658e6a693f6238c0ca2be904137f1bbd41619f76.

## Changes

Test precomputing the upper divisor word for dispatch and both quotient digits, checking the quotient clamp against the divisor prefix, retaining the low divisor word, and inlining to share preparation across ratios.

## Verification

Built six complete finance dispatchers locally; control matches production. Candidate sizes range from 9,712 to 17,536 bytes. VM measurements pending.

## Blockers

The zero-refund candidate lowers primary mean claim cost from 142.4468 to 136.2828 CU, but claim P95 rises from 177 to 180. The wide fallback costs 3 CU more on every one of 5,000 cases per seed. Primary strict wins fall by 489 and independent wins by 480. Production retains 215 ties and 69,267 losses on the primary seed and 227 ties and 69,262 losses on the independent seed.

The [private site](https://sated-language.bollish-eth.chatgpt.site) returned HTTP 401 and the connected Sites workspace has no editable Sated project. No deployment occurred. Update the Solana build and benchmark pages with the [production command and scores](docs/local-returns.md), and link the [vault](docs/vault-coverage.md), [receipt divider](docs/receipt-claim.md) and [shared-limb](docs/shared-claim-limbs.md) studies as experimental results. Preserve the private audience.

## Next

Trace primary claim 3 and independent claim 7. Promote only with additional strict claim wins, no previously winning pair lost and no claim or pooled mean/P95 increase on either seed.
