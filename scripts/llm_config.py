"""Shared settings and a small client for the local language model (Ollama).

Nothing here talks to the internet: the model runs on this computer and needs no API key.
"""
import json
import logging
import os
import shutil
import subprocess
import time
from pathlib import Path
from typing import Dict, Iterator, List, Optional, Union
from urllib.parse import urlparse

import requests
from dotenv import load_dotenv

logger = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parent.parent

# Load the repo-root .env no matter which directory the server is started from.
load_dotenv(ROOT / ".env")

# Keep the local Chroma database from sending usage telemetry.
os.environ.setdefault("ANONYMIZED_TELEMETRY", "False")

# EduMind runs its own Ollama server on 11435 so it never clashes with one you already use on 11434.
OLLAMA_URL = os.getenv("EDUMIND_OLLAMA_URL", "http://127.0.0.1:11435").rstrip("/")
OLLAMA_MODELS_DIR = os.getenv("EDUMIND_OLLAMA_MODELS", str(ROOT / "ollama-models"))

# One model for every feature by default: a 4 GB GPU can only hold one at a time.
CHAT_MODEL = os.getenv("EDUMIND_MODEL", "qwen3:4b-instruct")
TEST_MODEL = os.getenv("EDUMIND_TEST_MODEL", CHAT_MODEL)
UTILITY_MODEL = os.getenv("EDUMIND_UTILITY_MODEL", CHAT_MODEL)  # quotes, summaries

# Prompt + answer must fit in this many tokens. 8192 fits a 4B model in 4 GB of GPU memory.
# Every request uses the same value, because changing it makes Ollama reload the model.
CONTEXT_TOKENS = int(os.getenv("EDUMIND_CONTEXT_TOKENS", "8192"))
# Ollama's own estimate leaves a third of a 4B model on the CPU of a 4 GB GPU, which is ~5x slower.
# Ask for every layer on the GPU; if that doesn't fit, _post falls back to Ollama's choice.
_gpu_options: dict = {"num_gpu": 99}
# Requests queue behind each other on one GPU, so allow much longer than a cloud API would need.
DEFAULT_TIMEOUT = 600


class LLMError(RuntimeError):
    """Raised when the local model call fails; the message is safe to show to users."""


def server_running() -> bool:
    try:
        return requests.get(f"{OLLAMA_URL}/api/version", timeout=3).ok
    except requests.RequestException:
        return False


def missing_models() -> List[str]:
    """Configured models that are not downloaded yet (all of them if the server is down)."""
    wanted = sorted({CHAT_MODEL, TEST_MODEL, UTILITY_MODEL})
    try:
        tags = requests.get(f"{OLLAMA_URL}/api/tags", timeout=5).json().get("models", [])
    except (requests.RequestException, ValueError):
        return wanted
    have = {m["name"] for m in tags}
    return [m for m in wanted if m not in have and f"{m}:latest" not in have]


def _find_ollama() -> Optional[str]:
    fallback = Path(os.getenv("LOCALAPPDATA", "")) / "Programs" / "Ollama" / "ollama.exe"
    return shutil.which("ollama") or (str(fallback) if fallback.is_file() else None)


def start_server() -> Optional[subprocess.Popen]:
    """Start EduMind's Ollama server unless it is already running. Returns the process if we started it."""
    if server_running():
        return None
    url = urlparse(OLLAMA_URL)
    if url.hostname not in ("127.0.0.1", "localhost"):
        logger.warning(f"No Ollama server at {OLLAMA_URL}; AI features will fail until it is up.")
        return None
    exe = _find_ollama()
    if not exe:
        logger.warning("Ollama is not installed (https://ollama.com/download); AI features will fail.")
        return None

    Path(OLLAMA_MODELS_DIR).mkdir(parents=True, exist_ok=True)
    (ROOT / "logs").mkdir(exist_ok=True)
    env = {
        **os.environ,
        "OLLAMA_HOST": f"127.0.0.1:{url.port or 11434}",
        "OLLAMA_MODELS": OLLAMA_MODELS_DIR,
        # Settings that let a 4B model and its context fit on a 4 GB GPU.
        "OLLAMA_FLASH_ATTENTION": "1",
        "OLLAMA_KV_CACHE_TYPE": "q8_0",
        "OLLAMA_NUM_PARALLEL": "1",
        "OLLAMA_MAX_LOADED_MODELS": "1",
        # Old prompts are otherwise kept in system RAM (over 1 GB), which crashed the model on an 8 GB laptop.
        "LLAMA_ARG_CACHE_RAM": os.getenv("LLAMA_ARG_CACHE_RAM", "0"),
    }
    with open(ROOT / "logs" / "ollama.log", "ab") as log:
        process = subprocess.Popen([exe, "serve"], env=env, stdout=log, stderr=log)
    for _ in range(40):
        if server_running():
            logger.info(f"Started the local model server at {OLLAMA_URL}")
            return process
        if process.poll() is not None:
            break
        time.sleep(0.5)
    logger.warning("The local model server did not start; see logs/ollama.log.")
    return process


def _post(payload: dict, timeout: int, stream: bool) -> requests.Response:
    payload["options"] = {**payload["options"], **_gpu_options}
    try:
        response = requests.post(f"{OLLAMA_URL}/api/chat", json=payload, timeout=(5, timeout), stream=stream)
    except requests.Timeout as e:
        raise LLMError("The local model took too long to answer. Close other heavy apps and try again.") from e
    except requests.RequestException as e:
        raise LLMError("The local model server isn't running. Restart the EduMind backend, and check that Ollama is installed.") from e

    if response.ok:
        return response
    try:
        detail = response.json().get("error", response.text)
    except ValueError:
        detail = response.text
    if response.status_code == 404:
        raise LLMError(f"The model '{payload['model']}' isn't downloaded yet. See 'Download the model' in the README.")
    if response.status_code == 500 and _gpu_options:
        logger.warning(f"The model didn't fit on the GPU, sharing it with the CPU instead (slower): {detail}")
        _gpu_options.clear()
        payload["options"].pop("num_gpu", None)
        return _post(payload, timeout, stream)
    raise LLMError(f"Local model error {response.status_code}: {detail}")


def _payload(
    messages: List[Dict[str, str]],
    model: str,
    stream: bool,
    max_tokens: Optional[int],
    temperature: float,
    response_format: Union[str, dict, None] = None,
    seed: Optional[int] = None,
) -> dict:
    options: dict = {"num_ctx": CONTEXT_TOKENS, "temperature": temperature, "num_predict": max_tokens or 2048}
    if seed is not None:
        options["seed"] = seed
    payload: dict = {"model": model, "messages": messages, "stream": stream, "options": options, "keep_alive": "30m"}
    if response_format:
        payload["format"] = response_format
    return payload


def llm_chat(
    messages: List[Dict[str, str]],
    model: str = CHAT_MODEL,
    timeout: int = DEFAULT_TIMEOUT,
    response_format: Union[str, dict, None] = None,
    max_tokens: Optional[int] = None,
    temperature: float = 0.3,
    seed: Optional[int] = None,
) -> str:
    """Return the model's whole reply. `response_format` is "json" or a JSON schema the reply must follow."""
    response = _post(_payload(messages, model, False, max_tokens, temperature, response_format, seed), timeout, stream=False)
    try:
        return response.json()["message"]["content"] or ""
    except (KeyError, ValueError) as e:
        raise LLMError(f"Unexpected response from the local model: {e}") from e


def llm_stream(
    messages: List[Dict[str, str]],
    model: str = CHAT_MODEL,
    timeout: int = DEFAULT_TIMEOUT,
    max_tokens: Optional[int] = None,
    temperature: float = 0.3,
) -> Iterator[str]:
    """Yield the reply piece by piece as it is generated. Closing the iterator stops the model."""
    response = _post(_payload(messages, model, True, max_tokens, temperature), timeout, stream=True)
    with response:
        try:
            for line in response.iter_lines():
                if not line:
                    continue
                event = json.loads(line)
                if "error" in event:
                    raise LLMError(f"Local model error: {event['error']}")
                delta = event.get("message", {}).get("content")
                if delta:
                    yield delta
        except requests.RequestException as e:
            raise LLMError("The local model stopped responding. Please try again.") from e


def parse_json_object(raw_text: str) -> dict:
    """Pull the first JSON object out of a model reply (tolerates code fences and prose)."""
    start, end = raw_text.find("{"), raw_text.rfind("}")
    if start == -1 or end == -1:
        raise ValueError("No JSON object found in the AI response.")
    return json.loads(raw_text[start : end + 1])
