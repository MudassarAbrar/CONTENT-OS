# LinkedIn analytics

Contents: metrics, formulas, comparison rules, recommendations, edge cases, report layout.

## Principles
Use only supplied numbers. Calculate with the deterministic tools, never by head. State definitions. Describe, then hypothesize; do not claim causes.

## Definitions
- **Impressions**: times the post was shown.
- **Interactions**: the sum of the engagement types the data supplies (for example reactions, comments, reposts). Use the exact set in the data and say which. Do not add or remove types.
- **Impression-based engagement rate** = interactions / impressions x 100, rounded to two decimals.
- If the data gives clicks, report click-through rate separately: clicks / impressions x 100.
- Never mix rates with different denominators in one comparison.

## Edge cases
| Situation | Output |
|---|---|
| impressions = 0 | rate = null, reason "zero impressions" |
| impressions missing | rate = null, reason "denominator missing", request it |
| interactions missing | rate = null, reason, request it |
| interactions > impressions | flag as a data-quality problem; do not repair silently |
| Mixed time windows | do not compare; ask for a matching window |
| Paid and organic mixed | do not compare; ask for the split |

Examples: 100 interactions / 2,000 impressions = 5.00%. 0 impressions with 40 interactions = null.

## Comparison rules
- Compare only posts with the same platform, format, objective and window (for example the first 7 days).
- Report each post's own denominator next to the rate.
- With fewer than three comparable posts per variant, call any difference a **hypothesis**, not a pattern.
- Watch for outliers, one-off events, posting-time differences, follower-count changes.

## Recommendation format
Each recommendation has four parts:
1. **Observation**: the numbers, with denominators.
2. **Hypothesis**: a possible reason, worded as possible.
3. **Test**: one variable to change, the metric, the minimum number of posts, the window.
4. **Limitation**: what the data cannot show.
Example: "Post A (5.00% of 2,000 impressions) and Post B (3.10% of 1,800) differ in CTA type. A tested discussion question may explain the gap; test the question CTA on the next three posts and compare on the same 7-day window. Two posts cannot establish a pattern."

## Report layout
1. Data used and provenance (live, uploaded or sample; say which).
2. Metrics table with denominators.
3. Comparisons.
4. Recommendations (maximum five, ranked by expected value and ease).
5. Limitations and missing data.
