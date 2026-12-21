# Data formats

## Exam JSON

See `examples/exam.json`. Question `type` is one of `multiple_choice`,
`multiple_select`, `true_false`, `numeric`, `short_text`, `essay`.

Key question fields: `id`, `prompt`, `points`, `choices`, `correct_answer`
(string / list / boolean / number by type), `accepted_answers`, `keywords`,
`tolerance` (numeric), `partial_credit`, `negative_marking`, `topic`,
`difficulty` (`easy|medium|hard`), `explanation`, `rubric`
(list of `{name, max_points, description, levels}`; max points must sum to
the question points).

Exam fields: `id`, `title`, `description`, `subject`, `passing_percent`,
`time_limit_minutes`, `max_attempts`, `shuffle_questions`, `tags`,
`questions`.

## Question CSV

Columns: `id,prompt,type,points,choices,correct_answer,accepted_answers,
keywords,topic,difficulty,tolerance,explanation`. List cells use `|` as the
separator, e.g. choices `Paris|London|Rome`, multiple-select answers `2|3`.

## Submission JSON / CSV

JSON: `{id, exam_id, candidate_id, answers: {question_id: answer},
manual_scores: {question_id: points}, duration_seconds, attempt}`.

CSV (wide): a `candidate_id` column plus one column per question id.
Multiple-select cells use `|`; true/false accepts `true/false/yes/no`.
See `examples/submissions.csv`.

## Store layout

```
<store>/exams/<exam-id>.json
<store>/submissions/<submission-id>.json
<store>/grades/<submission-id>.json
<store>/appeals/<appeal-id>.json
```
