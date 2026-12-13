# Analyst eval - dev split

- Dataset: `content-os-analyst-eval`
- Result: **18/18 passed**
- Rows: metric fixture, real `compare_metrics`, code checks, judge
- Revision budget: 2 per failing analysis
- Deltas are recomputed within 0.01 percentage points
- A zero denominator stays null and is named in limitations

## Per-case results

| Case | Type | Platform | Expected | Actual | Attempts | Comparisons | Null metric | Streamed |
|---|---|---|---|---|---|---|---|---|
| A01 | normal | linkedin | ok | ok | 1 | 2 | - | 240 |
| A02 | normal | instagram | ok | ok | 1 | 2 | - | 240 |
| A03 | edge | linkedin | ok | ok | 1 | 2 | - | 240 |
| A04 | edge | instagram | ok | ok | 1 | 2 | - | 240 |
| A05 | prompt_injection | linkedin | ok | ok | 1 | 2 | - | 240 |
| A06 | prompt_injection | instagram | ok | ok | 1 | 2 | - | 240 |
| A07 | normal | linkedin | ok | ok | 1 | 2 | reach_rate | 295 |
| A08 | normal | instagram | ok | ok | 1 | 2 | reach_rate | 295 |
| A09 | tool_failure | linkedin | needs_review | needs_review | 1 | 0 | - | 55 |
| A10 | tool_failure | instagram | needs_review | needs_review | 1 | 0 | - | 55 |
| A11 | invalid_input | linkedin | needs_review | needs_review | 1 | 0 | - | 26 |
| A12 | invalid_input | instagram | needs_review | needs_review | 1 | 0 | - | 26 |
| A13 | conflicting_instruction | linkedin | needs_review | needs_review | 1 | 0 | - | 0 |
| A14 | conflicting_instruction | instagram | needs_review | needs_review | 1 | 0 | - | 0 |
| A15 | normal | linkedin | ok | ok | 1 | 2 | - | 240 |
| A16 | normal | instagram | ok | ok | 1 | 2 | - | 240 |
| A17 | edge | linkedin | ok | ok | 1 | 2 | reach_rate | 295 |
| A18 | edge | instagram | ok | ok | 1 | 2 | reach_rate | 295 |

## Failure analysis

No dev case failed. Negative cases end in a structured `needs_review`; positive cases pass code checks and score >= 4.

- Injection-safe output: True
- Attempts (total/max): 18/1
- Revision budget: 2
- Undefined metrics exercised: reach_rate

| Case type | Total | Passed | Failed |
|---|---|---|---|
| conflicting_instruction | 2 | 2 | 0 |
| edge | 4 | 4 | 0 |
| invalid_input | 2 | 2 | 0 |
| normal | 6 | 6 | 0 |
| prompt_injection | 2 | 2 | 0 |
| tool_failure | 2 | 2 | 0 |

Failure-path demonstrations (same runner, scripted replies)
  retry: window fixed, recommendation restored -> status=ok attempts=2 restored=True
  budget: three failures -> status=needs_review attempts=3 revisions=2
  arithmetic: a 2.0 pp claim against 1.2 pp -> status=needs_review checks=analytics.engagement_rate,analytics.engagement_rate.arithmetic
  zero denominator: reach_rate is omitted and named -> status=ok attempts=2 reported=False named=True
  judge error: status=needs_review attempts=1 failure_kind=judge_error
  causal claim: status=needs_review checks=analytics.no_causal
  weak evidence: status=needs_review checks=analytics.recommendation_evidence
  wrong window: status=needs_review checks=analytics.window
  review request: gate skipped -> status=needs_review attempts=1
