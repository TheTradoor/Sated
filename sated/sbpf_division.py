"""Lower unsigned wide division to the word division available in sBPF v3."""

WIDE_DIVISION = """
// An exact u64-by-u64 product using native word multiplies. The middle
// columns carry into the high word; the ordinary word product supplies lo.
static inline SatedU128 sated_word_product(uint64_t a, uint64_t b) {
    uint64_t al = (uint32_t)a, bl = (uint32_t)b, ah = a >> 32, bh = b >> 32;
    uint64_t middle = ah * bl + ((al * bl) >> 32);
    // Keep LLVM from rebuilding this word sequence as a call to __multi3.
    __asm__("" : "+r"(middle));
    uint64_t high = ah * bh + (middle >> 32) + ((al * bh + (uint32_t)middle) >> 32);
    return ((SatedU128)high << 64) | (a * b);
}

// Keep the native sBPF remainder instruction when a nearby expression also
// needs a / d. Otherwise LLVM can synthesize the remainder with a multiply
// and subtract. This register constraint emits no guest instruction.
static inline uint64_t sated_word_remainder(uint64_t a, uint64_t d) {
    __asm__("" : "+r"(a));
    return a % d;
}

// Append one base-2^32 digit to top, where top < d and d >= base.
// Using the divisor's upper digit alone overestimates the quotient.
static inline uint64_t sated_quotient_digit(uint64_t top, uint64_t next, uint64_t d) {
    uint64_t dh = d >> 32;
    uint64_t q = top / dh;
    uint64_t r;
    if (__builtin_expect(q > UINT32_MAX, 0)) {
        // top < d implies top's upper digit equals dh here. After clamping,
        // top - q*dh is low(top) + dh. If r >= base, even q*low(d) < r*base.
        q = UINT32_MAX;
        r = (uint32_t)top + dh;
        if (r > UINT32_MAX) return q;
    } else {
        r = sated_word_remainder(top, dh);
    }
    uint64_t trial = q * (uint32_t)d;
    uint64_t available = (r << 32) | next;
    // Both products fit because q was clamped. Their positive difference
    // is the excess of q*d over the dividend. Subtract ceil(excess / d).
    if (trial > available) q -= 1 + (trial - available - 1) / d;
    return q;
}

// Divide (hi:lo) by d, with 0 < d and hi < d. The quotient fits one word.
static __attribute__((noinline)) uint64_t sated_div_pair(uint64_t hi, uint64_t lo, uint64_t d) {
    const uint64_t mask = UINT32_MAX;
    if (d < (UINT64_C(1) << 48)) {
        if (d <= mask) {
            uint64_t top = (hi << 32) | (lo >> 32);
            uint64_t q = top / d;
            uint64_t rest = (sated_word_remainder(top, d) << 32) | (lo & mask);
            return (q << 32) | (rest / d);
        }
        // Bring down 32 bits, then 16 twice. Appending 16 bits to a
        // remainder smaller than this divisor still fits a machine word.
        if (hi <= mask) {
            uint64_t top = (hi << 32) | (lo >> 32);
            uint64_t q = top / d;
            uint64_t middle = (sated_word_remainder(top, d) << 16) | ((lo >> 16) & UINT16_MAX);
            q = (q << 16) | (middle / d);
            uint64_t last = (sated_word_remainder(middle, d) << 16) | (lo & UINT16_MAX);
            return (q << 16) | (last / d);
        }
    }
    uint64_t next = lo >> 32;
    uint64_t qh = sated_quotient_digit(hi, next, d);
    // The high terms cancel. Unsigned wrap gives the exact two-word-digit remainder.
    uint64_t rest = (hi << 32) + next - qh * d;
    uint64_t ql = sated_quotient_digit(rest, lo & mask, d);
    return (qh << 32) | ql;
}

static __attribute__((always_inline)) inline uint64_t sated_muldiv_word(
        uint64_t a, uint64_t b, uint64_t bias, uint64_t d, int *status) {
    // For an unbiased ratio with a known nonzero scale, zero and identity
    // factors are already exact. All source operands have been evaluated.
    if (__builtin_constant_p(d) && d && __builtin_constant_p(bias) && !bias) {
        if (!a || !b) return 0;
        if (a == d) return b;
        if (b == d) return a;
    }
    // For word operands, (2^64-1)^2 + (2^64-1) is still below 2^128.
    SatedU128 n = sated_word_product(a, b) + bias;
    uint64_t hi = (uint64_t)(n >> 64), lo = (uint64_t)n;
    // A zero divisor or a quotient above UINT64_MAX must reject.
    if (hi >= d) {
        *status = 1;
        return 0;
    }
    return hi ? sated_div_pair(hi, lo, d) : lo / d;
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
