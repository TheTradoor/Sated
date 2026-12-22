# Build a Solana program

The finance example takes ten little-endian words and writes six. The first input selects one of 14 operations. Operation 10 subtracts three liabilities from each vault balance. Each subtraction checks for underflow. The program writes the success flag, the two remaining balances and three zero words only after both balances pass.

On x86-64 Linux, unpack Anza platform-tools v1.57 into a directory with `llvm/` and `rust/` at its root. From the Sated checkout, run:

```sh
export SATED_PLATFORM_TOOLS=/absolute/path/to/platform-tools
python -m sated build examples/solana/finance.sated dispatch --target sbpf -o finance.so
```

The compiler checks the Sated source, lowers the reachable functions through freestanding C, and links an sBPF v3 ELF. An entry takes zero or more `u64`, `u128`, or flat records of those types and returns one such value or record. Field order follows the declaration. A `u128` occupies two consecutive little-endian words, low word first. An instruction must supply the exact number of input bytes and one writable account owned by the program with the exact output length. Success returns 0. An invalid account, contract violation, exhausted execution budget or arithmetic fault returns 1. The entry requires no signer. Programs needing signer authorization, CPI or a different account layout need another adapter.

For the measured sBPF v2 finance build, run the following command. The dispatcher checks vault coverage first, wallet first within its four-arm subtree, and leader priority first within its small high-tag subtree. The backend copies short terminal sequences and uses the wide product for guarded ratios when both arms compute the same checked quotient. A pure conjunction passed to a Boolean-to-word helper branches to the false result without materializing intermediate Boolean words. Terminal Boolean branches write their result directly, and a dead addend register can hold a second sum when every reachable use is private to the terminal path. Repeated wide ratios can share the divisor's prepared low digit across calls. The [current v3.5 preview results](solana-entry-results.csv) report per-operation mean CU, nearest-rank P95, paired wins, ties, losses and ELF size; the [shared-low-divisor audit](shared-low-divisor.md) explains the transformation and tradeoffs. The selected complete dispatcher is 14,984 bytes. The [shared divisor benchmark](shared-low-divisor-results.csv) records the preceding build.

```sh
python -m sated build examples/solana/finance.sated dispatch --target sbpf-v2 --solana-entry-r0 --first-tag 10 --leaf-tag 13 --subtree-tag 1 --return-limit 5 --outline-scalar basis_point_power -o finance.so
```

The opt-in `--solana-entry-r0` targets a loader that starts the program with register r0 equal to zero. Use it only with that entry contract. The pinned Agave loader constructs a fresh VM for each invocation, then sets its argument registers. The VM zero-initializes the register array, and the JIT imports r0 from that array. The compiler captures the entry value before any instruction and can reuse it for a successful leading arm. It preserves explicit error codes. A build fails if the assembly places instructions before the capture. Other VM hosts can omit the flag. [Agave loader](https://github.com/anza-xyz/agave/blob/v4.3.2/program-runtime/src/vm.rs) · [sBPF VM](https://github.com/anza-xyz/sbpf/blob/v0.23.0/src/vm.rs) · [JIT entry](https://github.com/anza-xyz/sbpf/blob/v0.23.0/src/jit.rs)

On seed 350035 the complete v2 dispatcher wins each of the 140,000 matched transactions, with mean/P95 of 112.453/250 CU versus 139.963/359 CU. Seed 3763404382 also has 140,000 wins and no ties or losses. All 14 operation P95s improve on both seeds. Size is a loss of 6,592 bytes against the 8,392-byte preview ELF. The default v3 build remains 10,184 bytes with 111,979 primary CU losses and P95 of 370. The [per-operation table](solana-entry-results.csv) includes these results alongside v2. The [preceding checkpoint](shared-proportion-results.csv) isolates the account adapter changes.

Two adjacent word ratios in a two-field record can share a fractional multiplier when their factor and divisor are identical named operands. On the bounded path an exact residual corrects a 24-bit estimate. On the wide path the high half of a product underestimates the quotient by at most one. The generic checked fallback retains division-by-zero and narrowing errors. The [previous basis-point checkpoint](basis-point-power-results.csv) isolates the fee optimization.

On sBPF v2, the account adapter materializes error code 1 on a rejection. The shared ratio adds its bias to the low word and increments the high word when the sum wraps below the bias. The divider takes the low word first to reduce register moves in callers. The proof obligations for the checked numerator and its carry are in [FixedScale.lean](../formal/FixedScale.lean) (`numerator_fits`, `word_add_carry`, `core_exact`). Account ownership, writable flags, output lengths, rejection and rollback are checked in LiteSVM.

The optional `--outline-scalar FUNCTION` keeps one reachable helper in its own sBPF v2 function. It accepts up to four `u64` parameters and returns a `u64`; the context occupies the remaining argument register. For short literal folds of 2 through 16 iterations in an explicitly outlined helper, the v2 backend requests loop unrolling from Clang. The measured helper takes the first two binary digits directly from the basis-point rate, then squares only while another digit remains. The generic scaled power entry still accepts arbitrary bases. The basis-point formula trades 3,656 additional ELF bytes for strict wins across all fee modes on both locked seeds. The [compiler comparison](outlined-power-results.csv) isolates this layout from the finance source changes. The current schedule checks the variable fee against the cap before calculating the remaining room. Its high protocol rate uses the fact that the threshold divides by ten exactly. The `schedule_fee_cap`, `schedule_price_bound`, `schedule_variable_bound` and `protocol_fee_exact` theorems in [FixedScale.lean](../formal/FixedScale.lean) cover the arithmetic. The [fee cap results](fee-cap-results.csv) isolate those source changes. Fixed prices and zero-duration schedules now skip the period count. The `schedule_defer_periods` theorem covers equivalence for any period-dependent price. The paired replay checks every fixed and linear fee transaction individually.

The [audited LiteSVM CI archive](https://github.com/TheTradoor/Sated/actions/runs/51156461823/artifacts/17589976599) for [3e26937](https://github.com/TheTradoor/Sated/commit/3e2693701e020e2b41db2a0460d3048bf8ca6cfc) contains the two ELFs and per-case receipts for both locked seeds. The selected ELF has SHA-256 `17374479d2b7d1c02a7c1ffde50cc132477544a448549f9a4e60b6682f62ae34`. The [locked replay](../tools/replay_sbpf_v2.sh) runs seeds 350035 and 3763404382. The additional local replay used `python compare/full.py "$ORACLE" --joint 411350035 > full.csv` with the same Rootbit revision and decision lanes. Its input SHA-256 is `1cfe0b28265e94e939be20d50ed32f64f9129daa201e3e8854ea3243838490a0`.

The default layout places vault coverage in the first tag branch. The compiler can outline the fallback of a leading word-tag comparison so that register pressure in another branch does not spill onto the fast path. Unsigned subtraction checks its operands before computing the difference. Both transformations apply to other Sated programs with the same source patterns.

## Replay the benchmark

Check out the pinned upstream repositories, install Rust 1.100.1, and run the script in an empty output directory. The script checks the official input digest, rebuilds Rootbit, optimized Rust, Pinocchio and Anchor, and checks their ELF hashes and per-case CU against the release archive. The implementations use the same locked LiteSVM harness. The harness calls the raw-word ABI slot `c` for Sated. Every transaction starts with 48 bytes of `0xff` and checks all 48 output bytes. The seeds, harness settings and expected values come from the upstream repositories.

```sh
git clone https://github.com/SrMessiSOL/rootbit.git /tmp/rootbit
git -C /tmp/rootbit checkout d628b6d3c8772499547fdf7df4c02d4a55c21a1f
git clone https://github.com/Lean-Client/lean-rattle.git /tmp/lean-rattle
git -C /tmp/lean-rattle checkout d9db05979dbe443e50ad96aaa45c0f5a1b36365a
bash tools/test_sbpf.sh /tmp/rootbit /tmp/lean-rattle "$SATED_PLATFORM_TOOLS" /tmp/sated-results
```

Current results use the updated dispatcher and deployment flags. See the [current comparison](comparison.md).

## Historical measurements at `12ceac9`

The 140,000-case release replay produced the following mean CU. A second run uses the upstream development seeds. Both runs include 10,000 distinct successful inputs per operation. The machine-readable report contains paired wins, ties and losses, P95 and maximum for each operation on both corpora.

| Operation | Sated at `f7bc35d` | Sated at `12ceac9` | Rootbit v2.3 |
|---|---:|---:|---:|
| Wallet allowance | 122.802 | 103.653 | 112.261 |
| Receipt claim | 212.577 | 212.577 | 234.116 |
| Input-fee swap | 386.890 | 319.912 | 416.309 |
| Output-fee swap | 393.213 | 323.535 | 418.701 |
| Add liquidity | 409.307 | 400.673 | 471.224 |
| Remove liquidity | 221.907 | 222.907 | 251.851 |
| Pump purchase | 372.524 | 374.524 | 465.592 |
| Fee schedule | 540.535 | 382.581 | 471.424 |
| Vesting | 118.938 | 87.903 | 67.770 |
| Vault coverage | 54.000 | 54.000 | 68.000 |
| Rent transition | 88.275 | 91.292 | 73.749 |
| Compute budget | 102.430 | 107.684 | 95.343 |
| Leader priority | 134.000 | 136.000 | 120.500 |
| Block admission | 89.555 | 93.555 | 71.858 |

| All 140,000 release inputs | Sated at `f7bc35d` | Sated at `12ceac9` | Rootbit v2.3 |
|---|---:|---:|---:|
| Mean CU | 231.925 | 207.914 | 238.478 |
| P95 CU | 443 | 426 | 488 |
| Max CU | 2,603 | 1,791 | 2,334 |
| ELF bytes | 12,064 | 13,304 | 10,216 |

The development replay averaged 207.967 CU for Sated and 238.360 for Rootbit. On release Sated used fewer CU on 85,922 inputs, tied on 647 and used more on 53,431. Vault coverage used 54 CU on all 20,000 release and development inputs. The ELF grew by 1,240 bytes. Its SHA-256 is `626aa9870f601563047676136928940366c1614e6aa3bd8919fdc51a816bb42c`.

## Fee schedule and the fixed-point power loop

| Release mode | Inputs | Sated at `f7bc35d` mean CU | Sated at `12ceac9` | Rootbit v2.3 |
|---|---:|---:|---:|---:|
| Fixed | 3,277 | 181.80 | 149.30 | 179.11 |
| Linear | 3,326 | 302.56 | 175.69 | 213.70 |
| Exponential | 3,397 | 1,119.60 | 810.20 | 1,005.76 |

Tracing the same 851 release inputs exposed two costs. In the eight-bit exponent sample, word-pair division averaged 558 instructions per schedule and the wide product helper another 335. In the linear sample, the compiler runtime spent 86 instructions checking products. With the new lowering, the eight-bit sample fell from 1,587.84 to 1,095.60 CU and the linear sample from 306.80 to 176.50. The table uses every release case.

For a known nonzero scale, the sBPF backend removes its power-of-two factor before dividing. When the odd part fits in 32 bits, one remaining digit suffices. At 33–42 bits, two digits of at most 21 bits keep each partial dividend within a word. Wider odd divisors use the general division path. The original high-word test still rejects division by zero and narrowing overflow. Dynamic checked word multiplication compares one factor with the largest safe multiplier before computing the product.

Fee schedules averaged 382.581 versus 471.424 CU on release and 383.042 versus 469.481 on development. On the pinned generator’s opcode-8 holdout (`compare/full.py --holdout`, another 10,000 cases), the means were 389.329 and 477.747. CI requires the Sated opcode-8 mean and overall 14-operation mean to beat the matched Rootbit values on each primary corpus.

The CI artifact includes `schedule-profile.json`. After the replay, use these commands to compare the same trace strata with the preceding build.

```sh
git worktree add --detach /tmp/sated-pre-fee f7bc35dfde4827494fbefa9505e4503918e76350
(cd /tmp/sated-pre-fee && python -m sated build examples/solana/finance.sated dispatch --target sbpf -o /tmp/pre-fee.so)
python tools/profile_schedule.py /tmp/sated-results --checkout /tmp/sated-pre-fee --elf /tmp/pre-fee.so
python tools/profile_schedule.py /tmp/sated-results
```

## Where add_liquidity spent its time

A deposit computes up to two floor quotes and two ceiling debits. The upstream generator alternates application-shaped and full-width draws. Odd case IDs select the 5,000 full-width inputs in each corpus. The table uses the nearest-rank P95 and pairs both dispatchers by case ID.

| Opcode-5 corpus | P95 at `f7bc35d` | Sated P95 | Rootbit P95 | Sated mean | Rootbit mean | Sated / Rootbit max | Sated wins / ties / losses |
|---|---:|---:|---:|---:|---:|---:|---:|
| Release, 5,000 full-width | 464 | 455 | 493 | 438.472 | 466.330 | 462 / 515 | 5,000 / 0 / 0 |
| Development, 5,000 full-width | 464 | 455 | 493 | 438.468 | 466.432 | 462 / 515 | 5,000 / 0 / 0 |
| Release, all 10,000 | 460 | 451 | 501 | 400.673 | 471.224 | 462 / 515 | 10,000 / 0 / 0 |
| Development, all 10,000 | 460 | 451 | 500 | 400.851 | 471.493 | 462 / 515 | 10,000 / 0 / 0 |

For a dividend with high word smaller than the divisor, the quotient fits in one word. The compiler uses native word division when the next dividend digit fits. For larger operands it estimates each base-2³² quotient digit using the upper half of the divisor. A word multiply and a shift give the two sides of the correction check. When the estimate is too high, one word division computes the exact correction. This removes the normalization and leading-zero lookup on the full-width path. Zero divisors and narrowing overflow still reject before any output is written.

CI checks that full-width P95 stays at or below 464 CU on both pinned corpora. Its artifacts include `report.json`, the sampled mixed trace in `liquidity-profile.json`, and the full release cohort trace in `liquidity-full-width-profile.json`. Run `python tools/profile_liquidity.py /tmp/sated-results --full-width` to reproduce that trace.

Each dispatcher also runs 1,886 transactions covering fee-schedule boundaries, independent oracle inputs, rejection and rollback, exact vault boundaries, read-only accounts, account count, word-by-word owner mismatch and malformed lengths. The wide-arithmetic runner checks 9,000 transactions against Rust checked arithmetic. Twenty targeted floor and ceiling cases check narrowing, carries, zero divisors and rollback. Another 4,755 transactions exercise division by zero, divisor widths, quotient-digit estimates near exact multiples, and quotients that cross the 64-bit boundary. A further 3,740 VM transactions check 13 compile-time scales and word multiplication against Rust arithmetic, including zero, powers of two, limb boundaries, overflow and rollback. These measurements cover this ABI and these programs in LiteSVM. They do not constitute a formal equivalence proof or a mainnet deployment.

[Rootbit challenge and acceptance rules](https://github.com/SrMessiSOL/rootbit/blob/d628b6d3c8772499547fdf7df4c02d4a55c21a1f/CHALLENGE.md) · [Pinned release results](https://github.com/SrMessiSOL/rootbit/blob/d628b6d3c8772499547fdf7df4c02d4a55c21a1f/compare/REPORT.md) · [Platform-tools v1.57](https://github.com/anza-xyz/platform-tools/releases/tag/v1.57)

## Check fixed-scale division against Lean

For any four `u64` inputs, the model in `formal/FixedScale.lean` computes the floor of `(a*b + bias) / d`. It rejects a zero divisor or a quotient that would overflow the output word. The proof follows the backend's four 32-bit partial products, the power-of-two shift, and the division steps for odd divisors up to 32 bits, from 33 to 42 bits, and above 42 bits. It also covers the zero and identity shortcuts when the compiler knows the bias is zero.

The sBPF CI job builds a fixture for each of 13 literal divisors and runs them in LiteSVM. The harness checks Rust's independent arithmetic and reads the output account after each transaction. On rejection it checks the error code and verifies that every output byte stayed unchanged. The Lean runner then compares 3,705 of those observations with the same function used in the proof. It requires inputs on both sides of the 32/33 and 42/43 bit boundaries. The remaining 35 transactions exercise checked word multiplication separately.

To repeat the proof audit and model comparison, download `fixed-scale-vm.csv` from the CI artifact, install the toolchain in `lean-toolchain`, and run:

```sh
python tools/check_formal.py --fixed-scale-vm fixed-scale-vm.csv
```

The JSON receipt lists each public theorem and its axiom dependencies, the Lean commit, the model and CSV hashes, and the number of accepted and rejected calls. Lean proves the arithmetic model for every word input. The replay checks the generated ELF on the recorded inputs. LLVM and the VM are outside the proof.

## Prove liquidity rounding

Run these commands from the release kit with the pinned Lean toolchain on PATH.

```sh
sated prove examples/solana/liquidity_proof.sated muldiv --witness 5 7 3
sated prove examples/solana/liquidity_proof.sated muldiv_up --witness 5 7 3
sated prove examples/solana/liquidity_proof.sated add_liquidity --timeout 90 \
  --witness '{"op":5,"a":6,"b":5,"c":4,"d":3,"e":7,"f":10,"g":0,"h":0,"i":0}'
```

The contract imports the functions used by the wide-word ABI and the finance dispatcher. For a product `n` and positive divisor `d`, the floor result `q` satisfies `q*d ≤ n` and `n - q*d < d`. The ceiling result adds one to the floor exactly when the remainder is nonzero. Both helpers widen the factors to `u128` and check that the rounded result fits `u64`.

For opcode 5, `a,b` are the offered amounts, `c,d` are the reserves, `e` is the share supply, and `f` is the minimum acceptable share count. The proof requires positive supply and at least one active reserve. Each active share quote must fit a word, be positive, and meet the minimum. On that domain the actual function returns the smaller active floor quote, rounds each asset debit up, and stays within both offered amounts. The example above issues 10 shares and debits 6 and 5. Add `--emit-lean` to replay the generated source theorem. The sBPF replay independently exercises the compiled dispatcher, including rejected inputs.
