# Sated development handoff

## Checkpoint

[PR 54](https://github.com/TheTradoor/Sated/pull/54), branch `perf/carry-quotient-remainder`, follows [PR 53](https://github.com/TheTradoor/Sated/pull/53) from main a645656b29f7b6e0b80646f65b800cbb2cc64fdb. The [preceding paired archive](https://github.com/TheTradoor/Sated/actions/runs/51140686503/artifacts/17582588866) supplies the comparison receipts and unchanged Rootbit ELF.

## Changes

The v2 divider returns the first quotient digit's remainder directly to the second digit. Let E be the positive excess of the estimated product above the partial dividend. One decrement leaves remainder d-E when E ≤ d. When E > d, the corrected remainder is d-1-((E-1) mod d). On the clamped large-remainder path the low word of the exact difference still gives the remainder. The last digit needs only the quotient. Both targets retain their original zero-divisor and quotient-width checks.

Leader priority shares the item count across cost and reward. The four rates are exactly (count+d)*2400 + c*4290 - a*1680. The Lean lemmas `priority_weighted` and `priority_pages` cover the count identity, the checked subtraction, its word bound and the minimum page charge. A v2 assembly pass skips the assignment of an identical immediate at the equality boundary of a minimum or maximum. Register, width, constant and jump destination must match. The CI scorer requires all 10,000 priority cases to win on both locked seeds.

## Verification

The final 10,648-byte v2 dispatcher has SHA-256 `1b3c700f113b5a746c21146e2b8527b7f1ce01291144e8a7911a57225f2d67f9`. It beats the 8,392-byte Rootbit ELF on 122,192/140,000 primary cases (0 ties, 17,808 losses, 118.911/270 mean/P95 CU versus 139.963/359). Independent results are 122,233/0/17,767 and 118.702/269 versus 139.831/359. Seed 411350035 scored 122,258/0/17,742. Priority now wins 10,000 times on each seed at 86/87 mean/P95 versus 87/88. The [final per-operation CSV](docs/priority-count-results.csv) includes default v3 on both locked seeds. Both final ELFs passed 2,008 account transactions each. The 9,888-byte default v3 ELF has SHA-256 `755dbfef42e020c955c90a57b74e958d05c9d6fa28046a1c8b9e6f7f957236f2`.

### Divider-only intermediate experiment

The documented [build command](docs/sbpf.md) produced a 10,720-byte ELF, SHA-256 `f4c6ffe97ba51354fbce416525e9c41314d464e36a737f1e4c641c3b0ce7ba82`. Replaying both decision lanes on seeds 350035 and 3763404382 gave 112,192/0/27,808 and 112,233/0/27,767 wins/ties/losses. P95 was 270 and 269 CU versus Rootbit's 359. Every previous strict win was retained, and every previous tie became a win. The third seed 411350035 gave 112,258/0/27,742. The [per-operation measurements](docs/quotient-remainder-results.csv) use one complete dispatcher, 10,000 admitted cases per operation, six checked output words, and nearest-rank P95. Rootbit is 8,392 bytes.

All three passed `tools/score_rootbit35.py` with the aggregate, ten strict operation, fixed and linear fee gates. `sated_accounts` passed 2,008 validation, rejection and rollback transactions. This intermediate divider change alone retained the PR 53 v3 digest. Lean 4.19, complete native tests and VM arithmetic are verified by current-head CI before merge. Run `python3 .github/check_handoff.py origin/main HEAD` after committing.

## Blockers

The [first current-change audit](https://github.com/TheTradoor/Sated/actions/runs/51146804923/job/157956540059) rejected a dependency on Classical.choice in the priority cost proof. The replacement constructs the conjunction directly and proves its three arithmetic goals separately. The existing axiom allowlist still applies.

The primary corpus still has 5,021 receipt, 2,787 exponential fee, and 10,000 vault losses. Fee P95 remains 508 versus 358 CU. The ELF exceeds Rootbit by 2,256 bytes. The [private site's](https://sated-language.bollish-eth.chatgpt.site) finance benchmark needs the new table and paired CI archive when an editor can publish it.

## Next

Trace the vault arithmetic and selector paths. Test a general dispatch or checked subtraction improvement, comparing every old and new strict result on both locked seeds. Preserve safety and independently verify acceptance, all six result words, rejection and rollback.
