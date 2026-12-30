import { useEffect, useState } from "react";
import { ApiError, claimKeys, deleteAccount, endGift, getAccount, giftPlan, openPortal, replaceKey } from "./api";
import { saveKey } from "./key";
import type { Account, Config } from "./types";

const day = (seconds: number) => new Date(seconds * 1000).toLocaleDateString("en-US", { month: "long", day: "numeric", year: "numeric" });

interface Props {
  config: Config;
  bought: string; // Stripe's checkout id, straight after paying
  onCheck: () => void;
  onPlans: () => void;
  onForget: () => void;
}

export function AccountPage({ config, bought, onCheck, onPlans, onForget }: Props) {
  const [account, setAccount] = useState<Account | null>(null);
  const [problem, setProblem] = useState("");
  const [copied, setCopied] = useState("");

  const run = async (work: () => Promise<Account | void>) => {
    setProblem("");
    try {
      const result = await work();
      if (result) setAccount(result);
      return result;
    } catch (error) {
      setProblem(error instanceof ApiError ? `${error.problem.message} ${error.problem.hint}` : "Something went wrong. Try again.");
    }
  };

  const load = () => run(async () => {
    if (!bought) return getAccount();
    const paid = await claimKeys(bought);
    if (paid.keys) saveKey(paid.keys[0]); // this browser is ready to use at once
    return paid;
  });
  useEffect(() => void load(), []);

  const copy = async (text: string) => {
    await navigator.clipboard.writeText(text).then(() => setCopied(text), () => setProblem("Copying is blocked. Press and hold the key to copy it."));
  };

  const replace = (slot: number) => {
    const who = slot === 0 ? "your main key" : `friend key ${slot}`;
    if (!confirm(`Replace ${who}? The old key stops working right away.`)) return;
    void run(async () => {
      const next = await replaceKey(slot);
      if (slot === 0 && next.keys) saveKey(next.keys[0]);
      return next;
    });
  };

  const note = problem && <p className="problem" role="alert"><strong>That did not work.</strong> {problem}</p>;

  if (!account)
    return (
      <section>
        <h1>{problem ? (bought ? "Your keys could not be shown" : "Your plan could not be opened") : bought ? "Getting your keys" : "Opening your plan"}</h1>
        {note}
        {problem && (
          <div className="actions">
            <button className="primary" onClick={load}>Try again</button>
            <button className="quiet" onClick={onForget}>Enter another key</button>
          </div>
        )}
        {problem && bought && config.support && <p className="problem">If you paid and this keeps failing, write to {config.support}.</p>}
      </section>
    );

  if (account.owner)
    return (
      <article>
        <h1>Your customers</h1>
        <p className="lead">You own this server, so your checks are unlimited.</p>
        <button className="primary" onClick={onCheck}>Check something</button>
        {note}
        {config.plans.length === 0 && (
          <p className="notice after">
            {account.missing?.length ? `Plans are not on sale yet. Set ${account.missing.join(", ")} on the server, because the terms need them.`
              : "This server does not sell plans yet. See docs/selling.md in the source code."}
          </p>
        )}
        {config.plans.length > 0 && (
          <form className="link" onSubmit={(e) => {
            e.preventDefault();
            const form = e.currentTarget as HTMLFormElement;
            const data = new FormData(form);
            void run(() => giftPlan(String(data.get("plan")), String(data.get("note")))).then(() => form.reset());
          }}>
            <label htmlFor="note">Give someone a free plan</label>
            <div className="link-row">
              <input id="note" name="note" placeholder="Their name" required maxLength={100} />
              <select name="plan" aria-label="Plan">{config.plans.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}</select>
              <button className="primary">Give</button>
            </div>
          </form>
        )}
        <ul className="signals">
          {account.customers?.map((c) => (
            <li key={c.id}>
              <h3>{c.email || "No email"}</h3>
              <p>{c.plan}, {c.active ? "active" : "ended"}, {c.used} checks this month, since {day(c.created)}</p>
              <p><code>{c.main_key}</code></p>
              <div className="actions">
                <button className="quiet" onClick={() => copy(c.main_key)}>{copied === c.main_key ? "Copied" : "Copy key"}</button>
                {c.id.startsWith("gift_") && c.active && <button className="quiet" onClick={() => run(() => endGift(c.id))}>End gift</button>}
                {!c.active && <button className="quiet" onClick={() => confirm("Delete this account for good?") && run(() => deleteAccount(c.id))}>Delete</button>}
              </div>
            </li>
          ))}
        </ul>
        {account.customers?.length === 0 && config.plans.length > 0 && <p className="after">No customers yet.</p>}
      </article>
    );

  const left = Math.max(0, (account.checks ?? 0) - (account.used ?? 0));
  return (
    <article>
      <h1>{bought ? "Thank you. Here are your keys" : `Your ${account.plan} plan`}</h1>
      <p className="lead">
        {account.active ? `${left.toLocaleString("en-US")} of ${account.checks?.toLocaleString("en-US")} checks left this month.` : "This plan has ended, so its keys no longer work."}
        {account.active && account.main && !account.gift && account.period_end
          ? ` ${account.ending ? "Ends" : "Renews"} on ${day(account.period_end)}.` : ""}
      </p>
      {bought && <p className="notice"><strong>Save your main key now.</strong> You need it to see this page again and to set up your phone.</p>}
      <div className="actions first">
        {account.active ? <button className="primary" onClick={onCheck}>Check something</button> : <button className="primary" onClick={onPlans}>See plans</button>}
        {account.main && !account.gift && <button className="quiet" onClick={() => run(async () => { location.href = (await openPortal()).url; })}>Cancel or change card</button>}
      </div>
      {note}
      {!account.main && <p className="after">Someone shared this key with you. The person who bought the plan can manage it.</p>}
      {account.keys && (
        <ol className="signals keys">
          {account.keys.map((key, slot) => (
            <li key={slot} className={slot === 0 ? "key" : undefined}>
              <h3>{slot === 0 ? "Your main key" : `Friend key ${slot}`}</h3>
              <p>{slot === 0 ? "Keep this one. It can manage the plan." : "Give it to one person. They can check things, but not manage the plan."}</p>
              <p><code>{key}</code></p>
              <div className="actions">
                <button className="quiet" onClick={() => copy(key)}>{copied === key ? "Copied" : "Copy"}</button>
                <button className="quiet" onClick={() => replace(slot)}>Replace</button>
              </div>
            </li>
          ))}
        </ol>
      )}
      <section>
        <h2>Set up your phone</h2>
        <p>
          <a href={`${config.source}/blob/main/docs/android.md`}>Android app</a> or <a href={`${config.source}/blob/main/docs/iphone.md`}>iPhone</a>. The
          server address is <code>{location.origin}</code>
        </p>
        <button className="quiet after" onClick={onForget}>Sign out of this browser</button>
      </section>
    </article>
  );
}
