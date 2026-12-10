import asyncio
import json
import logging
import os
import re
from contextlib import asynccontextmanager
from typing import List, Literal, Optional

import pypdf
from fastapi import FastAPI, File, HTTPException, Path, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

# llm_config loads .env, so import it before anything that reads settings.
from scripts.llm_config import (
    CHAT_MODEL, TEST_MODEL, UTILITY_MODEL, LLMError, llm_chat, missing_models, server_running, start_server,
)
from scripts.assessment import router as assessment_router
from scripts.chatbot import answer_question, chat_events, clear_history
from scripts.studio import build_audio_script, build_mindmap
from scripts import notes_store, web_search
from scripts.ingest import PDF_DIRECTORY, rebuild_vectorstore
from scripts.learner import router as learner_router
from scripts.reports_feature import router as reports_router
from scripts.test_feature import create_mcq_test
from scripts.websocket_chat import router as ws_router

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")

MAX_UPLOAD_BYTES = 50 * 1024 * 1024
MAX_SUMMARY_CHARS = 8000


@asynccontextmanager
async def lifespan(app: FastAPI):
    model_server = await asyncio.to_thread(start_server)
    missing = await asyncio.to_thread(missing_models)
    if missing:
        logging.warning(f"AI features won't work until these models are downloaded (see README): {', '.join(missing)}")
    logging.info(f"Local models: chat={CHAT_MODEL}, tests={TEST_MODEL}, utility={UTILITY_MODEL}")
    search = web_search.status()
    logging.log(logging.INFO if search["available"] else logging.WARNING, f"Web search: {search['warning'] or search['label']}")
    await rebuild_vectorstore()
    try:
        yield
    finally:
        if model_server:
            model_server.terminate()


app = FastAPI(title="EduMind API", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://127.0.0.1:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(assessment_router)
app.include_router(ws_router)
app.include_router(learner_router)
app.include_router(reports_router, prefix="/api/reports", tags=["reports"])


# --- Helpers ---

def safe_pdf_path(doc_name: str) -> str:
    """Resolve a document name to a path inside PDF_DIRECTORY, rejecting path tricks."""
    name = os.path.basename(doc_name or "")
    if not name or name != doc_name or name in (".", "..") or not name.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Invalid document name.")
    return os.path.join(PDF_DIRECTORY, name)


def llm_http_error(e: Exception) -> HTTPException:
    if isinstance(e, LLMError):
        return HTTPException(status_code=502, detail=str(e))
    return HTTPException(status_code=500, detail=f"Internal error: {e}")


# --- Models ---

class ChatRequest(BaseModel):
    message: str
    active_documents: Optional[List[str]] = None
    learning_style: Optional[str] = None
    web_mode: Literal["auto", "on", "off"] = "auto"
    strict: bool = False  # answer only from active_documents, after checking for evidence


class StudioRequest(BaseModel):
    documents: List[str]


class NoteIn(BaseModel):
    title: Optional[str] = None
    body: Optional[str] = None
    source: Optional[str] = None


class NoteAssistRequest(BaseModel):
    text: str
    action: str


class GenerateTestRequest(BaseModel):
    document_chunks: List[str]


class SummarizeRequest(BaseModel):
    text: str


# --- Routes ---

@app.get("/")
def read_root():
    return {"message": "EduMind API is up and running."}


@app.get("/health")
def health():
    return {
        "status": "ok",
        "model_server_running": server_running(),
        "missing_models": missing_models(),
        "web_search": web_search.status(),
        "models": {"chat": CHAT_MODEL, "tests": TEST_MODEL, "utility": UTILITY_MODEL},
    }


@app.post("/chat/")
async def chat_endpoint(req: ChatRequest):
    if not req.message.strip():
        raise HTTPException(status_code=400, detail="Message is empty.")
    logging.info(f"Chat request (documents: {req.active_documents})")
    try:
        done = await answer_question(req.message, req.active_documents, req.learning_style, req.web_mode, req.strict)
        return {"answer": done["text"], **{k: done[k] for k in ("notice", "basis", "web_sources", "document_sources", "declined")}}
    except Exception as e:
        logging.error(f"Chat endpoint error: {e}", exc_info=not isinstance(e, LLMError))
        raise llm_http_error(e)


@app.post("/chat/stream")
async def chat_stream_endpoint(req: ChatRequest):
    """Stream the answer as one JSON event per line (see chatbot.chat_events)."""
    if not req.message.strip():
        raise HTTPException(status_code=400, detail="Message is empty.")
    logging.info(f"Streaming chat request (documents: {req.active_documents}, web: {req.web_mode}, strict: {req.strict})")

    def lines():
        try:
            for event in chat_events(req.message, req.active_documents, req.learning_style, req.web_mode, strict=req.strict):
                yield json.dumps(event, ensure_ascii=False) + "\n"
        except LLMError as e:
            yield json.dumps({"type": "error", "text": str(e)}) + "\n"
        except Exception as e:
            logging.error(f"Chat stream interrupted: {e}", exc_info=True)
            yield json.dumps({"type": "error", "text": "The answer was interrupted. Please try again."}) + "\n"

    return StreamingResponse(
        lines(),
        media_type="application/x-ndjson",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@app.get("/web-search/status")
def web_search_status():
    return web_search.status()


@app.post("/chat/reset")
def reset_chat():
    clear_history()
    return {"message": "Chat history cleared."}


@app.post("/generate-test")
async def generate_test_endpoint(req: GenerateTestRequest):
    logging.info(f"Test generation request with {len(req.document_chunks)} chunks.")
    if not req.document_chunks:
        raise HTTPException(status_code=400, detail="No document chunks provided.")
    try:
        generated_test = await asyncio.to_thread(create_mcq_test, req.document_chunks)
    except Exception as e:
        logging.error(f"Error during test generation: {e}", exc_info=not isinstance(e, LLMError))
        raise llm_http_error(e)
    if not generated_test.get("questions"):
        raise HTTPException(status_code=502, detail="The AI did not return any valid questions. Please try again.")
    return generated_test


@app.get("/quote/daily")
async def get_daily_quote():
    prompt = (
        "Generate a single, short, inspirational quote about learning or studying. "
        "Return only the quote as plain text, without quotation marks or any extra text."
    )
    try:
        content = await asyncio.to_thread(
            llm_chat, [{"role": "user", "content": prompt}], UTILITY_MODEL, max_tokens=80, temperature=0.9
        )
        return {"quote": content.strip().strip('"').strip()}
    except Exception as e:
        logging.error(f"Error fetching daily quote: {e}")
        raise llm_http_error(e)


@app.post("/summarize")
async def summarize_text(req: SummarizeRequest):
    """Summarize highlighted text."""
    text = req.text.strip()
    if not text:
        raise HTTPException(status_code=400, detail="No text provided.")
    if len(text) > MAX_SUMMARY_CHARS:
        raise HTTPException(status_code=400, detail=f"Text is too long to summarize (max {MAX_SUMMARY_CHARS} characters).")
    messages = [{"role": "user", "content": f'Provide a concise summary or definition for the following: "{text}"'}]
    try:
        summary = await asyncio.to_thread(llm_chat, messages, UTILITY_MODEL, max_tokens=600)
        return {"summary": summary.strip()}
    except Exception as e:
        logging.error(f"Error summarizing text: {e}")
        raise llm_http_error(e)


# --- Documents ---

@app.post("/upload-document/")
async def upload_document(file: UploadFile = File(...)):
    file_location = safe_pdf_path(file.filename or "")
    contents = await file.read()
    if len(contents) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=400, detail="File is larger than 50 MB.")
    if not contents.startswith(b"%PDF"):
        raise HTTPException(status_code=400, detail="That file is not a valid PDF.")
    try:
        os.makedirs(PDF_DIRECTORY, exist_ok=True)
        with open(file_location, "wb") as f:
            f.write(contents)
        logging.info(f"Uploaded file saved to {file_location}")
        await rebuild_vectorstore()
        return {"message": f"File '{file.filename}' uploaded successfully. Knowledge base updated."}
    except Exception as e:
        logging.error(f"Error uploading file: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Could not upload file: {e}")


@app.delete("/delete-document/{doc_name:path}")
async def delete_document_endpoint(doc_name: str = Path(..., description="The name of the document to delete")):
    file_path = safe_pdf_path(doc_name)
    if not os.path.exists(file_path):
        raise HTTPException(status_code=404, detail="Document not found.")
    try:
        os.remove(file_path)
        logging.info(f"Deleted file: {file_path}")
        await rebuild_vectorstore()
        return {"message": f"File '{doc_name}' deleted successfully. Knowledge base updated."}
    except Exception as e:
        logging.error(f"Error deleting file '{doc_name}': {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Could not delete file: {e}")


_BIBLIOGRAPHY = re.compile(r"^[ 	]*(?:\d+\.?[ 	]+)?(?:references|bibliography|works cited)[ 	]*$", re.IGNORECASE | re.MULTILINE)


def _drop_bibliography(text: str) -> str:
    """Cut the reference list off the end, so tests and mind maps aren't built from journal names and page numbers."""
    headings = [m.start() for m in _BIBLIOGRAPHY.finditer(text) if m.start() > len(text) / 2]
    return text[: headings[-1]] if headings else text


def _extract_pdf_text(file_path: str) -> str:
    with open(file_path, "rb") as f:
        reader = pypdf.PdfReader(f)
        return _drop_bibliography("\n".join(page.extract_text() or "" for page in reader.pages))


@app.get("/document-text/{doc_name:path}")
async def get_document_text(doc_name: str):
    """Return the full text of a PDF (used by the test generator)."""
    file_path = safe_pdf_path(doc_name)
    if not os.path.exists(file_path):
        raise HTTPException(status_code=404, detail="Document not found.")
    try:
        text_content = await asyncio.to_thread(_extract_pdf_text, file_path)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to extract text from PDF: {e}")
    if not text_content.strip():
        raise HTTPException(status_code=422, detail="No text could be extracted from this PDF (it may be scanned images).")
    return {"content": text_content}


def _gather_documents_text(names: List[str]) -> str:
    parts = []
    for name in names:
        path = safe_pdf_path(name)
        if not os.path.exists(path):
            raise HTTPException(status_code=404, detail=f"Document not found: {name}")
        parts.append(f"## {name}\n{_extract_pdf_text(path)}")
    text = "\n\n".join(parts)
    if not text.replace("#", "").strip():
        raise HTTPException(status_code=422, detail="No text could be extracted from the selected documents.")
    return text


async def _run_studio(req: StudioRequest, builder, label: str):
    if not req.documents:
        raise HTTPException(status_code=400, detail="Select at least one document in Sources first.")
    text = await asyncio.to_thread(_gather_documents_text, req.documents)
    try:
        return await asyncio.to_thread(builder, text, req.documents)
    except ValueError as e:
        raise HTTPException(status_code=502, detail=str(e))
    except Exception as e:
        logging.error(f"{label} error: {e}", exc_info=not isinstance(e, LLMError))
        raise llm_http_error(e)


@app.post("/studio/mindmap")
async def mindmap_endpoint(req: StudioRequest):
    """Build a hierarchical mind map of the selected documents."""
    return await _run_studio(req, build_mindmap, "Mind map")


@app.post("/studio/audio-overview")
async def audio_overview_endpoint(req: StudioRequest):
    """Write a two-host podcast script about the selected documents (spoken in the browser)."""
    return await _run_studio(req, build_audio_script, "Audio overview")


# --- Notes ---

@app.get("/notes")
async def list_notes_endpoint():
    return {"notes": await asyncio.to_thread(notes_store.list_notes)}


@app.post("/notes")
async def create_note_endpoint(note: NoteIn):
    return await asyncio.to_thread(notes_store.create_note, note.title or "", note.body or "", note.source)


@app.put("/notes/{note_id}")
async def update_note_endpoint(note_id: str, note: NoteIn):
    updated = await asyncio.to_thread(notes_store.update_note, note_id, note.title, note.body)
    if not updated:
        raise HTTPException(status_code=404, detail="Note not found.")
    return updated


@app.delete("/notes/{note_id}")
async def delete_note_endpoint(note_id: str):
    if not await asyncio.to_thread(notes_store.delete_note, note_id):
        raise HTTPException(status_code=404, detail="Note not found.")
    return {"message": "Note deleted."}


@app.post("/notes/assist")
async def note_assist_endpoint(req: NoteAssistRequest):
    """Run an AI helper (summarize, explain, flashcards, ...) on note text."""
    if req.action not in notes_store.ASSIST_PROMPTS:
        raise HTTPException(status_code=400, detail=f"Unknown action '{req.action}'.")
    text = req.text.strip()
    if not text:
        raise HTTPException(status_code=400, detail="Write or select some text first.")
    if len(text) > 14_000:
        raise HTTPException(status_code=400, detail="That's too much text at once (max 14,000 characters). Select a smaller part.")
    try:
        return {"result": await asyncio.to_thread(notes_store.assist, text, req.action)}
    except Exception as e:
        logging.error(f"Note assist error: {e}", exc_info=not isinstance(e, LLMError))
        raise llm_http_error(e)


@app.get("/documents")
async def list_documents():
    if not os.path.exists(PDF_DIRECTORY):
        return {"documents": []}
    pdf_files = sorted(f for f in os.listdir(PDF_DIRECTORY) if f.lower().endswith(".pdf"))
    return {"documents": pdf_files}
