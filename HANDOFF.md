# Sated development handoff

## Checkpoint

Branch `perf/rent-rate` starts at [e88898f](https://github.com/TheTradoor/Sated/commit/e88898f71c13b8d1818c4c09362b7f7715d1cd70). Production scores are in the [six-operation report](docs/modular-finance.md).

## Changes

Factor the common rent rate and compare the eligibility predicate and branch order in the complete dispatcher. Add 70 independent oracle cases at the size, balance, rate and multiplier limits, including six invalid instructions that must roll back.

A second round tests equality of the computed thresholds and a zero-or-old-balance floor for underfunded accounts. The zero-rate case is always funded. For positive rates, equal thresholds are equivalent to equal lengths. Added a Lean bound for both product groupings.

## Verification

The primary production corpus has 7,985 funded or empty-account rent inputs with a three-CU deficit. The other 2,015 cost four or seven CU more than Rootbit. The workflow replays both seeds, the complete immutable Rootbit ELF and the expanded rejection suite.

The first [raw replay](https://github.com/TheTradoor/Sated/actions/runs/50964740716/artifacts/17508431867) showed factoring alone saves one CU per rent call. Moving rent second won 8,706 primary rent pairs but lost 4,930 previous winners. Test computing the effective rate in the same branch that checks the multiplier and separately check widened vesting arithmetic to protect the prior sweep.

On 350035 the threshold-equality variant with rent second had 9,241 rent wins and 759 ties. Disassembly showed LLVM tested rent before vesting despite source order. The follow-up tries preserving the first comparison and tests the cost of return-block sharing.

The [checked-multiplier run](https://github.com/TheTradoor/Sated/actions/runs/50966279854/artifacts/17508368739) won every primary rent case with rent promoted early, but other operations regressed. Test promotion only in the upper subtree while keeping the original pivot at tag 6.

Register barriers recovered the requested comparison order at a code-size cost. Compare branch-weight hints, which express priority without introducing an opaque register value.

The right-subtree run left 558 primary rent ties and zero rent losses. Test checking each account length immediately before its threshold multiplication, keeping multiplier validation and output rollback.

## Blockers

Eight operations still have losses. Sated's 9,688-byte ELF exceeds Rootbit by 1,296 bytes. The [private site](https://sated-language.bollish-eth.chatgpt.site) returned HTTP 401 and this account has no editable Sated project. No deployment was made. Update the Solana build and benchmark pages with the `--first-tag 9` invocation, six sweeps, remaining losses, both seeds and sizes from the [measured artifact](https://github.com/TheTradoor/Sated/actions/runs/50955655110/artifacts/17505145375), preserving site access settings.

## Next

Audit every measured case against the previous production ELF. Publish a seventh sweep only if all prior wins survive and aggregate mean and P95 hold or improve on both seeds. Otherwise record the candidates, raw results and next experiment.
