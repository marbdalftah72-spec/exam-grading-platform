"""Human-readable reports: Markdown, plain text and standalone HTML."""
from __future__ import annotations

import html

from .analytics import full_analytics, candidate_topic_mastery
from .grading import rank_grades
from .models import Exam, GradeResult


def candidate_report_markdown(exam: Exam, grade: GradeResult) -> str:
    lines = [
        f"# Result — {exam.title}",
        "",
        f"- Candidate: `{grade.candidate_id}`",
        f"- Score: **{grade.earned:g} / {grade.possible:g}** ({grade.percent:.1f}%, grade {grade.letter})",
        f"- Outcome: **{'PASS' if grade.passed else 'FAIL'}** (pass mark {grade.passing_percent:g}%)",
    ]
    if grade.pending_manual:
        lines.append(f"- Awaiting manual review: {', '.join(grade.pending_manual)}")
    mastery = candidate_topic_mastery(exam, grade)
    if mastery:
        lines += ["", "## Topic mastery", ""]
        lines += [f"- {topic}: {pct:.1f}%" for topic, pct in mastery.items()]
    lines += ["", "## Per-question breakdown", "",
              "| Question | Topic | Earned | Possible | Feedback |",
              "|---|---|---:|---:|---|"]
    topic_of = {q.id: q.topic for q in exam.questions}
    for result in grade.results:
        feedback = result.feedback.replace("|", "/")
        lines.append(f"| {result.question_id} | {topic_of.get(result.question_id, '')} "
                     f"| {result.earned:g} | {result.possible:g} | {feedback} |")
    return "\n".join(lines) + "\n"


def cohort_report_markdown(exam: Exam, grades: list[GradeResult]) -> str:
    data = full_analytics(exam, grades)
    summary = data["summary"]
    lines = [
        f"# Cohort report — {exam.title}",
        "",
        f"- Submissions graded: {summary['count']}",
        f"- Mean {summary['mean']}% · median {summary['median']}% · "
        f"stdev {summary['stdev']} · range {summary['min']}–{summary['max']}%",
        f"- Pass rate: {summary['pass_rate']}% ({summary['passed']} passed, {summary['failed']} failed)",
        f"- Cronbach alpha: {data['cronbach_alpha']}",
        "",
        "## Letter distribution",
        "",
        "| " + " | ".join(data["letters"]) + " |",
        "|" + "---:|" * len(data["letters"]),
        "| " + " | ".join(str(v) for v in data["letters"].values()) + " |",
        "",
        "## Rankings",
        "",
        "| Rank | Candidate | Percent | Grade | Result |",
        "|---:|---|---:|---|---|",
    ]
    for rank, grade in rank_grades(grades):
        lines.append(f"| {rank} | {grade.candidate_id} | {grade.percent:.1f} "
                     f"| {grade.letter} | {'PASS' if grade.passed else 'FAIL'} |")
    lines += ["", "## Item analysis", "",
              "| Question | Topic | Difficulty | Discrimination | Flag |",
              "|---|---|---:|---:|---|"]
    for item in data["items"]:
        lines.append(f"| {item['question_id']} | {item['topic']} "
                     f"| {item['difficulty_index']:.2f} | {item['discrimination']:.2f} "
                     f"| {item['flag']} |")
    if data["at_risk"]:
        lines += ["", "## Near / below pass mark", ""]
        lines += [f"- {row['candidate_id']}: {row['percent']}% "
                  f"({row['gap_to_pass']:+.1f} vs pass mark)" for row in data["at_risk"]]
    return "\n".join(lines) + "\n"


def cohort_report_text(exam: Exam, grades: list[GradeResult]) -> str:
    data = full_analytics(exam, grades)
    s = data["summary"]
    lines = [f"Cohort report — {exam.title}", "=" * 40,
             f"Graded: {s['count']}  Mean: {s['mean']}%  Median: {s['median']}%",
             f"Pass rate: {s['pass_rate']}% ({s['passed']}/{s['count']})", ""]
    for rank, grade in rank_grades(grades):
        lines.append(f"{rank:>3}. {grade.candidate_id:<20} {grade.percent:6.1f}%  "
                     f"{grade.letter}  {'PASS' if grade.passed else 'FAIL'}")
    return "\n".join(lines) + "\n"


def cohort_report_html(exam: Exam, grades: list[GradeResult]) -> str:
    data = full_analytics(exam, grades)
    s = data["summary"]
    rows = "".join(
        f"<tr><td>{rank}</td><td>{html.escape(g.candidate_id)}</td>"
        f"<td>{g.percent:.1f}%</td><td>{g.letter}</td>"
        f"<td>{'PASS' if g.passed else 'FAIL'}</td></tr>"
        for rank, g in rank_grades(grades))
    items = "".join(
        f"<tr><td>{html.escape(i['question_id'])}</td><td>{html.escape(i['topic'])}</td>"
        f"<td>{i['difficulty_index']:.2f}</td><td>{i['discrimination']:.2f}</td>"
        f"<td>{html.escape(i['flag'])}</td></tr>" for i in data["items"])
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<title>{html.escape(exam.title)} — cohort report</title>
<style>body{{font-family:system-ui,sans-serif;margin:2rem;color:#1a1a1a}}
table{{border-collapse:collapse;margin:1rem 0}}td,th{{border:1px solid #ccc;padding:.35rem .7rem}}
th{{background:#f0f0f0;text-align:left}}</style></head><body>
<h1>{html.escape(exam.title)} — cohort report</h1>
<p>Graded {s['count']} · mean {s['mean']}% · median {s['median']}% ·
pass rate {s['pass_rate']}% · Cronbach alpha {data['cronbach_alpha']}</p>
<h2>Rankings</h2>
<table><tr><th>Rank</th><th>Candidate</th><th>Percent</th><th>Grade</th><th>Result</th></tr>
{rows}</table>
<h2>Item analysis</h2>
<table><tr><th>Question</th><th>Topic</th><th>Difficulty</th><th>Discrimination</th><th>Flag</th></tr>
{items}</table>
</body></html>
"""


def answer_key_markdown(exam: Exam) -> str:
    lines = [f"# Answer key — {exam.title}", ""]
    for index, q in enumerate(exam.questions, start=1):
        answer = q.correct_answer
        if q.accepted_answers:
            answer = " / ".join(q.accepted_answers)
        if isinstance(answer, (list, tuple, set)):
            answer = ", ".join(str(a) for a in answer)
        lines.append(f"{index}. **{q.id}** ({q.type.value}, {q.points:g} pts): {answer}")
        if q.explanation:
            lines.append(f"   - {q.explanation}")
    return "\n".join(lines) + "\n"
