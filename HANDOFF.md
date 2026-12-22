# Sated development handoff

## Checkpoint

[PR #36](https://github.com/TheTradoor/Sated/pull/36), branch `perf/local-returns`, starts at [46083e3](https://github.com/TheTradoor/Sated/commit/46083e378864ac6acb286885737d50b831f0c378). [Experimental commit](https://github.com/TheTradoor/Sated/commit/a9d105b7068fddeb4d99ef46df58a39b15b10236) and [raw replay](https://github.com/TheTradoor/Sated/actions/runs/50982542210/artifacts/17516485172).

## Changes

Promote the smallest complete dispatcher that wins all rent pairs and retains every previous win. Select the rent tag in its subtree and duplicate short terminal sequences after register allocation. Production CI now requires seven complete operation wins on both seeds and checks the selected ELF digest. The new Lean theorem proves the eligibility change for every admitted size and balance, including a zero rate. [Build instructions and results](docs/local-returns.md).

## Verification

Ran all five complete ELFs through 1,956 VM edge and rejection transactions each in the pinned Solana experiment. Verified the raw artifact digest, all five independent local ELFs, both exact corpora, Rootbit bytes and every reference CU observation. Ran `python tools/audit_finance_replays.py modular-ci/wrap returns-ci` and reproduced 150 per-operation and pooled rows. Ran the documented CLI build locally and matched the 9,736-byte pair ELF. Rebuilt the 10,008-byte v3 ELF and updated its digest. Ran local sBPF and guide tests and compiled FixedScale.lean with trust level zero, warnings as errors. The first production CI axiom check rejected Classical.choice in the eligibility proof. Replaced the arithmetic tactic with natural-number cancellation and constructive disjunction reordering, then ran the repository axiom parser on every fixed-scale theorem. The eligibility proof now uses only propext. Other backend suites run in [current-head CI](https://github.com/TheTradoor/Sated/pull/36/checks).

## Blockers

Seven operations still have losses. Primary totals are 70,518 wins, 215 ties and 69,267 losses. Independent totals are 70,511 wins, 227 ties and 69,262 losses. The ELF exceeds Rootbit by 1,344 bytes. The [private site](https://sated-language.bollish-eth.chatgpt.site) returned HTTP 401 and this account has no editable Sated project. No deployment was possible. Update the Solana build and benchmark pages with the command and both seeds from the [seven-operation report](docs/local-returns.md), including P95, losses, ELF sizes and the pinned artifact. Preserve its existing private audience.

## Next

Profile the nine-CU vault coverage deficit (59 versus 50 CU on every primary pair) in the seven-operation build. Compare the tag path and the six checked subtractions against Rootbit using matched traces. Try eliminating redundant branches in the subtraction chain while preserving rejection and unchanged account bytes on underflow at each position. Promote only if vault wins every input on both seeds, previous winners survive and pooled mean and P95 hold or improve. Publish code size and every operation.
