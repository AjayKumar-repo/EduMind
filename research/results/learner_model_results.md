# Learner modelling results (RQ1), ASSISTments 2009-2010 corrected

Generated from `experiments/raw_results/learner_model/learner_models_test.json` (made 2026-12-14T11:57:25+00:00). Protocol: `protocols/learner_modelling_plan.md`. Settings frozen in `choice.json` (SHA-256 f664b313e7e3bc8f...), chosen on validation learners; the test learners were evaluated once. All metrics below were recomputed from the saved predictions and matched the run (60 checks). AUC intervals: 95% bootstrap over learners (2000 replicates). Differences: paired bootstrap against A0, Holm-corrected.

## Setting A: unseen learners (all test answers)

34869 answers, 625 learners.

| Model | AUC [95% CI] | Log loss | Brier | ECE | Accuracy | AUC vs A0 [95% CI] | p (Holm) |
|---|---|---|---|---|---|---|---|
| Overall correct-rate | 0.500 [0.500, 0.500] | 0.646 | 0.227 | 0.003 | 0.652 |  |  |
| Item correct-rate | 0.660 [0.648, 0.672] | 0.610 | 0.211 | 0.014 | 0.671 | -0.038 [-0.066, -0.012] | 0.005 |
| A0 EduMind as shipped | 0.698 [0.678, 0.718] | 0.652 | 0.212 | 0.111 | 0.691 |  |  |
| A1 EduMind rule, tuned | 0.706 [0.687, 0.726] | 0.593 | 0.200 | 0.053 | 0.698 | +0.008 [+0.005, +0.011] | < 0.004 |
| B BKT | 0.727 [0.714, 0.742] | 0.569 | 0.193 | 0.008 | 0.711 | +0.030 [+0.019, +0.041] | < 0.004 |
| C Elo | 0.757 [0.741, 0.772] | 0.549 | 0.184 | 0.032 | 0.724 | +0.059 [+0.048, +0.070] | < 0.004 |

## Setting B: later answers (last 30% of each test learner)

10735 answers, 625 learners.

| Model | AUC [95% CI] | Log loss | Brier | ECE | Accuracy | AUC vs A0 [95% CI] | p (Holm) |
|---|---|---|---|---|---|---|---|
| Overall correct-rate | 0.500 [0.500, 0.500] | 0.646 | 0.227 | 0.002 | 0.653 |  |  |
| Item correct-rate | 0.673 [0.656, 0.690] | 0.604 | 0.208 | 0.011 | 0.676 | -0.040 [-0.067, -0.014] | 0.004 |
| A0 EduMind as shipped | 0.713 [0.690, 0.735] | 0.645 | 0.206 | 0.108 | 0.703 |  |  |
| A1 EduMind rule, tuned | 0.719 [0.697, 0.740] | 0.587 | 0.197 | 0.058 | 0.706 | +0.006 [+0.001, +0.011] | 0.009 |
| B BKT | 0.737 [0.718, 0.755] | 0.561 | 0.189 | 0.011 | 0.718 | +0.024 [+0.012, +0.036] | < 0.004 |
| C Elo | 0.773 [0.754, 0.791] | 0.535 | 0.178 | 0.034 | 0.736 | +0.060 [+0.048, +0.072] | < 0.004 |

## First answers of each learner (setting A)

AUC on each learner's first N answers (cold start).

| Model | first 5 | first 10 | first 20 | first 50 |
|---|---|---|---|---|
| Overall correct-rate | 0.500 (n=2914) | 0.500 (n=5326) | 0.500 (n=8864) | 0.500 (n=15110) |
| Item correct-rate | 0.654 (n=2914) | 0.648 (n=5326) | 0.648 (n=8864) | 0.653 (n=15110) |
| A0 EduMind as shipped | 0.680 (n=2914) | 0.698 (n=5326) | 0.709 (n=8864) | 0.709 (n=15110) |
| A1 EduMind rule, tuned | 0.673 (n=2914) | 0.697 (n=5326) | 0.714 (n=8864) | 0.716 (n=15110) |
| B BKT | 0.723 (n=2914) | 0.734 (n=5326) | 0.738 (n=8864) | 0.732 (n=15110) |
| C Elo | 0.696 (n=2914) | 0.712 (n=5326) | 0.733 (n=8864) | 0.746 (n=15110) |

## By learner activity (setting A)

| Model | under 10 answers | 10-49 | 50+ |
|---|---|---|---|
| Overall correct-rate | 0.500 (n=866) | 0.500 (n=6444) | 0.500 (n=27559) |
| Item correct-rate | 0.653 (n=866) | 0.644 (n=6444) | 0.664 (n=27559) |
| A0 EduMind as shipped | 0.626 (n=866) | 0.724 (n=6444) | 0.691 (n=27559) |
| A1 EduMind rule, tuned | 0.597 (n=866) | 0.729 (n=6444) | 0.702 (n=27559) |
| B BKT | 0.694 (n=866) | 0.738 (n=6444) | 0.725 (n=27559) |
| C Elo | 0.673 (n=866) | 0.746 (n=6444) | 0.761 (n=27559) |

## Per skill (setting A)

99 skills with at least 50 test answers (both outcomes present). Share of skills where each model has the best AUC, and median AUC:

| Model | Best on | Median AUC |
|---|---|---|
| A0 EduMind as shipped | 9 of 99 | 0.658 |
| A1 EduMind rule, tuned | 9 of 99 | 0.660 |
| B BKT | 22 of 99 | 0.669 |
| C Elo | 53 of 99 | 0.703 |
| Item correct-rate | 6 of 99 | 0.586 |

## EduMind's level labels (setting A)

The level EduMind would show before each test answer (approximated from A0's ability and the learner's answer count), and how often that answer was right.

| Level | Answers | Correct rate |
|---|---|---|
| beginner | 7157 | 0.362 |
| intermediate | 12875 | 0.663 |
| advanced | 14837 | 0.782 |
