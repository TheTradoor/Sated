"""C99 value types, UTF-8 boundaries, and JSON output for named aggregates."""
from .syntax import MAX_INTEGER, element_type


def c_symbol(name):
    """A leading digit after the C prefix cannot collide with any Sated identifier."""
    path, separator, member = name.rpartition("::")
    return "0" + path.encode("utf-8").hex() + "_" + member if separator else name


def c_string(value):
    return '"' + "".join(f"\\{b:03o}" for b in value.encode("utf-8")) + '"'


def ctype(ty):
    if ty == "text":
        return "SatedText"
    if element_type(ty):
        return "SatedList"
    if ty == "u64":
        return "uint64_t"
    if ty == "u128":
        return "SatedU128"
    if ty in MAX_INTEGER or ty == "bool":
        return "int"
    return "SatedUser_" + c_symbol(ty)


def equal(ty, a, b):
    if ty == "text":
        return f"sated_text_equal({a}, {b})"
    if element_type(ty):
        return f"sated_equal(&{a}, &{b})"
    if ty in MAX_INTEGER or ty == "bool":
        return f"({a} == {b})"
    return f"sated_equal_{c_symbol(ty)}({a}, {b})"


def print_value(ty, value, out="stdout"):
    if ty == "text":
        return f"sated_print_text({out}, {value});"
    if ty == "bool":
        return f'fputs({value} ? "true" : "false", {out});'
    if ty in ("u64", "u128"):
        return f"sated_print_wide({out}, {value});"
    if ty in MAX_INTEGER:
        return f'fprintf({out}, "%d", {value});'
    return f"sated_print_{c_symbol(ty)}({out}, {value});"


def declarations(types, *, printing=True):
    lines = []
    for name, schema in types.items():
        typ = ctype(name)
        fields = schema.fields
        variant = schema.kind == "variant"
        members = " ".join(f"{ctype(ty)} f_{key};" for key, ty in fields.items())
        layout = f"int tag; union {{ {members} }} data;" if variant else members
        lines.append(f"typedef struct {{ {layout} }} {typ};")
        lines.append(f"static inline int sated_equal_{c_symbol(name)}({typ} a, {typ} b) {{")
        if variant:
            lines.append("    if (a.tag != b.tag) return 0;")
            for i, (key, ty) in enumerate(fields.items()):
                test = equal(ty, f"a.data.f_{key}", f"b.data.f_{key}")
                lines.append(f"    if (a.tag == {i}) return {test};")
            lines.append("    return 0;")
        else:
            tests = [equal(ty, f"a.f_{k}", f"b.f_{k}") for k, ty in fields.items()]
            lines.append("    return " + " && ".join(tests) + ";")
        lines.append("}")
        if not printing:
            continue
        lines.append(f"static inline void sated_print_{c_symbol(name)}(FILE *out, {typ} a) {{")
        lines.append("    fputc('{', out);")
        for i, (key, ty) in enumerate(fields.items()):
            if variant:
                lines.append(f"    if (a.tag == {i}) {{")
            comma = "," if i and not variant else ""
            lines.append(f'    fputs("{comma}\\"{key}\\":", out);')
            lines.append("    " + print_value(ty, f"a.{'data.' if variant else ''}f_{key}", 'out'))
            if variant:
                lines.append("    }")
        lines += ["    fputc('}', out);", "}"]
    return "\n".join(lines)


TEXT_RUNTIME = r"""
/* Text borrows from argv or a static literal. Slices keep that same lifetime. */
typedef struct { const char *ptr; size_t size; } SatedText;

static inline int sated_valid_utf8(SatedText t) {
    const unsigned char *p = (const unsigned char *)t.ptr;
    for (size_t i = 0; i < t.size;) {
        unsigned c = p[i++];
        if (c <= 0x7f) continue;
        if (c < 0xc2 || c > 0xf4) return 0;
        size_t extra = c < 0xe0 ? 1 : (c < 0xf0 ? 2 : 3);
        if (extra > t.size - i) return 0;
        unsigned first = p[i];
        if ((c == 0xe0 && first < 0xa0) || (c == 0xed && first >= 0xa0) ||
            (c == 0xf0 && first < 0x90) || (c == 0xf4 && first >= 0x90)) return 0;
        for (size_t n = 0; n < extra; ++n)
            if ((p[i++] & 0xc0) != 0x80) return 0;
    }
    return 1;
}

static inline int sated_scalars(SatedText t) {
    int count = 0;
    for (size_t i = 0; i < t.size; ++i)
        if (((unsigned char)t.ptr[i] & 0xc0) != 0x80) ++count;
    return count;
}

static inline int sated_text_equal(SatedText a, SatedText b) {
    return a.size == b.size && !memcmp(a.ptr, b.ptr, a.size);
}

static inline size_t sated_find(SatedText t, SatedText delimiter) {
    for (size_t i = 0; i < t.size && delimiter.size <= t.size-i; ++i)
        if (!memcmp(t.ptr+i, delimiter.ptr, delimiter.size)) return i;
    return t.size;
}

static inline SatedText sated_after(SatedText t, size_t pos, size_t separator) {
    size_t start = pos == t.size ? pos : pos + separator;
    return (SatedText){t.ptr + start, t.size - start};
}

static inline void sated_print_text(FILE *out, SatedText t) {
    fputc('"', out);
    for (size_t i = 0; i < t.size; ++i) {
        unsigned c = (unsigned char)t.ptr[i];
        switch (c) {
        case '"': fputs("\\\"", out); break;
        case '\\': fputs("\\\\", out); break;
        case '\b': fputs("\\b", out); break;
        case '\f': fputs("\\f", out); break;
        case '\n': fputs("\\n", out); break;
        case '\r': fputs("\\r", out); break;
        case '\t': fputs("\\t", out); break;
        default:
            if (c < 32) fprintf(out, "\\u%04x", c);
            else fputc((int)c, out);
        }
    }
    fputc('"', out);
}
"""
