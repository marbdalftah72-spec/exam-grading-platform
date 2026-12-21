"""Exam Grading Platform.

A dependency-free (Python standard library only) platform for authoring
exams, collecting submissions, auto-grading objective questions, applying
rubrics to constructed-response questions, analysing item quality, handling
regrade appeals, detecting answer similarity, and producing reports.

Public entry points
-------------------
* :class:`exam_grading.api.ExamGradingService` -- API-like service facade.
* ``python -m exam_grading.cli`` -- command line interface.
* The individual subsystem modules (models, grading, analytics, ...).
"""

from .models import Exam, Question, QuestionType, Submission, GradeResult, QuestionResult
from .api import ExamGradingService
from .validation import ValidationError

__version__ = "1.0.0"
__all__ = [
    "Exam",
    "Question",
    "QuestionType",
    "Submission",
    "GradeResult",
    "QuestionResult",
    "ExamGradingService",
    "ValidationError",
    "__version__",
]
