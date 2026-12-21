import unittest

from exam_grading import exporters, importers, reporting, similarity
from exam_grading.anonymization import anonymize_grades, mask_identifier, pseudonym
from exam_grading.appeals import Appeal, AppealError, AppealStatus
from exam_grading.cli import main as cli_main
from exam_grading.grading import grade_many
from exam_grading.models import Question
from exam_grading.question_bank import Blueprint, QuestionBank
from exam_grading.sample_data import sample_exam, sample_submissions
from exam_grading.sessions import SessionError, SessionManager, shuffled_questions
from exam_grading.validation import ValidationError

QUESTION_CSV = """id,prompt,type,points,choices,correct_answer,accepted_answers,keywords,topic,difficulty,tolerance,explanation
q1,Capital of France?,multiple_choice,2,Paris|London,Paris,,,geography,easy,0,
q2,Pick primes,multiple_select,2,2|3|4,2|3,,,math,medium,0,
q3,Sky is blue,true_false,1,,true,,,science,easy,0,
q4,10% of 50,numeric,1,,5,,,math,easy,0.1,
q5,Plant food process,short_text,1,,,photosynthesis,photosynthesis,science,medium,0,
"""


class TestImportExport(unittest.TestCase):
    def test_questions_from_csv(self):
        questions = importers.questions_from_csv(QUESTION_CSV)
        self.assertEqual(len(questions), 5)
        self.assertEqual(questions[1].correct_answer, ["2", "3"])
        self.assertIs(questions[2].correct_answer, True)
        exam = importers.exam_from_csv(QUESTION_CSV, title="CSV exam")
        self.assertEqual(exam.total_points, 7)

    def test_exam_json_round_trip_via_importer(self):
        exam = sample_exam()
        text = exporters.exam_to_json(exam)
        imported = importers.exam_from_json(text)
        self.assertEqual(imported.id, exam.id)
        with self.assertRaises(ValidationError):
            importers.exam_from_json("{not json")
        with self.assertRaises(ValidationError):
            importers.exam_from_json('{"title": "empty", "questions": []}')

    def test_submissions_from_csv(self):
        exam = importers.exam_from_csv(QUESTION_CSV, title="CSV exam")
        text = ("candidate_id,q1,q2,q3,q4,q5\n"
                "cand-1,Paris,2|3,true,5,photosynthesis\n"
                "cand-2,London,2,false,4,other\n")
        submissions = importers.submissions_from_csv(text, exam)
        self.assertEqual(len(submissions), 2)
        grades = grade_many(exam, submissions)
        self.assertEqual(grades[0].percent, 100)
        self.assertLess(grades[1].percent, 50)

    def test_exporters(self):
        exam = sample_exam()
        grades = grade_many(exam, sample_submissions())
        self.assertIn("candidate_id", exporters.grades_to_csv(grades))
        self.assertIn("cand-001", exporters.per_question_csv(exam, grades))
        self.assertIn("difficulty_index", exporters.item_analysis_csv(exam, grades))
        # questions CSV re-imports cleanly for objective types
        objective = [q for q in exam.questions if q.type.value != "essay"]
        from exam_grading.models import Exam
        mini = Exam(id="mini", title="mini", questions=objective)
        reimported = importers.questions_from_csv(exporters.questions_to_csv(mini))
        self.assertEqual(len(reimported), len(objective))


class TestReporting(unittest.TestCase):
    def setUp(self):
        self.exam = sample_exam()
        self.grades = grade_many(self.exam, sample_submissions())

    def test_markdown_reports(self):
        cohort = reporting.cohort_report_markdown(self.exam, self.grades)
        self.assertIn("Item analysis", cohort)
        self.assertIn("cand-001", cohort)
        candidate = reporting.candidate_report_markdown(self.exam, self.grades[0])
        self.assertIn("PASS", candidate)
        self.assertIn("Topic mastery", candidate)

    def test_html_escapes_and_answer_key(self):
        html_text = reporting.cohort_report_html(self.exam, self.grades)
        self.assertTrue(html_text.startswith("<!DOCTYPE html>"))
        key = reporting.answer_key_markdown(self.exam)
        self.assertIn("Paris", key)


class TestAppealsSessionsSimilarity(unittest.TestCase):
    def test_appeal_state_machine(self):
        appeal = Appeal.create("sub-1", "cand-1", "q1", "check please")
        appeal.start_review("rev")
        appeal.accept("rev", 2)
        self.assertEqual(appeal.status, AppealStatus.ACCEPTED)
        with self.assertRaises(AppealError):
            appeal.reject("rev")
        with self.assertRaises(AppealError):
            Appeal.create("s", "c", "q", "   ")
        round_trip = Appeal.from_dict(appeal.to_dict())
        self.assertEqual(round_trip.adjusted_points, 2)

    def test_session_attempt_limit_and_expiry(self):
        exam = sample_exam()  # max_attempts=2, 30 minutes
        now = [1000.0]
        manager = SessionManager(clock=lambda: now[0])
        first = manager.start(exam, "cand-1")
        submission = manager.submit(exam, first.id, {"q1": "Paris"})
        self.assertEqual(submission.attempt, 1)
        with self.assertRaises(SessionError):
            manager.submit(exam, first.id, {})
        second = manager.start(exam, "cand-1")
        now[0] += 31 * 60
        with self.assertRaises(SessionError):
            manager.submit(exam, second.id, {})
        with self.assertRaises(SessionError):
            manager.start(exam, "cand-1")  # attempts exhausted

    def test_shuffle_is_deterministic(self):
        exam = sample_exam()
        a = [q.id for q in shuffled_questions(exam, "seed-1")]
        b = [q.id for q in shuffled_questions(exam, "seed-1")]
        self.assertEqual(a, b)
        self.assertEqual(sorted(a), sorted(exam.question_ids))

    def test_similarity_screening(self):
        exam = sample_exam()
        flags = similarity.screen_submissions(exam, sample_submissions())
        self.assertEqual(len(flags), 1)
        self.assertEqual(flags[0]["similarity"], 1.0)
        self.assertAlmostEqual(
            similarity.combined_similarity("the quick brown fox jumps",
                                           "the quick brown fox jumps"), 1.0)
        self.assertLess(similarity.combined_similarity(
            "photosynthesis converts sunlight into energy",
            "the french revolution began in paris"), 0.3)

    def test_identical_objective_vectors(self):
        exam = sample_exam()
        subs = sample_submissions()
        clone = sample_submissions()[0]
        clone.id, clone.candidate_id = "sub-9", "cand-009"
        flags = similarity.identical_objective_answers(exam, [subs[0], clone, subs[1]])
        self.assertEqual(len(flags), 1)


class TestBankAndAnonymization(unittest.TestCase):
    def _bank(self):
        bank = QuestionBank()
        for i in range(6):
            bank.add(Question(id=f"m{i}", prompt=f"math {i}", type="numeric",
                              correct_answer=i, topic="math",
                              difficulty="easy" if i % 2 else "hard"))
        for i in range(4):
            bank.add(Question(id=f"s{i}", prompt=f"science {i}", type="true_false",
                              correct_answer=True, topic="science"))
        return bank

    def test_bank_filter_and_coverage(self):
        bank = self._bank()
        self.assertEqual(len(bank), 10)
        self.assertEqual(len(bank.filter(topic="math")), 6)
        self.assertEqual(bank.coverage()["by_topic"]["science"], 4)
        with self.assertRaises(ValueError):
            bank.add(Question(id="m0", prompt="dup", type="numeric", correct_answer=1))

    def test_blueprint_assembly_and_shortfall(self):
        bank = self._bank()
        exam, notes = bank.assemble("Assembled", Blueprint(
            topic_counts={"math": 3, "science": 2}), seed=42)
        self.assertEqual(len(exam.questions), 5)
        self.assertEqual(notes, [])
        exam2, notes2 = bank.assemble("Short", Blueprint(
            topic_counts={"math": 99}), seed=1)
        self.assertEqual(len(exam2.questions), 6)
        self.assertTrue(notes2)
        with self.assertRaises(ValidationError):
            bank.assemble("Bad", Blueprint(topic_counts={"math": 2}, total_questions=5))

    def test_pseudonyms_stable_and_distinct(self):
        self.assertEqual(pseudonym("cand-1", "key-a"), pseudonym("cand-1", "key-a"))
        self.assertNotEqual(pseudonym("cand-1", "key-a"), pseudonym("cand-1", "key-b"))
        self.assertNotEqual(pseudonym("cand-1", "key-a"), pseudonym("cand-2", "key-a"))
        with self.assertRaises(ValueError):
            pseudonym("cand-1", "")
        self.assertEqual(mask_identifier("cand-001"), "ca****01")

    def test_anonymize_grades(self):
        grades = grade_many(sample_exam(), sample_submissions())
        anon = anonymize_grades(grades, "key-a")
        self.assertTrue(all(g.candidate_id.startswith("cand-") for g in anon))
        self.assertNotIn("cand-001", [g.candidate_id for g in anon])
        self.assertEqual(anon[0].earned, grades[0].earned)


class TestCli(unittest.TestCase):
    def test_demo_runs(self):
        self.assertEqual(cli_main(["demo"]), 0)

    def test_validate_example(self):
        import pathlib
        example = pathlib.Path(__file__).resolve().parent.parent / "examples" / "exam.json"
        self.assertEqual(cli_main(["validate", str(example)]), 0)
        self.assertEqual(cli_main(["validate", "/nonexistent.json"]), 1)


if __name__ == "__main__":
    unittest.main()
