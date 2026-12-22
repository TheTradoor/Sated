# Sated development handoff

## Checkpoint

Branch `perf/carry-quotient-remainder` follows [PR 53](https://github.com/TheTradoor/Sated/pull/53) from main a645656b29f7b6e0b80646f65b800cbb2cc64fdb. The [preceding paired archive](https://github.com/TheTradoor/Sated/actions/runs/51140686503/artifacts/17582588866) supplies the comparison receipts and unchanged Rootbit ELF.

## Changes

The v2 divider returns the first quotient digit's remainder directly to the second digit. Let E be the positive excess of the estimated product above the partial dividend. One decrement leaves remainder d-E when E ≤ d. When E > d, the corrected remainder is d-1-((E-1) mod d). On the clamped large-remainder path the low word of the exact difference still gives the remainder. The last digit needs only the quotient. Both targets retain their original zero-divisor and quotient-width checks.

## Verification

The documented [build command](docs/sbpf.md) produced a 10,720-byte ELF, SHA-256 `f4c6ffe97ba51354fbce416525e9c41314d464e36a737f1e4c641c3b0ce7ba82`. Replaying both decision lanes on seeds 350035 and 3763404382 gave 112,192/0/27,808 and 112,233/0/27,767 wins/ties/losses. P95 was 270 and 269 CU versus Rootbit's 359. Every previous strict win was retained, and every previous tie became a win. The third seed 411350035 gave 112,258/0/27,742. The [per-operation measurements](docs/quotient-remainder-results.csv) use one complete dispatcher, 10,000 admitted cases per operation, six checked output words, and nearest-rank P95. Rootbit is 8,392 bytes.

All three passed `tools/score_rootbit35.py` with the aggregate, ten strict operation, fixed and linear fee gates. `sated_accounts` passed 2,008 validation, rejection and rollback transactions. The default v3 ELF rebuilt with the same digest as PR 53. Lean 4.19, complete native tests and VM arithmetic are verified by current-head CI before merge. Run `python3 .github/check_handoff.py origin/main HEAD` after committing.

## Blockers

The primary corpus still has 5,021 receipt, 2,787 exponential fee, 10,000 vault and 10,000 priority losses. Fee P95 remains 508 versus 358 CU. The ELF exceeds Rootbit by 2,328 bytes. The [private site's](https://sated-language.bollish-eth.chatgpt.site) finance benchmark needs the new table and paired CI archive when an editor can publish it.

## Next

Trace the vault arithmetic and selector paths. Test a general dispatch or checked subtraction improvement, comparing every old and new strict result on both locked seeds. Preserve safety and independently verify acceptance, all six result words, rejection and rollback.
