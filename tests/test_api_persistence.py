import tempfile
import unittest
from pathlib import Path

from exam_grading.api import ExamGradingService, NotFoundError
from exam_grading.persistence import JsonStore, StoreError
from exam_grading.sample_data import sample_exam, sample_submissions
from exam_grading.validation import ValidationError


class TestService(unittest.TestCase):
    def setUp(self):
        self.service = ExamGradingService()
        self.exam = self.service.create_exam(sample_exam())

    def test_create_and_get(self):
        self.assertEqual(self.service.get_exam(self.exam.id).title, self.exam.title)
        self.assertEqual(len(self.service.list_exams()), 1)
        with self.assertRaises(NotFoundError):
            self.service.get_exam("missing")

    def test_invalid_exam_rejected(self):
        bad = sample_exam()
        bad.id = "bad"
        bad.questions = []
        with self.assertRaises(ValidationError):
            self.service.create_exam(bad)

    def test_submit_and_grade_flow(self):
        grade = self.service.submit(sample_submissions()[0])
        self.assertTrue(grade.passed)
        self.assertEqual(self.service.get_grade(grade.submission_id).earned, 19)
        self.assertEqual(len(self.service.grades_for_exam(self.exam.id)), 1)

    def test_manual_and_rubric_grade(self):
        grade = self.service.submit(sample_submissions()[1])
        self.assertEqual(grade.pending_manual, ["q6"])
        self.assertEqual(len(self.service.pending_manual_reviews(self.exam.id)), 1)
        updated = self.service.manual_grade(grade.submission_id, "q6", 5)
        self.assertEqual(updated.pending_manual, [])
        with self.assertRaises(ValidationError):
            self.service.manual_grade(grade.submission_id, "q6", 50)
        rubric = self.service.rubric_grade(
            grade.submission_id, "q6",
            levels={"content": "good", "analysis": "good",
                    "structure": "fair", "language": "fair"})
        self.assertGreater(rubric.result_for("q6").earned, 0)

    def test_add_question_rolls_back_on_invalid(self):
        with self.assertRaises(ValidationError):
            self.service.add_question(self.exam.id, {
                "id": "qx", "prompt": "?", "type": "multiple_choice",
                "choices": ["a"], "correct_answer": "z"})
        self.assertIsNone(self.service.get_exam(self.exam.id).get_question("qx"))
        self.service.add_question(self.exam.id, {
            "id": "q7", "prompt": "2+2?", "type": "numeric", "correct_answer": 4})
        self.assertIsNotNone(self.service.get_exam(self.exam.id).get_question("q7"))

    def test_appeal_flow_accept_adjusts_grade(self):
        grade = self.service.submit(sample_submissions()[1])
        appeal = self.service.file_appeal(grade.submission_id, "q4", "rounding")
        before = grade.earned
        self.service.resolve_appeal(appeal.id, accept=True, reviewer_id="rev-1",
                                    adjusted_points=2, note="agreed")
        after = self.service.get_grade(grade.submission_id)
        self.assertEqual(after.earned, before + 2)
        self.assertEqual(self.service.list_appeals("accepted")[0].id, appeal.id)

    def test_appeal_reject_keeps_grade(self):
        grade = self.service.submit(sample_submissions()[0])
        appeal = self.service.file_appeal(grade.submission_id, "q1", "please")
        self.service.resolve_appeal(appeal.id, accept=False, reviewer_id="rev-1")
        self.assertEqual(self.service.get_grade(grade.submission_id).earned, grade.earned)

    def test_session_flow_hides_answers(self):
        started = self.service.start_session(self.exam.id, "cand-new")
        for question in started["exam"]["questions"]:
            self.assertNotIn("correct_answer", question)
        grade = self.service.submit_session(
            self.exam.id, started["session"]["id"],
            {"q1": "Paris", "q2": ["2", "3"], "q3": True, "q4": 30, "q5": "photosynthesis"})
        self.assertGreater(grade.percent, 50)

    def test_reports_and_analytics(self):
        for submission in sample_submissions():
            self.service.submit(submission)
        self.assertIn("Cohort report", self.service.cohort_report(self.exam.id))
        self.assertIn("<html", self.service.cohort_report(self.exam.id, "html"))
        self.assertIn("cand-001", self.service.candidate_report("sub-1"))
        self.assertEqual(self.service.analytics(self.exam.id)["summary"]["count"], 4)
        with self.assertRaises(ValidationError):
            self.service.cohort_report(self.exam.id, "pdf")


class TestRouter(unittest.TestCase):
    def setUp(self):
        self.service = ExamGradingService()

    def test_health_and_crud(self):
        status, body = self.service.handle_request("GET", "/health")
        self.assertEqual((status, body["status"]), (200, "ok"))
        status, body = self.service.handle_request("POST", "/exams", sample_exam().to_dict())
        self.assertEqual(status, 201)
        status, body = self.service.handle_request("GET", "/exams/exam-sample")
        self.assertEqual(status, 200)
        self.assertNotIn("correct_answer", body["exam"]["questions"][0])
        status, _ = self.service.handle_request("DELETE", "/exams/exam-sample")
        self.assertEqual(status, 200)
        status, _ = self.service.handle_request("GET", "/exams/exam-sample")
        self.assertEqual(status, 404)

    def test_submit_analytics_appeal_routes(self):
        self.service.handle_request("POST", "/exams", sample_exam().to_dict())
        sub = sample_submissions()[0].to_dict()
        status, body = self.service.handle_request(
            "POST", "/exams/exam-sample/submissions", sub)
        self.assertEqual(status, 201)
        self.assertTrue(body["grade"]["passed"])
        status, body = self.service.handle_request("GET", "/exams/exam-sample/analytics")
        self.assertEqual(body["analytics"]["summary"]["count"], 1)
        status, body = self.service.handle_request("POST", "/appeals", {
            "submission_id": "sub-1", "question_id": "q6", "reason": "recheck"})
        self.assertEqual(status, 201)
        appeal_id = body["appeal"]["id"]
        status, body = self.service.handle_request(
            "POST", f"/appeals/{appeal_id}/resolve",
            {"accept": True, "reviewer_id": "r", "adjusted_points": 10})
        self.assertEqual(body["appeal"]["status"], "accepted")

    def test_router_errors(self):
        status, body = self.service.handle_request("GET", "/nope")
        self.assertEqual(status, 404)
        status, body = self.service.handle_request("POST", "/exams", {"title": "x"})
        self.assertEqual(status, 400)
        self.assertIn("problems", body)


class TestPersistence(unittest.TestCase):
    def test_store_round_trip_and_reload(self):
        with tempfile.TemporaryDirectory() as tmp:
            service = ExamGradingService(store=tmp)
            service.create_exam(sample_exam())
            service.submit(sample_submissions()[0])
            reloaded = ExamGradingService(store=tmp)
            self.assertEqual(len(reloaded.list_exams()), 1)
            self.assertEqual(reloaded.get_grade("sub-1").earned, 19)
            self.assertTrue((Path(tmp) / "exams" / "exam-sample.json").exists())

    def test_store_export_import_and_stats(self):
        with tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryDirectory() as tmp2:
            store = JsonStore(tmp)
            store.save_exam(sample_exam())
            payload = store.export_all()
            counts = JsonStore(tmp2).import_all(payload)
            self.assertEqual(counts["exams"], 1)
            self.assertEqual(store.stats()["exams"], 1)
            self.assertTrue(store.delete_exam("exam-sample"))
            self.assertFalse(store.delete_exam("exam-sample"))

    def test_missing_record_raises_store_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(StoreError):
                JsonStore(tmp).load_exam("missing")


if __name__ == "__main__":
    unittest.main()
