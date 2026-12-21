"""Cohort analytics and classical item analysis.

Item statistics follow classical test theory:
* difficulty index p = mean fraction earned (1 = everyone correct).
* discrimination = Pearson correlation between item fraction and total
  percentage (point-biserial style); negative values flag a suspect item.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass

from .models import Exam, GradeResult
from .utils import mean, median, percentile, pearson, round2, stdev


@dataclass
class ItemStats:
    question_id: str
    topic: str
    attempts: int
    difficulty_index: float
    discrimination: float
    full_credit_rate: float
    zero_rate: float
    mean_earned: float
    possible: float

    @property
    def flag(self) -> str:
        if self.attempts == 0:
            return "no-data"
        if self.discrimination < 0:
            return "review: negative discrimination"
        if self.difficulty_index > 0.95:
            return "very easy"
        if self.difficulty_index < 0.2:
            return "very hard"
        if self.discrimination < 0.15:
            return "weak discrimination"
        return "ok"

    def to_dict(self) -> dict:
        return {"question_id": self.question_id, "topic": self.topic,
                "attempts": self.attempts,
                "difficulty_index": round(self.difficulty_index, 4),
                "discrimination": round(self.discrimination, 4),
                "full_credit_rate": round(self.full_credit_rate, 4),
                "zero_rate": round(self.zero_rate, 4),
                "mean_earned": round(self.mean_earned, 4),
                "possible": self.possible, "flag": self.flag}


def score_summary(grades: list[GradeResult]) -> dict:
    percents = [g.percent for g in grades]
    if not percents:
        return {"count": 0, "mean": 0.0, "median": 0.0, "stdev": 0.0, "min": 0.0,
                "max": 0.0, "pass_rate": 0.0, "passed": 0, "failed": 0,
                "p25": 0.0, "p75": 0.0, "p90": 0.0}
    passed = sum(1 for g in grades if g.passed)
    return {
        "count": len(grades),
        "mean": round2(mean(percents)), "median": round2(median(percents)),
        "stdev": round2(stdev(percents)),
        "min": round2(min(percents)), "max": round2(max(percents)),
        "p25": round2(percentile(percents, 25)),
        "p75": round2(percentile(percents, 75)),
        "p90": round2(percentile(percents, 90)),
        "passed": passed, "failed": len(grades) - passed,
        "pass_rate": round2(100.0 * passed / len(grades)),
    }


def letter_distribution(grades: list[GradeResult]) -> dict[str, int]:
    counter = Counter(g.letter for g in grades)
    return {letter: counter.get(letter, 0) for letter in "ABCDF"}


def score_histogram(grades: list[GradeResult], bucket_width: int = 10) -> dict[str, int]:
    if bucket_width <= 0 or 100 % bucket_width:
        raise ValueError("bucket_width must divide 100")
    buckets = {f"{start}-{start + bucket_width}": 0
               for start in range(0, 100, bucket_width)}
    for grade in grades:
        index = min(int(grade.percent // bucket_width), len(buckets) - 1)
        key = f"{index * bucket_width}-{(index + 1) * bucket_width}"
        buckets[key] += 1
    return buckets


def item_analysis(exam: Exam, grades: list[GradeResult]) -> list[ItemStats]:
    totals = [g.percent for g in grades]
    stats: list[ItemStats] = []
    for question in exam.questions:
        fractions, earned_values = [], []
        for grade in grades:
            result = grade.result_for(question.id)
            if result is not None:
                fractions.append(result.fraction)
                earned_values.append(result.earned)
        attempts = len(fractions)
        stats.append(ItemStats(
            question_id=question.id, topic=question.topic, attempts=attempts,
            difficulty_index=mean(fractions),
            discrimination=pearson(fractions, totals[:attempts]) if attempts == len(totals) else 0.0,
            full_credit_rate=(sum(1 for f in fractions if f >= 1.0) / attempts) if attempts else 0.0,
            zero_rate=(sum(1 for f in fractions if f <= 0.0) / attempts) if attempts else 0.0,
            mean_earned=mean(earned_values), possible=question.points))
    return stats


def topic_mastery(exam: Exam, grades: list[GradeResult]) -> dict[str, dict]:
    """Mean percentage earned per topic across the cohort."""
    earned: dict[str, float] = {}
    possible: dict[str, float] = {}
    topic_of = {q.id: q.topic for q in exam.questions}
    for grade in grades:
        for result in grade.results:
            topic = topic_of.get(result.question_id, "general")
            earned[topic] = earned.get(topic, 0.0) + result.earned
            possible[topic] = possible.get(topic, 0.0) + result.possible
    return {topic: {"earned": round2(earned[topic]), "possible": round2(possible[topic]),
                    "percent": round2(100.0 * earned[topic] / possible[topic]) if possible[topic] else 0.0}
            for topic in sorted(possible)}


def candidate_topic_mastery(exam: Exam, grade: GradeResult) -> dict[str, float]:
    topic_of = {q.id: q.topic for q in exam.questions}
    earned: dict[str, float] = {}
    possible: dict[str, float] = {}
    for result in grade.results:
        topic = topic_of.get(result.question_id, "general")
        earned[topic] = earned.get(topic, 0.0) + result.earned
        possible[topic] = possible.get(topic, 0.0) + result.possible
    return {t: round2(100.0 * earned[t] / possible[t]) if possible[t] else 0.0
            for t in sorted(possible)}


def cronbach_alpha(exam: Exam, grades: list[GradeResult]) -> float:
    """Internal-consistency reliability estimate (0..1-ish, can go negative)."""
    k = len(exam.questions)
    if k < 2 or len(grades) < 2:
        return 0.0
    from .utils import variance
    item_variances = []
    for question in exam.questions:
        values = []
        for grade in grades:
            result = grade.result_for(question.id)
            values.append(result.earned if result else 0.0)
        item_variances.append(variance(values))
    total_variance = variance([g.earned for g in grades])
    if total_variance == 0:
        return 0.0
    return round((k / (k - 1)) * (1 - sum(item_variances) / total_variance), 4)


def at_risk_candidates(grades: list[GradeResult], *, margin: float = 10.0) -> list[dict]:
    """Candidates who failed or passed within ``margin`` points of the line."""
    out = []
    for grade in grades:
        gap = grade.percent - grade.passing_percent
        if gap < margin:
            out.append({"candidate_id": grade.candidate_id,
                        "percent": round2(grade.percent),
                        "gap_to_pass": round2(gap), "passed": grade.passed})
    return sorted(out, key=lambda row: row["percent"])


def full_analytics(exam: Exam, grades: list[GradeResult]) -> dict:
    return {
        "exam_id": exam.id, "title": exam.title,
        "summary": score_summary(grades),
        "letters": letter_distribution(grades),
        "histogram": score_histogram(grades),
        "topics": topic_mastery(exam, grades),
        "items": [s.to_dict() for s in item_analysis(exam, grades)],
        "cronbach_alpha": cronbach_alpha(exam, grades),
        "at_risk": at_risk_candidates(grades),
    }
