# Build a Solana program

The finance example takes ten little-endian words and writes six. The first input selects one of 14 operations. Operation 10 subtracts three liabilities from each vault balance. Each subtraction checks for underflow. The program writes the success flag, the two remaining balances and three zero words only after both balances pass.

On x86-64 Linux, unpack Anza platform-tools v1.57 into a directory with `llvm/` and `rust/` at its root. From the Sated checkout, run:

```sh
export SATED_PLATFORM_TOOLS=/absolute/path/to/platform-tools
python -m sated build examples/solana/finance.sated dispatch --target sbpf -o finance.so
```

The compiler checks the Sated source, lowers the reachable functions through freestanding C, and links an sBPF v3 ELF. An entry takes zero or more `u64`, `u128`, or flat records of those types and returns one such value or record. Field order follows the declaration. A `u128` occupies two consecutive little-endian words, low word first. An instruction must supply the exact number of input bytes and one writable account owned by the program with the exact output length. Success returns 0. An invalid account, contract violation, exhausted execution budget or arithmetic fault returns 1. The entry requires no signer. Programs needing signer authorization, CPI or a different account layout need another adapter.

The dispatcher places vault coverage in the first tag branch. The compiler can outline the fallback of a leading word-tag comparison so that register pressure in another branch does not spill onto the fast path. Unsigned subtraction checks its operands before computing the difference. Both transformations apply to other Sated programs with the same source patterns.

## Replay the benchmark

Check out the pinned upstream repositories, install Rust 1.100.1, and run the script in an empty output directory. The script checks the official input digest, rebuilds Rootbit and checks its per-case CU against the released data. Both candidates use the same locked LiteSVM harness. The harness calls the raw-word ABI slot `c` for Sated. Every transaction starts with 48 bytes of `0xff` and checks all 48 output bytes. The seeds, harness settings and expected values come from the upstream repositories.

```sh
git clone https://github.com/SrMessiSOL/rootbit.git /tmp/rootbit
git -C /tmp/rootbit checkout d628b6d3c8772499547fdf7df4c02d4a55c21a1f
git clone https://github.com/Lean-Client/lean-rattle.git /tmp/lean-rattle
git -C /tmp/lean-rattle checkout d9db05979dbe443e50ad96aaa45c0f5a1b36365a
bash tools/test_sbpf.sh /tmp/rootbit /tmp/lean-rattle "$SATED_PLATFORM_TOOLS" /tmp/sated-results
```

The 140,000-case release replay produced the following mean CU. A second run uses the upstream development seeds. Both runs include 10,000 distinct successful inputs per operation. The machine-readable report contains paired wins, ties and losses, P95 and maximum for each operation on both corpora.

| Operation | Sated at `06372eb` | Sated now | Rootbit v2.3 |
|---|---:|---:|---:|
| Wallet allowance | 138.841 | 125.841 | 112.261 |
| Receipt claim | 319.635 | 231.089 | 234.116 |
| Input-fee swap | 507.849 | 395.018 | 416.309 |
| Output-fee swap | 515.482 | 400.939 | 418.701 |
| Add liquidity | 656.505 | 444.044 | 471.224 |
| Remove liquidity | 344.922 | 237.012 | 251.851 |
| Pump purchase | 497.089 | 405.518 | 465.592 |
| Fee schedule | 901.689 | 748.972 | 471.424 |
| Vesting | 121.225 | 121.650 | 67.770 |
| Vault coverage | 54.000 | 54.000 | 68.000 |
| Rent transition | 92.507 | 90.473 | 73.749 |
| Compute budget | 105.932 | 103.430 | 95.343 |
| Leader priority | 134.000 | 135.000 | 120.500 |
| Block admission | 93.555 | 89.555 | 71.858 |

| All 140,000 release inputs | Sated at `06372eb` | Sated now | Rootbit v2.3 |
|---|---:|---:|---:|
| Mean CU | 320.231 | 255.896 | 238.478 |
| P95 CU | 699 | 477 | 488 |
| Max CU | 4,325 | 3,392 | 2,334 |
| ELF bytes | 12,256 | 12,072 | 10,216 |

Sated used fewer CU than Rootbit on 51,064 release inputs, tied on 1,329, and used more on 87,607. Vault stayed at 54 CU on every input in both corpora, against Rootbit's 68 CU. Two operations cost slightly more than the previous Sated build on the release corpus. Vesting rose by 0.425 CU on average and leader priority by 1 CU. The measured Sated ELF SHA-256 is `80d3513e8c8fec171f2a477e99f97352f6d557da6839ae6093fc75db6f00ceea`.

## Where add_liquidity spent its time

A deposit computes up to two floor quotes and two ceiling debits. On the previous build, tracing every 101st release deposit starting at case zero accounted for 65,481 CU across 100 transactions. Wide division took 32,759 instructions and the compiler runtime's multiply took 16,929. The same transactions now use 44,148 CU. Division takes 17,957 instructions across the same 392 word-pair calls. The new word multiply takes 10,692 instructions.

The compiler recognizes a word product, optional word bias, word divisor, and checked narrowing cast. The product plus bias always fits `u128`. The numerator's high word must be smaller than the divisor for the quotient to fit `u64`. When the high word fits 32 bits and the divisor fits 48 bits, division can bring down 32, 16, and 16 bits with native word operations. Larger word divisors use normalized quotient digits with a bounded correction. The two-wide-operand path and the Sated source contract remain available.

| Matched opcode-5 inputs | Previous Sated mean CU | Sated mean CU | Rootbit mean CU | Sated / Rootbit P95 | Sated / Rootbit max | Sated wins / ties / losses |
|---|---:|---:|---:|---:|---:|---:|
| Release, 10,000 | 656.505 | 444.044 | 471.224 | 552 / 501 | 581 / 515 | 5,000 / 0 / 5,000 |
| Development, 10,000 | 657.215 | 444.502 | 471.493 | 553 / 500 | 585 / 515 | 5,000 / 0 / 5,000 |

Every one of these 20,000 deposits improved over the previous Sated build. On the release corpus Sated won all 5,000 application-shaped draws (384.513 vs 476.118 CU on average). Rootbit won all 5,000 full-width draws (466.330 vs 503.575 CU). An additional local run of the pinned generator using development seed base 970000 produced 443.967 vs 471.023 CU across another 10,000 deposits. The CI artifacts include the paired release and development measurements and `liquidity-profile.json`. To trace the previous build as well, run the following commands after the replay above. Use an empty path for the additional checkout.

```sh
git worktree add --detach /tmp/sated-before 06372eb2ef7ca60c5a7755bfa5998e9747989a2b
(cd /tmp/sated-before && python -m sated build examples/solana/finance.sated dispatch --target sbpf -o /tmp/before.so)
python tools/profile_liquidity.py /tmp/sated-results --checkout /tmp/sated-before --elf /tmp/before.so
python tools/profile_liquidity.py /tmp/sated-results
```

Each dispatcher also runs 1,852 transactions covering independent oracle inputs, rejection and rollback, exact vault boundaries, read-only accounts, account count, word-by-word owner mismatch and malformed lengths. The wide-arithmetic runner checks 9,000 transactions against Rust checked arithmetic. Twenty targeted floor and ceiling cases check narrowing, carries, zero divisors and rollback. Another 4,680 transactions exercise division by zero, normalization distances, quotient-digit correction, and quotients that cross the 64-bit boundary. These measurements cover this ABI and these programs in LiteSVM. They do not constitute a formal equivalence proof or a mainnet deployment.

[Rootbit challenge and acceptance rules](https://github.com/SrMessiSOL/rootbit/blob/d628b6d3c8772499547fdf7df4c02d4a55c21a1f/CHALLENGE.md) · [Pinned release results](https://github.com/SrMessiSOL/rootbit/blob/d628b6d3c8772499547fdf7df4c02d4a55c21a1f/compare/REPORT.md) · [Platform-tools v1.57](https://github.com/anza-xyz/platform-tools/releases/tag/v1.57)

## Prove liquidity rounding

Run these commands from the release kit with the pinned Lean toolchain on PATH.

```sh
sated prove examples/solana/liquidity_proof.sated muldiv --witness 5 7 3
sated prove examples/solana/liquidity_proof.sated muldiv_up --witness 5 7 3
sated prove examples/solana/liquidity_proof.sated add_liquidity \
  --witness '{"op":5,"a":6,"b":5,"c":4,"d":3,"e":7,"f":10,"g":0,"h":0,"i":0}'
```

The contract imports the functions used by the wide-word ABI and the finance dispatcher. For a product `n` and positive divisor `d`, the floor result `q` satisfies `q*d ≤ n` and `n - q*d < d`. The ceiling result adds one to the floor exactly when the remainder is nonzero. Both helpers widen the factors to `u128` and check that the rounded result fits `u64`.

For opcode 5, `a,b` are the offered amounts, `c,d` are the reserves, `e` is the share supply, and `f` is the minimum acceptable share count. The proof requires positive supply and at least one active reserve. Each active share quote must fit a word, be positive, and meet the minimum. On that domain the actual function returns the smaller active floor quote, rounds each asset debit up, and stays within both offered amounts. The example above issues 10 shares and debits 6 and 5. Add `--emit-lean` to replay the generated source theorem. The sBPF replay independently exercises the compiled dispatcher, including rejected inputs.
