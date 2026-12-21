"""Validation of exams, questions and submissions.

Validators collect *all* problems instead of failing on the first one, so an
exam author sees the complete list of fixes in one pass.
"""
from __future__ import annotations

from .models import Exam, Question, QuestionType, Submission

DIFFICULTIES = {"easy", "medium", "hard"}


class ValidationError(ValueError):
    """Raised when one or more validation problems are found."""

    def __init__(self, problems: list[str]):
        self.problems = list(problems)
        super().__init__("; ".join(self.problems))


def validate_question(question: Question) -> list[str]:
    problems: list[str] = []
    qid = question.id or "<no id>"
    if not question.id:
        problems.append("question is missing an id")
    if not question.prompt.strip():
        problems.append(f"{qid}: prompt must not be empty")
    if question.points <= 0:
        problems.append(f"{qid}: points must be positive")
    if question.negative_marking < 0:
        problems.append(f"{qid}: negative_marking must not be negative")
    if question.difficulty not in DIFFICULTIES:
        problems.append(f"{qid}: difficulty must be one of {sorted(DIFFICULTIES)}")

    if question.type in (QuestionType.MULTIPLE_CHOICE, QuestionType.MULTIPLE_SELECT):
        if len(question.choices) < 2:
            problems.append(f"{qid}: choice questions need at least 2 choices")
        if len(set(question.choices)) != len(question.choices):
            problems.append(f"{qid}: choices must be unique")
    if question.type is QuestionType.MULTIPLE_CHOICE:
        if question.correct_answer not in question.choices:
            problems.append(f"{qid}: correct_answer must be one of the choices")
    if question.type is QuestionType.MULTIPLE_SELECT:
        correct = question.correct_answer
        if not isinstance(correct, (list, tuple, set)) or not correct:
            problems.append(f"{qid}: correct_answer must be a non-empty list of choices")
        elif not set(correct).issubset(set(question.choices)):
            problems.append(f"{qid}: every correct answer must be one of the choices")
    if question.type is QuestionType.TRUE_FALSE:
        if not isinstance(question.correct_answer, bool):
            problems.append(f"{qid}: true/false correct_answer must be a boolean")
    if question.type is QuestionType.NUMERIC:
        if not isinstance(question.correct_answer, (int, float)) or isinstance(question.correct_answer, bool):
            problems.append(f"{qid}: numeric correct_answer must be a number")
        if question.tolerance < 0:
            problems.append(f"{qid}: tolerance must not be negative")
    if question.type is QuestionType.SHORT_TEXT:
        if not question.accepted_answers and not question.keywords:
            problems.append(f"{qid}: short_text needs accepted_answers or keywords")
    if question.type is QuestionType.ESSAY:
        if question.rubric and abs(question.rubric_max - question.points) > 1e-9:
            problems.append(
                f"{qid}: rubric max ({question.rubric_max}) must equal points ({question.points})")
        for criterion in question.rubric:
            if criterion.max_points <= 0:
                problems.append(f"{qid}: rubric criterion {criterion.name!r} needs positive max_points")
            for level, fraction in criterion.levels.items():
                if not 0.0 <= fraction <= 1.0:
                    problems.append(f"{qid}: rubric level {level!r} fraction must be in [0, 1]")
    return problems


def validate_exam(exam: Exam) -> list[str]:
    problems: list[str] = []
    if not exam.id:
        problems.append("exam is missing an id")
    if not exam.title.strip():
        problems.append("exam title must not be empty")
    if not exam.questions:
        problems.append("exam must contain at least one question")
    if not 0 <= exam.passing_percent <= 100:
        problems.append("passing_percent must be between 0 and 100")
    if exam.time_limit_minutes is not None and exam.time_limit_minutes <= 0:
        problems.append("time_limit_minutes must be positive when set")
    if exam.max_attempts < 1:
        problems.append("max_attempts must be at least 1")
    ids = [q.id for q in exam.questions]
    duplicates = sorted({i for i in ids if ids.count(i) > 1})
    if duplicates:
        problems.append(f"duplicate question ids: {', '.join(duplicates)}")
    for question in exam.questions:
        problems.extend(validate_question(question))
    return problems


def validate_submission(exam: Exam, submission: Submission) -> list[str]:
    problems: list[str] = []
    if submission.exam_id != exam.id:
        problems.append(f"submission exam_id {submission.exam_id!r} != exam id {exam.id!r}")
    if not submission.candidate_id.strip():
        problems.append("candidate_id must not be empty")
    if submission.attempt < 1:
        problems.append("attempt must be at least 1")
    if submission.attempt > exam.max_attempts:
        problems.append(f"attempt {submission.attempt} exceeds max_attempts {exam.max_attempts}")
    if submission.duration_seconds is not None:
        if submission.duration_seconds < 0:
            problems.append("duration_seconds must not be negative")
        if exam.time_limit_minutes is not None:
            limit = exam.time_limit_minutes * 60
            # 60s grace for submission latency.
            if submission.duration_seconds > limit + 60:
                problems.append("submission exceeded the time limit")
    known = set(exam.question_ids)
    for question_id in submission.answers:
        if question_id not in known:
            problems.append(f"answer for unknown question {question_id!r}")
    for question_id, score in submission.manual_scores.items():
        question = exam.get_question(question_id)
        if question is None:
            problems.append(f"manual score for unknown question {question_id!r}")
        elif not 0 <= score <= question.points:
            problems.append(f"manual score for {question_id!r} must be in [0, {question.points}]")
    return problems


def ensure_valid(problems: list[str]) -> None:
    if problems:
        raise ValidationError(problems)


def ensure_exam_valid(exam: Exam) -> Exam:
    ensure_valid(validate_exam(exam))
    return exam


def ensure_submission_valid(exam: Exam, submission: Submission) -> Submission:
    ensure_valid(validate_submission(exam, submission))
    return submission
