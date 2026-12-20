"""Pure-Python stand-in for the `editdistance` package used by CAMeL Tools.

The real package needs a C compiler on new Python versions (e.g. 3.13/3.14 on
Windows). CAMeL Tools only calls editdistance.eval() on short strings, so this
plain Levenshtein distance gives exactly the same results.
"""


def eval(a, b):  # noqa: A001 - same name as the original API
    if a == b:
        return 0
    if len(a) < len(b):
        a, b = b, a
    previous = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        current = [i]
        for j, cb in enumerate(b, 1):
            current.append(min(previous[j] + 1, current[j - 1] + 1, previous[j - 1] + (ca != cb)))
        previous = current
    return previous[-1]


distance = eval
