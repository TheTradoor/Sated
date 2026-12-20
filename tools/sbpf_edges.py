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
