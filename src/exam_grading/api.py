"""API-like service facade.

Two layers:
* :class:`ExamGradingService` -- typed Python methods over in-memory state
  with optional JSON persistence.
* ``handle_request(method, path, payload)`` -- a transport-agnostic
  REST-style router returning ``(status_code, dict)`` so the platform can be
  mounted behind an HTTP framework (or tested without one).
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from . import analytics, reporting, similarity
from .appeals import Appeal, AppealError, apply_appeal_to_grade
from .grading import apply_curve, grade_submission
from .models import Exam, GradeResult, Question, Submission
from .persistence import JsonStore, StoreError
from .rubric import score_with_levels, score_with_points
from .sessions import SessionError, SessionManager
from .validation import ValidationError, ensure_exam_valid, ensure_submission_valid


class NotFoundError(LookupError):
    pass


class ExamGradingService:
    def __init__(self, store: JsonStore | str | Path | None = None):
        self.store = store if isinstance(store, JsonStore) else (
            JsonStore(store) if store is not None else None)
        self.exams: dict[str, Exam] = {}
        self.submissions: dict[str, Submission] = {}
        self.grades: dict[str, GradeResult] = {}
        self.appeals: dict[str, Appeal] = {}
        self.sessions = SessionManager()
        if self.store is not None:
            self._load_from_store()

    def _load_from_store(self) -> None:
        assert self.store is not None
        for exam_id in self.store.list_exams():
            exam = self.store.load_exam(exam_id)
            self.exams[exam.id] = exam
        for submission in self.store.list_submissions():
            self.submissions[submission.id] = submission
        for grade in self.store.list_grades():
            self.grades[grade.submission_id] = grade
        for data in self.store.list_appeals():
            appeal = Appeal.from_dict(data)
            self.appeals[appeal.id] = appeal

    # -- exams -----------------------------------------------------------
    def create_exam(self, exam: Exam | dict) -> Exam:
        if isinstance(exam, dict):
            exam = Exam.from_dict(exam)
        ensure_exam_valid(exam)
        self.exams[exam.id] = exam
        if self.store:
            self.store.save_exam(exam)
        return exam

    def get_exam(self, exam_id: str) -> Exam:
        try:
            return self.exams[exam_id]
        except KeyError:
            raise NotFoundError(f"exam {exam_id!r} not found") from None

    def list_exams(self) -> list[Exam]:
        return [self.exams[k] for k in sorted(self.exams)]

    def delete_exam(self, exam_id: str) -> bool:
        existed = self.exams.pop(exam_id, None) is not None
        if existed and self.store:
            self.store.delete_exam(exam_id)
        return existed

    def add_question(self, exam_id: str, question: Question | dict) -> Question:
        exam = self.get_exam(exam_id)
        if isinstance(question, dict):
            question = Question.from_dict(question)
        exam.add_question(question)
        try:
            ensure_exam_valid(exam)
        except ValidationError:
            exam.remove_question(question.id)
            raise
        if self.store:
            self.store.save_exam(exam)
        return question

    # -- submissions & grading -------------------------------------------
    def submit(self, submission: Submission | dict, *, grade: bool = True) -> GradeResult | Submission:
        if isinstance(submission, dict):
            submission = Submission.from_dict(submission)
        exam = self.get_exam(submission.exam_id)
        ensure_submission_valid(exam, submission)
        self.submissions[submission.id] = submission
        if self.store:
            self.store.save_submission(submission)
        if grade:
            return self.grade(submission.id)
        return submission

    def grade(self, submission_id: str) -> GradeResult:
        submission = self._get_submission(submission_id)
        exam = self.get_exam(submission.exam_id)
        result = grade_submission(exam, submission)
        self.grades[submission_id] = result
        if self.store:
            self.store.save_grade(result)
        return result

    def _get_submission(self, submission_id: str) -> Submission:
        try:
            return self.submissions[submission_id]
        except KeyError:
            raise NotFoundError(f"submission {submission_id!r} not found") from None

    def get_grade(self, submission_id: str) -> GradeResult:
        try:
            return self.grades[submission_id]
        except KeyError:
            raise NotFoundError(f"grade for {submission_id!r} not found") from None

    def grades_for_exam(self, exam_id: str) -> list[GradeResult]:
        self.get_exam(exam_id)
        return [g for g in self.grades.values() if g.exam_id == exam_id]

    def submissions_for_exam(self, exam_id: str) -> list[Submission]:
        self.get_exam(exam_id)
        return [s for s in self.submissions.values() if s.exam_id == exam_id]

    def regrade_exam(self, exam_id: str) -> list[GradeResult]:
        return [self.grade(s.id) for s in self.submissions_for_exam(exam_id)]

    def curve_exam(self, exam_id: str, *, add_percent: float = 0.0,
                   scale_to_max: float | None = None) -> list[GradeResult]:
        curved = apply_curve(self.grades_for_exam(exam_id),
                             add_percent=add_percent, scale_to_max=scale_to_max)
        for grade in curved:
            self.grades[grade.submission_id] = grade
            if self.store:
                self.store.save_grade(grade)
        return curved

    def manual_grade(self, submission_id: str, question_id: str, points: float) -> GradeResult:
        submission = self._get_submission(submission_id)
        exam = self.get_exam(submission.exam_id)
        question = exam.get_question(question_id)
        if question is None:
            raise NotFoundError(f"question {question_id!r} not found")
        if not 0 <= points <= question.points:
            raise ValidationError([f"points must be in [0, {question.points}]"])
        submission.manual_scores[question_id] = float(points)
        if self.store:
            self.store.save_submission(submission)
        return self.grade(submission_id)

    def rubric_grade(self, submission_id: str, question_id: str, *,
                     levels: dict | None = None, points: dict | None = None,
                     grader_id: str = "") -> GradeResult:
        submission = self._get_submission(submission_id)
        exam = self.get_exam(submission.exam_id)
        question = exam.get_question(question_id)
        if question is None:
            raise NotFoundError(f"question {question_id!r} not found")
        if levels is not None:
            score = score_with_levels(question, levels, grader_id)
        elif points is not None:
            score = score_with_points(question, points, grader_id=grader_id)
        else:
            raise ValidationError(["provide either levels or points"])
        return self.manual_grade(submission_id, question_id, score.total)

    def pending_manual_reviews(self, exam_id: str) -> list[dict]:
        out = []
        for grade in self.grades_for_exam(exam_id):
            for qid in grade.pending_manual:
                out.append({"submission_id": grade.submission_id,
                            "candidate_id": grade.candidate_id, "question_id": qid})
        return out

    # -- sessions ----------------------------------------------------------
    def start_session(self, exam_id: str, candidate_id: str) -> dict:
        exam = self.get_exam(exam_id)
        session = self.sessions.start(exam, candidate_id)
        public = exam.to_dict(include_answers=False)
        order = {qid: i for i, qid in enumerate(session.question_order)}
        public["questions"].sort(key=lambda q: order.get(q["id"], 0))
        return {"session": session.to_dict(), "exam": public}

    def submit_session(self, exam_id: str, session_id: str, answers: dict) -> GradeResult:
        exam = self.get_exam(exam_id)
        submission = self.sessions.submit(exam, session_id, answers)
        result = self.submit(submission)
        assert isinstance(result, GradeResult)
        return result

    # -- appeals -----------------------------------------------------------
    def file_appeal(self, submission_id: str, question_id: str, reason: str) -> Appeal:
        submission = self._get_submission(submission_id)
        appeal = Appeal.create(submission_id, submission.candidate_id, question_id, reason)
        self.appeals[appeal.id] = appeal
        if self.store:
            self.store.save_appeal(appeal.to_dict())
        return appeal

    def resolve_appeal(self, appeal_id: str, *, accept: bool, reviewer_id: str,
                       adjusted_points: float | None = None, note: str = "") -> Appeal:
        try:
            appeal = self.appeals[appeal_id]
        except KeyError:
            raise NotFoundError(f"appeal {appeal_id!r} not found") from None
        if accept:
            if adjusted_points is None:
                raise ValidationError(["adjusted_points required when accepting"])
            appeal.accept(reviewer_id, adjusted_points, note)
            grade = self.get_grade(appeal.submission_id)
            updated = apply_appeal_to_grade(grade, appeal)
            self.grades[appeal.submission_id] = updated
            if self.store:
                self.store.save_grade(updated)
        else:
            appeal.reject(reviewer_id, note)
        if self.store:
            self.store.save_appeal(appeal.to_dict())
        return appeal

    def list_appeals(self, status: str | None = None) -> list[Appeal]:
        appeals = list(self.appeals.values())
        if status:
            appeals = [a for a in appeals if a.status.value == status]
        return appeals

    # -- analytics & reports ----------------------------------------------
    def analytics(self, exam_id: str) -> dict:
        return analytics.full_analytics(self.get_exam(exam_id), self.grades_for_exam(exam_id))

    def cohort_report(self, exam_id: str, fmt: str = "markdown") -> str:
        exam, grades = self.get_exam(exam_id), self.grades_for_exam(exam_id)
        if fmt == "markdown":
            return reporting.cohort_report_markdown(exam, grades)
        if fmt == "html":
            return reporting.cohort_report_html(exam, grades)
        if fmt == "text":
            return reporting.cohort_report_text(exam, grades)
        raise ValidationError([f"unknown report format {fmt!r}"])

    def candidate_report(self, submission_id: str) -> str:
        grade = self.get_grade(submission_id)
        return reporting.candidate_report_markdown(self.get_exam(grade.exam_id), grade)

    def similarity_screen(self, exam_id: str, threshold: float = 0.6) -> list[dict]:
        exam = self.get_exam(exam_id)
        return similarity.screen_submissions(
            exam, self.submissions_for_exam(exam_id), threshold=threshold)

    # -- REST-style router ---------------------------------------------------
    def handle_request(self, method: str, path: str,
                       payload: dict | None = None) -> tuple[int, dict]:
        """Route like a REST API. Returns (status, JSON-serialisable body)."""
        payload = payload or {}
        parts = [p for p in path.split("/") if p]
        method = method.upper()
        try:
            if parts == ["health"] and method == "GET":
                return 200, {"status": "ok", "exams": len(self.exams)}
            if parts == ["exams"] and method == "GET":
                return 200, {"exams": [e.to_dict(include_answers=False) for e in self.list_exams()]}
            if parts == ["exams"] and method == "POST":
                exam = self.create_exam(payload)
                return 201, {"exam": exam.to_dict()}
            if len(parts) == 2 and parts[0] == "exams" and method == "GET":
                return 200, {"exam": self.get_exam(parts[1]).to_dict(include_answers=False)}
            if len(parts) == 2 and parts[0] == "exams" and method == "DELETE":
                if self.delete_exam(parts[1]):
                    return 200, {"deleted": parts[1]}
                raise NotFoundError(f"exam {parts[1]!r} not found")
            if len(parts) == 3 and parts[0] == "exams" and parts[2] == "questions" and method == "POST":
                question = self.add_question(parts[1], payload)
                return 201, {"question": question.to_dict()}
            if len(parts) == 3 and parts[0] == "exams" and parts[2] == "submissions" and method == "POST":
                payload = {**payload, "exam_id": parts[1]}
                grade = self.submit(payload)
                assert isinstance(grade, GradeResult)
                return 201, {"grade": grade.to_dict()}
            if len(parts) == 3 and parts[0] == "exams" and parts[2] == "analytics" and method == "GET":
                return 200, {"analytics": self.analytics(parts[1])}
            if len(parts) == 3 and parts[0] == "exams" and parts[2] == "grades" and method == "GET":
                return 200, {"grades": [g.to_dict() for g in self.grades_for_exam(parts[1])]}
            if len(parts) == 3 and parts[0] == "exams" and parts[2] == "sessions" and method == "POST":
                return 201, self.start_session(parts[1], str(payload["candidate_id"]))
            if len(parts) == 2 and parts[0] == "grades" and method == "GET":
                return 200, {"grade": self.get_grade(parts[1]).to_dict()}
            if parts == ["appeals"] and method == "POST":
                appeal = self.file_appeal(str(payload["submission_id"]),
                                          str(payload["question_id"]),
                                          str(payload["reason"]))
                return 201, {"appeal": appeal.to_dict()}
            if len(parts) == 3 and parts[0] == "appeals" and parts[2] == "resolve" and method == "POST":
                appeal = self.resolve_appeal(
                    parts[1], accept=bool(payload.get("accept")),
                    reviewer_id=str(payload.get("reviewer_id", "")),
                    adjusted_points=payload.get("adjusted_points"),
                    note=str(payload.get("note", "")))
                return 200, {"appeal": appeal.to_dict()}
            return 404, {"error": f"no route for {method} {path}"}
        except NotFoundError as exc:
            return 404, {"error": str(exc)}
        except (ValidationError, AppealError, SessionError, StoreError,
                ValueError, KeyError) as exc:
            problems = getattr(exc, "problems", None)
            return 400, {"error": str(exc), **({"problems": problems} if problems else {})}
