-- Companion replay for the Neovim edit-and-fix comparison.
local dir = vim.fn.tempname()
vim.fn.mkdir(dir)
local path = dir .. "/labels.cpp"
local bad = 'const char *name() { return "😀" wrong; }'
vim.fn.writefile({bad}, path)
vim.cmd.edit(vim.fn.fnameescape(path))
local buf = vim.api.nvim_get_current_buf()
local client = assert(vim.lsp.start({name = "clangd", cmd = {"clangd"}, root_dir = dir}))
assert(vim.wait(10000, function() return #vim.diagnostic.get(buf) > 0 end))
for _, d in ipairs(vim.diagnostic.get(buf)) do
  print(vim.json.encode({line = d.lnum, first_byte = d.col, end_byte = d.end_col, message = d.message}))
end
vim.api.nvim_buf_set_lines(buf, 0, -1, false, {(bad:gsub(" wrong", ""))})
assert(vim.wait(10000, function() return #vim.diagnostic.get(buf) == 0 end))
assert(vim.fn.readfile(path)[1] == bad)
vim.lsp.stop_client(client)
vim.fn.delete(dir, "rf")
print("clangd: cleared after unsaved fix")
