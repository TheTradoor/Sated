"""Lower unsigned wide division to the word division available in sBPF v3."""

WIDE_DIVISION = """
#if SATED_SBPF_V2
static __attribute__((always_inline)) inline uint64_t sated_word_saturating_add(
        uint64_t value, uint64_t increment) {
    __asm__("add64 %0, %1\\n\\tjge %0, %1, +1\\n\\tmov64 %0, -1"
            : "+&r"(value) : "r"(increment));
    return value;
}

static __attribute__((always_inline)) inline uint64_t sated_word_saturating_sub(
        uint64_t value, uint64_t decrement) {
    __asm__("jge %0, %1, +1\\n\\tmov64 %0, %1\\n\\tsub64 %0, %1"
            : "+&r"(value) : "r"(decrement));
    return value;
}

static __attribute__((always_inline)) inline int sated_word_add_carry(
        uint64_t a, uint64_t b, uint64_t *result) {
    int overflow = __builtin_add_overflow(a, b, result);
    if (__builtin_constant_p(overflow)) return overflow;
    // An unsigned sum wraps below either addend exactly when it carries.
    // Keep that word comparison as a branch instead of materializing a Boolean.
    __asm__("" : "+r"(b));
    return *result < b;
}
#endif
static __attribute__((always_inline)) inline uint64_t sated_checked_word_product(
        uint64_t a, uint64_t b, int *status) {
    if (__builtin_constant_p(a)) {
        if (a && b > UINT64_MAX / a) *status = 1;
        return a * b;
    }
    if (__builtin_constant_p(b)) {
        if (b && a > UINT64_MAX / b) *status = 1;
        return a * b;
    }
    uint64_t value;
    // Preserve range and constant-factor checks LLVM can already simplify.
    int overflow = __builtin_mul_overflow(a, b, &value);
    if (__builtin_constant_p(overflow)) {
        if (overflow) *status = 1;
        return value;
    }
#if SATED_SBPF_V2
    // The unsigned product fits a word exactly when its high word is zero.
    uint64_t high = (uint64_t)(((SatedU128)a * b) >> 64);
    __asm__("" : "+r"(high));
    if (high) {
        *status = 1;
        return 0;
    }
#else
    uint64_t max = UINT64_MAX;
    // Prevent LLVM from replacing the division check with __multi3.
    __asm__("" : "+r"(max));
    if (a && b > max / a) {
        *status = 1;
        return 0;
    }
#endif
    return a * b;
}

// An exact u64-by-u64 product using native word multiplies. The middle
// columns carry into the high word; the ordinary word product supplies lo.
static __attribute__((always_inline)) inline SatedU128 sated_word_product_inline(uint64_t a, uint64_t b) {
#if SATED_SBPF_V2
    // v2 supplies both the low multiply and the unsigned high-half multiply.
    return (SatedU128)a * b;
#else
    uint64_t al = (uint32_t)a, bl = (uint32_t)b, ah = a >> 32, bh = b >> 32;
    uint64_t partial = al * bh + ((al * bl) >> 32);
    // Keep the native word operations visible to LLVM. When a fits 32 bits
    // the first carry supplies the entire high half.
    __asm__("" : "+r"(partial));
    uint64_t high = partial >> 32;
    if (ah) high = ah * bh + high + ((ah * bl + (uint32_t)partial) >> 32);
    return ((SatedU128)high << 64) | (a * b);
#endif
}

// Share the full product on dynamic-divisor paths. Inlining it at fixed
// scales lets LLVM keep the needed limbs in registers and fold constants.
static __attribute__((noinline)) SatedU128 sated_word_product(uint64_t a, uint64_t b) {
    return sated_word_product_inline(a, b);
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
static inline uint64_t sated_quotient_digit(
        uint64_t top, uint64_t next, uint64_t d, uint64_t dh
#if SATED_SBPF_V2
        , uint64_t dl, uint64_t *rest
#endif
        ) {
    uint64_t q = top / dh;
    uint64_t r;
    uint64_t digit_max = UINT32_MAX;
#if SATED_SBPF_V2
    // MOV32 immediate zero-extends. Materialize 2^32-1 in one instruction
    // at each test; hoisting the constant increases register pressure.
    __asm__ volatile ("mov32 %0, -1" : "=r"(digit_max));
#endif
    if (__builtin_expect(q > digit_max, 0)) {
        // top < d implies top's upper digit equals dh here. After clamping,
        // top - q*dh is low(top) + dh. If r >= base, even q*low(d) < r*base.
        q = UINT32_MAX;
        r = (uint32_t)top + dh;
        if (r > UINT32_MAX) {
#if SATED_SBPF_V2
            if (rest) *rest = (top << 32) + next - q*d;
#endif
            return q;
        }
    } else {
        r = sated_word_remainder(top, dh);
    }
    uint64_t trial = q *
#if SATED_SBPF_V2
        dl;
#else
        (uint32_t)d;
#endif
    uint64_t available = (r << 32) | next;
#if SATED_SBPF_V2
    // available - trial is the partial dividend minus the estimated q*d,
    // modulo one word. Each downward correction adds d to the remainder.
    uint64_t remainder = available - trial;
#endif
    // Both products fit because q was clamped. Their positive difference
    // is the excess of q*d over the dividend. Subtract ceil(excess / d).
    if (trial > available) {
        uint64_t excess = trial - available;
        --q;
#if SATED_SBPF_V2
        remainder = d - excess;
#endif
        if (excess > d) {
            uint64_t more = (excess - 1) / d;
            q -= more;
#if SATED_SBPF_V2
            // For positive excess the corrected remainder is d-1-(excess-1)%d.
            remainder = d - 1 - sated_word_remainder(excess - 1, d);
#endif
        }
    }
#if SATED_SBPF_V2
    if (rest) *rest = remainder;
#endif
    return q;
}

// Divide (hi:lo) by d, with 0 < d and hi < d. The quotient fits one word.
#if SATED_SBPF_V2
static __attribute__((noinline))
uint64_t sated_div_pair_prepared(
        uint64_t lo, uint64_t hi, uint64_t d, uint64_t dl) {
#else
#if SATED_SHARED_RATIOS
static __attribute__((always_inline)) inline
#else
static __attribute__((noinline))
#endif
uint64_t sated_div_pair(uint64_t lo, uint64_t hi, uint64_t d) {
#endif
    const uint64_t mask = UINT32_MAX;
    uint64_t dh = d >> 32;
#if SATED_SBPF_V2
    __asm__("" : "+r"(dh));
#endif
#if SATED_SBPF_V2
    if (dh < (UINT64_C(1) << 16)) {
        if (!dh) {
#else
    if (d < (UINT64_C(1) << 48)) {
        if (d <= mask) {
#endif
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
#if SATED_SBPF_V2
    uint64_t rest;
    uint64_t qh = sated_quotient_digit(hi, next, d, dh, dl, &rest);
    uint64_t ql = sated_quotient_digit(rest, lo & mask, d, dh, dl, 0);
#else
    uint64_t qh = sated_quotient_digit(hi, next, d, dh);
    // The high terms cancel. Unsigned wrap gives the exact two-word-digit remainder.
    uint64_t rest = (hi << 32) + next - qh * d;
    uint64_t ql = sated_quotient_digit(rest, lo & mask, d, dh);
#endif
    return (qh << 32) | ql;
}

#if SATED_SBPF_V2
static __attribute__((always_inline)) inline
uint64_t sated_div_pair(uint64_t lo, uint64_t hi, uint64_t d) {
    uint64_t dl = (uint32_t)d;
    // Expose the low divisor digit to callers so repeated ratios can share it.
    __asm__("" : "+r"(dl));
    return sated_div_pair_prepared(lo, hi, d, dl);
}
#endif

// With an invariant divisor, strip its factors of two. Bring down the
// remaining bits in chunks sized to keep every partial dividend in one word.
static __attribute__((always_inline)) inline uint64_t sated_div_scaled(
        SatedU128 n, uint64_t d, unsigned shift, unsigned width) {
    uint64_t odd = d >> shift;
    // hi < d, so the prefix above the low (shift + width) bits fits u64.
    uint64_t head = (uint64_t)(n >> (shift + width));
    uint64_t tail = (uint64_t)n >> shift;
    uint64_t q = head / odd;
    uint64_t r = sated_word_remainder(head, odd);
    // With up to 32 odd bits, append once. With 33..42, append twice:
    // each remainder has at most 42 bits and each appended digit at most 21.
    if (width > 32) {
        unsigned last = width / 2;
        unsigned first = width - last;
        uint64_t next = (r << first) | ((tail >> last) & ((UINT64_C(1) << first) - 1));
        q = (q << first) | (next / odd);
        r = sated_word_remainder(next, odd);
        width = last;
    }
    uint64_t rest = (r << width) | (tail & ((UINT64_C(1) << width) - 1));
    return (q << width) | (rest / odd);
}

#if SATED_SHARED_RATIOS
// Large dispatchers share the wide arithmetic to avoid duplicating division code.
#if SATED_SBPF_V2
static __attribute__((always_inline)) inline
#else
static __attribute__((noinline))
#endif
uint64_t sated_ratio_shared(
        uint64_t a, uint64_t b, uint64_t bias, uint64_t d, int *status) {
#if SATED_SBPF_V2
    // A word product plus a word bias always fits in two words.
    SatedU128 product = sated_word_product_inline(a, b);
    uint64_t lo = (uint64_t)product + bias;
    // The low addition carries exactly when its wrapped sum is below the bias.
    uint64_t hi = (uint64_t)(product >> 64) + (lo < bias);
    if (hi && hi < d) return sated_div_pair(lo, hi, d);
#else
    SatedU128 product = sated_word_product_inline(a, b);
    uint64_t hi = product >> 64, lo = (uint64_t)product;
    if (__builtin_expect(bias != 0, 0)) {
        lo += bias;
        if (lo < bias) ++hi;
    }
#endif
    if (hi >= d) {
        *status = 1;
        return 0;
    }
#if SATED_SBPF_V2
    // The wide case returned above, and hi >= d rejected a zero divisor.
    return lo / d;
#else
    return hi ? sated_div_pair(lo, hi, d) : lo / d;
#endif
}

#if SATED_SBPF_V2
static __attribute__((noinline)) uint64_t sated_wide_decimal(uint64_t a, uint64_t b, int *status) {
    return sated_ratio_shared(a, b, 0, UINT64_C(1000000000000000000), status);
}
static __attribute__((always_inline)) inline
#else
static __attribute__((noinline))
#endif
uint64_t sated_decimal_ratio(uint64_t a, uint64_t b, int *status) {
    const uint64_t radix = UINT64_C(1000000000), scale = radix * radix;
#if SATED_SBPF_V2
    // Below 2^60 each upper limb is below 1.16e9. The two cross terms,
    // their carry and the final quotient all fit u64.
    uint64_t top = (a | b) >> 60;
    // Test the shifted bits directly instead of materializing the wide threshold.
    __asm__("" : "+r"(top));
    if (top) return sated_wide_decimal(a, b, status);
#else
    if (a > scale || b > scale) return sated_ratio_shared(a, b, 0, scale, status);
#endif
    // Split both factors at radix. All products and the sum of cross terms fit u64.
    uint64_t ah = a / radix, al = sated_word_remainder(a, radix);
    uint64_t bh = b / radix, bl = sated_word_remainder(b, radix);
    return ah * bh + (ah * bl + bh * al + (al * bl) / radix) / radix;
}

static __attribute__((always_inline)) inline uint64_t sated_muldiv_word(
        uint64_t a, uint64_t b, uint64_t bias, uint64_t d, int *status) {
    if (__builtin_constant_p(d) && d && d < (UINT64_C(1) << 48)
            && (d <= UINT32_MAX || b < UINT64_MAX / d) && b <= d && bias < d) {
        // floor((a*b+bias)/d) <= a. The remainder product plus bias fits one word.
#if SATED_SBPF_V2
        // Keep the product in a full word. Narrowing it can introduce
        // redundant zero extensions on the v2 multiply/divide sequence.
        uint64_t product = sated_word_remainder(a, d) * b;
        __asm__("" : "+r"(product));
        return (a / d) * b + (product + bias) / d;
#else
        return (a / d) * b + ((a % d) * b + bias) / d;
#endif
    }
    if (__builtin_constant_p(d) && d == UINT64_C(1000000000000000000)
            && __builtin_constant_p(bias) && !bias) {
        if (__builtin_constant_p(a == b) && a == b) {
            const uint64_t radix = UINT64_C(1000000000);
            // (2^32 * radix)^2 / scale is exactly 2^64.
            if (a >= (UINT64_C(1) << 32) * radix) {
                *status = 1;
                return 0;
            }
            uint64_t high = a / radix, low = sated_word_remainder(a, radix);
            // high < 2^32 and low < radix, so the doubled cross term fits a word.
            return high * high + (2 * high * low + (low * low) / radix) / radix;
        }
#if SATED_SBPF_V2
        // The accumulator initially represents exactly one decimal unit.
        if (a == d) return b;
#endif
#if SATED_SBPF_V2
        // With zero bias and a nonzero fixed divisor, zero and identity
        // products have exact word results. Both operands were evaluated.
        if (__builtin_expect(!a || !b, 0)) return 0;
        if (a == d) return b;
        if (b == d) return a;
#endif
        return sated_decimal_ratio(a, b, status);
    }
    return sated_ratio_shared(a, b, bias, d, status);
}
#else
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
    SatedU128 product = __builtin_constant_p(d) ? sated_word_product_inline(a, b) : sated_word_product(a, b);
    SatedU128 n = product + bias;
    uint64_t hi = (uint64_t)(n >> 64), lo = (uint64_t)n;
    // A zero divisor or a quotient above UINT64_MAX must reject.
    if (hi >= d) {
        *status = 1;
        return 0;
    }
    if (__builtin_constant_p(d) && d) {
        if (!(d & (d - 1))) return (uint64_t)(n >> __builtin_ctzll(d));
        unsigned shift = __builtin_ctzll(d);
        unsigned width = 64 - __builtin_clzll(d >> shift);
        if (width <= 42 && hi) return sated_div_scaled(n, d, shift, width);
    }
    return hi ? sated_div_pair(lo, hi, d) : lo / d;
}

#endif

#if SATED_SBPF_V2
static __attribute__((always_inline)) inline uint64_t sated_small_share(
        uint64_t a, uint64_t b, uint64_t d, uint64_t unit) {
    uint64_t q = (b * unit) >> 24;
    // Here b <= d < 2^40. The underestimate is below b/2^24 + 1,
    // so the true residual fits in a word even if both products wrap.
    return q + (a*b - q*d)/d;
}

static __attribute__((always_inline)) inline uint64_t sated_wide_share(
        uint64_t a, uint64_t b, uint64_t d, uint64_t multiplier) {
    uint64_t q = ((SatedU128)b * multiplier) >> 64;
    // Truncating the shared multiplier loses less than one quotient unit.
    if (!(d >> 63)) return q + (a*b - q*d >= d);
    return q + ((SatedU128)(q+1)*d <= (SatedU128)a*b);
}

static __attribute__((always_inline)) inline uint64_t sated_proportions(
        uint64_t a, uint64_t b, uint64_t c, uint64_t d, uint64_t *second, int *status) {
    if (!d || a > d || c > d) {
        uint64_t first = sated_muldiv_word(a, b, 0, d, status);
        if (!*status) *second = sated_muldiv_word(a, c, 0, d, status);
        return first;
    }
    if (d < (UINT64_C(1) << 40)) {
        uint64_t unit = (a << 24) / d;
        *second = c ? sated_small_share(a, c, d, unit) : 0;
        uint64_t r = sated_word_remainder(b, d);
        return (b/d)*a + sated_small_share(a, r, d, unit);
    }
    if (a == d) {
        *second = c;
        return b;
    }
    uint64_t multiplier = sated_div_pair(0, a, d);
    uint64_t first = sated_wide_share(a, b, d, multiplier);
    *second = sated_wide_share(a, c, d, multiplier);
    return first;
}
#endif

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
    return ((SatedU128)upper << 64) | sated_div_pair(lo, hi, d);
}
"""
