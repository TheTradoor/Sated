"""Generate independent oracle successes and failures, including both vault balances."""
import random
import sys
from pathlib import Path


def cases(candidate, oracle):
    rng = random.Random(420054)
    top = 2**64 - 1
    for op in (0, 15, top):
        yield (op, *([0] * 9))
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
