"""Regrade appeals: a small explicit state machine.

States: open -> under_review -> accepted | rejected. Accepted appeals may
carry an adjusted score that the caller applies to the grade.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum

from .utils import new_id, utcnow_iso


class AppealStatus(str, Enum):
    OPEN = "open"
    UNDER_REVIEW = "under_review"
    ACCEPTED = "accepted"
    REJECTED = "rejected"

    @property
    def is_final(self) -> bool:
        return self in (AppealStatus.ACCEPTED, AppealStatus.REJECTED)


_ALLOWED = {
    AppealStatus.OPEN: {AppealStatus.UNDER_REVIEW, AppealStatus.ACCEPTED, AppealStatus.REJECTED},
    AppealStatus.UNDER_REVIEW: {AppealStatus.ACCEPTED, AppealStatus.REJECTED},
    AppealStatus.ACCEPTED: set(),
    AppealStatus.REJECTED: set(),
}


class AppealError(RuntimeError):
    pass


@dataclass
class Appeal:
    id: str
    submission_id: str
    candidate_id: str
    question_id: str
    reason: str
    status: AppealStatus = AppealStatus.OPEN
    created_at: str = field(default_factory=utcnow_iso)
    resolved_at: str | None = None
    reviewer_id: str = ""
    resolution_note: str = ""
    adjusted_points: float | None = None

    @classmethod
    def create(cls, submission_id: str, candidate_id: str, question_id: str, reason: str) -> "Appeal":
        if not reason.strip():
            raise AppealError("appeal reason must not be empty")
        return cls(id=new_id("appeal"), submission_id=submission_id,
                   candidate_id=candidate_id, question_id=question_id, reason=reason.strip())

    def transition(self, target: AppealStatus, *, reviewer_id: str = "",
                   note: str = "", adjusted_points: float | None = None) -> "Appeal":
        if target not in _ALLOWED[self.status]:
            raise AppealError(f"cannot move appeal from {self.status.value} to {target.value}")
        self.status = target
        if reviewer_id:
            self.reviewer_id = reviewer_id
        if note:
            self.resolution_note = note
        if adjusted_points is not None:
            if adjusted_points < 0:
                raise AppealError("adjusted_points must not be negative")
            self.adjusted_points = float(adjusted_points)
        if target.is_final:
            self.resolved_at = utcnow_iso()
        return self

    def start_review(self, reviewer_id: str) -> "Appeal":
        return self.transition(AppealStatus.UNDER_REVIEW, reviewer_id=reviewer_id)

    def accept(self, reviewer_id: str, adjusted_points: float, note: str = "") -> "Appeal":
        return self.transition(AppealStatus.ACCEPTED, reviewer_id=reviewer_id,
                               note=note, adjusted_points=adjusted_points)

    def reject(self, reviewer_id: str, note: str = "") -> "Appeal":
        return self.transition(AppealStatus.REJECTED, reviewer_id=reviewer_id, note=note)

    def to_dict(self) -> dict:
        return {"id": self.id, "submission_id": self.submission_id,
                "candidate_id": self.candidate_id, "question_id": self.question_id,
                "reason": self.reason, "status": self.status.value,
                "created_at": self.created_at, "resolved_at": self.resolved_at,
                "reviewer_id": self.reviewer_id, "resolution_note": self.resolution_note,
                "adjusted_points": self.adjusted_points}

    @classmethod
    def from_dict(cls, data: dict) -> "Appeal":
        return cls(id=str(data["id"]), submission_id=str(data["submission_id"]),
                   candidate_id=str(data["candidate_id"]),
                   question_id=str(data["question_id"]), reason=str(data["reason"]),
                   status=AppealStatus(data.get("status", "open")),
                   created_at=str(data.get("created_at") or utcnow_iso()),
                   resolved_at=data.get("resolved_at"),
                   reviewer_id=str(data.get("reviewer_id", "")),
                   resolution_note=str(data.get("resolution_note", "")),
                   adjusted_points=data.get("adjusted_points"))


def apply_appeal_to_grade(grade, appeal: Appeal):
    """Return a copy of ``grade`` with the accepted appeal applied."""
    if appeal.status is not AppealStatus.ACCEPTED or appeal.adjusted_points is None:
        raise AppealError("only an accepted appeal with adjusted_points can be applied")
    from .models import GradeResult, QuestionResult
    from .utils import clamp
    results = []
    found = False
    for result in grade.results:
        if result.question_id == appeal.question_id:
            found = True
            earned = clamp(appeal.adjusted_points, 0.0, result.possible)
            results.append(QuestionResult(
                result.question_id, earned, result.possible,
                earned >= result.possible, result.given, result.expected,
                f"Adjusted after appeal {appeal.id}.", False))
        else:
            results.append(result)
    if not found:
        raise AppealError(f"question {appeal.question_id!r} not in grade")
    return GradeResult(grade.submission_id, grade.exam_id, grade.candidate_id,
                       results, grade.graded_at, grade.passing_percent)
