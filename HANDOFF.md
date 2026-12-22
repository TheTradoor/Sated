# Sated development handoff

## Checkpoint

[PR #34](https://github.com/TheTradoor/Sated/pull/34), branch `perf/rent-rate`, starts at [e88898f](https://github.com/TheTradoor/Sated/commit/e88898f71c13b8d1818c4c09362b7f7715d1cd70). The [production dispatcher](docs/modular-finance.md) wins six complete operations and has eight with losses. Its ELF occupies 9,688 bytes versus Rootbit's 8,392.

## Changes

Implemented and measured 45 complete-dispatcher variants in seven experimental commits. The [report](docs/rent-transition.md) pins each implementation and raw CI artifact. The [CSV](docs/rent-results.csv) gives each operation and the pooled result on both seeds, including prior wins lost. Added 70 oracle-based rent tests and the Lean theorem `Sated.FixedScale.rent_threshold` for the threshold product bounds and arithmetic equivalence.

## Verification

Replayed 10,000 inputs for each of 14 operations per variant on seeds 350035 and 3763404382. Compared both input corpora, the 8,392-byte Rootbit ELF and every reference CU observation byte for byte with the production artifact. Compared all candidate ELFs with independent local builds. Ran `python tools/audit_finance_replays.py modular-ci/wrap rent-ci{1..7}` on the extracted artifacts and reproduced the per-operation means, nearest-rank P95 and win/tie/loss counts from raw observations.

The Solana VM suite exercises 1,941 oracle vectors plus 15 account and malformed-instruction transactions per build. Ran `python tools/sbpf_edges.py ../oracle` locally and matched the edge corpus. Compiled FixedScale.lean under Lean 4.19.0 with trust level zero and warnings as errors. The new theorem uses propext and Quot.sound. Local CLI sBPF tests passed (6) and guide tests passed (2). The [PR checks](https://github.com/TheTradoor/Sated/pull/34/checks) cover the complete current-head suites. Local tests focused on the Solana changes. Other backends run in CI.

## Blockers

In the right-subtree layout every rent tie had multiplier two (558 on the primary seed, 586 on the independent seed). It retained every production win but raised pooled P95 by one CU on each seed.

The production build has 60,203 wins, 315 ties and 79,482 losses on seed 350035, and 60,191 wins, 320 ties and 79,489 losses on seed 3763404382. No experimental variant passed the full promotion gate. The [private site](https://sated-language.bollish-eth.chatgpt.site) returned HTTP 401 and this account has no editable Sated project. The site was not deployed or verified. For the Solana build and benchmarks pages, publish the `--first-tag 9` invocation, both seeds, six complete operation wins, remaining losses and ELF sizes from the [production artifact](https://github.com/TheTradoor/Sated/actions/runs/50955655110/artifacts/17505145375). Link the rent report as experimental evidence and preserve the current audience.

## Next

Start from the [right-subtree experiment](https://github.com/TheTradoor/Sated/blob/2d16b794c004974cfcb1ab0088ad4524d2563070/tools/replay_rent.py). Replace the checked multiply-by-one-or-two branch with a bounded shift by the validated multiplier minus one in the sBPF lowering. Widen the rate or prove the shift fits before narrowing. Check invalid multipliers, maximum rate, both length bounds, full outputs and rollback. Replay both complete corpora with the same runner. Promote only if all 10,000 rent pairs win on each seed, every prior strict win survives and pooled mean and P95 hold or improve. Report sizes and every operation.
