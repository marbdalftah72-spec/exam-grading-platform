# Architecture

## Layers

```
CLI (cli.py) ──────────────┐
REST-style router ─────────┤
                           ▼
                  ExamGradingService (api.py)
                           │
   ┌───────────────┬───────┼──────────────┬───────────────┐
   ▼               ▼       ▼              ▼               ▼
 grading       analytics  appeals     sessions      similarity
 rubric        reporting  question_bank anonymization
   └───────────────┴───────┴──────────────┴───────────────┘
                           ▼
              models + validation + utils
                           ▼
              persistence (atomic JSON store)
              importers / exporters (JSON, CSV)
```

- **Domain core** (`models`, `validation`, `utils`) has no I/O.
- **Subsystems** are pure functions/classes over the models, so each is
  unit-testable in isolation.
- **Service facade** (`api.ExamGradingService`) owns state, enforces
  validation on every write, and optionally mirrors state to a `JsonStore`.
- **Transports** are thin: the CLI and `handle_request` router both call the
  same service methods. Mounting behind a real HTTP framework only requires
  forwarding method/path/JSON body to `handle_request`.

## Invariants

1. An exam is stored only if `validate_exam` returns no problems.
2. A submission is graded only if `validate_submission` passes (known
   question ids, attempt within limit, duration within time limit + grace).
3. Essay points come only from manual/rubric scores or accepted appeals —
   never from the keyword triage estimate.
4. Curving and appeal adjustments produce new `GradeResult` objects;
   originals are not mutated.
5. Store writes are atomic (temp file in same directory + `os.replace`).
