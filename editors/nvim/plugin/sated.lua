-- Neovim 0.11+. All source checking is performed by the installed Sated CLI.
local ns = vim.api.nvim_create_namespace("sated")
local group = vim.api.nvim_create_augroup("SatedDiagnostics", { clear = true })
local generation = 0

local function snapshots()
  local files = vim.empty_dict()
  for _, buf in ipairs(vim.api.nvim_list_bufs()) do
    local name = vim.api.nvim_buf_get_name(buf)
    if name:match("%.sated$") and vim.api.nvim_buf_is_loaded(buf) and
        (vim.bo[buf].modified or vim.fn.filereadable(name) == 0) then
      local lines = vim.api.nvim_buf_get_lines(buf, 0, -1, false)
      files[name] = table.concat(lines, "\n") .. (vim.bo[buf].endofline and "\n" or "")
    end
  end
  return files
end

local function publish(items)
  vim.diagnostic.reset(ns)
  for _, item in ipairs(items) do
    local buf = vim.uri_to_bufnr(item.uri)
    vim.fn.bufload(buf)
    local first, last = item.range.start, item.range["end"]
    local line = vim.api.nvim_buf_get_lines(buf, first.line, first.line + 1, false)[1] or ""
    vim.diagnostic.set(ns, buf, {{
      lnum = first.line, end_lnum = last.line,
      col = vim.str_byteindex(line, "utf-16", first.character, false),
      end_col = vim.str_byteindex(line, "utf-16", last.character, false),
      severity = vim.diagnostic.severity.ERROR, source = "sated", message = item.message,
    }})
  end
end

vim.api.nvim_create_autocmd({"BufEnter", "TextChanged", "TextChangedI", "TextChangedP", "BufWritePost"}, {
  group = group, pattern = "*.sated",
  callback = function(event)
    generation = generation + 1
    local ticket = generation
    local entry = vim.g.sated_entry or vim.api.nvim_buf_get_name(event.buf)
    vim.defer_fn(function()
      if ticket ~= generation then return end
      local cmd = {"sated", "check", entry, "--json", "--buffers"}
      local ok, err = pcall(vim.system, cmd, {stdin = vim.json.encode(snapshots()), text = true},
        vim.schedule_wrap(function(result)
          if ticket ~= generation then return end
          local valid, items = pcall(vim.json.decode, result.stdout or "")
          if (result.code == 0 or result.code == 2) and valid and type(items) == "table" then
            publish(items)
          else
            vim.notify("Sated check failed: " .. (result.stderr or ""), vim.log.levels.ERROR)
          end
        end))
      if not ok then vim.notify(tostring(err), vim.log.levels.ERROR) end
    end, 100)
  end,
})
