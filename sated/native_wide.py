"""Wide unsigned values shared by the host and Solana C lowerings."""


def c_integer(n, ty):
    if ty == "u64":
        return f"UINT64_C({n})"
    if ty == "u128":
        hi, lo = divmod(n, 1 << 64)
        return f"(((SatedU128)UINT64_C({hi}) << 64) | UINT64_C({lo}))"
    return str(n)


def uses_wide(functions):
    def wide(node):
        return node.ty in ("u64", "u128") or any(wide(child) for child in node.children)

    if any(t in ("u64", "u128") for schema in functions.types.values() for t in schema.fields.values()):
        return True
    return any(fn.returns in ("u64", "u128") or any(t in ("u64", "u128") for _, t in fn.params)
               or any(wide(e) for e in (*fn.requires, *fn.ensures, *(e for _, e in fn.locals), fn.body))
               for fn in functions.values())


WIDE_SCALARS = """
#include <stdint.h>
__extension__ typedef unsigned __int128 SatedU128;
static inline uint64_t sated_div_u64(uint64_t a, uint64_t b) { return a / b; }
static inline uint64_t sated_rem_u64(uint64_t a, uint64_t b) { return a % b; }
static inline SatedU128 sated_rem_u128(SatedU128 a, SatedU128 b) { return a % b; }
"""

WIDE_TYPES = WIDE_SCALARS + """
static inline SatedU128 sated_div_u128(SatedU128 a, SatedU128 b) { return a / b; }
"""

WIDE_IO = """
static inline int sated_wide_arg(const char *s, SatedU128 max, SatedU128 *out) {
    if (!*s || (s[0] == '0' && s[1])) return 0;
    SatedU128 n = 0;
    for (; *s; ++s) {
        if (*s < '0' || *s > '9') return 0;
        unsigned digit = (unsigned)(*s - '0');
        if (n > (max - digit) / 10) return 0;
        n = n * 10 + digit;
    }
    *out = n;
    return 1;
}
static inline void sated_save_wide(SatedContext *ctx, SatedU128 v) {
    char *end = ctx->wide_result + sizeof ctx->wide_result;
    char *p = end;
    *--p = 0;
    do { *--p = (char)('0' + v % 10); v /= 10; } while (v);
    memmove(ctx->wide_result, p, (size_t)(end - p));
}
static inline void sated_print_wide(FILE *out, SatedU128 v) {
    char digits[40];
    unsigned i = sizeof digits;
    do { digits[--i] = (char)('0' + v % 10); v /= 10; } while (v);
    fwrite(digits + i, 1, sizeof digits - i, out);
}
"""
