# 🧠 EduMind AI

A personal tutor that works from your own PDFs, checks the live web for anything current, and adapts how it teaches to you. The language model, your documents and your notes stay on your computer, with no API key or usage fee.

## 🎯 Features
- **Chat** grounded in your documents, with file and page citations
- **Strict sources** (optional): answers only when a passage in your documents supports it
- **Live web search** for questions whose answers change, with linked, dated sources
- **Teaching that adapts**: diagrams, spoken explanations, exercises or flashcards, pitched at your level, with a quick check of understanding
- **Tests**: 16 multiple-choice questions across four thinking skills, with a score breakdown
- **Mind maps** and two-host **audio overviews** of the selected documents
- **Notes** with AI helpers (summarize, explain, key terms, flashcards, quiz, improve)
- **Learning-format assessment** to set a starting preference, which you can change at any time

## 🛠️ How it works
| Part | Technology |
|---|---|
| Language model | [Ollama](https://ollama.com) running `qwen3:4b-instruct` |
| Search | `all-MiniLM-L6-v2` embeddings in a local Chroma database |
| Web search | Wikipedia, arXiv and GDELT by default; Tavily, Brave or SerpAPI with a key |
| Backend | Python, FastAPI (`scripts/`) |
| Frontend | React, TypeScript (`kimi-chat/`) |

PDFs are split into 500-character passages and embedded. For each question, the five closest passages from the selected documents are given to the model along with the question.

Each question is routed to your documents, the web, both, or general knowledge. Web pages are read, not just their search snippets, and ranked by relevance, authority and date. Before an answer is shown, every citation is checked: if the cited page doesn't contain the names and numbers in the sentence, the citation is moved or removed. Answers that couldn't be verified as current say so.

### Strict sources
Turn on **Strict sources** in chat to answer only from the selected documents, without web search. For each question, the model must first copy a sentence that answers it, and code checks that the sentence is really there. If not, EduMind declines and shows the closest passages.

The check makes mistakes in both directions. In our research test on 200 questions, it cut unsupported answers from 43% to 16%, but correct answers also fell from 92% to 78%, because it turned away questions the source does answer. The app uses a lighter search than that test. On 120 development questions, the app's check turned away 10 of 60 answerable questions and let through 9 of 60 unanswerable ones. Summaries, quizzes and exercises are written from your sources but can't be checked this way.

### Privacy
When web search runs, a short search query based on your question goes to the search provider, and EduMind visits the pages it finds. Your documents and notes are never uploaded. Use the **Web** button in chat to turn search off, or set `EDUMIND_SEARCH_PROVIDER=off` in `.env` to stay offline.

### Searching the whole web
The default needs no key but covers only Wikipedia, arXiv and GDELT news, so it can miss breaking news, prices and smaller sites. For full coverage, copy `.env.example` to `.env`, add a `TAVILY_API_KEY`, and restart the backend.

## ▶️ Setup
You need Python 3.11, Node.js and [Ollama](https://ollama.com/download). The default model needs about 4 GB of GPU memory; without a GPU it still runs, but slowly. Commands below are for Windows PowerShell.

### 1. Install
```powershell
git clone https://github.com/AjayKumar-repo/EduMind.git
cd EduMind
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
npm --prefix kimi-chat install
```

### 2. Start the backend
This also starts EduMind's own Ollama server on port 11435.
```powershell
.venv\Scripts\python -m uvicorn scripts.api:app --host 127.0.0.1 --port 8000
```

### 3. Download the model
Only needed once (2.5 GB). Run it in a second terminal while the backend is running.
```powershell
$env:OLLAMA_HOST = "127.0.0.1:11435"
ollama pull qwen3:4b-instruct
```

### 4. Start the frontend
```powershell
npm --prefix kimi-chat start
```
Open http://localhost:3000. The frontend must run on port 3000.

The first run needs the internet to download the model, the embedding model and the packages. To use a different model, see `.env.example`.

### Run the tests
```powershell
.venv\Scripts\python -m unittest discover tests
```

## ⚠️ Limits
A 4-billion-parameter model makes more mistakes than large cloud models. Check important answers against the cited page. Learning formats are preferences, not diagnoses: research doesn't show that matching a "learning style" improves results.

## 👨‍💻 Author
**Ajay Kumar**: Aspiring AI Engineer, AIML Student
