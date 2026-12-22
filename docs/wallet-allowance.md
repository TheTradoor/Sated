# Wallet-allowance lowering on sBPF v2

The complete fourteen-operation Sated finance dispatcher now beats Rootbit v3.5
preview on every one of 10,000 wallet-allowance inputs on both seeds. No previous
strict winning pair is lost. The layout raises CU on 22,399/22,427 other pairs,
but their previous verdicts are preserved.

| Seed | Sated / Rootbit mean CU | Sated / Rootbit P95 CU | Wins | Ties | Losses |
|---|---:|---:|---:|---:|---:|
| 350035 | 54.1723 / 56.4309 | 55 / 59 | 10,000 | 0 | 0 |
| 3763404382 | 54.1708 / 56.4237 | 55 / 59 | 10,000 | 0 | 0 |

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

Across all 140,000 pairs, seed 350035 records 92,975 wins, 969 ties and 46,056
losses with Sated/Rootbit mean 126.41701/139.96325 CU and pooled P95 301/359.
Seed 3763404382 records 92,955/963/46,082 with mean 126.21619/139.83076 and
P95 300/359. The generated Sated ELF is 10,136 bytes, 1,744 bytes larger than
the unchanged 8,392-byte Rootbit ELF. This checkpoint wins wallet CU and P95
but loses size; five operations still contain losses and compute budget ties.

## Reproduction

Build this wallet checkpoint at [70d67cb](https://github.com/TheTradoor/Sated/commit/70d67cbe99a9082a565229bb2f20dc8c84119a11) with Anza platform-tools v1.57:

```sh
python -m sated build examples/solana/finance.sated dispatch \
  --target sbpf-v2 --first-tag 9 --leaf-tag 11 --subtree-tag 1 --return-limit 5 \
  -o finance.so
sha256sum finance.so
```

The expected SHA-256 is
`37e2da20d51e1575bd6088fdbc60778c3d0950e4a89b19353a48a9e9a0807b69`.
Both replays use the locked LiteSVM 0.18.1 runner, identical transaction bytes
and account state, the unchanged Rootbit ELF and seeds 350035 and 3763404382.
The runner checks all six oracle output words before recording CU. The
[per-operation CSV](wallet-subtree-results.csv) includes all fourteen operations
and pooled results for both seeds. Compared with the preceding dispatcher, the
input-fee and output-fee swaps cost 5 and 4 additional CU respectively.
Remove liquidity saves 1 CU. Receipt claim retains its verdict counts, with a
slightly higher mean on each seed.
