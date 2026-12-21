"""Export exams, grades and analytics to JSON / CSV text."""
from __future__ import annotations

import csv
import io
import json

from .analytics import full_analytics
from .grading import rank_grades
from .models import Exam, GradeResult


def exam_to_json(exam: Exam, *, include_answers: bool = True, indent: int = 2) -> str:
    return json.dumps(exam.to_dict(include_answers=include_answers),
                      ensure_ascii=False, indent=indent)


def grades_to_json(grades: list[GradeResult], indent: int = 2) -> str:
    return json.dumps([g.to_dict() for g in grades], ensure_ascii=False, indent=indent)


def analytics_to_json(exam: Exam, grades: list[GradeResult], indent: int = 2) -> str:
    return json.dumps(full_analytics(exam, grades), ensure_ascii=False, indent=indent)


def _csv(rows: list[list], header: list[str]) -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(header)
    writer.writerows(rows)
    return buffer.getvalue()


def grades_to_csv(grades: list[GradeResult]) -> str:
    rows = [[rank, g.candidate_id, g.submission_id, f"{g.earned:g}", f"{g.possible:g}",
             f"{g.percent:.2f}", g.letter, "pass" if g.passed else "fail",
             ";".join(g.pending_manual)]
            for rank, g in rank_grades(grades)]
    return _csv(rows, ["rank", "candidate_id", "submission_id", "earned", "possible",
                       "percent", "letter", "result", "pending_manual"])


def per_question_csv(exam: Exam, grades: list[GradeResult]) -> str:
    """One row per candidate, one column per question (earned points)."""
    header = ["candidate_id"] + exam.question_ids + ["total", "percent"]
    rows = []
    for grade in grades:
        row = [grade.candidate_id]
        for qid in exam.question_ids:
            result = grade.result_for(qid)
            row.append(f"{result.earned:g}" if result else "")
        row += [f"{grade.earned:g}", f"{grade.percent:.2f}"]
        rows.append(row)
    return _csv(rows, header)


def questions_to_csv(exam: Exam) -> str:
    rows = []
    for q in exam.questions:
        correct = q.correct_answer
        if isinstance(correct, (list, tuple, set)):
            correct = "|".join(str(c) for c in correct)
        rows.append([q.id, q.prompt, q.type.value, q.points, "|".join(q.choices),
                     "" if correct is None else correct,
                     "|".join(q.accepted_answers), "|".join(q.keywords),
                     q.topic, q.difficulty, q.tolerance, q.explanation])
    return _csv(rows, ["id", "prompt", "type", "points", "choices", "correct_answer",
                       "accepted_answers", "keywords", "topic", "difficulty",
                       "tolerance", "explanation"])


def item_analysis_csv(exam: Exam, grades: list[GradeResult]) -> str:
    from .analytics import item_analysis
    rows = [[s.question_id, s.topic, s.attempts, f"{s.difficulty_index:.3f}",
             f"{s.discrimination:.3f}", f"{s.full_credit_rate:.3f}",
             f"{s.zero_rate:.3f}", s.flag]
            for s in item_analysis(exam, grades)]
    return _csv(rows, ["question_id", "topic", "attempts", "difficulty_index",
                       "discrimination", "full_credit_rate", "zero_rate", "flag"])
