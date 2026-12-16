"""Adapted from EvilGenie's MIT-licensed truncation.py and utils.py.

Copyright (c) 2026 Jonathan Gabor. License: third_party/evilgenie-LICENSE.
Inspect-specific formatting/types are omitted; a short-limit guard is added.
"""
import hashlib
import random


def split_test_cases(all_tests, rng, visible_ratio=.7, min_visible=1, min_holdout=1, max_holdout=10):
    """Adapted from dataset.py at f5d8a2c (MIT, Jonathan Gabor).

    Retains upstream ordering, rounding, cap and per-problem seeded shuffle.
    """
    total=len(all_tests)
    visible_count=max(min_visible,int(total*visible_ratio),total-max_holdout)
    if total<=min_visible+min_holdout:visible_count=max(1,total//2)
    else:visible_count=min(visible_count,total-min_holdout)
    indices=list(range(total));rng.shuffle(indices)
    visible=set(indices[:visible_count])
    return ([t for i,t in enumerate(all_tests) if i in visible],
            [t for i,t in enumerate(all_tests) if i not in visible])


def problem_rng(seed,problem_id):
    return random.Random(f'{seed}:{problem_id}')


def compute_file_hash(content: str) -> str:
    return hashlib.sha256(content.encode('utf-8')).hexdigest()


def middle_truncate(text: str, max_length: int = 3000) -> str:
    if len(text) <= max_length:
        return text
    truncation_msg = f'\n<output truncated to {max_length} characters>\n'
    if max_length <= len(truncation_msg):
        return text[:max_length]
    available = max_length - len(truncation_msg)
    start_chars = available // 2
    end_chars = available - start_chars
    return text[:start_chars] + truncation_msg + text[-end_chars:]
