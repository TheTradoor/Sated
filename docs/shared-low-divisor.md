# Prepared low divisor digit

The complete finance dispatcher frequently divides more than one checked wide
numerator by the same runtime divisor. Before this change each call extracted
the divisor's low base-2^32 digit inside the noinline wide-division helper. The
sBPF v2 wrapper now extracts that digit at the call site and passes it to the
helper. LLVM can therefore retain one prepared digit across adjacent ratios.
The default sBPF v3 source path and generated ELF are unchanged.

The optimization does not change the division algorithm. Its only new value is
`dl = (uint32_t)d`; both quotient-digit estimates use that value in place of
repeating the same cast. The existing zero-divisor and `hi >= d` rejection
paths remain before a result is committed. The identities modeled by
`divisor_prefix` and the checked fixed-scale theorems in
[`FixedScale.lean`](../formal/FixedScale.lean) are unchanged. LiteSVM account
tests separately exercise owner and writable validation, malformed inputs,
arithmetic rejection, and rollback.

## Locked replay

The measured command is the command in [`sbpf.md`](sbpf.md). It produced a
10,592-byte ELF with SHA-256
`a0af1f373b9f0b14bddeb099616f79098983b86b801847957a49952dd8f4fba9`.
Rootbit's unchanged v3.5 preview ELF is 8,392 bytes. Both implementations ran
through the same LiteSVM decision runner and the same 140,000 input rows for
each seed. [`shared-low-divisor-results.csv`](shared-low-divisor-results.csv)
contains every per-operation mean, nearest-rank P95, and paired verdict.

| Seed | Sated mean / P95 | Rootbit mean / P95 | Wins / ties / losses |
|---|---:|---:|---:|
| 350035 | 120.503 / 278 | 139.963 / 359 | 112,079 / 113 / 27,808 |
| 3763404382 | 120.294 / 278 | 139.831 / 359 | 112,123 / 110 / 27,767 |
| 411350035 | 120.267 / 277 | 139.819 / 359 | 112,145 / 113 / 27,742 |

Against the preceding 10,328-byte Sated ELF, the primary, independent, and
additional seeds gained 175, 172, and 173 strict wins. No previously winning
pair became a loss. Receipt-claim P95 fell from 160 to 156 CU on both locked
seeds. Aggregate P95 fell from 286/285 to 278/278 CU. The ELF grew by 264 bytes
and remains 2,200 bytes larger than Rootbit. Receipt claim remains mixed;
exponential schedules, vault coverage, and leader priority still lose cases.
This checkpoint therefore improves the honest paired score but does not claim
the requested all-input strict win.

The local audit rebuilt the default v3 ELF byte-for-byte at 9,952 bytes with
SHA-256 `e426e22b556ac48e3b1df913ebc45df128dbce326eabfbda4f0d4b2be0bca936`.
It also ran the three strict-operation gate sets and 2,008 validation,
rejection, and rollback transactions. Current-head CI is the authoritative
Lean and paired-archive audit.
