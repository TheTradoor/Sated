# Sated developer roadmap

The first application target is a command-line tool that reads a schedule from a file, validates it, summarizes workdays, and writes a report. It exercises ordinary developer needs in one program. The current alpha counts workdays and summarizes lists of 16-bit attendance counts. Alpha.5 also parses an attendance row into typed values. Alpha.6 splits the parser, validator and report across local modules. Alpha.7 reads a whole attendance file and writes its row count and total as JSON.

| Order | Capability | A concrete acceptance test |
| --- | --- | --- |
| 1 · Available in alpha.3 | Bounded iteration and a single-file CLI | Run the workday calculation from outside the source tree. Compare all 256 day counts against an independent calendar formula and compare the executable Lean, interpreter, and native results. |
| 2 · Available in alpha.4 | Wider integers and typed lists | Summarize a list of yearly attendance counts, including an empty list and totals above 255. Specify conversion, overflow, length, and indexing faults. Use boundary and generated tests for large domains and report exactly what was checked. |
| 3 · Available in alpha.5 | UTF-8 text, records, and explicit error values | Decode an attendance row, return a typed record for valid text, and report the field and row on invalid input. Add Unicode and truncated-input fixtures. |
| 4 · Available in alpha.6 | Local modules (standard library to follow) | Split parsing, validation, and reporting into three files. Check imports, detect cycles, and report a failure at its original filename and location. |
| 5 · Linux file processing available in alpha.7 | Explicit I/O and a usable application toolchain | Read and write a report from the command line. Cover missing files, failed writes, standard input/output, and documented exit statuses in end-to-end tests. Ship installation instructions tested on each supported operating system. |
| 6 · Application test runner available in alpha.8 | Application tests | Run named cases against both execution paths using the packaged CLI. Fail empty suites and show the case location and both values when a result changes. |
| 7 · Project creation in alpha.9 | New-project quickstart | Create a starter from the extracted ZIP, run `double 21`, and run its three tests. A repeat initialization preserves developer edits. |
| 8 | Developer tooling and broader targets | Add editor diagnostics and formatting. Evaluate a second backend on the same conformance suite before promising a web, server, embedded, or chain target. |

Each milestone needs a specification, runnable examples, regression tests, and a release receipt. Track the difference between a kernel-checked model theorem, an exhaustive finite input check, and a sampled test when making a public claim. Platform support and compiler correctness each need their own evidence.

### Editor diagnostics on save

Run `sated check path/to/main.sated --json` after saving a project file. Read the JSON array from stdout and replace the diagnostics from the previous check of that entry point. Success exits 0 and prints `[]`. A source error exits 2 and returns the first diagnostic. The compiler checks local imports, so use the diagnostic's file URI to select the document.

Each diagnostic contains `uri`, `message` and a half-open `range`. Its start and end positions use zero-based lines and UTF-16 character offsets. A missing token at end of file has an empty range there. Errors without a token point to the start of the file.

For an unsaved edit, run `sated check path/to/main.sated --json --buffer path/to/edited.sated` and send the full edited UTF-8 text on standard input. The buffer can replace the entry point or one of its imported files, including a file that has no saved version yet. Other modules come from disk. Send a fresh snapshot after each edit and use only the response for the latest snapshot.

### Live diagnostics in Neovim

[Install and try the Neovim integration](editor.md). It checks the active project against the unsaved contents of multiple named Sated buffers and clears the underline after a successful edit.
