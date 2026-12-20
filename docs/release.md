# Checking a candidate

Run `python3 tools/release.py --output-dir dist` at the root of the kit on Linux with Python 3.12 or 3.13, a C99 compiler named `cc`, and the pinned Lean 4.19.0 compiler. The command also works from another directory when you use the script's absolute path. The output directory may be new. It receives a versioned source ZIP, a portable CLI, and a JSON receipt after the gate passes.

## Checks that must pass

1. **Candidate integrity.** Collect the source, tests, examples and documentation. Write a ZIP with stable filenames, sorted entries, fixed timestamps and a common file mode. Validate every ZIP entry's CRC, extract into an empty temporary folder, and compare each file with the staged contents. The kit includes a deterministic Python zip application made from the runtime source.
2. **Tests from the extracted kit.** Run the complete standard-library test suite and reject failures, errors, unexpected successes, or skips. This includes a strict C99 build with warnings treated as errors. The CLI tests run real subprocesses so issues with paths, output, exit codes, file encodings, and argument parsing are observable.
3. **Exhaustive withdrawal comparison.** Compare the reference interpreter and compiled C functions for each of the 65,536 byte pairs. Compare valid returns to independent subtraction and invalid entries to an independent admission rule. Faults must also agree on their message and source location across execution paths.
4. **Native behavior beyond withdrawals.** Check arithmetic and comparisons on boundary values. Test short-circuit behavior, ordering of faults, nested contracts, and a call tree that exceeds the execution budget. Exercise the actual compiled executable for both successful and failing inputs.
5. **Example and documentation checks.** Verify each positive scalar-domain example, compare the two sensor functions, and check expected witnesses for a broken withdrawal and a changed threshold. Reject an impossible entry condition. Extract the tutorial program from the README and verify its claimed result.
6. **Public command smoke test.** Build the documented withdrawal program from the extracted ZIP, run the native executable, and record its output. Record the interpreter output and verifier summaries alongside it. From a separate directory, launch the portable application with Python in isolated mode. Check its version, run and verify the calendar example, compile it, and execute the native result.

7. **Lean proof checking and conformance.** Build the model with Lean 4.19.0 at trust level zero, audit every theorem’s transitive axioms, and confirm Lean rejects a deliberately false statement. Generate and compare complete, labelled result streams. A missing compiler, wrong version, incomplete stream, mismatched result, or unexpected axiom blocks the release. See [Formal specification and evidence](formal.md).

8. **Word and list conformance.** Check the general sum, overflow, length and indexing laws in Lean, then run 2,062 labelled implementation comparisons, including boundary and generated inputs. Build the attendance example from the portable CLI and replay successful and failing calls. An entry with list parameters reports an incomplete exhaustive check.

9. **Text and typed results.** Compile the UTF-8 and attendance proofs and compare 194 byte strings across four entry points in Lean, the interpreter and the native executables. Check the standalone CLI and its generated binary on both a valid row and an overflowing count, including the complete JSON output.

10. **Local modules.** From outside the extracted kit, exercise all six CLI commands on `examples/report.sated`. Run the original and modular attendance programs against the same raw-byte Lean oracle. Check type identity through shared imports, cycle chains, imported-file locations, executable error output and source-overwrite protection.

11. **Whole-file processing.** Compare exact stdout, stderr and exit status for 63 complete byte streams against Lean and both execution paths. From a separate directory, use the packaged CLI to process a real file, build the native stream, and check a previous report survives a bad row. Linux tests also exercise a failing output device, a file-size-limited write, input aliases and temporary-file cleanup.

12. **Application test runner.** From outside the extracted kit, run its portable CLI on the packaged attendance suite. All four cases must pass in both backends. An isolated copy with expected total 641 must exit 1, identify the case and line, and report actual total 640 for both backends. The receipt records the results under `test_runner`.

13. **New-project quickstart.** Copy the tested CLI from the extracted candidate ZIP into a clean directory outside the checkout. Create a project in a path containing spaces. With `cc` absent, creation succeeds, `double 21` returns 42, and the test command explains the compiler requirement. With `cc` present, all three cases pass. Change one expectation to 43, check the diagnostics from both backends, and rerun initialization after editing all three starter files. It must exit 2 with every edit intact. Restore 42 and run the suite again. The receipt records these checks under `project_init`.

14. **Scalar proofs from the portable CLI.** Prove the shipping and booking contracts from the extracted kit. Drop the booking guard and check that the caller fails at the helper's precondition for `255 true`.

15. **Tagged results.** Use the portable CLI to prove both the stock reservation and its backorder caller. Check that the exact-stock mutation and an inactive payload read each produce the expected counterexample.

16. **Text contracts.** Prove the UTF-8 label rule and the inspection error code from the extracted kit. Pass three `é` characters to the broken four-byte rule and check that it reports a counterexample.

17. **Record contracts.** From the extracted kit, prove the modular row reader and pass an invalid count on row 42 to the broken example. Check that the counterexample includes the incorrect row, field and error code.

18. **Portable scalar IR.** Compare each supported scalar fixture in the byte oracle against the IR evaluator, keeping the Lean, source interpreter and native results as independent checks. Compare successful values and fault locations. The receipt records the number under `formal.comparison.portable_ir_calls`. The packaged CLI runs both reservation outcomes and proves the source contract. The sBPF job replays 36 boundary pairs against the compiled reservation, checking output bytes on success and rollback on rejection.

The candidate is built in temporary storage. Test or compiler failures before promotion leave existing outputs alone. A receipt records the version, ZIP digest, tested Python/compiler/platform, unit-test count, skipped count, and results of the example commands. Match the receipt's SHA-256 digest with `sha256sum Sated-0.1.0-alpha.18.zip` on Linux. The digest identifies the exact archive bytes.

The ZIP has deterministic contents for the same packaged files and packaging runtime. The receipt describes a particular environment and can change between checks. It is unsigned. Test results establish behavior for the checks listed. A compiler bug elsewhere, an incomplete specification, and platform-specific behavior remain possible.

## Use a failure to debug

- If a source program fails `check`, start at the printed line and column.
- If `verify` prints a counterexample, pass its values to `run` in declaration order. Review both the body and the contract. Both can contain checked arithmetic.
- If you see `VACUOUS`, inspect the preconditions. At least one input must get through.
- If the domain exceeds the cap, calculate its size before increasing `--max-cases`. Changing the cap preserves exhaustive semantics. A smaller cap never turns an unfinished check into success.
- If the tool reports insufficient call budget, inspect repeated helper calls and nested folds. The budget applies to both execution paths.
- Run `python3 -m unittest discover -s tests -v` for individual test names. Without `cc`, the ordinary suite can skip native checks. The packaging gate rejects such a run.

This alpha was exercised on Linux x86-64. Windows-native compilation, macOS, other C compilers, external integrations, and deployed programs require their own results.

The Solana CI job rebuilds both finance programs, compares every output and records per-case compute units for two corpora. The workflow artifact includes both ELFs, raw CSVs, wide arithmetic counts and the paired report. See [Solana replay](sbpf.md).
