// What appears under an answer: where it came from, a learning aid, and a quick check of understanding.
import React, { useEffect, useState } from "react";
import { ArrowRight, BookOpen, Check, Copy, ExternalLink, FileText, Globe, Lightbulb, RotateCw, ShieldCheck, TriangleAlert, Volume2 } from "lucide-react";
import { Aid, CheckResult, DocumentSource, Learner, learnerApi, UnderstandingCheck, WebSource } from "../api";

const formatDate = (iso: string) =>
  new Date(`${iso}T00:00:00`).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });

const hostOf = (url: string) => {
  try {
    return new URL(url).hostname.replace(/^www\./, "");
  } catch {
    return url;
  }
};

// ---------- Speech ----------
export const canSpeak = typeof window !== "undefined" && "speechSynthesis" in window;

const plainText = (markdown: string) =>
  markdown
    .replace(/```[\s\S]*?```/g, " (code example) ")
    .replace(/\[\d{1,2}\]/g, "")
    .replace(/\[([^\]]+)\]\([^)]+\)/g, "$1")
    .replace(/^\s*\|?[-:| ]+\|\s*$/gm, "")
    .replace(/[*_#`>|]/g, " ")
    .replace(/→/g, ", then ")
    .replace(/[ \t]+/g, " ");

/** Read text aloud with the browser's voice. Returns whether it is speaking, and a toggle. */
export function useSpeech(text: string): [boolean, () => void] {
  const [speaking, setSpeaking] = useState(false);
  useEffect(() => {
    if (!speaking) return;
    return () => window.speechSynthesis.cancel();
  }, [speaking]);
  const toggle = () => {
    if (!canSpeak) return;
    window.speechSynthesis.cancel();
    if (speaking) {
      setSpeaking(false);
      return;
    }
    // Long text is split up because some browsers stop speaking after about 15 seconds.
    const parts = plainText(text).match(/[^.!?\n]+[.!?\n]*/g) || [];
    const spoken = parts.map((p) => p.trim()).filter(Boolean);
    spoken.forEach((part, i) => {
      const utterance = new SpeechSynthesisUtterance(part);
      utterance.lang = "en";
      if (i === spoken.length - 1) utterance.onend = () => setSpeaking(false);
      utterance.onerror = () => setSpeaking(false);
      window.speechSynthesis.speak(utterance);
    });
    setSpeaking(spoken.length > 0);
  };
  return [speaking, toggle];
}

const SayButton: React.FC<{ text: string; label: string }> = ({ text, label }) => {
  const [speaking, toggle] = useSpeech(text);
  if (!canSpeak) return null;
  return (
    <button type="button" className={`ax-icon${speaking ? " is-on" : ""}`} onClick={toggle} aria-label={speaking ? "Stop" : label} title={speaking ? "Stop" : label}>
      <Volume2 size={15} />
    </button>
  );
};

// ---------- Sources ----------
const BASIS = {
  web: { icon: <Globe size={13} />, text: "From the web" },
  documents: { icon: <FileText size={13} />, text: "From your documents" },
  general: { icon: <BookOpen size={13} />, text: "General knowledge, not checked against a source" },
};

const WebSourceItem: React.FC<{ source: WebSource }> = ({ source }) => (
  <li className="ax-source">
    <span className="ax-source-number">{source.id}</span>
    <div>
      <a href={source.url} target="_blank" rel="noreferrer">
        {source.title} <ExternalLink size={12} aria-hidden="true" />
      </a>
      <p className="ax-source-meta">
        {source.official && <span className="ax-official">Official</span>}
        {source.publisher}
        {source.publisher !== hostOf(source.url) && ` · ${hostOf(source.url)}`}
        {" · "}
        {source.published ? `${source.date_kind === "updated" ? "Updated" : "Published"} ${formatDate(source.published)}` : "No date given"}
        {" · Read "}
        {formatDate(source.retrieved)}
      </p>
      <p className="ax-source-support">{source.support}…</p>
    </div>
  </li>
);

export const Sources: React.FC<{
  basis: ("web" | "documents" | "general")[];
  web: WebSource[];
  documents: DocumentSource[];
  notice: string | null;
  declined?: boolean;
}> = ({ basis, web, documents, notice, declined }) => {
  const [showOthers, setShowOthers] = useState(false);
  const cited = web.filter((s) => s.cited);
  const confirming = web.filter((s) => s.confirms);
  const others = web.filter((s) => !s.cited && !s.confirms);
  return (
    <section className="ax-sources" aria-label="Where this answer comes from">
      {notice && (
        <p className="ax-notice" role="status">
          <TriangleAlert size={15} /> <span>{notice}</span>
        </p>
      )}
      <p className="ax-basis">
        {declined ? (
          <span className="ax-badge is-general">
            <ShieldCheck size={13} />
            No evidence found in your sources
          </span>
        ) : (
          basis.map((b) => (
            <span key={b} className={`ax-badge is-${b}`}>
              {BASIS[b].icon}
              {BASIS[b].text}
            </span>
          ))
        )}
      </p>
      {cited.length > 0 && (
        <>
          <h4>Web sources</h4>
          <ul>
            {cited.map((s) => (
              <WebSourceItem key={s.id} source={s} />
            ))}
          </ul>
        </>
      )}
      {confirming.length > 0 && (
        <>
          <h4>Also confirmed by</h4>
          <ul>
            {confirming.map((s) => (
              <WebSourceItem key={s.id} source={s} />
            ))}
          </ul>
        </>
      )}
      {others.length > 0 && (
        <>
          <button type="button" className="ax-link" onClick={() => setShowOthers((v) => !v)} aria-expanded={showOthers}>
            {showOthers ? "Hide" : "Show"} {others.length} other page{others.length > 1 ? "s" : ""} it read but didn't cite
          </button>
          {showOthers && (
            <ul>
              {others.map((s) => (
                <WebSourceItem key={s.id} source={s} />
              ))}
            </ul>
          )}
        </>
      )}
      {documents.length > 0 && (
        <>
          <h4>{declined ? "Closest passages, in case the check was too strict" : "Your documents"}</h4>
          <ul>
            {documents.map((d) => (
              <li key={`${d.name}-${d.page}`} className="ax-source">
                <span className="ax-source-number">
                  <FileText size={12} />
                </span>
                <div>
                  <strong>{d.name}</strong>
                  <p className="ax-source-meta">Page {d.page}</p>
                  <p className="ax-source-support">{d.excerpt}…</p>
                </div>
              </li>
            ))}
          </ul>
        </>
      )}
    </section>
  );
};

// ---------- Learning aids ----------
const CodeSample: React.FC<{ code: string }> = ({ code }) => {
  const [copied, setCopied] = useState(false);
  const copy = () =>
    navigator.clipboard.writeText(code).then(() => {
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1600);
    });
  return (
    <div className="ch-code">
      <div className="ch-code-bar">
        <span>starter code</span>
        <button type="button" onClick={copy} aria-label="Copy starter code">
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

const Flashcard: React.FC<{ cue: string; meaning: string }> = ({ cue, meaning }) => {
  const [flipped, setFlipped] = useState(false);
  return (
    <button type="button" className={`ax-card${flipped ? " is-flipped" : ""}`} onClick={() => setFlipped((v) => !v)} aria-pressed={flipped}>
      <span className="ax-card-side">{flipped ? "Answer" : "Question"}</span>
      <span>{flipped ? meaning : cue}</span>
      <RotateCw size={13} className="ax-card-turn" aria-hidden="true" />
    </button>
  );
};

export const LearningAid: React.FC<{ aid: Aid }> = ({ aid }) => {
  const [showSolution, setShowSolution] = useState(false);
  if (aid.kind === "pictorial") {
    return (
      <figure className="ax-aid">
        <figcaption>{aid.heading}</figcaption>
        <ol className="ax-flow">
          {aid.stages.map((s, i) => (
            <li key={i}>
              <div className="ax-stage">
                <strong>{s.name}</strong>
                {s.parts.length > 0 && (
                  <span className="ax-parts">
                    {s.parts.map((p, j) => (
                      <span key={j}>{p}</span>
                    ))}
                  </span>
                )}
                <span className="ax-what">{s.what}</span>
              </div>
              {i < aid.stages.length - 1 && <ArrowRight size={18} className="ax-arrow" aria-hidden="true" />}
            </li>
          ))}
        </ol>
      </figure>
    );
  }
  if (aid.kind === "vocal") {
    return (
      <div className="ax-aid">
        <h4>
          Spoken recap <SayButton text={aid.recap} label="Play the recap" />
        </h4>
        <p>{aid.recap}</p>
        <ul className="ax-terms">
          {aid.terms.map((t, i) => (
            <li key={i}>
              <SayButton text={t.name} label={`Hear "${t.name}"`} />
              <span>
                <strong>{t.name}</strong>: {t.plain_meaning}
              </span>
            </li>
          ))}
        </ul>
      </div>
    );
  }
  if (aid.kind === "kinesthetic") {
    return (
      <div className="ax-aid">
        <h4>Try it yourself</h4>
        <p>{aid.challenge}</p>
        {aid.starter_code.trim() && <CodeSample code={aid.starter_code} />}
        <ol className="ax-steps">
          {aid.steps.map((s, i) => (
            <li key={i}>{s.replace(/^\d+[.)]\s*/, "")}</li>
          ))}
        </ol>
        <button type="button" className="ax-link" onClick={() => setShowSolution((v) => !v)} aria-expanded={showSolution}>
          {showSolution ? "Hide" : "Show"} the solution
        </button>
        {showSolution && <pre className="ax-solution">{aid.worked_solution}</pre>}
      </div>
    );
  }
  return (
    <div className="ax-aid">
      <h4>Flashcards</h4>
      <div className="ax-cards">
        {aid.cards.map((c, i) => (
          <Flashcard key={i} {...c} />
        ))}
      </div>
      {aid.memory_tip.trim() && (
        <p className="ax-tip">
          <Lightbulb size={15} /> {aid.memory_tip}
        </p>
      )}
    </div>
  );
};

// ---------- Check of understanding ----------
const VERDICT = { correct: "You've got it", partial: "Partly there", misunderstood: "Not quite" };

export const CheckCard: React.FC<{
  check: UnderstandingCheck;
  topic: string;
  result?: CheckResult;
  onResult: (result: CheckResult) => void;
  onLearner: (learner: Learner) => void;
  onReteach: (gap: string) => void;
  onGoDeeper: () => void;
}> = ({ check, topic, result, onResult, onLearner, onReteach, onGoDeeper }) => {
  const [answer, setAnswer] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const submit = async (text: string) => {
    if (!text.trim() || busy) return;
    setBusy(true);
    setError(null);
    try {
      const checked = await learnerApi.check({ topic, ...check, answer: text });
      onResult(checked);
      onLearner(checked.learner);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };
  return (
    <section className="ax-check" aria-label="Check your understanding">
      <h4>Check your understanding</h4>
      <p>{check.ask}</p>
      {result ? (
        <div className={`ax-result is-${result.verdict}`} role="status">
          <strong>{VERDICT[result.verdict]}</strong>
          <p>{result.comment}</p>
          <div className="ax-row">
            {result.verdict === "correct" ? (
              <button type="button" className="ax-button" onClick={onGoDeeper}>
                Go a step further
              </button>
            ) : (
              <button type="button" className="ax-button" onClick={() => onReteach(result.gap || check.ask)}>
                Explain what I missed
              </button>
            )}
          </div>
        </div>
      ) : (
        <form
          onSubmit={(e) => {
            e.preventDefault();
            submit(answer);
          }}
        >
          <textarea rows={2} value={answer} onChange={(e) => setAnswer(e.target.value)} placeholder="Answer in your own words" aria-label="Your answer" disabled={busy} />
          <div className="ax-row">
            <button type="submit" className="ax-button" disabled={busy || !answer.trim()}>
              {busy ? "Checking…" : "Check my answer"}
            </button>
            <button type="button" className="ax-link" disabled={busy} onClick={() => submit("I don't know.")}>
              I don't know
            </button>
          </div>
          {error && <p className="ax-error">{error}</p>}
        </form>
      )}
    </section>
  );
};
