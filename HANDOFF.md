# Sated development handoff

## Checkpoint

Branch `perf/modular-word-add` starts at [15ff9da](https://github.com/TheTradoor/Sated/commit/15ff9da283f7ed01d554ec7ea44e504af6995268). Use the previous [six-sweep experiment](docs/selector-specialization.md) as the control.

## Changes

Compare explicit modulo-2^64 addition against the guarded wrap helper used in leader priority and compute budget. Separately measure accumulating nonnegative priority-cost terms in u128 before checked narrowing. The candidate generator applies each source change to the same complete finance example. A Lean theorem checks the guarded and modular word sums.

## Verification

Built all three ELFs locally with pinned Anza v1.57. The 9,760-byte control matched the previous six-sweep ELF byte for byte. The two modified binaries each measured 9,688 bytes. The Sated interpreter checked zero, maximum, exact-wrap and adjacent operands in both source versions. The current-head Solana workflow runs the locked paired replay on both seeds, rejection/rollback tests and the Lean audit.

## Blockers

Nine operations still have losses. Sated's ELF exceeds Rootbit's by 1,384 bytes. The [private website](https://sated-language.bollish-eth.chatgpt.site) returned HTTP 401 and this account has no editable Sated project. No deployment was made. The site editor should add the v2 build option to the Solana setup page and publish the paired comparison, including all losses and both ELF sizes, on the Solana benchmark page using the [named artifact](https://github.com/TheTradoor/Sated/actions/runs/50925535079/artifacts/17492271840). Preserve owner-only access.

## Next

Check the six measured summaries and all previously winning pairs. Promote only a candidate that preserves six sweeps and improves or matches production mean and P95 on both corpora. Link the raw evidence and report ELF sizes and remaining losses.
