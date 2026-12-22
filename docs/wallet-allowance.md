# Wallet-allowance lowering on sBPF v2

The complete fourteen-operation Sated finance dispatcher now ties Rootbit v3.5
preview on 2,945 of 10,000 primary wallet-allowance inputs and 2,912 of 10,000
independent inputs. The predecessor lost every wallet pair. No previous strict
win is lost on either seed.

| Seed | Sated / Rootbit mean CU | Sated / Rootbit P95 CU | Wins | Ties | Losses |
|---|---:|---:|---:|---:|---:|
| 350035 | 59.5386 / 56.4309 | 61 / 59 | 0 | 2,945 | 7,055 |
| 3763404382 | 59.5386 / 56.4237 | 61 / 59 | 0 | 2,912 | 7,088 |

The compiler recognizes `if decrement < value { value-decrement } else { 0 }`
when both operands are stable unsigned words. It emits a three-instruction
saturating subtraction and keeps ordinary checked subtraction unchanged. A
direct range peephole replaces LLVM's subtract-and-compare guard with the two
unsigned boundary branches and removes the account-pointer save that became
dead. Finally, local terminal-tail copying runs to a fixed point. With
`--return-limit 5`, the wallet result can copy its five-instruction success tail
after a shorter tail has first been exposed, removing its final transfer.

Lean theorem `word_saturating_sub` proves that the recognized conditional is
natural-number saturating subtraction. The matcher accepts only names and
immutable field reads, so folding repeated source reads into one evaluation
cannot remove calls, faults or budget charges. The range rewrite requires an
exact adjacent instruction pattern and retains both rejection branches.

Across all 140,000 pairs, seed 350035 records 82,975 wins, 3,914 ties and
53,111 losses with Sated/Rootbit mean 126.21175/139.96325 CU and pooled P95
301/359. Seed 3763404382 records 82,955/3,875/53,170 with mean
126.01084/139.83076 and P95 300/359. Add liquidity, fee schedule, leader
priority and block admission also lose one CU per pair because the larger
return-copy limit removes a terminal jump. Receipt claim and compute budget are
unchanged. The generated Sated ELF is 9,824 bytes, 1,432 bytes larger than the
unchanged 8,392-byte Rootbit ELF and 40 bytes larger than its predecessor. This
checkpoint therefore improves CU and P95 but loses the size comparison.

## Reproduction

Build the exact candidate with Anza platform-tools v1.57:

```sh
python -m sated build examples/solana/finance.sated dispatch \
  --target sbpf-v2 --first-tag 9 --leaf-tag 11 --return-limit 5 \
  -o finance.so
sha256sum finance.so
```

The expected SHA-256 is
`4a359b5d16ad57c76fa9d17555cab05be403afa11b48329f8e12d213932b34ab`.
Both replays use the locked LiteSVM 0.18.1 runner, identical transaction bytes
and account state, the unchanged Rootbit ELF and seeds 350035 and 3763404382.
The runner checks all six oracle output words before recording CU. The
[per-operation CSV](compute-budget-results.csv) records every mean,
nearest-rank P95 and paired verdict under `wallet-tail`.
