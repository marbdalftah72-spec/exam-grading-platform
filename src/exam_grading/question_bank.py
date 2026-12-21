"""Question bank and blueprint-driven exam assembly.

A blueprint states how many questions (or points) each topic/difficulty
should contribute; assembly picks deterministically (seeded) from the bank
and reports any shortfall instead of silently producing a skewed exam.
"""
from __future__ import annotations

import random
from collections import Counter
from dataclasses import dataclass, field

from .models import Exam, Question
from .utils import new_id
from .validation import ValidationError, validate_question


@dataclass
class Blueprint:
    topic_counts: dict[str, int] = field(default_factory=dict)
    difficulty_counts: dict[str, int] = field(default_factory=dict)
    total_questions: int | None = None

    def validate(self) -> list[str]:
        problems = []
        for label, counts in (("topic", self.topic_counts),
                              ("difficulty", self.difficulty_counts)):
            for key, count in counts.items():
                if count < 0:
                    problems.append(f"{label} count for {key!r} must not be negative")
        if self.total_questions is not None and self.total_questions < 1:
            problems.append("total_questions must be positive")
        if self.topic_counts and self.total_questions is not None and \
                sum(self.topic_counts.values()) != self.total_questions:
            problems.append("topic counts must sum to total_questions")
        return problems


class QuestionBank:
    def __init__(self, questions: list[Question] | None = None):
        self._questions: dict[str, Question] = {}
        for question in questions or []:
            self.add(question)

    def add(self, question: Question) -> Question:
        problems = validate_question(question)
        if problems:
            raise ValidationError(problems)
        if question.id in self._questions:
            raise ValueError(f"duplicate question id {question.id!r}")
        self._questions[question.id] = question
        return question

    def remove(self, question_id: str) -> bool:
        return self._questions.pop(question_id, None) is not None

    def get(self, question_id: str) -> Question | None:
        return self._questions.get(question_id)

    def __len__(self) -> int:
        return len(self._questions)

    def all(self) -> list[Question]:
        return [self._questions[k] for k in sorted(self._questions)]

    def filter(self, *, topic: str | None = None, difficulty: str | None = None,
               type: str | None = None, search: str | None = None) -> list[Question]:
        out = self.all()
        if topic:
            out = [q for q in out if q.topic == topic]
        if difficulty:
            out = [q for q in out if q.difficulty == difficulty]
        if type:
            out = [q for q in out if q.type.value == type]
        if search:
            needle = search.lower()
            out = [q for q in out if needle in q.prompt.lower()]
        return out

    def coverage(self) -> dict:
        return {
            "total": len(self),
            "by_topic": dict(Counter(q.topic for q in self.all())),
            "by_difficulty": dict(Counter(q.difficulty for q in self.all())),
            "by_type": dict(Counter(q.type.value for q in self.all())),
        }

    def assemble(self, title: str, blueprint: Blueprint, *, seed: int | str = 0,
                 exam_id: str | None = None, **exam_kwargs) -> tuple[Exam, list[str]]:
        """Build an exam from the blueprint; returns (exam, shortfall notes)."""
        problems = blueprint.validate()
        if problems:
            raise ValidationError(problems)
        rng = random.Random(str(seed))
        pool = self.all()
        rng.shuffle(pool)
        selected: list[Question] = []
        notes: list[str] = []

        def take(candidates: list[Question], count: int, label: str) -> None:
            chosen = [q for q in candidates if q not in selected][:count]
            selected.extend(chosen)
            if len(chosen) < count:
                notes.append(f"{label}: wanted {count}, only {len(chosen)} available")

        if blueprint.topic_counts:
            for topic, count in sorted(blueprint.topic_counts.items()):
                take([q for q in pool if q.topic == topic], count, f"topic {topic!r}")
        elif blueprint.total_questions:
            take(pool, blueprint.total_questions, "total")

        # Difficulty targets are checked (and topped up where possible).
        if blueprint.difficulty_counts:
            have = Counter(q.difficulty for q in selected)
            for difficulty, count in sorted(blueprint.difficulty_counts.items()):
                missing = count - have.get(difficulty, 0)
                if missing > 0:
                    extras = [q for q in pool
                              if q.difficulty == difficulty and q not in selected]
                    if blueprint.topic_counts:
                        notes.append(
                            f"difficulty {difficulty!r}: short by {missing} "
                            "(topic blueprint takes precedence)")
                    else:
                        take(extras, missing, f"difficulty {difficulty!r}")
        if not selected:
            raise ValidationError(["blueprint selected no questions"])
        exam = Exam(id=exam_id or new_id("exam"), title=title,
                    questions=selected, **exam_kwargs)
        return exam, notes
