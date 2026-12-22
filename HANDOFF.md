# Sated development handoff

## Checkpoint

[PR 48](https://github.com/TheTradoor/Sated/pull/48) on `perf/defer-sbpf-rejection` starts at [merged PR 47, 1498605](https://github.com/TheTradoor/Sated/commit/14986059b89fd6ede6d59355973df22ae80109e1). No other PR was open when the branch was created. The [previous head's CI artifact](https://github.com/TheTradoor/Sated/actions/runs/51100016805/artifacts/17564837097) matched the local comparator on both seeds, including both ELFs, raw CU and all 30 summary rows.

## Changes

The v2 account adapter materializes the error value on rejection. The shared ratio adds the bias using the proven carry condition, passes the low word first to the divider, and returns exact zero or identity products for unbiased decimal ratios. The v3 finance ELF retains its pinned digest. The [per-operation table](docs/deferred-rejection-results.csv) names the final build `selected`; the [reproduction instructions](docs/sbpf.md) describe the proof scope and fixed LiteSVM configuration. CI requires nine complete operations to win on both seeds.

## Verification

The documented build produced SHA-256 `7e02d450f6b3bf2004c9a6d5c25bb9c66c3cbc38c3a8804c12d14202e3ad5e26`. Regenerated Rootbit inputs, replayed both complete ELFs and checked every output word. Strict wins/ties/losses were 97,688/21/42,291 and 97,803/20/42,177. Pooled P95 was 290/289 versus 359/359. No previous winning pair was lost. A fresh ELF-derived seed, 9080053242933788448, produced 97,739/27/42,234 with P95 289 versus 359. Sated is 10,184 bytes versus Rootbit’s 8,392.

`sated_accounts finance.so edges.csv` passed 2,008 account, rejection and rollback transactions. The division and muldiv harnesses passed 4,779 and 20 transactions. The compact VM harness passed 4,342 transactions over 13 scales and generated 3,705 observations for Lean. The local full unittest and VM-to-Lean comparison need Lean 4.19.0, available in CI. The v2 backend tests without Lean passed (17). Run `python3 .github/check_handoff.py origin/main HEAD` after committing.

## Blockers

Vault coverage, leader priority and block admission still lose all 10,000 inputs each. Receipt claim loses 5,309/5,305. Fee schedule wins 3,018/3,128 and loses 6,982/6,872 with zero ties. Its P95 is 514/500 against 358/355. Relative to the intermediate `deferred-rejection` build, 1,904/1,907 fee inputs cost more, including a 42 CU primary regression. The [private website](https://sated-language.bollish-eth.chatgpt.site) was absent from this account's editable sites. Update its finance results table from the selected CSV rows and the green paired-rootbit35-sbpf-v2 artifact on the PR head. Preserve the private audience.

## Next

Trace primary exponential case 9401 and a zero-effective-period control on the selected binary. The worst gap is 328 CU (944 versus 616). Exponential inputs account for 316,423 of the 356,586 excess fee CU on the primary seed; fixed inputs account for 40,024 and linear for 139. Test a general lowering that reduces repeated moves across the decimal multiply calls without penalizing the linear path. Replay both locked seeds and require additional strict wins, zero previous wins lost, all account checks and pooled P95 at most 290/289.

Outlining the whole power fold won 3,254/3,434 fee cases but missed the independent pooled P95 target. In the intermediate build, tracing linear case 0 showed seven stack loads versus two for the rejected cold ABI variant. The previous receipt experiment reduced primary case 0 from 128 to 120 CU versus Rootbit's 81 and added no wins. See the [prototype measurements](https://github.com/TheTradoor/Sated/pull/47#issuecomment-7957706466).
