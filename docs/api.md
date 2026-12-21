# API reference

## Python service (`exam_grading.api.ExamGradingService`)

| Method | Description |
|---|---|
| `create_exam(exam_or_dict)` | Validate + store an exam |
| `get_exam(id)` / `list_exams()` / `delete_exam(id)` | Exam lookup |
| `add_question(exam_id, question_or_dict)` | Append a validated question |
| `submit(submission_or_dict, grade=True)` | Validate, store, grade |
| `grade(submission_id)` / `regrade_exam(exam_id)` | (Re)grade |
| `manual_grade(submission_id, question_id, points)` | Set essay/manual score |
| `rubric_grade(submission_id, question_id, levels=… \| points=…)` | Rubric scoring |
| `curve_exam(exam_id, add_percent=…, scale_to_max=…)` | Apply a curve |
| `pending_manual_reviews(exam_id)` | Essays awaiting a marker |
| `start_session(exam_id, candidate_id)` | Timed attempt; answers hidden, order shuffled if configured |
| `submit_session(exam_id, session_id, answers)` | Submit + grade a session |
| `file_appeal(submission_id, question_id, reason)` | Open a regrade appeal |
| `resolve_appeal(id, accept=…, reviewer_id=…, adjusted_points=…)` | Accept (adjusts grade) or reject |
| `analytics(exam_id)` | Summary, items, topics, alpha, at-risk |
| `cohort_report(exam_id, fmt)` / `candidate_report(submission_id)` | Markdown/HTML/text reports |
| `similarity_screen(exam_id, threshold)` | Free-text similarity flags |

Errors: `NotFoundError`, `ValidationError` (with `.problems` list),
`AppealError`, `SessionError`, `StoreError`.

## REST-style router (`handle_request(method, path, payload)`)

Returns `(status_code, dict)`. Routes:

```
GET    /health
GET    /exams
POST   /exams                              body: exam JSON
GET    /exams/{id}                         (answers hidden)
DELETE /exams/{id}
POST   /exams/{id}/questions               body: question JSON
POST   /exams/{id}/submissions             body: submission JSON -> grade
GET    /exams/{id}/grades
GET    /exams/{id}/analytics
POST   /exams/{id}/sessions                body: {"candidate_id": "…"}
GET    /grades/{submission_id}
POST   /appeals                            body: submission_id, question_id, reason
POST   /appeals/{id}/resolve               body: accept, reviewer_id, adjusted_points, note
```

Status codes: 200 ok, 201 created, 400 validation/state error, 404 unknown
route or record.
