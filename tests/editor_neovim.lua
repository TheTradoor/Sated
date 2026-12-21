-- Run in one headless Neovim session from the repository root.
local dir = vim.fn.tempname()
vim.fn.mkdir(dir)
local entry, dep = dir .. "/main.sated", dir .. "/labels.sated"
vim.fn.writefile({'import "labels.sated" as labels; fn main() -> text { labels.name() }'}, entry)
vim.g.sated_entry = entry
vim.cmd("source editors/nvim/plugin/sated.lua")
local function open(path)
  vim.cmd.edit(vim.fn.fnameescape(path))
  return vim.api.nvim_get_current_buf()
end
local function edit(buf, line)
  vim.api.nvim_buf_set_lines(buf, 0, -1, false, {line})
  vim.api.nvim_exec_autocmds("TextChanged", {buffer = buf})
end
local function diagnostic(buf, col, last, message)
  assert(vim.wait(5000, function()
    local d = vim.diagnostic.get(buf)[1]
    return d and d.lnum == 0 and d.col == col and d.end_col == last and d.message == message
  end), vim.inspect(vim.diagnostic.get(buf)))
  local marks = vim.api.nvim_buf_get_extmarks(buf, -1, 0, -1, {type="highlight", details=true})
  assert(vim.iter(marks):any(function(mark)
    return mark[2] == 0 and mark[3] == col and mark[4].end_col == last and
        mark[4].hl_group == "DiagnosticUnderlineError"
  end), vim.inspect(marks))
end
-- First open a malformed file, then repair it only in memory.
local bad = 'fn name() -> text { "😀" wrong }'
vim.fn.writefile({bad}, dep)
local mod = open(dep)
diagnostic(mod, 27, 32, "expected '}', found 'wrong'")
edit(mod, 'fn name() -> text { "😀" }')
assert(vim.wait(5000, function() return #vim.diagnostic.get(mod) == 0 end))
edit(mod, 'fn label() -> text { "😀" }')
local main = open(entry)
local first = assert(vim.fn.readfile(entry)[1]:find("name()", 1, true)) - 1
diagnostic(main, first, first + 4, "module 'labels' has no such export 'name'")
edit(main, 'import "labels.sated" as labels; fn main() -> text { labels.label() }')
assert(vim.wait(5000, function() return #vim.diagnostic.get() == 0 end))
-- Confirm that the two unsaved edits together passed, and neither reached disk.
assert(vim.fn.readfile(dep)[1] == bad)
assert(vim.fn.readfile(entry)[1]:match("labels%.name"))
-- The hidden import is renamed only in memory. Discard it from the caller's
-- window, so there is no BufEnter or edit to trigger a coincidental recheck.
local saved = 'fn name() -> text { "saved" }'
vim.fn.writefile({saved}, dep)
edit(main, vim.fn.readfile(entry)[1])
diagnostic(main, first, first + 4, "module 'labels' has no such export 'name'")
local function discard_import()
  vim.cmd("bdelete! " .. mod)
  assert(vim.api.nvim_get_current_buf() == main)
  assert(vim.wait(5000, function() return #vim.diagnostic.get(main) == 0 end),
         "caller diagnostic persisted after discarding the imported buffer")
  assert(vim.fn.readfile(dep)[1] == saved)
end
discard_import()

-- The active caller also works as an implicit entry point.
vim.g.sated_entry = nil
mod = open(dep)
edit(mod, 'fn label() -> text { "renamed" }')
open(entry)
diagnostic(main, first, first + 4, "module 'labels' has no such export 'name'")
discard_import()
vim.fn.delete(dir, "rf")
print("open, UTF-8 byte underline, two unsaved edits, discard and clear: passed")
