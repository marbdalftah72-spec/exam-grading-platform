"""Exam sessions: attempt control, timing, shuffling, autosave drafts."""
from __future__ import annotations

import random
import time
from dataclasses import dataclass, field
from typing import Any, Callable

from .models import Exam, Question, Submission
from .utils import new_id, utcnow_iso


class SessionError(RuntimeError):
    pass


@dataclass
class ExamSession:
    id: str
    exam_id: str
    candidate_id: str
    attempt: int
    started_at: str = field(default_factory=utcnow_iso)
    _started_monotonic: float = field(default_factory=time.monotonic, repr=False)
    draft_answers: dict[str, Any] = field(default_factory=dict)
    submitted: bool = False
    question_order: list[str] = field(default_factory=list)

    def elapsed_seconds(self, now: float | None = None) -> float:
        return (now if now is not None else time.monotonic()) - self._started_monotonic

    def remaining_seconds(self, exam: Exam, now: float | None = None) -> float | None:
        if exam.time_limit_minutes is None:
            return None
        return exam.time_limit_minutes * 60 - self.elapsed_seconds(now)

    def is_expired(self, exam: Exam, now: float | None = None) -> bool:
        remaining = self.remaining_seconds(exam, now)
        return remaining is not None and remaining < 0

    def save_draft(self, answers: dict[str, Any]) -> dict[str, Any]:
        if self.submitted:
            raise SessionError("session already submitted")
        self.draft_answers.update(answers)
        return dict(self.draft_answers)

    def to_dict(self) -> dict:
        return {"id": self.id, "exam_id": self.exam_id,
                "candidate_id": self.candidate_id, "attempt": self.attempt,
                "started_at": self.started_at, "submitted": self.submitted,
                "draft_answers": dict(self.draft_answers),
                "question_order": list(self.question_order)}


def shuffled_questions(exam: Exam, seed: int | str) -> list[Question]:
    """Deterministic per-candidate shuffle (same seed -> same order)."""
    questions = list(exam.questions)
    random.Random(str(seed)).shuffle(questions)
    return questions


def shuffled_choices(question: Question, seed: int | str) -> list[str]:
    choices = list(question.choices)
    random.Random(f"{seed}:{question.id}").shuffle(choices)
    return choices


class SessionManager:
    """In-memory session registry enforcing attempt limits."""

    def __init__(self, clock: Callable[[], float] = time.monotonic):
        self._sessions: dict[str, ExamSession] = {}
        self._attempts: dict[tuple[str, str], int] = {}
        self._clock = clock

    def start(self, exam: Exam, candidate_id: str) -> ExamSession:
        key = (exam.id, candidate_id)
        attempt = self._attempts.get(key, 0) + 1
        if attempt > exam.max_attempts:
            raise SessionError(
                f"candidate {candidate_id!r} has used all {exam.max_attempts} attempt(s)")
        self._attempts[key] = attempt
        order = ([q.id for q in shuffled_questions(exam, f"{exam.id}:{candidate_id}:{attempt}")]
                 if exam.shuffle_questions else exam.question_ids)
        session = ExamSession(id=new_id("session"), exam_id=exam.id,
                              candidate_id=candidate_id, attempt=attempt,
                              _started_monotonic=self._clock(), question_order=order)
        self._sessions[session.id] = session
        return session

    def get(self, session_id: str) -> ExamSession:
        try:
            return self._sessions[session_id]
        except KeyError:
            raise SessionError(f"unknown session {session_id!r}") from None

    def attempts_used(self, exam_id: str, candidate_id: str) -> int:
        return self._attempts.get((exam_id, candidate_id), 0)

    def submit(self, exam: Exam, session_id: str,
               answers: dict[str, Any] | None = None) -> Submission:
        session = self.get(session_id)
        if session.exam_id != exam.id:
            raise SessionError("session does not belong to this exam")
        if session.submitted:
            raise SessionError("session already submitted")
        elapsed = session.elapsed_seconds(self._clock())
        if session.is_expired(exam, self._clock()):
            raise SessionError("time limit exceeded")
        merged = dict(session.draft_answers)
        merged.update(answers or {})
        session.submitted = True
        session.draft_answers = merged
        return Submission.create(exam.id, session.candidate_id, merged,
                                 duration_seconds=round(elapsed, 3),
                                 attempt=session.attempt)

    def active_sessions(self, exam_id: str | None = None) -> list[ExamSession]:
        return [s for s in self._sessions.values()
                if not s.submitted and (exam_id is None or s.exam_id == exam_id)]
