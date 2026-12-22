# Sated development handoff

## Checkpoint

Branch `perf/cap-validated-fees` starts at [PR 49 head 933eb95](https://github.com/TheTradoor/Sated/commit/933eb9519693a975e65ba6656a30741da6b8e01a), based on main e9b9822. It reuses that compiler and complete dispatcher. The [PR 49 CI archive](https://github.com/TheTradoor/Sated/actions/runs/51112147420/artifacts/17568794496) matched both local ELF files, corpora, CU logs and summaries byte for byte.

## Changes

The finance source uses the constant base share above the protocol threshold. The schedule checks whether the variable fee fills the cap before subtracting it to find the remaining room. Four Lean lemmas cover the equivalent protocol formula, bounds on the exponential price and variable fee, and equality with the original capped word sum. The fixed and linear prices are at most the validated base price. The VM still evaluates all requirements and checked intermediates before writing output. CI requires every linear fee case on both locked seeds to use strictly fewer CU. See the [v2 and v3 per-operation results](docs/fee-cap-results.csv) and [replay instructions](docs/sbpf.md).

## Verification

Built the complete v2 ELF (10,376 bytes; SHA-256 `610bc5374294cb6e386778c680097305330122c88a6f099af0d5340d87c97caa`) and compared it against the unchanged 8,392-byte Rootbit ELF. Wins/ties/losses were 99,877/67/40,056 and 100,049/83/39,868; pooled P95 was 286/285 versus 359/359. The extra local seed 411350035 gave 99,938/77/39,985 with P95 285/359. Relative to the compiler checkpoint, no CU increased on either locked seed. Both targets passed all 2,008 account, rejection and rollback checks. Eleven protocol boundary cases including the word maximum matched the prior formula. The linear replay gate passed both seeds and rejected the predecessor's tie on case 4445.

The source change also rebuilt the default v3 ELF (9,952 bytes; SHA-256 `6f550c53dddb06f6201b7028b61fb889d328fdeb13e2732a886275191257b143`). On the primary seed its mean/P95 was 164.129/378 versus Rootbit's 139.963/359. Independent v3 mean/P95 was 163.930/375 versus 139.831/359. Both v3 runs checked all output words. Local Lean was unavailable. The [first CI run](https://github.com/TheTradoor/Sated/actions/runs/51114128338) found a reserved Lean binder in the cap lemma. Renamed it to `variableFee`. The [next run](https://github.com/TheTradoor/Sated/actions/runs/51115110617) passed the proof and reproduced the default ELF digest before finding the legacy replay still pinned its predecessor. Both replays now verify one shared v3 digest. Run `python3 .github/check_handoff.py origin/main HEAD` after committing.

## Blockers

Three complete operations still lose: vault coverage, leader priority and block admission. Receipt claim and fee schedule still have losses. Primary case 9401 uses 919 versus 616 CU. Fee P95 is 512/510 against 358/355. The private [Sated site](https://sated-language.bollish-eth.chatgpt.site) is absent from the editable-site list. Replace its finance benchmark table with the v2-selected rows and link the paired-rootbit35-sbpf-v2 artifact on the green PR head, keeping its existing audience.

## Next

Trace the fixed-mode fee schedule on primary case 4, the largest remaining fixed gap (5 CU). Compare price, variable fee and protocol calculations against the locked receipts. Test a general improvement and require additional strict wins, no former wins lost, every linear case still winning, pooled P95 at most 286/285, and passing Lean and rollback checks on the current head.
