# EduMind's language-model graders on the full official SciEntsBank test sets: protocol

Written 11 Dec 2026, before the run. RQ3.

## What is run
- **G0**: the earlier understanding check (`backend/learner.py`, `CHECK_PROMPT`), unchanged.
- **G1 + R2**: the current grader (`backend/grading.py`): rubric of key ideas, verdict by rule R2 in code. Chosen in December on 300 training answers (balanced_test); nothing is changed or tuned here.
- Model qwen3:4b-instruct (Q4_K_M) through Ollama, temperature 0, seed 1, app settings unchanged. No worked examples.
- All 5,835 official test answers (UA 540, UQ 733, UD 4,562), in that order, so each smaller set is complete before the next starts. Every call waits until the GPU is below 75 °C (`config/base.yaml`).

## Reported
- EduMind-3 (correct / partial / misunderstood) and 2-way (correct / not) for both graders; official 3-way for G1 only (G1's contradiction flag gives contradictory; G0 cannot separate contradictory from incorrect, so no official 3-way is reported for it).
- Macro-F1 (primary), weighted F1, accuracy, kappa, per-class recall, confusion matrices; 95% bootstrap intervals over questions; exact McNemar test G1 vs G0 per test set.
- Unparseable replies are counted and scored as misunderstood (G1: incorrect), as in the app.
- Compared with the non-LLM baselines of `grading_baselines.md` on the same answers. If a baseline beats the language-model grader, that is reported.
- Reproducibility: G1 verdicts on the 450 answers graded in December (balanced_test) are compared with this run's verdicts on the same answers.

## Caveats stated in advance
- The baselines are trained on SciEntsBank training answers; G0 and G1 are not trained on SciEntsBank at all. This is a comparison of approaches, not of equally informed systems.
- Results on 5-way or published SemEval systems are not directly comparable: the LLM graders produce EduMind-3 verdicts only.
