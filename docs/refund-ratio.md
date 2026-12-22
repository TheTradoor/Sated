# Receipt refund ratio on sBPF v2

The guard in the source selects a word multiply and divide when both refund
factors fit in 32 bits. On sBPF v2 the existing wide multiply/divide helper
already takes a native division path when the product fits. Emitting that
helper directly saves the redundant factor tests. The compiler checks both
literal upper bounds, requires their product to fit a word, and matches the
ordered factors and divisor across both arms. It allows immutable reads and
checked subtraction. The existing path rejects zero divisors and oversized
quotients. Lean theorem `guarded_ratio_fits` covers the product and quotient
bounds on the narrow arm. VM tests cover account validation and rollback.

| Seed | Claim mean CU, Sated / Rootbit | Claim P95 CU | Claim wins / ties / losses | All wins / ties / losses |
|---|---:|---:|---:|---:|
| 350035 | 132.5008 / 119.2097 | 163 / 169 | 4,509 / 51 / 5,440 | 93,634 / 926 / 45,440 |
| 3763404382 | 132.5032 / 119.2077 | 163 / 169 | 4,494 / 51 / 5,455 | 93,617 / 928 / 45,455 |

Both runs check all six outputs for each accepted transaction through one
complete dispatcher using the pinned LiteSVM 0.18.1 runner. P95 uses nearest
rank. A win requires strictly fewer CU on the identical input. The unchanged
Rootbit ELF is 8,392 bytes. The candidate is 10,016 bytes, 120 bytes smaller
than the wallet checkpoint. Each quotient-digit clamp materializes the unsigned 32-bit maximum in one v2 instruction. Relative to the wide-only build this saves up to eight CU per transaction, with no increases.
Every previous winning pair still wins. Pooled mean CU is 125.43999 versus
139.96325 and 125.23850 versus 139.83076. Pooled P95 is 293/359 and 292/359.

The [full comparison](refund-ratio-results.csv) includes both seeds for all
four source candidates and seven compiler variants. The selected build is `volatile`. It emits a zero-extending MOV32 at the point of use. A nonvolatile instruction (`imm`), a compiler-generated register mask, and a branch expressed with `asm goto` produced different code. `wide` uses the exact full-width ratio for the refund,
`reverse` swaps its factors and produces the same ELF, `endpoint` first
checks for a fully used raise, and `complement` subtracts the rounded-up used
share from the amount paid. The last two lose previous wins. Build the selected
ELF with the [documented finance command](sbpf.md). Its SHA-256 is
`e7aa0d7ebdf73eecdb1a584056c7b58b78e48066ac4968d03683e0f6dabade43`.
The [replay script](../tools/replay_sbpf_v2.sh) pins this digest and checks both
corpora separately. The sBPF v3 finance build retains its pinned digest.
