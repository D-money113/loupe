import { useRef, useState } from "react";
import { ApiError, startCheckout } from "./api";
import type { Config, Plan } from "./types";

const money = (cents: number) => `$${(cents / 100).toFixed(2).replace(/\.00$/, "")}`;

export function Plans({ config }: { config: Config }) {
  const [yearly, setYearly] = useState(false);
  const [busy, setBusy] = useState("");
  const [agreed, setAgreed] = useState(false);
  const box = useRef<HTMLInputElement>(null);
  const [problem, setProblem] = useState("");

  const buy = async (plan: Plan) => {
    if (!agreed) {
      setProblem("Tick the box to agree to the terms, then choose a plan.");
      box.current?.focus();
      return;
    }
    setBusy(plan.id);
    setProblem("");
    try {
      location.href = (await startCheckout(plan.id, yearly, agreed)).url;
    } catch (error) {
      setProblem(error instanceof ApiError ? `${error.problem.message} ${error.problem.hint}` : "Something went wrong. Try again.");
      setBusy("");
    }
  };

  return (
    <article>
      <h1>Get a key</h1>
      <p className="lead">A key unlocks the phone apps and more checks. All keys on a plan share its monthly checks.</p>

      <fieldset className="switch">
        <legend>Pay</legend>
        <label><input type="radio" name="period" checked={!yearly} onChange={() => setYearly(false)} /> Monthly</label>
        <label><input type="radio" name="period" checked={yearly} onChange={() => setYearly(true)} /> Yearly, 2 months free</label>
      </fieldset>

      <label className="agree">
        <input ref={box} type="checkbox" checked={agreed} onChange={(e) => { setAgreed((e.currentTarget as HTMLInputElement).checked); setProblem(""); }} />
        <span>
          I agree that my plan <strong>renews automatically every {yearly ? "year" : "month"}</strong> at the price shown until I cancel, and to
          the <a href="/terms" target="_blank">terms</a> and <a href="/privacy" target="_blank">privacy policy</a>.
        </span>
      </label>
      {problem && <p className="problem" role="alert"><strong>Not started.</strong> {problem}</p>}

      <ul className="plans">
        {config.plans.map((p) => (
          <li key={p.id}>
            <h2>{p.name}</h2>
            <p className="price"><strong>{money(yearly ? p.yearly : p.monthly)}</strong> a {yearly ? "year" : "month"}</p>
            <p>{p.blurb}.</p>
            <p className="muted">{p.checks.toLocaleString("en-US")} checks a month, {p.keys} {p.keys === 1 ? "key" : "keys"}</p>
            <button className="primary" disabled={!!busy} onClick={() => buy(p)}>{busy === p.id ? "Opening…" : `Get ${p.name}`}</button>
          </li>
        ))}
      </ul>

      <section className="know">
        <h2>Know before you buy</h2>
        <p>
          Loupe is a second opinion, not proof. In our test of 600 pictures, it flagged 88% of the AI pictures and wrongly flagged 4% of the
          real photos. Expect worse with new AI tools, screenshots and compressed copies: on a harder set, an earlier version caught only 63%.
          Video has not been measured.
        </p>
        <p>
          Cancel online any time, and your keys work until the end of the period you paid for. Changed your mind? You get
          your first payment back within {config.refund_days} days (<a href="/refunds">refund policy</a>). You pay on Stripe’s
          page, and your card details never reach us.
          {config.support && <> Questions or refunds: <a href={`mailto:${config.support}`}>{config.support}</a>.</>}
        </p>
      </section>
    </article>
  );
}
