# Sated development handoff

## Checkpoint

[PR #32](https://github.com/TheTradoor/Sated/pull/32), branch `perf/specialize-selector`, starts at [5548fd4](https://github.com/TheTradoor/Sated/commit/5548fd4f19802f67b127eca0a853757ff2fbf878). The closest six-sweep implementation is at [c68ad58](https://github.com/TheTradoor/Sated/commit/c68ad58531c1d8ba268768197a1fb94cf63f6be5), layout `vesting-lower-high`.

## Changes

Tested constant selector arguments, first-branch ordering, a native high-word checked multiply and arm inlining. The research commits contain the executable experiments. The final tree retains production compiler behavior. The [report](docs/selector-specialization.md) includes the three revisions, their raw artifacts and the reproduction command. The [comparison CSV](docs/selector-results.csv) covers all operations and both seeds.

## Verification

The Solana CI jobs ran `tools/replay_selector.py` for 11 candidates, two seeds and 140,000 oracle-checked transactions per lane per seed. Each candidate passed 1,886 separate edge/account transactions. The local audit verified all three ZIP digests, matched locally built ELFs and independently reproduced all 330 rows from raw case observations. The closest candidate won all 20,000 vesting pairs, kept every old win and matched both production P95s. Primary mean rose by 0.21336 CU and holdout mean rose by 0.20601 CU. Its 9,760-byte ELF exceeds Rootbit by 1,368 bytes. Production still ships five sweeps. Run the release and handoff checks on the final head. No private website deployment was run.

## Blockers

Nine operations still have losses. Sated's ELF exceeds Rootbit's by 1,384 bytes. The [private website](https://sated-language.bollish-eth.chatgpt.site) returned HTTP 401 and this account has no editable Sated project. No deployment was made. The site editor should add the v2 build option to the Solana setup page and publish the paired comparison, including all losses and both ELF sizes, on the Solana benchmark page using the [named artifact](https://github.com/TheTradoor/Sated/actions/runs/50925535079/artifacts/17492271840). Preserve owner-only access.

## Next

Start from the measured vesting-lower-high build. Test an equivalent lowering for the explicitly wrapping word addition in leader priority and compute budget, using a widened sum modulo 2^64. Check exact-wrap, zero and maximum operands against the existing checked implementation. Require all six sweeps, every prior strict win, and mean and P95 no higher than production on both seeds. The primary aggregate needs a further 29,870 CU across 140,000 inputs. Report all outcomes, ELF bytes and the full rejection suite.
