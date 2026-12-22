"""Generate independent oracle successes and failures, including both vault balances."""
import random
import sys
from pathlib import Path


def cases(candidate, oracle):
    rng = random.Random(420054)
    top = 2**64 - 1
    for op in (0, 15, top):
        yield (op, *([0] * 9))
    # Claims at both refund endpoints and around the bounded ratio cutover.
    for raised in (1, (1 << 40) - 1, 1 << 40, (1 << 40) + 1, top):
        for used in sorted({0, raised - 1, raised}):
            yield (2, raised, raised, used, top, 0, 0, 0, 0, 0)
    # The two fractional products share paid. Exercise limb carries, the
    # 42-bit denominator cutoff and a maximal payout multiplier.
    for raised in ((1 << 42) - 1, 1 << 42, (1 << 42) + 1):
        for paid in ((1 << 21) - 1, 1 << 21, raised - 1):
            yield (2, paid, raised, 1, top, 0, 0, 0, 0, 0)
    for paid, raised, used in ((0, 0, 0), (2, 1, 1), (1, 1, 2)):
        yield (2, paid, raised, used, top, 0, 0, 0, 0, 0)
    # Compute-budget modes, including saturation and both independent u32 guards.
    max32 = (1 << 32) - 1
    for mode in (0, 1):
        for units, loaded in ((max32, max32), (max32 + 1, max32), (max32, max32 + 1)):
            yield (12, mode, units, loaded, 32768, top, 1, 0, 0, 0)
        for price in (13176245766935, 13176245766936, top - 5000, top - 4999):
            yield (12, mode, 1400000, 1, 262144, price, 1, 0, 0, 0)
    for balance in (0, 1, top):
        v = [10, balance, 0, 0, 0, balance, 0, 0, 0, top]
        yield tuple(v)
        for term in (2, 3, 4, 6, 7, 8):
            w = v.copy()
            w[term] = balance
            yield tuple(w)
            if balance < top:
                w[term] += 1
                yield tuple(w)
    # Individual liabilities fit but their sum can exhaust a balance or
    # exceed one word. Exercise both balances and the equality boundary.
    for liabilities in ((7, 2, 3, 2), (7, 2, 3, 3), (7, 3, 5, 0),
                        (top, top - 2, 1, 1), (top, top - 2, 2, 1),
                        (top, top, top, top)):
        funded = (9, 1, 2, 3)
        yield (10, *liabilities, *funded, 0)
        yield (10, *funded, *liabilities, 0)
    # Rent uses two lengths, one rate and a multiplier of one or two. Compare
    # both sides of the exemption boundary and reject each invalid field.
    max_len, max_rate = 10_485_760, (1 << 32) - 1
    for factor in (1, 2):
        for old_len, new_len in [(0, 0), (max_len, max_len), (0, max_len), (max_len, 0)]:
            for rate in (0, max_rate):
                old = (128 + old_len) * rate * factor
                fresh = (128 + new_len) * rate * factor
                for old_balance, new_balance in [(old, fresh), (max(0, old - 1), max(0, fresh - 1)),
                                                 (top, 0), (0, top)]:
                    yield (11, old_balance, old_len, new_balance, new_len, rate, factor, 0, 0, 0)
    for index, value in [(2, max_len + 1), (4, max_len + 1), (5, max_rate + 1), (6, 0), (6, 3), (6, top)]:
        row = [11, 0, max_len, 0, max_len, max_rate, 2, 0, 0, 0]
        row[index] = value
        yield tuple(row)
    # Opcode 5: exercise narrowing on each side before min, even when the
    # other side would limit the quote. A zero reserve skips only that side.
    for a, b, ra, rb, supply, minimum in (
        (top, top, top, top, top, top),
        (1 << 63, 1, 1, 1, 2, 0),
        (1, 1 << 63, 1, 1, 2, 0),
        (top, 0, 1, 0, 1, top),
        (0, top, 0, 1, 1, top),
        (6, 5, 4, 3, 7, 10),
        (6, 5, 4, 3, 7, 11),
        (1, 1, 0, 0, 1, 0),
        (1, 1, 1, 1, 0, 0),
    ):
        yield (5, a, b, ra, rb, supply, minimum, 0, 0, 0)
    # Flat factors, zero factors and adjacent exponents exercise floor rounding
    # and the final change of state before the power fold becomes stationary.
    for reduction in (0, 1, 9999, 10000):
        for exponent in (0, 1, 2, 3, 255, 256, 32768, 65535):
            yield (8, 2, 890000000, exponent, 1, reduction, 0, exponent, 16777215, 16777215)
    yield (8, 2, 890000000, 65536, 1, 0, 0, 0, 0, 0)
    yield (8, 2, 890000000, 65535, 1, 10001, 0, 0, 0, 0)
    for op in range(1, 15):
        # Mutate one word of an application-shaped draw. Cover both outcomes per operation.
        seen = set()
        counts = [0, 0]
        while min(counts) < 64:
            row = list(candidate(op, rng))
            row[rng.randrange(1, 10)] = rng.choice([0, 1, top, rng.getrandbits(64)])
            row = tuple(row)
            ok = oracle(row)[0]
            if counts[ok] < 64 and row not in seen:
                counts[ok] += 1
                seen.add(row)
                yield row


if __name__ == "__main__":
    sys.path.insert(0, str(Path(sys.argv[1]).resolve() / "vectors"))
    from generate import candidate
    from oracle import oracle

    for words in cases(candidate, oracle):
        print(*words, *oracle(words), sep=",")
