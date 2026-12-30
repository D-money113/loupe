import { useCallback, useEffect, useRef, useState } from "react";
import { analyze, ApiError, getConfig, type Progress } from "./api";
import { examples } from "./examples";
import { AccountPage } from "./AccountPage";
import { Picker } from "./Picker";
import { Plans } from "./Plans";
import { Results } from "./Results";
import { getKey, saveKey } from "./key";
import type { Config, Problem, Result } from "./types";

const policyNames: Record<string, string> = { privacy: "privacy policy", terms: "terms", refunds: "refund policy" };

type View =
  | { name: "plans" }
  | { name: "account"; bought: string }
  | { name: "start" }
  | { name: "working"; label: string; progress: Progress }
  | { name: "result"; result: Result; example: boolean }
  | { name: "problem"; problem: Problem; retry: File | string };

const defaults: Config = {
  max_image_mb: 25, max_video_mb: 200, max_link_minutes: 15,
  links: true, needs_key: false, plans: [], free_checks: 0, support: "", policies: [], refund_days: 14, sites: true, source: "https://github.com/D-money113/loupe", heic: true, result_minutes: 15, models: "ready",
};

/** Stripe sends people back with ?bought=..., ?account=1 or ?plans=1. Read it once, then tidy the address. */
const opened = new URLSearchParams(location.search);
if (location.search) history.replaceState(null, "", location.pathname);
const firstView: View = opened.get("bought")
  ? { name: "account", bought: opened.get("bought")! }
  : opened.has("account") && getKey() ? { name: "account", bought: "" } : opened.has("plans") ? { name: "plans" } : { name: "start" };

/** Say how pressing a problem is, so nobody has to read it from a colour. */
const urgency = (code: string) =>
  ["busy", "rate_limited", "site_error", "timeout", "server", "offline"].includes(code)
    ? "Wait a moment, nothing is wrong with your file."
    : ["free_used", "quota", "plan_ended"].includes(code) ? "Nothing is wrong with your file." : "This will not work as it is.";

export function App() {
  const [view, setView] = useState<View>(firstView);
  const [config, setConfig] = useState(defaults);
  const [askKey, setAskKey] = useState(!getKey());
  const [loaded, setLoaded] = useState(false);
  const running = useRef<AbortController | null>(null);
  const main = useRef<HTMLElement>(null);

  useEffect(() => {
    getConfig().then((c) => { setConfig(c); setLoaded(true); }, () => setLoaded(true));
  }, [view.name]);

  // Move to the top and hand focus to the new screen for keyboard and screen reader users.
  const first = useRef(true);
  useEffect(() => {
    if (first.current) {
      first.current = false;
      return;
    }
    window.scrollTo(0, 0);
    main.current?.focus({ preventScroll: true });
  }, [view.name]);

  const run = useCallback(async (input: File | string) => {
    const controller = new AbortController();
    running.current = controller;
    const label = input instanceof File ? input.name : input;
    setView({ name: "working", label, progress: { stage: "Starting", share: 0 } });
    try {
      const result = await analyze(input, controller.signal, (progress) => {
        if (!controller.signal.aborted) setView({ name: "working", label, progress });
      });
      if (!controller.signal.aborted) setView({ name: "result", result, example: false });
    } catch (error) {
      if (controller.signal.aborted) return;
      const problem = error instanceof ApiError
        ? error.problem
        : { code: "unknown", message: "Something went wrong.", hint: "Try again." };
      if (problem.code === "key_needed") setAskKey(true);
      setView({ name: "problem", problem, retry: input });
    }
  }, []);

  const reset = () => {
    running.current?.abort();
    setView({ name: "start" });
  };

  return (
    <div className="page">
      <header className="top">
        <button className="brand" onClick={reset} aria-label="Loupe, start page">
          <img src="/icon.svg" alt="" width="28" height="28" />
          Loupe
        </button>
        {config.plans.length > 0 && (
          <button className="plain" onClick={() => setView(getKey() ? { name: "account", bought: "" } : { name: "plans" })}>
            {getKey() || view.name === "account" ? "My plan" : "Get a key"}
          </button>
        )}
      </header>

      <main ref={main} tabIndex={-1}>
        {view.name === "plans" && loaded && <Plans config={config} />}
        {view.name === "account" && loaded && (
          <AccountPage config={config} bought={view.bought} onCheck={() => { setAskKey(!getKey()); reset(); }} onPlans={() => setView({ name: "plans" })}
            onForget={() => { saveKey(""); setAskKey(true); reset(); }} />
        )}

        {view.name === "start" && (
          <>
            <h1>Is it real, or made by AI?</h1>
            <p className="lead">Check a photo or video. You get an estimate, the reasons behind it, and how far to trust it.</p>
            {config.models === "unavailable" && (
              <p className="notice" role="status">
                <strong>Fix this before you rely on a result.</strong> The detection models are not loaded on this server, so only basic file checks will run and results will be “Uncertain”.
              </p>
            )}
            {(!config.needs_key || !askKey || config.free_checks > 0) && <Picker config={config} onStart={run} />}
            {config.needs_key && askKey && (
              <form className="link" onSubmit={(e) => {
                e.preventDefault();
                const typed = new FormData(e.currentTarget as HTMLFormElement).get("key");
                if (typeof typed !== "string" || !typed.trim()) return;
                saveKey(typed);
                setAskKey(false);
              }}>
                <label htmlFor="key">{config.plans.length > 0 ? "Have a key?" : "Access key"}</label>
                <div className="link-row">
                  <input id="key" name="key" type="password" autoComplete="current-password" aria-describedby="key-help" />
                  <button className="primary">Save key</button>
                </div>
                <p className="muted" id="key-help">
                  {config.free_checks > 0 && `Without a key you get ${config.free_checks} free checks a day. `}
                  {config.plans.length > 0 ? "" : "This server is private. "}Enter a key once and this browser remembers it.
                </p>
                {config.plans.length > 0 && <button type="button" className="quiet after" onClick={() => setView({ name: "plans" })}>See plans and get a key</button>}
              </form>
            )}
            <section className="examples" aria-labelledby="examples-title">
              <h2 id="examples-title">See what results look like</h2>
              <div className="example-buttons">
                {examples.map((e) => (
                  <button key={e.name} className="quiet" onClick={() => setView({ name: "result", result: e.result, example: true })}>
                    {e.name}
                  </button>
                ))}
              </div>
            </section>
          </>
        )}

        {view.name === "working" && (
          <section className="working">
            <h1>Checking your {/^https?:|^[\w-]+\.\w/.test(view.label) && view.label.includes("/") ? "link" : "file"}</h1>
            <p><code>{view.label}</code></p>
            <div className="bar" role="progressbar" aria-label="Progress" aria-valuemin={0} aria-valuemax={100}
              aria-valuenow={Math.round(view.progress.share * 100)}>
              <span style={{ transform: `scaleX(${Math.max(0.02, view.progress.share)})` }} />
            </div>
            <p className="stage">
              <span role="status">{view.progress.stage}</span>, {Math.round(view.progress.share * 100)}%
            </p>
            <button className="quiet" onClick={reset}>Cancel</button>
          </section>
        )}

        {view.name === "problem" && (
          <section role="alert">
            <h1>{view.problem.message}</h1>
            <p><strong>{urgency(view.problem.code)}</strong> {view.problem.hint}</p>
            <div className="actions">
              <button className="primary" onClick={reset}>Start over</button>
              {["free_used", "quota", "plan_ended"].includes(view.problem.code)
                ? <button className="quiet" onClick={() => setView({ name: "plans" })}>See plans</button>
                : <button className="quiet" onClick={() => run(view.retry)}>Try again</button>}
            </div>
          </section>
        )}

        {view.name === "result" && <Results result={view.result} example={view.example} onReset={reset} />}
      </main>

      <footer>
        <p>
          <strong>Results are estimates, not proof.</strong> Detectors make mistakes in both directions, most often with new AI
          tools, heavy compression and edited photos. Do not use a result as the only reason to accuse someone or to trust something.
        </p>
        <p>
          <strong>Your media is not kept.</strong> Files are deleted as soon as the check ends. The result, including small previews,
          stays in the server’s memory for up to {config.result_minutes} minutes and is never written to a database.{config.plans.length > 0 && " If you buy a plan, we store your email address, plan and number of checks, never what you checked."}
        </p>
        <p>
          <a href={`${config.source}/blob/main/docs/android.md`}>Android app</a>, <a href={`${config.source}/blob/main/docs/iphone.md`}>iPhone
          setup</a>, <a href={config.source}>source code</a>{config.policies.map((p) => <span key={p}>, <a href={`/${p}`}>{policyNames[p]}</a></span>)}. Loupe is made by D-money113 and free to use and improve under the AGPL-3.0 license.
        </p>
      </footer>
    </div>
  );
}
