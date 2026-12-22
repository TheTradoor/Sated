# Sated development handoff

## Checkpoint

Branch `perf/branch-output-bools` starts from [merged PR 51](https://github.com/TheTradoor/Sated/commit/dd0a845a28300e59f92ca9993b8d8d777520ebdd). No pull request or overlapping issue was open at the start. The predecessor's [paired archive](https://github.com/TheTradoor/Sated/actions/runs/51118284884/artifacts/17572644671) provides the unchanged Rootbit ELF and both locked corpora.

## Changes

The sBPF v2 emitter recognizes a pure helper whose exact contract is Boolean-to-`u64` one or zero. A conjunction of non-faulting word comparisons branches in source order to the false result, preserving short-circuit evaluation. Two conservative assembly passes write those Boolean branches directly into their sole terminal output slot and reuse a dead addend register only when control-flow reachability proves every affected use private to the terminal path. Unknown branch targets, relative jumps, shared entries and a live or clobbered addend reject the transformation. Tests cover those controls and source emission. The measured dispatcher prefers tag 13 within the high-tag subtree so tag 14 avoids its old final equality guard. The [per-operation results](docs/branch-output-results.csv) include both v2 and unchanged default-v3 builds.

## Verification

The documented command rebuilt the complete 10,328-byte v2 finance ELF with SHA-256 `dca71073c31ae02db990b0c7025861491166b2000cd1ceab55bd9b6c208eab00`. Against the unchanged 8,392-byte Rootbit ELF, seed 350035 scored 111,904 wins, 67 ties and 28,029 losses with mean/P95 120.516/286 versus 139.963/359. Independent seed 3763404382 scored 111,951/83/27,966 with mean/P95 120.306/285 versus 139.831/359. All 10,000 block-admission pairs became strict wins on both seeds. Pairwise comparison with PR 51 found no prior win lost. The extra seed 411350035 scored 111,972/76/27,952 with mean/P95 120.281/285 versus 139.819/359.

Ran the two locked scorers with `--require-wins 1 3 4 5 6 7 9 11 12 14`, both fixed/linear fee gates and the aggregate mean/P95 gate. The extra seed passed the same gates. The v2 ELF and byte-identical default-v3 ELF each passed 2,008 account, validation, rejection and rollback transactions. All 123 local tests that do not require Lean passed, including 21 sBPF tests; the Lean 4.19.0 proof suite remains for current-head CI. CI must also reproduce the paired corpora, all six output words, wide arithmetic and the compact VM/Lean audit. Run `python3 .github/check_handoff.py origin/main HEAD` after committing.

## Blockers

Four complete operations retain losses. Receipt claim is mixed. Exponential fee schedules lose 2,787/2,744 pairs and case 9401 remains 915 versus 616 CU; fee P95 is 508/506 versus 358/355. Vault coverage and leader priority lose every pair. The selected ELF remains 1,936 bytes larger than Rootbit. The default v3 build remains 9,952 bytes and loses aggregate mean and P95 on both seeds. The private [Sated site](https://sated-language.bollish-eth.chatgpt.site) was absent from this account's owned and editable sites. Its finance table needs the v2 rows in `branch-output-results.csv` and the paired artifact from this PR's green current-head CI, with the existing audience retained.

## Next

Trace primary receipt-claim cases 0 and 1 plus the largest paired claim gap on both locked seeds. Compare the checked entitlement subtraction and terminal stores with Rootbit receipts. Test a general compiler improvement in the complete dispatcher. Require additional strict wins on both seeds, no former win lost, all ten strict operation gates, fixed and linear fee wins, pooled P95 at most 286/285, and passing proof, account and rollback checks.
