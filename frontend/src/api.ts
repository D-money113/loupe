import { keyHeader } from "./key";
import type { Account, Config, Job, Problem, Result } from "./types";

export class ApiError extends Error {
  constructor(public problem: Problem) {
    super(problem.message);
  }
}

const offline: Problem = {
  code: "offline",
  message: "The server could not be reached.",
  hint: "Check your connection and try again.",
};

export interface Progress {
  stage: string;
  share: number; // 0 to 1
}

function readError(status: number, body: string): ApiError {
  try {
    const problem = JSON.parse(body).error as Problem;
    if (problem?.message) return new ApiError(problem);
  } catch {
    /* not JSON, for example an error page from a proxy */
  }
  if (status === 413)
    return new ApiError({ code: "too_large", message: "This file is too large for the server.", hint: "Try a smaller file." });
  return new ApiError({ code: "server", message: `The server returned an error (${status}).`, hint: "Try again in a minute." });
}

export async function getConfig(): Promise<Config> {
  const res = await fetch("/api/config");
  if (!res.ok) throw readError(res.status, await res.text());
  return res.json();
}

/** XMLHttpRequest, because fetch cannot report upload progress. */
function upload(file: File, signal: AbortSignal, onProgress: (p: Progress) => void): Promise<Job> {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("POST", "/api/analyze/file");
    xhr.upload.onprogress = (e) => {
      if (e.lengthComputable) onProgress({ stage: "Uploading", share: e.loaded / e.total });
    };
    xhr.onload = () => (xhr.status === 202 ? resolve(JSON.parse(xhr.responseText)) : reject(readError(xhr.status, xhr.responseText)));
    xhr.onerror = () => reject(new ApiError(offline));
    xhr.onabort = () => reject(new DOMException("Cancelled", "AbortError"));
    signal.addEventListener("abort", () => xhr.abort(), { once: true });
    for (const [name, value] of Object.entries(keyHeader())) xhr.setRequestHeader(name, value);
    xhr.setRequestHeader("X-File-Name", encodeURIComponent(file.name));
    xhr.send(file);
  });
}

async function sendLink(url: string, signal: AbortSignal): Promise<Job> {
  const res = await fetch("/api/analyze/link", { method: "POST", headers: keyHeader(), body: JSON.stringify({ url }), signal }).catch((e) => {
    throw signal.aborted ? e : new ApiError(offline);
  });
  if (res.status !== 202) throw readError(res.status, await res.text());
  return res.json();
}

const wait = (ms: number) => new Promise((r) => setTimeout(r, ms));

/** Send a file or link, follow its progress and return the finished result. */
export async function analyze(input: File | string, signal: AbortSignal, onProgress: (p: Progress) => void): Promise<Result> {
  onProgress({ stage: input instanceof File ? "Uploading" : "Opening the link", share: 0 });
  let job = input instanceof File ? await upload(input, signal, onProgress) : await sendLink(input, signal);
  signal.addEventListener("abort", () => void fetch(`/api/jobs/${job.id}`, { method: "DELETE", keepalive: true }).catch(() => {}), { once: true });

  let misses = 0;
  for (;;) {
    if (signal.aborted) throw new DOMException("Cancelled", "AbortError");
    if (job.status === "done" && job.result) return job.result;
    if (job.status === "error" && job.error) throw new ApiError(job.error);
    if (job.status === "cancelled") throw new DOMException("Cancelled", "AbortError");
    onProgress({ stage: job.stage, share: job.progress });
    await wait(600);
    let res: Response;
    try {
      res = await fetch(`/api/jobs/${job.id}`);
    } catch {
      if (++misses > 5) throw new ApiError(offline); // survive short connection drops
      continue;
    }
    if (!res.ok) throw readError(res.status, await res.text());
    misses = 0;
    job = await res.json();
  }
}

async function ask<T>(path: string, body?: object): Promise<T> {
  const res = await fetch(path, body ? { method: "POST", headers: keyHeader(), body: JSON.stringify(body) } : { headers: keyHeader() }).catch(() => {
    throw new ApiError(offline);
  });
  if (!res.ok) throw readError(res.status, await res.text());
  return res.json();
}

export const startCheckout = (plan: string, yearly: boolean, agreed: boolean) => ask<{ url: string }>("/api/plans/checkout", { plan, yearly, agreed });
export const claimKeys = (session: string) => ask<Account>("/api/plans/claim", { session });
export const getAccount = () => ask<Account>("/api/account");
export const replaceKey = (slot: number) => ask<Account>("/api/account/reset", { slot });
export const openPortal = () => ask<{ url: string }>("/api/account/portal", {});
export const giftPlan = (plan: string, note: string) => ask<Account>("/api/owner/gift", { plan, note });
export const endGift = (id: string) => ask<Account>("/api/owner/end-gift", { id });
export const deleteAccount = (id: string) => ask<Account>("/api/owner/delete", { id });
