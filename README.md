<div align="center">

# EduMind

**An adaptive learning and tutoring platform that runs on your own laptop.**

EduMind learns how you learn, teaches from your own documents, and checks its answers against them.
The language model, your files and your notes never leave your computer.

[![CI](https://github.com/AjayKumar-repo/EduMind/actions/workflows/ci.yml/badge.svg)](https://github.com/AjayKumar-repo/EduMind/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
![Python 3.11](https://img.shields.io/badge/python-3.11-3776AB?logo=python&logoColor=white)
![React 19](https://img.shields.io/badge/react-19-61DAFB?logo=react&logoColor=black)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![Ollama](https://img.shields.io/badge/runs%20locally-Ollama-000000)

[Features](#features) · [How it works](#how-it-works) · [Getting started](#getting-started) · [Configuration](#configuration) · [Evaluation](#evaluation) · [Project structure](#project-structure)

<br/>

<img src="docs/screenshot-chat.png" alt="EduMind chat answering a question about photosynthesis from an uploaded PDF, with Strict sources on, a page citation and the supporting excerpt" width="900"/>

<sub>Strict sources on: the answer comes from the selected PDF, with its page and the passage that supports it.</sub>

</div>

---

## Features

| | |
|---|---|
| 📄 **Chat with your documents** | Ask about your PDFs and get answers with file and page citations. |
| 🛡️ **Strict sources** | An optional mode that answers only when a passage in your documents supports the answer, and otherwise says so and shows the closest passages. |
| 🎯 **Adaptive teaching** | Explanations follow your level (beginner, intermediate, advanced) and your preferred format: diagrams, spoken style, hands-on steps or memorisable notes. |
| ✅ **Checks of understanding** | After an explanation, EduMind asks one question, grades your answer against the key ideas, and re-teaches what you missed. |
| 📈 **Learner profile** | Your level and weak points are estimated from your answers, test scores and feedback, and you can always overrule them. |
| 📝 **Practice tests** | 16 multiple-choice questions per document across four thinking skills, with a score breakdown and a forgetting curve. |
| 🌐 **Live web search** | For questions that change over time, with linked, dated sources and citations checked against the page text. |
| 🧠 **Study tools** | Mind maps, two-voice audio overviews and a notes workspace with AI helpers. |

## How it works

```mermaid
flowchart LR
    A[Your message] --> B[Route<br/>intent and source]
    B --> C[Evidence<br/>your documents or the web]
    C --> D[Prompt<br/>intent + format + level + gaps]
    D --> E[Local model<br/>Qwen3 4B via Ollama]
    E --> F[Check sources<br/>verify citations]
    F --> G[Aid and check question]
    G --> H[Update learner profile]
    H -. next explanation .-> D
```

- **Learner profile.** Every piece of evidence *t* (a graded answer, a test score, a "too hard" or "too easy" click) moves an ability estimate: *a ← a + w(t − a)*, with *w* = 0.25. Below 0.38 you are taught as a beginner and above 0.72 as advanced, once there are at least three pieces of evidence.
- **Grading.** The model marks each key idea of the reference answer as covered, partly covered or missing, and code turns that into a verdict. Feedback is written afterwards and cannot change the verdict.
- **Documents.** PDFs are split into 500-character chunks, embedded with `all-MiniLM-L6-v2` and stored in a local Chroma database. Strict sources joins neighbouring chunks and ranks them by keywords (BM25) and meaning.
- **Everything local.** The model runs on your GPU through Ollama. Only web search, which you can switch off, sends a short query out.

| Part | Technology |
|---|---|
| Language model | [Ollama](https://ollama.com) running `qwen3:4b-instruct` (4-bit) |
| Document search | `all-MiniLM-L6-v2` embeddings in ChromaDB |
| Web search | Wikipedia, arXiv and GDELT by default; Tavily, Brave or SerpAPI with a key |
| Backend | Python 3.11, FastAPI |
| Frontend | React 19, TypeScript, Chart.js |

## Getting started

**You need** Python 3.11, Node.js 20 and [Ollama](https://ollama.com/download). The default model needs about 4 GB of GPU memory; it also runs on a CPU, slowly. Commands are for Windows PowerShell.

**1. Install**
```powershell
git clone https://github.com/AjayKumar-repo/EduMind.git
cd EduMind
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
npm --prefix frontend install
```

**2. Start the backend.** This also starts EduMind's own Ollama server on port 11435.
```powershell
.venv\Scripts\python -m uvicorn backend.api:app --host 127.0.0.1 --port 8000
```

**3. Download the model** (once, 2.5 GB), in a second terminal while the backend runs:
```powershell
$env:OLLAMA_HOST = "127.0.0.1:11435"
ollama pull qwen3:4b-instruct
```

**4. Start the frontend** and open http://localhost:3000:
```powershell
npm --prefix frontend start
```

## Configuration

Everything is optional. Copy `.env.example` to `.env` to change a default.

| Variable | Default | What it does |
|---|---|---|
| `EDUMIND_MODEL` | `qwen3:4b-instruct` | Any text model from the [Ollama library](https://ollama.com/library) |
| `EDUMIND_CONTEXT_TOKENS` | `8192` | Lower it if you run out of GPU memory |
| `EDUMIND_SEARCH_PROVIDER` | `auto` | `auto`, `tavily`, `brave`, `serpapi`, `open` or `off` |
| `TAVILY_API_KEY` | | Searches the whole web instead of Wikipedia, arXiv and GDELT |

**Privacy.** Your documents, notes and learner profile stay in `backend/data` and `backend/user_data` on your computer. When web search runs, a short query goes to the search provider and EduMind reads the pages it finds; turn it off with the **Web** button or `EDUMIND_SEARCH_PROVIDER=off`.

## Evaluation

The components were tested on public data, with confusion matrices and 95% confidence intervals. These are results for the parts, not for learning: no study with students has been done yet.

| Component | Result |
|---|---|
| Answers from documents | Correct answers rose from 29% without excerpts to 83% with them (SQuAD 2.0) |
| Strict sources | Unsupported answers fell from 43% to 16% on held-out questions, at the cost of refusing some answerable ones |
| Adapted explanations | An independent model recognised the requested level in 58% and the format in 68% of explanations (chance: 33% and 25%) |
| Understanding check | On 450 expert-graded SciEntsBank answers, the redesigned check reached macro-F1 0.58, up from 0.39 |

## Project structure

```
EduMind/
├── backend/            FastAPI server: chat, grading, learner profile, search, tests, studio
│   ├── api.py          HTTP endpoints
│   ├── chatbot.py      routing, evidence, prompts and streaming answers
│   ├── learner.py      learner profile and checks of understanding
│   ├── grading.py      rubric-based grading
│   ├── tutor.py        intents, teaching instructions and learning aids
│   ├── evidence.py     strict sources: quoted-evidence check
│   ├── passages.py     strict sources: passage search
│   └── web_search.py   live web search with citation checks
├── frontend/           React + TypeScript client
├── tests/              unit tests that need no language model
├── .env.example        optional settings
└── requirements.txt
```

## Development

```powershell
.venv\Scripts\python -m unittest discover tests   # backend tests
npx tsc --noEmit -p frontend                       # frontend type check
```

Every pull request runs both on GitHub Actions. See [CONTRIBUTING.md](CONTRIBUTING.md).

## Limits

A 4-billion-parameter model makes more mistakes than large cloud models, so check important answers against the cited page. The understanding check still marks about half of correct answers as only partly correct. Learning formats are preferences, not diagnoses: research does not show that matching a "learning style" improves results.

## License

[MIT](LICENSE) © 2026 Ajay Kumar
