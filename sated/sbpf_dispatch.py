"""Recognize bounded dispatch over a single unsigned ABI word."""

from functools import cache
from .runtime import CALL_BUDGET


def fits_call_budget(functions, entry):
    """Upper bound all charged calls and fold steps, including contracts and arguments."""
    cap = CALL_BUDGET + 1

    @cache
    def function_cost(name):
        fn = functions[name]
        nodes = (*fn.requires, *(e for _, e in fn.locals), fn.body, *fn.ensures)
        return min(cap, 1 + sum(cost(node) for node in nodes))

    def cost(node):
        if node.kind == "if":
            test, yes, no = node.children
            return min(cap, cost(test) + max(cost(yes), cost(no)))
        if node.kind == "fold":
            count, initial, step = node.children
            if count.kind != "literal":
                return cap
            n = int(count.at.text.partition("u")[0])
            return min(cap, cost(count) + cost(initial) + n * (1 + cost(step)))
        callee = function_cost(node.at.text) if node.kind == "call" else 0
        return min(cap, callee + sum(cost(child) for child in node.children))

    return function_cost(entry.name.text) <= CALL_BUDGET


def small_arm(fn, limit=80):
    """Inline short arm bodies into the cold dispatcher to share its return path."""
    nodes = [*fn.requires, *(expr for _, expr in fn.locals), fn.body, *fn.ensures]
    while nodes and limit:
        nodes.extend(nodes.pop().children)
        limit -= 1
    return limit > 0


def compared_word(test, word_at):
    if test.kind != "binary" or test.at.text not in ("==", "<", "<=", ">", ">="):
        return None
    lhs, rhs = test.children
    if rhs.kind != "literal" or rhs.ty != "u64":
        return None
    if lhs.kind == "name":
        key = (lhs.at.text, None)
    elif lhs.kind == "field" and lhs.children[0].kind == "name":
        key = (lhs.children[0].at.text, lhs.at.text)
    else:
        return None
    if key in word_at:
        return word_at[key], test.at.text, int(rhs.at.text.partition("u")[0])
    return None


def bounded_arms(entry, word_at):
    import operator
    if entry.locals or len(entry.requires) != 1 or entry.body.kind != "if":
        return None
    clause = entry.requires[0]
    if clause.kind != "binary" or clause.at.text != "&&":
        return None
    bounds = [compared_word(term, word_at) for term in clause.children]
    leading = compared_word(entry.body.children[0], word_at)
    if not leading or leading[1] != "==" or not all(bounds):
        return None
    word, _, hot = leading
    (lower_word, lower_op, low), (upper_word, upper_op, high) = bounds
    if ((lower_word, lower_op, upper_word, upper_op) != (word, ">=", word, "<=")
            or not low <= hot <= high or not 4 <= high - low < 64):
        return None
    predicates = {"==": operator.eq, "<": operator.lt, "<=": operator.le,
                  ">": operator.gt, ">=": operator.ge}
    arms = {}
    for tag in range(low, high + 1):
        node = entry.body
        while node.kind == "if":
            test, yes, no = node.children
            cmp = compared_word(test, word_at)
            if not cmp or cmp[0] != word:
                return None
            node = yes if predicates[cmp[1]](tag, cmp[2]) else no
        if node.kind != "call":
            return None
        arms[tag] = node
    return word, hot, arms


def balanced_cases(word, cases, hot, low=0, high=(1 << 64) - 1, leaf_tag=None,
                   root_pivot=None, subtree_tags=()):
    """Emit equality guards only where a preceding comparison leaves a second possible tag."""
    if len(cases) == 1:
        tag, name = cases[0]
        # The caller has already dispatched the hot tag. Values outside the
        # entry's declared bounds still require an explicit rejection here.
        only = low == high == tag or (high == low + 1 and {low, high} == {tag, hot})
        guard = "" if only else f"if ({word} != UINT64_C({tag})) return sated_reject(); "
        return f"{guard}return {name}(buf);"
    if leaf_tag is not None and len(cases) <= 4:
        for index, (tag, name) in enumerate(cases):
            if tag == leaf_tag:
                rest = cases[:index] + cases[index + 1:]
                return (f"if ({word} == UINT64_C({tag})) return {name}(buf); "
                        + balanced_cases(word, rest, hot, low, high,
                                         subtree_tags=subtree_tags))
    if subtree_tags and len(cases) <= 4:
        for preferred in subtree_tags:
            for index, (tag, name) in enumerate(cases):
                if tag == preferred:
                    rest = cases[:index] + cases[index + 1:]
                    remaining = tuple(item for item in subtree_tags if item != tag)
                    return (f"if ({word} == UINT64_C({tag})) return {name}(buf); "
                            + balanced_cases(word, rest, hot, low, high,
                                             leaf_tag=leaf_tag, subtree_tags=remaining))
    middle = len(cases) // 2
    if root_pivot is not None:
        # Split the original tag range before balancing its remaining leaves.
        cut = sum(tag <= root_pivot for tag, _ in cases)
        if 0 < cut < len(cases):
            middle = cut
    pivot = cases[middle - 1][0]

    left = balanced_cases(word, cases[:middle], hot, low, pivot, leaf_tag,
                          subtree_tags=subtree_tags)
    right = balanced_cases(word, cases[middle:], hot, pivot + 1, high, leaf_tag,
                           subtree_tags=subtree_tags)
    return f"if ({word} <= UINT64_C({pivot})) {{ {left} }} else {{ {right} }}"
