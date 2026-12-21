import unittest

from exam_grading.grading import (
    apply_curve, grade_many, grade_question, grade_submission,
    keyword_coverage, rank_grades, best_attempt,
)
from exam_grading.models import Question, Submission
from exam_grading.sample_data import sample_exam, sample_submissions
from exam_grading.validation import validate_exam, validate_submission


def q(**kw):
    kw.setdefault("id", "q")
    kw.setdefault("prompt", "p")
    return Question(**kw)


class TestObjectiveGrading(unittest.TestCase):
    def test_mcq_correct(self):
        r = grade_question(q(type="multiple_choice", choices=["a", "b"], correct_answer="a", points=2), "a")
        self.assertEqual(r.earned, 2)
        self.assertTrue(r.correct)

    def test_mcq_wrong_and_blank(self):
        question = q(type="multiple_choice", choices=["a", "b"], correct_answer="a")
        self.assertEqual(grade_question(question, "b").earned, 0)
        self.assertEqual(grade_question(question, None).earned, 0)

    def test_negative_marking_only_when_answered(self):
        question = q(type="multiple_choice", choices=["a", "b"], correct_answer="a",
                     negative_marking=0.5)
        self.assertEqual(grade_question(question, "b").earned, -0.5)
        self.assertEqual(grade_question(question, "").earned, 0)

    def test_true_false_variants(self):
        question = q(type="true_false", correct_answer=True)
        for given in (True, "true", "Yes", 1):
            self.assertTrue(grade_question(question, given).correct, given)
        self.assertFalse(grade_question(question, "false").correct)
        self.assertFalse(grade_question(question, "maybe").correct)

    def test_numeric_tolerance_inclusive(self):
        question = q(type="numeric", correct_answer=10, tolerance=0.5)
        self.assertTrue(grade_question(question, 10.5).correct)
        self.assertTrue(grade_question(question, "9.6").correct)
        self.assertFalse(grade_question(question, 10.51).correct)
        self.assertFalse(grade_question(question, "ten").correct)

    def test_multiple_select_exact_and_partial(self):
        question = q(type="multiple_select", choices=["a", "b", "c"], correct_answer=["a", "b"], points=4)
        self.assertEqual(grade_question(question, ["b", "a"]).earned, 4)
        self.assertEqual(grade_question(question, ["a"]).earned, 2)
        self.assertEqual(grade_question(question, ["a", "c"]).earned, 0)  # hit - miss
        self.assertEqual(grade_question(question, []).earned, 0)

    def test_multiple_select_no_partial(self):
        question = q(type="multiple_select", choices=["a", "b"], correct_answer=["a", "b"],
                     partial_credit=False)
        self.assertEqual(grade_question(question, ["a"]).earned, 0)

    def test_short_text_normalized_and_keywords(self):
        question = q(type="short_text", accepted_answers=["New York"],
                     keywords=["hudson", "river"], points=2)
        self.assertTrue(grade_question(question, "  new york! ").correct)
        self.assertEqual(grade_question(question, "the hudson").earned, 1)
        self.assertEqual(grade_question(question, "boston").earned, 0)

    def test_keyword_coverage_phrase(self):
        self.assertEqual(keyword_coverage(["carbon dioxide", "oxygen"],
                                          "plants absorb carbon dioxide"), 0.5)
        self.assertEqual(keyword_coverage([], "anything"), 0.0)

    def test_essay_pending_and_manual(self):
        question = q(type="essay", points=10, keywords=["habitat"])
        pending = grade_question(question, "habitat loss is bad")
        self.assertTrue(pending.needs_manual_review)
        self.assertEqual(pending.earned, 0)
        graded = grade_question(question, "text", manual_score=7.5)
        self.assertEqual(graded.earned, 7.5)
        self.assertFalse(graded.needs_manual_review)
        self.assertEqual(grade_question(question, "t", manual_score=99).earned, 10)


class TestWholeExam(unittest.TestCase):
    def setUp(self):
        self.exam = sample_exam()
        self.submissions = sample_submissions()

    def test_sample_exam_valid(self):
        self.assertEqual(validate_exam(self.exam), [])
        self.assertEqual(self.exam.total_points, 21)

    def test_top_candidate(self):
        grade = grade_submission(self.exam, self.submissions[0])
        self.assertEqual(grade.earned, 19)
        self.assertTrue(grade.passed)
        self.assertEqual(grade.letter, "A")

    def test_blank_candidate_fails_with_pending(self):
        grade = grade_submission(self.exam, self.submissions[3])
        self.assertEqual(grade.earned, 0)
        self.assertFalse(grade.passed)
        self.assertEqual(grade.pending_manual, ["q6"])

    def test_grade_many_and_best(self):
        grades = grade_many(self.exam, self.submissions)
        self.assertEqual(len(grades), 4)
        self.assertEqual(best_attempt(grades).candidate_id, "cand-001")
        self.assertIsNone(best_attempt([]))

    def test_ranking_ties(self):
        grades = grade_many(self.exam, self.submissions)
        grades.append(grades[0])
        ranks = [rank for rank, _ in rank_grades(grades)]
        self.assertEqual(ranks[:2], [1, 1])
        self.assertEqual(ranks[2], 3)

    def test_curve_bonus_and_scale(self):
        grades = grade_many(self.exam, self.submissions)
        curved = apply_curve(grades, add_percent=10)
        self.assertGreater(curved[3].percent, grades[3].percent)
        self.assertLessEqual(max(g.percent for g in curved), 100)
        scaled = apply_curve(grades, scale_to_max=100)
        self.assertAlmostEqual(max(g.percent for g in scaled), 100, places=1)
        # originals untouched
        self.assertEqual(grades[0].earned, 19)

    def test_validation_catches_problems(self):
        bad = sample_exam()
        bad.questions[0].correct_answer = "Madrid"
        bad.passing_percent = 140
        problems = validate_exam(bad)
        self.assertTrue(any("correct_answer" in p for p in problems))
        self.assertTrue(any("passing_percent" in p for p in problems))

    def test_submission_validation(self):
        sub = Submission.create(self.exam.id, "cand-x", {"nope": 1}, attempt=99)
        problems = validate_submission(self.exam, sub)
        self.assertTrue(any("unknown question" in p for p in problems))
        self.assertTrue(any("max_attempts" in p for p in problems))

    def test_model_round_trip(self):
        from exam_grading.models import Exam, GradeResult
        exam2 = Exam.from_dict(self.exam.to_dict())
        self.assertEqual(exam2.total_points, 21)
        self.assertEqual(exam2.questions[5].rubric_max, 10)
        grade = grade_submission(self.exam, self.submissions[0])
        grade2 = GradeResult.from_dict(grade.to_dict())
        self.assertEqual(grade2.earned, grade.earned)
        self.assertEqual(grade2.percent, grade.percent)

    def test_public_exam_hides_answers(self):
        public = self.exam.to_dict(include_answers=False)
        for question in public["questions"]:
            self.assertNotIn("correct_answer", question)


if __name__ == "__main__":
    unittest.main()
