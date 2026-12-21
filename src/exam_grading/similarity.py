"""Answer-similarity screening for constructed responses.

This is a *screening* aid: high similarity is a prompt for human review,
never proof of misconduct. Methods: token-set Jaccard, word n-gram
(shingle) Jaccard, and cosine over term frequencies.
"""
from __future__ import annotations

import math
from collections import Counter
from itertools import combinations

from .models import Exam, QuestionType, Submission
from .utils import tokenize


def jaccard(a: set, b: set) -> float:
    if not a and not b:
        return 1.0
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def token_jaccard(text_a: object, text_b: object) -> float:
    return jaccard(set(tokenize(text_a)), set(tokenize(text_b)))


def shingles(text: object, n: int = 3) -> set[tuple[str, ...]]:
    tokens = tokenize(text)
    if len(tokens) < n:
        return {tuple(tokens)} if tokens else set()
    return {tuple(tokens[i:i + n]) for i in range(len(tokens) - n + 1)}


def shingle_jaccard(text_a: object, text_b: object, n: int = 3) -> float:
    return jaccard(shingles(text_a, n), shingles(text_b, n))


def cosine_similarity(text_a: object, text_b: object) -> float:
    counts_a, counts_b = Counter(tokenize(text_a)), Counter(tokenize(text_b))
    if not counts_a or not counts_b:
        return 0.0
    dot = sum(counts_a[t] * counts_b.get(t, 0) for t in counts_a)
    norm = math.sqrt(sum(v * v for v in counts_a.values())) * \
        math.sqrt(sum(v * v for v in counts_b.values()))
    return dot / norm if norm else 0.0


def combined_similarity(text_a: object, text_b: object) -> float:
    """Weighted blend emphasising phrase-level (shingle) overlap."""
    return round(0.5 * shingle_jaccard(text_a, text_b)
                 + 0.3 * cosine_similarity(text_a, text_b)
                 + 0.2 * token_jaccard(text_a, text_b), 4)


def screen_submissions(exam: Exam, submissions: list[Submission], *,
                       threshold: float = 0.6,
                       question_types: tuple[QuestionType, ...] =
                       (QuestionType.ESSAY, QuestionType.SHORT_TEXT)) -> list[dict]:
    """Flag candidate pairs whose free-text answers are highly similar."""
    if not 0.0 <= threshold <= 1.0:
        raise ValueError("threshold must be in [0, 1]")
    free_text_ids = [q.id for q in exam.questions if q.type in question_types]
    flags: list[dict] = []
    for first, second in combinations(submissions, 2):
        if first.candidate_id == second.candidate_id:
            continue
        for qid in free_text_ids:
            answer_a, answer_b = first.answers.get(qid), second.answers.get(qid)
            if not answer_a or not answer_b:
                continue
            if len(tokenize(answer_a)) < 5 or len(tokenize(answer_b)) < 5:
                continue  # too short for a meaningful signal
            score = combined_similarity(answer_a, answer_b)
            if score >= threshold:
                flags.append({
                    "question_id": qid,
                    "candidate_a": first.candidate_id,
                    "candidate_b": second.candidate_id,
                    "submission_a": first.id, "submission_b": second.id,
                    "similarity": score,
                    "note": "screening flag only — requires human review",
                })
    return sorted(flags, key=lambda f: f["similarity"], reverse=True)


def identical_objective_answers(exam: Exam, submissions: list[Submission]) -> list[dict]:
    """Pairs sharing an identical objective-answer vector (incl. wrong ones)."""
    objective_ids = [q.id for q in exam.questions if q.type.is_objective]
    flags = []
    for first, second in combinations(submissions, 2):
        if first.candidate_id == second.candidate_id or not objective_ids:
            continue
        vector_a = [repr(first.answers.get(qid)) for qid in objective_ids]
        vector_b = [repr(second.answers.get(qid)) for qid in objective_ids]
        answered = sum(1 for v in vector_a if v != "None")
        if vector_a == vector_b and answered == len(objective_ids):
            flags.append({"candidate_a": first.candidate_id,
                          "candidate_b": second.candidate_id,
                          "questions": len(objective_ids),
                          "note": "identical objective answer vector"})
    return flags
