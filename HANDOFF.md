# Sated development handoff

## Checkpoint

Branch `perf/shared-claim-limbs` starts at d58743bc73ff6f615fab77a7c3ba6d2a2e83cb09.

## Changes

Prototype two checked 21-bit shared-multiplicand variants, with and without an explicit zero-refund branch. Both retain the full-width production fallback.

## Verification

Built all three complete dispatchers locally with Anza v1.57. Control is byte-identical to production. Candidate sizes are 10,264 and 10,280 bytes. VM replays and final proof checks are pending.

## Blockers

The early divider cut the primary claim mean from 142.4468 to 135.1151 CU but left claim P95 at 177 and the strict-win count at 518. Rootbit averaged 119.2097 with P95 169. The zero-refund guard lost 396 previous primary wins and 380 independent wins. See the [production report](docs/local-returns.md) and [vault study](docs/vault-coverage.md) for other remaining losses.

The [private site](https://sated-language.bollish-eth.chatgpt.site) returned HTTP 401. This account had no editable Sated project and could not build, deploy or verify the live pages. On the Solana build and benchmark pages publish the production build command, both seeds and sizes from the production report. Link the vault and receipt studies as experiments and preserve private access.

## Next

Run the two-seed replay, verify case 0 and case 4 traces, and audit every prior win. Require increased strict claim wins and no claim or pooled mean/P95 regression on either seed.
