# Exam Grading Platform

Author: Ammar — AI Engineer

A runnable, **Python-standard-library-only** platform for authoring
exams, collecting submissions, auto-grading objective questions, applying
rubrics to essays, analysing cohort and item quality, handling regrade
appeals, screening answer similarity, and producing reports.

No third-party dependencies. Python 3.10+.

## Quick start

```bash
cd project70-exam-grading-platform
PYTHONPATH=src python3 -m exam_grading.cli demo
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

## Subsystems (18 modules in `src/exam_grading/`)

| Module | Responsibility |
|---|---|
| `models` | `Exam`, `Question` (6 types), `Submission`, `GradeResult`, rubric criteria; JSON round-trip |
| `validation` | Collect-all validation for exams, questions, submissions |
| `grading` | Auto-grading: MCQ, multiple-select partial credit, true/false, numeric tolerance, short-text keywords, essay manual flow, negative marking, curving, ranking |
| `rubric` | Level/point rubric scoring, multi-grader moderation, feedback text |
| `analytics` | Score summary, letters, histogram, item difficulty/discrimination, topic mastery, Cronbach alpha, at-risk list |
| `question_bank` | Validated question pool, coverage stats, blueprint-driven exam assembly with shortfall notes |
| `sessions` | Attempt limits, timing/expiry, autosave drafts, deterministic per-candidate shuffling |
| `appeals` | Regrade appeal state machine; accepted appeals adjust grades |
| `similarity` | Token/shingle Jaccard + cosine screening of free-text answers; identical objective vectors |
| `anonymization` | Keyed-hash pseudonyms for blind marking, identifier masking |
| `persistence` | Atomic JSON file store (exams/submissions/grades/appeals), export/import whole store |
| `importers` | Exam/question/submission import from JSON and CSV |
| `exporters` | Grades, per-question matrix, questions, item analysis to CSV/JSON |
| `reporting` | Candidate & cohort reports in Markdown, text, standalone HTML; answer key |
| `api` | `ExamGradingService` facade + transport-agnostic REST-style `handle_request` router |
| `cli` | `demo`, `validate`, `import-exam`, `grade-all`, `report`, `analytics`, `export-grades`, `list-exams`, `answer-key` |
| `sample_data` | Deterministic demo exam + cohort |
| `utils` | Statistics, text normalisation, ids, formatting |

## Library usage

```python
from exam_grading import ExamGradingService
from exam_grading.sample_data import sample_exam, sample_submissions

service = ExamGradingService(store="./data")   # omit store for in-memory
exam = service.create_exam(sample_exam())
for submission in sample_submissions():
    grade = service.submit(submission)
    print(grade.candidate_id, grade.percent, grade.letter, grade.passed)

print(service.cohort_report(exam.id, "markdown"))
print(service.analytics(exam.id)["summary"])
status, body = service.handle_request("GET", f"/exams/{exam.id}/analytics")
```

## CLI usage

```bash
export PYTHONPATH=src
python3 -m exam_grading.cli validate examples/exam.json
python3 -m exam_grading.cli --store ./data import-exam examples/exam.json
python3 -m exam_grading.cli --store ./data grade-all exam-sample examples/submissions.csv
python3 -m exam_grading.cli --store ./data report exam-sample --format html -o report.html
python3 -m exam_grading.cli --store ./data export-grades exam-sample --format csv
python3 -m exam_grading.cli --store ./data analytics exam-sample
```

## Design notes

- **Essays are never silently auto-graded.** They are flagged
  `needs_manual_review` (with a keyword triage estimate in the feedback)
  until a manual or rubric score is applied.
- **Similarity is a screening flag**, never proof of misconduct; short
  answers are excluded from screening.
- **Validation collects all problems** so authors fix everything in one pass.
- **Persistence writes are atomic** (temp file + rename).

See `docs/` for architecture, the API reference, data formats, and the
grading rules in detail.

## Tests

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

## License

MIT — see [LICENSE](LICENSE).

---

## 🖼️ Project Snapshot

![Exam Grading Platform cover](https://capsule-render.vercel.app/api?type=waving&color=0:0f2027,50:203a43,100:2c5364&height=160&section=header&text=Exam%20Grading&fontSize=38&fontColor=ffffff&animation=fadeIn)

![Exam Grading Platform repository card](https://github-readme-stats.vercel.app/api/pin/?username=marbdalftah72-spec&repo=exam-grading-platform&theme=tokyonight&hide_border=true)

[🌐 Portfolio](https://marbdalftah72-spec.github.io/portfolio/) · [💼 LinkedIn](https://www.linkedin.com/in/ammar-abdelfttah-4279b0325/) · [🐙 GitHub Profile](https://github.com/marbdalftah72-spec)
