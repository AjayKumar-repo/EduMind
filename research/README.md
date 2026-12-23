# Research code: grading errors and learner modelling in EduMind

Code, protocols and results for the paper *When the Grader Errs: Short-Answer Grading and Learner Modelling in a Local LLM Tutor*. The graders are EduMind's own (`../backend/grading.py`, `../backend/learner.py`), so this folder must stay inside the EduMind repository.

| Question | Where |
|---|---|
| Balanced test of the original and redesigned check; effect on the taught level | `balanced_test/` |
| Full official SciEntsBank test; trained baseline | `scripts/run_llm_graders.py`, `scripts/run_grading_baselines.py`, `scripts/compare_check_with_baseline.py` |
| Predicting the next answer (item rate, tutor's rule, BKT, Elo-style) | `scripts/run_learner_models.py` |
| Carrying grading errors into the learner models; confidence weighting | `scripts/run_model_d.py` |

`src/edumind_research/` holds the models and metrics, `protocols/` the written plans, and `results/` the results reported in the paper.

## Install
Python 3.11. From the repository root:

```
pip install -r requirements.txt
pip install -r research/requirements.txt
```

## Data (not included)
- **SciEntsBank** (CC BY 4.0): download the four Parquet files of [nkazi/SciEntsBank](https://huggingface.co/datasets/nkazi/SciEntsBank) into `data/raw/scientsbank/` as `train-00001.parquet`, `test-ua-00001.parquet`, `test-uq-00001.parquet` and `test-ud-00001.parquet`.
- **ASSISTments 2009-2010, corrected skill-builder data**: read and accept the terms on the [ASSISTments data page](https://sites.google.com/site/assistmentsdata/home/2009-2010-assistment-data/skill-builder-data-2009-2010), then save `skill_builder_data_corrected_collapsed.csv` in `data/raw/assistments/`. The terms do not allow sharing the data or identifying students, so this repository contains no ASSISTments records, student IDs or per-student predictions. The split is recreated from a fixed seed; the script checks the file's SHA-256.

## Reproduce
Run from `research/`. Nothing below needs a GPU: the language model's saved outputs are in `results/llm_graders_cache.jsonl`.

```
python -m scripts.prepare_datasets --dataset scientsbank
python -m balanced_test.run

mkdir -p experiments/raw_results
cp results/llm_graders_cache.jsonl experiments/raw_results/
python -m scripts.run_grading_baselines --stage dev
python -m scripts.run_grading_baselines --stage test
python -m scripts.run_llm_graders --analyse
python -m scripts.compare_check_with_baseline
python -m scripts.report_grading

python -m scripts.prepare_assistments
python -m scripts.run_learner_models --stage dev
python -m scripts.run_learner_models --stage test
python -m scripts.run_model_d --pool
python -m scripts.run_model_d --replay

python -m pytest tests
```

New output goes to `experiments/`, for comparison with `results/`. The scripts refuse to overwrite test results; delete `experiments/` to start again. To grade the answers yourself, leave out the saved outputs and use `run_llm_graders --run` and `--dev-g1` with [Ollama](https://ollama.com) and `qwen3:4b-instruct` (many hours on a laptop GPU). Repeated runs can differ slightly: 426 of 450 verdicts were identical in ours.

## Known correction
Until 23 December 2026 this code swapped the SciEntsBank labels "contradictory" and "partially correct or incomplete". The three-class results on the full test were recomputed after the fix, so the full-test stage was run twice; the protocol, grid, seeds and split did not change. The comparison of the check with the baseline was added after the results were known. Two-class, balanced-test and ASSISTments results were not affected.

## Limits
No learner used EduMind in these experiments. The level simulation uses simulated learners, and the grading errors in the ASSISTments experiment were transferred from SciEntsBank.

## Credits
- SciEntsBank: M. Dzikovska et al., "SemEval-2013 Task 7: The Joint Student Response Analysis and 8th Recognizing Textual Entailment Challenge," SemEval 2013. The saved model outputs contain key ideas derived from its reference answers (CC BY 4.0).
- ASSISTments: we thank the ASSISTments TestBed for the data. M. Feng, N. Heffernan and K. Koedinger, "Addressing the assessment challenge with an online system that tutors as it assesses," *User Modeling and User-Adapted Interaction* 19, 243-266, 2009.
- The experiment and analysis scripts were written with the help of Claude (Anthropic).

Code licence: MIT, see `../LICENSE`.
