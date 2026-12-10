// Shared calls to the EduMind backend.
export const API_BASE_URL = "http://127.0.0.1:8000";

export const BACKEND_UNREACHABLE =
  "Can't reach the EduMind backend at http://127.0.0.1:8000. Is it running?";

async function errorDetail(response: Response): Promise<string> {
  const data = await response.json().catch(() => ({} as { detail?: string }));
  return (data as { detail?: string }).detail || `Request failed (${response.status})`;
}

function friendly(error: unknown): Error {
  if (error instanceof DOMException && error.name === "AbortError") return error as Error;
  if (error instanceof TypeError) return new Error(BACKEND_UNREACHABLE);
  return error instanceof Error ? error : new Error(String(error));
}

export type LearningFormat = "pictorial" | "vocal" | "kinesthetic" | "memorizer";
export type WebMode = "auto" | "on" | "off";

export type WebSource = {
  id: number;
  title: string;
  publisher: string;
  url: string;
  published: string | null;
  date_kind: "published" | "updated";
  retrieved: string;
  support: string;
  official: boolean;
  cited: boolean;
  confirms: boolean; // an official page that names the answer but wasn't cited in the text
};
export type DocumentSource = { name: string; page: number; excerpt: string };

export type Aid =
  | { kind: "pictorial"; heading: string; stages: { name: string; parts: string[]; what: string }[] }
  | { kind: "vocal"; recap: string; terms: { name: string; plain_meaning: string }[] }
  | { kind: "kinesthetic"; challenge: string; starter_code: string; steps: string[]; worked_solution: string }
  | { kind: "memorizer"; cards: { cue: string; meaning: string }[]; memory_tip: string };
export type UnderstandingCheck = { ask: string; good_answer: string };

export type ChatEvent =
  | { type: "status"; text: string }
  | { type: "start"; intent: string; route: string; level: string; notice: string | null }
  | { type: "delta"; text: string }
  | {
      type: "done";
      text: string;
      notice: string | null;
      basis: ("web" | "documents" | "general")[];
      web_sources: WebSource[];
      document_sources: DocumentSource[];
      declined: boolean; // strict sources found no evidence; document_sources are then the closest passages
    }
  | { type: "aid"; topic: string; check: UnderstandingCheck; aid: Aid | null }
  | { type: "error"; text: string };

/** Ask a question, calling onEvent as the answer is prepared. The backend sends one JSON event per line. */
export async function streamChat(
  body: { message: string; active_documents: string[]; learning_style?: string | null; web_mode: WebMode; strict: boolean },
  onEvent: (event: ChatEvent) => void,
  signal?: AbortSignal,
): Promise<void> {
  let response: Response;
  try {
    response = await fetch(`${API_BASE_URL}/chat/stream`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
      signal,
    });
  } catch (error) {
    throw friendly(error);
  }
  if (!response.ok || !response.body) throw new Error(await errorDetail(response));

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  try {
    for (;;) {
      const { done, value } = await reader.read();
      buffer += done ? "\n" : decoder.decode(value, { stream: true });
      const lines = buffer.split("\n");
      buffer = lines.pop() ?? "";
      for (const line of lines) {
        if (!line.trim()) continue;
        const event = JSON.parse(line) as ChatEvent;
        if (event.type === "error") throw new Error(event.text);
        onEvent(event);
      }
      if (done) break;
    }
  } catch (error) {
    throw friendly(error);
  }
}

export type MindMapNode = { title: string; note?: string; children: MindMapNode[] };
export type AudioScript = { title: string; segments: { speaker: "Maya" | "Leo"; text: string }[] };

async function postStudio<T>(path: string, documents: string[], signal?: AbortSignal): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${API_BASE_URL}${path}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ documents }),
      signal,
    });
  } catch (error) {
    throw friendly(error);
  }
  if (!response.ok) throw new Error(await errorDetail(response));
  return response.json();
}

export const generateMindMap = (documents: string[], signal?: AbortSignal) =>
  postStudio<MindMapNode>("/studio/mindmap", documents, signal);

export const generateAudioScript = (documents: string[], signal?: AbortSignal) =>
  postStudio<AudioScript>("/studio/audio-overview", documents, signal);

// ---------- Notes ----------
export type Note = {
  id: string;
  title: string;
  body: string;
  createdAt: number;
  updatedAt: number;
  source?: string;
};

export type NoteAction = "summarize" | "explain" | "key_terms" | "flashcards" | "quiz" | "improve";

async function jsonRequest<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${API_BASE_URL}${path}`, {
      ...init,
      headers: { "Content-Type": "application/json", ...(init?.headers || {}) },
    });
  } catch (error) {
    throw friendly(error);
  }
  if (!response.ok) throw new Error(await errorDetail(response));
  return response.json();
}

export const notesApi = {
  list: () => jsonRequest<{ notes: Note[] }>("/notes").then((d) => d.notes),
  create: (note: { title?: string; body?: string; source?: string }) =>
    jsonRequest<Note>("/notes", { method: "POST", body: JSON.stringify(note) }),
  update: (id: string, note: { title?: string; body?: string }) =>
    jsonRequest<Note>(`/notes/${encodeURIComponent(id)}`, { method: "PUT", body: JSON.stringify(note) }),
  remove: (id: string) => jsonRequest<{ message: string }>(`/notes/${encodeURIComponent(id)}`, { method: "DELETE" }),
  assist: (text: string, action: NoteAction, signal?: AbortSignal) =>
    jsonRequest<{ result: string }>("/notes/assist", { method: "POST", body: JSON.stringify({ text, action }), signal }).then(
      (d) => d.result,
    ),
};

// ---------- Learner profile ----------
export type LevelSetting = "auto" | "beginner" | "intermediate" | "advanced";
export type Learner = {
  level_setting: LevelSetting;
  level: Exclude<LevelSetting, "auto">;
  evidence: number;
  evidence_needed: number;
  suggested_format: LearningFormat | null;
  topics: { name: string; mastery: number; evidence: number; weak_points: string[] }[];
};
export type CheckResult = {
  verdict: "correct" | "partial" | "misunderstood";
  comment: string;
  gap: string | null;
  learner: Learner;
};

const send = (method: string, data?: unknown): RequestInit => ({ method, body: data === undefined ? undefined : JSON.stringify(data) });

export const learnerApi = {
  get: () => jsonRequest<Learner>("/learner"),
  setLevel: (level_setting: LevelSetting) => jsonRequest<Learner>("/learner", send("PUT", { level_setting })),
  forget: () => jsonRequest<Learner>("/learner", send("DELETE")),
  check: (data: { topic: string; ask: string; good_answer: string; answer: string }) =>
    jsonRequest<CheckResult>("/learner/check", send("POST", data)),
  feedback: (data: { kind: "too_hard" | "too_easy" | "other_format"; topic: string; format?: LearningFormat }) =>
    jsonRequest<Learner>("/learner/feedback", send("POST", data)),
  clearSuggestion: () => jsonRequest<Learner>("/learner/suggestion", send("DELETE")),
  testResult: (data: { document: string; correct: number; total: number }) =>
    jsonRequest<Learner>("/learner/test-result", send("POST", data)),
};

export type WebSearchStatus = { available: boolean; provider: string | null; label: string | null; warning: string | null };
export const getWebSearchStatus = () => jsonRequest<WebSearchStatus>("/web-search/status");

export async function resetChat(): Promise<void> {
  try {
    await fetch(`${API_BASE_URL}/chat/reset`, { method: "POST" });
  } catch {
    /* backend offline: nothing to reset */
  }
}

/** Small localStorage helpers that never throw (private windows, blocked storage). */
export const store = {
  get<T>(key: string): T | null {
    try {
      const raw = window.localStorage.getItem(key);
      return raw ? (JSON.parse(raw) as T) : null;
    } catch {
      return null;
    }
  },
  set(key: string, value: unknown) {
    try {
      window.localStorage.setItem(key, JSON.stringify(value));
    } catch {
      /* ignore */
    }
  },
};

export const docsKey = (prefix: string, documents: string[]) =>
  `${prefix}:${[...documents].sort().join("|")}`;
