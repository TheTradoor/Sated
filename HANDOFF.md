# Sated development handoff

## Checkpoint

[PR #40](https://github.com/TheTradoor/Sated/pull/40), branch `perf/prepared-divisor`, starts at [658e6a6](https://github.com/TheTradoor/Sated/commit/658e6a693f6238c0ca2be904137f1bbd41619f76). The selected 9,720-byte v2 ELF wins 73,409 primary and 73,418 independent pairs. Each seed contains 140,000 matched inputs.

## Changes

Reuse the high divisor word in the narrow-path checks and both wide quotient digits. Added a Lean theorem covering divisor selection and the digit clamp, and 24 VM boundary cases around the prefix. Publish the locked Linux replay executables alongside the CI evidence to support local iteration. The [report](docs/prepared-divisor.md) includes exact commands, traces, per-operation results and the rejected variants.

## Verification

The [measured replay](https://github.com/TheTradoor/Sated/actions/runs/51022578927/artifacts/17532625652) compared six complete dispatchers on two seeds with locked LiteSVM and the unchanged Rootbit ELF. Verified the archive digest, all six locally built binaries, both corpora, reference ELFs and individual reference CU logs. Ran `python tools/audit_finance_replays.py returns-ci/pair prepared-ci` and independently recomputed all 180 rows. Both traced claims went from 165 to 161 CU against 164 CU for Rootbit. No previous win was lost.

Built the public CLI v2 command and matched the measured digits ELF byte for byte. The v3 dispatcher still matches the pinned e1248972 digest. Local unittest discovery passed 134 tests. Lean 4.19.0 compiled FixedScale.lean at trust level zero and the repository axiom audit passed all 23 theorems. The final VM boundary suite and remaining backends run in [current-head CI](https://github.com/TheTradoor/Sated/pull/40/checks). Cross-target integrations were not run locally.

## Blockers

Primary has 63 ties and 66,528 losses. Independent has 80 ties and 66,502 losses. Rootbit is 1,328 bytes smaller. Receipt P95 is 173 against Rootbit at 169 on the primary seed.

The [private website](https://sated-language.bollish-eth.chatgpt.site) returned HTTP 401 and this account has no editable Sated project. No deployment was possible. Update the Solana build and benchmark pages with the new ELF size, both seeds, the production command and per-operation results in the [prepared-divisor report](docs/prepared-divisor.md). Preserve private access.

## Next

Use the published runners to reproduce the selected binary's raw CU logs on both seeds. Trace compute-budget case 3 on each seed (75 CU against 69). Prototype combining the two unsigned 32-bit input bounds into one high-word test while keeping all other guards. Test each field at its maximum and just above it, trace the difference, then remeasure the complete dispatcher. Require more strict wins on both seeds, no previous winning pair lost and no pooled mean or P95 regression.
