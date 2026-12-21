"""Auto-grading engine for objective and keyword-scored questions.

Grading rules
-------------
* multiple_choice / true_false: full points or (optionally) negative marking.
* multiple_select: partial credit proportional to correctly selected choices
  minus incorrectly selected ones, floored at zero (unless negative marking
  is configured and nothing correct was selected).
* numeric: full points inside ``tolerance`` (inclusive), else zero/negative.
* short_text: exact normalized match against accepted answers, otherwise
  keyword-coverage partial credit when keywords are configured.
* essay: never auto-graded on content; uses a manual score when present,
  otherwise flagged ``needs_manual_review`` with zero provisional points.
  A keyword-coverage *estimate* is available via :func:`essay_keyword_estimate`
  for triage only -- it is never silently used as a final grade.
"""
from __future__ import annotations

from typing import Any

from .models import Exam, GradeResult, Question, QuestionResult, QuestionType, Submission
from .utils import clamp, normalize_text, parse_bool, tokenize


def _wrong(question: Question, given: Any, expected: Any, feedback: str) -> QuestionResult:
    earned = -question.negative_marking if given not in (None, "", []) else 0.0
    return QuestionResult(question.id, earned, question.points, False, given, expected, feedback)


def _right(question: Question, given: Any, expected: Any, feedback: str = "Correct.") -> QuestionResult:
    return QuestionResult(question.id, question.points, question.points, True, given, expected, feedback)


def grade_multiple_choice(question: Question, given: Any) -> QuestionResult:
    if given is None or given == "":
        return QuestionResult(question.id, 0.0, question.points, False, given,
                              question.correct_answer, "No answer given.")
    if str(given) == str(question.correct_answer):
        return _right(question, given, question.correct_answer)
    return _wrong(question, given, question.correct_answer, "Incorrect choice.")


def grade_true_false(question: Question, given: Any) -> QuestionResult:
    if given is None or given == "":
        return QuestionResult(question.id, 0.0, question.points, False, given,
                              question.correct_answer, "No answer given.")
    try:
        parsed = parse_bool(given)
    except ValueError:
        return _wrong(question, given, question.correct_answer, "Answer is not a boolean.")
    if parsed == question.correct_answer:
        return _right(question, given, question.correct_answer)
    return _wrong(question, given, question.correct_answer, "Incorrect.")


def grade_multiple_select(question: Question, given: Any) -> QuestionResult:
    correct = set(question.correct_answer or [])
    if given is None or given == "" or given == []:
        return QuestionResult(question.id, 0.0, question.points, False, given,
                              sorted(correct), "No answer given.")
    selected = {str(g) for g in given} if isinstance(given, (list, tuple, set)) else {str(given)}
    correct = {str(c) for c in correct}
    hits = len(selected & correct)
    misses = len(selected - correct)
    if selected == correct:
        return _right(question, given, sorted(correct))
    if not question.partial_credit:
        return _wrong(question, given, sorted(correct), "Selection does not match exactly.")
    fraction = clamp((hits - misses) / len(correct), 0.0, 1.0) if correct else 0.0
    earned = round(question.points * fraction, 4)
    feedback = f"{hits} of {len(correct)} correct choices selected, {misses} incorrect."
    return QuestionResult(question.id, earned, question.points, False, given, sorted(correct), feedback)


def grade_numeric(question: Question, given: Any) -> QuestionResult:
    if given is None or given == "":
        return QuestionResult(question.id, 0.0, question.points, False, given,
                              question.correct_answer, "No answer given.")
    try:
        value = float(given)
    except (TypeError, ValueError):
        return _wrong(question, given, question.correct_answer, "Answer is not a number.")
    if abs(value - float(question.correct_answer)) <= question.tolerance:
        return _right(question, given, question.correct_answer)
    return _wrong(question, given, question.correct_answer,
                  f"Outside tolerance ±{question.tolerance}.")


def keyword_coverage(keywords: list[str], text: Any) -> float:
    """Fraction of keywords (phrases allowed) present in normalized text."""
    if not keywords:
        return 0.0
    haystack = f" {normalize_text(text)} "
    found = sum(1 for kw in keywords if f" {normalize_text(kw)} " in haystack
                or normalize_text(kw) in normalize_text(text))
    return found / len(keywords)


def grade_short_text(question: Question, given: Any) -> QuestionResult:
    expected = question.accepted_answers[0] if question.accepted_answers else None
    if given is None or str(given).strip() == "":
        return QuestionResult(question.id, 0.0, question.points, False, given, expected,
                              "No answer given.")
    normalized = normalize_text(given)
    for accepted in question.accepted_answers:
        if normalized == normalize_text(accepted):
            return _right(question, given, expected)
    if question.keywords and question.partial_credit:
        coverage = keyword_coverage(question.keywords, given)
        if coverage > 0:
            earned = round(question.points * coverage, 4)
            return QuestionResult(question.id, earned, question.points, coverage == 1.0,
                                  given, expected,
                                  f"Keyword coverage {coverage:.0%}.")
    return _wrong(question, given, expected, "Answer does not match an accepted answer.")


def essay_keyword_estimate(question: Question, given: Any) -> float:
    """Triage-only estimate (0..points) from keyword coverage and length."""
    if not given or not str(given).strip():
        return 0.0
    words = len(tokenize(given))
    length_factor = clamp(words / 150.0, 0.0, 1.0)
    coverage = keyword_coverage(question.keywords, given) if question.keywords else 0.5
    return round(question.points * (0.7 * coverage + 0.3 * length_factor), 4)


def grade_essay(question: Question, given: Any, manual_score: float | None) -> QuestionResult:
    if manual_score is not None:
        earned = clamp(float(manual_score), 0.0, question.points)
        return QuestionResult(question.id, earned, question.points,
                              earned >= question.points, given, None,
                              "Manually graded.", needs_manual_review=False)
    estimate = essay_keyword_estimate(question, given)
    return QuestionResult(
        question.id, 0.0, question.points, False, given, None,
        f"Awaiting manual review (triage estimate {estimate}/{question.points}).",
        needs_manual_review=True)


_GRADERS = {
    QuestionType.MULTIPLE_CHOICE: grade_multiple_choice,
    QuestionType.MULTIPLE_SELECT: grade_multiple_select,
    QuestionType.TRUE_FALSE: grade_true_false,
    QuestionType.NUMERIC: grade_numeric,
    QuestionType.SHORT_TEXT: grade_short_text,
}


def grade_question(question: Question, given: Any, manual_score: float | None = None) -> QuestionResult:
    if question.type is QuestionType.ESSAY:
        return grade_essay(question, given, manual_score)
    return _GRADERS[question.type](question, given)


def grade_submission(exam: Exam, submission: Submission) -> GradeResult:
    """Grade every question; unanswered questions earn zero."""
    results = [
        grade_question(q, submission.answers.get(q.id), submission.manual_scores.get(q.id))
        for q in exam.questions
    ]
    return GradeResult(
        submission_id=submission.id, exam_id=exam.id,
        candidate_id=submission.candidate_id, results=results,
        passing_percent=exam.passing_percent)


def grade_many(exam: Exam, submissions: list[Submission]) -> list[GradeResult]:
    return [grade_submission(exam, s) for s in submissions]


def apply_curve(grades: list[GradeResult], *, add_percent: float = 0.0,
                scale_to_max: float | None = None) -> list[GradeResult]:
    """Return curved copies: flat percentage bonus and/or scale top score.

    Each grade's target total is computed first, then distributed across
    questions proportionally to their points, respecting per-question caps
    (leftover from capped questions is redistributed to questions with
    headroom). Originals are not mutated.
    """
    if not grades:
        return []
    top = max(g.percent for g in grades)
    factor = 1.0
    if scale_to_max is not None and top > 0:
        factor = scale_to_max / top
    curved: list[GradeResult] = []
    for grade in grades:
        target = clamp(grade.earned * factor + grade.possible * add_percent / 100.0,
                       min(0.0, grade.earned), grade.possible)
        earned_values = [clamp(r.earned * factor + r.possible * add_percent / 100.0,
                               min(0.0, r.earned), r.possible) for r in grade.results]
        # Redistribute any shortfall caused by per-question caps.
        for _ in range(len(grade.results) + 1):
            shortfall = target - sum(earned_values)
            if abs(shortfall) < 1e-9:
                break
            room = [(i, (r.possible - earned_values[i]) if shortfall > 0
                     else (earned_values[i] - min(0.0, r.earned)))
                    for i, r in enumerate(grade.results)]
            total_room = sum(max(0.0, value) for _, value in room)
            if total_room <= 0:
                break
            for i, value in room:
                if value > 0:
                    delta = shortfall * value / total_room
                    earned_values[i] = clamp(
                        earned_values[i] + delta,
                        min(0.0, grade.results[i].earned), grade.results[i].possible)
        results = [QuestionResult(
            r.question_id, round(earned, 4), r.possible, earned >= r.possible,
            r.given, r.expected, (r.feedback + " [curved]").strip(),
            r.needs_manual_review)
            for r, earned in zip(grade.results, earned_values)]
        curved.append(GradeResult(grade.submission_id, grade.exam_id, grade.candidate_id,
                                  results, grade.graded_at, grade.passing_percent))
    return curved


def best_attempt(grades: list[GradeResult]) -> GradeResult | None:
    return max(grades, key=lambda g: g.percent) if grades else None


def rank_grades(grades: list[GradeResult]) -> list[tuple[int, GradeResult]]:
    """Competition ranking (1, 2, 2, 4) by percentage, descending."""
    ordered = sorted(grades, key=lambda g: g.percent, reverse=True)
    ranked: list[tuple[int, GradeResult]] = []
    for index, grade in enumerate(ordered):
        if index and grade.percent == ordered[index - 1].percent:
            ranked.append((ranked[-1][0], grade))
        else:
            ranked.append((index + 1, grade))
    return ranked
