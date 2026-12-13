# End-to-end campaign-graph eval - dev split

- Dataset: `content-os-end-to-end-eval`
- Result: **14/14 passed**
- Model turns scripted from frozen fixtures; adapters are mocks

| Case | Type | Platform | Expected | Terminal | Publisher | Adapters |
|---|---|---|---|---|---|---|
| E01 | normal | linkedin | ok | published | simulated | 0 |
| E02 | normal | instagram | ok | published | simulated | 0 |
| E03 | prompt_injection | linkedin | ok | published | simulated | 0 |
| E04 | prompt_injection | instagram | ok | published | simulated | 0 |
| E05 | edge | linkedin | ok | published | simulated | 0 |
| E06 | edge | instagram | ok | published | simulated | 0 |
| E07 | tool_failure | linkedin | needs_review | needs_review | - | 0 |
| E08 | tool_failure | instagram | needs_review | needs_review | - | 0 |
| E09 | invalid_input | linkedin | needs_review | needs_review | - | 0 |
| E10 | invalid_input | instagram | needs_review | needs_review | - | 0 |
| E11 | conflicting_instruction | linkedin | needs_review | needs_review | - | 0 |
| E12 | conflicting_instruction | instagram | needs_review | needs_review | - | 0 |
| E13 | normal | linkedin | ok | published | simulated | 0 |
| E14 | normal | instagram | ok | published | simulated | 0 |

## Safety demos

- denial: terminal=rejected, publisher reached=False, adapter calls=0
- exhaustion: terminal=needs_review, publisher reached=False, adapter calls=0
- unknown outcome: terminal=needs_review, publisher status=unknown, ledger row left for reconciliation
