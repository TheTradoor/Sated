# Sated development handoff

## Checkpoint

Branch `perf/defer-sbpf-rejection` starts at [merged PR 47, 1498605](https://github.com/TheTradoor/Sated/commit/14986059b89fd6ede6d59355973df22ae80109e1). No PR was open when the branch was created. The [previous head's CI artifact](https://github.com/TheTradoor/Sated/actions/runs/51100016805/artifacts/17564837097) matched the local comparator on both seeds, including corpora, both ELFs, raw CU and all 30 summary rows.

## Changes

The v2 adapter emits its error value on rejection. The shared checked ratio adds the bias in two words using the existing proven carry condition. The internal divider takes the low word first. The v3 finance ELF retains its pinned digest. The [benchmark table](docs/deferred-rejection-results.csv) includes each operation and candidate, and the [build and replay instructions](docs/sbpf.md) give the measurement boundary and proof scope. CI now requires compute budget to win all 10,000 cases on both seeds.

## Verification

The documented v2 build produced SHA-256 `e84403dd44916a9aafff1c75ab1aeb84f2b8d55a9717dec3309f6211d1722e59`. Fresh upstream corpus generation and complete locked LiteSVM 0.18.1 replays gave 94,670/47/45,283 and 94,675/33/45,292 wins/ties/losses. Pooled P95 was 290/289 against 359/359. Every previous winning pair still wins and no pair's CU increased. A third seed derived from the selected binary, 16736506364088642202, gave 94,679/53/45,268 with P95 289 versus 359. Rootbit's unchanged ELF is 8,392 bytes; Sated is 10,000 bytes.

`sated_accounts finance.so edges.csv` passed all 2,008 account, rejection and rollback cases. The checked division and floor/ceiling muldiv harnesses passed 4,779 and 20 transactions. The local full unittest command reached 145 tests but could not complete proof tests without Lean 4.19.0. The current-head CI runs Lean and the full release suite. Run `python3 .github/check_handoff.py origin/main HEAD` after committing.

## Blockers

Vault coverage, leader priority and block admission still lose all inputs. Fee schedule had 26/13 ties and 9,974/9,987 losses, with P95 503/501 versus 358/355. Receipt claim still lost 5,309/5,305 inputs. The [private website](https://sated-language.bollish-eth.chatgpt.site) was absent from this account's editable sites. Its finance benchmark table needs the selected CSV rows and the paired-rootbit35-sbpf-v2 artifact on the green PR head. Preserve the private audience.

## Next

Trace the selected and cold-rejection fee-schedule binaries on primary case 9401 and on a fixed-price case. On the previous checkpoint, moving the reject into a cold function won 2,411 fee schedules but raised pooled P95. The [trace and rejected candidates](https://github.com/TheTradoor/Sated/pull/47#issuecomment-7957706466) also document a 22-bit division split that added no wins. Compare dynamic instructions on the fixed-price validation path, then test one change on both full seeds. Require additional strict wins with no previous wins lost, all account checks and pooled P95 at most 290/289.
