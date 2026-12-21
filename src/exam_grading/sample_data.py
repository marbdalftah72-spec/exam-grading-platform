"""Deterministic sample exam + cohort used by the CLI demo and tests."""
from __future__ import annotations

from .models import Exam, Question, Submission
from .rubric import default_rubric


def sample_exam() -> Exam:
    return Exam(
        id="exam-sample", title="General Knowledge Check", subject="mixed",
        description="Demo exam covering every question type.",
        passing_percent=50.0, time_limit_minutes=30, max_attempts=2,
        tags=["demo"],
        questions=[
            Question(id="q1", prompt="What is the capital of France?",
                     type="multiple_choice", points=2,
                     choices=["Paris", "London", "Rome", "Berlin"],
                     correct_answer="Paris", topic="geography", difficulty="easy",
                     explanation="Paris is the capital of France."),
            Question(id="q2", prompt="Select all prime numbers.",
                     type="multiple_select", points=4,
                     choices=["2", "3", "4", "9"], correct_answer=["2", "3"],
                     topic="math", difficulty="medium"),
            Question(id="q3", prompt="Water boils at 100°C at sea level.",
                     type="true_false", points=1, correct_answer=True,
                     topic="science", difficulty="easy"),
            Question(id="q4", prompt="What is 15% of 200?", type="numeric",
                     points=2, correct_answer=30, tolerance=0.01,
                     topic="math", difficulty="easy"),
            Question(id="q5", prompt="Name the process plants use to make food.",
                     type="short_text", points=2,
                     accepted_answers=["photosynthesis"], keywords=["photosynthesis"],
                     topic="science", difficulty="medium"),
            Question(id="q6", prompt="Discuss one cause and one effect of deforestation.",
                     type="essay", points=10, topic="environment", difficulty="hard",
                     keywords=["habitat", "carbon", "erosion", "climate"],
                     rubric=default_rubric(10)),
        ])


def sample_submissions() -> list[Submission]:
    essay_good = ("Deforestation destroys habitat for many species and releases "
                  "carbon stored in trees, which worsens climate change and "
                  "increases soil erosion after rainfall.")
    return [
        Submission(id="sub-1", exam_id="exam-sample", candidate_id="cand-001",
                   answers={"q1": "Paris", "q2": ["2", "3"], "q3": True, "q4": 30,
                            "q5": "Photosynthesis", "q6": essay_good},
                   manual_scores={"q6": 8.0}, duration_seconds=900),
        Submission(id="sub-2", exam_id="exam-sample", candidate_id="cand-002",
                   answers={"q1": "London", "q2": ["2", "4"], "q3": True, "q4": 25,
                            "q5": "respiration", "q6": "Trees are cut down."},
                   duration_seconds=1200),
        Submission(id="sub-3", exam_id="exam-sample", candidate_id="cand-003",
                   answers={"q1": "Paris", "q2": ["2"], "q3": False, "q4": 30.0,
                            "q5": "photosynthesis", "q6": essay_good},
                   manual_scores={"q6": 7.0}, duration_seconds=1000),
        Submission(id="sub-4", exam_id="exam-sample", candidate_id="cand-004",
                   answers={"q1": "Rome", "q2": [], "q3": False, "q4": 0,
                            "q5": "", "q6": ""},
                   duration_seconds=300),
    ]
