import { Strip, tone } from "./Strip";
import type { Result, Signal, Verdict } from "./types";

const leanText = (s: Signal) =>
  s.lean === "neutral" ? "Counts neither way" : `${s.strength[0].toUpperCase()}${s.strength.slice(1)} sign of ${s.lean === "ai" ? "AI" : "authenticity"}`;

const clock = (t: number) => `${Math.floor(t / 60)}:${String(Math.floor(t % 60)).padStart(2, "0")}`;

/** What to do next, in words, because colour alone does not say how much it matters. */
const advice: Record<Verdict, string> = {
  high_ai: "Stop before you share this as real.",
  likely_ai: "Do not share this as real until you have checked where it came from.",
  uncertain: "Do not decide from this result. Look for the original source first.",
  likely_authentic: "Check the source before you rely on it for anything important.",
  high_authentic: "No action needed, but confirm the source if a lot depends on it.",
};

const confidenceText = {
  high: "High confidence. The evidence is strong and nothing contradicts it.",
  medium: "Medium confidence. The evidence leans one way, but it is not conclusive.",
  low: "Low confidence. The evidence is weak or conflicting.",
};

export function Results({ result: r, example, onReset }: { result: Result; example: boolean; onReset: () => void }) {
  const ai = r.ai_probability;
  const facts = [
    r.media.format,
    `${r.media.width} × ${r.media.height}`,
    r.media.duration ? clock(r.media.duration) + " long" : null,
  ].filter(Boolean).join(", ");
  const at = (t: number) => ((r.media.duration ?? 60) < 60 ? `${t.toFixed(1)} s` : clock(t));
  const noModels = r.models.length === 0;

  // The one finding that weighs most goes first and is highlighted, if there is one.
  const key = r.signals.find((s) => s.lean !== "neutral" && s.strength !== "weak");
  const others = r.signals.filter((s) => s !== key);
  const row = (s: Signal) => (
    <li key={s.id} className={s === key ? "key" : undefined}>
      <h3>{s.title}</h3>
      <p>{s.detail}</p>
      {s.quote && <blockquote>“{s.quote}”</blockquote>}
      <span className={`lean ${s.lean}`}>{leanText(s)}</span>
    </li>
  );

  return (
    <article className="results">
      {example && <p className="notice">This is a made-up example. No file was analyzed.</p>}

      <section className={`verdict ${tone(r.verdict)}`}>
        {r.preview && <img className="shot" src={r.preview} alt={`Preview of ${r.media.name}`} />}
        <div className="verdict-text">
          <h1>{r.label}</h1>
          <Strip value={ai} verdict={r.verdict} />
          <p className="odds"><strong>{ai}%</strong> likely AI-generated, <strong>{100 - ai}%</strong> likely authentic</p>
          <p className="advice">{advice[r.verdict]}</p>
          <p>{r.explanation}</p>
          <p className="muted">{noModels && r.confidence === "low" ? "Low confidence. The detection models did not run." : confidenceText[r.confidence]}</p>
        </div>
      </section>

      <div className="actions">
        <button className="primary" onClick={onReset}>Check another file</button>
      </div>

      <section>
        <h2>What we found</h2>
        <ul className="signals">
          {key && row(key)}
          {r.models.map((m) => (
            <li key={m.name}>
              <div>
                <h3>{m.name} says {m.ai_probability}% AI</h3>
                <p>
                  {r.media.kind === "video" ? "Middle score across the sampled frames. " : ""}
                  An open detection model. <a href={m.url} target="_blank" rel="noreferrer">About this model</a>
                </p>
              </div>
              <span className={`lean ${m.ai_probability >= 65 ? "ai" : m.ai_probability <= 35 ? "authentic" : "neutral"}`}>
                {m.ai_probability >= 65 ? "Leans AI" : m.ai_probability <= 35 ? "Leans authentic" : "Unsure"}
              </span>
            </li>
          ))}
          {others.map(row)}
        </ul>
      </section>

      {r.frames.length > 0 && (
        <section>
          <h2>Frames we checked</h2>
          <p className="muted">Each number is how likely that single frame is to be AI-generated.</p>
          <ol className="frames">
            {r.frames.map((f) => (
              <li key={f.time}>
                <img src={f.thumb} alt={`Frame at ${at(f.time)}`} />
                <p>{at(f.time)}, <strong>{f.ai_probability === null ? "blank" : `${f.ai_probability}% AI`}</strong></p>
              </li>
            ))}
          </ol>
        </section>
      )}

      <p className="muted file-facts"><code>{r.media.name}</code>, {facts}</p>
    </article>
  );
}
