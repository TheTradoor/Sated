# Sated development handoff

## Checkpoint

Branch `perf/wallet-zero-final` starts from merged PR 45, live main revision `4343562cb4eb28e4f283b7ff1786ec09189291f1`. Main had no open PR or issue at the start. Local Git transport remains blocked by its self-signed certificate chain; GitHub state was read through the connected account.

## Changes

Add repeatable `--subtree-tag` selector preferences for bounded sBPF v2 dispatch. A conservative assembly rewrite keeps an adjacent fallback selector on its direct path, and a second rewrite copies only a complete private six-word result tail after its final dynamic store. Exact register, label, reference-count, store-count and terminal-exit patterns are required. The production finance build prefers wallet tag 1 while retaining vesting tag 9 and rent tag 11.

Update the public replay command, digest and wallet report. The candidate uses one complete finance dispatcher and the unchanged Rootbit ELF.

## Verification

Review of [PR 46](https://github.com/TheTradoor/Sated/pull/46) removed a redundant selector reordering that could span an intervening branch label. The documented finance build still produces the identical ELF. Both complete replay summaries are in [wallet-subtree-results.csv](docs/wallet-subtree-results.csv). Run `bash tools/replay_sbpf_v2.sh` with the reference replay, edge corpus, output directory and pinned upstream checkouts to reproduce them.

The candidate is 10,136 bytes with SHA-256 `37e2da20d51e1575bd6088fdbc60778c3d0950e4a89b19353a48a9e9a0807b69`; Rootbit remains 8,392 bytes. Seed 350035 records 92,975 wins, 969 ties and 46,056 losses, mean 126.41701 versus 139.96325 CU and P95 301 versus 359. Seed 3763404382 records 92,955/963/46,082, mean 126.21619 versus 139.83076 and P95 300 versus 359.

Wallet allowance is a strict 10,000/0/0 win on both seeds, with Sated/Rootbit mean and P95 54.1723/56.4309 and 55/59 on primary, and 54.1708/56.4237 and 55/59 independently. No previous strict winning pair is lost. CU increases on 22,399/22,427 other pairs without changing their prior winning verdicts. All 2,008 account validation, rejection and rollback cases pass. Seventeen of eighteen `tests.test_sbpf` tests pass; only the proof-dependent test is unrun because Lean 4.19.0 is absent. `git diff --check` passes.

## Blockers

This is not an all-input win. Primary/independent receipt claim still lose 6,056/6,082 pairs; fee schedule, vault coverage, leader priority and block admission lose every pair; compute budget retains 875/877 ties. ELF size loses by 1,744 bytes and primary fee-schedule P95 remains 507 versus 358. The private website remains inaccessible to this account; its benchmark page must eventually publish both seed rows and the size loss without changing its private audience.

## Next

Remove receipt-claim losses next. Start with the 6,056/6,082 losing pairs and the existing prepared-divisor cohorts; accept only a general checked-arithmetic improvement that adds strict wins on both seeds, loses no current winning pair, passes all 2,008 account cases, and keeps pooled P95 at or below 301/300. Then continue fee schedule, vault, priority, admission and the remaining compute-budget ties until the complete 140,000-pair corpus is strict wins on both seeds.
