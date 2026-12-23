# Learner modelling (RQ1): plan

**RQ1: how reliably can EduMind estimate what a learner knows?**

**Status:** plan only, 14 Dec 2026. Nothing has been run yet. Before any test data is touched, the plan will be frozen into a protocol, as was done for grading.

## 1. What is being tested

EduMind's learner model (`backend/learner.py`) keeps an "ability" score between 0 and 1.

- **Starting value:** 0.5.
- **Update rule:** after each graded answer, `a ← a + w·(result − a)`.
- **Weights:** w = 0.25 for the global ability, 0.35 for each topic.
- **Levels:** beginner below 0.38, advanced above 0.72, and nothing changes until at least 3 answers have been seen.

So far no one has checked whether this score predicts how a student will actually perform. The test is the standard knowledge-tracing one: **before** each answer, every model predicts the chance that the student gets it right. That prediction is saved, then the model updates. Each model is scored on how well its saved predictions match what really happened.

## 2. The models

The spec's names are kept: Models A to D.

| Model | What it is | Settings and how they are chosen |
|---|---|---|
| A0, EduMind as shipped | The exponential update above, with the shipped weights 0.25 / 0.35 and start value 0.5 | None. It is frozen exactly as the app runs it. |
| A1, EduMind tuned | The same update rule | Weight and start value chosen on validation learners only |
| B, BKT | Standard Bayesian Knowledge Tracing, one set of 4 parameters per skill: P(known at start), P(learn), P(guess), P(slip) | Fitted on training learners. Guess and slip are kept below 0.5 (the usual identifiability limit), and every probability stays within [0, 1]. A skill with fewer than 200 training answers uses one pooled set of parameters, and the report says which skills these are. |
| C, Elo | Learner ability plus item difficulty, with P(correct) = σ(ability − difficulty) | The update size K is chosen on validation learners. An item's difficulty starts at 0 and is updated from training answers only. It is a prediction score, not a measure of ability. |
| D, confidence-aware | `a ← a + w·c·(result − a)`, where c is a calibrated grading confidence | See section 4 |
| Reference rows | Overall correct-rate, and each item's correct-rate, both from training data | None |

I'll write BKT and Elo myself in numpy, so no new library needs downloading. A unit test will check each against a small worked example done by hand.

## 3. Data

**Main dataset: ASSISTments 2009-2010 skill builder, "corrected" version.**

- **Why this version:** it is the most widely used knowledge-tracing benchmark, so results can be compared with published work. The corrected file removes duplicate records found in the original release.
- **Source:** the ASSISTments data site, through a Google Drive link on https://sites.google.com/site/assistmentsdata/home/2009-2010-assistment-data/skill-builder-data-2009-2010
- **Size:** the page doesn't give one. I'll confirm it before anything is saved.
- **Terms (the WPI letter of conditions):**
  - Don't try to identify students.
  - Don't pass the data to anyone else.
  - Acknowledge the ASSISTments TestBed, and cite both the dataset page and Feng, Heffernan & Koedinger (2009).
  - Publish the code. The terms say you may not use the data if you won't share your code.
- **What that means for us:**
  - The data stays in git-ignored `data/raw/assistments/` and is never committed.
  - The research code has to be public when the paper comes out.
- **Fields:** the page lists none, so a schema check of the file itself decides what's available. The 2009 skill-builder data is known to have no reliable timestamps. Order comes from `order_id`, and no timestamps will be made up.
- **Multi-skill rows:** in the corrected file, an answer tagged with several skills is labelled as one combined skill, for example `12_45`. The main analysis treats each combined label as a skill of its own; this is the usual choice for that file. A second analysis splits each answer across its individual skills. The report says which numbers come from which.

**Not now:** EdNet-KT1 (CC BY-NC, very large) and Junyi (licence not yet checked). These can be added later as a robustness check if time allows.

## 4. The confidence-aware model (D), and why ASSISTments alone can't test it

ASSISTments answers are marked by computer, against an answer key, so the grading is never in doubt and c = 1 for every answer. On this data, model D is identical to model A. It only makes a difference when the grading itself can be wrong, which is EduMind's real situation, because its answers are graded by an LLM. So D is tested two ways.

1. **Noisy-grading replay on ASSISTments.**
   - The true correct/incorrect labels are replaced by what a grader would have said, using the error rates measured in RQ3 on SciEntsBank.
   - Rates from the dev split are used where they exist. Every rate is fixed before any run:
     - G1's 2-way confusion: a correct answer is marked correct 53% of the time, and a wrong answer is accepted 17% of the time. These figures are from the UD test set; they describe the grader, and are not tuned to the learner model.
     - B3's 2-way confusion.
     - Plus the spec's injected cases: random errors at 10% and 20%, systematic false acceptance, systematic false rejection.
   - Scoring is always against the **true** labels, so this shows how much grading errors spoil the learner estimate, and whether D recovers some of that loss.
2. **Confidence sources for c**, each calibrated on held-out SciEntsBank dev data, never test data:
   - (i) B3's predicted probability, calibrated on dev_ua and dev_uq.
   - (ii) Whether G1 and B3 agree.
   - (iii) A blend of (i) and (ii).
   - Raw LLM "self-confidence" is not used, as the spec requires.
   - Calibration is reported with ECE and reliability diagrams.

D is not expected to win, and if it doesn't, that is reported along with the reasons. This part also feeds straight into the error-propagation experiment (spec Part 11).

## 5. Splits (fixed seed, recorded with hashes, as for grading)

- **Setting A, unseen learners:** learners are split 70 / 15 / 15 into train, validation and test. No learner is in more than one part. Each learner's answers stay in their original order.
- **Setting B, future answers:** within each test learner, the first 70% of answers warm the models up, and only predictions on the remaining 30% are scored. No model ever sees an answer before it predicts it.
- **Freezing the settings:** every setting is chosen on validation and written to a choice file with its SHA-256. The test stage refuses to run without that file, and the test set is evaluated once.

## 6. Metrics and reporting

- **Metrics:** AUC (the main one), log loss, Brier score, ECE, accuracy, balanced accuracy, macro-F1 at threshold 0.5, and RMSE.
- **Confidence intervals:** 95% intervals from bootstrapping over learners, since a learner's answers aren't independent.
- **Breakdowns:** overall, per skill (skills with at least 50 test answers), by how many answers the learner has given so far (first 5 / 10 / 20 / 50), by learner activity level, and on brand-new learners.
- **Significance:** A0 against each other model, with paired bootstrap differences in AUC and Holm correction.
- **Level labels:** a separate table checks EduMind's actual beginner / intermediate / advanced levels. It asks whether "advanced" learners really get more answers right on their next items.
- **Outputs:** saved to `experiments/raw_results/learner_model/`. The predictions are saved to Parquet, and every metric is recomputed from the saved predictions by a separate script, as the spec requires.

## 7. Tests (written before the real data arrives)

- Each prediction is made before its update. A test feeds in an answer and checks that the prediction for that same answer did not change.
- Learner groups do not overlap, and each learner's order is kept. For setting B, every scored answer comes after its warm-up answers.
- BKT probabilities stay within [0, 1], guess and slip stay below 0.5, and BKT and Elo match the hand-worked examples.
- Every model is run on simulated learners whose true mastery is known, to check that they recover it.
- A0 gives exactly the same scores as the app's own `learner._nudge`.

## 8. Order of work and time needed

1. **Now, no download needed:** build the models, the metrics and the tests above, and check them on simulated learners. About one working session.
2. **After the download is approved:** write the data adapter, check the file's columns, produce statistics and the frozen splits, and check for leakage.
3. Tune on validation and freeze the choice file.
4. Run the test stage once. This is CPU only, a few minutes at most, and the GPU isn't needed.
5. Run the noisy-grading replay and model D.
6. Write the report, tables and decision-log entries, and update the status file.

## 9. (Project administration; removed from the public copy)

## 10. ASSISTments cleaning rules (fixed 14 Dec 2026, before any model saw the data)

These rules were set after looking only at row counts, never at any model's results. They are applied in this order:

1. **Encoding:** read the file as Latin-1, because it isn't valid UTF-8. Check its SHA-256 against `config/datasets.yaml` before reading.
2. **Main questions only:** keep only `original` = 1. Rows with `original` = 0 are scaffolding sub-questions, shown after a wrong first answer. They aren't independent attempts, and leaving them out is common practice for this file. Removes 71,402 rows.
3. **Skill label required:** drop rows with no `skill_id`, because the skill-based models can't use them, and every model must get the same rows. Removes 16,059 of the remaining rows. Missing skills are never filled in.
4. **First attempt only:** when a learner meets the same problem again, keep the first attempt, by `order_id`, and drop the repeats. A repeat may come after the learner has seen the answer. Removes 3,864 rows.
5. **Order:** within each learner, answers are ordered by `order_id`. There are no timestamps, and none are invented.
6. **Correctness:** must be 0 or 1. The file has no other values, and any other value would be dropped and counted.
7. **Columns kept:**
   - Kept: user_id; item_id (from `problem_id`); assistment_id; skill_id, where a combined label such as `1_13` is one skill; skill_name; order (from `order_id`); correct; attempt_count; hint_count.
   - Dropped: students' typed answers (`answer_text`), and the teacher, school and class IDs.
8. **Learner split:** 70 / 15 / 15 by learner, with seed 20261214, saved to `data/splits/assistments_splits.json` with its SHA-256 and the processed file's SHA-256.

Every drop is counted in `data/processed/assistments_statistics.json`.

## 11. Tuning on validation learners (fixed 14 Dec 2026, before tuning)

**Data:**
- Models are fitted on the 2,914 training learners.
- Settings are chosen on the 624 validation learners, scoring every validation answer.
- The test learners are not loaded.

**Choice rule:** choose the setting with the highest validation AUC. If several settings are within 0.001 AUC of the best, take the first of them in the grid order below, which runs from simplest or smallest to largest. Log loss and ECE are recorded but do not decide the choice. The same settings are used for setting A and setting B.

**Grids:**

| Model | Setting | Values tried |
|---|---|---|
| A0 | none | Fixed as the app ships it, recorded for reference |
| A1 | global_weight | {0.05, 0.10, 0.15, 0.25, 0.35, 0.50} |
| A1 | topic_weight | {0.05, 0.10, 0.15, 0.25, 0.35, 0.50} |
| A1 | initial | {0.5, training correct-rate} |
| A1 | min_topic_evidence | {1, 2} |
| B, BKT | none tuned | Fitted on training with EM. min_answers = 200, guess and slip ≤ 0.49, as planned. |
| C, Elo | k_global | {0.1, 0.2, 0.4, 0.8} |
| C, Elo | k_skill | {0, 0.2, 0.4, 0.8} |
| C, Elo | difficulty_a | {0.5, 1.0} |
| C, Elo | difficulty_b | Fixed at 0.05 |
| R1, item rate | prior_weight | {1, 5, 20} |
| D | not tuned here | On correctly graded data, D with c = 1 is A1 with A1's chosen weights. Its confidence sources are calibrated later on SciEntsBank dev data. |

**Output:**
- The choices are written to `experiments/raw_results/learner_model/choice.json`, and its SHA-256 is added to this protocol.
- The test stage refuses to run without that file.

**Choice record (14 Dec 2026):** `experiments/raw_results/learner_model/choice.json`, SHA-256 f664b313e7e3bc8f717100223b226243ff685bef467de6126482d29bddfd6b25.

## 12. Model D: calibrated grading confidence and the noisy-grading replay (fixed 14 Dec 2026, before any run)

**Why this design.** ASSISTments answers have no text, so no grader can be run on them. Instead, each ASSISTments answer borrows a real grading outcome from SciEntsBank:
- For an answer whose true label is y, draw at random (seeded) a SciEntsBank **dev** answer with the same gold 2-way label.
- Take that answer's grader verdict and confidence.
- This keeps each grader's real error rate for each class, and the real link between confidence and errors.
- Only dev answers are used (dev_ua and dev_uq, 1,524 answers). SciEntsBank test answers are never used here.

**Graders:**
- **B3:** the 2-way trained baseline with its frozen settings (C = 10, balanced), fitted on the fit split. Its verdict is "correct" when the calibrated P(correct) ≥ 0.5.
- **G1:** EduMind's rubric grader. Its verdict is "correct" when its EduMind-3 verdict is "correct". G1 is run once on the 1,524 dev answers.

**Confidence sources.** Each is c = an estimated P(this verdict is right), computed out-of-fold: 5 folds grouped by question, fitted on dev, logistic calibration.

| Source | Grader | Inputs to c |
|---|---|---|
| S1 classifier probability | B3 | the logit of B3's P(correct) |
| S2 agreement | G1 | whether G1 and B3 agree, and G1's verdict |
| S3 rubric completeness | G1 | (covered + 0.5 × partly) / ideas, the contradiction flag, and G1's verdict |
| S4 hybrid | G1 | everything in S1 to S3 |
| Oracle (ceiling, not a method) | both | c = 1 if the verdict is right, else 0 |

Calibration is reported with ECE on the out-of-fold predictions. Raw LLM self-confidence is never used.

**Replay:**
- Every ASSISTments answer, in train, validation and test, gets a borrowed grader verdict. Sampling seeds are fixed: 20261214, plus 1 and 2.
- BKT, Elo and the item rate are refitted on the noisy training labels, as they would be in use.
- Weights are not re-tuned: A1 keeps its chosen weights, and D uses A1's weights multiplied by c.
- Models update on the grader's verdicts. Scoring uses the **true** labels of the 625 test learners (settings A and B), so nothing is fitted to them. This is a separate experiment fixed in advance, not a re-run of the clean test.

**Reported:**
- AUC, log loss and ECE per model and grader, as the mean over the 3 seeds, with a learner-bootstrap CI for the first seed.
- D against A1 under the same grader, with a paired learner bootstrap and Holm correction.
- D is not expected to win. If it doesn't, that is reported, along with why.
