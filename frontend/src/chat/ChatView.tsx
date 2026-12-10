import React, { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { ArrowUp, Check, Copy, FileText, Globe, NotebookPen, RotateCcw, ShieldCheck, Sparkles, Square, SquarePen, Volume2 } from "lucide-react";
import {
  Aid, CheckResult, DocumentSource, getWebSearchStatus, Learner, learnerApi, LearningFormat, notesApi, resetChat, store, streamChat,
  UnderstandingCheck, WebMode, WebSearchStatus, WebSource,
} from "../api";
import { canSpeak, CheckCard, LearningAid, Sources, useSpeech } from "./AnswerExtras";
import { FORMATS } from "./LearnerMenu";
import "./chat.css";

export type ChatMessage = {
  id: string;
  sender: "user" | "bot";
  text: string;
  streaming?: boolean;
  error?: boolean;
  status?: string | null; // what the backend is doing right now
  intent?: string;
  notice?: string | null;
  basis?: ("web" | "documents" | "general")[];
  webSources?: WebSource[];
  documentSources?: DocumentSource[];
  declined?: boolean; // strict sources found no evidence
  topic?: string;
  check?: UnderstandingCheck;
  checkResult?: CheckResult;
  aid?: Aid | null;
};

export const newMessageId = () => Math.random().toString(36).slice(2, 10);

type Props = {
  messages: ChatMessage[];
  setMessages: React.Dispatch<React.SetStateAction<ChatMessage[]>>;
  activeDocuments: string[];
  learningStyle?: LearningFormat | null;
  setLearner: (learner: Learner) => void;
};

const WEB_MODES: Record<WebMode, { next: WebMode; label: string; hint: string }> = {
  auto: { next: "on", label: "Web: auto", hint: "Searches the web when a question needs current information" },
  on: { next: "off", label: "Web: always", hint: "Searches the web for every question" },
  off: { next: "auto", label: "Web: off", hint: "Never searches the web" },
};

/** Turn source numbers such as [1] into links to the page, leaving code alone. */
const linkCitations = (text: string, sources: WebSource[] = []) =>
  text
    .split(/(```[\s\S]*?(?:```|$)|`[^`\n]*`)/)
    .map((part, i) =>
      i % 2
        ? part
        : part.replace(/\[(\d{1,2})\](?!\()/g, (mark, n) => {
            const source = sources.find((s) => s.id === Number(n));
            return source ? `[${n}](${source.url.replace(/\(/g, "%28").replace(/\)/g, "%29")} "cite")` : mark;
          }),
    )
    .join("");

const CodeBlock: React.FC<{ className?: string; children?: React.ReactNode }> = ({ className, children }) => {
  const [copied, setCopied] = useState(false);
  const language = /language-(\w+)/.exec(className || "")?.[1];
  const code = String(children ?? "").replace(/\n$/, "");
  const isBlock = Boolean(language) || code.includes("\n");

  if (!isBlock) return <code className="ch-inline-code">{children}</code>;

  const copy = () => {
    navigator.clipboard.writeText(code).then(() => {
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1600);
    });
  };

  return (
    <div className="ch-code">
      <div className="ch-code-bar">
        <span>{language || "text"}</span>
        <button type="button" onClick={copy} aria-label="Copy code">
          {copied ? <Check size={14} /> : <Copy size={14} />}
          {copied ? "Copied" : "Copy"}
        </button>
      </div>
      <pre>
        <code>{code}</code>
      </pre>
    </div>
  );
};

const markdownComponents = {
  code: CodeBlock as any,
  pre: ({ children }: { children?: React.ReactNode }) => <>{children}</>,
  a: ({ href, title, children }: { href?: string; title?: string; children?: React.ReactNode }) => (
    <a
      href={href}
      target="_blank"
      rel="noreferrer"
      className={title === "cite" ? "ch-cite" : undefined}
      aria-label={title === "cite" ? `Source ${children}` : undefined}
    >
      {children}
    </a>
  ),
  table: ({ children }: { children?: React.ReactNode }) => (
    <div className="ch-table-wrap">
      <table>{children}</table>
    </div>
  ),
};

const Markdown: React.FC<{ text: string }> = React.memo(({ text }) => (
  <ReactMarkdown remarkPlugins={[remarkGfm]} components={markdownComponents}>
    {text}
  </ReactMarkdown>
));

const MessageActions: React.FC<{ text: string; noteText: string; question?: string; onRetry?: () => void }> = ({ text, noteText, question, onRetry }) => {
  const [speaking, toggleSpeech] = useSpeech(text);
  const [copied, setCopied] = useState(false);
  const [saveState, setSaveState] = useState<"idle" | "saving" | "saved" | "error">("idle");
  const copy = () =>
    navigator.clipboard.writeText(noteText).then(() => {
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1600);
    });
  const saveToNotes = async () => {
    if (saveState === "saving" || saveState === "saved") return;
    setSaveState("saving");
    try {
      const title = (question || "Saved from chat").replace(/\s+/g, " ").trim().slice(0, 80);
      await notesApi.create({ title, body: noteText, source: "chat" });
      setSaveState("saved");
    } catch {
      setSaveState("error");
      window.setTimeout(() => setSaveState("idle"), 2500);
    }
  };
  const saveLabel =
    saveState === "saved" ? "Saved to Notes" : saveState === "error" ? "Couldn't save. Try again" : "Save to Notes";
  return (
    <div className="ch-actions">
      <button type="button" onClick={copy} aria-label="Copy answer" title="Copy">
        {copied ? <Check size={15} /> : <Copy size={15} />}
      </button>
      {canSpeak && (
        <button
          type="button"
          onClick={toggleSpeech}
          aria-label={speaking ? "Stop reading" : "Read aloud"}
          title={speaking ? "Stop reading" : "Read aloud"}
          className={speaking ? "is-done" : ""}
        >
          <Volume2 size={15} />
        </button>
      )}
      <button
        type="button"
        onClick={saveToNotes}
        aria-label={saveLabel}
        title={saveLabel}
        className={saveState === "saved" ? "is-done" : saveState === "error" ? "is-error" : ""}
      >
        {saveState === "saved" ? <Check size={15} /> : <NotebookPen size={15} />}
        {(saveState === "saved" || saveState === "error") && <span>{saveLabel}</span>}
      </button>
      {onRetry && (
        <button type="button" onClick={onRetry} aria-label="Retry" title="Retry">
          <RotateCcw size={15} />
        </button>
      )}
    </div>
  );
};

/** The answer with its sources written out, for copying and notes. */
const withSources = (m: ChatMessage) => {
  const cited = (m.webSources || []).filter((s) => s.cited);
  if (!cited.length) return m.text;
  return `${m.text}\n\n**Sources**\n${cited.map((s) => `- [${s.id}] [${s.title}](${s.url}), ${s.publisher}, read ${s.retrieved}`).join("\n")}`;
};

const Adjust: React.FC<{
  topic: string;
  current?: LearningFormat | null;
  disabled: boolean;
  onAsk: (question: string, format?: LearningFormat) => void;
  setLearner: (learner: Learner) => void;
}> = ({ topic, current, disabled, onAsk, setLearner }) => {
  const [choosing, setChoosing] = useState(false);
  const tell = (data: Parameters<typeof learnerApi.feedback>[0]) => learnerApi.feedback(data).then(setLearner).catch(() => undefined);
  const about = topic ? `"${topic}"` : "that";
  return (
    <div className="ch-adjust">
      <button
        type="button"
        disabled={disabled}
        onClick={() => {
          tell({ kind: "too_hard", topic });
          onAsk(`That was too hard. Explain ${about} again in a simpler way.`);
        }}
      >
        Too hard
      </button>
      <button
        type="button"
        disabled={disabled}
        onClick={() => {
          tell({ kind: "too_easy", topic });
          onAsk(`That was too easy. Explain ${about} in more depth.`);
        }}
      >
        Too easy
      </button>
      <button type="button" disabled={disabled} aria-expanded={choosing} onClick={() => setChoosing((v) => !v)}>
        Explain another way
      </button>
      {choosing &&
        (Object.keys(FORMATS) as LearningFormat[])
          .filter((f) => f !== current)
          .map((f) => (
            <button
              key={f}
              type="button"
              className="is-format"
              disabled={disabled}
              onClick={() => {
                setChoosing(false);
                tell({ kind: "other_format", topic, format: f });
                onAsk(`Explain ${about} again, this time in a ${f} way.`, f);
              }}
            >
              {FORMATS[f].icon} {FORMATS[f].title}
            </button>
          ))}
    </div>
  );
};

const ChatView: React.FC<Props> = ({ messages, setMessages, activeDocuments, learningStyle, setLearner }) => {
  const [webMode, setWebMode] = useState<WebMode>(() => store.get<WebMode>("webMode") ?? "auto");
  const [webStatus, setWebStatus] = useState<WebSearchStatus | null>(null);
  useEffect(() => {
    getWebSearchStatus().then(setWebStatus).catch(() => setWebStatus(null));
  }, []);
  const cycleWebMode = () => {
    const next = WEB_MODES[webMode].next;
    setWebMode(next);
    store.set("webMode", next);
  };
  const [strictChosen, setStrictChosen] = useState<boolean>(() => store.get<boolean>("strictSources") ?? false);
  const strict = strictChosen && activeDocuments.length > 0;
  const toggleStrict = () => {
    setStrictChosen(!strictChosen);
    store.set("strictSources", !strictChosen);
  };
  const [input, setInput] = useState("");
  const [isStreaming, setIsStreaming] = useState(false);
  const abortRef = useRef<AbortController | null>(null);
  const scrollRef = useRef<HTMLDivElement>(null);
  const textareaRef = useRef<HTMLTextAreaElement>(null);
  const stickToBottom = useRef(true);

  // Follow the answer as it streams, unless the reader has scrolled up.
  useLayoutEffect(() => {
    const el = scrollRef.current;
    if (el && stickToBottom.current) el.scrollTop = el.scrollHeight;
  }, [messages]);

  const onScroll = () => {
    const el = scrollRef.current;
    if (!el) return;
    stickToBottom.current = el.scrollHeight - el.scrollTop - el.clientHeight < 80;
  };

  // Grow the composer with its content, up to a limit.
  useEffect(() => {
    const ta = textareaRef.current;
    if (!ta) return;
    ta.style.height = "auto";
    ta.style.height = `${Math.min(ta.scrollHeight, 200)}px`;
  }, [input]);

  useEffect(() => () => abortRef.current?.abort(), []);

  const ask = useCallback(
    async (question: string, format?: LearningFormat, useStrict = strict) => {
      const text = question.trim();
      if (!text || isStreaming) return;

      const botId = newMessageId();
      stickToBottom.current = true;
      setMessages((prev) => [
        ...prev,
        { id: newMessageId(), sender: "user", text },
        { id: botId, sender: "bot", text: "", streaming: true },
      ]);
      setIsStreaming(true);
      const controller = new AbortController();
      abortRef.current = controller;

      const patch = (fn: (m: ChatMessage) => ChatMessage) =>
        setMessages((prev) => prev.map((m) => (m.id === botId ? fn(m) : m)));

      try {
        await streamChat(
          { message: text, active_documents: activeDocuments, learning_style: format ?? learningStyle, web_mode: webMode, strict: useStrict },
          (event) => {
            if (event.type === "status") patch((m) => ({ ...m, status: event.text }));
            else if (event.type === "start") patch((m) => ({ ...m, status: "Writing", intent: event.intent, notice: event.notice }));
            else if (event.type === "delta") patch((m) => ({ ...m, text: m.text + event.text }));
            else if (event.type === "done")
              patch((m) => ({
                ...m,
                streaming: false,
                status: null,
                text: event.text,
                notice: event.notice,
                basis: event.basis,
                webSources: event.web_sources,
                documentSources: event.document_sources,
                declined: event.declined,
              }));
            else if (event.type === "aid") patch((m) => ({ ...m, topic: event.topic, check: event.check, aid: event.aid }));
          },
          controller.signal,
        );
        patch((m) => ({ ...m, streaming: false, status: null }));
      } catch (error) {
        if (error instanceof DOMException && error.name === "AbortError") {
          patch((m) => ({ ...m, streaming: false, status: null, text: m.text || "_Stopped._" }));
        } else {
          // Keep an answer that already arrived; only its extras failed.
          patch((m) => (m.basis ? { ...m, status: null } : { ...m, streaming: false, status: null, error: true, text: (error as Error).message }));
        }
      } finally {
        setIsStreaming(false);
        abortRef.current = null;
        textareaRef.current?.focus();
      }
    },
    [activeDocuments, isStreaming, learningStyle, setMessages, strict, webMode],
  );

  const send = () => {
    const text = input;
    setInput("");
    ask(text);
  };

  const retry = (botIndex: number) => {
    const question = [...messages.slice(0, botIndex)].reverse().find((m) => m.sender === "user");
    if (!question) return;
    // Drop the old question/answer pair, then ask again.
    setMessages((prev) => prev.slice(0, botIndex - 1));
    ask(question.text);
  };

  const saveCheck = (id: string, checkResult: CheckResult) =>
    setMessages((prev) => prev.map((m) => (m.id === id ? { ...m, checkResult } : m)));

  const newChat = async () => {
    abortRef.current?.abort();
    setMessages([]);
    await resetChat();
    textareaRef.current?.focus();
  };

  const docLabel =
    activeDocuments.length === 0
      ? "General knowledge"
      : activeDocuments.length === 1
        ? activeDocuments[0]
        : `${activeDocuments.length} sources`;

  const suggestions = activeDocuments.length
    ? [
        "Summarize the key ideas in plain language",
        "Quiz me with 3 questions on this material",
        "Explain the hardest concept with an analogy",
      ]
    : [
        "Make me a 30-minute study plan for tonight",
        "Explain spaced repetition and how to use it",
        "How do I take better lecture notes?",
      ];

  const lastBotIndex = messages.map((m) => m.sender).lastIndexOf("bot");

  return (
    <div className="ch">
      <div className="ch-scroll" ref={scrollRef} onScroll={onScroll}>
        {messages.length === 0 ? (
          <div className="ch-empty">
            <div className="ch-mark" aria-hidden="true">
              <Sparkles size={22} />
            </div>
            <h2>What are we learning today?</h2>
            <p>
              Ask anything. {activeDocuments.length > 0
                ? strict
                  ? "Strict sources is on: answers come only from your selected sources, or it says they don't cover it."
                  : "Answers draw on your selected sources and the live web, and show where they came from."
                : "It checks the live web for anything current. Add a PDF in Sources to use your own material."}
            </p>
            <div className="ch-suggestions">
              {suggestions.map((s) => (
                <button key={s} type="button" onClick={() => ask(s)}>
                  {s}
                </button>
              ))}
            </div>
          </div>
        ) : (
          <div className="ch-thread">
            {messages.map((m, i) =>
              m.sender === "user" ? (
                <div key={m.id} className="ch-user">
                  <div className="ch-user-bubble">{m.text}</div>
                </div>
              ) : (
                <div key={m.id} className={`ch-bot${m.error ? " is-error" : ""}`}>
                  <div className="ch-avatar" aria-hidden="true">
                    <Sparkles size={15} />
                  </div>
                  <div className="ch-bot-body">
                    {m.streaming && !m.text ? (
                      <div className="ch-thinking" role="status">
                        <span />
                        <span />
                        <span />
                        <em>{m.status || "Thinking"}…</em>
                      </div>
                    ) : (
                      <div className={`ch-prose${m.streaming ? " is-streaming" : ""}`}>
                        <Markdown text={linkCitations(m.text, m.webSources)} />
                      </div>
                    )}
                    {!m.streaming && m.text && !m.error && (
                      <>
                      {m.basis && m.intent !== "chat" && (
                        <Sources basis={m.basis} web={m.webSources || []} documents={m.documentSources || []} notice={m.notice || null} declined={m.declined} />
                      )}
                      {m.declined && i === lastBotIndex && messages[i - 1]?.sender === "user" && (
                        <div className="ch-adjust">
                          <button type="button" disabled={isStreaming} onClick={() => ask(messages[i - 1].text, undefined, false)}>
                            Answer without strict sources
                          </button>
                        </div>
                      )}
                      {m.status && (
                        <div className="ch-thinking" role="status">
                          <span />
                          <span />
                          <span />
                          <em>{m.status}…</em>
                        </div>
                      )}
                      {m.aid && <LearningAid aid={m.aid} />}
                      {m.check && (
                        <CheckCard
                          check={m.check}
                          topic={m.topic || ""}
                          result={m.checkResult}
                          onResult={(r) => saveCheck(m.id, r)}
                          onLearner={setLearner}
                          onReteach={(gap) => ask(`I'm still confused about this: ${gap}. Explain just that part of ${m.topic || "the topic"}, with a new example.`)}
                          onGoDeeper={() => ask(`I understand the basics of ${m.topic || "this"}. Teach me the next idea that builds on it.`)}
                        />
                      )}
                      <MessageActions
                        text={m.text}
                        noteText={withSources(m)}
                        question={messages[i - 1]?.sender === "user" ? messages[i - 1].text : undefined}
                        onRetry={i === lastBotIndex && i > 0 && messages[i - 1]?.sender === "user" ? () => retry(i) : undefined}
                      />
                      {i === lastBotIndex && m.check && (
                        <Adjust topic={m.topic || ""} current={learningStyle} disabled={isStreaming} onAsk={ask} setLearner={setLearner} />
                      )}
                      </>
                    )}
                  </div>
                </div>
              ),
            )}
          </div>
        )}
      </div>

      <div className="ch-composer-wrap">
        <form
          className="ch-composer"
          onSubmit={(e) => {
            e.preventDefault();
            send();
          }}
        >
          <textarea
            ref={textareaRef}
            value={input}
            rows={1}
            placeholder="Ask about your material, or anything current…"
            aria-label="Message"
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
                e.preventDefault();
                send();
              }
            }}
          />
          <div className="ch-composer-bar">
            <span className="ch-source" title={activeDocuments.join(", ") || "No sources selected"}>
              <FileText size={14} />
              <span>{docLabel}</span>
            </span>
            <button
              type="button"
              className={`ch-web is-${strict || (webStatus && !webStatus.available) ? "off" : webMode}`}
              onClick={cycleWebMode}
              disabled={strict}
              title={strict ? "Strict sources doesn't use the web" : webStatus?.warning && webMode !== "off" ? `${WEB_MODES[webMode].hint}. ${webStatus.warning}` : WEB_MODES[webMode].hint}
            >
              <Globe size={14} />
              <span>{strict ? WEB_MODES.off.label : WEB_MODES[webMode].label}</span>
            </button>
            <button
              type="button"
              className={`ch-web ch-strict is-${strict ? "on" : "off"}`}
              onClick={toggleStrict}
              disabled={activeDocuments.length === 0}
              aria-pressed={strict}
              title={
                activeDocuments.length === 0
                  ? "Select a document in Sources to use strict sources"
                  : "Answers only when a passage in your sources supports it. Fewer made-up answers, but it sometimes refuses a question your sources do cover."
              }
            >
              <ShieldCheck size={14} />
              <span>Strict sources</span>
            </button>
            <div className="ch-composer-buttons">
              {messages.length > 0 && (
                <button type="button" className="ch-ghost" onClick={newChat} title="New chat" aria-label="New chat">
                  <SquarePen size={16} />
                </button>
              )}
              {isStreaming ? (
                <button type="button" className="ch-send is-stop" onClick={() => abortRef.current?.abort()} aria-label="Stop">
                  <Square size={13} fill="currentColor" />
                </button>
              ) : (
                <button type="submit" className="ch-send" disabled={!input.trim()} aria-label="Send">
                  <ArrowUp size={17} strokeWidth={2.4} />
                </button>
              )}
            </div>
          </div>
        </form>
        {webStatus && !webStatus.available && webMode !== "off" && !strict && (
          <p className="ch-web-warning" role="status">
            {webStatus.warning}
          </p>
        )}
        <p className="ch-footnote">Kimi can make mistakes. Check important facts against your sources.</p>
      </div>
    </div>
  );
};

export default ChatView;
