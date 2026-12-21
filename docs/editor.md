# Live diagnostics in Neovim

From a Sated checkout or extracted source kit, install the CLI in your Python 3.12 or 3.13 environment. With Neovim 0.11 or later on your PATH, run these commands from the same shell:

```sh
python -m pip install .
mkdir -p "${XDG_CONFIG_HOME:-$HOME/.config}/nvim/plugin"
cp editors/nvim/plugin/sated.lua "${XDG_CONFIG_HOME:-$HOME/.config}/nvim/plugin/"
printf '%s\n' 'fn name() -> text { "😀" wrong }' > labels.sated
nvim labels.sated
```

Neovim underlines `wrong`. On that word, `:lua vim.diagnostic.open_float()` shows the compiler's message, `expected '}', found 'wrong'`. Delete the word. The underline clears without saving or restarting. Discarding an edited import with `:bdelete!` also refreshes diagnostics in its caller using the saved import. For a project with imports, set `vim.g.sated_entry` to the absolute path of the entry file in your Neovim configuration. Otherwise the active Sated buffer is the entry.

The adapter waits 100 ms after an edit, sends named modified or new Sated buffers to `sated check ENTRY --json --buffers`, and displays the latest check. Standard input is a UTF-8 JSON object mapping paths to full source text. Relative paths resolve from the CLI's working directory. The transport accepts up to 128 buffers and 8 MiB of JSON; each source retains the compiler's size limit. The compiler reports its first error, including errors in imports. The integration starts a CLI process per check and has no completion, refactoring or code actions.

## Equivalent edit-and-fix replay

The task was to open a file containing an extra token after an emoji string, inspect the diagnostic range, remove the token without saving, and observe the diagnostic clearing in the same Neovim process. The Sated replay also changes a caller to match an unsaved rename in its imported file. The on-disk files still contain their original text after both replays.

| Tool in Neovim 0.11.5 on Linux x86-64 | Setup | Observed error | After the in-memory fix |
| --- | --- | --- | --- |
| Sated CLI (Python 3.12.16) | Install CLI and load the Lua plugin | Underlined `wrong` at zero-based UTF-8 bytes [27, 32), corresponding to compiler UTF-16 units [25, 30). Expected a closing brace. | Diagnostic cleared. |
| clangd 19.1.2 | Put clangd on PATH and start Neovim's built-in LSP client on the C++ file | Highlighted `wrong` at bytes [35, 40). Reported a missing semicolon and an available fix. | Diagnostic cleared. |

Run the replays from the repository root. The Sated test loads the plugin directly. The C++ replay uses clangd's default fallback compile command for a single file.

```sh
nvim --headless -u NONE -l tests/editor_neovim.lua
nvim --headless -u NONE -l tests/editor_clangd.lua
```

Both tools located the error and cleared it on edit. Only clangd reported a fix. The replays measure observable editor behavior. Latency, learning time and user preference were not measured.
