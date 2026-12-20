# Your first Sated project

With `sated` on PATH, run `sated run src/main.sated double 21` and `sated test` from this project. The commands below use the portable file directly.

`src/main.sated` doubles a byte. A byte holds 0 through 255. The function widens its input to `u16` before adding, so doubling 255 returns 510.

From this project directory, use Python 3.12 or 3.13 to run the program. These commands assume you keep `sated.pyz` one directory up. Substitute the path to your own CLI if you keep it elsewhere.

```sh
python3 ../sated.pyz run src/main.sated double 21
python3 ../sated.pyz test
```

The first command prints `42` and needs only Python. The second discovers `tests/main.satedtest` and runs it in the interpreter and a compiled native executable. It needs a C99 compiler named `cc` on PATH. Expect `3 passed, 0 failed, 3 cases run`.

To see a failure, change the expected value on line 3 of `tests/main.satedtest` from `42` to `43` and run the test command again. The runner names the case, identifies the line, shows that both backends returned 42 and exits 1. Restore the expected value to 42 and rerun the three tests.
