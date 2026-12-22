# Sated development handoff

## Checkpoint

Branch `perf/specialize-selector` starts at [5548fd4](https://github.com/TheTradoor/Sated/commit/5548fd4c89ffc726364e84e40494a6e9ca66426b). Production results remain in the [paired v2 benchmark](docs/sbpf-v2-rootbit35.md).

## Changes

Implemented optional singleton selector specialization in the bounded dispatcher. The measurement script rebuilds three layouts and records raw paired observations on both verified corpora. Production builds keep their prior lowering.

## Verification

Built the specialized production layout locally with Anza v1.57. Its ELF matches the 9,776-byte production digest. CI measures the two alternate layouts and checks rejected inputs and rollback independently.

## Blockers

Nine operations still have losses. Sated's ELF exceeds Rootbit's by 1,384 bytes. The [private website](https://sated-language.bollish-eth.chatgpt.site) returned HTTP 401 and this account has no editable project. No deployment was made. The site editor should add the v2 build option to the Solana setup page and publish the paired comparison, including all losses and both ELF sizes, on the Solana benchmark page using the [named artifact](https://github.com/TheTradoor/Sated/actions/runs/50925535079/artifacts/17492271840). Preserve owner-only access.

## Next

Inspect all six replay summaries and compare every previously winning pair. Accept a production change only after a sixth sweep, no regressions in wins, mean or P95, and passing correctness checks. Otherwise preserve the experiment and its measurements.
