# Sated development handoff

## Checkpoint

Branch `perf/decimal-power-endpoints` starts at [merged PR 48](https://github.com/TheTradoor/Sated/commit/e9b98225a74e70bb2f8276929fdc529cd5f5ad0d). No other PR was open at the start. Its [baseline CI](https://github.com/TheTradoor/Sated/actions/runs/51107191725/artifacts/17568557989) provides both complete ELFs and both matched corpora.

## Changes

The v2 compiler can outline a named scalar helper. The measured dispatcher outlines scaled_power, inlines the bounded decimal product, and leaves the wide fallback in a separate function. The dynamic divider takes its wide path when the high word is nonzero and below the divisor. Zero divisors and out-of-range quotients still reject. The default v3 finance digest remains pinned. See [build instructions](docs/sbpf.md) and [per-operation measurements](docs/outlined-power-results.csv).

## Verification

The documented compiler command rebuilt the selected prototype byte for byte. Locked LiteSVM checked all six outputs per transaction after regenerating both corpora and running both ELFs. Wins/ties/losses were 98,559/68/41,373 on seed 350035 and 98,717/83/41,200 on seed 3763404382. Pooled P95 was 286 on both versus 359 for Rootbit. A third local corpus (411350035) gave 98,608/76/41,316, P95 285/359. Pairwise comparison found zero prior wins lost. Sated is 10,432 bytes versus Rootbit's unchanged 8,392.

The new scalar outline selection test passed. The VM harness passed 2,008 account/rejection/rollback transactions, 4,779 checked wide divisions, 20 muldiv boundaries and 4,342 fixed-scale transactions. The local VM-to-Lean comparison needs Lean 4.19.0; CI runs it and the full release suite. Run `python3 .github/check_handoff.py origin/main HEAD` after committing.

## Blockers

Fee P95 rose from 514/500 to 517/517 against 358/355. Case 9401 improved from 944 to 931 CU versus 616. Across all operations 12,112/12,002 inputs cost more than on PR 48. Vault coverage, leader priority and block admission still lose all 10,000 cases each. The existing [private site](https://sated-language.bollish-eth.chatgpt.site) was absent from this account's editable sites. Update its finance benchmark table with the selected CSV rows and paired-rootbit35-sbpf-v2 artifact from this PR's verified head, preserving its private audience.

## Next

Trace the two remaining non-winning primary linear fee inputs, plus case 9401 and a zero-period control. All 3,434 independent linear inputs already win. Test a general reduction in live values across decimal multiplication, then run both full corpora. Require more strict wins on both seeds, no former win lost, all account checks, and pooled P95 at most 286/286.
