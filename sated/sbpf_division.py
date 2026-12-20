"""Lower unsigned wide division to the word division available in sBPF v3."""

WIDE_DIVISION = """
// One base-2^32 quotient digit. With a normalized divisor the estimate is at
// most two too large. Once r >= base, the trial remainder already fits.
static inline uint64_t sated_quotient_digit(uint64_t top, uint64_t next,
                                            uint64_t dh, uint64_t dl) {
    const uint64_t base = UINT64_C(1) << 32;
    uint64_t q = top / dh;
    uint64_t r = top - q * dh;
    while (q >= base || q * dl > (r << 32) + next) {
        --q;
        r += dh;
        if (r >= base) break;
    }
    return q;
}

// Divide (hi:lo) by d, with 0 < d and hi < d. The quotient fits one word.
static __attribute__((noinline)) uint64_t sated_div_pair(uint64_t hi, uint64_t lo, uint64_t d) {
    const uint64_t mask = UINT32_MAX;
    if (d <= mask) {
        uint64_t top = (hi << 32) | (lo >> 32);
        uint64_t q = top / d;
        uint64_t rest = ((top - q * d) << 32) | (lo & mask);
        return (q << 32) | (rest / d);
    }
    if (!(d >> 63)) {
        // The high 32 bits are nonzero. Five word tests normalize the divisor
        // without the software population count emitted for clz on this target.
        unsigned shift = 0;
        #pragma clang loop unroll(full)
        for (unsigned step = 16; step; step >>= 1) {
            if (!(d >> (64 - step))) {
                d <<= step;
                shift += step;
            }
        }
        hi = (hi << shift) | (lo >> (64 - shift));
        lo <<= shift;
    }
    uint64_t dh = d >> 32, dl = d & mask, next = lo >> 32;
    uint64_t qh = sated_quotient_digit(hi, next, dh, dl);
    // The high terms cancel. Unsigned wrap gives the exact two-word-digit remainder.
    uint64_t rest = (hi << 32) + next - qh * d;
    uint64_t ql = sated_quotient_digit(rest, lo & mask, dh, dl);
    return (qh << 32) | ql;
}

static __attribute__((always_inline)) inline SatedU128 sated_div_u128(SatedU128 a, SatedU128 b) {
    // The caller has already checked b != 0. Keep the general wide-divisor path.
    if (b >> 64) return a / b;
    uint64_t d = (uint64_t)b, hi = (uint64_t)(a >> 64), lo = (uint64_t)a;
    if (!hi) return lo / d;
    uint64_t upper = 0;
    if (hi >= d) {
        upper = hi / d;
        hi -= upper * d;
    }
    return ((SatedU128)upper << 64) | sated_div_pair(hi, lo, d);
}
"""
