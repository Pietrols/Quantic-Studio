"""Compare a study result with printed answers. Output names examples and errors, never a number of a book."""


def check(example, expected, read):
    """Every printed value within half of its last digit. The message gives the error in units of that half digit."""
    worst, missed = 0.0, []
    for item in expected:
        error = abs(read(item["path"]) - item["value"]) / item["half"]
        worst = max(worst, error)
        if error > 1 + 1e-6:
            missed.append(("/".join(item["path"]), round(error, 2)))
    assert not missed, f"{example}: {len(missed)} of {len(expected)} values miss, in half digits: {missed}"
    return worst


__all__ = ["check"]
