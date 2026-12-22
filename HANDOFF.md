# Sated development handoff

## Checkpoint

[PR #37](https://github.com/TheTradoor/Sated/pull/37), branch `perf/vault-coverage`, starts at [ca2f1c8](https://github.com/TheTradoor/Sated/commit/ca2f1c80e08d635f713d68f926b2ee3c421cadf9). Production keeps seven complete operation wins, a 9,736-byte ELF and the scores in the [production report](docs/local-returns.md).

## Changes

Measured twelve full-dispatcher builds with four debit forms and three tag layouts. None won any vault inputs. Added twelve cumulative debit boundary and rollback vectors, including eight rejected transactions, and the Lean theorem `vault_debits` for guard and result equivalence. [Profile, raw evidence and per-operation scores](docs/vault-coverage.md).

## Verification

The [experimental Solana job](https://github.com/TheTradoor/Sated/actions/runs/50994082225/job/157431278995) ran 1,968 VM transactions per build and replayed seeds 350035 and 3763404382 against the unchanged Rootbit ELF with locked LiteSVM settings. Locally matched all twelve ELFs and the exact previous production control. Verified the artifact digest. Ran `python tools/audit_finance_replays.py returns-ci/pair vault-ci` and independently recomputed all 360 result rows from raw transactions. Both input corpora, Rootbit ELF and per-case Rootbit CU logs matched the previous production artifact. Local sBPF and guide tests passed (7 and 2). Compiled FixedScale.lean with Lean 4.19.0 at trust level zero with warnings as errors and checked all 18 theorems with the repository axiom parser. Other backend tests run in [current-head CI](https://github.com/TheTradoor/Sated/pull/37/checks).

## Blockers

Vault cost 59 CU in production and 50 in Rootbit on each input. Moving vault first reduced that to 54 but lost every vesting win. The matched Sated trace and reconstructed Rootbit path both contain six debit comparisons and six subtractions. Four additional tag comparisons account for four of the nine extra instructions. Register tracing could not load Rootbit's sectionless ELF. Its path was verified against the exact disassembly, admitted case, oracle outputs and locked transaction count.

The [private site](https://sated-language.bollish-eth.chatgpt.site) returned HTTP 401 and there is no editable Sated project on this account. No deployment was possible. Update the Solana build and benchmark pages with the command, sizes and both seeds from the [seven-operation report](docs/local-returns.md) and link the vault study as experimental evidence. Preserve private access.

## Next

Trace receipt claims with a 32-CU and a 53-CU primary deficit. In all 2,357 primary and 2,390 independent cases with a 32-CU deficit, used equals raised, so the second ratio is zero. Test branching on that equality before computing the refund while keeping the first payout calculation, checked arithmetic and input guards. Compare both full replays, include zero-denominator rejection and rollback, retain every prior win and require no pooled mean or P95 regression. Report size and all remaining losses.
