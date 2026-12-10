# Contributing to EduMind

Thanks for helping. EduMind is a student project, so small, focused pull requests are easiest to review.

## Set up
Follow [Getting started](README.md#getting-started). You need the language model only to try changes in the app; the unit tests run without it.

## Before you open a pull request
```powershell
.venv\Scripts\python -m unittest discover tests
npx tsc --noEmit -p frontend
```
Both also run on GitHub Actions for every pull request.

## Guidelines
- Keep everything able to run on a laptop with about 4 GB of GPU memory and 8 GB of RAM.
- Never add code that sends a user's documents or notes off the computer.
- Prompts that the program must read (verdicts, test items) should ask for JSON with a schema, and keys should be named so that alphabetical order is the order of reasoning: Ollama writes keys alphabetically.
- If you change how answers are graded or how the learner profile moves, say in the pull request how you tested it.

## Reporting a bug
Open an issue with the bug report form, and include the model, your hardware and the backend log if you can.
