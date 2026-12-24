import random

from gold_rules import RECIPES, votes


def sample_session():
    rng = random.Random(7)
    price = 4300
    for _ in range(73):
        start = price
        price += rng.randint(-8, 8)
        yield {
            "open": start,
            "high": max(start, price) + rng.randint(0, 6),
            "low": min(start, price) - rng.randint(0, 6),
            "close": price,
        }


def test_strata_votes_in_training_rank_order():
    # Strata Rust reference, zero-based long and short indices. Every component
    # affects at least one result for this seed, including third-vote vetoes.
    reference = {
        1953: ([47, 61], [11, 13, 17, 18]),
        2034: ([61], [17, 18]),
        1443: (
            [61],
            [11, 17, 29, 30, 31, 32, 35, 36, *range(51, 60), *range(62, 70), 71],
        ),
        1944: ([47], [13, 17, 18, 30]),
        721: ([49, 50, 51, 52], [*range(12, 20), 31, 71]),
        1956: ([46, 47], [13, 17, 18]),
        1812: ([42, 45, 47, 61], [13, 30, 35, 54, 64, 67]),
        3363: ([], [17, 54]),
        1959: ([47], [13, 17, 18, 34]),
        1968: ([46, 47], [13, 17, 18]),
    }
    assert list(RECIPES) == list(reference)
    expected = [dict.fromkeys(reference, 0) for _ in range(73)]
    for recipe, (longs, shorts) in reference.items():
        for i in longs:
            expected[i][recipe] = 1
        for i in shorts:
            expected[i][recipe] = -1
    bars = list(sample_session())
    assert votes(bars) == expected
    for end in range(len(bars)):
        assert votes(bars[:end]) == expected[:end]


def test_flat_session_is_neutral():
    bar = dict.fromkeys(("open", "high", "low", "close"), 4300)
    assert votes([bar] * 73) == [dict.fromkeys(RECIPES, 0)] * 73
