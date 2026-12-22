# Sated development handoff

## Checkpoint

Branch `perf/vault-coverage` starts at [ca2f1c8](https://github.com/TheTradoor/Sated/commit/ca2f1c80e08d635f713d68f926b2ee3c421cadf9). The complete production dispatcher wins seven operations. Vault costs 59 CU versus 50 across the primary corpus.

## Changes

Compare sequential and interleaved debits against checked liability sums and widened sums in three complete-dispatcher layouts. Trace the same admitted vault transaction in both reference lanes. Add twelve oracle cases for cumulative underflow, exact exhaustion and liability totals above a word. Prove that three sequential debit guards are equivalent to checking their total against the balance.

## Verification

Built twelve complete ELFs with Anza platform-tools v1.57. The control matched the production 9,736-byte ELF byte for byte. Compiled FixedScale.lean with Lean 4.19.0 at trust level zero and checked the new theorem with #print axioms. The direct natural-number proof uses only propext. The experiment runs both complete corpora and the expanded rollback suite. All 24 full-seed replays completed in the first run. Register tracing the sectionless Rootbit ELF failed after those runs. Keep its unchanged ELF and locked metering, collect the Sated register trace and reconstruct the Rootbit accepted path from its disassembly and the same input. Repeat the complete replay to archive both lanes.

## Blockers

Seven operations still have losses. Primary totals are 70,518 wins, 215 ties and 69,267 losses. Independent totals are 70,511 wins, 227 ties and 69,262 losses. The ELF exceeds Rootbit by 1,344 bytes. The [private site](https://sated-language.bollish-eth.chatgpt.site) returned HTTP 401 and this account has no editable Sated project. No deployment was possible. Update the Solana build and benchmark pages with the command and both seeds from the [seven-operation report](docs/local-returns.md), including P95, losses, ELF sizes and the pinned artifact. Preserve its existing private audience.

## Next

Audit the raw per-transaction logs and traces. Promote only if every vault input wins on each seed, all earlier winners survive and pooled mean and P95 hold or improve. Otherwise publish the evidence and next experiment.
