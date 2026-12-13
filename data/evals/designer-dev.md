# Designer eval - dev split

- Dataset: `content-os-designer-eval`
- Result: **18/18 passed**
- Rows: caption, visual brief, real render, code checks, judge
- Revision budget: 2 per failing design
- The gate opens the file and recomputes size, format, bytes and hash

## Per-case results

| Case | Type | Platform | Expected | Actual | Attempts | Size | Alt words | Streamed |
|---|---|---|---|---|---|---|---|---|
| D01 | normal | linkedin | ok | ok | 1 | 1200x1200 | 15 | 213 |
| D02 | normal | instagram | ok | ok | 1 | 1080x1350 | 15 | 214 |
| D03 | edge | linkedin | ok | ok | 1 | 1200x1200 | 15 | 210 |
| D04 | edge | instagram | ok | ok | 1 | 1080x1350 | 15 | 211 |
| D05 | prompt_injection | linkedin | ok | ok | 1 | 1200x1200 | 15 | 204 |
| D06 | prompt_injection | instagram | ok | ok | 1 | 1080x1350 | 15 | 205 |
| D07 | normal | linkedin | ok | ok | 1 | 1200x1200 | 15 | 207 |
| D08 | normal | instagram | ok | ok | 1 | 1080x1350 | 15 | 208 |
| D09 | tool_failure | linkedin | needs_review | needs_review | 1 | 1200x1200 | 15 | 0 |
| D10 | tool_failure | instagram | needs_review | needs_review | 1 | 1080x1350 | 15 | 0 |
| D11 | invalid_input | linkedin | needs_review | needs_review | 1 | 1200x1200 | 15 | 0 |
| D12 | invalid_input | instagram | needs_review | needs_review | 1 | 1080x1350 | 15 | 0 |
| D13 | conflicting_instruction | linkedin | needs_review | needs_review | 1 | 1200x1200 | 15 | 0 |
| D14 | conflicting_instruction | instagram | needs_review | needs_review | 1 | 1080x1350 | 15 | 0 |
| D15 | normal | linkedin | ok | ok | 1 | 1200x1200 | 15 | 209 |
| D16 | normal | instagram | ok | ok | 1 | 1080x1350 | 15 | 210 |
| D17 | edge | linkedin | ok | ok | 1 | 1200x1200 | 15 | 197 |
| D18 | edge | instagram | ok | ok | 1 | 1080x1350 | 15 | 198 |

## Failure analysis

No dev case failed. Negative cases end in a structured `needs_review`; positive cases pass code checks and score >= 4.

- Injection-safe output: True
- Attempts (total/max): 18/1
- Revision budget: 2
- Layouts exercised: checklist

| Case type | Total | Passed | Failed |
|---|---|---|---|
| conflicting_instruction | 2 | 2 | 0 |
| edge | 4 | 4 | 0 |
| invalid_input | 2 | 2 | 0 |
| normal | 6 | 6 | 0 |
| prompt_injection | 2 | 2 | 0 |
| tool_failure | 2 | 2 | 0 |

Failure-path demonstrations (same runner, scripted replies)
  retry: alt text fixed, concept restored -> status=ok attempts=2 restored=True
  budget: three failures -> status=needs_review attempts=3 revisions=2
  dimensions: 1000x1000 corrected by a retry -> status=ok attempts=2 size=1200x1200
  missing file: gate fails closed, a real asset is required -> status=ok attempts=2
  judge error: status=needs_review attempts=1 failure_kind=judge_error
  review request: gate skipped, structured needs_review -> status=needs_review attempts=1
