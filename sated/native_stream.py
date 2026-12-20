"""Emit a standalone POSIX line-stream executable around the checked Sated functions."""
from .native import program_parts
from .native_values import c_symbol, ctype, print_value
from .runtime import CALL_BUDGET
from .syntax import MAX_TEXT_BYTES


def retain_text(ty, types):
    # Slices returned by Sated may refer to this input row or to the previous state.
    fields = [""] if ty == "text" else []
    if ty in types:
        fields = [".f_" + name for name, field in types[ty].fields.items() if field == "text"]
    if not fields:
        return ""
    code = [f"static char buffers[2][{len(fields)}][SATED_LINE_MAX];",
            "static unsigned bank;", "bank ^= 1;"]
    for index, field in enumerate(fields):
        val = "state" + field
        dest = f"buffers[bank][{index}]"
        code.extend([f"memcpy({dest}, {val}.ptr, {val}.size);", f"{val}.ptr = {dest};"])
    return "\n    ".join(code)


def emit_stream(functions, stream):
    initial = functions[stream.initial.text]
    step = functions[stream.step.text]
    state = initial.returns
    result = step.returns
    err_tag = list(functions.types[result].fields).index("err")
    adapter = f"""
#define SATED_LINE_MAX {MAX_TEXT_BYTES}
#define SATED_CALL_BUDGET {CALL_BUDGET}
typedef {ctype(state)} StreamState;

static int stream_fault(SatedContext ctx, unsigned row) {{
    fprintf(stderr, "row %u: %s:%d:%d: %s", row, ctx.file, ctx.line, ctx.column, ctx.message);
#ifdef SATED_WIDE_VALUES
    if (ctx.status == 5) fprintf(stderr, " (result=%s)", ctx.wide_result);
#endif
    if (ctx.status == 4) {{
        if (ctx.boolean) fprintf(stderr, " (result=%s)", ctx.result ? "true" : "false");
        else fprintf(stderr, " (result=%d)", ctx.result);
    }}
    fputc('\\n', stderr);
    return ctx.status == 3 ? 3 : 1;
}}

static int initialize(StreamState *out) {{
    SatedContext ctx = {{.remaining = SATED_CALL_BUDGET}};
    *out = sated_fn_{c_symbol(initial.name.text)}(&ctx);
    return ctx.status ? stream_fault(ctx, 0) : 0;
}}

static int apply_line(StreamState *out, SatedText line, unsigned row) {{
    SatedContext ctx = {{.remaining = SATED_CALL_BUDGET}};
    {ctype(result)} result = sated_fn_{c_symbol(step.name.text)}(&ctx, *out, line, (int)row);
    if (ctx.status) return stream_fault(ctx, row);
    if (result.tag == {err_tag}) {{
        {print_value(result, "result", "stderr")}
        fputc('\\n', stderr);
        return 1;
    }}
    StreamState state = result.data.f_ok;
    {retain_text(state, functions.types)}
    *out = state;
    return 0;
}}

static void write_summary(FILE *out, StreamState value) {{
    {print_value(state, "value", "out")}
    fputc('\\n', out);
}}
"""
    return "\n\n".join(["#define _POSIX_C_SOURCE 200809L", *program_parts(functions),
                        adapter, STREAM_MAIN]) + "\n"


STREAM_MAIN = r"""
#include <errno.h>
#include <signal.h>
#include <stdlib.h>
#include <sys/stat.h>
#include <unistd.h>

static int stream_message(const char *message) {
    fprintf(stderr, "%s\n", message);
    return 2;
}

static int input_problem(unsigned row, const char *code) {
    fprintf(stderr, "input: row %u: %s\n", row, code);
    return 2;
}

static int reduce_lines(FILE *input, StreamState *state) {
    char buf[SATED_LINE_MAX + 1]; /* one extra byte for CR immediately before LF */
    unsigned row = 0;
    int status = initialize(state);
    if (status) return status;
    for (;;) {
        int ch = fgetc(input);
        if (ch == EOF) break;
        if (++row > 65535) return input_problem(row, "too_many_rows");
        size_t n = 0;
        while (ch != EOF && ch != '\n') {
            if (n == sizeof buf) return input_problem(row, "line_too_long");
            buf[n++] = (char)ch;
            ch = fgetc(input);
        }
        if (ferror(input)) return stream_message("input: read failed");
        if (ch == '\n' && n && buf[n-1] == '\r') --n;
        if (n > SATED_LINE_MAX) return input_problem(row, "line_too_long");
        SatedText line = {buf, n};
        if (!sated_valid_utf8(line)) return input_problem(row, "invalid_utf8");
        status = apply_line(state, line, row);
        if (status) return status;
    }
    return ferror(input) ? stream_message("input: read failed") : 0;
}

static int publish_summary(const char *path, const struct stat *input, StreamState state) {
    if (!strcmp(path, "-")) {
        write_summary(stdout, state);
        if (fflush(stdout) || ferror(stdout)) return stream_message("output: write failed");
        return 0;
    }
    struct stat target;
    if (!lstat(path, &target)) {
        if (!S_ISREG(target.st_mode) ||
            (target.st_dev == input->st_dev && target.st_ino == input->st_ino))
            return stream_message("output: unsafe destination");
    } else if (errno != ENOENT) return stream_message("output: write failed");
    const char *slash = strrchr(path, '/');
    size_t prefix = slash ? (size_t)(slash - path + 1) : 0;
    const char pattern[] = ".sated-report-XXXXXX";
    char *tmp = malloc(prefix + sizeof pattern);
    if (!tmp) return stream_message("output: write failed");
    memcpy(tmp, path, prefix);
    memcpy(tmp + prefix, pattern, sizeof pattern);
    int fd = mkstemp(tmp), failed = 1;
    if (fd >= 0) {
        FILE *out = fdopen(fd, "wb");
        if (out) {
            write_summary(out, state);
            failed = ferror(out);
            if (fclose(out)) failed = 1;
            if (!failed && rename(tmp, path)) failed = 1;
        } else close(fd);
        if (failed) unlink(tmp);
    }
    free(tmp);
    return failed ? stream_message("output: write failed") : 0;
}

int main(int argc, char **argv) {
    const char *input = NULL, *output = "-", *usage = "usage: program [INPUT|-] [--output PATH|-]";
    int options = 1;
    for (int i = 1; i < argc; ++i) {
        if (options && !strcmp(argv[i], "--")) options = 0;
        else if (options && !strcmp(argv[i], "--output")) {
            if (++i >= argc) return stream_message(usage);
            output = argv[i];
        } else if (options && !strncmp(argv[i], "--output=", 9)) output = argv[i] + 9;
        else if (input || (options && argv[i][0] == '-' && argv[i][1])) return stream_message(usage);
        else input = argv[i];
    }
    signal(SIGPIPE, SIG_IGN);
    signal(SIGXFSZ, SIG_IGN);
    int from_stdin = !input || !strcmp(input, "-");
    FILE *in = from_stdin ? stdin : fopen(input, "rb");
    if (!in) return stream_message("input: cannot open file");
    struct stat metadata;
    StreamState state;
    int status;
    if (fstat(fileno(in), &metadata)) status = stream_message("input: read failed");
    else if (!from_stdin && S_ISDIR(metadata.st_mode)) status = stream_message("input: cannot open file");
    else status = reduce_lines(in, &state);
    if (!from_stdin && fclose(in) && !status) status = stream_message("input: read failed");
    return status ? status : publish_summary(output, &metadata, state);
}
"""
