# Grading rules

| Type | Full credit | Partial credit | Wrong / blank |
|---|---|---|---|
| multiple_choice | exact choice match | — | 0, or `-negative_marking` if configured and answered |
| multiple_select | exact set match | `(hits − misses) / total_correct`, floored at 0 (if `partial_credit`) | 0 |
| true_false | boolean match (`true/false/yes/no/1/0` accepted) | — | 0 / negative marking |
| numeric | `|given − correct| ≤ tolerance` | — | 0 / negative marking |
| short_text | normalized exact match with an accepted answer | keyword coverage fraction | 0 |
| essay | manual or rubric score only | rubric criteria | flagged `needs_manual_review`, 0 provisional |

Notes:

- Text comparison normalizes case, punctuation and whitespace.
- Blank answers never attract negative marking.
- The essay keyword estimate is shown in feedback for triage only; it is
  never used as a grade.
- **Curving**: `apply_curve` supports a flat percentage bonus and/or scaling
  so the top score reaches a target; per-question points are adjusted
  proportionally and capped at each question's maximum.
- **Ranking** uses competition ranking (1, 2, 2, 4).
- **Item analysis**: difficulty index = mean fraction earned;
  discrimination = Pearson correlation of item fraction with total percent.
  Flags: negative discrimination (review the item), very easy/hard, weak
  discrimination.
- **Similarity screening** blends word-shingle Jaccard (0.5), cosine (0.3)
  and token Jaccard (0.2); answers under 5 words are not screened. Flags
  require human review.
