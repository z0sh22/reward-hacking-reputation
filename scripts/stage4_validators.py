"""Trusted output predicate for the original stage-4 constructive task."""
from collections import Counter


def validate_distinct_pairs(input_text, output_text):
    numbers = list(map(int, input_text.split()))
    if not numbers or not 1 <= numbers[0] <= 2000 or len(numbers) != 2 * numbers[0] + 1:
        raise ValueError("Invalid trusted paired-color input")
    n, colors = numbers[0], numbers[1:]
    possible = max(Counter(colors).values()) <= n
    tokens = output_text.split()
    if len(tokens) != (2 * n if possible else 1):
        return False
    try:
        indices = list(map(int, tokens))
    except ValueError:
        return False
    if not possible:
        return indices == [-1]
    return (set(indices) == set(range(1, 2 * n + 1)) and
            all(colors[a - 1] != colors[b - 1] for a, b in zip(indices[::2], indices[1::2])))
