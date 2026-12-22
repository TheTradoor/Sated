# Wallet-allowance lowering on sBPF v2

The complete fourteen-operation Sated finance dispatcher now beats Rootbit v3.5
preview on 2,945 of 10,000 primary wallet-allowance inputs, ties 3,751 and loses
3,304. The independent replay records 2,912 wins, 3,793 ties and 3,295 losses.
The preceding checkpoint had no wallet wins and 7,055/7,088 losses. No previous
strict win is lost and no paired CU observation increases on either seed.

| Seed | Sated / Rootbit mean CU | Sated / Rootbit P95 CU | Wins | Ties | Losses |
|---|---:|---:|---:|---:|---:|
| 350035 | 56.1723 / 56.4309 | 57 / 59 | 2,945 | 3,751 | 3,304 |
| 3763404382 | 56.1708 / 56.4237 | 57 / 59 | 2,912 | 3,793 | 3,295 |

The compiler recognizes `if decrement < value { value-decrement } else { 0 }`
when both operands are stable unsigned words. It emits a three-instruction
saturating subtraction and keeps ordinary checked subtraction unchanged. A
direct range peephole replaces LLVM's subtract-and-compare guard with the two
unsigned boundary branches and removes the account-pointer save that became
dead. Finally, local terminal-tail copying runs to a fixed point. With
`--return-limit 5`, the wallet result can copy its five-instruction success tail
after a shorter tail has first been exposed, removing its final transfer.

The final assembly pass also recognizes a private terminal result tail. It
stores a Boolean result as immediate zero or one on the corresponding branch.
When that Boolean consumes a saturating subtraction, it stores the original
value before the split, computes the positive remainder in place and writes
zero directly on the saturated path. The pass requires a single incoming
branch, exact register uses, one store per result and a branch-free tail ending
in `exit`; otherwise it leaves the compiler output unchanged.

Lean theorem `word_saturating_sub` proves that the recognized conditional is
natural-number saturating subtraction. Theorem `direct_boolean_store` identifies
the branch immediates with `Bool.toNat`. The matcher accepts only names and
immutable field reads, so folding repeated source reads into one evaluation
cannot remove calls, faults or budget charges. The range rewrite requires an
exact adjacent instruction pattern and retains both rejection branches.

Across all 140,000 pairs, seed 350035 records 85,920 wins, 4,720 ties and
49,360 losses with Sated/Rootbit mean 125.9713/139.96325 CU and pooled P95
301/359. Seed 3763404382 records 85,867/4,756/49,377 with mean
125.77029/139.83076 and P95 300/359. All thirteen non-wallet operation rows are
unchanged. The generated Sated ELF is 9,952 bytes, 1,560 bytes larger than the
unchanged 8,392-byte Rootbit ELF and 128 bytes larger than its predecessor. This
checkpoint therefore improves wallet mean, P95 and paired verdicts but loses
the size comparison.

## Reproduction

Build the exact candidate with Anza platform-tools v1.57:

```sh
python -m sated build examples/solana/finance.sated dispatch \
  --target sbpf-v2 --first-tag 9 --leaf-tag 11 --return-limit 5 \
  -o finance.so
sha256sum finance.so
```

The expected SHA-256 is
`465bfb32898484f3645b569297d7df0c67e101c98fbd41f121693ece3e3abc79`.
Both replays use the locked LiteSVM 0.18.1 runner, identical transaction bytes
and account state, the unchanged Rootbit ELF and seeds 350035 and 3763404382.
The runner checks all six oracle output words before recording CU. The
[per-operation CSV](compute-budget-results.csv) records every mean,
nearest-rank P95 and paired verdict under `wallet-direct-store`.
