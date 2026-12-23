# Grading baselines on the official SciEntsBank test sets: protocol

Written 11 Dec 2026, before any model in this protocol was trained or run. RQ3.

## Data
- SciEntsBank, official splits (nkazi/SciEntsBank, SemEval-2013 Task 7): train 4,969; test-UA 540 (unseen answers); test-UQ 733 (unseen questions); test-UD 4,562 (unseen domains). All test answers are evaluated, not a sample.
- Labels: the corpus experts' labels. Four schemes, always named: **5-way** (official), **3-way** (official: correct / contradictory / incorrect), **2-way** (official: correct / incorrect), and **EduMind-3** (correct / partial / misunderstood; EduMind's own mapping, not an official scheme).

## Development data (no official development split exists)
From train only, seed 20261211, saved with checksums in `data/splits/scientsbank_dev_v1.json`:
- **dev-UQ**: all answers to 20% of the training questions (grouped by question), mimicking unseen questions.
- **dev-UA**: 15% of the answers to each remaining question, mimicking unseen answers.
- **fit**: the rest of train.

## Baselines (all on CPU; none uses a language model)
- **B0 majority**: the most frequent training label.
- **B1 lexical**: logistic regression on word-overlap features between the student and reference answers (precision, recall and F1 of content words, with and without the question's words removed; word-bigram recall; answer and reference lengths).
- **B2 lexical + semantic**: B1 plus cosine similarities from all-MiniLM-L6-v2 (the embedding model EduMind already uses): student-reference and student-question.
- **B3 lexical + semantic + words**: B2 plus TF-IDF of the student answer's words and word pairs. Expected to help on unseen answers and not on unseen questions or domains.

## Model selection (development data only)
For each baseline and label scheme: C in {0.01, 0.1, 1, 10} and class weighting in {none, balanced}. The chosen setting has the highest mean macro-F1 over dev-UA and dev-UQ; a tie (within 0.005) goes to the smaller C, then to no weighting. The choices are written to `experiments/raw_results/grading_baselines_choice.json` **before** the test sets are touched. The chosen model is then refit on all of train and evaluated **once** on each test set. The test stage refuses to run without the choice file and refuses to overwrite earlier test results.

## Reported
Per test set and scheme: macro-F1 (primary), weighted F1 (the SemEval-2013 ranking metric, for comparison with published systems), accuracy, Cohen's kappa, per-class recall, confusion matrices, and 95% bootstrap intervals (2,000 resamples of questions, since answers to one question are not independent). **Leakage check:** test-UA is reported a second time without the 24 answers whose question+answer text also appears in train (decision D-003); test-UQ and test-UD share no question with train. All results are reported, including any where a baseline beats EduMind's language-model grader.

## Out of scope here (separate runs)
- The LLM graders G0 (old check) and G1+R2 (current) on the full official test sets: about 6 hours each under the cooling guard. Run separately, with the same metrics.
- NLI baselines: need an NLI model download (approval required).

## Choice, made on development data only (11 Dec 2026, 02:49)
Split: fit 3,445 / dev-UA 568 / dev-UQ 956 answers (27 training questions held out). Settings chosen per baseline and scheme are in `experiments/raw_results/grading_baselines_choice.json` (SHA-256 starts 982620bf3eaa9eb7). Best mean development macro-F1 by scheme: 5-way B3 0.480, 3-way B3 0.589, 2-way B3 0.730, EduMind-3 B3 0.590. The test sets have not been used by any of these models yet.
