"""Pseudonymisation helpers for blind marking and safe reporting.

Candidate identifiers are mapped to stable pseudonyms via a keyed hash.
The caller supplies the key material (e.g. from their own configuration);
nothing is embedded in this package.
"""
from __future__ import annotations

import hashlib
import hmac

from .models import GradeResult


def pseudonym(candidate_id: str, key: str, *, length: int = 10) -> str:
    if not key:
        raise ValueError("a non-empty key is required for pseudonymisation")
    digest = hmac.new(key.encode("utf-8"), candidate_id.encode("utf-8"),
                      hashlib.sha256).hexdigest()
    return f"cand-{digest[:length]}"


def pseudonym_map(candidate_ids: list[str], key: str) -> dict[str, str]:
    mapping: dict[str, str] = {}
    used: set[str] = set()
    for candidate_id in candidate_ids:
        pseudo = pseudonym(candidate_id, key)
        suffix = 2
        base = pseudo
        while pseudo in used:  # astronomically unlikely; stay correct anyway
            pseudo = f"{base}-{suffix}"
            suffix += 1
        used.add(pseudo)
        mapping[candidate_id] = pseudo
    return mapping


def anonymize_grades(grades: list[GradeResult], key: str) -> list[GradeResult]:
    mapping = pseudonym_map([g.candidate_id for g in grades], key)
    return [GradeResult(g.submission_id, g.exam_id, mapping[g.candidate_id],
                        list(g.results), g.graded_at, g.passing_percent)
            for g in grades]


def mask_identifier(identifier: str, *, visible: int = 2) -> str:
    if len(identifier) <= visible * 2:
        return "*" * len(identifier)
    return identifier[:visible] + "*" * (len(identifier) - visible * 2) + identifier[-visible:]
