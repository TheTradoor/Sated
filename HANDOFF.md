# Sated development handoff

## Checkpoint

Branch `perf/wallet-word-lowering` starts at merged [PR 43](https://github.com/TheTradoor/Sated/pull/43), main revision [3782f32](https://github.com/TheTradoor/Sated/commit/3782f328a966b68dd709ef3bf4a2033735c24979). No open PR or issue overlapped this work when the branch started.

## Changes

Add a conservative v2 lowering for source-level unsigned saturating subtraction over stable names or immutable fields. Replace LLVM's exact wrapped range-guard sequence with two direct unsigned bounds only when the scratch register is dead on fallthrough and unused by the rejection target; remove the resulting redundant account-pointer round trip. Make local terminal-tail copying reach a fixed point and expose return limit five through the CLI. The production finance replay now uses `--return-limit 5`.

Add Lean theorem `word_saturating_sub`, unit regressions for matcher rejection, range safety and transitive tails, and publish the complete primary and independent measurements in the [wallet report](docs/wallet-allowance.md) and [per-operation CSV](docs/compute-budget-results.csv).

## Verification

The public build produced a 9,824-byte v2 ELF with SHA-256 `4a359b5d16ad57c76fa9d17555cab05be403afa11b48329f8e12d213932b34ab`. Both 140,000-pair replays use the unchanged 8,392-byte Rootbit ELF, the locked LiteSVM 0.18.1 runner, identical instruction/account inputs and seeds 350035 and 3763404382. Seed 350035 records 82,975 wins, 3,914 ties and 53,111 losses with Sated/Rootbit mean 126.21175/139.96325 CU and pooled P95 301/359. Seed 3763404382 records 82,955/3,875/53,170 with mean 126.01084/139.83076 and P95 300/359.

Wallet allowance improves from 10,000 losses on each seed to 2,945 ties plus 7,055 losses on the primary seed and 2,912 ties plus 7,088 losses independently. No prior strict win is lost and no transaction uses more CU than the merged predecessor. The locked account runner checked 2,008 validation, rejection and rollback transactions. Both score gates pass with strict wins required for operations 3, 4, 5, 6, 7, 9 and 11. Three focused compiler tests pass, `git diff --check` passes and the rebuilt ELF is byte-identical to the measured candidate. Full `tests.test_sbpf` ran twelve tests: eleven passed and the proof-dependent test could not start because Lean 4.19.0 is absent locally. PR 44's initial head passed Development handoff, Editor diagnostics and Stock reservation API checks; its replay guard still named the predecessor ELF and was corrected before merge. Current-head CI must rerun on the corrected guard.

## Blockers

This is not an all-input win. Wallet has fewer losses but no strict wins; its Sated/Rootbit mean and P95 are 59.5386/56.4309 and 61/59 on seed 350035. Receipt claim retains 6,056/6,082 losses. Fee schedule, vault coverage, leader priority and block admission still lose every pair. Compute budget retains 875/877 ties. The ELF is 1,432 bytes larger than Rootbit and 40 bytes larger than the predecessor, so the CU/P95 gain loses the size comparison. Primary fee-schedule P95 remains 507 versus 358 CU.

The [private site](https://sated-language.bollish-eth.chatgpt.site) remains unavailable to this account: the editable-site list is empty and only the unrelated owned `Ruang Kunci` project is visible. No site source, build or deployment was attempted. An account with Sated editor access should publish the `wallet-tail` rows and 9,824-byte ELF from the eventual green CI artifact while preserving the private audience.

## Next

Profile the two remaining wallet branch asymmetries: zero allowance (`spent >= limit`) and false eligibility (`requested > left`). Lower the result stores without materializing zero-valued temporaries. Accept the next candidate only if both seeds have fewer than 7,055/7,088 wallet losses respectively, no prior strict win is lost, all 2,008 account checks pass and pooled P95 does not exceed 301/300.
