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
| 350035 | 134.5008 / 119.2097 | 167 / 169 | 4,165 / 74 / 5,761 | 93,290 / 949 / 45,761 |
| 3763404382 | 134.5032 / 119.2077 | 167 / 169 | 4,136 / 74 / 5,790 | 93,259 / 951 / 45,790 |

Both runs check all six outputs for each accepted transaction through one
complete dispatcher using the pinned LiteSVM 0.18.1 runner. P95 uses nearest
rank. A win requires strictly fewer CU on the identical input. The unchanged
Rootbit ELF is 8,392 bytes. The candidate is 10,032 bytes, 104 bytes smaller
than the wallet checkpoint. All thirteen other operations retain their CU.
Every previous winning pair still wins. Pooled mean CU is 126.27826 versus
139.96325 and 126.07684 versus 139.83076. Pooled P95 is 301/359 and 300/359.

The [full comparison](refund-ratio-results.csv) includes both seeds for all
four local candidates. `wide` uses the exact full-width ratio for the refund,
`reverse` swaps its factors and produces the same ELF, `endpoint` first
checks for a fully used raise, and `complement` subtracts the rounded-up used
share from the amount paid. The last two lose previous wins. Build the selected
ELF with the [documented finance command](sbpf.md). Its SHA-256 is
`ee95a11baa629e06bf74ff373b463b75c27d13504944198a0265a820b6ee7064`.
The [replay script](../tools/replay_sbpf_v2.sh) pins this digest and checks both
corpora separately. The sBPF v3 finance build retains its pinned digest.
