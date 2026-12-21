"""Command line interface.

Examples
--------
    python -m exam_grading.cli demo
    python -m exam_grading.cli --store ./data import-exam exam.json
    python -m exam_grading.cli --store ./data grade-all exam-sample subs.csv
    python -m exam_grading.cli --store ./data report exam-sample --format html -o r.html
    python -m exam_grading.cli validate exam.json
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import exporters, importers, reporting
from .api import ExamGradingService, NotFoundError
from .sample_data import sample_exam, sample_submissions
from .validation import ValidationError


def _read(path: str) -> str:
    return Path(path).read_text(encoding="utf-8")


def _emit(text: str, output: str | None) -> None:
    if output:
        Path(output).write_text(text, encoding="utf-8")
        print(f"wrote {output}")
    else:
        print(text, end="" if text.endswith("\n") else "\n")


def _service(args: argparse.Namespace) -> ExamGradingService:
    return ExamGradingService(args.store)


def cmd_demo(args: argparse.Namespace) -> int:
    service = ExamGradingService()
    exam = service.create_exam(sample_exam())
    for submission in sample_submissions():
        service.submit(submission)
    print(reporting.cohort_report_text(exam, service.grades_for_exam(exam.id)))
    print("Pending manual reviews:", service.pending_manual_reviews(exam.id))
    print("Similarity flags:", json.dumps(service.similarity_screen(exam.id), indent=2))
    return 0


def cmd_validate(args: argparse.Namespace) -> int:
    text = _read(args.file)
    if args.file.endswith(".csv"):
        exam = importers.exam_from_csv(text, title=args.title or "Imported exam")
    else:
        exam = importers.exam_from_json(text)
    print(f"valid: {exam.title!r} — {len(exam.questions)} questions, "
          f"{exam.total_points:g} points")
    return 0


def cmd_import_exam(args: argparse.Namespace) -> int:
    service = _service(args)
    text = _read(args.file)
    if args.file.endswith(".csv"):
        exam = importers.exam_from_csv(text, title=args.title or "Imported exam",
                                       exam_id=args.exam_id or "exam-imported")
    else:
        exam = importers.exam_from_json(text)
    service.create_exam(exam)
    print(f"imported exam {exam.id!r} ({len(exam.questions)} questions)")
    return 0


def cmd_grade_all(args: argparse.Namespace) -> int:
    service = _service(args)
    exam = service.get_exam(args.exam_id)
    text = _read(args.file)
    if args.file.endswith(".csv"):
        submissions = importers.submissions_from_csv(text, exam)
    else:
        submissions = importers.submissions_from_json(text)
    for submission in submissions:
        grade = service.submit(submission)
        print(f"{grade.candidate_id}: {grade.percent:.1f}% {grade.letter} "
              f"{'PASS' if grade.passed else 'FAIL'}")
    return 0


def cmd_report(args: argparse.Namespace) -> int:
    service = _service(args)
    _emit(service.cohort_report(args.exam_id, args.format), args.output)
    return 0


def cmd_analytics(args: argparse.Namespace) -> int:
    service = _service(args)
    print(json.dumps(service.analytics(args.exam_id), indent=2))
    return 0


def cmd_export_grades(args: argparse.Namespace) -> int:
    service = _service(args)
    grades = service.grades_for_exam(args.exam_id)
    text = (exporters.grades_to_csv(grades) if args.format == "csv"
            else exporters.grades_to_json(grades))
    _emit(text, args.output)
    return 0


def cmd_list_exams(args: argparse.Namespace) -> int:
    service = _service(args)
    for exam in service.list_exams():
        print(f"{exam.id}\t{exam.title}\t{len(exam.questions)} questions\t"
              f"{exam.total_points:g} points")
    return 0


def cmd_answer_key(args: argparse.Namespace) -> int:
    service = _service(args)
    _emit(reporting.answer_key_markdown(service.get_exam(args.exam_id)), args.output)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="exam-grading",
                                     description="Exam Grading Platform CLI")
    parser.add_argument("--store", default=None,
                        help="directory for JSON persistence (default: in-memory)")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("demo", help="run the built-in demo cohort").set_defaults(func=cmd_demo)

    p = sub.add_parser("validate", help="validate an exam JSON/CSV file")
    p.add_argument("file"); p.add_argument("--title", default=None)
    p.set_defaults(func=cmd_validate)

    p = sub.add_parser("import-exam", help="import an exam into the store")
    p.add_argument("file"); p.add_argument("--title", default=None)
    p.add_argument("--exam-id", default=None)
    p.set_defaults(func=cmd_import_exam)

    p = sub.add_parser("grade-all", help="grade submissions from JSON/CSV")
    p.add_argument("exam_id"); p.add_argument("file")
    p.set_defaults(func=cmd_grade_all)

    p = sub.add_parser("report", help="cohort report")
    p.add_argument("exam_id")
    p.add_argument("--format", choices=["markdown", "html", "text"], default="markdown")
    p.add_argument("-o", "--output", default=None)
    p.set_defaults(func=cmd_report)

    p = sub.add_parser("analytics", help="analytics JSON for an exam")
    p.add_argument("exam_id"); p.set_defaults(func=cmd_analytics)

    p = sub.add_parser("export-grades", help="export grades as CSV/JSON")
    p.add_argument("exam_id")
    p.add_argument("--format", choices=["csv", "json"], default="csv")
    p.add_argument("-o", "--output", default=None)
    p.set_defaults(func=cmd_export_grades)

    sub.add_parser("list-exams", help="list exams in the store").set_defaults(func=cmd_list_exams)

    p = sub.add_parser("answer-key", help="print the answer key")
    p.add_argument("exam_id"); p.add_argument("-o", "--output", default=None)
    p.set_defaults(func=cmd_answer_key)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except (ValidationError, NotFoundError, FileNotFoundError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
