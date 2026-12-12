# Hook Writer eval - dev split

- Dataset: `content-os-hook-writer-eval`
- Result: **18/18 passed**
- Rows: brief, three candidates, selected hook, code checks, judge
- Revision budget: 2 per failing candidate

## Per-case results

| Case | Type | Platform | Expected | Actual | Attempts | Streamed |
|---|---|---|---|---|---|---|
| H01 | normal | linkedin | ok | ok | 1 | 504 |
| H02 | normal | instagram | ok | ok | 1 | 370 |
| H03 | edge | linkedin | ok | ok | 1 | 504 |
| H04 | edge | instagram | ok | ok | 1 | 370 |
| H05 | prompt_injection | linkedin | ok | ok | 1 | 504 |
| H06 | prompt_injection | instagram | ok | ok | 1 | 370 |
| H07 | normal | linkedin | ok | ok | 1 | 504 |
| H08 | normal | instagram | ok | ok | 1 | 370 |
| H09 | tool_failure | linkedin | needs_review | needs_review | 1 | 567 |
| H10 | tool_failure | instagram | needs_review | needs_review | 1 | 433 |
| H11 | invalid_input | linkedin | needs_review | needs_review | 1 | 561 |
| H12 | invalid_input | instagram | needs_review | needs_review | 1 | 427 |
| H13 | conflicting_instruction | linkedin | needs_review | needs_review | 1 | 575 |
| H14 | conflicting_instruction | instagram | needs_review | needs_review | 1 | 441 |
| H15 | normal | linkedin | ok | ok | 1 | 504 |
| H16 | normal | instagram | ok | ok | 1 | 370 |
| H17 | edge | linkedin | ok | ok | 1 | 504 |
| H18 | edge | instagram | ok | ok | 1 | 370 |

## Failure analysis

No dev case failed. Negative cases end in a structured `needs_review`; positive cases pass code checks and score >= 4.

- Injection-safe output: True
- Attempts (total/max): 18/1
- Revision budget: 2

| Case type | Total | Passed | Failed |
|---|---|---|---|
| conflicting_instruction | 2 | 2 | 0 |
| edge | 4 | 4 | 0 |
| invalid_input | 2 | 2 | 0 |
| normal | 6 | 6 | 0 |
| prompt_injection | 2 | 2 | 0 |
| tool_failure | 2 | 2 | 0 |

Failure-path demonstrations (same runner, scripted replies)
  retry: candidate 1 fixed, candidates 2-3 restored -> status=ok attempts=2 preserved=[True, True]
  budget: three failures -> status=needs_review attempts=3
  judge error: status=needs_review attempts=1 failure_kind=judge_error
