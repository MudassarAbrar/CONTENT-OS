# Instagram analytics

Contents: metrics, formulas, comparison rules, recommendations, edge cases, report layout.

## Principles
Use only supplied numbers. Compute with deterministic tools. State the definition used. Describe first; hypothesize carefully; never claim a cause.

## Definitions
- **Reach**: unique accounts that saw the post.
- **Impressions/views**: total times shown. Report separately from reach.
- **Interactions**: the engagement types in the data (for example likes, comments, shares, saves). Use exactly the set supplied and say which.
- **Reach-based engagement rate** = interactions / reach x 100, two decimals. This is the default for Instagram.
- If only impressions are supplied, label the result **impression-based** and never compare it with a reach-based rate.
- Optional rates when data exists: save rate = saves / reach; share rate = shares / reach.

## Edge cases
| Situation | Output |
|---|---|
| reach = 0 | rate = null, reason "zero reach" |
| reach missing, impressions present | impression-based rate, labelled, with a note |
| both missing | null, reason, request data |
| interactions > reach | flag as possible data issue (check definitions) |
| Different windows or formats | do not compare |
| Paid and organic mixed | do not compare; request the split |

Examples: 60 interactions / 1,200 reach = 5.00% (reach-based). Reach 0 with impressions missing = null, no division.

## Comparison rules
- Same platform, same format (single image), same objective, same window.
- Show reach next to every rate.
- Fewer than three comparable posts per variant means a hypothesis, not a pattern.
- Watch for outliers, posting-time differences, reshares from a larger account, follower changes.

## Recommendation format
1. **Observation** (numbers with denominators)
2. **Hypothesis** (worded as possible)
3. **Test** (one variable, metric, number of posts, window)
4. **Limitation**
Example: "Both posts reached about 1,200 accounts; the save-focused CTA post had a 5.00% rate and the comment-focused post 3.40%. A save CTA may suit this audience. Test a save CTA on the next three posts and compare on the same 7-day window. Two posts are not enough to conclude."

## Report layout
1. Data and provenance (live, uploaded, sample)
2. Metrics table with denominators
3. Comparisons
4. At most five recommendations
5. Limitations and missing data
