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

| Operation | Sated at `bf3043f` | Sated now | Rootbit v2.3 |
|---|---:|---:|---:|
| Wallet allowance | 126.341 | 122.802 | 112.261 |
| Receipt claim | 213.577 | 212.577 | 234.116 |
| Input-fee swap | 391.446 | 386.890 | 416.309 |
| Output-fee swap | 397.643 | 393.213 | 418.701 |
| Add liquidity | 411.307 | 409.307 | 471.224 |
| Remove liquidity | 223.907 | 221.907 | 251.851 |
| Pump purchase | 373.524 | 372.524 | 465.592 |
| Fee schedule | 686.024 | 540.535 | 471.424 |
| Vesting | 121.650 | 118.938 | 67.770 |
| Vault coverage | 54.000 | 54.000 | 68.000 |
| Rent transition | 90.473 | 88.275 | 73.749 |
| Compute budget | 103.430 | 102.430 | 95.343 |
| Leader priority | 135.000 | 134.000 | 120.500 |
| Block admission | 89.555 | 89.555 | 71.858 |

| All 140,000 release inputs | Sated at `bf3043f` | Sated now | Rootbit v2.3 |
|---|---:|---:|---:|
| Mean CU | 244.134 | 231.925 | 238.478 |
| P95 CU | 442 | 443 | 488 |
| Max CU | 2,967 | 2,603 | 2,334 |
| ELF bytes | 11,656 | 12,064 | 10,216 |

The development replay averaged 231.928 CU for Sated and 238.360 for Rootbit. On release Sated used fewer CU on 62,835 inputs, tied on 3,903 and used more on 73,262. Twelve operation means fell and two held steady. The ELF grew by 408 bytes and the overall Sated P95 rose by one CU. Vault coverage used exactly 54 CU on all 20,000 release and development inputs. The measured Sated ELF SHA-256 is `b4e773f126aa08b2ac7aad80854db4328b83d7668537e520672ec46216b9aaa6`.

## Fee schedule and the fixed-point power loop

| Release mode | Inputs | Sated at `bf3043f` mean CU | Sated now | Rootbit v2.3 |
|---|---:|---:|---:|---:|
| Fixed | 3,277 | 186.54 | 181.80 | 179.11 |
| Linear | 3,326 | 305.30 | 302.56 | 213.70 |
| Exponential | 3,397 | 1,540.63 | 1,119.60 | 1,005.76 |

The profiler traces up to 50 evenly spaced inputs per mode and effective exponent bit length. The same 851 release inputs were traced on both builds. At exponent zero the mean fell from 683.10 to 247.90 CU. At eight bits it fell from 1,855.30 to 1,587.84, and at sixteen bits from 2,255.76 to 1,557.06. These are sample means. The table above uses all 10,000 cases.

The native and sBPF backends can now stop a bounded fold when a side-effect-free, index-independent guard selects the unchanged accumulator. Both charge the entire remaining iteration budget before exiting. For an unbiased word product divided by a known nonzero scale, sBPF also recognizes a zero factor or a factor equal to the scale. These cases have exact results. Other factors still use the checked wide multiplication and division.

Across all fee schedules, the release mean fell from 686.024 to 540.535 CU and P95 from 2,142 to 1,665. Development averaged 540.335 versus Rootbit’s 469.481. On the upstream opcode-8 holdout (`compare/full.py --holdout`, another 10,000 inputs), the means were 549.832 and 477.747. Rootbit still uses fewer CU for this operation on all three sets. CI requires a fee-schedule mean at most 600 CU on both primary corpora, and an overall mean below Rootbit on each.

The CI artifact includes `schedule-profile.json`. After the replay, use these commands to compare the same trace strata with the preceding build.

```sh
git worktree add --detach /tmp/sated-pre-fee bf3043f2ce565f6d30336ce422d10b538cfcab20
(cd /tmp/sated-pre-fee && python -m sated build examples/solana/finance.sated dispatch --target sbpf -o /tmp/pre-fee.so)
python tools/profile_schedule.py /tmp/sated-results --checkout /tmp/sated-pre-fee --elf /tmp/pre-fee.so
python tools/profile_schedule.py /tmp/sated-results
```

## Where add_liquidity spent its time

A deposit computes up to two floor quotes and two ceiling debits. The upstream generator alternates application-shaped and full-width draws. Odd case IDs select the 5,000 full-width inputs in each corpus. The table uses the nearest-rank P95 and pairs both dispatchers by case ID.

| Opcode-5 corpus | P95 at `bf3043f` | Sated P95 | Rootbit P95 | Sated mean | Rootbit mean | Sated / Rootbit max | Sated wins / ties / losses |
|---|---:|---:|---:|---:|---:|---:|---:|
| Release, 5,000 full-width | 466 | 464 | 493 | 447.472 | 466.330 | 471 / 515 | 5,000 / 0 / 0 |
| Development, 5,000 full-width | 466 | 464 | 493 | 447.468 | 466.432 | 471 / 515 | 4,999 / 1 / 0 |
| Release, all 10,000 | 462 | 460 | 501 | 409.307 | 471.224 | 471 / 515 | 10,000 / 0 / 0 |
| Development, all 10,000 | 462 | 460 | 500 | 409.496 | 471.493 | 471 / 515 | 9,999 / 1 / 0 |

For a dividend with high word smaller than the divisor, the quotient fits in one word. The compiler uses native word division when the next dividend digit fits. For larger operands it estimates each base-2³² quotient digit using the upper half of the divisor. A word multiply and a shift give the two sides of the correction check. When the estimate is too high, one word division computes the exact correction. This removes the normalization and leading-zero lookup on the full-width path. Zero divisors and narrowing overflow still reject before any output is written.

CI checks that full-width P95 stays at or below 466 CU on both pinned corpora. Its artifacts include `report.json`, the sampled mixed trace in `liquidity-profile.json`, and the full release cohort trace in `liquidity-full-width-profile.json`. Run `python tools/profile_liquidity.py /tmp/sated-results --full-width` to reproduce that trace.

Each dispatcher also runs 1,886 transactions covering fee-schedule boundaries, independent oracle inputs, rejection and rollback, exact vault boundaries, read-only accounts, account count, word-by-word owner mismatch and malformed lengths. The wide-arithmetic runner checks 9,000 transactions against Rust checked arithmetic. Twenty targeted floor and ceiling cases check narrowing, carries, zero divisors and rollback. Another 4,755 transactions exercise division by zero, divisor widths, quotient-digit estimates near exact multiples, and quotients that cross the 64-bit boundary. These measurements cover this ABI and these programs in LiteSVM. They do not constitute a formal equivalence proof or a mainnet deployment.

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
