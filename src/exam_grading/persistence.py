"""JSON-file persistence with atomic writes.

Layout inside the store directory:
    exams/<exam-id>.json
    submissions/<submission-id>.json
    grades/<submission-id>.json
    appeals/<appeal-id>.json
"""
from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

from .models import Exam, GradeResult, Submission


class StoreError(RuntimeError):
    pass


def _atomic_write(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=str(path.parent), suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2, sort_keys=True)
            handle.write("\n")
        os.replace(tmp_name, path)
    except BaseException:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def _read_json(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise StoreError(f"not found: {path.name}") from None
    except json.JSONDecodeError as exc:
        raise StoreError(f"corrupt JSON in {path}: {exc}") from exc


class JsonStore:
    def __init__(self, root: str | Path):
        self.root = Path(root)

    # -- generic helpers -------------------------------------------------
    def _path(self, kind: str, record_id: str) -> Path:
        safe = record_id.replace("/", "_").replace("\\", "_")
        return self.root / kind / f"{safe}.json"

    def _list_ids(self, kind: str) -> list[str]:
        folder = self.root / kind
        if not folder.exists():
            return []
        return sorted(p.stem for p in folder.glob("*.json"))

    def _delete(self, kind: str, record_id: str) -> bool:
        path = self._path(kind, record_id)
        if path.exists():
            path.unlink()
            return True
        return False

    # -- exams -----------------------------------------------------------
    def save_exam(self, exam: Exam) -> Exam:
        _atomic_write(self._path("exams", exam.id), exam.to_dict())
        return exam

    def load_exam(self, exam_id: str) -> Exam:
        return Exam.from_dict(_read_json(self._path("exams", exam_id)))

    def list_exams(self) -> list[str]:
        return self._list_ids("exams")

    def delete_exam(self, exam_id: str) -> bool:
        return self._delete("exams", exam_id)

    def exam_exists(self, exam_id: str) -> bool:
        return self._path("exams", exam_id).exists()

    # -- submissions -----------------------------------------------------
    def save_submission(self, submission: Submission) -> Submission:
        _atomic_write(self._path("submissions", submission.id), submission.to_dict())
        return submission

    def load_submission(self, submission_id: str) -> Submission:
        return Submission.from_dict(_read_json(self._path("submissions", submission_id)))

    def list_submissions(self, exam_id: str | None = None) -> list[Submission]:
        out = []
        for sid in self._list_ids("submissions"):
            submission = self.load_submission(sid)
            if exam_id is None or submission.exam_id == exam_id:
                out.append(submission)
        return out

    def delete_submission(self, submission_id: str) -> bool:
        return self._delete("submissions", submission_id)

    # -- grades ----------------------------------------------------------
    def save_grade(self, grade: GradeResult) -> GradeResult:
        _atomic_write(self._path("grades", grade.submission_id), grade.to_dict())
        return grade

    def load_grade(self, submission_id: str) -> GradeResult:
        return GradeResult.from_dict(_read_json(self._path("grades", submission_id)))

    def list_grades(self, exam_id: str | None = None) -> list[GradeResult]:
        out = []
        for sid in self._list_ids("grades"):
            grade = self.load_grade(sid)
            if exam_id is None or grade.exam_id == exam_id:
                out.append(grade)
        return out

    def delete_grade(self, submission_id: str) -> bool:
        return self._delete("grades", submission_id)

    # -- appeals (plain dicts; model lives in appeals.py) -----------------
    def save_appeal(self, appeal: dict) -> dict:
        _atomic_write(self._path("appeals", str(appeal["id"])), appeal)
        return appeal

    def load_appeal(self, appeal_id: str) -> dict:
        return _read_json(self._path("appeals", appeal_id))

    def list_appeals(self) -> list[dict]:
        return [self.load_appeal(aid) for aid in self._list_ids("appeals")]

    # -- whole-store -----------------------------------------------------
    def stats(self) -> dict:
        return {kind: len(self._list_ids(kind))
                for kind in ("exams", "submissions", "grades", "appeals")}

    def export_all(self) -> dict:
        return {
            "exams": [self.load_exam(eid).to_dict() for eid in self.list_exams()],
            "submissions": [s.to_dict() for s in self.list_submissions()],
            "grades": [g.to_dict() for g in self.list_grades()],
            "appeals": self.list_appeals(),
        }

    def import_all(self, payload: dict) -> dict:
        counts = {"exams": 0, "submissions": 0, "grades": 0, "appeals": 0}
        for data in payload.get("exams") or []:
            self.save_exam(Exam.from_dict(data)); counts["exams"] += 1
        for data in payload.get("submissions") or []:
            self.save_submission(Submission.from_dict(data)); counts["submissions"] += 1
        for data in payload.get("grades") or []:
            self.save_grade(GradeResult.from_dict(data)); counts["grades"] += 1
        for data in payload.get("appeals") or []:
            self.save_appeal(data); counts["appeals"] += 1
        return counts
