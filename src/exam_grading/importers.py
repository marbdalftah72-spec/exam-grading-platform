"""Import exams/questions/submissions from JSON and CSV text."""
from __future__ import annotations

import csv
import io
import json

from .models import Exam, Question, Submission
from .utils import parse_bool
from .validation import ValidationError, validate_exam


def exam_from_json(text: str, *, validate: bool = True) -> Exam:
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ValidationError([f"invalid JSON: {exc}"]) from exc
    if not isinstance(data, dict):
        raise ValidationError(["exam JSON must be an object"])
    exam = Exam.from_dict(data)
    if validate:
        problems = validate_exam(exam)
        if problems:
            raise ValidationError(problems)
    return exam


def questions_from_json(text: str) -> list[Question]:
    data = json.loads(text)
    if isinstance(data, dict):
        data = data.get("questions") or []
    return [Question.from_dict(item) for item in data]


def submissions_from_json(text: str) -> list[Submission]:
    data = json.loads(text)
    if isinstance(data, dict):
        data = data.get("submissions") or [data]
    return [Submission.from_dict(item) for item in data]


def _split_cell(cell: str, sep: str = "|") -> list[str]:
    return [part.strip() for part in (cell or "").split(sep) if part.strip()]


def _coerce_correct(question_type: str, raw: str, choices: list[str]):
    raw = (raw or "").strip()
    if question_type == "multiple_select":
        return _split_cell(raw)
    if question_type == "true_false":
        return parse_bool(raw)
    if question_type == "numeric":
        return float(raw)
    if question_type in ("short_text", "essay"):
        return None
    return raw


def questions_from_csv(text: str) -> list[Question]:
    """CSV columns: id,prompt,type,points,choices,correct_answer,
    accepted_answers,keywords,topic,difficulty,tolerance,explanation.
    List cells use ``|`` as separator, e.g. ``Paris|London|Rome``.
    """
    reader = csv.DictReader(io.StringIO(text))
    if reader.fieldnames is None or "prompt" not in reader.fieldnames:
        raise ValidationError(["question CSV needs at least a 'prompt' column"])
    questions: list[Question] = []
    for row_number, row in enumerate(reader, start=2):
        if not (row.get("prompt") or "").strip():
            continue
        qtype = (row.get("type") or "multiple_choice").strip().lower()
        choices = _split_cell(row.get("choices") or "")
        try:
            correct = _coerce_correct(qtype, row.get("correct_answer") or "", choices)
            question = Question.from_dict({
                "id": (row.get("id") or f"q{row_number - 1}").strip(),
                "prompt": row["prompt"].strip(),
                "type": qtype,
                "points": float(row.get("points") or 1),
                "choices": choices,
                "correct_answer": correct,
                "accepted_answers": _split_cell(row.get("accepted_answers") or ""),
                "keywords": _split_cell(row.get("keywords") or ""),
                "topic": (row.get("topic") or "general").strip(),
                "difficulty": (row.get("difficulty") or "medium").strip(),
                "tolerance": float(row.get("tolerance") or 0),
                "explanation": (row.get("explanation") or "").strip(),
            })
        except (ValueError, KeyError) as exc:
            raise ValidationError([f"CSV row {row_number}: {exc}"]) from exc
        questions.append(question)
    return questions


def exam_from_csv(text: str, *, title: str, exam_id: str = "exam-imported",
                  passing_percent: float = 50.0) -> Exam:
    exam = Exam(id=exam_id, title=title, questions=questions_from_csv(text),
                passing_percent=passing_percent)
    problems = validate_exam(exam)
    if problems:
        raise ValidationError(problems)
    return exam


def submissions_from_csv(text: str, exam: Exam) -> list[Submission]:
    """Wide CSV: candidate_id plus one column per question id.

    Multiple-select cells use ``|``; true/false cells accept true/false/yes/no.
    """
    reader = csv.DictReader(io.StringIO(text))
    if reader.fieldnames is None or "candidate_id" not in reader.fieldnames:
        raise ValidationError(["submission CSV needs a 'candidate_id' column"])
    type_of = {q.id: q.type.value for q in exam.questions}
    submissions: list[Submission] = []
    for index, row in enumerate(reader, start=1):
        candidate = (row.get("candidate_id") or "").strip()
        if not candidate:
            continue
        answers: dict = {}
        for qid, qtype in type_of.items():
            raw = row.get(qid)
            if raw is None or raw.strip() == "":
                continue
            raw = raw.strip()
            if qtype == "multiple_select":
                answers[qid] = _split_cell(raw)
            elif qtype == "true_false":
                answers[qid] = parse_bool(raw)
            elif qtype == "numeric":
                try:
                    answers[qid] = float(raw)
                except ValueError:
                    answers[qid] = raw  # grader will mark it wrong, not crash import
            else:
                answers[qid] = raw
        submissions.append(Submission(
            id=(row.get("id") or f"sub-{index}").strip(),
            exam_id=exam.id, candidate_id=candidate, answers=answers))
    return submissions
