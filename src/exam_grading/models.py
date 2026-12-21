"""Core domain models: questions, exams, submissions and grade results."""
from __future__ import annotations

from dataclasses import dataclass, field, asdict
from enum import Enum
from typing import Any

from .utils import new_id, utcnow_iso, percentage, letter_grade


class QuestionType(str, Enum):
    MULTIPLE_CHOICE = "multiple_choice"
    MULTIPLE_SELECT = "multiple_select"
    TRUE_FALSE = "true_false"
    NUMERIC = "numeric"
    SHORT_TEXT = "short_text"
    ESSAY = "essay"

    @property
    def is_objective(self) -> bool:
        return self is not QuestionType.ESSAY

    @classmethod
    def coerce(cls, value: object) -> "QuestionType":
        if isinstance(value, cls):
            return value
        return cls(str(value).strip().lower())


@dataclass
class RubricCriterion:
    name: str
    max_points: float
    description: str = ""
    levels: dict[str, float] = field(default_factory=dict)  # level label -> fraction 0..1

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "RubricCriterion":
        return cls(
            name=str(data["name"]),
            max_points=float(data["max_points"]),
            description=str(data.get("description", "")),
            levels={str(k): float(v) for k, v in (data.get("levels") or {}).items()},
        )


@dataclass
class Question:
    id: str
    prompt: str
    type: QuestionType
    points: float = 1.0
    choices: list[str] = field(default_factory=list)
    correct_answer: Any = None
    accepted_answers: list[str] = field(default_factory=list)
    tolerance: float = 0.0            # numeric questions
    partial_credit: bool = True       # multiple_select / short_text keywords
    negative_marking: float = 0.0     # points deducted for a wrong objective answer
    explanation: str = ""
    topic: str = "general"
    difficulty: str = "medium"        # easy | medium | hard
    rubric: list[RubricCriterion] = field(default_factory=list)
    keywords: list[str] = field(default_factory=list)  # short_text / essay hints

    def __post_init__(self) -> None:
        self.type = QuestionType.coerce(self.type)
        self.points = float(self.points)

    @classmethod
    def create(cls, prompt: str, type: object, **kwargs: Any) -> "Question":
        kwargs.setdefault("id", new_id("q"))
        return cls(prompt=prompt, type=QuestionType.coerce(type), **kwargs)

    @property
    def rubric_max(self) -> float:
        return sum(c.max_points for c in self.rubric)

    def to_dict(self) -> dict:
        data = asdict(self)
        data["type"] = self.type.value
        return data

    @classmethod
    def from_dict(cls, data: dict) -> "Question":
        rubric = [RubricCriterion.from_dict(r) for r in data.get("rubric") or []]
        return cls(
            id=str(data.get("id") or new_id("q")),
            prompt=str(data["prompt"]),
            type=QuestionType.coerce(data["type"]),
            points=float(data.get("points", 1.0)),
            choices=[str(c) for c in data.get("choices") or []],
            correct_answer=data.get("correct_answer"),
            accepted_answers=[str(a) for a in data.get("accepted_answers") or []],
            tolerance=float(data.get("tolerance", 0.0)),
            partial_credit=bool(data.get("partial_credit", True)),
            negative_marking=float(data.get("negative_marking", 0.0)),
            explanation=str(data.get("explanation", "")),
            topic=str(data.get("topic", "general")),
            difficulty=str(data.get("difficulty", "medium")),
            rubric=rubric,
            keywords=[str(k) for k in data.get("keywords") or []],
        )


@dataclass
class Exam:
    id: str
    title: str
    questions: list[Question] = field(default_factory=list)
    description: str = ""
    subject: str = "general"
    passing_percent: float = 50.0
    time_limit_minutes: int | None = None
    max_attempts: int = 1
    shuffle_questions: bool = False
    created_at: str = field(default_factory=utcnow_iso)
    tags: list[str] = field(default_factory=list)

    @classmethod
    def create(cls, title: str, **kwargs: Any) -> "Exam":
        kwargs.setdefault("id", new_id("exam"))
        return cls(title=title, **kwargs)

    @property
    def total_points(self) -> float:
        return sum(q.points for q in self.questions)

    @property
    def question_ids(self) -> list[str]:
        return [q.id for q in self.questions]

    def get_question(self, question_id: str) -> Question | None:
        for question in self.questions:
            if question.id == question_id:
                return question
        return None

    def add_question(self, question: Question) -> Question:
        if self.get_question(question.id) is not None:
            raise ValueError(f"duplicate question id {question.id!r}")
        self.questions.append(question)
        return question

    def remove_question(self, question_id: str) -> bool:
        before = len(self.questions)
        self.questions = [q for q in self.questions if q.id != question_id]
        return len(self.questions) != before

    def topics(self) -> list[str]:
        seen: list[str] = []
        for q in self.questions:
            if q.topic not in seen:
                seen.append(q.topic)
        return seen

    def points_by_topic(self) -> dict[str, float]:
        out: dict[str, float] = {}
        for q in self.questions:
            out[q.topic] = out.get(q.topic, 0.0) + q.points
        return out

    def to_dict(self, *, include_answers: bool = True) -> dict:
        questions = []
        for q in self.questions:
            data = q.to_dict()
            if not include_answers:
                data.pop("correct_answer", None)
                data.pop("accepted_answers", None)
                data.pop("explanation", None)
            questions.append(data)
        return {
            "id": self.id, "title": self.title, "description": self.description,
            "subject": self.subject, "passing_percent": self.passing_percent,
            "time_limit_minutes": self.time_limit_minutes,
            "max_attempts": self.max_attempts,
            "shuffle_questions": self.shuffle_questions,
            "created_at": self.created_at, "tags": list(self.tags),
            "total_points": self.total_points, "questions": questions,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "Exam":
        return cls(
            id=str(data.get("id") or new_id("exam")),
            title=str(data["title"]),
            questions=[Question.from_dict(q) for q in data.get("questions") or []],
            description=str(data.get("description", "")),
            subject=str(data.get("subject", "general")),
            passing_percent=float(data.get("passing_percent", 50.0)),
            time_limit_minutes=data.get("time_limit_minutes"),
            max_attempts=int(data.get("max_attempts", 1)),
            shuffle_questions=bool(data.get("shuffle_questions", False)),
            created_at=str(data.get("created_at") or utcnow_iso()),
            tags=[str(t) for t in data.get("tags") or []],
        )


@dataclass
class Submission:
    id: str
    exam_id: str
    candidate_id: str
    answers: dict[str, Any] = field(default_factory=dict)
    submitted_at: str = field(default_factory=utcnow_iso)
    duration_seconds: float | None = None
    attempt: int = 1
    manual_scores: dict[str, float] = field(default_factory=dict)  # question_id -> points (essays)

    @classmethod
    def create(cls, exam_id: str, candidate_id: str, answers: dict | None = None, **kw: Any) -> "Submission":
        kw.setdefault("id", new_id("sub"))
        return cls(exam_id=exam_id, candidate_id=candidate_id, answers=dict(answers or {}), **kw)

    def answered_count(self, exam: Exam) -> int:
        return sum(1 for q in exam.questions
                   if q.id in self.answers and self.answers[q.id] not in (None, "", []))

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "Submission":
        return cls(
            id=str(data.get("id") or new_id("sub")),
            exam_id=str(data["exam_id"]),
            candidate_id=str(data["candidate_id"]),
            answers=dict(data.get("answers") or {}),
            submitted_at=str(data.get("submitted_at") or utcnow_iso()),
            duration_seconds=data.get("duration_seconds"),
            attempt=int(data.get("attempt", 1)),
            manual_scores={str(k): float(v) for k, v in (data.get("manual_scores") or {}).items()},
        )


@dataclass
class QuestionResult:
    question_id: str
    earned: float
    possible: float
    correct: bool
    given: Any = None
    expected: Any = None
    feedback: str = ""
    needs_manual_review: bool = False

    @property
    def fraction(self) -> float:
        return self.earned / self.possible if self.possible else 0.0

    def to_dict(self) -> dict:
        data = asdict(self)
        data["fraction"] = round(self.fraction, 4)
        return data


@dataclass
class GradeResult:
    submission_id: str
    exam_id: str
    candidate_id: str
    results: list[QuestionResult] = field(default_factory=list)
    graded_at: str = field(default_factory=utcnow_iso)
    passing_percent: float = 50.0

    @property
    def earned(self) -> float:
        return sum(r.earned for r in self.results)

    @property
    def possible(self) -> float:
        return sum(r.possible for r in self.results)

    @property
    def percent(self) -> float:
        return percentage(self.earned, self.possible)

    @property
    def passed(self) -> bool:
        return self.percent >= self.passing_percent

    @property
    def letter(self) -> str:
        return letter_grade(self.percent)

    @property
    def pending_manual(self) -> list[str]:
        return [r.question_id for r in self.results if r.needs_manual_review]

    def result_for(self, question_id: str) -> QuestionResult | None:
        for r in self.results:
            if r.question_id == question_id:
                return r
        return None

    def to_dict(self) -> dict:
        return {
            "submission_id": self.submission_id, "exam_id": self.exam_id,
            "candidate_id": self.candidate_id, "graded_at": self.graded_at,
            "earned": round(self.earned, 4), "possible": round(self.possible, 4),
            "percent": round(self.percent, 2), "passed": self.passed,
            "letter": self.letter, "passing_percent": self.passing_percent,
            "pending_manual": self.pending_manual,
            "results": [r.to_dict() for r in self.results],
        }

    @classmethod
    def from_dict(cls, data: dict) -> "GradeResult":
        return cls(
            submission_id=str(data["submission_id"]), exam_id=str(data["exam_id"]),
            candidate_id=str(data["candidate_id"]),
            results=[QuestionResult(
                question_id=str(r["question_id"]), earned=float(r["earned"]),
                possible=float(r["possible"]), correct=bool(r["correct"]),
                given=r.get("given"), expected=r.get("expected"),
                feedback=str(r.get("feedback", "")),
                needs_manual_review=bool(r.get("needs_manual_review", False)),
            ) for r in data.get("results") or []],
            graded_at=str(data.get("graded_at") or utcnow_iso()),
            passing_percent=float(data.get("passing_percent", 50.0)),
        )
