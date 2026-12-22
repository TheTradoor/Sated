# Sated development handoff

## Checkpoint

[PR #33](https://github.com/TheTradoor/Sated/pull/33), branch `perf/modular-word-add`, starts at [15ff9da](https://github.com/TheTradoor/Sated/commit/15ff9da283f7ed01d554ec7ea44e504af6995268). [Experiment revision 0dd8771](https://github.com/TheTradoor/Sated/commit/0dd877124d48835d2e9077cfbe5cf100b70fec8f) contains the independent control and candidate replay.

## Changes

Ship the six-sweep finance build using explicit modular addition, native checked high-word multiplication on sBPF v2, and the generic bounded-dispatch build option `--first-tag`. Update the v3 example ELF digest after rebuilding the changed source. Add the word-sum equivalence proof and direct VM boundary tests. The [report](docs/modular-finance.md) links all raw evidence, source revisions, build commands and [per-operation scores](docs/modular-finance-results.csv).

## Verification

The Solana CI experiment rebuilt the control and two candidates, checked 1,886 edge/rollback transactions per build, ran the Lean axiom audit and replayed both seeds for every build on the locked runner. Independently compared all baseline winning pairs, source inputs and Rootbit logs, reproduced 90 summary rows and matched all three local ELFs. Ran the documented CLI command locally and matched the promoted 9,688-byte ELF byte for byte. Production v2 CI uses that same entry, 36 direct word-sum transactions, all six per-operation sweep gates and the existing fixed-scale, wide arithmetic and rollback suites. See the [final PR checks](https://github.com/TheTradoor/Sated/pull/33/checks).

## Blockers

Eight operations still have losses. Sated's 9,688-byte ELF exceeds Rootbit by 1,296 bytes. The [private site](https://sated-language.bollish-eth.chatgpt.site) returned HTTP 401 and this account has no editable Sated project. No deployment was made. Update the Solana build and benchmark pages with the `--first-tag 9` invocation, six sweeps, remaining losses, both seeds and sizes from the [measured artifact](https://github.com/TheTradoor/Sated/actions/runs/50955655110/artifacts/17505145375), preserving site access settings.

## Next

Profile rent transition on each seed. Test factoring the effective rent rate `x.e*x.f` once before applying it to the two account sizes. Verify the checked products at maximum accepted lengths, rate and multiplier, and verify rejected transactions leave the account unchanged. Replay both complete corpora. Accept a seventh sweep only if all existing strict wins survive and neither aggregate mean nor P95 rises. Record ELF size and all remaining losses.
