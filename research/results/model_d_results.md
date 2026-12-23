# Model D: confidence-aware learner model under grading errors

Generated from `confidence_calibration.json` and `model_d_replay.json` (made 2026-12-14T18:44:16+00:00). Design fixed in `protocols/learner_modelling_plan.md` section 12. SciEntsBank test answers were not used. Scores use the true labels of the 625 ASSISTments test learners; models update on the borrowed grader verdicts.

## Graders and confidence sources (SciEntsBank dev, 1,524 answers, out-of-fold)

| Grader | Accuracy | Marks correct answers correct | Accepts wrong answers |
|---|---|---|---|
| B3 | 0.741 | 0.549 | 0.141 |
| G1 | 0.713 | 0.441 | 0.119 |

| Confidence source | Grader | AUC for a right verdict | ECE | Brier |
|---|---|---|---|---|
| c_S1 | B3 | 0.667 | 0.014 | 0.180 |
| c_S2 | G1 | 0.674 | 0.025 | 0.177 |
| c_S3 | G1 | 0.706 | 0.049 | 0.181 |
| c_S4 | G1 | 0.796 | 0.023 | 0.157 |

## Replay with grader B3

The grader's verdict matched the truth on 0.654-0.657 of ASSISTments answers (3 seeds). Mean over 3 seeds; AUC interval and D-vs-A1 tests from the first seed (learner bootstrap, Holm-corrected).

### Setting A, unseen learners

| Model | AUC | AUC 95% CI (seed 1) | Log loss | ECE | AUC with true grading (setting A) |
|---|---|---|---|---|---|
| Item correct-rate | 0.596 | [0.587, 0.606] | 0.761 | 0.244 |  |
| A0 EduMind as shipped | 0.609 | [0.592, 0.621] | 0.837 | 0.246 | 0.698 |
| A1 EduMind rule, tuned | 0.607 | [0.592, 0.622] | 0.730 | 0.184 | 0.706 |
| B BKT | 0.657 | [0.646, 0.669] | 0.742 | 0.241 | 0.727 |
| C Elo | 0.648 | [0.633, 0.663] | 0.746 | 0.235 | 0.757 |
| D, confidence S1 (B3 probability) | 0.612 | [0.597, 0.628] | 0.701 | 0.168 |  |
| D, oracle confidence (ceiling) | 0.688 | [0.670, 0.706] | 0.622 | 0.091 |  |

| D versus A1 (same weights, same grader) | AUC difference [95% CI] | p (Holm) |
|---|---|---|
| D, confidence S1 (B3 probability) | +0.006 [+0.004, +0.008] | < 0.002 |
| D, oracle confidence (ceiling) | +0.081 [+0.073, +0.090] | < 0.002 |

### Setting B, later answers

| Model | AUC | AUC 95% CI (seed 1) | Log loss | ECE | AUC with true grading (setting A) |
|---|---|---|---|---|---|
| Item correct-rate | 0.604 | [0.591, 0.619] | 0.759 | 0.246 |  |
| A0 EduMind as shipped | 0.620 | [0.602, 0.638] | 0.842 | 0.249 |  |
| A1 EduMind rule, tuned | 0.623 | [0.608, 0.644] | 0.738 | 0.199 |  |
| B BKT | 0.670 | [0.653, 0.686] | 0.737 | 0.241 |  |
| C Elo | 0.668 | [0.654, 0.691] | 0.740 | 0.239 |  |
| D, confidence S1 (B3 probability) | 0.631 | [0.615, 0.652] | 0.708 | 0.186 |  |
| D, oracle confidence (ceiling) | 0.704 | [0.685, 0.725] | 0.620 | 0.099 |  |

| D versus A1 (same weights, same grader) | AUC difference [95% CI] | p (Holm) |
|---|---|---|
| D, confidence S1 (B3 probability) | +0.008 [+0.004, +0.011] | < 0.002 |
| D, oracle confidence (ceiling) | +0.078 [+0.068, +0.090] | < 0.002 |


## Replay with grader G1

The grader's verdict matched the truth on 0.592-0.594 of ASSISTments answers (3 seeds). Mean over 3 seeds; AUC interval and D-vs-A1 tests from the first seed (learner bootstrap, Holm-corrected).

### Setting A, unseen learners

| Model | AUC | AUC 95% CI (seed 1) | Log loss | ECE | AUC with true grading (setting A) |
|---|---|---|---|---|---|
| Item correct-rate | 0.578 | [0.567, 0.586] | 0.866 | 0.322 |  |
| A0 EduMind as shipped | 0.591 | [0.576, 0.606] | 0.956 | 0.308 | 0.698 |
| A1 EduMind rule, tuned | 0.585 | [0.570, 0.600] | 0.799 | 0.234 | 0.706 |
| B BKT | 0.641 | [0.632, 0.653] | 0.842 | 0.319 | 0.727 |
| C Elo | 0.622 | [0.603, 0.635] | 0.847 | 0.303 | 0.757 |
| D, confidence S2 (agreement with B3) | 0.599 | [0.583, 0.615] | 0.736 | 0.199 |  |
| D, confidence S3 (rubric completeness) | 0.596 | [0.580, 0.612] | 0.736 | 0.200 |  |
| D, confidence S4 (hybrid) | 0.611 | [0.595, 0.628] | 0.722 | 0.191 |  |
| D, oracle confidence (ceiling) | 0.682 | [0.663, 0.701] | 0.641 | 0.117 |  |

| D versus A1 (same weights, same grader) | AUC difference [95% CI] | p (Holm) |
|---|---|---|
| D, confidence S2 (agreement with B3) | +0.014 [+0.011, +0.016] | < 0.004 |
| D, confidence S3 (rubric completeness) | +0.011 [+0.009, +0.013] | < 0.004 |
| D, confidence S4 (hybrid) | +0.026 [+0.023, +0.029] | < 0.004 |
| D, oracle confidence (ceiling) | +0.097 [+0.089, +0.105] | < 0.004 |

### Setting B, later answers

| Model | AUC | AUC 95% CI (seed 1) | Log loss | ECE | AUC with true grading (setting A) |
|---|---|---|---|---|---|
| Item correct-rate | 0.586 | [0.570, 0.601] | 0.865 | 0.323 |  |
| A0 EduMind as shipped | 0.601 | [0.580, 0.615] | 0.974 | 0.316 |  |
| A1 EduMind rule, tuned | 0.600 | [0.577, 0.614] | 0.820 | 0.254 |  |
| B BKT | 0.653 | [0.638, 0.670] | 0.838 | 0.319 |  |
| C Elo | 0.641 | [0.620, 0.661] | 0.853 | 0.312 |  |
| D, confidence S2 (agreement with B3) | 0.617 | [0.593, 0.632] | 0.751 | 0.221 |  |
| D, confidence S3 (rubric completeness) | 0.614 | [0.591, 0.630] | 0.751 | 0.222 |  |
| D, confidence S4 (hybrid) | 0.630 | [0.606, 0.646] | 0.735 | 0.211 |  |
| D, oracle confidence (ceiling) | 0.700 | [0.677, 0.718] | 0.642 | 0.128 |  |

| D versus A1 (same weights, same grader) | AUC difference [95% CI] | p (Holm) |
|---|---|---|
| D, confidence S2 (agreement with B3) | +0.017 [+0.013, +0.022] | < 0.004 |
| D, confidence S3 (rubric completeness) | +0.015 [+0.011, +0.019] | < 0.004 |
| D, confidence S4 (hybrid) | +0.031 [+0.026, +0.036] | < 0.004 |
| D, oracle confidence (ceiling) | +0.102 [+0.091, +0.114] | < 0.004 |

## Limits

- Grading outcomes are borrowed from science short answers and attached to maths answers by gold label only, so grading errors are independent of the learner and the skill. Real errors may cluster.
- The replay is binary: a G1 verdict of 'partial' counts as not correct (0), whereas the app records 0.5. The G1 rows therefore describe a binary version of EduMind's update, not the app exactly.
- 88 of the 1,524 dev answers were also among the 300 training answers used to choose G1's rule in December, so G1's dev rates may be slightly optimistic.
- D uses A1's weights, chosen with correct labels; nothing was re-tuned for noise.
- BKT and Elo were refitted on noisy training labels but received no confidence; a confidence-aware BKT or Elo was not tested.
