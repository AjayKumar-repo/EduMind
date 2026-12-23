# Redesign of the understanding check — protocol, written before any new grader was run (10 Dec 2026)

## Why
On 450 expert-graded SciEntsBank test answers (v3, step 4) the current check accepted 1 of 150 correct answers, called 134 of them partial, and never accepted a wrong one (balanced accuracy 48%, kappa 0.22). Its prompt asks for a comment on what is missing *before* the verdict, and the model always finds something missing.

## Rules
- Nothing is tuned on the 450 test answers (`sample_ids.json`). They are graded once, by the design chosen below, after the choice is written into this file.
- Development data: SciEntsBank **training split** only. Sample: 100 answers per class (correct / partially correct / wrong = contradictory + irrelevant + non-domain), seed 20261211, excluding the questions used for worked examples.
- Labels: the corpus experts' labels, which are independent human annotations. No Claude labels are used here.
- Success is not a lower threshold. A design counts as better only if, on the test answers, it separates all three classes better: higher macro-F1 **and** higher balanced accuracy than the current check, with the recall for wrong answers reported next to the recall for correct ones, and the share of wrong answers accepted as correct reported.

## Designs compared on development data
- **G0, current check**: the app's prompt, unchanged (baseline).
- **G1, rubric**: verdict separated from feedback. The model only lists the key ideas of the reference answer, marks each as covered, partly covered or missing in the student's answer (same meaning in other words counts as covered; detail beyond the reference is not required), and says whether the answer contradicts the reference. **Code** turns this into a verdict. Feedback is written in a separate call, after the verdict, and cannot change it.
- **G2, rubric + graded examples**: G1 plus six fixed worked examples (two per class) from expert-graded training answers to three other questions, standing in for teacher-validated examples.

Partial-credit boundaries (computed by code from the same G1/G2 output, so they need no extra model calls):
- **R1, strict**: contradiction -> misunderstood; every key idea covered -> correct; at least one covered or partly covered -> partial; otherwise misunderstood.
- **R2, lenient on partly**: as R1, but correct when every key idea is at least partly covered and at least one is fully covered.
- **R3, majority**: as R1, but correct when at least two thirds of the key ideas are covered and none is missing.

Choice: the design and rule with the highest macro-F1 on the development sample; a tie (within 0.01) goes to the simpler one (G1 before G2, R1 before R2 before R3).

Model, temperature 0, seed 1, and the app's settings are unchanged. Every call waits until the graphics card is below 75 C (`scripts/run_llm_graders.py`).

## Reported
Confusion matrices, accuracy, balanced accuracy, macro-F1, recall per class, kappa, wrong answers accepted as correct, two-way agreement; 95% bootstrap intervals over questions; paired difference to G0 on the test answers. Results are reported whichever way they come out.

## Choice, made on development data only (10 Dec 2026, 18:20)
Development macro-F1: G0 0.383; G1 R1 0.555, R2 0.572, R3 0.573; G2 R1 0.345, R2 0.359, R3 0.355. R2 and R3 are within 0.01 of the best, so the simpler R2 is chosen: **G1 + R2**. G2 (worked examples from other questions) did much worse and accepted 27-30% of wrong answers as correct; it is dropped. The test answers have not been graded by any new design yet.
