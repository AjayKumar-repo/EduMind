// The badge in the top bar: change how EduMind teaches, and see what it has learned about you.
import React, { useEffect, useRef, useState } from "react";
import { Brain, ChevronDown, Ear, Eye, Hand } from "lucide-react";
import { Learner, learnerApi, LearningFormat, LevelSetting } from "../api";
import "./learner.css";

export const FORMATS: Record<LearningFormat, { icon: React.ReactNode; title: string; hint: string }> = {
  pictorial: { icon: <Eye size={15} />, title: "Pictorial", hint: "Diagrams, tables and stages" },
  vocal: { icon: <Ear size={15} />, title: "Vocal", hint: "Spoken style, stories, read aloud" },
  kinesthetic: { icon: <Hand size={15} />, title: "Kinesthetic", hint: "Things to try, code and exercises" },
  memorizer: { icon: <Brain size={15} />, title: "Memorizer", hint: "Notes, flashcards and mnemonics" },
};
const LEVELS: LevelSetting[] = ["auto", "beginner", "intermediate", "advanced"];

type Props = {
  format: LearningFormat | null;
  onFormat: (format: LearningFormat) => void;
  learner: Learner | null;
  setLearner: (learner: Learner) => void;
};

const LearnerMenu: React.FC<Props> = ({ format, onFormat, learner, setLearner }) => {
  const [open, setOpen] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const root = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent | KeyboardEvent) => {
      if (e instanceof KeyboardEvent ? e.key === "Escape" : !root.current?.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", close);
    return () => {
      document.removeEventListener("mousedown", close);
      document.removeEventListener("keydown", close);
    };
  }, [open]);

  const run = async (action: () => Promise<Learner>) => {
    setError(null);
    try {
      setLearner(await action());
    } catch (e) {
      setError((e as Error).message);
    }
  };
  const suggested = learner?.suggested_format && learner.suggested_format !== format ? learner.suggested_format : null;

  return (
    <div className="lm" ref={root}>
      <button type="button" className="learner-icon lm-toggle" onClick={() => setOpen((v) => !v)} aria-expanded={open} title="How EduMind teaches you">
        {format && FORMATS[format].icon}
        <span>{format || "Learning format"}</span>
        {suggested && <span className="lm-dot" aria-label="New suggestion" />}
        <ChevronDown size={13} />
      </button>
      {open && (
        <div className="lm-panel" role="dialog" aria-label="How EduMind teaches you">
          {suggested && (
            <div className="lm-suggest">
              <p>You often ask for {FORMATS[suggested].title.toLowerCase()} explanations. Make that your default?</p>
              <button
                type="button"
                onClick={() => {
                  onFormat(suggested);
                  run(learnerApi.clearSuggestion);
                }}
              >
                Yes, switch
              </button>
              <button type="button" onClick={() => run(learnerApi.clearSuggestion)}>
                No thanks
              </button>
            </div>
          )}
          <h3>Explain things as</h3>
          <div className="lm-formats" role="radiogroup" aria-label="Learning format">
            {(Object.keys(FORMATS) as LearningFormat[]).map((f) => (
              <button key={f} type="button" role="radio" aria-checked={f === format} onClick={() => onFormat(f)}>
                {FORMATS[f].icon}
                <span>
                  <strong>{FORMATS[f].title}</strong>
                  <small>{FORMATS[f].hint}</small>
                </span>
              </button>
            ))}
          </div>
          <p className="lm-note">This is a preference, not a fixed type. Change it whenever another format suits the topic better.</p>

          <h3>Level</h3>
          <div className="lm-levels" role="radiogroup" aria-label="Level">
            {LEVELS.map((l) => (
              <button key={l} type="button" role="radio" aria-checked={learner?.level_setting === l} disabled={!learner} onClick={() => run(() => learnerApi.setLevel(l))}>
                {l}
              </button>
            ))}
          </div>
          {learner?.level_setting === "auto" && (
            <p className="lm-note">
              {learner.evidence < learner.evidence_needed
                ? `Teaching at ${learner.level} level for now. Answer ${learner.evidence_needed - learner.evidence} more check question${learner.evidence_needed - learner.evidence > 1 ? "s" : ""} so it can adjust.`
                : `Teaching at ${learner.level} level, based on ${learner.evidence} answers, tests and ratings.`}
            </p>
          )}

          {learner && learner.topics.length > 0 && (
            <>
              <h3>Your topics</h3>
              <ul className="lm-topics">
                {learner.topics.map((t) => (
                  <li key={t.name}>
                    <div>
                      <span>{t.name}</span>
                      <meter min={0} max={100} low={38} high={72} optimum={100} value={t.mastery} aria-label={`${t.name} estimate`} />
                    </div>
                    {t.weak_points[0] && <small>To review: {t.weak_points[0]}</small>}
                  </li>
                ))}
              </ul>
              <button type="button" className="lm-forget" onClick={() => window.confirm("Forget your level, topics and feedback? This can't be undone.") && run(learnerApi.forget)}>
                Forget what it has learned about me
              </button>
            </>
          )}
          {error && <p className="lm-error">{error}</p>}
        </div>
      )}
    </div>
  );
};

export default LearnerMenu;
