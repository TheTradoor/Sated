# Writing application tests

Point the runner at one `.satedtest` file or a directory. It discovers suites in subdirectories too.

Run `python3 sated.pyz test tests/` from your project directory. In a source checkout, use `python3 -m sated test tests/`. Both commands run your cases in the interpreter and a native executable. The tested host is Linux x86-64 with Python 3.12 or 3.13 and a C99 compiler named `cc` on PATH.

For a new project, run `python3 sated.pyz init hello-sated` from the kit directory, then change into `hello-sated` and run `python3 ../sated.pyz test`. The starter includes a function suite with three passing cases. Edit the expected value on line 3 of `tests/main.satedtest` to see both backends report a mismatch.

## Test a stream

Save this UTF-8 file as `tests/attendance.satedtest` with the example Sated sources in a sibling `examples/` directory. Each nonblank line is a complete JSON object.

```jsonl
{"source":"../examples/attendance_file.sated","stream":"attendance"}
{"name":"empty input","input":"","expect":{"rows":0,"total":0}}
{"name":"three attendance rows","input":"José,260\nAyu,180\nBima,200\n","expect":{"rows":3,"total":640}}
{"name":"invalid count on row two","input":"José,260\nAyu,65536\n","error":{"row":2,"field":"count","code":"invalid_u16"}}
{"name":"total overflows on row two","input":"A,65535\nB,1\n","error":{"row":2,"field":"total","code":"total_overflow"}}
```

The header selects the source file and entry. Relative source paths start at the suite file’s directory. Direct imports use the same qualified entry names as the CLI. Each case supplies a unique, printable name and an input string. JSON escapes such as `\n` and `\r\n` supply the exact UTF-8 input bytes. Use `expect` for a successful JSON result. Use `error` for the payload of the stream’s typed `err` result. The runner checks exit 1, empty stdout and the full tagged error on stderr.

For each stream case, the runner also seeds a private temporary file with an existing report and runs each backend with `--output`. On success it checks the file against that backend’s stdout result. On failure it checks that the prior contents survive unchanged. The runner owns the temporary output path.

## Test a function

Save a separate suite with a `function` header. Each item in `args` is one string in the normal CLI syntax, including bracketed lists. The expected value is JSON.

```jsonl
{"source":"../examples/attendance.sated","function":"total_attendance"}
{"name":"three counts","args":["[200,180,260]"],"expect":640}
```

A function that returns a variant returns a value on stdout. Use `expect` with the complete tagged object (for example, `{"err":...}`). The `error` case form is specific to stream application errors. This version accepts successful function results and successful or typed-error stream results.

## Discovery and results

Pass a single `.satedtest` file or a directory. With no path, discovery starts at `tests/`. Directory runs include nested suites in sorted path order and execute their cases in file order. A case counts once even though both backends run it. All suites must parse and their entries must build before execution starts. JSON object key order is ignored when matching an expectation. Types are significant. The interpreter and native stdout and stderr must additionally match byte for byte, with the same exit code.

| Runner exit | Meaning |
| --- | --- |
| 0 | At least one case ran and every check passed. |
| 1 | One or more cases failed. Other valid cases still run. |
| 2 | Setup failed. Examples include no cases, a missing compiler, an invalid suite, or an unknown entry. |

To replay a failure, run `test` on the file in the diagnostic. If the expected total on line 3 is changed to 641, the report names `three attendance rows`, shows expected 641 and actual 640 for each backend, and ends with `3 passed, 1 failed, 4 cases run`. Failure details go to stderr. The final case count goes to stdout after execution.
