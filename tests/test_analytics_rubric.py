import unittest

from exam_grading import analytics
from exam_grading.grading import grade_many
from exam_grading.models import Question
from exam_grading.rubric import (
    default_rubric, moderate, rubric_feedback, score_with_levels, score_with_points,
)
from exam_grading.sample_data import sample_exam, sample_submissions
from exam_grading.utils import letter_grade, median, percentile, slugify, stdev


class TestAnalytics(unittest.TestCase):
    def setUp(self):
        self.exam = sample_exam()
        self.grades = grade_many(self.exam, sample_submissions())

    def test_summary(self):
        s = analytics.score_summary(self.grades)
        self.assertEqual(s["count"], 4)
        self.assertEqual(s["passed"], 2)
        self.assertEqual(s["pass_rate"], 50.0)
        self.assertGreater(s["max"], s["min"])

    def test_empty_summary(self):
        self.assertEqual(analytics.score_summary([])["count"], 0)

    def test_letters_and_histogram(self):
        letters = analytics.letter_distribution(self.grades)
        self.assertEqual(sum(letters.values()), 4)
        self.assertEqual(letters["A"], 1)
        hist = analytics.score_histogram(self.grades)
        self.assertEqual(sum(hist.values()), 4)
        with self.assertRaises(ValueError):
            analytics.score_histogram(self.grades, bucket_width=7)

    def test_item_analysis(self):
        items = analytics.item_analysis(self.exam, self.grades)
        self.assertEqual(len(items), 6)
        q1 = items[0]
        self.assertEqual(q1.attempts, 4)
        self.assertAlmostEqual(q1.difficulty_index, 0.5)
        self.assertIn(q1.flag, {"ok", "weak discrimination", "review: negative discrimination"})

    def test_topic_mastery(self):
        topics = analytics.topic_mastery(self.exam, self.grades)
        self.assertIn("math", topics)
        self.assertTrue(all(0 <= v["percent"] <= 100 for v in topics.values()))
        mine = analytics.candidate_topic_mastery(self.exam, self.grades[0])
        self.assertEqual(mine["geography"], 100.0)

    def test_alpha_and_at_risk_and_full(self):
        alpha = analytics.cronbach_alpha(self.exam, self.grades)
        self.assertIsInstance(alpha, float)
        risk = analytics.at_risk_candidates(self.grades)
        self.assertTrue(all(r["percent"] < 60 for r in risk))
        full = analytics.full_analytics(self.exam, self.grades)
        for key in ("summary", "letters", "histogram", "topics", "items",
                    "cronbach_alpha", "at_risk"):
            self.assertIn(key, full)


class TestRubric(unittest.TestCase):
    def setUp(self):
        self.question = Question(id="e1", prompt="Discuss", type="essay", points=10,
                                 rubric=default_rubric(10))

    def test_default_rubric_sums_to_points(self):
        self.assertAlmostEqual(sum(c.max_points for c in default_rubric(10)), 10)
        self.assertAlmostEqual(sum(c.max_points for c in default_rubric(7)), 7)

    def test_score_with_levels(self):
        score = score_with_levels(self.question, {
            "content": "excellent", "analysis": "good",
            "structure": "fair", "language": "poor"}, grader_id="g1")
        self.assertGreater(score.total, 0)
        self.assertLess(score.total, 10)
        with self.assertRaises(ValueError):
            score_with_levels(self.question, {"content": "excellent"})
        with self.assertRaises(ValueError):
            score_with_levels(self.question, {
                "content": "superb", "analysis": "good",
                "structure": "fair", "language": "poor"})

    def test_score_with_points_clamps(self):
        score = score_with_points(self.question, {
            "content": 99, "analysis": 1, "structure": 1, "language": 1})
        content_max = self.question.rubric[0].max_points
        self.assertEqual(score.criterion_scores["content"], content_max)
        with self.assertRaises(ValueError):
            score_with_points(self.question, {"content": 1, "bogus": 1,
                                              "analysis": 1, "structure": 1, "language": 1})

    def test_moderation_flags_spread(self):
        low = score_with_points(self.question, {"content": 0, "analysis": 0,
                                                "structure": 0, "language": 0}, grader_id="a")
        high = score_with_points(self.question, {"content": 4, "analysis": 3,
                                                 "structure": 2, "language": 1}, grader_id="b")
        result = moderate([low, high], question_points=10)
        self.assertTrue(result["needs_adjudication"])
        self.assertEqual(result["mean_total"], 5.0)
        close = moderate([high, high], question_points=10)
        self.assertFalse(close["needs_adjudication"])

    def test_feedback_text(self):
        score = score_with_points(self.question, {"content": 3, "analysis": 2,
                                                  "structure": 1, "language": 1},
                                  comments={"content": "solid"})
        text = rubric_feedback(self.question, score)
        self.assertIn("content", text)
        self.assertIn("solid", text)


class TestUtils(unittest.TestCase):
    def test_stats_helpers(self):
        self.assertEqual(median([1, 3, 2]), 2)
        self.assertEqual(median([1, 2, 3, 4]), 2.5)
        self.assertEqual(percentile([0, 100], 50), 50)
        self.assertAlmostEqual(stdev([2, 2, 2]), 0)
        with self.assertRaises(ValueError):
            percentile([1], 101)

    def test_letter_and_slug(self):
        self.assertEqual([letter_grade(p) for p in (95, 85, 75, 65, 10)],
                         ["A", "B", "C", "D", "F"])
        self.assertEqual(slugify("Hello, World! 2026"), "hello-world-2026")


if __name__ == "__main__":
    unittest.main()
