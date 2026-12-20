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

| Operation | Sated | Rootbit |
|---|---:|---:|
| Wallet allowance | 262.341 | 112.261 |
| Receipt claim | 971.054 | 234.116 |
| Input-fee swap | 1,211.919 | 416.309 |
| Output-fee swap | 1,217.618 | 418.701 |
| Add liquidity | 2,095.737 | 471.224 |
| Remove liquidity | 1,093.226 | 251.851 |
| Pump purchase | 994.418 | 465.592 |
| Fee schedule | 2,104.760 | 471.424 |
| Vesting | 124.789 | 67.770 |
| Vault coverage | 54.000 | 68.000 |
| Rent transition | 88.495 | 73.749 |
| Compute budget | 104.684 | 95.343 |
| Leader priority | 134.000 | 120.500 |
| Block admission | 85.555 | 71.858 |

| Across all 140,000 release cases | Sated | Rootbit |
|---|---:|---:|
| Mean CU | 753.043 | 238.478 |
| P95 CU | 2,293 | 488 |
| Max CU | 12,091 | 2,334 |
| ELF bytes | 15,672 | 10,216 |
| Paired wins / ties / losses | 10,000 / 0 / 130,000 | 130,000 / 0 / 10,000 |

Vault coverage took 54 CU on every input in both corpora. Rootbit took 68 on the same inputs. The largest gap in this build is in operations using wide division. The Sated ELF digest is `1c705b517130a3d4b3bfa522814f0aaa5b778dfd1adf72c71c1a6f70f6ebaaed`.

Each dispatcher also runs 1,843 transactions covering independent oracle inputs, rejection and rollback, exact vault boundaries, read-only accounts, account count, word-by-word owner mismatch and malformed lengths. The separate wide-arithmetic runner checks 9,000 transactions against Rust checked arithmetic. These measurements cover this ABI and these programs in LiteSVM. They do not constitute a formal equivalence proof or a mainnet deployment.

[Rootbit challenge and acceptance rules](https://github.com/SrMessiSOL/rootbit/blob/d628b6d3c8772499547fdf7df4c02d4a55c21a1f/CHALLENGE.md) · [Pinned release results](https://github.com/SrMessiSOL/rootbit/blob/d628b6d3c8772499547fdf7df4c02d4a55c21a1f/compare/REPORT.md) · [Platform-tools v1.57](https://github.com/anza-xyz/platform-tools/releases/tag/v1.57)
