"""Rubric-based manual grading for constructed-response questions."""
from __future__ import annotations

from dataclasses import dataclass, field

from .models import Question, RubricCriterion
from .utils import clamp


@dataclass
class RubricScore:
    question_id: str
    criterion_scores: dict[str, float] = field(default_factory=dict)
    comments: dict[str, str] = field(default_factory=dict)
    grader_id: str = ""

    @property
    def total(self) -> float:
        return sum(self.criterion_scores.values())

    def to_dict(self) -> dict:
        return {"question_id": self.question_id,
                "criterion_scores": dict(self.criterion_scores),
                "comments": dict(self.comments), "grader_id": self.grader_id,
                "total": round(self.total, 4)}


def default_rubric(points: float) -> list[RubricCriterion]:
    """A generic 4-criterion rubric splitting ``points`` evenly-ish."""
    content = round(points * 0.4, 2)
    analysis = round(points * 0.3, 2)
    structure = round(points * 0.2, 2)
    language = round(points - content - analysis - structure, 2)
    levels = {"excellent": 1.0, "good": 0.75, "fair": 0.5, "poor": 0.25, "missing": 0.0}
    return [
        RubricCriterion("content", content, "Accuracy and completeness", dict(levels)),
        RubricCriterion("analysis", analysis, "Reasoning and evidence", dict(levels)),
        RubricCriterion("structure", structure, "Organisation and coherence", dict(levels)),
        RubricCriterion("language", language, "Clarity of expression", dict(levels)),
    ]


def score_with_levels(question: Question, level_choices: dict[str, str],
                      grader_id: str = "") -> RubricScore:
    """Score by picking a named level per criterion, e.g. {"content": "good"}."""
    scores: dict[str, float] = {}
    for criterion in question.rubric:
        level = level_choices.get(criterion.name)
        if level is None:
            raise ValueError(f"missing level for criterion {criterion.name!r}")
        if level not in criterion.levels:
            raise ValueError(
                f"unknown level {level!r} for {criterion.name!r}; "
                f"expected one of {sorted(criterion.levels)}")
        scores[criterion.name] = round(criterion.max_points * criterion.levels[level], 4)
    unknown = set(level_choices) - {c.name for c in question.rubric}
    if unknown:
        raise ValueError(f"unknown criteria: {sorted(unknown)}")
    return RubricScore(question.id, scores, grader_id=grader_id)


def score_with_points(question: Question, points: dict[str, float],
                      comments: dict[str, str] | None = None,
                      grader_id: str = "") -> RubricScore:
    """Score by awarding raw points per criterion (clamped to each max)."""
    scores: dict[str, float] = {}
    for criterion in question.rubric:
        if criterion.name not in points:
            raise ValueError(f"missing points for criterion {criterion.name!r}")
        scores[criterion.name] = clamp(float(points[criterion.name]), 0.0, criterion.max_points)
    unknown = set(points) - {c.name for c in question.rubric}
    if unknown:
        raise ValueError(f"unknown criteria: {sorted(unknown)}")
    return RubricScore(question.id, scores, dict(comments or {}), grader_id)


def moderate(scores: list[RubricScore], *, tolerance_fraction: float = 0.15,
             question_points: float | None = None) -> dict:
    """Compare multiple graders; flag when spread exceeds tolerance.

    Returns mean total, spread, and whether adjudication is required.
    """
    if not scores:
        raise ValueError("at least one rubric score is required")
    totals = [s.total for s in scores]
    mean_total = sum(totals) / len(totals)
    spread = max(totals) - min(totals)
    base = question_points if question_points else (max(totals) or 1.0)
    return {
        "graders": [s.grader_id for s in scores],
        "totals": [round(t, 4) for t in totals],
        "mean_total": round(mean_total, 4),
        "spread": round(spread, 4),
        "needs_adjudication": spread > tolerance_fraction * base,
    }


def rubric_feedback(question: Question, score: RubricScore) -> str:
    lines = [f"Rubric feedback for {question.id} (total {score.total:g}/{question.points:g}):"]
    for criterion in question.rubric:
        earned = score.criterion_scores.get(criterion.name, 0.0)
        line = f"- {criterion.name}: {earned:g}/{criterion.max_points:g}"
        if criterion.name in score.comments:
            line += f" — {score.comments[criterion.name]}"
        lines.append(line)
    return "\n".join(lines)
