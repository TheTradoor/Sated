# Sated development handoff

## Checkpoint

Branch `perf/specialize-selector` starts at [5548fd4](https://github.com/TheTradoor/Sated/commit/5548fd4c89ffc726364e84e40494a6e9ca66426b). Production results remain in the [paired v2 benchmark](docs/sbpf-v2-rootbit35.md).

## Changes

Implemented optional singleton selector specialization in the bounded dispatcher. The measurement script rebuilds three layouts and records raw paired observations on both verified corpora. Production builds keep their prior lowering.

## Verification

Built the specialized production layout locally with Anza v1.57. Its ELF matches the 9,776-byte production digest. CI measures the two alternate layouts and checks rejected inputs and rollback independently.

The [first CI replay](https://github.com/TheTradoor/Sated/actions/runs/50945700570/artifacts/17499038883) gave vesting-first 7,237 strict vesting wins and 2,763 ties on the primary corpus. Every tied input had elapsed periods at or below the cap. A follow-up experiment tests the native unsigned high product as the dynamic u64 overflow check in three dispatch layouts.

The [high-word replay](https://github.com/TheTradoor/Sated/actions/runs/50947206149/artifacts/17499319318) reached six strict sweeps on both seeds. Lower midpoint kept every previous win and both P95s, but increased primary mean from 132.00202 to 132.21538 CU. Test bounded arm-inlining thresholds and shared arm emission against the full gate.

## Blockers

Nine operations still have losses. Sated's ELF exceeds Rootbit's by 1,384 bytes. The [private website](https://sated-language.bollish-eth.chatgpt.site) returned HTTP 401 and this account has no editable project. No deployment was made. The site editor should add the v2 build option to the Solana setup page and publish the paired comparison, including all losses and both ELF sizes, on the Solana benchmark page using the [named artifact](https://github.com/TheTradoor/Sated/actions/runs/50925535079/artifacts/17492271840). Preserve owner-only access.

## Next

Inspect all six replay summaries and compare every previously winning pair. Accept a production change only after a sixth sweep, no regressions in wins, mean or P95, and passing correctness checks. Otherwise preserve the experiment and its measurements.
