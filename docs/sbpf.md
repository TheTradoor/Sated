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

| Operation | Sated at `255f044` | Sated now | Rootbit v2.3 |
|---|---:|---:|---:|
| Wallet allowance | 125.841 | 126.341 | 112.261 |
| Receipt claim | 231.089 | 213.577 | 234.116 |
| Input-fee swap | 395.018 | 391.446 | 416.309 |
| Output-fee swap | 400.939 | 397.643 | 418.701 |
| Add liquidity | 444.044 | 411.307 | 471.224 |
| Remove liquidity | 237.012 | 223.907 | 251.851 |
| Pump purchase | 405.518 | 373.524 | 465.592 |
| Fee schedule | 748.972 | 686.024 | 471.424 |
| Vesting | 121.650 | 121.650 | 67.770 |
| Vault coverage | 54.000 | 54.000 | 68.000 |
| Rent transition | 90.473 | 90.473 | 73.749 |
| Compute budget | 103.430 | 103.430 | 95.343 |
| Leader priority | 135.000 | 135.000 | 120.500 |
| Block admission | 89.555 | 89.555 | 71.858 |

| All 140,000 release inputs | Sated at `255f044` | Sated now | Rootbit v2.3 |
|---|---:|---:|---:|
| Mean CU | 255.896 | 244.134 | 238.478 |
| P95 CU | 477 | 442 | 488 |
| Max CU | 3,392 | 2,967 | 2,334 |
| ELF bytes | 12,072 | 11,656 | 10,216 |

Sated used fewer CU than Rootbit on 60,978 release inputs, tied on 4,048, and used more on 74,974. Seven operations improved over the previous Sated build. Wallet allowance rose by 0.5 CU on average, and six operations held their previous means. Vault coverage used exactly 54 CU on all 20,000 release and development inputs, against Rootbit’s 68 CU. The measured Sated ELF SHA-256 is `671db109c654dc8efb180b961039ea870bc99e4e2f63dbba2a54d680272294a2`.

## Where add_liquidity spent its time

A deposit computes up to two floor quotes and two ceiling debits. The upstream generator alternates application-shaped and full-width draws. Odd case IDs select the 5,000 full-width inputs in each corpus. The table uses the nearest-rank P95 and pairs both dispatchers by case ID.

| Opcode-5 corpus | Previous Sated P95 | Sated P95 | Rootbit P95 | Sated mean | Rootbit mean | Sated / Rootbit max | Sated wins / ties / losses |
|---|---:|---:|---:|---:|---:|---:|---:|
| Release, 5,000 full-width | 561 | 466 | 493 | 449.472 | 466.330 | 473 / 515 | 4,991 / 8 / 1 |
| Development, 5,000 full-width | 561 | 466 | 493 | 449.468 | 466.432 | 473 / 515 | 4,987 / 8 / 5 |
| Release, all 10,000 | 552 | 462 | 501 | 411.307 | 471.224 | 473 / 515 | 9,991 / 8 / 1 |
| Development, all 10,000 | 553 | 462 | 500 | 411.496 | 471.493 | 473 / 515 | 9,987 / 8 / 5 |

Tracing every full-width release transaction on both builds accounts for the entire saving. The 20,000 calls to the word-pair division helper fell from 1,200,734 to 930,220 guest instructions. The entrypoint, word multiply and dispatcher consumed the same instruction totals as before. The complete cohort fell from 2,517,873 to 2,247,359 CU. Among transactions at or above each build’s P95, the division helper averaged 303 instructions before and 205 after. Those averages include ties at the cutoff (274 and 295 transactions, respectively).

For a dividend with high word smaller than the divisor, the quotient fits in one word. The compiler uses native word division when the next dividend digit fits. For larger operands it estimates each base-2³² quotient digit using the upper half of the divisor. A word multiply and a shift give the two sides of the correction check. When the estimate is too high, one word division computes the exact correction. This removes the normalization and leading-zero lookup on the full-width path. Zero divisors and narrowing overflow still reject before any output is written.

A separate local replay with the pinned generator and seed base 1060000 gave a full-width P95 of 466 CU for Sated and 493 CU for Rootbit on another 5,000 inputs. CI checks that full-width P95 stays below 501 on both pinned corpora. Its artifacts include `report.json`, the sampled mixed trace in `liquidity-profile.json`, and the full release cohort trace in `liquidity-full-width-profile.json`. To reproduce the before-and-after profiles after running the replay above, use an empty path for the additional checkout.

```sh
git worktree add --detach /tmp/sated-before 255f0442be9465a1efa01a4179f8d4de64d3d283
(cd /tmp/sated-before && python -m sated build examples/solana/finance.sated dispatch --target sbpf -o /tmp/before.so)
python tools/profile_liquidity.py /tmp/sated-results --full-width --checkout /tmp/sated-before --elf /tmp/before.so
python tools/profile_liquidity.py /tmp/sated-results --full-width
```

Each dispatcher also runs 1,852 transactions covering independent oracle inputs, rejection and rollback, exact vault boundaries, read-only accounts, account count, word-by-word owner mismatch and malformed lengths. The wide-arithmetic runner checks 9,000 transactions against Rust checked arithmetic. Twenty targeted floor and ceiling cases check narrowing, carries, zero divisors and rollback. Another 4,755 transactions exercise division by zero, divisor widths, quotient-digit estimates near exact multiples, and quotients that cross the 64-bit boundary. These measurements cover this ABI and these programs in LiteSVM. They do not constitute a formal equivalence proof or a mainnet deployment.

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
