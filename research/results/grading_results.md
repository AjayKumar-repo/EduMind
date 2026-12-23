# Grading results on the official SciEntsBank test sets

Generated from `experiments/raw_results/grading_baselines_test.json` (made 2026-12-23T06:37:44+00:00). Protocol: `protocols/grading_baselines.md`. Macro-F1 with 95% bootstrap interval over questions; weighted F1 (SemEval-2013 ranking metric) in the second table. Settings were chosen on development data carved from train; each test set was evaluated once.

## 5-way (official)

| Baseline | UA | UA without 24 duplicates | UQ | UD |
|---|---|---|---|---|
| B0 majority | 0.121 [0.11, 0.13] | 0.118 | 0.116 [0.09, 0.14] | 0.118 [0.10, 0.13] |
| B1 lexical | 0.278 [0.25, 0.31] | 0.275 | 0.298 [0.25, 0.34] | 0.270 [0.24, 0.30] |
| B2 lexical + semantic | 0.339 [0.29, 0.38] | 0.335 | 0.311 [0.24, 0.37] | 0.388 [0.35, 0.43] |
| B3 + answer words | 0.529 [0.41, 0.62] | 0.533 | 0.331 [0.26, 0.40] | 0.485 [0.43, 0.53] |

## 3-way (official)

| Baseline | UA | UA without 24 duplicates | UQ | UD |
|---|---|---|---|---|
| B0 majority | 0.210 [0.19, 0.23] | 0.214 | 0.223 [0.18, 0.27] | 0.219 [0.19, 0.24] |
| B1 lexical | 0.485 [0.43, 0.53] | 0.483 | 0.446 [0.39, 0.48] | 0.539 [0.48, 0.58] |
| B2 lexical + semantic | 0.511 [0.47, 0.56] | 0.508 | 0.451 [0.38, 0.50] | 0.518 [0.46, 0.56] |
| B3 + answer words | 0.627 [0.58, 0.68] | 0.627 | 0.490 [0.40, 0.59] | 0.543 [0.49, 0.59] |

## 2-way (official)

| Baseline | UA | UA without 24 duplicates | UQ | UD |
|---|---|---|---|---|
| B0 majority | 0.362 [0.34, 0.38] | 0.368 | 0.371 [0.32, 0.42] | 0.367 [0.33, 0.40] |
| B1 lexical | 0.677 [0.63, 0.72] | 0.674 | 0.693 [0.60, 0.76] | 0.706 [0.66, 0.75] |
| B2 lexical + semantic | 0.708 [0.66, 0.75] | 0.708 | 0.705 [0.61, 0.78] | 0.703 [0.67, 0.74] |
| B3 + answer words | 0.759 [0.72, 0.80] | 0.762 | 0.641 [0.58, 0.70] | 0.695 [0.64, 0.74] |

## EduMind-3 (own mapping)

| Baseline | UA | UA without 24 duplicates | UQ | UD |
|---|---|---|---|---|
| B0 majority | 0.201 [0.18, 0.22] | 0.196 | 0.194 [0.15, 0.23] | 0.197 [0.17, 0.22] |
| B1 lexical | 0.504 [0.46, 0.55] | 0.502 | 0.536 [0.43, 0.63] | 0.507 [0.46, 0.56] |
| B2 lexical + semantic | 0.529 [0.48, 0.57] | 0.528 | 0.544 [0.43, 0.64] | 0.526 [0.48, 0.58] |
| B3 + answer words | 0.599 [0.55, 0.64] | 0.601 | 0.510 [0.41, 0.62] | 0.526 [0.47, 0.57] |

## Weighted F1 (for comparison with published SemEval-2013 results)

| Scheme | Baseline | UA | UQ | UD |
|---|---|---|---|---|
| 5-way (official) | B2 lexical + semantic | 0.443 | 0.463 | 0.502 |
| 5-way (official) | B3 + answer words | 0.582 | 0.485 | 0.529 |
| 3-way (official) | B2 lexical + semantic | 0.585 | 0.552 | 0.595 |
| 3-way (official) | B3 + answer words | 0.688 | 0.596 | 0.632 |
| 2-way (official) | B2 lexical + semantic | 0.714 | 0.711 | 0.705 |
| 2-way (official) | B3 + answer words | 0.764 | 0.654 | 0.702 |
| EduMind-3 (own mapping) | B2 lexical + semantic | 0.561 | 0.562 | 0.568 |
| EduMind-3 (own mapping) | B3 + answer words | 0.639 | 0.543 | 0.572 |

## Language-model graders (G0, G1 + R2)

| Test set | G0 EduMind-3 macro-F1 | G1 EduMind-3 macro-F1 | B3 EduMind-3 macro-F1 | G0 2-way | G1 2-way | B3 2-way |
|---|---|---|---|---|---|---|
| UA | 0.334 | 0.525 | 0.599 | 0.366 | 0.653 | 0.759 |
| UQ | 0.357 | 0.596 | 0.510 | 0.371 | 0.734 | 0.641 |
| UD | 0.333 | 0.547 | 0.526 | 0.386 | 0.686 | 0.695 |
